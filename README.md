# ME 470 AI Thermal Control

MATLAB/Simulink model predictive control (MPC) project with a Python FastAPI interface.

This guide covers **Windows**, **Intel Mac**, and **Apple Silicon Mac (M-series)**. Run commands from the **repository root** (`ME470_AI_Thermal_Control`), not from the `python/` subfolder.

## Requirements

- **MATLAB R2025b**
- **Simulink**
- **Model Predictive Control Toolbox**
- **Python 3.11** (recommended for consistency across the team)
- MATLAB Engine for Python **25.2.2** (specified in `python/requirements.txt`)
- VS Code (recommended)

Python 3.11 is compatible with MATLAB R2025b. Use the correct MATLAB installer for your operating system and processor:

| Platform | MATLAB installation | Python installation |
| --- | --- | --- |
| Windows (64-bit) | MATLAB R2025b for Windows | Python 3.11 (64-bit) |
| Intel Mac | MATLAB R2025b **for Intel Mac** | Python 3.11 macOS `universal2` installer |
| Apple Silicon Mac (M1/M2/M3/M4 etc.) | MATLAB R2025b **for Apple silicon** | Python 3.11 macOS `universal2` installer (native arm64) |

> **Important:** MATLAB R2025b is the **last MATLAB release supporting Intel Macs**. Apple Silicon and Intel MATLAB installers are different. Native Apple Silicon MATLAB also requires a supported Java 11 runtime; follow [MathWorks' Apple Silicon instructions](https://www.mathworks.com/support/requirements/apple-silicon.html).
>
> For Mac users, the [Python 3.11.9 macOS universal2 installer](https://www.python.org/downloads/release/python-3119/) works on both Intel and Apple Silicon Macs. Homebrew is **not required**.

## First-time Python setup

If you already have a working `.venv`, you do **not** need to create it again. The `.venv` folder is computer-specific: create a separate one on each machine and **do not commit it to GitHub**.

### A. Windows (PowerShell in VS Code)

1. Install Python 3.11 (64-bit) from [python.org](https://www.python.org/downloads/release/python-3119/) if needed.
2. Open the repository root in VS Code.
3. In the PowerShell terminal, run:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python --version
python -m pip install -r python/requirements.txt
```

Using `py -3.11` is intentional: your Windows default `py` may point to a newer Python release that is not supported by MATLAB R2025b.

If PowerShell blocks activation scripts, use a **temporary** setting for the current terminal, then activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### B. Intel Mac (macOS Terminal or VS Code terminal)

1. Download and install **Python 3.11.9 → macOS 64-bit universal2 installer** from [python.org](https://www.python.org/downloads/release/python-3119/).
2. If you will run MATLAB and the API **locally**, install **MATLAB R2025b for Intel Mac**, Simulink, and Model Predictive Control Toolbox first.
3. Open the repository root in VS Code and run:

```bash
uname -m              # Expected: x86_64
python3.11 --version
python3.11 -m venv .venv
source .venv/bin/activate
python --version
python -m pip install -r python/requirements.txt
```

**No Homebrew is needed.** If `uname -m` says `x86_64`, you are using an Intel architecture (or an Intel-translated shell on Apple Silicon).

### C. Apple Silicon Mac (M-series; macOS Terminal or VS Code terminal)

1. Download and install **Python 3.11.9 → macOS 64-bit universal2 installer** from [python.org](https://www.python.org/downloads/release/python-3119/).
2. If you will run MATLAB and the API **locally**, install **native Apple silicon MATLAB R2025b**, Simulink, and Model Predictive Control Toolbox. Follow [MathWorks' Apple Silicon setup instructions](https://www.mathworks.com/support/requirements/apple-silicon.html), including its Java 11 runtime requirement.
3. Use a normal **native** Terminal session (not Rosetta) and run from the repository root:

```bash
uname -m              # Expected: arm64 in a native terminal
python3.11 --version
python3.11 -m venv .venv
source .venv/bin/activate
python --version
python -m pip install -r python/requirements.txt
```

Keep **Python and MATLAB on matching architectures** (native Apple Silicon for this setup). Do not mix an Intel/Rosetta Python environment with native Apple Silicon MATLAB.

### Verify the Python environment (all platforms)

With `.venv` activated:

```bash
python --version
python -m pip show matlabengine
python -c "import numpy, scipy, pandas, matplotlib, fastapi, uvicorn, requests; print('Python dependencies OK')"
```

Expected: **Python 3.11.x** and **matlabengine 25.2.2**. A successfully installed package does not by itself confirm a working connection to MATLAB.

In VS Code, select the Python interpreter inside the repository's `.venv` (Command Palette → **Python: Select Interpreter**).

## Start the API (same procedure on all three platforms)

> The current API uses **MATLAB Engine for Python**, which connects to a **MATLAB installation/session on the same computer as the API server**. A MATLAB session shared on Windows is not directly discoverable by MATLAB Engine running on a Mac. To use your Mac only as a client, run the API server on the Windows machine and connect to its HTTP address over a network instead.

### 1. MATLAB

Open MATLAB **R2025b** and set **Current Folder** to the repository root.

Run in the MATLAB Command Window:

```matlab
run('matlab/scripts/simple_mpc_setup.m')
matlab.engine.shareEngine
```

Keep MATLAB open while the API is running.

### 2. VS Code / terminal

Open a terminal in the repository root. Activate your existing environment:

**Windows PowerShell:**

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn api.server:app
```

**Intel Mac or Apple Silicon Mac:**

```bash
source .venv/bin/activate
python -m uvicorn api.server:app
```

The server runs at `http://127.0.0.1:8000` by default.

### 3. Browser

Open the API documentation in the browser **on the computer running the API server**:

http://127.0.0.1:8000/docs

Test these endpoints in order:

1. `POST /setpoints`
2. `POST /simulation/reset`
3. `POST /simulation/step`

Each simulation step advances **300 simulated seconds**.

## Stop the API

Press **Ctrl+C** in the terminal running Uvicorn. You can then stop MATLAB. To leave the virtual environment, run `deactivate`.

## Troubleshooting

| Problem | What to do |
| --- | --- |
| `Could not open requirements file: requirements.txt` | Run the installation from the repository root with **`python -m pip install -r python/requirements.txt`**. |
| `python` uses the wrong version | Activate `.venv`, then run `python --version`. On Windows, create the environment with `py -3.11`; on Mac, use `python3.11`. |
| `No module named matlab.engine` | Activate `.venv` and run `python -m pip show matlabengine`, then install dependencies if missing. |
| `matlabengine` cannot install on Mac | Verify MATLAB **R2025b is installed locally**, its processor architecture matches Python, and you are using Python 3.11. |
| API cannot connect to MATLAB | Start MATLAB, run the setup script, run `matlab.engine.shareEngine`, and keep MATLAB open on the **same machine as the API server**. |
| PowerShell says running scripts is disabled | Use the `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` command above, then activate `.venv`. |
| Mac terminal says `./.venv/Scripts/Activate.ps1` not found | That path is for Windows. On Mac use `source .venv/bin/activate`. |
| Browser cannot reach `127.0.0.1:8000` | Verify Uvicorn is running on **that computer**; `127.0.0.1` never refers to a different computer. |

## References

- [MathWorks: Python versions compatible with MATLAB](https://www.mathworks.com/support/requirements/python-compatibility.html)
- [MathWorks: MATLAB on Apple Silicon Macs](https://www.mathworks.com/support/requirements/apple-silicon.html)
- [MathWorks: MATLAB R2025b system requirements for Mac (PDF)](https://www.mathworks.com/content/dam/mathworks/mathworks-dot-com/support/sysreq/files/system-requirements-release-2025b-macintosh.pdf)
- [MATLAB Engine for Python 25.2.2](https://pypi.org/project/matlabengine/25.2.2/)
