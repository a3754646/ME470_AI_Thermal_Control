
import type { InitialSimulationConfig, Season } from '../types'
import { clampTemperatureForSeason, seasonalTemperatureRanges } from '../utils/temperature'

interface Props {
  config: InitialSimulationConfig
  onChange: (config: InitialSimulationConfig) => void
  onRun: () => void
  loading: boolean
}

export default function SimulationForm({ config, onChange, onRun, loading }: Props) {
  const range = seasonalTemperatureRanges[config.season]

  const changeSeason = (season: Season) => {
    onChange({
      ...config,
      season,
      set_temperature_c: clampTemperatureForSeason(config.set_temperature_c, season),
    })
  }

  const changeTemperature = (temperature: number) => {
    onChange({
      ...config,
      set_temperature_c: clampTemperatureForSeason(temperature, config.season),
    })
  }

  return (
    <section className="configuration card">
      <div className="configuration-head">
        <div>
          <p className="eyebrow">SIMULATION SETTINGS</p>
          <h2>Controller inputs</h2>
        </div>
        <span>2 parameters</span>
      </div>

      <div className="controller-settings">
        <div className="season-section">
          <h3>Weather conditions</h3>

          <div className="season-options">
            <button
              className={`season-option summer ${config.season === 'summer' ? 'selected' : ''}`}
              onClick={() => changeSeason('summer')}
              aria-pressed={config.season === 'summer'}
              disabled={loading}
            >
              <span className="season-symbol">☀</span>
              <strong>Summer</strong>
              <small>Cooling mode</small>
            </button>

            <button
              className={`season-option winter ${config.season === 'winter' ? 'selected' : ''}`}
              onClick={() => changeSeason('winter')}
              aria-pressed={config.season === 'winter'}
              disabled={loading}
            >
              <span className="season-symbol">❄</span>
              <strong>Winter</strong>
              <small>Heating mode</small>
            </button>
          </div>
        </div>

        <div className={`temperature-setting ${config.season}`}>
          <span className="temperature-label">Desired Temperature</span>

          <div className="temperature-adjuster">
            <button
              onClick={() => changeTemperature(config.set_temperature_c - 1)}
              disabled={loading || config.set_temperature_c <= range.min}
              aria-label="Lower temperature"
            >
              −
            </button>

            <strong>{config.set_temperature_c}<small>°C</small></strong>

            <button
              onClick={() => changeTemperature(config.set_temperature_c + 1)}
              disabled={loading || config.set_temperature_c >= range.max}
              aria-label="Raise temperature"
            >
              +
            </button>
          </div>

          <input
            className="temperature-slider"
            type="range"
            min={range.min}
            max={range.max}
            step={1}
            value={config.set_temperature_c}
            onChange={event => changeTemperature(Number(event.target.value))}
            disabled={loading}
            aria-label="Desired temperature"
          />

          <div className="slider-labels">
            <span>{range.min}°C</span>
            <span>{range.max}°C</span>
          </div>

          <p className="temperature-range">
            {range.label} operating range: {range.min}–{range.max}°C
          </p>
        </div>
      </div>

      <button className="run-button" onClick={onRun} disabled={loading}>
        {loading ? (
          <><i className="button-spinner" />Running Simulation…</>
        ) : 'Run Simulation'}
      </button>

      <p className="demo-notice">
        <strong>LIVE SIMULATION</strong> Powered by MATLAB and EnergyPlus.
        Compare temperature tracking and energy consumption.
      </p>
    </section>
  )
}
