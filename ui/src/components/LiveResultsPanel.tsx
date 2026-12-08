import { useState } from 'react'
import type { PointerEvent, ReactNode } from 'react'
import { Icon } from './DashboardIcons'
import { resultUrl } from '../services/randomApi'
import type { GraphPoint, RandomSimulationResult, Scenario } from '../services/randomApi'
import { BAND, HOLD_MINUTES, DAY_MINUTES, SAMPLE_MINUTES, calculateMetrics, clock, duration, hasDisturbance, disturbanceEnd, improvement } from '../utils/performance'
import type { Metric } from '../utils/performance'

const PID = '#2563a6'
const MPC = '#d9682c'
const finite = (n: unknown): n is number => typeof n === 'number' && Number.isFinite(n)
const format = (n: unknown, digits = 2) => finite(n) ? n.toFixed(digits) : '—'

function SectionHeader({ icon, index, label, title, seasonal = false }: { icon: string; index: string; label: string; title: string; seasonal?: boolean }) {
  return <div className={`td-section-header ${seasonal ? 'seasonal' : ''}`}>
    <div className="td-section-icon"><Icon name={icon} size={24}/></div><div><p className="td-eyebrow">{index} · {label}</p><h2>{title}</h2></div>
  </div>
}

function Detail({ label, children }: { label: string; children: ReactNode }) {
  return <div className="td-detail"><span>{label}</span><strong>{children}</strong></div>
}

function Timeline({ s }: { s: Scenario }) {
  const x = (minute: number) => 94 + minute / DAY_MINUTES * 760
  const rows = [
    { label: 'Residents', y: 38, start: 0, end: DAY_MINUTES, text: `${s.starting_people} ${s.starting_people === 1 ? 'resident' : 'residents'} · all day`, className: 'resident' },
    { label: 'Guests', y: 70, start: s.event_minute, end: s.guests > 0 ? s.guest_end_minute : s.event_minute, text: `+${s.guests}`, className: 'guest' },
    { label: 'Cooking', y: 102, start: s.event_minute, end: s.cooking_duration_min > 0 ? s.cooking_end_minute : s.event_minute, text: '', className: 'cooking' },
  ]
  return <div className="td-timeline"><h3>Daily thermal load schedule</h3><svg viewBox="0 0 890 153" role="img" aria-label={`Residents present all day. ${s.guests ? `Guests: ${clock(s.event_minute)} to ${clock(s.guest_end_minute)}.` : 'No guests.'} ${s.cooking_duration_min ? `Cooking: ${clock(s.event_minute)} to ${clock(s.cooking_end_minute)}.` : 'No cooking.'}`}>
    {[0, 360, 720, 1080, 1440].map(t => <g key={t}><line x1={x(t)} x2={x(t)} y1="25" y2="124" stroke="#e3e3e3"/><text x={x(t)} y="144" textAnchor="middle" className="td-axis-text">{t === 1440 ? '12 AM' : clock(t).replace(':00', '')}</text></g>)}
    {rows.map(r => <g key={r.label}><text x="0" y={r.y + 15} className="td-timeline-label">{r.label}</text><rect x={x(0)} y={r.y} width={760} height="22" rx="5" fill="#f0f0f0"/>{r.end > r.start && <><rect x={x(r.start)} y={r.y} width={x(r.end) - x(r.start)} height="22" rx="5" className={`td-timeline-${r.className}`}/>{r.text && <text x={(x(r.start) + x(r.end)) / 2} y={r.y + 15} textAnchor="middle" className={`td-timeline-text ${r.className}`}>{r.text}</text>}</>}</g>)}
    {hasDisturbance(s) && <><line x1={x(s.event_minute)} x2={x(s.event_minute)} y1="24" y2="124" className="td-event-line" strokeDasharray="4 4"/><text x={x(s.event_minute) - 5} y="17" textAnchor="end" className="td-event-text">{clock(s.event_minute)} event</text></>}
  </svg></div>
}

