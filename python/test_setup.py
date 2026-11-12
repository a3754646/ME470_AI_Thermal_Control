
import importlib
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

print("ME 470 — Environment Check")
print("-" * 35)
print(f"Python: {sys.version.split()[0]}")

packages = [
    "numpy",
    "scipy",
    "pandas",
    "matplotlib",
    "fastapi",
    "uvicorn",
    "requests",
    "matlab.engine",
]

all_ok = True

for name in packages:
    try:
        importlib.import_module(name)
        print(f"[OK] {name}")
    except Exception as exc:
        print(f"[FAIL] {name}: {exc}")
        all_ok = False

# Check EnergyPlus executable
try:
    from api.energyplus_adapter import ENERGYPLUS_EXE

    if ENERGYPLUS_EXE.is_file():
        print(f"[OK] EnergyPlus: {ENERGYPLUS_EXE}")
    else:
        print(f"[FAIL] EnergyPlus not found: {ENERGYPLUS_EXE}")
        all_ok = False
except Exception as exc:
    print(f"[FAIL] EnergyPlus configuration: {exc}")
    all_ok = False

# Check EnergyPlus Python API
try:
    from pyenergyplus.api import EnergyPlusAPI
    print("[OK] EnergyPlus Python API")
except Exception as exc:
    print(f"[FAIL] EnergyPlus Python API: {exc}")
    all_ok = False

# Check shared MATLAB sessions
try:
    import matlab.engine

    sessions = matlab.engine.find_matlab()
    if sessions:
        print(f"[OK] Shared MATLAB: {', '.join(sessions)}")
    else:
        print("[INFO] MATLAB installed, but no shared session found")
except Exception as exc:
    print(f"[INFO] MATLAB session check unavailable: {exc}")

print("-" * 35)
print("Environment ready!" if all_ok else "Some checks failed.")
sys.exit(0 if all_ok else 1)
