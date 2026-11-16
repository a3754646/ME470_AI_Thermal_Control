"""Non-blocking API for a 1 PM occupancy-change demonstration.

Demo limitation: one interactive session per Uvicorn process. Run with
one server worker. Use POST /simulation/interactive/start, then poll status,
invite guests when paused, and GET result when complete.
"""
from __future__ import annotations

import logging
from secrets import choice
from threading import Lock, Thread
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from api.interactive_occupancy import (
    COOKING_WATTS, COOKING_END_HOUR, OccupancyCheckpoint,
)
from api.tradeshow_simulation import (
    SIMULATION_LOCK, check_inputs, get_shared_matlab_engine, run_case,
)

router = APIRouter(prefix="/simulation/interactive", tags=["Interactive Occupancy"])


class StartRequest(BaseModel):
    location: Literal["Chicago", "Houston", "Los Angeles", "New York"] = "Chicago"
    season: Literal["summer", "winter"] = "summer"
    desired_temp_c: float | None = Field(default=None)
    starting_occupants: Literal[1, 2] = Field(
        default=2, description="Initial occupants before the 1 PM checkpoint"
    )


class InviteRequest(BaseModel):
    guests: Literal[0, 2, 4] = Field(
        description="Additional people at 1 PM; added to selected starting occupancy"
    )
    cooking: Literal["skip", "light", "heavy"] = Field(
        default="skip",
        description="Cooking begins at 1 PM and ends at 3 PM",
    )


class Job:
    def __init__(self, scenario: dict, starting_people: int):
        self.id = uuid4().hex[:8]
        self.scenario = scenario
        self.checkpoint = OccupancyCheckpoint(starting_people=starting_people)
        self.phase = "running_pid"
        self.result = None
        self.error = None


_job_lock = Lock()
_job: Job | None = None
# Avoid selecting the exact same day twice consecutively within each season.
# Resets when the FastAPI process restarts.
_last_day = {"summer": None, "winter": None}


def selected_date(scenario: dict) -> str:
    month = "July" if scenario["season"] == "summer" else "December"
    return f'{month} {scenario["simulation_day"]}'


def current_job():
    with _job_lock:
        if _job is None:
            raise HTTPException(status_code=404, detail="No interactive simulation has started")
        return _job


def make_result(pid, mpc, scenario, guests, cooking, starting_people):
    pid_kwh = pid["total_hvac_energy_kwh"]
    mpc_kwh = mpc["total_hvac_energy_kwh"]
    return {
        "scenario": {
            **scenario, "occupants": starting_people,
            "simulated_day": pid["simulated_day"],
            "desired_temp_c": pid["desired_temp_c"],
        },
        "occupancy_event": {
            "time_minutes": 780, "starting_occupants": starting_people,
            "invited_guests": guests, "total_after_1pm": starting_people + guests,
        },
        "cooking_event": {
            "start_time_minutes": 780,
            "end_time_minutes": int(COOKING_END_HOUR * 60),
            "level": cooking,
            "cooking_power_w": COOKING_WATTS[cooking],
            "electric_energy_kwh": COOKING_WATTS[cooking] *
                                   (COOKING_END_HOUR - 13.0) / 1000.0,
            "note": (
                "Simulated electric cooking equipment; the wattage enters "
                "the zone as internal heat. Electric cooking electricity is "
                "not included in the reported HVAC energy."
            ),
        },
        "pid": pid, "mpc": mpc,
        "comparison": {
            "energy_savings_kwh_pid_minus_mpc": pid_kwh - mpc_kwh,
            "energy_savings_percent": (100 * (pid_kwh - mpc_kwh) / pid_kwh) if pid_kwh else None,
            "tracking_mae_difference_c_mpc_minus_pid": (
                mpc["mean_absolute_tracking_error_c"]
                - pid["mean_absolute_tracking_error_c"]
            ),
        },
        "warning": (
            "Same 1 PM occupancy event for both controllers. "
            "PID/MPC supervise the PTAC availability; the EnergyPlus built-in "
            "thermostat still controls equipment. MPC is a provisional model."
        ),
    }


