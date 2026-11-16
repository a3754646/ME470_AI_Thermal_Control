import { useMemo, useState } from 'react'
import type { CSSProperties, MouseEvent } from 'react'
import type { GraphPoint, InteractiveResult } from '../services/interactiveApi'

const NAVY = '#172f54'
const BLUE = '#3576a8'
const ORANGE = '#e66c27'
const GRID = '#e5eaf0'
const MAX_TIME = 1440
const CHECKPOINT = 780

const style = `
.live-results { display: grid; gap: 18px; color: #172f54; }
.live-metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.live-metric { background: #f2f5f9; border: 1px solid #e1e7ed; border-radius: 14px; padding: 16px; min-width: 0; }
.live-metric-label { color: #657790; font-size: 12px; font-weight: 700; letter-spacing: .03em; }
.live-metric-value { font-size: 25px; font-weight: 750; margin-top: 7px; }
.live-chart-card { padding: 20px; background: white; border: 1px solid #e1e7ed; border-radius: 18px; }
.live-chart-title { font-size: 18px; font-weight: 700; margin: 0 0 5px; }
.live-chart-subtitle { color: #687990; font-size: 13px; margin: 0 0 12px; }
.live-chart-svg { width: 100%; display: block; touch-action: pan-y; }
.live-legend { display: flex; align-items: center; flex-wrap: wrap; gap: 15px; margin: 10px 0 0; font-size: 12px; color: #50647d; }
.live-legend span { display: inline-flex; align-items: center; gap: 7px; }
.live-line { width: 20px; height: 3px; background: var(--legend-color); display: inline-block; border-radius: 4px; }
.live-line.dash { background: transparent; border-top: 2px dashed var(--legend-color); height: 0; }
.live-hint { color: #6b7c91; font-size: 12px; margin: 10px 0 0; }
.live-run-details { color: #586d85; font-size: 13px; line-height: 1.55; }
.live-warning { font-size: 12px; color: #63758b; margin: 0; line-height: 1.55; }
.live-hover { margin: 8px 0 0; min-height: 21px; color: #172f54; font-size: 13px; font-variant-numeric: tabular-nums; }
@media (max-width: 760px) { .live-metrics { grid-template-columns: 1fr; } .live-chart-card { padding: 12px; } .live-metric-value { font-size: 22px; } }
`

type Metric = 'indoor_c' | 'cumulative_energy_kwh'

function formatTime(minutes: number): string {
  const rounded = Math.max(0, Math.min(1440, Math.round(minutes)))
  const hour = Math.floor(rounded / 60) % 24
  const mins = rounded % 60
  const hour12 = hour % 12 || 12
  return `${hour12}:${String(mins).padStart(2, '0')} ${hour < 12 ? 'AM' : 'PM'}`
}

function nearest(points: GraphPoint[], time: number): GraphPoint | undefined {
  if (!points.length) return undefined
  return points.reduce((best, point) =>
    Math.abs(point.time_minutes - time) < Math.abs(best.time_minutes - time) ? point : best)
}

