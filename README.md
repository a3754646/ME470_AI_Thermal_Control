
# ME 470 AI Thermal Control

## Requirements

- MATLAB R2025b
- Simulink
- Model Predictive Control Toolbox
- Python 3.11

## First-time Python setup

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r python/requirements.txt
```

## Start the API

### 1. MATLAB

Set MATLAB's Current Folder to the project root.

Run:

```matlab
run('matlab/scripts/simple_mpc_setup.m')
matlab.engine.shareEngine
```

### 2. VS Code

Open the project root and activate the environment:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn api.server:app
```

### 3. Browser

Open:

http://127.0.0.1:8000/docs

Test:
1. POST /setpoints
2. POST /simulation/reset
3. POST /simulation/step

Each simulation step advances 300 simulated seconds.

## Stop the API

Press Ctrl+C in the VS Code terminal.
