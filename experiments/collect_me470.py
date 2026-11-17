"""ME 470: independent EnergyPlus excitation runs for small surrogate-model training.

Run from project root with FastAPI stopped:
    python -m experiments.collect_me470 --season summer --runs 6

Does NOT modify the existing interactive API or MATLAB controller. Requires
EnergyPlus's Python API and the project's existing D06 model/weather files.
"""
from __future__ import annotations

import argparse
import csv
import os
import random
import sys
import uuid
from pathlib import Path

from api.energyplus_adapter import (
    ENERGYPLUS_EXE, RESULTS_ROOT, COL_INDOOR, COL_OUTDOOR, COL_OCCUPANCY,
    COL_COOLING_POWER, COL_HEATING_POWER, COL_FAN_POWER,
)
from api.tradeshow_simulation import check_inputs, make_scenario, ZONE_NAME

OUTPUT_ROOT = RESULTS_ROOT / "training_data"
CONTROL_STEP_MIN = 5
EXCLUDED_SUMMER_DAYS = {11}


def make_command_schedule(season: str, target: float, seed: int) -> list[float]:
    """24 hourly pseudorandom thermostat setpoints for experimental excitation.

    NOT a control policy, not intended for the live UI. We deliberately perturb
    the thermostat so the resulting dynamics can be identified from data.
    """
    rng = random.Random(seed)
    low, high = ((22.0, 30.0) if season == "summer" else (18.0, 24.0))
    offsets = [-1.0, -0.5, 0.0, 0.5, 1.0]
    commands = []
    for hour in range(24):
        offset = rng.choice(offsets)
        command = max(low, min(high, target + offset))
        commands.extend([round(command, 3)] * 12)  # 12 x 5-min steps/hour
    return commands


