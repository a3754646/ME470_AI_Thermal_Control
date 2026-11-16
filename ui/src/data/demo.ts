import type { InitialSimulationConfig, SimulationResult, ThermalLoadChange, TimeSeriesPoint } from '../types'

const round = (value: number) => Number(value.toFixed(2))

export function createInitialDemoResult(config: InitialSimulationConfig): SimulationResult {
  let energy = 0
  const series: TimeSeriesPoint[] = Array.from({ length: 11 }, (_, index) => {
    const minutes = index * 30
    const hour = 8 + Math.floor(minutes / 60)
    const minute = minutes % 60
    const load = 1.5 + Math.sin(index / 2) * 0.5 + config.initial_occupancy * 0.12
    energy += load * 0.5
    return {
      time: `${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}`,
      energy_kwh: round(energy),
      indoor_temperature_c: round(config.set_temperature_c + Math.sin(index * 0.8) * 0.18),
      setpoint_temperature_c: config.set_temperature_c,
    }
  })
  return buildResult(series, true, 'demo-checkpoint')
}

export function continueDemoResult(existing: SimulationResult, config: InitialSimulationConfig, change: ThermalLoadChange): SimulationResult {
  let energy = existing.series.at(-1)?.energy_kwh ?? 0
  const extraHeat = change.additional_occupancy * 0.09 + { skip: 0, light: 0.35, heavy: 0.8 }[change.cooking_activity]
  const extension: TimeSeriesPoint[] = Array.from({ length: 12 }, (_, index) => {
    const minutes = (index + 1) * 30
    const hour = 13 + Math.floor(minutes / 60)
    const minute = minutes % 60
    const response = extraHeat * Math.exp(-index / 5)
    energy += (1.7 + extraHeat * 0.65 + Math.sin(index / 2) * 0.2) * 0.5
    return {
      time: `${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}`,
      energy_kwh: round(energy),
      indoor_temperature_c: round(config.set_temperature_c + response + Math.sin(index) * 0.08),
      setpoint_temperature_c: config.set_temperature_c,
    }
  })
  return buildResult([...existing.series, ...extension], false, existing.simulationId)
}

function buildResult(series: TimeSeriesPoint[], checkpointReached: boolean, simulationId?: string): SimulationResult {
  const temperatures = series.flatMap(point => point.indoor_temperature_c === undefined ? [] : [point.indoor_temperature_c])
  return {
    series,
    energyUnit: 'kWh',
    source: 'demo',
    sourceLabel: 'DEMO · Simulated browser examples, not MATLAB output',
    simulationId,
    checkpointReached,
    summary: {
      totalEnergyKwh: series.at(-1)?.energy_kwh,
      peakTemperatureC: temperatures.length ? Math.max(...temperatures) : undefined,
      finalTemperatureC: temperatures.at(-1),
    },
  }
}
