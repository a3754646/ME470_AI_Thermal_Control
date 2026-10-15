from pathlib import Path
from threading import Lock
import logging

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
import matlab
import matlab.engine

app = FastAPI(title="ME 470 Control API")

# This simplified Simulink plant models changes relative to 22 C.
BASE_TEMPERATURE_C = 22.0
SIM_DT = 300.0  # 5 simulated minutes per step

MODEL_FILE = (
    Path(__file__).resolve().parents[1]
    / "matlab"
    / "models"
    / "baseline.slx"
)
MODEL = MODEL_FILE.stem

# These are ABSOLUTE room-temperature targets, in Celsius.
setpoints_c = [23.0, 24.0]

engine = None
engine_lock = Lock()
simulation_time = 0.0
has_saved_state = False


class SetpointRequest(BaseModel):
    temperatures_c: list[float] = Field(min_length=2, max_length=2)


class MeasurementRequest(BaseModel):
    temperatures_c: list[float] = Field(min_length=2, max_length=2)
    dt_seconds: float = Field(gt=0)


class SimulinkRequest(BaseModel):
    inputs: list[float] = Field(min_length=2, max_length=2)


def get_matlab_engine():
    global engine
    if engine is None:
        if not MODEL_FILE.is_file():
            raise FileNotFoundError(f"Model not found: {MODEL_FILE}")
        print("Connecting to shared MATLAB session...")
        engine = matlab.engine.connect_matlab()
        engine.load_system(str(MODEL_FILE), nargout=0)
        print(f"Loaded Simulink model: {MODEL}")
    return engine


@app.get("/")
def status():
    return {"status": "online", "model": MODEL}


@app.get("/setpoints")
def read_setpoints():
    with engine_lock:
        return {"setpoints_c": setpoints_c.copy()}


@app.post("/setpoints")
def update_setpoints(data: SetpointRequest):
    with engine_lock:
        setpoints_c[:] = data.temperatures_c
        return {
            "setpoints_c": setpoints_c.copy(),
            "reference_deviations_c": [
                value - BASE_TEMPERATURE_C for value in setpoints_c
            ],
        }


# Kept only for your original Python-only demonstration.
# This P controller does NOT drive baseline.slx or its MPC.
@app.post("/control/step", deprecated=True)
def demo_proportional_controller(data: MeasurementRequest):
    with engine_lock:
        targets = setpoints_c.copy()
    kp = 0.25
    commands = [
        round(max(-1.0, min(1.0, kp * (target - measured))), 3)
        for target, measured in zip(targets, data.temperatures_c)
    ]
    return {
        "controller": "P-demo only; NOT connected to Simulink MPC",
        "commands": commands,
        "setpoints_c": targets,
    }


# Standalone full-run test. This is separate from /simulation/step.
# Its inputs are reference deviations, NOT absolute Celsius temperatures.
@app.post("/simulink/run", deprecated=True)
def run_simulink_independently(data: SimulinkRequest):
    with engine_lock:
        try:
            eng = get_matlab_engine()
            eng.workspace["u_python"] = matlab.double(
                [[data.inputs[0]], [data.inputs[1]]]
            )
            eng.eval(f"simOut = sim('{MODEL}');", nargout=0)
            result = eng.eval("simOut.y_out.Data(end,:)", nargout=1)
            deviations = [float(v) for v in result[0]]
        except Exception as exc:
            logging.exception("Full Simulink simulation failed")
            raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {
        "model": MODEL,
        "reference_deviations_c": data.inputs,
        "output_deviations_c": deviations,
        "temperatures_c": [BASE_TEMPERATURE_C + y for y in deviations],
    }


@app.post("/simulation/reset")
def reset_simulation():
    global simulation_time, has_saved_state
    with engine_lock:
        try:
            eng = get_matlab_engine()
            eng.eval(
                "clear api_saved_operating_point stepOut api_output simIn",
                nargout=0,
            )
            simulation_time = 0.0
            has_saved_state = False
            print("Simulation reset to t=0 s")
        except Exception as exc:
            logging.exception("Simulation reset failed")
            raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {"status": "reset", "time_s": simulation_time}


@app.post("/simulation/step")
def simulation_step():
    """Advance 300 simulated seconds using the setpoints stored in /setpoints."""
    global simulation_time, has_saved_state

    with engine_lock:
        try:
            eng = get_matlab_engine()
            targets_c = setpoints_c.copy()
            references = [
                temp - BASE_TEMPERATURE_C for temp in targets_c
            ]

            # Constant block 'u_python' must connect to MPC 'ref',
            # NOT directly to the State-Space plant input.
            eng.workspace["u_python"] = matlab.double(
                [[references[0]], [references[1]]]
            )

            if has_saved_state:
                snapshot_time = float(
                    eng.eval(
                        "api_saved_operating_point.snapshotTime", nargout=1
                    )
                )
            else:
                snapshot_time = 0.0

            stop_time = round(snapshot_time + SIM_DT, 9)
            print(f"\nSimulink: {snapshot_time} -> {stop_time} s")
            print(f"Targets (C): {targets_c}")
            print(f"References (deviation from 22 C): {references}")

            commands = (
                f"simIn = Simulink.SimulationInput('{MODEL}');"
                "simIn = setVariable(simIn, 'u_python', u_python);"
                "simIn = setModelParameter(simIn, "
                f"'StopTime', '{stop_time:g}', "
                "'SaveFinalState', 'on', "
                "'SaveOperatingPoint', 'on');"
            )

            if has_saved_state:
                commands += (
                    "simIn = setInitialState("
                    "simIn, api_saved_operating_point);"
                )
            else:
                commands += (
                    "simIn = setModelParameter(simIn, 'StartTime', '0');"
                )

            commands += (
                "stepOut = sim(simIn);"
                "api_saved_operating_point = stepOut.xFinal;"
                "api_output = stepOut.y_out.Data(end,:);"
            )
            eng.eval(commands, nargout=0)

            actual_time = float(
                eng.eval("api_saved_operating_point.snapshotTime", nargout=1)
            )
            if abs(actual_time - stop_time) > 1e-6:
                raise RuntimeError(
                    f"Expected Simulink time {stop_time}, got {actual_time}. "
                    "Check the model fixed-step setting (expected 300 s)."
                )

            output_data = eng.workspace["api_output"]
            deviations = [float(v) for v in output_data[0]]
            temperatures_c = [
                BASE_TEMPERATURE_C + value for value in deviations
            ]
            errors_c = [
                target - actual
                for target, actual in zip(targets_c, temperatures_c)
            ]

            simulation_time = actual_time
            has_saved_state = True
            print(f"Actual temperatures (C): {temperatures_c}")

        except Exception as exc:
            logging.exception("Simulation step failed")
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {
        "time_s": simulation_time,
        "setpoints_c": targets_c,
        "reference_deviations_c": references,
        "output_deviations_c": deviations,
        "temperatures_c": temperatures_c,
        "tracking_errors_c": errors_c,
        "model": MODEL,
    }