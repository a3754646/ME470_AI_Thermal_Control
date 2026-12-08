export type Season = 'summer' | 'winter'

export interface GraphPoint {
  time_minutes: number
  indoor_c: number
  cumulative_energy_kwh: number
  outdoor_c?: number
  actual_occupants?: number
  hvac_power_w?: number
}

export interface Scenario {
  location: string
  season: Season
  simulated_day: string
  target_c: number
  starting_people: number
  guests: number
  cooking: 'skip' | 'light' | 'medium' | 'heavy'
  event_minute: number
  guest_duration_min: number
  guest_end_minute: number
  cooking_power_w: number
  cooking_duration_min: number
  cooking_end_minute: number
  cooking_equipment_energy_kwh: number
}

export interface RandomSimulationResult {
  status: 'completed'
  seed: number
  scenario: Scenario
  comparison: {
    pid_kwh: number
    mpc_kwh: number
    energy_savings_kwh: number
    energy_savings_percent: number | null
    pid_mae_c: number
    mpc_mae_c: number
    pid_minutes_outside_0_5c: number
    mpc_minutes_outside_0_5c: number
    pid_strategy: string
    mpc_strategy: string
  }
  plots: {
    temperature_plot_url: string | null
    energy_plot_url: string | null
    combined_plot_url: string | null
  }
  summary_csv_url: string | null
  plot_error: string | null
  graphs?: { pid: GraphPoint[]; mpc: GraphPoint[] }
  graph_error?: string
}

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

export function resultUrl(path: string) {
  return new URL(path, `${API_BASE_URL}/`).href
}

async function getGraph(url: URL): Promise<GraphPoint[]> {
  const response = await fetch(url, { cache: 'no-store' })
  if (!response.ok) throw new Error(`Graph request failed (HTTP ${response.status}).`)
  const data = await response.json()
  if (!Array.isArray(data.graph) || !data.graph.length) {
    throw new Error('No time-series data was returned.')
  }
  const points = (data.graph as GraphPoint[]).slice().sort((a, b) => a.time_minutes - b.time_minutes)
  if (points.some((p, i) => !Number.isFinite(p.time_minutes) ||
    p.time_minutes < 0 || p.time_minutes > 1440 ||
    !Number.isFinite(p.indoor_c) || !Number.isFinite(p.cumulative_energy_kwh) ||
    (i > 0 && p.time_minutes <= points[i - 1].time_minutes))) {
    throw new Error('The time-series data contains invalid or duplicate samples.')
  }
  return points
}

export async function runRandomSimulation(input: {
  location: 'Chicago'
  season: Season
  desired_temp_c: number
}): Promise<RandomSimulationResult> {
  const response = await fetch(`${API_BASE_URL}/simulation/random/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(typeof data?.detail === 'string' ? data.detail :
      `Simulation failed (HTTP ${response.status}).`)
  }
  if (data?.status !== 'completed' || !data.scenario || !data.comparison || !data.plots) {
    throw new Error('The API returned an incomplete simulation result.')
  }
  const result: RandomSimulationResult = data
  try {
    const plot = result.plots.temperature_plot_url || result.plots.energy_plot_url || result.plots.combined_plot_url
    const folder = plot ? new URL('./', resultUrl(plot)) : result.summary_csv_url
      ? new URL(`case_001_${result.scenario.season}/`, resultUrl(result.summary_csv_url)) : null
    if (!folder) throw new Error('The API did not return a results folder.')
    const [pid, mpc] = await Promise.all([
      getGraph(new URL('pid.json', folder)),
      getGraph(new URL('mpc.json', folder)),
    ])
    result.graphs = { pid, mpc }
  } catch (error) {
    result.graph_error = error instanceof Error ? error.message : 'Graph data is unavailable.'
  }
  return result
}
