"""Single command to gather EnergyPlus data and train summer/winter models."""
from __future__ import annotations

import argparse
from .collect_full_me470 import build_scenarios, run_scenario, DATA_ROOT
from .train_full_me470 import train_one


def main():
    ap = argparse.ArgumentParser(description="ME470 full disturbance-aware offline training")
    ap.add_argument("--season", choices=("summer", "winter", "both"), default="both")
    ap.add_argument("--location", choices=("Chicago", "Houston", "Los Angeles", "New York"),
                    default="Chicago")
    ap.add_argument("--runs-per-day", type=int, default=9)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    seasons = ("summer", "winter") if args.season == "both" else (args.season,)
    for season in seasons:
        cases = list(build_scenarios(args.location, season, args.runs_per_day))
        print(f"\n=== {season}: collecting {len(cases)} EnergyPlus runs ===", flush=True)
        for i, sc in enumerate(cases, 1):
            path = DATA_ROOT / f"{sc.run_id}.csv"
            if path.is_file() and not args.force:
                with path.open(encoding="utf-8") as f:
                    complete = sum(1 for _ in f)-1 == 287
                if complete:
                    print(f"[{i}/{len(cases)}] reused {sc.run_id}", flush=True)
                    continue
            print(f"[{i}/{len(cases)}] {sc.run_id}, guests={sc.guests}, "
                  f"cook={sc.cooking}", flush=True)
            run_scenario(sc)
        print(f"=== {season}: training/validating ===", flush=True)
        train_one(season, args.location)


if __name__ == "__main__":
    main()
