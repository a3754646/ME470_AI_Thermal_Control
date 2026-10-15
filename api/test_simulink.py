import matlab
import matlab.engine
from pathlib import Path

MODEL_FILE = (
    Path(__file__).resolve().parents[1]
    / "matlab"
    / "models"
    / "baseline.slx"
)

MODEL = MODEL_FILE.stem

eng = matlab.engine.connect_matlab()

if not MODEL_FILE.is_file():
    raise FileNotFoundError(f"Cannot find: {MODEL_FILE}")

eng.load_system(str(MODEL_FILE), nargout=0)

print("Connecting to MATLAB...")

inputs = [
    [1.0, 1.0],
    [2.0, 0.0]
]

for values in inputs:

    # Send values from Python to MATLAB
    eng.workspace["u_python"] = matlab.double([
        [values[0]],
        [values[1]]
    ])

    print(f"\nInput sent: {values}")

    # Run Simulink
    eng.eval(f"simOut = sim('{MODEL}');", nargout=0)

    # Read output from Simulink
    result = eng.eval(
        "simOut.y_out.Data(end,:)",
        nargout=1
    )

    print("Output received:", result)

print("Communication test complete!")

eng.quit()
