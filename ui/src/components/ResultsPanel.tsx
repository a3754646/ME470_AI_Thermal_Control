import LineChart from './LineChart'
import type { SimulationResult } from '../types'

export default function ResultsPanel({ result }: { result: SimulationResult }) {
  const download = () => {
    const header = 'time,energy_kwh,indoor_temperature_c,setpoint_temperature_c'
    const rows = result.series.map(point => `${point.time},${point.energy_kwh ?? ''},${point.indoor_temperature_c ?? ''},${point.setpoint_temperature_c ?? ''}`)
    const url = URL.createObjectURL(new Blob([[header, ...rows].join('\n')], { type: 'text/csv' }))
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = 'adaptive-ai-two-stage-simulation.csv'
    anchor.click()
    URL.revokeObjectURL(url)
  }
  const checkpointIndex = result.series.findIndex(point => point.time === '13:00')
  const hasEnergy = result.series.some(point => point.energy_kwh !== undefined)
  const hasTemperature = result.series.some(point => point.indoor_temperature_c !== undefined)
  return (
    <section className="results">
      <div className="source-row">
        <span className={`source-badge ${result.source}`}>{result.source === 'demo' ? 'DEMO DATA' : result.source.toUpperCase()}</span>
        <p>{result.sourceLabel}</p>
        {result.checkpointReached && <span className="checkpoint-badge">Paused at 1:00 PM</span>}
        <button className="secondary-button" onClick={download}>Download CSV</button>
      </div>
      {result.summary && (
        <div className="summary-grid three-metrics">
          {result.summary.totalEnergyKwh !== undefined && <div className="summary-card"><span>Total energy</span><strong>{result.summary.totalEnergyKwh.toFixed(2)} <small>{result.energyUnit}</small></strong></div>}
          {result.summary.peakTemperatureC !== undefined && <div className="summary-card"><span>Peak indoor temperature</span><strong>{result.summary.peakTemperatureC.toFixed(2)} <small>°C</small></strong></div>}
          {result.summary.finalTemperatureC !== undefined && <div className="summary-card"><span>Latest indoor temperature</span><strong>{result.summary.finalTemperatureC.toFixed(2)} <small>°C</small></strong></div>}
        </div>
      )}
      <div className="charts-grid vertical">
        {hasEnergy ? (
          <LineChart title="Energy Consumption vs. Time" subtitle="Cumulative controller energy use across both simulation stages" times={result.series.map(point => point.time)} series={[{ name: 'Energy consumption', values: result.series.map(point => point.energy_kwh), color: 'blue' }]} unit={result.energyUnit} checkpointIndex={checkpointIndex >= 0 ? checkpointIndex : undefined} />
        ) : <article className="chart-card unavailable card"><h3>Energy Consumption vs. Time</h3><p>This dataset does not include energy consumption.</p></article>}
        {hasTemperature ? (
          <LineChart title="Temperature Tracking vs. Time" subtitle="Indoor response compared with the requested temperature setpoint" times={result.series.map(point => point.time)} series={[
            { name: 'Indoor temperature', values: result.series.map(point => point.indoor_temperature_c), color: 'orange' },
            { name: 'Desired temperature', values: result.series.map(point => point.setpoint_temperature_c), color: 'blue' },
          ]} unit="°C" checkpointIndex={checkpointIndex >= 0 ? checkpointIndex : undefined} />
        ) : <article className="chart-card unavailable card"><h3>Temperature Tracking vs. Time</h3><p>This dataset does not include indoor temperature.</p></article>}
      </div>
    </section>
  )
}
