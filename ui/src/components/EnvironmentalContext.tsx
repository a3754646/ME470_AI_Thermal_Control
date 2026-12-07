
import type { InitialSimulationConfig } from '../types'

export default function EnvironmentalContext({ config }: { config: InitialSimulationConfig }) {
  const outdoor = config.season === 'summer' ? 29 : 3
  const condition = config.season === 'summer' ? 'Sunny' : 'Overcast'

  return (
    <section className="context-section">
      <div className="context-heading">
        <div>
          <p className="eyebrow">SCENARIO CONTEXT</p>
          <h2>Environmental conditions</h2>
        </div>
        <span>Illustrative inputs · not live data</span>
      </div>

      <div className="context-grid simplified-context">
        <article className="context-card weather-card">
          <div className="context-card-head">
            <span className="context-icon weather-icon"><i /></span>
            <small>Outdoor Conditions</small>
          </div>

          <div className="weather-value">
            <strong>{outdoor}°</strong>
            <div>
              <b>{condition}</b>
              <span>
                {config.season === 'summer' ? 'Summer scenario' : 'Winter scenario'}
              </span>
            </div>
          </div>

          <div className="context-footer">
            <span>Location</span>
            <strong>Chicago, IL</strong>
          </div>
        </article>

        <article className="context-card solar-card">
          <div className="context-card-head">
            <span className="context-icon solar-icon"><i /></span>
            <small>Solar Gain Forecast</small>
          </div>

          <div className="solar-visual">
            {[34, 62, 88, 70, 40].map((height, index) => (
              <i key={index} style={{ height: `${height}%` }} />
            ))}
          </div>

          <div className="solar-labels">
            <span>Morning</span>
            <span>Afternoon</span>
            <span>Evening</span>
          </div>

          <div className="context-footer">
            <span>Peak period</span>
            <strong>12–2 PM</strong>
          </div>
        </article>
      </div>
    </section>
  )
}