function ScenarioSummary({ s }: { s: Scenario }) {
  const levels = { skip: 0, light: 1, medium: 2, heavy: 3 }
  const flames = levels[s.cooking] ?? 0
  const cookingName = s.cooking === 'skip' ? 'No cooking' : `${s.cooking.charAt(0).toUpperCase()}${s.cooking.slice(1)} cooking`
  return <section className="td-card td-scenario">
    <SectionHeader icon="calendar" index="01" label="SIMULATION SCENARIO" title="Simulated conditions" seasonal/>
    <div className="td-condition-grid td-season-fill">
      <div><Icon name="calendar"/><small>Simulated date</small><strong>{s.simulated_day}</strong><span>24 hours</span></div>
      <div><Icon name={s.season === 'summer' ? 'sun' : 'snow'}/><small>Weather</small><strong>{s.season === 'summer' ? 'Summer' : 'Winter'}</strong><span>{s.location}, IL</span></div>
      <div><Icon name="thermometer"/><small>Setpoint</small><strong>{s.target_c}°C</strong><span>Desired temperature</span></div>
    </div>
    <div className="td-divider"/>
    <h3 className="td-load-heading"><Icon name="shuffle" size={22}/>Randomized thermal loads</h3>
    <div className="td-event td-season-fill"><div><div className="td-event-title"><Icon name="clock" size={22}/>{hasDisturbance(s) ? 'Disturbance begins' : 'No added thermal load'}</div><small>{hasDisturbance(s) ? 'Automatically selected between 10 AM and 6 PM' : 'Baseline occupancy and no cooking throughout the day'}</small></div>{hasDisturbance(s) && <strong>{clock(s.event_minute)}</strong>}</div>
    <div className="td-two-grid">
      <div className="td-load-card td-season-fill">
        <h3><Icon name="users"/>Occupancy</h3>
        <div className="td-load-visual"><div className="td-people-icons" aria-hidden="true">{Array.from({ length: s.starting_people }, (_, i) => <Icon key={`r${i}`} name="user" size={29} className="td-resident-icon"/>)}{s.guests > 0 && <><span>+</span>{Array.from({ length: s.guests }, (_, i) => <Icon key={`g${i}`} name="user" size={29}/>)}</>}</div><strong>{s.starting_people} → {s.starting_people + s.guests}</strong><small>Residents → Peak occupancy</small></div>
        <div className="td-load-details"><Detail label="Guests">{s.guests ? `+${s.guests} people` : 'None'}</Detail><Detail label="Duration">{s.guests ? duration(s.guest_duration_min) : '—'}</Detail><Detail label="Schedule">{s.guests ? `${clock(s.event_minute)} – ${clock(s.guest_end_minute)}` : 'Constant occupancy'}</Detail></div>
      </div>
      <div className="td-load-card td-season-fill">
        <h3><Icon name="pot"/>Cooking</h3>
        <div className="td-load-visual"><div className="td-flames" role="img" aria-label={`${cookingName}, ${flames} of 3 flames`}>{[1, 2, 3].map(n => <Icon key={n} name="flame" size={29} className={n > flames ? 'inactive' : ''}/>)}</div><strong>{s.cooking_power_w} W</strong><small>{cookingName}</small></div>
        <div className="td-load-details"><Detail label="Electricity">{format(s.cooking_equipment_energy_kwh)} kWh</Detail><Detail label="Duration">{s.cooking_duration_min ? duration(s.cooking_duration_min) : '—'}</Detail><Detail label="Schedule">{s.cooking_duration_min ? `${clock(s.event_minute)} – ${clock(s.cooking_end_minute)}` : 'No cooking'}</Detail></div>
      </div>
    </div>
    <Timeline s={s}/>
    <p className="td-note td-fair"><Icon name="check" size={17}/>Identical simulation conditions applied to both controllers.</p>
  </section>
}

function MetricCard({ label, icon, pid, mpc, unit, noun }: { label: string; icon: string; pid: number; mpc: number; unit: string; noun: string }) {
  const change = improvement(pid, mpc)
  const rounded = change === null ? null : Math.round(change * 10) / 10
  const signed = rounded === null ? 'N/A' : `${rounded > 0 ? '+' : rounded < 0 ? '−' : ''}${Math.abs(rounded).toFixed(1)}%`
  const description = !finite(pid) || !finite(mpc) ? 'Comparison unavailable' : pid === mpc ? `Equal ${noun}` : mpc < pid ? `MPC achieved lower ${noun}` : `MPC had higher ${noun}`
  const max = Math.max(finite(pid) ? pid : 0, finite(mpc) ? mpc : 0, 0)
  return <div className="td-metric-card"><Icon name={icon} size={26}/><p className="td-field-label">{label}</p><strong className="td-metric-value">{signed}</strong><p className="td-metric-desc">{description}</p><div className="td-divider"/>
    {([{ name: 'PID', value: pid, className: 'pid' }, { name: 'MPC', value: mpc, className: 'mpc' }]).map(row => <div className="td-metric-row" key={row.name}><div><span className={`td-${row.className}-text`}>{row.name}</span><strong>{format(row.value)} {unit}</strong></div><div className="td-metric-track"><span className={row.className} style={{ width: `${max > 0 && finite(row.value) ? Math.max(0, Math.min(100, row.value / max * 100)) : 0}%` }}/></div></div>)}
  </div>
}

