/**
 * ME 470 live two-stage EnergyPlus + MATLAB API adapter.
 * Add this file at ui/src/services/interactiveApi.ts.
 * Keep the existing simulationApi.ts until the React components are rewired.
 */

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'
).replace(/\/+$/, '');

export type Season = 'summer' | 'winter';
export type City = 'Chicago' | 'Houston' | 'Los Angeles' | 'New York';
export type CookingLevel = 'skip' | 'light' | 'heavy';
export type Guests = 0 | 2 | 4;
export type SimulationPhase =
  | 'running_pid'
  | 'waiting_for_guests'
  | 'running_mpc'
  | 'completed'
  | 'failed';

export interface StartSimulationInput {
  location: City;
  season: Season;
  desired_temp_c: number;
  starting_occupants: 1 | 2;
}

export interface StartSimulationResponse {
  job_id: string;
  status: SimulationPhase;
  checkpoint: string;
  starting_occupants: number;
  simulated_day: string;
}

export interface SimulationStatus {
  job_id: string;
  status: SimulationPhase;
  checkpoint: string;
  simulated_day: string;
  starting_occupants: number;
  selected_guests: Guests | null;
  selected_cooking: CookingLevel | null;
  possible_guests: Guests[];
  possible_cooking: CookingLevel[];
  error: string | null;
}

export interface InviteInput {
  guests: Guests;
  cooking: CookingLevel;
}

export interface InviteResponse {
  status: 'resuming';
  invited_guests: Guests;
  total_occupants: number;
  cooking: CookingLevel;
  cooking_power_w: number;
  cooking_ends_at: string;
}

export interface GraphPoint {
  time_minutes: number;
  indoor_c: number;
  outdoor_c: number;
  actual_occupants: number;
  hvac_power_w: number;
  cumulative_energy_kwh: number;
}

export interface ControllerOutput {
  graph: GraphPoint[];
  total_hvac_energy_kwh: number;
  mean_absolute_tracking_error_c: number;
  desired_temp_c: number;
  controller: 'pid' | 'mpc';
  [key: string]: unknown;
}

export interface InteractiveResult {
  scenario: {
    location: City;
    season: Season;
    desired_temp_c: number;
    simulated_day: string;
    occupants: number;
    [key: string]: unknown;
  };
  occupancy_event: {
    time_minutes: number;
    starting_occupants: number;
    invited_guests: Guests;
    total_after_1pm: number;
  };
  cooking_event: {
    start_time_minutes: number;
    end_time_minutes: number;
    level: CookingLevel;
    cooking_power_w: number;
    electric_energy_kwh: number;
    note: string;
  };
  pid: ControllerOutput;
  mpc: ControllerOutput;
  comparison: {
    energy_savings_kwh_pid_minus_mpc: number;
    energy_savings_percent: number | null;
    tracking_mae_difference_c_mpc_minus_pid: number;
  };
  warning?: string;
  plots?: unknown;
}

async function apiRequest<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    ...(body === undefined
      ? {}
      : {
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        }),
  });

  const text = await response.text();
  let data: unknown;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    throw new Error(`Unexpected API response (${response.status}): ${text.slice(0, 200)}`);
  }

  if (!response.ok) {
    const detail =
      data && typeof data === 'object' && 'detail' in data
        ? String((data as { detail: unknown }).detail)
        : `Request failed (HTTP ${response.status})`;
    throw new Error(detail);
  }
  return data as T;
}

/** Starts the PID run; results are NOT available immediately. */
export function startInteractiveSimulation(input: StartSimulationInput) {
  return apiRequest<StartSimulationResponse>('/simulation/interactive/start', input);
}

/** Poll this until status is waiting_for_guests, completed, or failed. */
export function getInteractiveStatus() {
  return apiRequest<SimulationStatus>('/simulation/interactive/status');
}

/** Call exactly once when status is waiting_for_guests. */
export function submitThermalLoadChange(input: InviteInput) {
  return apiRequest<InviteResponse>('/simulation/interactive/invite', input);
}

/** Call only after status is completed. */
export function getInteractiveResult() {
  return apiRequest<InteractiveResult>('/simulation/interactive/result');
}
