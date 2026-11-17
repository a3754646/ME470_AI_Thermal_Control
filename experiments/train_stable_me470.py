"""ME 470 stable v3: fit + validate stabilized thermal and HVAC-energy surrogate models.

    python -m experiments.train_stable_me470 --season both

Features are designed for MATLAB portability, so model outputs are JSON.
This trains a prediction model, NOT the MPC optimizer or a PINN.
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

# Saturate nonlinear features, NOT the predicted indoor temperature.
DEMAND_NONLINEAR_CAP_C = 3.0

DATA_ROOT = RESULTS_ROOT / "training_data" / "full_v2"
FEATURE_NAMES = [
    "outdoor_minus_indoor_c", "thermostat_minus_indoor_c",
    "cooling_demand_c", "heating_demand_c", "occupants", "cooking_kw",
    "past_five_min_temp_change_c", "outdoor_c", "indoor_c",
    "cooking_times_capped_cooling_demand", "capped_cooling_demand_squared",
    "capped_heating_demand_squared", "day_sin", "day_cos", "day_sin_2", "day_cos_2",
]


def features(row, tin=None, last_delta=None) -> np.ndarray:
    """All observations known at forecast start or supplied as a future plan.

    During a multi-step rollout, Tin and past_delta come from model predictions.
    Future outdoor/occupancy/cooking are treated as known forecasts/plans. They
    must never come from future measured temperatures, HVAC energy, or cooling rates.
    """
    t = float(row["indoor_c"]) if tin is None else float(tin)
    lag = float(row["lag_delta_c"]) if last_delta is None else float(last_delta)
    tout = float(row["outdoor_c"])
    u = float(row["thermostat_command_c"])
    cold = max(t - u, 0.0)
    hot = max(u - t, 0.0)
    cooking = float(row["cooking_w"]) / 1000.0
    cold_nl = min(cold, DEMAND_NONLINEAR_CAP_C)
    hot_nl = min(hot, DEMAND_NONLINEAR_CAP_C)
    hour = 2.0*math.pi*float(row["time_minutes"])/1440.0
    return np.array([
        tout - t, u - t, cold, hot, float(row["occupants"]), cooking,
        lag, tout, t, cooking*cold_nl, cold_nl*cold_nl, hot_nl*hot_nl,
        math.sin(hour), math.cos(hour), math.sin(2*hour), math.cos(2*hour),
    ], dtype=float)


class Ridge:
    def __init__(self, alpha=5.0):
        self.alpha = float(alpha)

    def fit(self, X, y):
        self.mean = X.mean(axis=0)
        self.scale = X.std(axis=0)
        self.scale[self.scale < 1e-8] = 1.0
        A = np.column_stack([np.ones(len(X)), (X - self.mean)/self.scale])
        reg = np.eye(A.shape[1])*self.alpha
        reg[0, 0] = 0
        beta = np.linalg.solve(A.T@A + reg, A.T@y)
        self.intercept = float(beta[0])
        self.coef = beta[1:]
        return self

    def predict(self, X):
        return self.intercept + ((X-self.mean)/self.scale)@self.coef

    def to_dict(self):
        return {"feature_names": FEATURE_NAMES,
                "feature_mean": self.mean.tolist(),
                "feature_scale": self.scale.tolist(),
                "intercept": self.intercept,
                "standardized_coefficients": self.coef.tolist(),
                "ridge_alpha": self.alpha}


def mae(actual, pred):
    return float(np.mean(np.abs(np.asarray(actual)-np.asarray(pred))))


def rmse(actual, pred):
    return float(np.sqrt(np.mean((np.asarray(actual)-np.asarray(pred))**2)))


def rows_features(rows):
    return np.stack([features(r) for r in rows])


def load(season, location):
    runs = {}
    required = set(("run_id", "season", "location", "day", "time_minutes",
                    "indoor_c", "lag_delta_c", "outdoor_c", "occupants",
                    "cooking_w", "thermostat_command_c", "next_indoor_c",
                    "hvac_energy_kwh", "cooking_choice"))
    for file in sorted(DATA_ROOT.glob("full_*.csv")):
        with file.open(encoding="utf-8-sig", newline="") as f:
            rdr = csv.DictReader(f)
            if not required.issubset(rdr.fieldnames or []):
                raise RuntimeError(f"File {file.name} is missing required columns")
            rows = list(rdr)
        if not rows or rows[0]["season"] != season or rows[0]["location"] != location:
            continue
        if len(rows) != 287:
            raise RuntimeError(f"{file.name}: incomplete, expected 287 steps")
        if any(r["run_id"] != rows[0]["run_id"] for r in rows):
            raise RuntimeError(f"{file.name}: inconsistent run_id")
        runs[rows[0]["run_id"]] = rows
    days = sorted({int(r[0]["day"]) for r in runs.values()})
    if len(days) < 5:
        raise RuntimeError(f"Need >=5 distinct {season} weather days; have {days}. "
                           "Run collect_full_me470 first.")
    test_days = days[-2:]
    training_days = days[:-2]
    val_days = training_days[-1:]
    fitting_days = training_days[:-1]
    if len(fitting_days) < 2:
        raise RuntimeError("Not enough unique fitting days")

    def select(chosen):
        return [r for rows in runs.values() if int(rows[0]["day"]) in chosen
                for r in rows]

    return runs, training_days, val_days, test_days, select(fitting_days), \
        select(val_days), select(training_days), select(test_days)


def target(rows, which):
    if which == "temperature":
        return np.array([float(r["next_indoor_c"])-float(r["indoor_c"])
                         for r in rows])
    if which == "energy":
        return np.array([float(r["hvac_energy_kwh"]) for r in rows])
    raise ValueError(which)


def forecast_one_run(rows, tm, em, steps, stride=6):
    """Open-loop prediction; no measurement corrections within horizon."""
    results = []
    for start in range(0, len(rows)-steps+1, stride):
        window = rows[start:start+steps]
        initial = float(window[0]["indoor_c"])
        predicted = initial
        lag = float(window[0]["lag_delta_c"])
        energy_sum = 0.0
        for r in window:
            X = features(r, predicted, lag).reshape(1, -1)
            energy_sum += max(0.0, float(em.predict(X)[0]))
            increment = float(tm.predict(X)[0])
            next_temp = predicted + increment
            lag = increment
            predicted = next_temp
        results.append({
            "run_id": window[0]["run_id"],
            "day": int(window[0]["day"]),
            "cooking_choice": window[0]["cooking_choice"],
            "forecast_start_min": int(window[0]["time_minutes"]),
            "forecast_horizon_minutes": steps*5,
            "actual_temp_c": float(window[-1]["next_indoor_c"]),
            "predicted_temp_c": predicted,
            "persistence_temp_c": initial,
            "actual_energy_kwh": sum(float(r["hvac_energy_kwh"]) for r in window),
            "predicted_energy_kwh": energy_sum,
        })
    return results


def eval_rollouts(runs, days, tm, em, steps, stride=6):
    rollouts = [result for run in runs.values()
                if int(run[0]["day"]) in days
                for result in forecast_one_run(run, tm, em, steps, stride=stride)]
    if not rollouts:
        return {}, []
    actual = [r["actual_temp_c"] for r in rollouts]
    predicted = [r["predicted_temp_c"] for r in rollouts]
    baseline = [r["persistence_temp_c"] for r in rollouts]
    energy_actual = [r["actual_energy_kwh"] for r in rollouts]
    energy_pred = [r["predicted_energy_kwh"] for r in rollouts]
    return {
        "forecast_count": len(rollouts),
        "temperature_mae_c": mae(actual, predicted),
        "temperature_rmse_c": rmse(actual, predicted),
        "persistence_mae_c": mae(actual, baseline),
        "energy_mae_kwh_per_horizon": mae(energy_actual, energy_pred),
    }, rollouts


def find_alpha(fitrows, valrows, runs, valdays, kind):
    """Select hyperparameter WITHOUT looking at final held-out test days."""
    X = rows_features(fitrows)
    y = target(fitrows, kind)
    Xval = rows_features(valrows)
    yval = target(valrows, kind)
    # Choose temperature alpha using 60/120-minute open-loop accuracy,
    # including an RMSE penalty for unusually large 120-minute errors.
    chosen = None
    for alpha in (0.1, 1.0, 5.0, 20.0, 100.0):
        m = Ridge(alpha).fit(X, y)
        if kind == "energy":
            score = mae(yval, np.maximum(0.0, m.predict(Xval)))
        else:
            dummy_energy = Ridge(5.0).fit(X, target(fitrows, "energy"))
            m60, _ = eval_rollouts(runs, valdays, m, dummy_energy, 12, stride=12)
            m120, _ = eval_rollouts(runs, valdays, m, dummy_energy, 24, stride=12)
            score = (m60["temperature_mae_c"] + m120["temperature_mae_c"]
                     + 0.30*m120["temperature_rmse_c"])
        if chosen is None or score < chosen[1]:
            chosen = (alpha, score)
    return chosen


def train_one(season, location):
    (runs, train_days, val_days, test_days, fit_rows, val_rows,
     train_rows, test_rows) = load(season, location)
    ta, tv = find_alpha(fit_rows, val_rows, runs, val_days, "temperature")
    ea, ev = find_alpha(fit_rows, val_rows, runs, val_days, "energy")
    X = rows_features(train_rows)
    tm = Ridge(ta).fit(X, target(train_rows, "temperature"))
    em = Ridge(ea).fit(X, target(train_rows, "energy"))

    Xtest = rows_features(test_rows)
    actual_temp = np.array([float(r["next_indoor_c"]) for r in test_rows])
    start_temp = np.array([float(r["indoor_c"]) for r in test_rows])
    temp_pred = start_temp + tm.predict(Xtest)
    actual_energy = target(test_rows, "energy")
    energy_pred = np.maximum(0.0, em.predict(Xtest))
    train_energy_mean = float(np.mean(target(train_rows, "energy")))
    results = {
        "location": location, "season": season,
        "train_days": train_days, "hyperparam_validation_days": val_days,
        "unseen_test_days": test_days,
        "train_samples": len(train_rows), "test_samples": len(test_rows),
        "temperature_ridge_alpha": ta, "energy_ridge_alpha": ea,
        "one_step_temperature_mae_c": mae(actual_temp, temp_pred),
        "one_step_persistence_mae_c": mae(actual_temp, start_temp),
        "five_min_energy_mae_kwh": mae(actual_energy, energy_pred),
        "five_min_energy_mean_baseline_mae_kwh": mae(actual_energy, train_energy_mean),
        "five_min_energy_zero_baseline_mae_kwh": mae(actual_energy, 0.0),
        "mean_actual_five_min_energy_kwh": float(np.mean(actual_energy)),
        "horizon_results": {},
    }
    all_rollouts = {}
    for minutes in (30, 60, 120):
        horizon, roll = eval_rollouts(runs, test_days, tm, em, minutes//5)
        horizon["worst_absolute_temperature_error_c"] = max(
            abs(x["actual_temp_c"] - x["predicted_temp_c"]) for x in roll
        )
        results["horizon_results"][str(minutes)] = horizon
        all_rollouts[minutes] = roll

    # Performance specifically during tests that overlap the cooking event.
    event_60 = []
    for rr in all_rollouts[60]:
        case = runs[rr["run_id"]][0]
        start = rr["forecast_start_min"]
        end = start + 60
        ev = int(case["event_minute"])
        duration = int(case["cooking_duration_min"])
        if start < ev+duration and end > ev:
            event_60.append(rr)
    results["cooking_event_60min"] = {}
    for choice in COOKING_OPTIONS:
        sub = [r for r in event_60 if r["cooking_choice"] == choice]
        if sub:
            results["cooking_event_60min"][choice] = {
                "forecast_count": len(sub),
                "temperature_mae_c": mae([r["actual_temp_c"] for r in sub],
                                          [r["predicted_temp_c"] for r in sub]),
            }

    out_dir = DATA_ROOT / "trained_models_stable"
    out_dir.mkdir(parents=True, exist_ok=True)
    model_file = out_dir / f"stable_v3_model_{location.replace(' ', '_')}_{season}.json"
    artifact = {
        "model_version": "ME470-stable-v3-ridge-thermal-energy",
        "nonlinear_demand_feature_cap_c": DEMAND_NONLINEAR_CAP_C,
        "note": "Nonlinear demand inputs are saturated. Indoor temperature forecasts are not clipped.",
        "is_mpc": False, "is_pinn": False,
        "step_minutes": 5,
        "required_inputs": ["current temperature", "previous 5-min change", "outdoor weather forecast",
                            "future commanded thermostat setpoint", "occupancy schedule",
                            "cooking heat load", "time of day"],
        "energy_target_definition": "5-min HVAC coil+fan electricity kWh; excludes cooking electricity",
        "forecast_assumption": "During offline evaluation, future measured outdoor weather is used "
                               "as an ideal weather forecast; occupant/cooking future plans "
                               "must be known at prediction time.",
        "temperature_delta_model": tm.to_dict(),
        "hvac_energy_model": em.to_dict(),
        "validation": results,
    }
    model_file.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
    metric_file = out_dir / f"stable_v3_metrics_{location.replace(' ', '_')}_{season}.json"
    metric_file.write_text(json.dumps(results, indent=2), encoding="utf-8")

    # Graph and forecast table for one unseen run, with unchanged test data.
    first_id = sorted({r["run_id"] for r in all_rollouts[60]})[0]
    points = [r for r in all_rollouts[60] if r["run_id"] == first_id]
    pred_file = out_dir / f"stable_v3_forecast_{location.replace(' ', '_')}_{season}.csv"
    with pred_file.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(points[0]))
        writer.writeheader()
        writer.writerows(points)
    plot_file = None
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        xx = [(r["forecast_start_min"]+60)/60 for r in points]
        fig, ax = plt.subplots(figsize=(11, 4.8))
        ax.plot(xx, [r["actual_temp_c"] for r in points], "-o", label="EnergyPlus")
        ax.plot(xx, [r["predicted_temp_c"] for r in points], "--o", label="Trained 60-min forecast")
        ax.plot(xx, [r["persistence_temp_c"] for r in points], ":", label="Persistence")
        ax.set(xlabel="Forecast target time (h)", ylabel="Indoor temperature (°C)",
               title=f"Unseen {location} {season} day — disturbance-aware 60-min forecasts")
        ax.grid(alpha=.25)
        ax.legend()
        fig.tight_layout()
        plot_file = out_dir / f"stable_v3_validation_{location.replace(' ', '_')}_{season}.png"
        fig.savefig(plot_file, dpi=150)
        plt.close(fig)
    except ImportError:
        pass

    print(f"\n{season.upper()} TRAINING COMPLETE")
    print(f"Train weather days {train_days} ({len(train_rows):,} samples); "
          f"UNSEEN test days {test_days} ({len(test_rows):,} samples)")
    print(f"Ridge alpha temperature={ta}, energy={ea} (chosen on validation day {val_days})")
    print(f"5-min temp MAE: model {results['one_step_temperature_mae_c']:.4f} °C; "
          f"persistence {results['one_step_persistence_mae_c']:.4f} °C")
    for minutes, m in results["horizon_results"].items():
        print(f"{minutes}-min recursive temp MAE: model {m['temperature_mae_c']:.4f} °C; "
              f"persistence {m['persistence_mae_c']:.4f} °C")
    print(f"5-min energy MAE: model {results['five_min_energy_mae_kwh']:.5f} kWh; "
          f"train-mean baseline {results['five_min_energy_mean_baseline_mae_kwh']:.5f} kWh")
    print(f"Model: {model_file}")
    print("No EnergyPlus rerun required; saved training CSVs are reused.")
    print("Days 18-19 were previously inspected; confirm on new test days before deployment.")
    if plot_file:
        print(f"Plot: {plot_file}")
    print("These are offline forecast metrics, NOT achieved MPC energy savings.")
    return results


COOKING_OPTIONS = ("skip", "light", "heavy")


def main():
    parser = argparse.ArgumentParser(description="ME 470 stabilized thermal and energy model")
    parser.add_argument("--season", choices=("summer", "winter", "both"), default="both")
    parser.add_argument("--location", choices=("Chicago", "Houston", "Los Angeles", "New York"),
                        default="Chicago")
    args = parser.parse_args()
    seasons = ("summer", "winter") if args.season == "both" else (args.season,)
    for season in seasons:
        train_one(season, args.location)


if __name__ == "__main__":
    main()