function GraphComparison({ pid, mpc, metric, setpoint }: {
  pid: GraphPoint[]
  mpc: GraphPoint[]
  metric: Metric
  setpoint: number
}) {
  const [hoverTime, setHoverTime] = useState<number | null>(null)
  const temperature = metric === 'indoor_c'
  const width = 900
  const height = 292
  const pad = { left: 60, right: 18, top: 24, bottom: 44 }
  const plotWidth = width - pad.left - pad.right
  const plotHeight = height - pad.top - pad.bottom

  const { low, high } = useMemo(() => {
    const values = [...pid, ...mpc].map((point) => point[metric]).filter(Number.isFinite)
    if (temperature) values.push(setpoint)
    if (!values.length) return { low: 0, high: 1 }
    const min = Math.min(...values)
    const max = Math.max(...values)
    if (!temperature) return { low: 0, high: Math.max(0.5, max * 1.08) }
    return { low: Math.floor(min - 0.7), high: Math.max(Math.ceil(max + 0.7), Math.floor(min - 0.7) + 2) }
  }, [pid, mpc, metric, setpoint, temperature])

  const x = (time: number) => pad.left + (time / MAX_TIME) * plotWidth
  const y = (value: number) => pad.top + (1 - (value - low) / (high - low)) * plotHeight
  const path = (points: GraphPoint[]) => points
    .filter((point) => Number.isFinite(point.time_minutes) && Number.isFinite(point[metric]))
    .map((point, index) => `${index === 0 ? 'M' : 'L'} ${x(point.time_minutes).toFixed(2)} ${y(point[metric]).toFixed(2)}`)
    .join(' ')
  const hoveredPid = hoverTime === null ? undefined : nearest(pid, hoverTime)
  const hoveredMpc = hoverTime === null ? undefined : nearest(mpc, hoverTime)

  const onMove = (event: MouseEvent<SVGSVGElement>) => {
    const bounds = event.currentTarget.getBoundingClientRect()
    const svgX = ((event.clientX - bounds.left) / bounds.width) * width
    const time = (svgX - pad.left) / plotWidth * MAX_TIME
    setHoverTime(Math.min(MAX_TIME, Math.max(0, Math.round(time / 5) * 5)))
  }

  return (
    <div className="live-chart-card">
      <h3 className="live-chart-title">{temperature ? 'Temperature tracking' : 'Energy consumption'}</h3>
      <p className="live-chart-subtitle">
        {temperature ? 'Actual indoor temperature vs. desired setpoint (°C)' : 'Cumulative HVAC electricity consumption (kWh)'}
      </p>
      <svg className="live-chart-svg" viewBox={`0 0 ${width} ${height}`} role="img"
        aria-label={`${temperature ? 'Temperature' : 'Cumulative energy'} comparison of PID and MPC over a 24-hour simulation`}
        onMouseMove={onMove} onMouseLeave={() => setHoverTime(null)}>
        {Array.from({ length: 5 }, (_, index) => {
          const v = low + (high - low) * (index / 4)
          return (
            <g key={index}>
              <line x1={pad.left} y1={y(v)} x2={width - pad.right} y2={y(v)} stroke={GRID} strokeWidth="1" />
              <text x={pad.left - 10} y={y(v) + 4} fontSize="12" fill="#61728b" textAnchor="end">{temperature ? v.toFixed(1) : v.toFixed(2)}</text>
            </g>
          )
        })}
        {[0, 360, 720, 1080, 1440].map((tick) => (
          <g key={tick}>
            <line x1={x(tick)} y1={pad.top} x2={x(tick)} y2={height - pad.bottom} stroke={GRID} strokeWidth="1" />
            <text x={x(tick)} y={height - 18} fontSize="12" fill="#61728b" textAnchor="middle">
              {tick === 0 ? '12 AM' : tick === 1440 ? '12 AM' : tick === 720 ? '12 PM' : `${tick / 60 > 12 ? tick / 60 - 12 : tick / 60} ${tick < 720 ? 'AM' : 'PM'}`}
            </text>
          </g>
        ))}
        {temperature && (
          <line x1={pad.left} x2={width - pad.right} y1={y(setpoint)} y2={y(setpoint)}
            stroke={ORANGE} strokeWidth="2" strokeDasharray="7 5" />
        )}
        <path d={path(pid)} stroke={NAVY} strokeWidth="2.8" fill="none" strokeLinejoin="round" />
        <path d={path(mpc)} stroke={BLUE} strokeWidth="2.8" fill="none" strokeLinejoin="round" />
        <line x1={x(CHECKPOINT)} x2={x(CHECKPOINT)} y1={pad.top} y2={height - pad.bottom}
          stroke={ORANGE} strokeWidth="2" strokeDasharray="4 5" />
        <text x={x(CHECKPOINT) + 6} y={pad.top + 12} fontSize="12" fontWeight="bold" fill={ORANGE}>1 PM</text>
        {hoverTime !== null && <line x1={x(hoverTime)} x2={x(hoverTime)} y1={pad.top} y2={height - pad.bottom}
          stroke="#788da8" strokeWidth="1" strokeDasharray="2 4" />}
      </svg>
      <div className="live-legend">
        <span><i className="live-line" style={{ '--legend-color': NAVY } as CSSProperties} /> PID</span>
        <span><i className="live-line" style={{ '--legend-color': BLUE } as CSSProperties} /> MPC</span>
        {temperature && <span><i className="live-line dash" style={{ '--legend-color': ORANGE } as CSSProperties} /> Desired setpoint</span>}
        <span><i className="live-line dash" style={{ '--legend-color': ORANGE } as CSSProperties} /> 1 PM load change</span>
      </div>
      {hoverTime === null ? (
        <p className="live-hint">Move over the graph to inspect five-minute results.</p>
      ) : (
        <p className="live-hover">
          <strong>{formatTime(hoverTime)}</strong> · PID: {hoveredPid?.[metric].toFixed(temperature ? 1 : 2) ?? '—'} {temperature ? '°C' : 'kWh'} · MPC: {hoveredMpc?.[metric].toFixed(temperature ? 1 : 2) ?? '—'} {temperature ? '°C' : 'kWh'}
        </p>
      )}
    </div>
  )
}

export default function LiveResultsPanel({ result }: { result: InteractiveResult }) {
  const pid = result.pid.graph
  const mpc = result.mpc.graph
  const saved = result.comparison.energy_savings_kwh_pid_minus_mpc

  return (
    <section className="live-results" aria-label="Real MATLAB and EnergyPlus simulation output">
      <style>{style}</style>
      <div className="live-run-details">
        <strong>Real simulation:</strong> {result.scenario.location}, {result.scenario.simulated_day} ·
        {' '}{result.scenario.season} · {result.scenario.desired_temp_c}°C target ·
        {' '}{result.occupancy_event.starting_occupants} initial occupant(s),
        {' '}+{result.occupancy_event.invited_guests} at 1 PM · {result.cooking_event.level} cooking
      </div>
      <div className="live-metrics">
        <div className="live-metric">
          <div className="live-metric-label">PID HVAC ENERGY</div>
          <div className="live-metric-value">{result.pid.total_hvac_energy_kwh.toFixed(2)} kWh</div>
        </div>
        <div className="live-metric">
          <div className="live-metric-label">MPC HVAC ENERGY</div>
          <div className="live-metric-value">{result.mpc.total_hvac_energy_kwh.toFixed(2)} kWh</div>
        </div>
        <div className="live-metric">
          <div className="live-metric-label">MPC VS PID ENERGY</div>
          <div className="live-metric-value">{saved >= 0 ? `${saved.toFixed(2)} kWh less` : `${Math.abs(saved).toFixed(2)} kWh more`}</div>
        </div>
      </div>
      <GraphComparison pid={pid} mpc={mpc} metric="indoor_c" setpoint={result.scenario.desired_temp_c} />
      <GraphComparison pid={pid} mpc={mpc} metric="cumulative_energy_kwh" setpoint={result.scenario.desired_temp_c} />
      <p className="live-warning">Energy shown is HVAC electricity only; cooking electricity is not included. Both PID and provisional MPC supervise the EnergyPlus PTAC availability, while the built-in thermostat still controls equipment.</p>
    </section>
  )
}
