"""Safely connect the existing continuous-setpoint runner to the trained MPC.

Run from project root: python -m experiments.install_trained_mpc
Only edits api/tradeshow_simulation.py, with a timestamped backup.
Fails without changing files if the runner does not match expected bridge code.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNNER = PROJECT_ROOT / "api" / "tradeshow_simulation.py"

OLD_CALL = '''current_command = float(engine.me470_seasonal_mpc_step(
                                float(temp), float(outdoor), float(target),
                                float(occupied), float(last_command), season,
                                nargout=1
                            ))'''
NEW_CALL = '''current_command = trained_mpc_step(
                                engine, indoor_c=float(temp),
                                outdoor_c=float(outdoor), target_c=float(target),
                                occupants=float(occupied),
                                previous_command_c=float(last_command),
                                season=season, minute=clock,
                                previous_indoor_c=last_temperature,
                                occupancy_checkpoint=occupancy_checkpoint,
                                location=location,
                            )
                            last_temperature = float(temp)'''


def main():
    if not RUNNER.is_file():
        raise FileNotFoundError(f"Run from a ME470 project containing {RUNNER}")
    content = RUNNER.read_text(encoding="utf-8")
    if 'from api.trained_mpc_bridge import trained_mpc_step' in content:
        print('Already installed. No changes made.')
        return
    for needle in (
        OLD_CALL,
        'last_command = current_command\n            thermostat_writes = 0',
        'nonlocal clock, current_command, last_command',
        'thermostat_command_c',
        'MPC thermostat actuator ready',
        'SIMULATION_LOCK = Lock()',
    ):
        if content.count(needle) != 1:
            raise RuntimeError(
                f'Expected exactly one occurrence of {needle[:75]!r}; '
                'your code differs from the continuous bridge version. '
                'No file was changed. Make the edits manually from README.'
            )
    content = content.replace(
        'SIMULATION_LOCK = Lock()',
        'from api.trained_mpc_bridge import trained_mpc_step\n\nSIMULATION_LOCK = Lock()', 1,
    )
    content = content.replace(
        'last_command = current_command\n            thermostat_writes = 0',
        'last_command = current_command\n            last_temperature = None\n            thermostat_writes = 0', 1,
    )
    content = content.replace(
        'nonlocal clock, current_command, last_command',
        'nonlocal clock, current_command, last_command, last_temperature', 1,
    )
    content = content.replace(OLD_CALL, NEW_CALL, 1)
    content = content.replace(
        'MATLAB temporary continuous-setpoint supervisory policy, 5-minute updates; not trained MPC',
        'MATLAB trained stable-v3 predictive MPC, 60-minute horizon, 5-minute updates; Chicago only',
    )
    content = content.replace(
        '# MATLAB now returns a temperature in Celsius.\n'
        '                            # Keep commands near the user\'s target during the\n'
        '                            # bridge test; the trained MPC will later choose\n'
        '                            # optimal values using a learned thermal model.',
        '# MATLAB trained MPC returns a thermostat temperature in Celsius.\n'
        '                            # Keep an additional safety bound in Python.',
    )
    content = content.replace(
        '"The MPC branch currently tests continuous thermostat-setpoint "\n'
        '            "supervision using a temporary MATLAB feedback policy; it is NOT "\n'
        '            "yet the trained predictive controller. Neither directly controls "\n'
        '            "compressor speed or heating capacity."',
        '"The MPC branch uses a Chicago-trained stable-v3 predictive "\n'
        '            "thermostat-setpoint optimizer. Energy savings are not yet "\n'
        '            "established; PID and MPC have different control authority."',
    )
    # Validate Python syntax BEFORE writing any files.
    compile(content, str(RUNNER), 'exec')
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup = RUNNER.with_name(f'tradeshow_simulation.backup_before_trained_mpc_{stamp}.py')
    backup.write_text(RUNNER.read_text(encoding='utf-8'), encoding='utf-8')
    RUNNER.write_text(content, encoding='utf-8')
    print('Installed trained MPC bridge in:', RUNNER)
    print('Backup saved to:', backup)
    print('Restart MATLAB function cache and FastAPI after testing.')


if __name__ == '__main__':
    main()
