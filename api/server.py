
"""
ME 470 - Adaptive Thermal Control API

FastAPI backend for the EnergyPlus building simulation.

Current functions:
    GET  /                       API status
    GET  /energyplus/locations   Available weather locations
    POST /energyplus/run         Run a 24-hour EnergyPlus simulation

The EnergyPlus routes are defined in energyplus_routes.py.

MATLAB PID/MPC comparison endpoints will be added later.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.interactive_routes import router as interactive_router
from api.energyplus_routes import router as energyplus_router
from api.random_thermal_routes import router as random_thermal_router

from pathlib import Path
from fastapi.staticfiles import StaticFiles


# -------------------------------------------------
# Create FastAPI application
# -------------------------------------------------

app = FastAPI(
    title="ME 470 Adaptive Thermal Control API",
    description=(
        "EnergyPlus HVAC simulation backend for the "
        "ME 470 Adaptive Thermal Control project."
    ),
    version="1.0.0",
)

app.include_router(interactive_router)
app.include_router(random_thermal_router)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = PROJECT_ROOT / "energyplus" / "results"

app.mount(
    "/results",
    StaticFiles(directory=str(RESULTS_DIR)),
    name="results",
)

# -------------------------------------------------
# Enable communication with the frontend
# -------------------------------------------------

# Development frontend origins.
# Update this list if your UI uses another port.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8443",
        "http://127.0.0.1:8443",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# -------------------------------------------------
# Register EnergyPlus API endpoints
# -------------------------------------------------

app.include_router(energyplus_router)


# -------------------------------------------------
# API status
# -------------------------------------------------

@app.get("/", tags=["Status"])
def status():
    return {
        "status": "online",
        "project": "ME 470 Adaptive Thermal Control",
        "simulation_engine": "EnergyPlus",
        "available_endpoints": [
            "/energyplus/locations",
            "/energyplus/run",
        ],
    }