def worker(job: Job):
    try:
        with SIMULATION_LOCK:
            engine = get_shared_matlab_engine()
            pid = run_case(
                "pid", **job.scenario, occupants=job.checkpoint.starting_people, engine=engine,
                occupancy_checkpoint=job.checkpoint,
            )
            decision = job.checkpoint.snapshot()
            guests = decision["selected_guests"]
            cooking = decision["selected_cooking"]
            if guests is None or cooking is None:
                raise RuntimeError("PID finished without reaching the 1 PM checkpoint")

            # Replay the exact visitor decision for MPC, without pausing again.
            job.phase = "running_mpc"
            mpc_checkpoint = OccupancyCheckpoint(
                starting_people=job.checkpoint.starting_people, selected_guests=guests,
                selected_cooking=cooking,
            )
            mpc = run_case(
                "mpc", **job.scenario, occupants=job.checkpoint.starting_people, engine=engine,
                occupancy_checkpoint=mpc_checkpoint,
            )

        result = make_result(
            pid, mpc, job.scenario, guests, cooking,
            job.checkpoint.starting_people,
        )
        # Plotting is optional; do not discard successful simulations if it fails.
        try:
            from api.energyplus_routes import create_comparison_plots
            result["plots"] = create_comparison_plots(result)
            # Preserve the existing 1 PM annotated graphs when that optional
            # module is already installed in the user's api folder.
            try:
                from api.interactive_event_plots import add_occupancy_event_plots
            except ImportError:
                pass
            else:
                result["plots"] = add_occupancy_event_plots(
                    result, result["plots"]
                )
        except Exception as exc:
            logging.exception("Interactive plot generation failed")
            result["plot_error"] = str(exc)
        job.result = result
        job.phase = "completed"
    except Exception as exc:
        logging.exception("Interactive occupancy comparison failed")
        job.error = str(exc)
        job.phase = "failed"
        job.checkpoint.fail()


@router.post("/start")
def start(request: StartRequest):
    global _job
    # Starting occupancy is an interactive-session setting, not a run_case arg.
    scenario = request.model_dump(exclude={"starting_occupants"})
    # Fail fast if the selected weather/model/executable is missing.
    try:
        check_inputs(occupants=request.starting_occupants, **scenario)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    with _job_lock:
        if _job is not None and _job.phase not in ("completed", "failed"):
            raise HTTPException(status_code=409, detail="An interactive run is already active")

        # Draw once per visitor session; both PID and MPC replay the same day.
        # No immediate repeat in the same season (within this server process).
        available_days = [day for day in range(12, 21)
                          if day != _last_day[request.season]]
        chosen_day = choice(available_days)
        _last_day[request.season] = chosen_day
        scenario["simulation_day"] = chosen_day

        _job = Job(scenario, starting_people=request.starting_occupants)
        job = _job

    Thread(target=worker, args=(job,), daemon=True, name="ME470-interactive").start()
    return {
        "job_id": job.id, "status": job.phase, "checkpoint": "13:00",
        "starting_occupants": job.checkpoint.starting_people,
        "simulated_day": selected_date(job.scenario),
    }


@router.get("/status")
def status():
    job = current_job()
    cp = job.checkpoint.snapshot()
    phase = job.phase
    if phase == "running_pid" and cp["status"] == "waiting_for_guests":
        phase = "waiting_for_guests"
    return {
        "job_id": job.id, "status": phase,
        "checkpoint": "13:00",
        "simulated_day": selected_date(job.scenario),
        "starting_occupants": job.checkpoint.starting_people,
        "selected_guests": cp["selected_guests"],
        "selected_cooking": cp["selected_cooking"],
        "possible_guests": [0, 2, 4] if phase == "waiting_for_guests" else [],
        "possible_cooking": list(COOKING_WATTS) if phase == "waiting_for_guests" else [],
        "error": job.error,
    }


@router.post("/invite")
def invite(request: InviteRequest):
    job = current_job()
    if job.phase != "running_pid":
        raise HTTPException(status_code=409, detail="Not waiting in the PID simulation")
    try:
        job.checkpoint.invite(request.guests, request.cooking)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "status": "resuming",
        "invited_guests": request.guests,
        "total_occupants": job.checkpoint.starting_people + request.guests,
        "cooking": request.cooking,
        "cooking_power_w": COOKING_WATTS[request.cooking],
        "cooking_ends_at": "15:00",
    }


@router.get("/result")
def result():
    job = current_job()
    if job.phase == "failed":
        raise HTTPException(status_code=500, detail=job.error)
    if job.phase != "completed":
        raise HTTPException(status_code=409, detail="Comparison is not complete yet")
    return job.result
