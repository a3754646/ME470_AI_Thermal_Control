import type { SimulationResult, TimeSeriesPoint } from '../types'

const normalize = (value: string) => value.trim().toLowerCase().replaceAll(' ', '_')
const findColumn = (headers: string[], names: string[]) => headers.findIndex(header => names.some(name => normalize(header).startsWith(name)))

export function parseSimulationCsv(csv: string, filename: string): SimulationResult {
  const rows = csv.trim().split(/\r?\n/).filter(Boolean).map(row => row.split(',').map(cell => cell.trim().replace(/^"|"$/g, '')))
  if (rows.length < 2) throw new Error('CSV must include a header and at least one data row.')
  const [headers, ...data] = rows
  const timeIndex = findColumn(headers, ['time', 'timestamp', 'simulation_time'])
  const energyIndex = findColumn(headers, ['energy_kwh', 'cumulative_energy', 'energy'])
  const indoorIndex = findColumn(headers, ['indoor_temperature_c', 'indoor_temperature', 'actual_temperature', 'temperature'])
  const setpointIndex = findColumn(headers, ['setpoint_temperature_c', 'desired_temperature', 'setpoint'])
  if (timeIndex < 0) throw new Error('CSV requires a recognizable simulation time column.')
  if (energyIndex < 0 && indoorIndex < 0) throw new Error('CSV requires energy or indoor temperature data.')

  const numberAt = (row: string[], index: number) => index >= 0 && row[index] !== '' && Number.isFinite(Number(row[index])) ? Number(row[index]) : undefined
  const series: TimeSeriesPoint[] = data.map((row, index) => ({
    time: row[timeIndex] || String(index),
    energy_kwh: numberAt(row, energyIndex),
    indoor_temperature_c: numberAt(row, indoorIndex),
    setpoint_temperature_c: numberAt(row, setpointIndex),
  }))
  const energies = series.flatMap(point => point.energy_kwh === undefined ? [] : [point.energy_kwh])
  const temperatures = series.flatMap(point => point.indoor_temperature_c === undefined ? [] : [point.indoor_temperature_c])
  return {
    series,
    energyUnit: headers[energyIndex]?.match(/\(([^)]+)\)/)?.[1] || 'kWh',
    source: 'csv',
    sourceLabel: `Imported CSV · ${filename}`,
    summary: {
      totalEnergyKwh: energies.at(-1),
      peakTemperatureC: temperatures.length ? Math.max(...temperatures) : undefined,
      finalTemperatureC: temperatures.at(-1),
    },
  }
}