def run_one_day(location: str, season: str, day: int, target: float,
                occupants: int, seed: int) -> Path:
    _, base_model, weather = check_inputs(location, season, occupants, target)
    name = f"{location.replace(' ', '_')}_{season}_d{day:02d}_s{seed:04d}"
    run_folder = OUTPUT_ROOT / name
    run_folder.mkdir(parents=True, exist_ok=True)
    output = run_folder / "output"
    output.mkdir(exist_ok=True)
    scenario = run_folder / "scenario.epJSON"
    make_scenario(base_model, target, season, occupants, scenario,
                  controller="thermostat", interactive_cooking=False,
                  simulation_day=day)

    home = ENERGYPLUS_EXE.parent
    if str(home) not in sys.path:
        sys.path.insert(0, str(home))
    dll_context = (os.add_dll_directory(str(home))
                   if os.name == "nt" and hasattr(os, "add_dll_directory") else None)

    schedule = make_command_schedule(season, target, seed)
    errors = []
    minute = 0
    active_command = schedule[0]
    actuator_handle = -1
    writes = 0
    control_type = "Cooling Setpoint" if season == "summer" else "Heating Setpoint"
    try:
        from pyenergyplus.api import EnergyPlusAPI
        api = EnergyPlusAPI()
        state = api.state_manager.new_state()
        x = api.exchange

        def zone_tick(s):
            nonlocal minute, active_command
            if errors or not x.api_data_fully_ready(s) or x.warmup_flag(s):
                return
            try:
                if x.kind_of_sim(s) != 3:  # weather-file RunPeriod only
                    return
                if minute < 1440:
                    active_command = schedule[min(minute // CONTROL_STEP_MIN, 287)]
                minute += 1
            except Exception as ex:
                errors.append(f"Zone callback: {ex}")

        def apply_thermostat(s):
            nonlocal actuator_handle, writes
            if errors or not x.api_data_fully_ready(s) or x.warmup_flag(s):
                return
            try:
                if x.kind_of_sim(s) != 3:
                    return
                if actuator_handle == -1:
                    actuator_handle = x.get_actuator_handle(
                        s, "Zone Temperature Control", control_type, ZONE_NAME
                    )
                    if actuator_handle == -1:
                        raw = x.list_available_api_data_csv(s)
                        (run_folder / "available_api_data.csv").write_bytes(
                            raw if isinstance(raw, bytes) else str(raw).encode()
                        )
                        raise RuntimeError("Thermostat actuator not found")
                x.set_actuator_value(s, actuator_handle, float(active_command))
                writes += 1
            except Exception as ex:
                errors.append(f"Actuator callback: {ex}")

        api.runtime.callback_begin_zone_timestep_before_init_heat_balance(
            state, zone_tick
        )
        api.runtime.callback_begin_system_timestep_before_predictor(
            state, apply_thermostat
        )
        try:
            exit_code = api.runtime.run_energyplus(
                state, ["-w", str(weather), "-d", str(output), "-r", str(scenario)]
            )
        finally:
            api.state_manager.delete_state(state)
        if errors:
            raise RuntimeError(errors[0])
        if actuator_handle == -1 or writes < 1440:
            raise RuntimeError(f"Thermostat not applied reliably; writes={writes}")
        if exit_code != 0:
            error_file = output / "eplusout.err"
            detail = error_file.read_text(errors="replace")[-2500:] if error_file.exists() else ""
            raise RuntimeError(f"EnergyPlus exit={exit_code}: {detail}")
    finally:
        if dll_context is not None:
            dll_context.close()

    result_csv = output / "eplusout.csv"
    with result_csv.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        data = list(reader)
        headers = set(reader.fieldnames or [])
    thermostat_col = (
        "ZONE ONE:Zone Thermostat Cooling Setpoint Temperature [C](TimeStep)"
        if season == "summer" else
        "ZONE ONE:Zone Thermostat Heating Setpoint Temperature [C](TimeStep)"
    )
    required = [COL_INDOOR, COL_OUTDOOR, COL_OCCUPANCY,
                COL_COOLING_POWER, COL_HEATING_POWER, COL_FAN_POWER,
                thermostat_col]
    missing = [k for k in required if k not in headers]
    if missing:
        raise RuntimeError(f"Missing EnergyPlus output columns: {missing}")
    if len(data) != 1440 or minute != 1440:
        raise RuntimeError(f"Expected 1440 one-minute steps, got CSV={len(data)}, callback={minute}")

    prepared = []
    matches = 0
    for k in range(1, 288):
        # At the start of this five-minute control interval, the previous
        # EnergyPlus minute supplies the measured indoor temperature.
        first_row = 5 * k
        last_row = first_row + 4
        window = data[first_row:last_row + 1]
        starting_temp = float(data[first_row - 1][COL_INDOOR])
        ending_temp = float(data[last_row][COL_INDOOR])
        u = schedule[k]
        effective = sum(float(r[thermostat_col]) for r in window) / 5.0
        matches += int(abs(effective - u) <= 0.05)
        avg = lambda col: sum(float(r[col]) for r in window) / 5.0
        cooling = avg(COL_COOLING_POWER)
        heating = avg(COL_HEATING_POWER)
        fan = avg(COL_FAN_POWER)
        prepared.append({
            "run_id": name,
            "season": season,
            "day": day,
            "time_minutes": 5 * k,
            "indoor_c": starting_temp,
            "outdoor_c": avg(COL_OUTDOOR),
            "occupants": avg(COL_OCCUPANCY),
            "thermostat_command_c": u,
            "effective_setpoint_c": effective,
            "next_indoor_c": ending_temp,
            "cooling_power_w": cooling,
            "heating_power_w": heating,
            "fan_power_w": fan,
            "hvac_energy_kwh": (cooling + heating + fan) * 5 / 60_000.0,
        })
    match_pct = matches / len(prepared) * 100
    if match_pct < 95:
        raise RuntimeError(f"Only {match_pct:.1f}% thermostat commands were applied. "
                           "Check actuator timing before using data for training.")
    csv_path = OUTPUT_ROOT / f"training_{name}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(prepared[0]))
        writer.writeheader()
        writer.writerows(prepared)
    print(f"  saved {len(prepared)} rows | effective setpoint match {match_pct:.1f}% | {csv_path}", flush=True)
    return csv_path


def main():
    ap = argparse.ArgumentParser(description="ME470 mini EnergyPlus training dataset")
    ap.add_argument("--season", choices=["summer", "winter"], default="summer")
    ap.add_argument("--location", choices=["Chicago", "Houston", "Los Angeles", "New York"], default="Chicago")
    ap.add_argument("--target", type=float, default=None)
    ap.add_argument("--runs", type=int, default=6, choices=range(3, 10))
    args = ap.parse_args()
    target = float(args.target) if args.target is not None else (24.0 if args.season == "summer" else 22.0)
    # July 11 is excluded as requested for the demo. Keep it in future stress
    # validation if investigating why performance was poor on that day.
    days = [d for d in range(10, 20) if not (args.season == "summer" and d in EXCLUDED_SUMMER_DAYS)]
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    print(f"Collecting {args.runs} {args.season} scenarios; weather days: {days[:args.runs]}")
    print("Control excitation: hourly setpoint changes, not the live controller.")
    print("Stop the live FastAPI demo first. No MATLAB required.\n", flush=True)
    for idx, day in enumerate(days[:args.runs]):
        seed = 47000 + day * 11 + idx
        occupants = 1 if idx % 2 == 0 else 2
        print(f"[{idx+1}/{args.runs}] {args.location} {args.season} day {day} "
              f"occupants={occupants} seed={seed}", flush=True)
        run_one_day(args.location, args.season, day, target, occupants, seed)
    print("\nCollection complete. Next: python -m experiments.train_me470 --season " + args.season)


if __name__ == "__main__":
    main()
