ME 470 MATLAB PID baseline integration update

Replace only:
  api/tradeshow_simulation.py
Add:
  matlab/scripts/me470_legacy_pid_step.m

Do not change api/server.py, api/energyplus_routes.py, or the existing seasonal MATLAB MPC.

MATLAB command: matlab.engine.shareEngine
Windows project root:
  python -m py_compile .\api\tradeshow_simulation.py
  python -m uvicorn api.server:app --reload
Swagger: POST /simulation/compare

This PID is fixed-gain and 30-minute time-proportioning. It supervises PTAC availability, not compressor speed.
