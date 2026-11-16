# ME 470 — Adaptive Thermal Control

An EnergyPlus-based HVAC thermal-control simulation that compares a MATLAB **PID baseline** with a MATLAB **seasonal MPC prototype** through a Python **FastAPI** interface.

The current workflow runs a building thermal model in EnergyPlus, applies MATLAB controller commands through the EnergyPlus Python API, and generates plots comparing indoor temperature tracking and cumulative HVAC energy consumption. The prototype evaluates scenarios with different locations, seasons, occupancy levels, and desired indoor temperatures.

> **Current scope:** The running comparison uses a simulated building and supervisory HVAC availability control—not a physical test chamber. The present seasonal MPC is a prototype; adaptive/PINN-enhanced control is a project development goal, **not** a feature claimed to be implemented by this README.

## System overview

```text
Scenario inputs (location / season / occupants / setpoint)
                         |
                         v
                 FastAPI (Python)
                         |
            +------------+------------+
            |                         |
            v                         v
      MATLAB PID                 MATLAB MPC
            |                         |
            +------------+------------+
                         |
                         v
           EnergyPlus building simulation
                         |
                         v
       Temperature / energy results (JSON)
                         |
                         v
         PNG plots + API response (optional)
```

The current implementation uses MATLAB Engine for Python to call the controller functions and EnergyPlus's Python API to access simulated sensors and HVAC availability actuators. The control actions are supervisory requests; the underlying EnergyPlus equipment and thermostat logic still determine actual HVAC operation.

## Main project files

| Path | Purpose |
| --- | --- |
| `api/server.py` | FastAPI application and route registration |
| `api/energyplus_routes.py` | Scenario endpoints and comparison-plot generation |
| `api/tradeshow_simulation.py` | EnergyPlus simulation and MATLAB-controller orchestration |
| `api/energyplus_adapter.py` | EnergyPlus executable/configuration paths and supporting helpers |
| `matlab/scripts/me470_legacy_pid_step.m` | PID baseline controller |
| `matlab/scripts/me470_seasonal_mpc_step.m` | Current seasonal MPC prototype |
| `energyplus/` | Building models (`.epJSON`), weather files (`.epw`), and local results |
| `python/requirements.txt` | Python dependency installation list |
| `python/test_setup.py` | Optional checks for Python packages, EnergyPlus, and MATLAB Engine |
| `ui/` | User-interface development |

The older two-zone Simulink model and `simple_mpc_setup.m` script belong to an earlier demonstration and are **not required** to run the current EnergyPlus comparison.

## Requirements

- **MATLAB R2025b**, installed locally on the computer running the API
- **Python 3.11** (use the same minor version across team members)
- **MATLAB Engine for Python 25.2.2** (as specified in `python/requirements.txt`)
- **EnergyPlus 26.2.0** — use the correct operating-system/processor installer
- Python libraries specified in `python/requirements.txt`, including FastAPI and Matplotlib for plots
- VS Code or another code editor (recommended)

**Simulink** and **Model Predictive Control Toolbox** are relevant to legacy Simulink development or future MATLAB/Simulink work. They are not startup steps for the current API comparison; do not run the archived `simple_mpc_setup.m` file.

| Platform | MATLAB | EnergyPlus |
| --- | --- | --- |
| Windows (64-bit) | MATLAB R2025b for Windows | EnergyPlus 26.2.0 for Windows |
| Intel Mac (`x86_64`) | MATLAB R2025b for Intel Mac | EnergyPlus 26.2.0 macOS **x86_64** |
| Apple Silicon Mac (`arm64`) | MATLAB R2025b for Apple Silicon | EnergyPlus 26.2.0 macOS **arm64** |

> MATLAB R2025b is the final MATLAB release supporting Intel Macs. On Apple Silicon, keep Python, MATLAB, and EnergyPlus on compatible native architectures. MATLAB's Apple Silicon setup may require additional prerequisites; see MathWorks' instructions linked below.

