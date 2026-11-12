"""API endpoints for the ME 470 trade-show simulation."""
import logging
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from api.tradeshow_simulation import (
    SIMULATION_LOCK, WEATHER_FILES, SEASON_DATES, run_case, compare_controllers
)

from pathlib import Path
import json
import uuid
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt

energyplus_router = APIRouter(prefix="/energyplus", tags=["EnergyPlus"])
comparison_router = APIRouter(prefix="/simulation", tags=["Controller Comparison"])


class ScenarioRequest(BaseModel):
    location: Literal["Chicago", "Houston", "Los Angeles", "New York"] = "Chicago"
    season: Literal["summer", "winter"] = "summer"
    occupants: int = Field(default=4, ge=0, le=10)
    desired_temp_c: float | None = Field(
        default=None,
        description="Celsius. Defaults: summer 24, winter 22. Summer range 22-30; winter 18-24."
    )

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PLOT_ROOT = PROJECT_ROOT / "energyplus" / "results" / "api_plots"
PLOT_ROOT.mkdir(parents=True, exist_ok=True)


def create_comparison_plots(result: dict) -> dict:
    scenario = result["scenario"]
    pid = result["pid"]
    mpc = result["mpc"]

    folder = PLOT_ROOT / f"{scenario['season']}_{uuid.uuid4().hex[:8]}"
    folder.mkdir(parents=True, exist_ok=True)

    # Save raw JSON too
    json_path = folder / "comparison_result.json"
    json_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    # ---------- Temperature plot ----------
    pid_graph = pid["graph"]
    mpc_graph = mpc["graph"]

    time_hours = [row["time_minutes"] / 60.0 for row in pid_graph]
    pid_temp = [row["indoor_c"] for row in pid_graph]
    mpc_temp = [row["indoor_c"] for row in mpc_graph]
    outdoor_temp = [row["outdoor_c"] for row in pid_graph]
    setpoint = scenario["desired_temp_c"]

    plt.figure(figsize=(10, 5))
    plt.plot(time_hours, pid_temp, label="PID Indoor")
    plt.plot(time_hours, mpc_temp, label="MPC Indoor")
    plt.plot(time_hours, outdoor_temp, linestyle="--", label="Outdoor Temp")
    plt.axhline(setpoint, linestyle=":", label=f"Setpoint ({setpoint}°C)")

    plt.xlabel("Time (hours)")
    plt.ylabel("Temperature (°C)")
    plt.title(
        f"Temperature Comparison - {scenario['location']} / {scenario['season'].title()}"
    )
    plt.xlim(0, 24)
    plt.xticks(range(0, 25, 2))
    plt.legend()
    plt.grid(True)
    plt.tight_layout()

    temp_path = folder / "temperature_comparison.png"
    plt.savefig(temp_path, dpi=150)
    plt.close()

    # ---------- Energy plot ----------
    pid_energy = [row["cumulative_energy_kwh"] for row in pid_graph]
    mpc_energy = [row["cumulative_energy_kwh"] for row in mpc_graph]

    plt.figure(figsize=(10, 5))
    plt.plot(time_hours, pid_energy, label="PID")
    plt.plot(time_hours, mpc_energy, label="MPC")
    plt.xlabel("Time (hours)")
    plt.ylabel("Cumulative HVAC Energy (kWh)")
    plt.title(
        f"Energy Comparison - {scenario['location']} / {scenario['season'].title()}"
    )
    plt.legend()
    plt.grid(True)
    plt.tight_layout()

    energy_path = folder / "energy_comparison.png"
    plt.savefig(energy_path, dpi=150)
    plt.close()


    # ---------- Outdoor temperature plot ----------
    outdoor_temp = [row["outdoor_c"] for row in pid_graph]

    plt.figure(figsize=(10, 5))

    plt.plot(
        time_hours,
        outdoor_temp,
        label="Outdoor Temperature",
        color="darkorange",
        linewidth=2
    )

    plt.xlabel("Time (hours)")
    plt.ylabel("Outdoor Temperature (°C)")
    plt.title(
        f"Outdoor Temperature - "
        f"{scenario['location']} / {scenario['season'].title()}"
    )

    plt.xlim(0, 24)
    plt.xticks(range(0, 25, 2))
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()

    outdoor_path = folder / "outdoor_temperature.png"
    plt.savefig(outdoor_path, dpi=150)
    plt.close()

    return {
        "folder": str(folder),
        "json_path": str(json_path),
        "temperature_plot_path": str(temp_path),
        "energy_plot_path": str(energy_path),
        "temperature_plot_url": (
            f"/results/api_plots/{folder.name}/temperature_comparison.png"
        ),
        "energy_plot_url": (
            f"/results/api_plots/{folder.name}/energy_comparison.png"
        ),
        "json_url": (
            f"/results/api_plots/{folder.name}/comparison_result.json"
        ),
    }


@energyplus_router.get("/locations")
def available_locations():
    return {"locations": list(WEATHER_FILES)}


@energyplus_router.get("/seasons")
def available_seasons():
    return {"seasons": SEASON_DATES}


@energyplus_router.post("/run", include_in_schema=False)
def run_thermostat(request: ScenarioRequest):
    """One day using EnergyPlus built-in thermostat; NOT PID."""
    try:
        with SIMULATION_LOCK:
            return run_case("thermostat", **request.model_dump())
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logging.exception("EnergyPlus thermostat run failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@comparison_router.post("/compare")
def compare(request: ScenarioRequest):
    """Two one-day simulations: binary PID baseline vs binary MATLAB MPC."""
    try:
        return compare_controllers(**request.model_dump())
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logging.exception("EnergyPlus PID/MPC comparison failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc

# Keep api/server.py unchanged: it already imports `router`.
router = APIRouter()
router.include_router(energyplus_router)
router.include_router(comparison_router)

@comparison_router.post("/compare/plots")
def compare_with_plots(request: ScenarioRequest):
    """Run PID and MPC, then generate PNG graphs."""
    try:
        result = compare_controllers(**request.model_dump())
        plot_info = create_comparison_plots(result)

        return {
            "scenario": result["scenario"],
            "pid_summary": {
                "total_hvac_energy_kwh": result["pid"]["total_hvac_energy_kwh"],
                "mean_absolute_tracking_error_c": result["pid"]["mean_absolute_tracking_error_c"],
                "maximum_absolute_tracking_error_c": result["pid"]["maximum_absolute_tracking_error_c"],
            },
            "mpc_summary": {
                "total_hvac_energy_kwh": result["mpc"]["total_hvac_energy_kwh"],
                "mean_absolute_tracking_error_c": result["mpc"]["mean_absolute_tracking_error_c"],
                "maximum_absolute_tracking_error_c": result["mpc"]["maximum_absolute_tracking_error_c"],
            },
            "comparison": result["comparison"],
            "plots": plot_info,
        }

    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logging.exception("Comparison plot generation failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc