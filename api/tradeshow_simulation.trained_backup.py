"""ME 470: seasonal EnergyPlus thermostat / MATLAB PID / MATLAB MPC runs.

From project root, called by api.energyplus_routes. This module does not replace
energyplus_adapter.py or energyplus_mpc_runner.py.
"""
from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from threading import Lock

from api.interactive_occupancy import (
    COOKING_EQUIPMENT_NAME, register_occupancy_callback,
)

from api.energyplus_adapter import (
    BASE_MODEL, ENERGYPLUS_EXE, PROJECT_ROOT, RESULTS_ROOT,
    COL_INDOOR, COL_COOLING_POWER, COL_HEATING_POWER,
    parse_one_day_csv,
)

from api.trained_mpc_bridge import trained_mpc_step

SIMULATION_LOCK = Lock()  # Keep two cases from overlapping in EnergyPlus/MATLAB.

WEATHER_DIR = PROJECT_ROOT / "energyplus" / "Weather_EPW"
WEATHER_FILES = {
    "Chicago": "USA_IL_Chicago-OHare.Intl.AP.725300_TMY3.epw",
    "Houston": "USA_TX_Houston-Bush.Intercontinental.AP.722430_TMY3.epw",
    "Los Angeles": "USA_CA_Los.Angeles.Intl.AP.722950_TMY3.epw",
    "New York": "USA_NY_New.York-J.F.Kennedy.Intl.AP.744860_TMY3.epw",
}
MODELS = {
    "summer": BASE_MODEL,
    "winter": BASE_MODEL.with_name("D06_Winter.epJSON"),
}
SEASON_DATES = {"summer": "July 15", "winter": "January 15"}
PTAC_NAME = "Room PTAC"
ACTUATOR_SCHEDULE = "ME470 PTAC Enable"
ZONE_NAME = "ZONE ONE"
CONTROL_INTERVAL_MIN = 5
PID_PWM_WINDOW_MIN = 30  # Old-style 30-minute time-proportioning window
PID_SLOTS_PER_WINDOW = PID_PWM_WINDOW_MIN // CONTROL_INTERVAL_MIN


# Reuse a single Engine connection for PID and MPC. MATLAB does not permit
# two concurrent connections to the same shared session.
_MATLAB_ENGINE = None


def get_shared_matlab_engine():
    global _MATLAB_ENGINE
    if _MATLAB_ENGINE is not None:
        try:
            _MATLAB_ENGINE.version(nargout=1)
            return _MATLAB_ENGINE
        except Exception:
            _MATLAB_ENGINE = None

    import matlab.engine

    sessions = matlab.engine.find_matlab()
    if not sessions:
        raise RuntimeError(
            "No shared MATLAB session. In MATLAB run: matlab.engine.shareEngine"
        )

    failures = []
    for name in sessions:
        try:
            _MATLAB_ENGINE = matlab.engine.connect_matlab(name)
            print(f"MATLAB shared engine connected: {name}", flush=True)
            return _MATLAB_ENGINE
        except Exception as exc:
            failures.append(f"{name}: {exc}")

    raise RuntimeError(
        "Could not connect to any shared MATLAB session. "
        "Close old MATLAB/FastAPI processes, reopen MATLAB, "
        "run matlab.engine.shareEngine, then restart FastAPI. "
        "Details: " + "; ".join(failures)
    )


def check_inputs(location, season, occupants, desired_temp_c):
    if location not in WEATHER_FILES:
        raise ValueError(f"Choose location from {list(WEATHER_FILES)}")
    if season not in MODELS:
        raise ValueError("season must be summer or winter")
    if not 0 <= occupants <= 10:
        raise ValueError("occupants must be 0 through 10")
    target = (24.0 if season == "summer" else 22.0) if desired_temp_c is None else float(desired_temp_c)
    low, high = (22, 30) if season == "summer" else (18, 24)
    if not low <= target <= high:
        raise ValueError(f"{season} setpoint must be {low}-{high} C")
    weather = WEATHER_DIR / WEATHER_FILES[location]
    model = MODELS[season]
    for path in (ENERGYPLUS_EXE, model, weather):
        if not path.is_file():
            raise FileNotFoundError(f"Missing required file: {path}")
    if weather.stat().st_size < 100_000:
        raise ValueError(f"EPW appears truncated: {weather}")
    with weather.open("rb") as f:
        if not f.read(9).upper().startswith(b"LOCATION,"):
            raise ValueError(f"Invalid EPW header: {weather}")
    return target, model, weather