function metricText(metric: Metric, unit: string) {
  return typeof metric === 'number' ? `${metric.toFixed(unit === 'min' ? 0 : 2)} ${unit}` : metric
}

function PerformanceComparison({ result }: { result: RandomSimulationResult }) {
  const c = result.comparison, s = result.scenario
  const pid = calculateMetrics(result.graphs?.pid, s), mpc = calculateMetrics(result.graphs?.mpc, s)
  const rows = [
    { label: 'Initial overshoot', key: 'overshoot', unit: '°C' },
    { label: 'Settling time', key: 'settling', unit: 'min' },
    { label: 'Disturbance peak error', key: 'disturbancePeak', unit: '°C' },
    { label: 'Recovery time', key: 'recovery', unit: 'min' },
  ] as const
  const provisional = /not trained|temporary|provisional/i.test(c.mpc_strategy || '')
  return <section className="td-card td-performance">
    <SectionHeader icon="chart" index="02" label="PERFORMANCE ANALYSIS" title="Controller comparison"/>
    <div className="td-controller-legend"><span className="td-pid-text"><i/>PID · Baseline</span><span className="td-mpc-text"><i/>MPC{provisional ? ' branch' : ''}</span></div>
    {provisional && <p className="td-note td-strategy-note"><Icon name="info" size={16}/>The MPC branch currently uses a provisional controller; these results do not represent trained MPC performance.</p>}
    <div className="td-two-grid"><MetricCard label="HVAC ENERGY SAVINGS" icon="zap" pid={c.pid_kwh} mpc={c.mpc_kwh} unit="kWh" noun="energy consumption"/><MetricCard label="TRACKING ERROR REDUCTION" icon="target" pid={c.pid_mae_c} mpc={c.mpc_mae_c} unit="°C" noun="tracking error"/></div>
    <h3 className="td-transient-heading">Transient performance</h3>
    <div className="td-table-wrap"><table className="td-table"><thead><tr><th scope="col">PERFORMANCE METRIC</th><th scope="col" className="td-pid-text">PID</th><th scope="col" className="td-mpc-text">MPC</th></tr></thead><tbody>{rows.map(r => <tr key={r.key}><th scope="row">{r.label}</th><td>{metricText(pid[r.key], r.unit)}</td><td>{metricText(mpc[r.key], r.unit)}</td></tr>)}</tbody></table></div>
    <p className="td-note"><Icon name="info" size={17}/><span>Positive percentages indicate improvement relative to PID. Comfort criterion: ±{BAND}°C for {HOLD_MINUTES} consecutive minutes.</span></p>
  </section>
}

function nearest(points: GraphPoint[], minute: number) {
  return points.reduce((best, point) => Math.abs(point.time_minutes - minute) < Math.abs(best.time_minutes - minute) ? point : best)
}

