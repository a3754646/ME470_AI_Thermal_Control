import type { InitialOccupancy, InitialSimulationConfig, Season } from '../types'
import { clampTemperatureForSeason, seasonalTemperatureRanges } from '../utils/temperature'

interface Props {
  config: InitialSimulationConfig
  onChange: (config: InitialSimulationConfig) => void
  onRun: () => void
  loading: boolean
}

export default function SimulationForm({ config, onChange, onRun, loading }: Props) {
  const update = <K extends keyof InitialSimulationConfig>(key: K, value: InitialSimulationConfig[K]) => onChange({ ...config, [key]: value })
  const range = seasonalTemperatureRanges[config.season]
  const changeSeason = (season: Season) => onChange({
    ...config,
    season,
    set_temperature_c: clampTemperatureForSeason(config.set_temperature_c, season),
  })
  return (
    <section className="configuration card">
      <div className="configuration-head">
        <div><p className="eyebrow">STAGE 1 · INITIAL SIMULATION</p><h2>Controller inputs</h2></div>
        <span>3 parameters</span>
      </div>
      <div className="temperature-focus">
        <span>Desired Temperature</span>
        <div className="temperature-adjuster">
          <button
            onClick={() => update('set_temperature_c', config.set_temperature_c - 1)}
            disabled={config.set_temperature_c <= range.min}
            aria-label="Lower temperature"
          >−</button>
          <strong>{config.set_temperature_c}<small>°C</small></strong>
          <button
            onClick={() => update('set_temperature_c', config.set_temperature_c + 1)}
            disabled={config.set_temperature_c >= range.max}
            aria-label="Raise temperature"
          >+</button>
        </div>
        <p className="temperature-range">{range.label} operating range: {range.min}–{range.max}°C</p>
      </div>
      <div className="dropdown-grid two-inputs">
        <label className="field">
          <span>Season</span>
          <select value={config.season} onChange={event => changeSeason(event.target.value as Season)}>
            <option value="summer">Summer</option>
            <option value="winter">Winter</option>
          </select>
        </label>
        <label className="field">
          <span>Initial Occupancy</span>
          <select value={config.initial_occupancy} onChange={event => update('initial_occupancy', Number(event.target.value) as InitialOccupancy)}>
            <option value={1}>1 person</option>
            <option value={2}>2 people</option>
          </select>
        </label>
      </div>
      <button className="run-button" onClick={onRun} disabled={loading}>
        {loading ? <><i className="button-spinner" />Running to 1:00 PM…</> : 'Run Simulation'}
      </button>
      <p className="demo-notice"><strong>DEMO MODE</strong> The staged workflow uses simulated examples, not MATLAB output.</p>
    </section>
  )
}