def make_scenario(model_path, target, season, occupants, destination, controller,
                  interactive_cooking=False, simulation_day=None):
    model = json.loads(model_path.read_text(encoding="utf-8-sig"))

    # Interactive mode: choose an actual one-day weather-file RunPeriod.
    # Changing the label alone would keep identical weather and graphs.
    if simulation_day is not None:
        month = 7 if season == "summer" else 12
        run_periods = model.get("RunPeriod", {})
        if len(run_periods) != 1:
            raise ValueError(
                "Expected exactly one RunPeriod in the D06 EnergyPlus model"
            )
        period = next(iter(run_periods.values()))
        period["begin_month"] = month
        period["end_month"] = month
        period["begin_day_of_month"] = simulation_day
        period["end_day_of_month"] = simulation_day

    model["People"]["Scenario Occupants"]["number_of_people"] = occupants
    schedules = model["Schedule:Compact"]

    # Keep the heating/cooling deadband in both seasons.
    cooling = target if season == "summer" else 26.0
    heating = 20.0 if season == "summer" else target
    schedules["Cooling Setpoint Schedule"]["data"][-1]["field"] = cooling
    schedules["Heating Setpoint Schedule"]["data"][-1]["field"] = heating

    if controller == "pid":
        # Preserve the original PID availability/PWM control. For MPC, leave
        # the PTAC available and supervise its thermostat setpoint instead.
        model["ZoneHVAC:PackagedTerminalAirConditioner"][PTAC_NAME][
            "availability_schedule_name"
        ] = ACTUATOR_SCHEDULE
        model.setdefault("Schedule:Constant", {})[ACTUATOR_SCHEDULE] = {
            "schedule_type_limits_name": "Fraction", "hourly_value": 1.0
        }

    if interactive_cooking:
        # The cooking load starts OFF. At the 1 PM checkpoint, the EnergyPlus
        # Python actuator overrides this object's Electricity Rate [W].
        # All supplied electric power enters the zone as heat; this is an
        # intentionally simple cooking approximation, not an appliance model.
        schedule = "ME470 Cooking Baseline OFF"
        model.setdefault("Schedule:Constant", {})[schedule] = {
            "schedule_type_limits_name": "Fraction", "hourly_value": 0.0
        }
        model.setdefault("ElectricEquipment", {})[COOKING_EQUIPMENT_NAME] = {
            "zone_or_zonelist_or_space_or_spacelist_name": ZONE_NAME,
            "schedule_name": schedule,
            "design_level_calculation_method": "EquipmentLevel",
            "design_level": 1800.0,
            "fraction_latent": 0.0,
            "fraction_radiant": 0.2,
            "fraction_lost": 0.0,
            "end_use_subcategory": "Interactive Cooking",
        }
        # Optional but useful: recorded equipment power confirms that EnergyPlus
        # ACTUALLY applied the input rather than merely returning a UI choice.
        outputs = model.setdefault("Output:Variable", {})
        output_name = "ME470 Cooking Electricity Rate"
        outputs[output_name] = {
            "key_value": COOKING_EQUIPMENT_NAME,
            "variable_name": "Electric Equipment Electricity Rate",
            "reporting_frequency": "Timestep",
        }

    destination.write_text(json.dumps(model, indent=2), encoding="utf-8")


def analyze_result(csv_path, target, season):
    summary = parse_one_day_csv(csv_path)
    errors = []
    above_or_below = 0
    with csv_path.open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            actual = float(row[COL_INDOOR])
            errors.append(abs(actual - target))
            if abs(actual - target) > 0.5:
                above_or_below += 1
    summary.update({
        "target_c": target,
        "mean_absolute_tracking_error_c": sum(errors) / len(errors),
        "maximum_absolute_tracking_error_c": max(errors),
        "minutes_outside_0_5c_band": above_or_below,
    })
    return summary


