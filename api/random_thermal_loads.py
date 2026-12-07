"""Noninteractive paired one-day experiments using the existing ME470 runner.
Run from project root: python -m api.random_thermal_loads --season both --runs 5
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import uuid4
from datetime import datetime
from contextlib import contextmanager

# Average equivalent electric-equipment heat input, not nameplate appliance ratings.
COOKING_WATTS = {"skip": 0.0, "light": 300.0, "heavy": 600.0}
COOKING_MINUTES = {"skip": 0, "light": 30, "heavy": 60}
LOCATIONS = ("Chicago", "Houston", "Los Angeles", "New York")


@dataclass(frozen=True)
class Scenario:
    location: str
    season: str
    day: int
    target_c: float
    starting_people: int
    guests: int
    cooking: str
    event_minute: int
    guest_duration_min: int

    @property
    def cooking_end(self):
        return self.event_minute + COOKING_MINUTES[self.cooking]

    @property
    def guest_end(self):
        return self.event_minute + self.guest_duration_min

    def metadata(self):
        return {**asdict(self),
                "simulated_day": f'{"July" if self.season == "summer" else "December"} {self.day}',
                "event_hour": self.event_minute // 60,
                "cooking_power_w": COOKING_WATTS[self.cooking],
                "cooking_duration_min": COOKING_MINUTES[self.cooking],
                "cooking_end_minute": self.cooking_end,
                "guest_end_minute": self.guest_end,
                "cooking_equipment_energy_kwh": COOKING_WATTS[self.cooking] * COOKING_MINUTES[self.cooking] / 60000,
                "note": "Residents present all day; guest count returns to baseline after visit. Cooking equipment electricity excluded from HVAC energy."}


class ScheduledLoads:
    """Duck-type replacement for OccupancyCheckpoint; never blocks the simulation.
    The existing EnergyPlus callback calls these methods at each zone timestep.
    Instantiate separately for each controller to avoid shared mutable state.
    """
    def __init__(self, scenario):
        self.scenario = scenario
        self.starting_people = scenario.starting_people
        self.selected_guests = scenario.guests
        self.selected_cooking = scenario.cooking
        self.checkpoint_hour = scenario.event_minute / 60
        self.status = "running"

    def wait_at_checkpoint(self):
        # The random decision has already been drawn; no human input needed.
        pass

    def fail(self):
        self.status = "failed"

    def occupants_at(self, time_hour):
        minute = round(time_hour * 60, 6)
        s = self.scenario
        return s.starting_people + (s.guests if s.event_minute <= minute < s.guest_end else 0)

    def cooking_power_at(self, time_hour):
        minute = round(time_hour * 60, 6)
        s = self.scenario
        return COOKING_WATTS[s.cooking] if s.event_minute <= minute < s.cooking_end else 0.0

    def snapshot(self):
        return {"status": self.status, "starting_people": self.starting_people,
                "checkpoint_hour": self.checkpoint_hour, "selected_guests": self.selected_guests,
                "selected_cooking": self.selected_cooking,
                "cooking_power_w": COOKING_WATTS[self.selected_cooking],
                "cooking_end_hour": self.scenario.cooking_end / 60,
                "guest_end_hour": self.scenario.guest_end / 60}


def make_plan(args):
    rng = random.Random(args.seed)
    seasons = ("summer", "winter") if args.season == "both" else (args.season,)
    cases = []
    for season in seasons:
        target = args.target if args.target is not None else (24.0 if season == "summer" else 22.0)
        low, high = (22, 30) if season == "summer" else (18, 24)
        if not math.isfinite(target) or not low <= target <= high:
            raise ValueError(f"{season} target must be {low}-{high} C")
        for _ in range(args.runs):
            guests = args.guests if args.guests is not None else rng.choice((0, 2, 4))
            cases.append(Scenario(
                args.location, season,
                args.day if args.day is not None else rng.randint(10, 19), target,
                args.occupants if args.occupants is not None else rng.choice((1, 2)),
                guests, args.cooking if args.cooking is not None else rng.choice(tuple(COOKING_WATTS)),
                60 * (args.event_hour if args.event_hour is not None else rng.randint(10, 18)),
                rng.choice((60, 120, 180)) if guests else 0,
            ))
    return cases


def verify_loads(path, scenario):
    """Compare actual EnergyPlus outputs against the planned minute-by-minute loads."""
    with Path(path).open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        cols = reader.fieldnames or []
        occ = next((c for c in cols if c.upper().startswith("ZONE ONE:ZONE PEOPLE OCCUPANT COUNT") and "TIMESTEP" in c.upper()), None)
        cook = next((c for c in cols if c.upper().startswith("SCENARIO COOKING:ELECTRIC EQUIPMENT ELECTRICITY RATE") and "TIMESTEP" in c.upper()), None)
        if not occ or not cook:
            raise RuntimeError(f"Missing occupancy/cooking timestep outputs in {path}")
        rows = list(reader)
    if len(rows) != 1440:
        raise RuntimeError(f"Expected 1440 one-minute rows, got {len(rows)} in {path}")
    schedule = ScheduledLoads(scenario)
    mismatch = []
    for minute, row in enumerate(rows):
        actual_occ, actual_cook = float(row[occ]), float(row[cook])
        exp_occ, exp_cook = schedule.occupants_at(minute / 60), schedule.cooking_power_at(minute / 60)
        if not math.isclose(actual_occ, exp_occ, abs_tol=0.01) or not math.isclose(actual_cook, exp_cook, abs_tol=0.1):
            mismatch.append((minute, actual_occ, exp_occ, actual_cook, exp_cook))
    if mismatch:
        raise RuntimeError(f"Actual loads differ from schedule at {len(mismatch)} minutes; first (minute, actual people, expected people, actual W, expected W)={mismatch[0]}. Inspect {path}.")
    return {"verified_minutes": len(rows), "cooking_energy_kwh": sum(float(r[cook]) for r in rows) / 60000}


def plot_pair(path, scenario, pid, mpc):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(3, 1, figsize=(11, 9), sharex=True, constrained_layout=True)
    for label, result in (("PID", pid), ("MPC branch", mpc)):
        graph = result["graph"]
        hours = [r["time_minutes"] / 60 for r in graph]
        axs[0].plot(hours, [r["indoor_c"] for r in graph], label=label)
        axs[1].plot(hours, [r["cumulative_energy_kwh"] for r in graph], label=label)
    axs[0].axhline(scenario.target_c, ls=":", color="gray", label="Target")
    axs[0].set_ylabel("Indoor temperature (°C)")
    axs[1].set_ylabel("HVAC electricity (kWh)")
    schedule = ScheduledLoads(scenario)
    minutes = list(range(1441))
    hours = [m / 60 for m in minutes]
    axs[2].step(hours, [schedule.occupants_at(h) for h in hours], where="post", label="Occupants")
    axs[2].set_ylabel("People")
    twin = axs[2].twinx()
    twin.step(hours, [schedule.cooking_power_at(h) for h in hours], where="post", color="tab:orange", label="Cooking input")
    twin.set_ylabel("Cooking input (W)")
    for ax in axs:
        ax.axvline(scenario.event_minute / 60, ls="--", color="gray", lw=1)
        if scenario.cooking != "skip":
            ax.axvspan(scenario.event_minute / 60, scenario.cooking_end / 60, color="tab:orange", alpha=.10)
        ax.grid(alpha=.2)
    axs[0].legend(loc="best")
    axs[1].legend(loc="best")
    lines, labels = axs[2].get_legend_handles_labels()
    lines2, labels2 = twin.get_legend_handles_labels()
    axs[2].legend(lines + lines2, labels + labels2, loc="upper left")
    axs[2].set(xlim=(0, 24), xlabel="Simulated hour")
    fig.suptitle(f"{scenario.location} | {scenario.metadata()['simulated_day']} | {scenario.target_c:g}°C | +{scenario.guests} guests | {scenario.cooking} cooking at {scenario.event_minute//60}:00")
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_separate(folder, scenario, pid, mpc):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    for filename, key, ylabel, title in (
        ("temperature.png", "indoor_c", "Indoor temperature (°C)", "Temperature tracking"),
        ("energy.png", "cumulative_energy_kwh", "HVAC electricity (kWh)", "Cumulative HVAC electricity"),
    ):
        fig, ax = plt.subplots(figsize=(11, 5), constrained_layout=True)
        try:
            for label, result in (("PID", pid), ("MPC branch", mpc)):
                ax.plot([r["time_minutes"]/60 for r in result["graph"]],
                        [r[key] for r in result["graph"]], label=label)
            if key == "indoor_c":
                ax.axhline(scenario.target_c, ls=":", color="gray", label="Target")
            ax.axvline(scenario.event_minute/60, ls="--", color="gray", label="Event start")
            if scenario.cooking != "skip":
                ax.axvspan(scenario.event_minute/60, scenario.cooking_end/60, color="tab:orange", alpha=.10, label="Cooking")
            ax.set(xlim=(0,24), xlabel="Simulated hour", ylabel=ylabel,
                   title=f"{title} — {scenario.location}, {scenario.metadata()['simulated_day']}")
            ax.grid(alpha=.2)
            ax.legend(loc="best")
            fig.savefig(folder / filename, dpi=150)
        finally:
            plt.close(fig)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False), encoding="utf-8")


class SimulationBusyError(RuntimeError):
    pass


@contextmanager
def simulation_guard(lock, fail_if_busy=False):
    if not lock.acquire(blocking=not fail_if_busy):
        raise SimulationBusyError("Another simulation is active. Finish it before starting a random comparison.")
    try:
        yield
    finally:
        lock.release()


def run(args, *, fail_if_busy=False):
    plan = make_plan(args)
    if args.dry_run:
        print(json.dumps({"seed": args.seed, "cases": [s.metadata() for s in plan]}, indent=2))
        return
    # Lazy import: --dry-run works without EnergyPlus, MATLAB or plotting packages.
    from api.tradeshow_simulation import SIMULATION_LOCK, get_shared_matlab_engine, run_case, check_inputs
    from api.energyplus_adapter import RESULTS_ROOT
    for s in plan:
        check_inputs(s.location, s.season, s.starting_people, s.target_c)
    folder = RESULTS_ROOT / "random_loads" / (datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:6])
    folder.mkdir(parents=True)
    write_json(folder / "scenario_plan.json", {"seed": args.seed, "cases": [s.metadata() for s in plan]})
    print(f"Results folder: {folder}", flush=True)
    summary = []
    outputs = []
    with simulation_guard(SIMULATION_LOCK, fail_if_busy):
        engine = get_shared_matlab_engine()
        for i, s in enumerate(plan, 1):
            case_folder = folder / f"case_{i:03d}_{s.season}"
            case_folder.mkdir()
            meta = s.metadata()
            print(f"Pair {i}/{len(plan)}: {meta['simulated_day']}, {s.target_c:g} C, event {meta['event_hour']}:00, +{s.guests} guests, {s.cooking}", flush=True)
            write_json(case_folder / "scenario.json", meta)
            results = {}
            for controller in ("pid", "mpc"):
                result = run_case(controller, location=s.location, season=s.season, occupants=s.starting_people,
                                  desired_temp_c=s.target_c, engine=engine, occupancy_checkpoint=ScheduledLoads(s), simulation_day=s.day)
                result["load_verification"] = verify_loads(result["csv_path"], s)
                results[controller] = result
                write_json(case_folder / f"{controller}.json", result)
            pid, mpc = results["pid"], results["mpc"]
            p, m = pid["total_hvac_energy_kwh"], mpc["total_hvac_energy_kwh"]
            row = {"case": i, **meta, "pid_kwh": p, "mpc_kwh": m,
                   "energy_savings_kwh": p - m, "energy_savings_percent": 100 * (p - m) / p if p else None,
                   "pid_mae_c": pid["mean_absolute_tracking_error_c"], "mpc_mae_c": mpc["mean_absolute_tracking_error_c"],
                   "pid_minutes_outside_0_5c": pid["minutes_outside_0_5c_band"], "mpc_minutes_outside_0_5c": mpc["minutes_outside_0_5c_band"],
                   "pid_strategy": pid.get("control_strategy", "unknown"), "mpc_strategy": mpc.get("control_strategy", "unknown"),
                   "pid_csv": pid["csv_path"], "mpc_csv": mpc["csv_path"]}
            write_json(case_folder / "comparison.json", row)
            summary.append(row)
            with (folder / "summary.csv").open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(row)); writer.writeheader(); writer.writerows(summary)
            plot_error = None
            try:
                plot_pair(case_folder / "comparison.png", s, pid, mpc)
                plot_separate(case_folder, s, pid, mpc)
            except Exception as exc:
                plot_error = str(exc)
                print(f"Plot warning: {exc}; numeric results saved.", flush=True)
            outputs.append({"folder": case_folder, "scenario": meta, "comparison": row, "plot_error": plot_error})
            print(f"  PID {p:.3f} kWh | MPC branch {m:.3f} kWh | saved {p-m:+.3f} kWh", flush=True)
    print(f"Completed {len(summary)} pairs. Summary: {folder / 'summary.csv'}", flush=True)
    return {"folder": folder, "cases": outputs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", choices=("summer", "winter", "both"), default="summer")
    parser.add_argument("--location", choices=LOCATIONS, default="Chicago")
    parser.add_argument("--runs", type=int, default=5, help="Number of paired days PER season")
    parser.add_argument("--seed", type=int, default=470)
    parser.add_argument("--target", type=float, default=None, help="Default: 24 summer, 22 winter")
    parser.add_argument("--day", type=int, choices=range(10,20), default=None, help="Fix weather day; otherwise random")
    parser.add_argument("--event-hour", type=int, choices=range(10,19), default=None)
    parser.add_argument("--occupants", type=int, choices=(1,2), default=None)
    parser.add_argument("--guests", type=int, choices=(0,2,4), default=None)
    parser.add_argument("--cooking", choices=tuple(COOKING_WATTS), default=None)
    parser.add_argument("--dry-run", action="store_true", help="Print plan only; no simulation")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    try:
        run(args)
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
