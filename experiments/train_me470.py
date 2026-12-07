"""Train and validate a tiny 5-minute EnergyPlus thermal surrogate.

Run from project root:
    python -m experiments.train_me470 --season summer

This is system identification, NOT trained MPC or PINN. Held-out weather
DAYS are never included in fitting or scaler calibration.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
from api.energyplus_adapter import RESULTS_ROOT

DATA_ROOT = RESULTS_ROOT / "training_data"
FEATURES = ["outdoor_minus_indoor", "thermostat_minus_indoor",
            "cooling_demand", "heating_demand", "occupants",
            "daylight_sin", "daylight_cos", "daylight_sin2", "daylight_cos2"]


def features(row: dict, current_temp: float | None = None):
    tin = float(row["indoor_c"]) if current_temp is None else float(current_temp)
    tout = float(row["outdoor_c"])
    u = float(row["thermostat_command_c"])
    hour_angle = 2 * math.pi * (float(row["time_minutes"]) / 1440.0)
    return np.array([
        tout - tin, u - tin, max(tin - u, 0), max(u - tin, 0),
        float(row["occupants"]), math.sin(hour_angle),
        math.cos(hour_angle), math.sin(2 * hour_angle), math.cos(2 * hour_angle),
    ], dtype=float)


class Ridge:
    def __init__(self, alpha: float = 5.0):
        self.alpha = alpha

    def fit(self, X, y):
        self.mean = X.mean(axis=0)
        self.scale = X.std(axis=0)
        self.scale[self.scale < 1e-8] = 1.0
        Z = (X - self.mean) / self.scale
        intercept = np.ones((len(Z), 1))
        A = np.hstack([intercept, Z])
        regularizer = np.eye(A.shape[1]) * self.alpha
        regularizer[0, 0] = 0  # don't penalize intercept
        coefficients = np.linalg.solve(A.T @ A + regularizer, A.T @ y)
        self.intercept = float(coefficients[0])
        self.coefficients = coefficients[1:]
        return self

    def predict(self, X):
        return self.intercept + ((X - self.mean) / self.scale) @ self.coefficients

    def as_dict(self):
        return {
            "feature_names": FEATURES, "feature_mean": self.mean.tolist(),
            "feature_scale": self.scale.tolist(),
            "intercept": self.intercept,
            "standardized_coefficients": self.coefficients.tolist(),
            "ridge_alpha": self.alpha,
        }


def mae(a, b):
    return float(np.mean(np.abs(np.asarray(a) - np.asarray(b))))


def load_runs(season):
    groups = defaultdict(list)
    for file in sorted(DATA_ROOT.glob("training_*.csv")):
        with file.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row["season"] == season:
                    groups[row["run_id"]].append(row)
    groups = {k: sorted(v, key=lambda r: int(r["time_minutes"]))
              for k, v in groups.items() if len(v) == 287}
    if len(groups) < 3:
        raise RuntimeError("Need >=3 complete runs. First execute "
                           "python -m experiments.collect_me470 --season " + season)
    # Hold out whole weather dates, not random rows (avoids leakage).
    by_day = defaultdict(list)
    for rid, rows in groups.items():
        by_day[int(rows[0]["day"])].append(rid)
    days = sorted(by_day)
    if len(days) < 3:
        raise RuntimeError("Need >=3 distinct weather dates for holdout testing")
    n_holdout = 2 if len(days) >= 5 else 1
    train_days, test_days = days[:-n_holdout], days[-n_holdout:]
    training = [row for rid, rows in groups.items() if int(rows[0]["day"]) in train_days for row in rows]
    testing = [row for rid, rows in groups.items() if int(rows[0]["day"]) in test_days for row in rows]
    return groups, train_days, test_days, training, testing


def main():
    ap = argparse.ArgumentParser(description="ME470 tiny trained thermal surrogate")
    ap.add_argument("--season", choices=["summer", "winter"], default="summer")
    args = ap.parse_args()
    groups, train_days, test_days, train_rows, test_rows = load_runs(args.season)
    X = np.stack([features(r) for r in train_rows])
    y_temp = np.array([float(r["next_indoor_c"]) - float(r["indoor_c"]) for r in train_rows])
    y_energy = np.array([float(r["hvac_energy_kwh"]) for r in train_rows])
    temp_model = Ridge().fit(X, y_temp)
    energy_model = Ridge().fit(X, y_energy)

    Xtest = np.stack([features(r) for r in test_rows])
    truth = np.array([float(r["next_indoor_c"]) for r in test_rows])
    starting = np.array([float(r["indoor_c"]) for r in test_rows])
    one_step_pred = starting + temp_model.predict(Xtest)
    energy_actual = np.array([float(r["hvac_energy_kwh"]) for r in test_rows])
    energy_pred = np.maximum(0, energy_model.predict(Xtest))

    # True 1-hour open-loop recursive predictions, resetting to measured
    # indoor temperature only at the start of each separate forecast.
    one_hour_truth, one_hour_pred, one_hour_persistence = [], [], []
    by_test_run = {rid: rows for rid, rows in groups.items()
                   if int(rows[0]["day"]) in test_days}
    plot_rows = []
    for rid, rows in sorted(by_test_run.items()):
        for start in range(0, len(rows) - 12, 12):
            initial = float(rows[start]["indoor_c"])
            prediction = initial
            for r in rows[start:start + 12]:
                prediction += float(temp_model.predict(features(r, prediction)[None, :])[0])
            actual = float(rows[start + 11]["next_indoor_c"])
            one_hour_truth.append(actual)
            one_hour_pred.append(prediction)
            one_hour_persistence.append(initial)
            plot_rows.append({"run_id": rid, "forecast_start_min": rows[start]["time_minutes"],
                              "actual_one_hour_later_c": actual,
                              "predicted_one_hour_later_c": prediction,
                              "persistence_one_hour_later_c": initial})

    metrics = {
        "train_days": train_days, "test_days": test_days,
        "train_rows": len(train_rows), "test_rows": len(test_rows),
        "one_step_mae_c": mae(truth, one_step_pred),
        "one_step_persistence_mae_c": mae(truth, starting),
        "one_hour_recursive_mae_c": mae(one_hour_truth, one_hour_pred),
        "one_hour_persistence_mae_c": mae(one_hour_truth, one_hour_persistence),
        "five_min_energy_mae_kwh": mae(energy_actual, energy_pred),
    }
    output_dir = DATA_ROOT / "trained_models"
    output_dir.mkdir(parents=True, exist_ok=True)
    model_json = output_dir / f"model_{args.season}.json"
    model_json.write_text(json.dumps({
        "disclaimer": "Small offline thermal + energy surrogate; not a trained MPC or PINN.",
        "feature_definition": "See experiments/train_me470.py features(row, current_temp)",
        "timestep_minutes": 5,
        "temperature_model_target": "next_indoor_c - indoor_c",
        "energy_model_target": "5-minute HVAC electricity consumption, kWh",
        "temperature_model": temp_model.as_dict(),
        "energy_model": energy_model.as_dict(),
        "metrics": metrics,
    }, indent=2), encoding="utf-8")

    prediction_csv = output_dir / f"one_hour_forecasts_{args.season}.csv"
    with prediction_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(plot_rows[0]))
        w.writeheader()
        w.writerows(plot_rows)
    print(f"Trained from {len(train_rows)} five-minute transitions on days {train_days}")
    print(f"Validated on {len(test_rows)} five-minute transitions from UNSEEN days {test_days}")
    print(f"5-min temperature MAE: model={metrics['one_step_mae_c']:.4f} C, "
          f"persistence={metrics['one_step_persistence_mae_c']:.4f} C")
    print(f"60-min recursive MAE: model={metrics['one_hour_recursive_mae_c']:.4f} C, "
          f"persistence={metrics['one_hour_persistence_mae_c']:.4f} C")
    print(f"5-min HVAC energy MAE: {metrics['five_min_energy_mae_kwh']:.5f} kWh")
    print(f"Model written to: {model_json}")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        # Visualize first unseen day's open-loop 1-hour-endpoint forecasts.
        first_run = sorted(by_test_run)[0]
        a = [r for r in plot_rows if r["run_id"] == first_run]
        xs = [int(r["forecast_start_min"]) / 60 + 1 for r in a]
        fig, ax = plt.subplots(figsize=(11, 4.5))
        ax.plot(xs, [r["actual_one_hour_later_c"] for r in a], "-o", label="EnergyPlus actual")
        ax.plot(xs, [r["predicted_one_hour_later_c"] for r in a], "--o", label="Learned 60-min prediction")
        ax.plot(xs, [r["persistence_one_hour_later_c"] for r in a], ":", label="No-change baseline")
        ax.set(title=f"ME470 unseen {args.season} weather day — 60-minute temperature forecasts",
               xlabel="Forecast target time (hours)", ylabel="Indoor temperature (°C)")
        ax.grid(alpha=0.25)
        ax.legend()
        fig.tight_layout()
        plot = output_dir / f"validation_{args.season}.png"
        fig.savefig(plot, dpi=150)
        plt.close(fig)
        print(f"Validation plot: {plot}")
    except ImportError:
        print("matplotlib not installed: skipping validation plot")

    if metrics["one_hour_recursive_mae_c"] >= metrics["one_hour_persistence_mae_c"]:
        print("NOTE: Learned 60-min forecast did not beat persistence. "
              "Collect more varied scenarios or improve the model before using MPC.")
    else:
        print("The learned forecast beat persistence on held-out 60-min tests. "
              "This still does NOT establish closed-loop MPC energy savings.")


if __name__ == "__main__":
    main()
