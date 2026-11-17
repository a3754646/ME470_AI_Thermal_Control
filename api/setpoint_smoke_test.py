"""ME470: isolated EnergyPlus thermostat-actuator smoke test.

From the project ROOT (not ui/):
    python -m api.setpoint_smoke_test --season summer --day 15
    python -m api.setpoint_smoke_test --season winter --day 15

No MATLAB, FastAPI or UI required. Does not alter the existing PID/MPC code.
Run while the live demo/backend is stopped: EnergyPlus runs should not overlap.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import uuid
from pathlib import Path

from api.energyplus_adapter import (
    ENERGYPLUS_EXE, RESULTS_ROOT, COL_INDOOR, parse_one_day_csv,
)
from api.tradeshow_simulation import (
    ZONE_NAME, check_inputs, make_scenario,
)


def run_fixed_setpoint(*, location: str, season: str, day: int,
                       occupants: int, setpoint_c: float) -> dict:
    """One weather day with constant *actuated* zone thermostat setpoint."""
    nominal_target = 24.0 if season == 'summer' else 22.0
    _, model, weather = check_inputs(location, season, occupants, nominal_target)
    results = RESULTS_ROOT / ('setpoint_test_' + season + '_' + str(setpoint_c).replace('.', 'p') + '_' + uuid.uuid4().hex[:8])
    output = results / 'output'
    output.mkdir(parents=True, exist_ok=True)
    scenario = results / 'scenario.epJSON'

    # IMPORTANT: controller='thermostat' preserves the PTAC's ALWAYS ON
    # *availability* schedule. We vary only its zone thermostat setpoint.
    make_scenario(model, nominal_target, season, occupants, scenario,
                  controller='thermostat', interactive_cooking=False,
                  simulation_day=day)

    energyplus_home = ENERGYPLUS_EXE.parent
    if str(energyplus_home) not in sys.path:
        sys.path.insert(0, str(energyplus_home))
    dll_context = (os.add_dll_directory(str(energyplus_home))
                   if os.name == 'nt' and hasattr(os, 'add_dll_directory') else None)
    try:
        from pyenergyplus.api import EnergyPlusAPI
        api = EnergyPlusAPI()
        state = api.state_manager.new_state()
        x = api.exchange
        control_type = 'Cooling Setpoint' if season == 'summer' else 'Heating Setpoint'
        handle = -1
        error_messages: list[str] = []
        writes = 0

        def control(s):
            nonlocal handle, writes
            if error_messages or not x.api_data_fully_ready(s) or x.warmup_flag(s):
                return
            try:
                # Restrict to weather-file run, not design/sizing periods.
                if x.kind_of_sim(s) != 3:
                    return
                if handle == -1:
                    handle = x.get_actuator_handle(
                        s, 'Zone Temperature Control', control_type, ZONE_NAME
                    )
                    if handle == -1:
                        raw = x.list_available_api_data_csv(s)
                        diagnostic = results / 'available_api_data.csv'
                        diagnostic.write_bytes(raw if isinstance(raw, bytes) else str(raw).encode())
                        raise RuntimeError(
                            f'Missing thermostat actuator: {control_type} / {ZONE_NAME}. '
                            f'Inspect {diagnostic}'
                        )
                    print(f'  Found actuator: {control_type} / {ZONE_NAME}', flush=True)

                # Re-apply whenever called because the thermostat manager
                # may update its own scheduled control values.
                x.set_actuator_value(s, handle, float(setpoint_c))
                writes += 1
            except Exception as exc:
                error_messages.append(str(exc))

        # Before the zone-load predictor: HVAC calculations can see the setpoint.
        api.runtime.callback_begin_system_timestep_before_predictor(state, control)
        args = ['-w', str(weather), '-d', str(output), '-r', str(scenario)]
        try:
            exit_code = api.runtime.run_energyplus(state, args)
        finally:
            api.state_manager.delete_state(state)

        if error_messages:
            raise RuntimeError('Controller callback failed: ' + error_messages[0])
        if handle == -1 or not writes:
            raise RuntimeError('Thermostat actuator was never applied')
        if exit_code:
            err = output / 'eplusout.err'
            detail = err.read_text(errors='replace')[-2000:] if err.exists() else ''
            raise RuntimeError(f'EnergyPlus exit code {exit_code}: {detail}')
    finally:
        if dll_context is not None:
            dll_context.close()

    csv_path = output / 'eplusout.csv'
    if not csv_path.is_file():
        raise FileNotFoundError(f'Output CSV missing: {csv_path}')
    results_summary = parse_one_day_csv(csv_path)
    key = ('ZONE ONE:Zone Thermostat Cooling Setpoint Temperature [C](TimeStep)'
           if season == 'summer' else
           'ZONE ONE:Zone Thermostat Heating Setpoint Temperature [C](TimeStep)')
    controlled: list[float] = []
    indoor: list[float] = []
    with csv_path.open('r', encoding='utf-8-sig', newline='') as file:
        reader = csv.DictReader(file)
        if key not in (reader.fieldnames or []):
            raise RuntimeError(
                f'Missing reported thermostat setpoint {key!r}. '\
                'Check Output:Variable in D06 model and the output CSV headers.'
            )
        for row in reader:
            controlled.append(float(row[key]))
            indoor.append(float(row[COL_INDOOR]))
    # The model already reports effective thermostat setpoint. Check whether
    # EnergyPlus actually adopted the commanded value instead of assuming so.
    effective_match_fraction = sum(abs(v - setpoint_c) <= 0.05 for v in controlled) / len(controlled)
    return {
        'setpoint_command_c': setpoint_c,
        'effective_setpoint_min_c': min(controlled),
        'effective_setpoint_max_c': max(controlled),
        'effective_setpoint_match_percent': round(effective_match_fraction * 100, 1),
        'indoor_temp_min_c': round(min(indoor), 3),
        'indoor_temp_max_c': round(max(indoor), 3),
        'hvac_energy_kwh': round(results_summary['total_hvac_energy_kwh'], 4),
        'actuator_writes': writes,
        'output_csv': str(csv_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description='ME470 continuous thermostat-setpoint actuator test')
    parser.add_argument('--season', choices=['summer', 'winter'], default='summer')
    parser.add_argument('--location', choices=['Chicago', 'Houston', 'Los Angeles', 'New York'], default='Chicago')
    parser.add_argument('--day', type=int, default=15, choices=range(10, 20), metavar='{10..19}')
    parser.add_argument('--occupants', type=int, choices=range(0, 11), default=2)
    args = parser.parse_args()

    # Two fixed setpoints, NOT an MPC algorithm. Identical model, day, weather,
    # and occupancy in both runs. Only the actuator command is different.
    setpoints = (23.0, 27.0) if args.season == 'summer' else (19.0, 23.0)
    print(f'EnergyPlus actuator smoke test: {args.location}, {args.season}, day {args.day}')
    print('Not connected to UI/MATLAB; existing files and code are untouched.\n')
    summaries = []
    for u in setpoints:
        print(f'Running {args.season} with thermostat command {u:g} C...', flush=True)
        result = run_fixed_setpoint(location=args.location, season=args.season,
                                    day=args.day, occupants=args.occupants,
                                    setpoint_c=u)
        summaries.append(result)
        for name in ('effective_setpoint_min_c', 'effective_setpoint_max_c',
                     'effective_setpoint_match_percent', 'hvac_energy_kwh',
                     'indoor_temp_min_c', 'indoor_temp_max_c', 'output_csv'):
            print(f'  {name}: {result[name]}')
        print()
    print('HVAC energy difference (second minus first), kWh:',
          round(summaries[1]['hvac_energy_kwh'] - summaries[0]['hvac_energy_kwh'], 4))
    if any(r['effective_setpoint_match_percent'] < 95 for r in summaries):
        print('WARNING: Reported thermostat setpoint does not consistently match the command. '
              'Check actuator timing / results BEFORE integrating an MPC.')
    elif abs(summaries[1]['hvac_energy_kwh'] - summaries[0]['hvac_energy_kwh']) < 0.01:
        print('WARNING: Setpoints were applied but HVAC energy barely changed. '
              'Inspect the weather, thermostat deadband and indoor trajectory.')
    else:
        print('PASS: EnergyPlus reports the requested setpoints and a measurable HVAC response.')


if __name__ == '__main__':
    main()
