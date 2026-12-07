"""Summer fan PINN-MPC with one live measurement: indoor air temperature."""
import argparse
import csv
from datetime import date
import json
from pathlib import Path
import re

import joblib
import numpy as np
from scipy.optimize import lsq_linear
from sklearn.compose import TransformedTargetRegressor
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from hvac_mpc import simulate


def read_case(path, cfg):
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        required = ["Date_Time", "Indoor_Temp_C", "Total_HVAC_Power_W",
                    cfg["action_column"]]
        missing = set(required) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{path.name} is missing {sorted(missing)}. "
                             "Export the applied fan command for each interval.")
        ticks = []
        measurements = []
        for row in reader:
            match = re.fullmatch(r"\s*(\d{1,2}/\d{1,2})\s+(\d{1,2}):(\d{2}):(\d{2})\s*",
                                 row["Date_Time"])
            if match is None:
                raise ValueError(f"Expected EnergyPlus interval-end timestamps in {path.name}.")
            day, hour, minute, second = match.groups()
            ticks.append((day, int(hour) * 3600 + int(minute) * 60 + int(second)))
            measurements.append([float(row[key]) for key in required[1:]])
    count = 24 * cfg["steps_per_hour"]
    expected = np.arange(1, count + 1) * 86400 / count
    if (len(ticks) != count or len({day for day, _ in ticks}) != 1
            or not np.allclose([tick for _, tick in ticks], expected, rtol=0, atol=0.01)):
        raise ValueError(f"{path.name} must contain one uninterrupted 24-hour case at the configured timestep.")
    temp, power, action = np.asarray(measurements).T
    minimum, maximum = cfg["command_levels"][0], cfg["command_levels"][-1]
    if (not np.isfinite(measurements).all() or np.any(power < 0)
            or np.any((action < minimum) | (action > maximum))):
        raise ValueError(f"Invalid temperature, total HVAC power, or fan command in {path.name}.")
    # Row i is the end of the interval driven by command i. Row 0 has no start reading.
    return temp[:-1], temp[1:], (action[1:] - minimum) / (maximum - minimum), power[1:]


def inputs(temp, action, slot, profile, cfg):
    phase = 2 * np.pi * (np.asarray(slot) - 0.5) / (24 * cfg["steps_per_hour"])
    baseline, decay, response = np.asarray(profile).T
    return np.column_stack(np.broadcast_arrays(
        temp - cfg["reference_c"], action, np.sin(phase), np.cos(phase),
        baseline, decay, response
    ))


def heat_balance(temp, action, profile, cfg):
    # Divide the one-zone energy balance by thermal capacitance.
    # Rates are in C/hour. Fan response includes the coupled HVAC response.
    baseline, decay, response = np.asarray(profile).T
    return (baseline - decay * (temp - cfg["reference_c"]) + response * action
            ) / cfg["steps_per_hour"]


def train(folder, cfg, metadata=None):
    paths = sorted(path for path in folder.glob("*.csv")
                   if re.fullmatch(r"[A-F]\d+_Summer\.csv", path.name, re.IGNORECASE))
    if len(paths) < 2:
        raise ValueError("Training folder must contain at least two A-F Summer CSV cases.")
    cases = [read_case(path, cfg) for path in paths]
    observed = np.concatenate([case[2] for case in cases])
    levels = np.array(cfg["command_levels"])
    fraction = (levels - levels[0]) / (levels[-1] - levels[0])
    for command in fraction:
        if not np.any(np.isclose(observed, command, atol=1e-4, rtol=0)):
            raise ValueError(f"No training observations at configured actuator level "
                             f"{levels[np.argmin(abs(fraction - command))]}.")
    features, targets, profiles = [], [], []
    weight = cfg["physics_weight"]
    for start, end, action, watts in cases:
        measured_delta = end - start
        design = np.column_stack((np.ones(len(start)), cfg["reference_c"] - start, action))
        profile = lsq_linear(
            np.vstack((design, np.eye(3))),
            np.r_[measured_delta * cfg["steps_per_hour"], np.zeros(3)],
            bounds=([-np.inf, 0, -np.inf], [np.inf, 3, np.inf]),
        ).x
        physics_delta = heat_balance(start, action, profile, cfg)
        # Squared loss to this target has the same minimizer as the sum of
        # squared sensor error and weighted discrete heat-balance residual.
        target_delta = (measured_delta + weight * physics_delta) / (1 + weight)
        features.append(inputs(start, action, np.arange(2, len(start) + 2), profile, cfg))
        targets.append(np.column_stack((target_delta, watts)))
        profiles.append(profile)
    model = TransformedTargetRegressor(
        regressor=make_pipeline(StandardScaler(), MLPRegressor(
            hidden_layer_sizes=(32, 16), max_iter=400, random_state=470
        )),
        transformer=StandardScaler(),
    )
    x = np.vstack(features)
    y = np.vstack(targets)
    model.fit(x, y)
    names = [path.stem for path in paths]
    labels = {}
    if metadata is not None:
        with metadata.open(newline="", encoding="utf-8-sig") as stream:
            records = {row["case"]: row for row in csv.DictReader(stream)}
        for key in ("location", "window_orientation", "baseline_occupancy"):
            if all(records.get(name, {}).get(key) for name in names):
                labels[key] = [records[name][key] for name in names]
        if not labels:
            raise ValueError("Metadata must cover every training case for at least one condition.")
    return {"model": model, "profiles": np.asarray(profiles), "config": cfg,
            "cases": names, "labels": labels}


