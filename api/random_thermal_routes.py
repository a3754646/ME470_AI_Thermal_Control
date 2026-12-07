"""Single randomized PID/MPC comparison from Swagger; no interactive pause."""
import logging
import secrets
from argparse import Namespace
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from api.random_thermal_loads import run, SimulationBusyError

router = APIRouter(prefix="/simulation/random", tags=["Random Thermal Loads"])


class RandomRequest(BaseModel):
    season: Literal["summer", "winter"]
    location: Literal["Chicago", "Houston", "Los Angeles", "New York"] = "Chicago"
    desired_temp_c: Optional[float] = Field(default=None, description="Default: 24 C summer / 22 C winter. Summer 22–30 C; winter 18–24 C.")
    seed: Optional[int] = Field(default=None, description="Leave null for a new random scenario; reuse a returned seed to reproduce it.")


@router.post("/run")
def run_random(request: RandomRequest, http_request: Request):
    """Run PID and the currently installed MPC branch on the same random day and loads. Returns plot links after both runs finish."""
    from api.energyplus_adapter import RESULTS_ROOT
    seed = request.seed if request.seed is not None else secrets.randbits(32)
    args = Namespace(season=request.season, location=request.location,
                     target=request.desired_temp_c, seed=seed, runs=1,
                     day=None, event_hour=None, occupants=None, guests=None,
                     cooking=None, dry_run=False)
    try:
        result = run(args, fail_if_busy=True)
    except SimulationBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logging.exception("Random thermal load simulation failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    case = result["cases"][0]
    def url(path):
        return str(http_request.url_for("results", path=path.relative_to(RESULTS_ROOT).as_posix())) if path.is_file() else None
    folder = case["folder"]
    return {"status": "completed", "seed": seed,
            "scenario": case["scenario"], "comparison": case["comparison"],
            "plots": {"temperature_plot_url": url(folder / "temperature.png"),
                      "energy_plot_url": url(folder / "energy.png"),
                      "combined_plot_url": url(folder / "comparison.png")},
            "summary_csv_url": url(result["folder"] / "summary.csv"),
            "plot_error": case["plot_error"]}
