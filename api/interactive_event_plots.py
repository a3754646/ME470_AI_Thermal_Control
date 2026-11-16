"""Add a 1 PM visitor-arrival marker to ME470 interactive comparison plots.

Called after the existing create_comparison_plots(result). Saves separate
interactive PNGs in the same result directory, preserving original plots.

Does not rerun or alter PID, MPC, or EnergyPlus.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # FastAPI may run plotting in a worker thread.
import matplotlib.pyplot as plt


def add_occupancy_event_plots(result: dict, plot_info: dict) -> dict:
    """Return updated URLs/paths for annotated interactive comparison images."""
    event = result.get("occupancy_event")
    if not event:
        return plot_info

    event_hour = float(event["time_minutes"]) / 60.0
    initial_people = int(event["starting_occupants"])
    invited = int(event["invited_guests"])
    after_people = int(event["total_after_1pm"])
    cooking = result.get("cooking_event", {})
    level = cooking.get("level", "skip")
    power = cooking.get("cooking_power_w", 0)
    event_label = (
        f"1 PM: +{invited} guests ({initial_people} to {after_people}), "
        f"cooking {level} ({power:g} W)"
    )
    target = float(result["scenario"]["desired_temp_c"])

    output_dir = Path(plot_info["folder"])
    output_dir.mkdir(parents=True, exist_ok=True)
    base_url = plot_info["temperature_plot_url"].rsplit("/", 1)[0]

    pid = result["pid"]["graph"]
    mpc = result["mpc"]["graph"]
    if not pid or not mpc:
        raise ValueError("Missing PID or MPC graph data")

    def series(points, field):
        return ([float(p["time_minutes"]) / 60.0 for p in points],
                [float(p[field]) for p in points])

    def format_axis(ax, ylabel, *, zoom=False):
        ax.set_xlabel("Simulated time of day (hours)")
        ax.set_ylabel(ylabel)
        if zoom:
            ax.set_xlim(max(0.0, event_hour - 1.5), min(24.0, event_hour + 2.5))
            ax.set_xticks([12, 13, 14, 15])
        else:
            ax.set_xlim(0, 24)
            ax.set_xticks(range(0, 25, 3))
        ax.grid(True, alpha=0.25)
        ax.axvline(event_hour, color="black", linestyle="--", linewidth=1.6,
                   label=event_label, zorder=6)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    scenario = result["scenario"]
    subtitle = (f'{scenario["location"]} | {scenario["season"].title()} | '
                f'{scenario["simulated_day"]} | Setpoint {target:g}°C')

    # Full 24h temperature chart (four curves + arrival marker).
    fig, ax = plt.subplots(figsize=(12.5, 6.0), layout="constrained")
    ax.plot(*series(pid, "indoor_c"), label="PID indoor", linewidth=2.0)
    ax.plot(*series(mpc, "indoor_c"), label="MPC indoor", linewidth=2.0)
    ax.plot(*series(pid, "outdoor_c"), label="Outdoor temperature",
            linewidth=1.25, alpha=0.6)
    ax.axhline(target, linestyle=":", linewidth=1.8,
               label=f"Setpoint {target:g}°C")
    format_axis(ax, "Temperature (°C)")
    ax.set_title("Temperature Comparison — Interactive Occupancy Event\n" + subtitle,
                 loc="left")
    ax.legend(fontsize=9, loc="best", ncol=2)
    temperature_path = output_dir / "temperature_comparison_interactive.png"
    fig.savefig(temperature_path, dpi=170, facecolor="white")
    plt.close(fig)

    # Full 24h cumulative energy chart.
    fig, ax = plt.subplots(figsize=(12.5, 6.0), layout="constrained")
    for key, points, label in (("pid", pid, "PID energy"),
                               ("mpc", mpc, "MPC energy")):
        total = float(result[key]["total_hvac_energy_kwh"])
        ax.plot(*series(points, "cumulative_energy_kwh"),
                label=f"{label} ({total:.2f} kWh)", linewidth=2.0)
    format_axis(ax, "Cumulative HVAC electricity (kWh)")
    ax.set_ylim(bottom=0)
    ax.set_title("Energy Comparison — Interactive Occupancy Event\n" + subtitle,
                 loc="left")
    ax.legend(fontsize=9, loc="upper left")
    energy_path = output_dir / "energy_comparison_interactive.png"
    fig.savefig(energy_path, dpi=170, facecolor="white")
    plt.close(fig)

    # Separate zoomed plot: outdoors omitted so small indoor deviations are
    # visible without changing any physical simulation data.
    fig, ax = plt.subplots(figsize=(12.5, 5.6), layout="constrained")
    ax.plot(*series(pid, "indoor_c"), label="PID indoor", linewidth=2.0)
    ax.plot(*series(mpc, "indoor_c"), label="MPC indoor", linewidth=2.0)
    ax.axhline(target, linestyle=":", linewidth=1.8,
               label=f"Setpoint {target:g}°C")
    format_axis(ax, "Indoor temperature (°C)", zoom=True)
    ax.set_title("Indoor Temperature Near Guest Arrival (Zoomed Scale)\n" + subtitle,
                 loc="left")
    ax.legend(fontsize=9, loc="best")
    zoom_path = output_dir / "temperature_event_closeup.png"
    fig.savefig(zoom_path, dpi=170, facecolor="white")
    plt.close(fig)

    # Keep the standard 'plots' response keys so the UI still works.
    return {
        **plot_info,
        "original_temperature_plot_path": plot_info["temperature_plot_path"],
        "original_energy_plot_path": plot_info["energy_plot_path"],
        "temperature_plot_path": str(temperature_path),
        "temperature_plot_url": base_url + "/" + temperature_path.name,
        "energy_plot_path": str(energy_path),
        "energy_plot_url": base_url + "/" + energy_path.name,
        "closeup_plot_path": str(zoom_path),
        "closeup_plot_url": base_url + "/" + zoom_path.name,
    }