class FanPINNMPC:
    def __init__(self, bundle):
        self.cfg = bundle["config"]
        self.model = bundle["model"]
        self.profiles = bundle["profiles"]
        self.weights = np.full(len(self.profiles), 1 / len(self.profiles))
        self.slot = 0
        self.previous_temp = None
        self.previous_action = 0.0
        self.load_bias = 0.0
        self.probe_errors = np.zeros(len(self.profiles))
        self.probe_samples = 0
        self.probe_actions = set()
        self.history = []
        self.levels = np.asarray(self.cfg["command_levels"])
        self.actions = (self.levels - self.levels[0]) / (self.levels[-1] - self.levels[0])
        self.probe_steps = round(self.cfg["probe_minutes"] * self.cfg["steps_per_hour"] / 60)
        self.hold_steps = round(self.cfg["probe_hold_minutes"] * self.cfg["steps_per_hour"] / 60)

    def predict(self, temp, action, slot):
        # Keep the startup profile mixture fixed. Forecast each candidate under
        # each profile, then average over the startup uncertainty.
        values = np.broadcast_arrays(temp, action)
        count = values[0].size
        profiles = np.tile(self.profiles, (count, 1))
        x = inputs(*(np.repeat(value.ravel(), len(self.profiles)) for value in values),
                   slot, profiles, self.cfg)
        predictions = self.model.predict(x).reshape(count, len(self.profiles), 2)
        prediction = np.einsum("npi,p->ni", predictions, self.weights)
        return prediction[:, 0] + self.load_bias, np.maximum(0, prediction[:, 1])

    def update(self, temp):
        if self.previous_temp is None:
            return
        observed = temp - self.previous_temp
        if self.slot - 1 <= self.probe_steps:
            x = inputs(self.previous_temp, self.previous_action, self.slot - 1,
                       self.profiles, self.cfg)
            delta = self.model.predict(x)[:, 0]
            self.probe_errors += (observed - delta) ** 2
            self.probe_samples += 1
            self.probe_actions.add(self.previous_action)
            if self.slot - 1 == self.probe_steps and len(self.probe_actions) > 1:
                scores = self.probe_errors / self.probe_samples
                log_weights = -(scores - scores.min()) / (2 * self.cfg["probe_noise_c"] ** 2)
                weights = np.exp(log_weights)
                self.weights = weights / weights.sum()
        predicted, _ = self.predict(self.previous_temp, self.previous_action, self.slot - 1)
        alpha = self.cfg["load_update"]
        limit = self.cfg["max_load_bias_c_per_hour"] / self.cfg["steps_per_hour"]
        self.load_bias = float(np.clip(self.load_bias + alpha * (observed - predicted[0]),
                                       -limit, limit))

    def optimize(self, temp):
        low, high = self.cfg["comfort_c"]
        dt = 1 / self.cfg["steps_per_hour"]
        temps = np.array([temp])
        last = np.array([self.previous_action])
        costs = np.zeros(1)
        first = np.zeros(1)
        horizon = min(self.cfg["horizon_steps"], self.cfg["steps_per_hour"] * 24 - self.slot + 1)
        for offset in range(horizon):
            parents = np.repeat(np.arange(len(costs)), len(self.actions))
            action = np.tile(self.actions, len(costs))
            delta, watts = self.predict(temps[parents], action, self.slot + offset)
            end = temps[parents] + delta
            violation = np.maximum(low - end, 0) + np.maximum(end - high, 0)
            score = costs[parents] + dt * (
                watts / 1000 + self.cfg["comfort_weight"] * violation ** 2
            ) + self.cfg["movement_weight"] * (action - last[parents]) ** 2
            keep = np.argsort(score, kind="stable")[:self.cfg["beam_width"]]
            first = action[keep] if offset == 0 else first[parents[keep]]
            temps, costs, last = end[keep], score[keep], action[keep]
        return float(first[0])

    def step(self, indoor_c):
        """Advance one timestep. The only external measurement is indoor temperature."""
        if not np.isfinite(indoor_c) or self.slot >= 24 * self.cfg["steps_per_hour"]:
            raise ValueError("Expected finite indoor temperature and a new controller for each test day.")
        self.slot += 1
        self.update(indoor_c)
        low, high = self.cfg["comfort_c"]
        margin = self.cfg["probe_guard_c"]
        if self.slot <= self.probe_steps and low + margin < indoor_c < high - margin:
            action = (0.0 if ((self.slot - 1) // self.hold_steps) % 2 == 0
                      else float(self.actions[self.cfg["probe_on_level_index"]]))
        else:
            action = self.optimize(indoor_c)
        _, watts = self.predict(indoor_c, action, self.slot)
        self.previous_temp, self.previous_action = indoor_c, action
        self.history.append({"slot": self.slot, "load_bias_c_per_hour":
                             self.load_bias * self.cfg["steps_per_hour"]})
        return float(self.levels[np.argmin(abs(self.actions - action))]), float(watts[0])


def energyplus_config(cfg):
    rates = {f"hvac_rate_{i}": spec for i, spec in enumerate(cfg["total_hvac_rates"])}
    return {
        **cfg,
        "variables": {"zone_temp": cfg["zone_temperature"], **rates},
        "power_keys": list(rates),
    }


def collect(args, cfg):
    rows = simulate(args, energyplus_config(cfg), Path(args.out), "collect")
    # Keep one CSV per day. Case names mirror the original summer dataset.
    start_index = args.case_index
    count = 24 * cfg["steps_per_hour"]
    for index, offset in enumerate(range(0, len(rows), count)):
        path = Path(args.out) / f"F{start_index + index:03d}_Summer.csv"
        with path.open("x", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["Date_Time", "Indoor_Temp_C",
                             cfg["action_column"], "Total_HVAC_Power_W"])
            for row in rows[offset:offset + count]:
                day = row["day"]
                seconds = round(row["slot"] * 3600 / cfg["steps_per_hour"])
                hour, remainder = divmod(seconds, 3600)
                minute, second = divmod(remainder, 60)
                writer.writerow([f"{day[5:7]}/{day[8:]} {hour:02}:{minute:02}:{second:02}",
                                 row["temp_end_c"], row["command"], row["power_w"]])


def evaluate(args, cfg, bundle):
    if not re.fullmatch(r"T\d+_Summer", args.case, re.IGNORECASE):
        raise ValueError("Label the held-out EnergyPlus IDF/EPW scenario Txx_Summer.")
    output = Path(args.out)
    ep_cfg = energyplus_config(cfg)
    baseline = simulate(args, ep_cfg, output / "baseline", "baseline")
    ctrl = FanPINNMPC(bundle)
    controlled = simulate(args, ep_cfg, output / "pinn_mpc", "mpc", controller=ctrl)
    if not np.isclose(baseline[0]["temp_start_c"], controlled[0]["temp_start_c"], atol=1e-6):
        raise RuntimeError("Baseline and PINN-MPC started from different indoor temperatures.")
    with (output / "load_estimate.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=ctrl.history[0].keys())
        writer.writeheader()
        writer.writerows(ctrl.history)

    def measures(rows):
        low, high = cfg["comfort_c"]
        temp = np.array([row["temp_end_c"] for row in rows])
        errors = np.maximum(low - temp, 0) + np.maximum(temp - high, 0)
        return {"total_hvac_kwh": sum(row["power_w"] for row in rows) / (1000 * cfg["steps_per_hour"]),
                "comfort_degree_hours_c_h": float(errors.sum() / cfg["steps_per_hour"])}

    report = {"case": args.case, "day": args.day.isoformat(),
              "baseline": measures(baseline), "pinn_mpc": measures(controlled),
              "probe_distinct_actions": len(ctrl.probe_actions),
              "startup_profile_weights": dict(zip(bundle["cases"], ctrl.weights.tolist()))}
    report["startup_condition_scores"] = {
        key: {label: float(ctrl.weights[np.array(labels) == label].sum())
              for label in sorted(set(labels))}
        for key, labels in bundle.get("labels", {}).items()
    }
    result = json.dumps(report, indent=2)
    (output / "metrics.json").write_text(result + "\n", encoding="utf-8")
    print(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    sub = parser.add_subparsers(dest="mode", required=True)
    train_cmd = sub.add_parser("train")
    train_cmd.add_argument("--summer-dir", required=True, type=Path)
    train_cmd.add_argument("--model", required=True, type=Path)
    train_cmd.add_argument("--case-metadata", type=Path)
    for name in ("collect", "test"):
        run = sub.add_parser(name)
        for key in ("energyplus", "idf", "weather", "out"):
            run.add_argument(f"--{key}", required=True)
        if name == "collect":
            run.add_argument("--start", required=True, type=date.fromisoformat)
            run.add_argument("--end", required=True, type=date.fromisoformat)
            run.add_argument("--hold-steps", default=3, type=int)
            run.add_argument("--seed", default=470, type=int)
            run.add_argument("--case-index", default=101, type=int)
        else:
            run.add_argument("--day", required=True, type=date.fromisoformat)
            run.add_argument("--case", required=True)
            run.add_argument("--model", required=True, type=Path)
    args = parser.parse_args()
    cfg = json.loads(args.config.read_text(encoding="utf-8-sig"))
    levels = cfg["command_levels"]
    steps = cfg["steps_per_hour"]
    if (len(levels) < 2 or not np.isfinite(levels).all() or sorted(set(levels)) != levels
            or not cfg["total_hvac_rates"]
            or not np.isfinite(cfg["reference_c"])
            or type(steps) is not int or steps <= 0 or 60 % steps
            or not all(type(cfg[key]) is int and cfg[key] > 0
                       for key in ("beam_width", "horizon_steps"))
            or not 1 <= cfg["probe_on_level_index"] < len(levels)
            or not 0 <= cfg["probe_minutes"] < 1440
            or cfg["probe_hold_minutes"] * steps < 60
            or not 0 < cfg["load_update"] <= 1
            or not all(np.isfinite(cfg[key]) and cfg[key] > 0 for key in
                       ("physics_weight", "probe_noise_c", "max_load_bias_c_per_hour"))
            or not all(np.isfinite(cfg[key]) and cfg[key] >= 0 for key in
                       ("comfort_weight", "movement_weight", "probe_guard_c"))
            or not np.isfinite(cfg["comfort_c"]).all()
            or not cfg["comfort_c"][0] < cfg["comfort_c"][1]):
        parser.error("Check actuator levels, timestep, physics, comfort and probing settings.")
    if args.mode == "train":
        bundle = train(args.summer_dir, cfg, args.case_metadata)
        joblib.dump(bundle, args.model)
        print(f"Trained on {len(bundle['cases'])} summer cases.")
    elif args.mode == "collect":
        if args.start > args.end or args.hold_steps < 1 or args.case_index < 1:
            parser.error("Check the collection dates, hold time and starting case index.")
        collect(args, cfg)
    else:
        bundle = joblib.load(args.model)
        if bundle["config"] != cfg:
            parser.error("Use the same configuration for training and testing.")
        evaluate(args, cfg, bundle)


if __name__ == "__main__":
    main()
