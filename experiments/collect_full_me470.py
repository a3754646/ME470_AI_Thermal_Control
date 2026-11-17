"""ME 470 v2: collect disturbance-aware EnergyPlus training data.

Run from the existing project root:
    python -m experiments.collect_full_me470 --season both --runs-per-day 9

Uses the existing api.tradeshow_simulation.make_scenario and your D06 models.
Does not import MATLAB, call the live API, or modify live controller files.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
from dataclasses import dataclass
from pathlib import Path

from api.energyplus_adapter import (
    ENERGYPLUS_EXE, RESULTS_ROOT, COL_INDOOR, COL_OUTDOOR, COL_OCCUPANCY,
    COL_COOLING_POWER, COL_HEATING_POWER, COL_FAN_POWER,
)
from api.interactive_occupancy import COOKING_EQUIPMENT_NAME, COOKING_WATTS
from api.tradeshow_simulation import check_inputs, make_scenario, ZONE_NAME

DATA_ROOT = RESULTS_ROOT / "training_data" / "full_v2"
STEP_MIN = 5
EVENT_MINUTES = (11 * 60, 13 * 60, 15 * 60)
GUEST_OPTIONS = (0, 2, 4)
COOKING_OPTIONS = ("skip", "light", "heavy")


@dataclass(frozen=True)
class Scenario:
    location: str
    season: str
    day: int
    replica: int
    seed: int
    initial_occupants: int
    guests: int
    cooking: str
    event_minute: int
    cooking_duration_min: int
    target_c: float

    @property
    def run_id(self):
        return (f"full_{self.location.replace(' ', '')}_{self.season}_"
                f"d{self.day:02d}_r{self.replica:02d}")


def build_scenarios(location: str, season: str, runs_per_day: int):
    if runs_per_day < 1:
        raise ValueError("--runs-per-day must be >= 1")
    for day in range(10, 20):
        # Use July 11 for stress testing even though the live demo excludes it.
        combos = [(g, c) for g in GUEST_OPTIONS for c in COOKING_OPTIONS]
        # First nine repetitions cover every guest/cooking combination.
        for replica in range(runs_per_day):
            guests, cooking = combos[replica % len(combos)]
            rng = random.Random(470_000 + (1 if season == "summer" else 2) * 10000
                                + day * 100 + replica)
            target = rng.choice((22., 23., 24., 25., 26.) if season == "summer"
                                else (19., 20., 21., 22., 23.))
            yield Scenario(
                location=location, season=season, day=day, replica=replica,
                seed=rng.randrange(1, 2**30),
                initial_occupants=rng.choice((1, 2)), guests=guests, cooking=cooking,
                event_minute=EVENT_MINUTES[(day + replica) % len(EVENT_MINUTES)],
                cooking_duration_min=(60 if (day + replica) % 2 else 120),
                target_c=target,
            )


def command_schedule(season: str, target: float, seed: int):
    """Time-varying experimental commands, NOT the production MPC policy."""
    rng = random.Random(seed)
    low, high = ((22., 30.) if season == "summer" else (18., 24.))
    # Staircase input held for 20-90 mins. Perturbations excite thermal response.
    result = []
    while len(result) < 288:
        offset = rng.choice((-1.5, -1.0, -0.5, 0., 0.5, 1.0, 1.5, 2.0))
        value = min(high, max(low, target + offset))
        duration_steps = rng.choice((4, 6, 9, 12, 18))
        result.extend([float(value)] * duration_steps)
    return result[:288]


def _find_cooking_column(headers):
    for col in headers:
        lo = col.casefold()
        if (col.split(":", 1)[0].casefold() == COOKING_EQUIPMENT_NAME.casefold()
                and "electric equipment electricity rate" in lo
                and "[w]" in lo):
            return col
    raise RuntimeError(
        f"Missing cooking power report for {COOKING_EQUIPMENT_NAME}. "
        "Check Output:Variable settings in make_scenario()."
    )


def run_scenario(sc: Scenario, *, keep_raw: bool = False) -> Path:
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    target, model_path, weather_path = check_inputs(
        sc.location, sc.season, sc.initial_occupants, sc.target_c)
    run_folder = DATA_ROOT / "runs" / sc.run_id
    output_folder = run_folder / "output"
    output_folder.mkdir(parents=True, exist_ok=True)
    scenario_json = run_folder / "scenario.epJSON"
    make_scenario(model_path, target, sc.season, sc.initial_occupants,
                  scenario_json, controller="thermostat", interactive_cooking=True,
                  simulation_day=sc.day)

    # Local EnergyPlus Python API: Windows requires DLL search path; Mac doesn't.
    ep_dir = ENERGYPLUS_EXE.parent
    if str(ep_dir) not in sys.path:
        sys.path.insert(0, str(ep_dir))
    dll_ctx = (os.add_dll_directory(str(ep_dir))
               if os.name == "nt" and hasattr(os, "add_dll_directory") else None)
    schedule = command_schedule(sc.season, sc.target_c, sc.seed)
    thermostat_type = "Cooling Setpoint" if sc.season == "summer" else "Heating Setpoint"
    errors: list[str] = []
    minute = 0
    selected_command = schedule[0]
    handles = {"thermostat": -1, "people": -1, "cooking": -1}
    writes = 0
    try:
        from pyenergyplus.api import EnergyPlusAPI
        ep = EnergyPlusAPI()
        state = ep.state_manager.new_state()
        x = ep.exchange

        def zone_step(s):
            nonlocal minute, selected_command
            if errors or not x.api_data_fully_ready(s) or x.warmup_flag(s):
                return
            try:
                if x.kind_of_sim(s) != 3:
                    return
                if handles["people"] == -1:
                    handles["people"] = x.get_actuator_handle(
                        s, "People", "Number of People", "Scenario Occupants")
                if handles["cooking"] == -1:
                    handles["cooking"] = x.get_actuator_handle(
                        s, "ElectricEquipment", "Electricity Rate", COOKING_EQUIPMENT_NAME)
                if handles["people"] == -1 or handles["cooking"] == -1:
                    raise RuntimeError(f"Missing People or Cooking actuator: {handles}")

                # start of this zone timestep (hour), same convention as UI callback
                start_minute = 60.0 * (x.current_time(s) - x.zone_time_step(s))
                invited = int(start_minute + 1e-4 >= sc.event_minute)
                people = sc.initial_occupants + (sc.guests if invited else 0)
                cooking_w = (COOKING_WATTS[sc.cooking] if
                             sc.event_minute <= start_minute + 1e-4
                             < sc.event_minute + sc.cooking_duration_min else 0.0)
                x.set_actuator_value(s, handles["people"], float(people))
                x.set_actuator_value(s, handles["cooking"], float(cooking_w))
                if minute < 1440:
                    selected_command = schedule[min(minute // STEP_MIN, 287)]
                minute += 1
            except Exception as e:
                errors.append(f"zone step: {e}")

        def thermostat_step(s):
            nonlocal writes
            if errors or not x.api_data_fully_ready(s) or x.warmup_flag(s):
                return
            try:
                if x.kind_of_sim(s) != 3:
                    return
                if handles["thermostat"] == -1:
                    handles["thermostat"] = x.get_actuator_handle(
                        s, "Zone Temperature Control", thermostat_type, ZONE_NAME)
                if handles["thermostat"] == -1:
                    raise RuntimeError("Missing thermostat actuator")
                x.set_actuator_value(s, handles["thermostat"], float(selected_command))
                writes += 1
            except Exception as e:
                errors.append(f"thermostat step: {e}")

        ep.runtime.callback_begin_zone_timestep_before_init_heat_balance(state, zone_step)
        ep.runtime.callback_begin_system_timestep_before_predictor(state, thermostat_step)
        try:
            code = ep.runtime.run_energyplus(
                state, ["-w", str(weather_path), "-d", str(output_folder),
                        "-r", str(scenario_json)])
        finally:
            ep.state_manager.delete_state(state)
    finally:
        if dll_ctx is not None:
            dll_ctx.close()
    if errors:
        raise RuntimeError(f"{sc.run_id}: {errors[0]}")
    if code != 0 or minute != 1440 or min(handles.values()) == -1 or writes < 1440:
        errfile = output_folder / "eplusout.err"
        err = errfile.read_text(errors="replace")[-1500:] if errfile.exists() else ""
        raise RuntimeError(f"{sc.run_id}: code={code}, minute={minute}, "
                           f"handles={handles}, writes={writes}\n{err}")

    raw_csv = output_folder / "eplusout.csv"
    with raw_csv.open(newline="", encoding="utf-8-sig") as f:
        rdr = csv.DictReader(f)
        headers = rdr.fieldnames or []
        raw_rows = list(rdr)
    thermostat_col = (
        f"{ZONE_NAME}:Zone Thermostat {thermostat_type} Temperature [C](TimeStep)")
    heating_thermal = f"{ZONE_NAME}:Zone Air System Sensible Heating Rate [W](TimeStep)"
    cooling_thermal = f"{ZONE_NAME}:Zone Air System Sensible Cooling Rate [W](TimeStep)"
    required = [COL_INDOOR, COL_OUTDOOR, COL_OCCUPANCY, COL_COOLING_POWER,
                COL_HEATING_POWER, COL_FAN_POWER, thermostat_col]
    missing = [c for c in required if c not in headers]
    if missing:
        raise RuntimeError(f"{sc.run_id}: missing reporting columns {missing}")
    cooking_col = _find_cooking_column(headers)
    if len(raw_rows) != 1440:
        raise RuntimeError(f"{sc.run_id}: got {len(raw_rows)} rows, expected 1440")

    def avg(rows, column):
        return sum(float(r[column]) for r in rows) / len(rows)

    transitions = []
    correct = 0
    for k in range(1, 288):
        start = 5 * k
        window = raw_rows[start:start + 5]
        tin = float(raw_rows[start - 1][COL_INDOOR])
        prev = float(raw_rows[max(0, start - 6)][COL_INDOOR])
        effective = avg(window, thermostat_col)
        correct += abs(effective - schedule[k]) <= 0.05
        cool_elec = avg(window, COL_COOLING_POWER)
        heat_elec = avg(window, COL_HEATING_POWER)
        fan_elec = avg(window, COL_FAN_POWER)
        transitions.append({
            "run_id": sc.run_id, "location": sc.location, "season": sc.season,
            "day": sc.day, "replica": sc.replica, "time_minutes": 5*k,
            "target_c": sc.target_c, "initial_occupants": sc.initial_occupants,
            "invited_guests": sc.guests, "cooking_choice": sc.cooking,
            "event_minute": sc.event_minute,
            "cooking_duration_min": sc.cooking_duration_min,
            "indoor_c": tin, "lag_delta_c": tin - prev,
            "outdoor_c": avg(window, COL_OUTDOOR),
            "occupants": avg(window, COL_OCCUPANCY),
            "cooking_w": avg(window, cooking_col),
            "thermostat_command_c": schedule[k],
            "effective_setpoint_c": effective,
            "next_indoor_c": float(raw_rows[start + 4][COL_INDOOR]),
            "cooling_electric_w": cool_elec, "heating_electric_w": heat_elec,
            "fan_electric_w": fan_elec,
            "hvac_energy_kwh": (cool_elec + heat_elec + fan_elec) * 5. / 60_000.,
            "zone_cooling_thermal_w": (avg(window, cooling_thermal)
                                      if cooling_thermal in headers else ""),
            "zone_heating_thermal_w": (avg(window, heating_thermal)
                                      if heating_thermal in headers else ""),
        })
    accuracy = correct / len(transitions)
    if accuracy < 0.95:
        raise RuntimeError(f"{sc.run_id}: only {accuracy:.1%} thermostat matches")
    # Validate that the disturbance actually applied in the HVAC/occupancy data.
    cook_after = [r["cooking_w"] for r in transitions
                  if sc.event_minute <= r["time_minutes"]
                  < sc.event_minute + sc.cooking_duration_min]
    if sc.cooking != "skip" and (
        not cook_after or max(cook_after) < 0.8*COOKING_WATTS[sc.cooking]
    ):
        raise RuntimeError(f"{sc.run_id}: cooking actuator did not take effect")

    csv_path = DATA_ROOT / f"{sc.run_id}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(transitions[0]))
        writer.writeheader()
        writer.writerows(transitions)
    if not keep_raw:
        # Keep epJSON and EnergyPlus .err for reproducibility, trim bulky raw CSV.
        raw_csv.unlink()
    return csv_path


def main():
    parser = argparse.ArgumentParser(description="ME 470 disturbance-aware training dataset")
    parser.add_argument("--season", choices=("summer", "winter", "both"), default="both")
    parser.add_argument("--location", choices=("Chicago", "Houston", "Los Angeles", "New York"),
                        default="Chicago")
    parser.add_argument("--runs-per-day", type=int, default=9,
                        help="9 covers all 3 guest x 3 cooking combinations per weather day")
    parser.add_argument("--max-runs", type=int, default=None,
                        help="optional quick smoke test: process just N scenarios")
    parser.add_argument("--force", action="store_true", help="regenerate saved CSV scenarios")
    parser.add_argument("--keep-raw", action="store_true", help="keep original eplusout.csv per run")
    args = parser.parse_args()
    seasons = ("summer", "winter") if args.season == "both" else (args.season,)
    scenarios = [sc for season in seasons
                 for sc in build_scenarios(args.location, season, args.runs_per_day)]
    if args.max_runs is not None:
        scenarios = scenarios[:args.max_runs]
    print(f"{len(scenarios)} scenarios ({len(scenarios)*287:,} five-minute transitions).")
    print("The live demo and MATLAB controllers are NOT used or changed.", flush=True)
    for i, sc in enumerate(scenarios, start=1):
        save_path = DATA_ROOT / f"{sc.run_id}.csv"
        if save_path.is_file() and not args.force:
            with save_path.open(encoding="utf-8") as f:
                nrows = sum(1 for _ in f) - 1
            if nrows == 287:
                print(f"[{i}/{len(scenarios)}] reused: {sc.run_id}", flush=True)
                continue
        print(f"[{i}/{len(scenarios)}] {sc.season} {sc.day:02d} "
              f"guests={sc.guests} cooking={sc.cooking} "
              f"event={sc.event_minute//60}:00", flush=True)
        run_scenario(sc, keep_raw=args.keep_raw)
    print("\nData complete. Run: python -m experiments.train_full_me470 --season "
          + args.season, flush=True)


if __name__ == "__main__":
    main()
