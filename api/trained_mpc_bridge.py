"""Bridge between the 1-zone EnergyPlus demo and MATLAB trained stable-v3 MPC.

Keeps the 1PM visitor decision causally honest: future guests/cooking are only
supplied once the UI has submitted the choice. Weather is held constant over
12 prediction steps until a weather forecast input is implemented.
"""
from __future__ import annotations


def trained_mpc_step(engine, *, indoor_c, outdoor_c, target_c, occupants,
                     previous_command_c, season, minute, previous_indoor_c,
                     occupancy_checkpoint, location):
    if location != "Chicago":
        raise ValueError(
            "Stable v3 models were trained only for Chicago. "
            "Train and validate additional city models before enabling their MPC."
        )
    import matlab

    # lag is the indoor-temperature difference over the previous 5-min interval.
    lag_delta = (float(indoor_c) - float(previous_indoor_c)) if previous_indoor_c is not None else 0.0
    future_occ = []
    future_cooking_w = []
    for i in range(12):
        t_hour = (float(minute) + 5*i) / 60.0
        if occupancy_checkpoint is None:
            future_occ.append(float(occupants))
            future_cooking_w.append(0.0)
        elif float(minute) < 60.0 * occupancy_checkpoint.checkpoint_hour - 1e-6:
            # CRITICAL: MPC replay already has the visitor's eventual choice
            # saved before EnergyPlus starts. Do not reveal it before 1 PM!
            # Otherwise MPC gets an unfair pre-cooling preview of the event.
            future_occ.append(float(occupants))
            future_cooking_w.append(0.0)
        else:
            # Once the visitor has made the choice, its duration is known.
            future_occ.append(float(occupancy_checkpoint.occupants_at(t_hour)))
            future_cooking_w.append(float(occupancy_checkpoint.cooking_power_at(t_hour)))

    return float(engine.me470_seasonal_mpc_step(
        float(indoor_c), float(outdoor_c), float(target_c), float(occupants),
        float(previous_command_c), str(season), float(minute), float(lag_delta),
        matlab.double([future_occ]), matlab.double([future_cooking_w]),
        str(location), nargout=1,
    ))