### Download links

- [EnergyPlus 26.2.0 official release](https://github.com/NatLabRockies/EnergyPlus/releases/tag/v26.2.0)
- [Python 3.11.9 installers](https://www.python.org/downloads/release/python-3119/)
- [MATLAB Python compatibility](https://www.mathworks.com/support/requirements/python-compatibility.html)
- [MATLAB on Apple Silicon](https://www.mathworks.com/support/requirements/apple-silicon.html)

## 1. Clone or update the repository

For a **first-time download**, open a terminal where you want the project and run:

```bash
git clone YOUR_GITHUB_REPOSITORY_URL
cd ME470_AI_Thermal_Control
```

If you already have a clone, enter the repository and pull the latest commit on your **current branch**:

```bash
git pull
```

If the team uses `api`, `model`, or `ui` branches, check the branch before pulling:

```bash
git branch --show-current
```

Run all following commands from the **repository root** (`ME470_AI_Thermal_Control`), not the `python/` subfolder.

## 2. Create the Python environment (first-time setup only)

Each computer needs its own `.venv`. Do not copy `.venv` between Windows and macOS and do not commit it to GitHub.

### Windows — PowerShell

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python --version
python -m pip install -r python/requirements.txt
```

If PowerShell blocks activation, temporarily allow it for the current terminal session:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### Intel Mac or Apple Silicon Mac — Terminal

```bash
uname -m                        # x86_64 = Intel; arm64 = Apple Silicon
python3.11 -m venv .venv
source .venv/bin/activate
python --version
python -m pip install -r python/requirements.txt
```

Use a native `arm64` Python installation with native Apple Silicon MATLAB. Homebrew is not required if Python is installed from python.org.

### Verify Python packages

With `.venv` active:

```bash
python --version
python -m pip show matlabengine
python -c "import numpy, scipy, pandas, matplotlib, fastapi, uvicorn, requests; print('Python dependencies OK')"
```

Expected: Python **3.11.x** and the configured MATLAB Engine version. If Matplotlib is missing, install it and add it to `python/requirements.txt` so teammates can reproduce your environment.

### Verify the complete environment (optional)

After saving `python/test_setup.py` with the environment-check code, run it from the **repository root** to check Python imports, the EnergyPlus executable, the EnergyPlus Python API, and availability of a shared MATLAB session. This is a setup check; it **does not run a PID/MPC EnergyPlus simulation**.

**Windows (PowerShell):**

```powershell
.\.venv\Scripts\Activate.ps1
python python/test_setup.py
```

**Intel or Apple Silicon Mac (Terminal):**

```bash
source .venv/bin/activate
export PYTHONPATH="/Applications/EnergyPlus-26-2-0:$PYTHONPATH"
python python/test_setup.py
```

Change the EnergyPlus path if you installed it in another location. For a successful MATLAB session check, open MATLAB and run `matlab.engine.shareEngine` first; the script can still report that the other dependencies are available when MATLAB is not shared.

## 3. Install and configure EnergyPlus 26.2.0

Download the appropriate installer from the [official EnergyPlus 26.2.0 release](https://github.com/NatLabRockies/EnergyPlus/releases/tag/v26.2.0).

### Windows

A common installation location is:

```text
C:\EnergyPlusV26-2-0\energyplus.exe
```

Verify in PowerShell:

```powershell
& "C:\EnergyPlusV26-2-0\energyplus.exe" --version
```

If installed elsewhere, configure your code or the `ENERGYPLUS_EXE` environment variable accordingly.

### Intel Mac / Apple Silicon Mac

For an installation under `/Applications/EnergyPlus-26-2-0`, verify:

```bash
/Applications/EnergyPlus-26-2-0/energyplus --version
```

Expose the EnergyPlus Python API to the current terminal session:

```bash
export PYTHONPATH="/Applications/EnergyPlus-26-2-0:${PYTHONPATH:-}"
python -c "from pyenergyplus.api import EnergyPlusAPI; print('EnergyPlus Python API connected')"
```

You can also explicitly specify the executable location:

```bash
export ENERGYPLUS_EXE="/Applications/EnergyPlus-26-2-0/energyplus"
```

**Cross-platform code requirement:** `api/energyplus_adapter.py` must use a valid executable path on the current OS (preferably honoring the `ENERGYPLUS_EXE` environment variable). Do not leave `C:\EnergyPlusV26-2-0\energyplus.exe` hardcoded for all platforms.

### Create the output folder

Generated simulation results are intentionally ignored by Git. On a new clone, create the local results folder before starting the API:

**Windows PowerShell:**

```powershell
New-Item -ItemType Directory -Force .\energyplus\results | Out-Null
```

**macOS:**

```bash
mkdir -p energyplus/results
```

This matters if FastAPI mounts `energyplus/results/` for static graph URLs during startup.

## 4. Share MATLAB Engine

Open MATLAB R2025b **on the same computer running the Python API**.

In MATLAB's **Command Window**, run:

```matlab
matlab.engine.shareEngine
```

Keep MATLAB open while using the API. There is no need to run the archived `simple_mpc_setup.m` or load the old `baseline` Simulink model for the current EnergyPlus PID/MPC comparison.

Optionally verify the shared session from an activated Python environment:

```bash
python -c "import matlab.engine; print(matlab.engine.find_matlab())"
```

The Python process must be able to locate the active MATLAB controller functions in `matlab/scripts/`; the current runner should configure its MATLAB search path accordingly.

## 5. Start the FastAPI server

Activate `.venv` from the repository root first if it is not already active.

### Windows PowerShell

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn api.server:app --reload
```

### macOS Terminal

```bash
source .venv/bin/activate
export PYTHONPATH="/Applications/EnergyPlus-26-2-0:${PYTHONPATH:-}"
export MPLBACKEND=Agg
python -m uvicorn api.server:app --reload
```

`MPLBACKEND=Agg` ensures PNG generation uses a noninteractive Matplotlib renderer. The plotting module should also set `matplotlib.use('Agg')` **before** `import matplotlib.pyplot as plt`, particularly because FastAPI may execute plotting from a worker thread on macOS.

Open the API documentation:

**http://127.0.0.1:8000/docs**

## 6. Run a PID vs. MPC comparison

Use the current main endpoints:

| Endpoint | Purpose |
| --- | --- |
| `GET /energyplus/locations` | List supported weather locations |
| `GET /energyplus/seasons` | List supported seasons |
| `POST /simulation/compare` | Run PID and MPC and return comparison data |
| `POST /simulation/compare/plots` | Run comparison, save graphs and JSON, and return graph URLs |

In Swagger, select **POST `/simulation/compare/plots`**, choose **Try it out**, and use this example request:

```json
{
  "location": "Chicago",
  "season": "summer",
  "occupants": 4,
  "desired_temp_c": 24
}
```

Scenario inputs include:

- `location`: `Chicago`, `Houston`, `Los Angeles`, or `New York`
- `season`: `summer` or `winter`
- `occupants`: integer from `0` through `10`
- `desired_temp_c`: optional setpoint; the current defaults are **24 °C in summer** and **22 °C in winter**. Current accepted ranges are **22–30 °C in summer** and **18–24 °C in winter**.

The current comparison runs the PID and MPC controllers against equivalent EnergyPlus scenarios for a selected day. The default model dates are **July 15** (summer) and **January 15** (winter), with weather determined by the selected EPW file.

### Outputs

The temperature graph includes **PID indoor temperature**, **MPC indoor temperature**, **outdoor temperature**, and the **desired setpoint**. The energy graph compares **cumulative HVAC energy** for the two controllers.

Generated files are stored locally under a run-specific directory, for example:

```text
energyplus/
└── results/
    └── api_plots/
        └── summer_<run-id>/
            ├── temperature_comparison.png
            ├── energy_comparison.png
            └── comparison_result.json
```

The files remain on that computer even if the API is stopped. Graph URLs are available while the FastAPI server is running and serving the results directory. If graph generation fails, the EnergyPlus simulation may still have completed; inspect the FastAPI terminal for the plotting error.

### Legacy endpoints

Endpoints such as `POST /setpoints` and `POST /simulation/step` belong to the earlier Simulink demonstration. They are **not** the recommended way to test the current EnergyPlus PID/MPC comparison and may depend on legacy model files that have been archived.

## 7. GitHub and generated files

Keep project source code, active MATLAB controllers, EnergyPlus models, and required weather files in GitHub. Keep large or regenerable simulation outputs **local**.

A recommended `.gitignore` includes:

```gitignore
.venv/
__pycache__/
*.py[cod]
slprj/
/energyplus/results/
```

If `energyplus/results/` was previously committed, add the ignore rule and remove it from tracking **without deleting local files**:

```bash
git rm -r --cached -- energyplus/results
git add .gitignore
git commit -m "Stop tracking generated EnergyPlus results"
git push
```

Only run `git rm --cached` when Git is already tracking files in that folder (`git ls-files -- energyplus/results`). This removes the directory from the latest repository snapshot, not from earlier Git history.

For meetings, copy any PNGs you want to share into a small **tracked** `meeting_materials/` folder or transfer them separately. Files under ignored `energyplus/results/` will not appear in a fresh clone.

## 8. Stopping the API

Press **Ctrl+C** in the terminal running Uvicorn. Close MATLAB when no longer needed. To exit the Python environment, run:

```bash
deactivate
```

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `No module named matlab.engine` | Activate `.venv`, then install/check `matlabengine` using `python -m pip install -r python/requirements.txt`. |
| `No module named pyenergyplus` on Mac | Set `PYTHONPATH` to the EnergyPlus installation root before launching Python/Uvicorn. |
| `EnergyPlus not found: C:\...` on Mac | Update `ENERGYPLUS_EXE` detection to use the macOS executable path. |
| MATLAB Engine cannot connect | In MATLAB, run `matlab.engine.shareEngine` and keep the shared session open on the **same computer** as FastAPI. |
| Missing `matlab/scripts/*.m` controller functions | Ensure the active MATLAB controller scripts exist and are on MATLAB's search path. |
| `Cannot create a GUI FigureManager outside the main thread` | Use Matplotlib's `Agg` backend before importing `pyplot` or set `MPLBACKEND=Agg` before server startup. |
| FastAPI fails while mounting `/results` | Create `energyplus/results/` (or update the server to create it automatically). |
| No graphs in GitHub | Expected: `energyplus/results/` is ignored. Copy meeting images into a tracked directory if needed. |
| PowerShell blocks `.venv` activation | Use `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, then activate. |
| `127.0.0.1:8000` unreachable | Confirm Uvicorn is running on that computer. `127.0.0.1` is local to each machine. |
| Old `/simulation/step` behavior differs | That is the legacy Simulink workflow; use `/simulation/compare` for the current EnergyPlus simulation. |

## References

- [EnergyPlus official website](https://energyplus.net/)
- [EnergyPlus 26.2.0 releases/downloads](https://github.com/NatLabRockies/EnergyPlus/releases/tag/v26.2.0)
- [MathWorks: MATLAB and Python compatibility](https://www.mathworks.com/support/requirements/python-compatibility.html)
- [MathWorks: MATLAB on Apple Silicon Macs](https://www.mathworks.com/support/requirements/apple-silicon.html)
- [MathWorks: MATLAB R2025b Mac system requirements](https://www.mathworks.com/content/dam/mathworks/mathworks-dot-com/support/sysreq/files/system-requirements-release-2025b-macintosh.pdf)
- [MATLAB Engine for Python 25.2.2](https://pypi.org/project/matlabengine/25.2.2/)
