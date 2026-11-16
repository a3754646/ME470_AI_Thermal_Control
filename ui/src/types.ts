export type Season = 'summer' | 'winter'
export type InitialOccupancy = 1 | 2
export type AdditionalOccupancy = 0 | 2 | 4
export type CookingActivity = 'skip' | 'light' | 'heavy'

export interface InitialSimulationConfig {
  set_temperature_c: number
  season: Season
  initial_occupancy: InitialOccupancy
}

export interface ThermalLoadChange {
  additional_occupancy: AdditionalOccupancy
  cooking_activity: CookingActivity
}

export interface TimeSeriesPoint {
  time: string
  energy_kwh?: number
  indoor_temperature_c?: number
  setpoint_temperature_c?: number
}

export interface SimulationResult {
  series: TimeSeriesPoint[]
  energyUnit: string
  source: 'demo' | 'api' | 'csv'
  sourceLabel: string
  simulationId?: string
  checkpointReached?: boolean
  summary?: {
    totalEnergyKwh?: number
    peakTemperatureC?: number
    finalTemperatureC?: number
  }
}
