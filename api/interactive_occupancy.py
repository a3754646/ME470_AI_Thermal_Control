"""EnergyPlus one-time 1:00 PM occupancy checkpoint (single process)."""
from __future__ import annotations

from threading import Event, Lock


COOKING_WATTS = {"skip": 0.0, "light": 600.0, "heavy": 1800.0}
COOKING_END_HOUR = 15.0  # cooking runs 1 PM to 3 PM
COOKING_EQUIPMENT_NAME = "Scenario Cooking"


class OccupancyCheckpoint:
    def __init__(self, starting_people=2, checkpoint_hour=13.0, selected_guests=None, selected_cooking=None):
        self.starting_people = int(starting_people)
        self.checkpoint_hour = float(checkpoint_hour)
        self.selected_guests = selected_guests  # None: ask visitor; integer: replay.
        if selected_cooking is not None and selected_cooking not in COOKING_WATTS:
            raise ValueError("Cooking must be skip, light or heavy")
        self.selected_cooking = selected_cooking  # None: ask visitor; string: replay.
        self.status = "running"
        self._reached = False
        self._resume = Event()
        self._lock = Lock()

    def wait_at_checkpoint(self):
        with self._lock:
            if self._reached:
                return
            self._reached = True
            if self.selected_guests is not None and self.selected_cooking is not None:
                return
            self.status = "waiting_for_guests"

        # Blocks the *simulation thread*, never a FastAPI request handler.
        self._resume.wait()
        with self._lock:
            if self.status != "failed":
                self.status = "running"

    def invite(self, guests, cooking="skip"):
        if guests not in (0, 2, 4):
            raise ValueError("Choose 0, 2, or 4 invited guests")
        if cooking not in COOKING_WATTS:
            raise ValueError("Cooking must be skip, light or heavy")
        with self._lock:
            if self.status != "waiting_for_guests":
                raise ValueError("Simulation is not waiting for guests")
            self.selected_guests = guests
            self.selected_cooking = cooking
            self._resume.set()

    def fail(self):
        # Unblock a pending EnergyPlus callback if the job fails/cancels.
        with self._lock:
            self.status = "failed"
            self._resume.set()

    def occupants_at(self, time_hour):
        if time_hour < self.checkpoint_hour:
            return self.starting_people
        return self.starting_people + (self.selected_guests or 0)

    def cooking_power_at(self, time_hour):
        if self.checkpoint_hour <= time_hour < COOKING_END_HOUR:
            return COOKING_WATTS[self.selected_cooking or "skip"]
        return 0.0

    def snapshot(self):
        with self._lock:
            return {
                "status": self.status,
                "starting_people": self.starting_people,
                "checkpoint_hour": self.checkpoint_hour,
                "selected_guests": self.selected_guests,
                "selected_cooking": self.selected_cooking,
                "cooking_power_w": COOKING_WATTS[self.selected_cooking or "skip"],
            }


def register_occupancy_callback(ep_api, state, checkpoint, errors):
    """Apply a People actuator at each zone timestep in the weather run.

    A callback exception must be recorded, not raised across a ctypes/C boundary.
    """
    exchange = ep_api.exchange
    actuator_handle = -1
    cooking_handle = -1

    def callback(s):
        nonlocal actuator_handle, cooking_handle
        if errors:
            return
        try:
            if not exchange.api_data_fully_ready(s) or exchange.warmup_flag(s):
                return
            # 3 means the weather-file run period, excluding sizing environments.
            if exchange.kind_of_sim(s) != 3:
                return

            if actuator_handle == -1:
                actuator_handle = exchange.get_actuator_handle(
                    s, "People", "Number of People", "Scenario Occupants"
                )
                if actuator_handle == -1:
                    raise RuntimeError(
                        "EnergyPlus People/Number of People actuator not found "
                        "for 'Scenario Occupants'. Check the model object name."
                    )

            if cooking_handle == -1:
                cooking_handle = exchange.get_actuator_handle(
                    s, "ElectricEquipment", "Electricity Rate", COOKING_EQUIPMENT_NAME
                )
                if cooking_handle == -1:
                    raise RuntimeError(
                        "EnergyPlus ElectricEquipment/Electricity Rate actuator "
                        "not found for 'Scenario Cooking'. Check scenario creation."
                    )

            # current_time is END of current timestep; subtract duration to
            # address 13:00 exactly, before the 13:00-13:01 heat balance.
            start_hour = exchange.current_time(s) - exchange.zone_time_step(s)
            if start_hour >= checkpoint.checkpoint_hour - 1e-6:
                checkpoint.wait_at_checkpoint()

            if checkpoint.snapshot()["status"] == "failed":
                return
            new_count = checkpoint.occupants_at(start_hour)
            exchange.set_actuator_value(s, actuator_handle, float(new_count))
            exchange.set_actuator_value(
                s, cooking_handle, float(checkpoint.cooking_power_at(start_hour))
            )

        except Exception as exc:
            errors.append(f"Interactive occupancy/cooking callback failed: {exc}")
            checkpoint.fail()

    ep_api.runtime.callback_begin_zone_timestep_before_init_heat_balance(
        state, callback,
    )
    return callback