def run_case(controller, location="Chicago", season="summer", occupants=4,
             desired_temp_c=None, engine=None, occupancy_checkpoint=None,
             simulation_day=None):
    if controller not in ("thermostat", "pid", "mpc"):
        raise ValueError("controller must be thermostat, pid, or mpc")
    if simulation_day is not None and (
        type(simulation_day) is not int or not 10 <= simulation_day <= 19
    ):
        raise ValueError("simulation_day must be a whole-number day from 10 to 19")

    if occupancy_checkpoint is not None and controller == "thermostat":
        raise ValueError("Interactive occupancy requires PID or MPC controller")

    target, model_path, weather_path = check_inputs(
        location, season, occupants, desired_temp_c
    )
    folder = RESULTS_ROOT / f"show_{controller}_{season}_{uuid.uuid4().hex[:8]}"
    output = folder / "output"
    output.mkdir(parents=True, exist_ok=True)
    scenario = folder / "scenario.epJSON"
    make_scenario(model_path, target, season, occupants, scenario, controller,
                  interactive_cooking=(occupancy_checkpoint is not None),
                  simulation_day=simulation_day)
    args = ["-w", str(weather_path), "-d", str(output), "-r", str(scenario)]
    commands = []

    if controller == "thermostat":
        done = subprocess.run(
            [str(ENERGYPLUS_EXE), *args], capture_output=True,
            text=True, errors="replace"
        )
        exit_code = done.returncode
    else:
        # Both PID and MPC must reuse the SAME Engine object.
        if engine is None:
            engine = get_shared_matlab_engine()
        engine.addpath(str(PROJECT_ROOT / "matlab" / "scripts"), nargout=0)
        matlab_function = (
            "me470_legacy_pid_step" if controller == "pid"
            else "me470_seasonal_mpc_step"
        )
        if not engine.which(matlab_function):
            raise RuntimeError(
                f"MATLAB cannot find matlab/scripts/{matlab_function}.m"
            )

        # Import the Python API from the EnergyPlus installation on Windows.
        home = ENERGYPLUS_EXE.parent
        sys.path.insert(0, str(home))
        dll_context = os.add_dll_directory(str(home)) if os.name == "nt" and hasattr(os, "add_dll_directory") else None
        try:
            from pyenergyplus.api import EnergyPlusAPI
            api = EnergyPlusAPI()
            state = api.state_manager.new_state()
            exchange = api.exchange
            errors = []
            handles = {}
            clock = 0
            current_command = float(target) if controller == "mpc" else 1.0
            last_command = current_command
            last_temperature = None
            thermostat_writes = 0
            thermostat_handle = -1
            integral = 0.0  # Degrees-C * minutes, PID accumulator
            previous_error = 0.0
            pid_duty = 0.0
            pid_on_slots = 0
            initialized = False

            exchange.request_variable(state, "Zone Mean Air Temperature", ZONE_NAME)
            exchange.request_variable(state, "Site Outdoor Air Drybulb Temperature", "Environment")
            exchange.request_variable(state, "Zone People Occupant Count", ZONE_NAME)

            def callback(s):
                nonlocal clock, current_command, last_command, last_temperature
                nonlocal integral, previous_error, pid_duty, pid_on_slots
                nonlocal initialized
                if errors or not exchange.api_data_fully_ready(s) or exchange.warmup_flag(s):
                    return
                try:
                    if not initialized:
                        if controller == "pid":
                            handles["actuator"] = exchange.get_actuator_handle(
                                s, "Schedule:Constant", "Schedule Value", ACTUATOR_SCHEDULE
                            )
                        for name, key, label in (
                            ("Zone Mean Air Temperature", ZONE_NAME, "indoor"),
                            ("Site Outdoor Air Drybulb Temperature", "Environment", "outdoor"),
                            ("Zone People Occupant Count", ZONE_NAME, "occupancy"),
                        ):
                            handles[label] = exchange.get_variable_handle(s, name, key)
                        if any(h == -1 for h in handles.values()):
                            data = exchange.list_available_api_data_csv(s)
                            diag = folder / "available_api_data.csv"
                            diag.write_bytes(data if isinstance(data, bytes) else str(data).encode())
                            raise RuntimeError(f"Missing handles {handles}. See {diag}")
                        initialized = True
                        print(f"{controller.upper()} actuator and sensors ready", flush=True)

                    if clock % CONTROL_INTERVAL_MIN == 0:
                        temp = exchange.get_variable_value(s, handles["indoor"])
                        outdoor = exchange.get_variable_value(s, handles["outdoor"])
                        occupied = exchange.get_variable_value(s, handles["occupancy"])

                        if controller == "pid":
                            # Conventional discrete PID calculated in MATLAB.
                            # Its continuous 0..1 output is turned into PTAC
                            # availability with a coarse 30-minute PWM window.
                            slot = (clock % PID_PWM_WINDOW_MIN) // CONTROL_INTERVAL_MIN
                            if slot == 0:
                                pid_duty, integral, previous_error = (
                                    engine.me470_legacy_pid_step(
                                        float(temp), float(target), season,
                                        float(integral), float(previous_error),
                                        nargout=3,
                                    )
                                )
                                pid_duty = max(0.0, min(1.0, float(pid_duty)))
                                integral = float(integral)
                                previous_error = float(previous_error)
                                pid_on_slots = min(
                                    PID_SLOTS_PER_WINDOW,
                                    int(pid_duty * PID_SLOTS_PER_WINDOW + 0.5),
                                )
                            # ON for the first N five-minute slots in the window.
                            current_command = 1.0 if slot < pid_on_slots else 0.0
                        else:
                            current_command = trained_mpc_step(
                                engine, indoor_c=float(temp),
                                outdoor_c=float(outdoor), target_c=float(target),
                                occupants=float(occupied),
                                previous_command_c=float(last_command),
                                season=season, minute=clock,
                                previous_indoor_c=last_temperature,
                                occupancy_checkpoint=occupancy_checkpoint,
                                location=location,
                            )
                            last_temperature = float(temp)
                            # MATLAB trained MPC returns a thermostat temperature in Celsius.
                            # Keep an additional safety bound in Python.
                            physical_low, physical_high = (
                                (22.0, 30.0) if season == "summer" else (18.0, 24.0)
                            )
                            command_low = max(physical_low, target - 1.0)
                            command_high = min(physical_high, target + 1.0)
                            current_command = max(
                                command_low, min(command_high, current_command)
                            )

                        commands.append({
                            "time_minutes": clock,
                            "indoor_c": temp,
                            "outdoor_c": outdoor,
                            "occupants": occupied,
                            "enable_command": (
                                int(current_command) if controller == "pid" else ""
                            ),
                            "thermostat_command_c": (
                                round(current_command, 3) if controller == "mpc" else ""
                            ),
                            "pid_duty_fraction": (
                                round(pid_duty, 4) if controller == "pid" else ""
                            ),
                        })
                        last_command = current_command
                    if controller == "pid":
                        exchange.set_actuator_value(s, handles["actuator"], current_command)
                    clock += 1
                except Exception as exc:
                    errors.append(str(exc))

            # Register occupancy first so the 1 PM visitor decision is applied
            # before the zone heat balance and before the controller callback.
            occupancy_callback = None
            if occupancy_checkpoint is not None:
                occupancy_callback = register_occupancy_callback(
                    api, state, occupancy_checkpoint, errors,
                )

            api.runtime.callback_begin_zone_timestep_before_init_heat_balance(state, callback)

            if controller == "mpc":
                # Separate callback matters: EnergyPlus may have multiple
                # SYSTEM time steps per ZONE time step. Reapply the most recent
                # MATLAB command before HVAC prediction, but do NOT call
                # MATLAB or increment the controller clock here.
                thermostat_type = (
                    "Cooling Setpoint" if season == "summer" else "Heating Setpoint"
                )

                def apply_thermostat_setpoint(s):
                    nonlocal thermostat_writes, thermostat_handle
                    if errors or not exchange.api_data_fully_ready(s) or exchange.warmup_flag(s):
                        return
                    try:
                        if exchange.kind_of_sim(s) != 3:
                            return
                        if thermostat_handle == -1:
                            thermostat_handle = exchange.get_actuator_handle(
                                s, "Zone Temperature Control", thermostat_type, ZONE_NAME
                            )
                            if thermostat_handle == -1:
                                diag = folder / "available_thermostat_api_data.csv"
                                raw = exchange.list_available_api_data_csv(s)
                                diag.write_bytes(raw if isinstance(raw, bytes) else str(raw).encode())
                                raise RuntimeError(
                                    f"Missing thermostat actuator {thermostat_type} for {ZONE_NAME}; "
                                    f"see {diag}"
                                )
                            print(f"MPC thermostat actuator ready: {thermostat_type}", flush=True)
                        exchange.set_actuator_value(s, thermostat_handle, float(current_command))
                        thermostat_writes += 1
                    except Exception as exc:
                        errors.append(f"Thermostat callback failed: {exc}")

                api.runtime.callback_begin_system_timestep_before_predictor(
                    state, apply_thermostat_setpoint
                )

            try:
                exit_code = api.runtime.run_energyplus(state, args)
            finally:
                api.state_manager.delete_state(state)
            if errors:
                raise RuntimeError("Control callback failed: " + errors[0])
            if not initialized:
                raise RuntimeError("EnergyPlus completed without initializing controller")
            if controller == "mpc" and thermostat_writes == 0:
                raise RuntimeError("No continuous thermostat actuator commands were applied")
        finally:
            if dll_context is not None:
                dll_context.close()

    csv_path = output / "eplusout.csv"
    if exit_code != 0 or not csv_path.is_file():
        err = output / "eplusout.err"
        detail = err.read_text(errors="replace")[-3000:] if err.exists() else "No EnergyPlus error file"
        raise RuntimeError(f"EnergyPlus failed (exit={exit_code}): {detail}")

    if commands:
        with (folder / "control_commands.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(commands[0]))
            writer.writeheader()
            writer.writerows(commands)

    return {
        "controller": controller,
        "season": season,
        "simulated_day": (
            f'{"July" if season == "summer" else "December"} {simulation_day}'
            if simulation_day is not None else SEASON_DATES[season]
        ),
        "location": location,
        "occupants_selected": occupants,
        "desired_temp_c": target,
        "actuator": (
            "PTAC availability" if controller == "pid" else
            "Zone thermostat heating/cooling setpoint" if controller == "mpc" else
            "built-in thermostat"
        ),
        "control_strategy": (
            "MATLAB fixed-gain PID, 30-minute PWM supervision"
            if controller == "pid" else
            "MATLAB trained stable-v3 predictive MPC, 60-minute horizon, 5-minute updates; Chicago only"
            if controller == "mpc" else "EnergyPlus built-in thermostat"
        ),
        "csv_path": str(csv_path),
        "control_commands_path": str(folder / "control_commands.csv") if commands else None,
        "control_commands": len(commands),
        **analyze_result(csv_path, target, season),
    }


def compare_controllers(location="Chicago", season="summer", occupants=4, desired_temp_c=None):
    # Whole comparison is serialized to avoid overlapping EnergyPlus runs.
    with SIMULATION_LOCK:
        engine = get_shared_matlab_engine()
        pid = run_case("pid", location, season, occupants, desired_temp_c, engine=engine)
        mpc = run_case("mpc", location, season, occupants, desired_temp_c, engine=engine)
    pid_e = pid["total_hvac_energy_kwh"]
    mpc_e = mpc["total_hvac_energy_kwh"]
    return {
        "scenario": {
            "location": location, "season": season,
            "simulated_day": SEASON_DATES[season],
            "occupants": occupants, "desired_temp_c": pid["desired_temp_c"],
        },
        "pid": pid,
        "mpc": mpc,
        "comparison": {
            "energy_savings_kwh_pid_minus_mpc": pid_e - mpc_e,
            "energy_savings_percent": 100 * (pid_e - mpc_e) / pid_e if pid_e else None,
            "tracking_mae_difference_c_mpc_minus_pid": (
                mpc["mean_absolute_tracking_error_c"] - pid["mean_absolute_tracking_error_c"]
            ),
        },
        "warning": (
            "PID remains fixed-gain, 30-minute PWM ON/OFF availability. "
            "The MPC branch uses a Chicago-trained stable-v3 predictive "
            "thermostat-setpoint optimizer. Energy savings are not yet "
            "established; PID and MPC have different control authority."
        ),
    }
