import type { InitialSimulationConfig, SimulationResult, ThermalLoadChange } from '../types'
import { parseSimulationCsv } from '../utils/csv'
import { clampTemperatureForSeason } from '../utils/temperature'

async function readResponse(response: Response): Promise<SimulationResult> {
  if (!response.ok) throw new Error(`Simulation request failed with status ${response.status}.`)
  const contentType = response.headers.get('content-type') || ''
  if (contentType.includes('text/csv')) return parseSimulationCsv(await response.text(), 'simulation-results.csv')
  const result = await response.json() as SimulationResult
  return { ...result, source: 'api', sourceLabel: 'MATLAB/Simulink API output' }
}

/** Connect to the initial-operation route once its FastAPI endpoint is finalized. */
export async function runInitialSimulation(endpoint: string, config: InitialSimulationConfig) {
  const validatedConfig = {
    ...config,
    set_temperature_c: clampTemperatureForSeason(config.set_temperature_c, config.season),
  }
  return readResponse(await fetch(endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(validatedConfig),
  }))
}

/** Continues the existing backend simulation state; it never restarts at time zero. */
export async function continueSimulation(endpoint: string, simulationId: string, change: ThermalLoadChange) {
  return readResponse(await fetch(endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ simulation_id: simulationId, ...change }),
  }))
}
