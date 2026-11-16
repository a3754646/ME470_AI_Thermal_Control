"""ME 470 -- Phase 1: run a one-day EnergyPlus scenario from Python.

This is a read-only integration test: it edits occupancy BEFORE the run,
lets EnergyPlus use its current thermostat, then parses the resulting CSV.
It is not yet a closed-loop PID/MPC adapter.

From the project root:
    python api/energyplus_adapter.py --occupants 4
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
import os
import sys

ENERGYPLUS_EXE = Path(
    os.environ.get(
        "ENERGYPLUS_EXE",
        "/Applications/EnergyPlus-26-2-0/energyplus"
        if sys.platform == "darwin"
        else r"C:\EnergyPlusV26-2-0\energyplus.exe"
    )
)

BASE_MODEL = PROJECT_ROOT / "energyplus" / "epJSON" / "D06_Summer.epJSON"
WEATHER_FILE = (
    PROJECT_ROOT
    / "energyplus"
    / "Weather_EPW"
    / "USA_IL_Chicago-OHare.Intl.AP.725300_TMY3.epw"
)

WEATHER_FILES = {
    "Chicago": WEATHER_FILE,

    "Houston": WEATHER_FILE.parent /
        "USA_TX_Houston-Bush.Intercontinental.AP.722430_TMY3.epw",

    "Los Angeles": WEATHER_FILE.parent /
        "USA_CA_Los.Angeles.Intl.AP.722950_TMY3.epw",

    "New York": WEATHER_FILE.parent /
        "USA_NY_New.York-J.F.Kennedy.Intl.AP.744860_TMY3.epw",
}

RESULTS_ROOT = PROJECT_ROOT / "energyplus" / "results"

# Column names verified against the D06_Summer EnergyPlus CSV.
COL_INDOOR = "ZONE ONE:Zone Mean Air Temperature [C](TimeStep)"
COL_OUTDOOR = "Environment:Site Outdoor Air Drybulb Temperature [C](TimeStep)"
COL_OCCUPANCY = "ZONE ONE:Zone People Occupant Count [](TimeStep)"
COL_COOLING_POWER = "ROOM DX COOLING COIL:Cooling Coil Electricity Rate [W](TimeStep)"
COL_HEATING_POWER = "ROOM ELECTRIC HEATING COIL:Heating Coil Electricity Rate [W](TimeStep)"
COL_FAN_POWER = "ROOM SUPPLY FAN:Fan Electricity Rate [W](TimeStep)"

def create_scenario(
    occupants: int,
    destination: Path,
    desired_temp_c: float = 24.0
) -> None:

    if not 0 <= occupants <= 10:
        raise ValueError("Occupants must be between 0 and 10.")

    if not 22 <= desired_temp_c <= 30:
        raise ValueError(
            "Desired temperature must be between 22 and 30 C."
        )

    building = json.loads(
        BASE_MODEL.read_text(encoding="utf-8-sig")
    )

    # Set the number of occupants.
    building["People"]["Scenario Occupants"][
        "number_of_people"
    ] = occupants

    # Change the summer cooling setpoint.
    building["Schedule:Compact"]["Cooling Setpoint Schedule"][
        "data"
    ][-1]["field"] = float(desired_temp_c)

    destination.write_text(
        json.dumps(building, indent=2),
        encoding="utf-8"
    )

def parse_one_day_csv(csv_path: Path) -> dict:
    """Aggregate 1-minute rates to 5-minute graph samples."""
    with csv_path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        required = [
            COL_INDOOR, COL_OUTDOOR, COL_OCCUPANCY,
            COL_COOLING_POWER, COL_HEATING_POWER, COL_FAN_POWER,
        ]
        missing = [col for col in required if col not in (reader.fieldnames or [])]
        if missing:
            raise RuntimeError(f"Missing EnergyPlus output columns: {missing}")
        records = list(reader)

    # D06 uses Timestep,60, i.e. one zone timestep per minute.
    if len(records) != 1440:
        raise RuntimeError(
            f"Expected 1440 one-minute rows for one day; got {len(records)}. "
            "Check the RunPeriod, output frequency, and Timestep fields."
        )

    def number(row: dict, col: str) -> float:
        return float(row[col])

    total_joules = 0.0
    graph = []
    for start in range(0, len(records), 5):
        window = records[start : start + 5]
        powers = [
            number(r, COL_COOLING_POWER)
            + number(r, COL_HEATING_POWER)
            + number(r, COL_FAN_POWER)
            for r in window
        ]
        # EnergyPlus columns above are rates [W], one rate per 60-second interval.
        total_joules += sum(power * 60.0 for power in powers)
        last = window[-1]
        graph.append(
            {
                "time_minutes": start + len(window),
                "indoor_c": number(last, COL_INDOOR),
                "outdoor_c": number(last, COL_OUTDOOR),
                "actual_occupants": number(last, COL_OCCUPANCY),
                "hvac_power_w": sum(powers) / len(powers),
                "cumulative_energy_kwh": total_joules / 3_600_000.0,
            }
        )

    indoor = [number(r, COL_INDOOR) for r in records]


    return {
        "samples_one_minute": len(records),
        "samples_five_minutes": len(graph),
        "indoor_min_c": min(indoor),
        "indoor_max_c": max(indoor),
        "total_hvac_energy_kwh": total_joules / 3_600_000.0,
        "graph": graph,
    }


def run_one_day(
    occupants: int = 4,
    desired_temp_c: float = 24.0,
    location: str = "Chicago"
) -> dict:
    
    if location not in WEATHER_FILES:
        raise ValueError(
            f"Unsupported location: {location}"
        )

    selected_weather = WEATHER_FILES[location]

    if not ENERGYPLUS_EXE.is_file():
        raise FileNotFoundError(
            f"EnergyPlus not found: {ENERGYPLUS_EXE}"
        )

    if not BASE_MODEL.is_file():
        raise FileNotFoundError(
            f"Building model not found: {BASE_MODEL}"
        )

    if not selected_weather.is_file():
        raise FileNotFoundError(
            f"Weather file missing: {selected_weather}"
        )

    if selected_weather.stat().st_size < 100_000:
        raise ValueError(
            f"Weather file appears incomplete: {selected_weather}"
        )

    with selected_weather.open("rb") as f:
        if not f.read(9).upper().startswith(b"LOCATION,"):
            raise ValueError(
                f"Invalid EPW file: {selected_weather}"
            )

    run_dir = RESULTS_ROOT / (
        f"occupants_{occupants}_{uuid.uuid4().hex[:8]}"
    )
    output_dir = run_dir / "output"
    output_dir.mkdir(parents=True)

    scenario_path = run_dir / "scenario.epJSON"
    create_scenario(occupants, scenario_path, desired_temp_c)

    command = [
        str(ENERGYPLUS_EXE),
        "-w", str(selected_weather),
        "-d", str(output_dir),
        "-r",
        str(scenario_path),
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        errors="replace"
    )

    csv_path = output_dir / "eplusout.csv"

    if result.returncode != 0 or not csv_path.is_file():
        error_path = output_dir / "eplusout.err"
        log = (
            error_path.read_text(errors="replace")
            if error_path.exists()
            else result.stderr
        )
        raise RuntimeError(
            f"EnergyPlus failed: {result.returncode}\n"
            f"{log[-5000:]}"
        )

    summary = parse_one_day_csv(csv_path)

    return {
        "occupants_selected": occupants,
        "desired_temp_c": desired_temp_c,
        "location": location,
        "controller": "energyplus_builtin_thermostat",
        "csv_path": str(csv_path),
        **summary,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--occupants",
        type=int,
        default=4
    )
    args = parser.parse_args()

    print(
        f"Starting EnergyPlus test with "
        f"{args.occupants} occupants...",
        flush=True
    )

    result = run_one_day(args.occupants)

    print(json.dumps(
        {
            k: v for k, v in result.items()
            if k != "graph"
        },
        indent=2
    ))

    print(
        "First graph sample:",
        result["graph"][0]
    )