function InteractiveChart({ result, metric }: { result: RandomSimulationResult; metric: 'indoor_c' | 'cumulative_energy_kwh' }) {
  const [hover, setHover] = useState<number | null>(null)
  const s = result.scenario
  const pid = result.graphs!.pid, mpc = result.graphs!.mpc
  const temperature = metric === 'indoor_c'
  const unit = temperature ? '°C' : 'kWh'
  const values = [...pid, ...mpc].map(p => p[metric])
  if (temperature) values.push(s.target_c - BAND, s.target_c + BAND)
  const low = temperature ? Math.floor(Math.min(...values) - 0.25) : 0
  const high = temperature ? Math.ceil(Math.max(...values) + 0.25) : Math.max(0.5, Math.max(...values) * 1.08)
  const W = 940, H = 350, L = 64, R = 906, T = 36, B = 294
  const x = (t: number) => L + t / DAY_MINUTES * (R - L)
  const y = (v: number) => B - (v - low) / (high - low) * (B - T)
  const path = (points: GraphPoint[]) => points.map((p, i) => `${i === 0 ? 'M' : 'L'}${x(p.time_minutes)},${y(p[metric])}`).join(' ')
  const event = hasDisturbance(s)
  const p = hover === null ? null : nearest(pid, hover)
  const m = hover === null ? null : nearest(mpc, hover)
  const sameTime = p && m && p.time_minutes === m.time_minutes
  const hoverTime = p?.time_minutes ?? hover ?? 0
  const scheduledGuests = hoverTime >= s.event_minute && hoverTime < s.guest_end_minute ? s.guests : 0
  const cooking = hoverTime >= s.event_minute && hoverTime < s.cooking_end_minute ? s.cooking_power_w : 0

  function move(e: PointerEvent<SVGSVGElement>) {
    const rect = e.currentTarget.getBoundingClientRect()
    const sx = (e.clientX - rect.left) / rect.width * W
    const sy = (e.clientY - rect.top) / rect.height * H
    if (sx < L || sx > R || sy < T || sy > B) { setHover(null); return }
    const time = (sx - L) / (R - L) * DAY_MINUTES
    setHover(nearest(pid, time).time_minutes)
  }

  return <div className="td-chart">
    <div className="td-chart-area">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${temperature ? 'Indoor temperature' : 'Cumulative HVAC electricity'} comparison for PID and MPC. Use left and right arrow keys to inspect values.`} tabIndex={0} onPointerMove={move} onPointerDown={move} onPointerLeave={() => setHover(null)} onBlur={() => setHover(null)} onKeyDown={e => {
        if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); const index = hover === null ? 0 : pid.findIndex(point => point.time_minutes === hover); const next = Math.max(0, Math.min(pid.length - 1, index + (e.key === 'ArrowRight' ? 1 : -1))); setHover(pid[next].time_minutes) }
        if (e.key === 'Escape') setHover(null)
      }}>
        <rect width={W} height={H} fill="white"/>
        {temperature && <rect x={L} y={y(s.target_c + BAND)} width={R-L} height={y(s.target_c-BAND)-y(s.target_c+BAND)} fill="#e0eee4"/>}
        {event && <rect x={x(s.event_minute)} y={T} width={x(disturbanceEnd(s))-x(s.event_minute)} height={B-T} fill="#dedede" opacity=".45"/>}
        {Array.from({ length: 6 }, (_, i) => low + (high-low)*i/5).map((v, i) => <g key={i}><line x1={L} x2={R} y1={y(v)} y2={y(v)} stroke="#e4e4e4"/><text x={L-12} y={y(v)+4} textAnchor="end" className="td-axis-text">{v.toFixed(temperature ? 1 : 2)}</text></g>)}
        {[0, 360, 720, 1080, 1440].map(t => <g key={t}><line x1={x(t)} x2={x(t)} y1={T} y2={B} stroke="#e8e8e8"/><text x={x(t)} y={B+24} textAnchor="middle" className="td-axis-text">{clock(t).replace(':00','')}</text></g>)}
        {temperature && <line x1={L} x2={R} y1={y(s.target_c)} y2={y(s.target_c)} stroke="#638c71" strokeWidth="1.8" strokeDasharray="6 4"/>}
        {event && <><line x1={x(s.event_minute)} x2={x(s.event_minute)} y1={T} y2={B} stroke="#777" strokeDasharray="5 4"/><text x={x(s.event_minute)-7} y={T-12} textAnchor="end" className="td-chart-event">{clock(s.event_minute)} disturbance</text></>}
        <path d={path(pid)} stroke={PID} fill="none" strokeWidth="2.6" strokeLinejoin="round"/>
        <path d={path(mpc)} stroke={MPC} fill="none" strokeWidth="2.6" strokeLinejoin="round"/>
        {p && <><line x1={x(p.time_minutes)} x2={x(p.time_minutes)} y1={T} y2={B} stroke="#888" strokeDasharray="3 3"/><circle cx={x(p.time_minutes)} cy={y(p[metric])} r="4.5" fill={PID} stroke="white" strokeWidth="1.5"/></>}
        {m && <circle cx={x(m.time_minutes)} cy={y(m[metric])} r="4.5" fill={MPC} stroke="white" strokeWidth="1.5"/>}
        <text x="12" y="21" className="td-axis-text">{unit}</text><text x={(L+R)/2} y={H-8} textAnchor="middle" className="td-axis-text">Simulated time</text>
      </svg>
      {p && m && <div className={`td-tooltip ${x(p.time_minutes) / W > 0.65 ? 'left' : 'right'}`} style={{ left: `${x(p.time_minutes) / W * 100}%` }} role="status"><strong>{sameTime ? clock(p.time_minutes) : 'Nearest samples'}</strong><div className="td-divider"/><div><span className="td-pid-text">PID</span> {format(p[metric])} {unit}{!sameTime && ` · ${clock(p.time_minutes)}`}</div><div><span className="td-mpc-text">MPC</span> {format(m[metric])} {unit}{!sameTime && ` · ${clock(m.time_minutes)}`}</div>{temperature && <><div>Setpoint: {s.target_c}°C</div><div>Occupancy: {finite(p.actual_occupants) ? p.actual_occupants : s.starting_people + scheduledGuests} people</div><div>Scheduled cooking: {cooking ? `${cooking} W` : 'Inactive'}</div></>}</div>}
    </div>
    <div className="td-chart-legend"><span><i style={{ background: PID }}/>PID</span><span><i style={{ background: MPC }}/>MPC</span>{temperature && <><span><i className="td-setpoint-key"/>Setpoint</span><span><i className="td-band-key"/>±{BAND}°C band</span></>}{event && <span><i className="td-load-key"/>Added loads</span>}</div>
    <p className="td-hover-hint">Hover over the graph to inspect values.</p>
  </div>
}

function ChartSection({ result, temperature }: { result: RandomSimulationResult; temperature: boolean }) {
  const url = temperature ? result.plots.temperature_plot_url : result.plots.energy_plot_url
  return <section className="td-card td-chart-card"><SectionHeader icon={temperature ? 'thermometer' : 'zap'} index={temperature ? '03' : '04'} label={temperature ? 'CONTROLLER RESPONSE' : 'ENERGY PERFORMANCE'} title={temperature ? 'Temperature tracking' : 'Energy consumption'}/><p className="td-chart-description">{temperature ? 'Indoor temperature compared with the desired setpoint' : 'Cumulative HVAC electricity over the simulated day'}</p>
    {result.graphs ? <InteractiveChart result={result} metric={temperature ? 'indoor_c' : 'cumulative_energy_kwh'}/> : url ? <img className="td-static-plot" src={resultUrl(url)} alt={temperature ? 'Temperature comparison from the simulation' : 'Energy comparison from the simulation'}/> : <p className="td-note">Plot unavailable.</p>}
    {!temperature && <p className="td-note td-energy-note">HVAC electricity only. Cooking equipment electricity is excluded.</p>}
  </section>
}

export default function LiveResultsPanel({ result }: { result: RandomSimulationResult }) {
  return <div className="td-live-results">
    <ScenarioSummary s={result.scenario}/>
    <PerformanceComparison result={result}/>
    {result.graph_error && <p className="td-status" role="status"><Icon name="info" size={18}/>Interactive graph data unavailable. Showing the original plots when available. {result.graph_error}</p>}
    <ChartSection result={result} temperature/>
    <ChartSection result={result} temperature={false}/>
    <details className="td-card td-technical"><summary><Icon name="settings"/>Technical details &amp; metric definitions</summary><div className="td-technical-body">
      <p><strong>Energy savings:</strong> (PID energy − MPC energy) / PID energy × 100. Tracking error reduction uses the same formula with mean absolute tracking error instead of energy. A zero PID baseline makes the percentage undefined.</p>
      <p><strong>Initial overshoot:</strong> Maximum excursion past the setpoint in the direction of the initial response, after the first observed crossing and before additional loads. Not applicable when the first sample is already within the comfort band.</p>
      <p><strong>Operational settling time:</strong> Time from midnight to the first entry into the ±{BAND}°C band sustained for at least {HOLD_MINUTES} minutes of sampled data before any added load.</p>
      <p><strong>Disturbance peak error:</strong> Maximum absolute temperature error while at least one randomized load is active. This is observed tracking error, not an isolated causal effect of the load.</p>
      <p><strong>Recovery time:</strong> Time from the end of all additional loads to the first sustained entry into the comfort band. Zero means comfort was sustained immediately after the loads ended.</p>
      <p>Transient metrics use the {SAMPLE_MINUTES}-minute graph samples and are operational estimates, not classical controlled step-response measurements. “Not reached” means no qualifying sustained interval was observed before the evaluation window ended. “No crossing” means the target was never crossed in the initial window. “Data unavailable” indicates absent or incomplete samples.</p>
      <div className="td-divider"/><p><strong>Scenario seed:</strong> {result.seed}</p><p><strong>PID strategy:</strong> {result.comparison.pid_strategy || 'Not reported'}</p><p><strong>MPC strategy:</strong> {result.comparison.mpc_strategy || 'Not reported'}</p>{result.plot_error && <p><strong>Backend plot warning:</strong> {result.plot_error}</p>}
      {result.summary_csv_url && <a href={resultUrl(result.summary_csv_url)} target="_blank" rel="noreferrer">Download simulation summary CSV</a>}
    </div></details>
  </div>
}
