import { useEffect, useRef, useState } from 'react'
import LiveResultsPanel from './components/LiveResultsPanel'
import ResultsPanel from './components/ResultsPanel'
import { Icon, IllinoisMark } from './components/DashboardIcons'
import { API_BASE_URL, runRandomSimulation } from './services/randomApi'
import type { RandomSimulationResult, Season } from './services/randomApi'
import type { SimulationResult } from './types'
import { parseSimulationCsv } from './utils/csv'
import './dashboard.css'

const limits = { summer: [22, 30], winter: [18, 24] } as const
const clamp = (temperature: number, season: Season) => Math.min(limits[season][1], Math.max(limits[season][0], temperature))
type Stage = 'idle' | 'running' | 'complete' | 'error'

export default function App() {
  const [season, setSeason] = useState<Season>('summer')
  const [temperature, setTemperature] = useState(25)
  const [liveResult, setLiveResult] = useState<RandomSimulationResult | null>(null)
  const [csvResult, setCsvResult] = useState<SimulationResult | null>(null)
  const [status, setStatus] = useState<Stage>('idle')
  const [message, setMessage] = useState('')
  const [connection, setConnection] = useState<'checking' | 'online' | 'offline'>('checking')
  const fileInput = useRef<HTMLInputElement>(null)
  const busy = useRef(false)
  const loading = status === 'running'
  const [low, high] = limits[season]
  const changed = liveResult && (liveResult.scenario.season !== season || liveResult.scenario.target_c !== temperature)

  useEffect(() => {
    let active = true
    fetch(`${API_BASE_URL}/`, { cache: 'no-store' })
      .then(response => { if (active) setConnection(response.ok ? 'online' : 'offline') })
      .catch(() => { if (active) setConnection('offline') })
    return () => { active = false }
  }, [])

  function selectSeason(value: Season) {
    setSeason(value)
    setTemperature(old => clamp(old, value))
  }

  async function runSimulation() {
    if (busy.current) return
    busy.current = true
    setStatus('running')
    setMessage('Running both controllers under identical weather and randomized loads. Results will appear when both runs finish.')
    setLiveResult(null)
    setCsvResult(null)
    try {
      const result = await runRandomSimulation({ location: 'Chicago', season, desired_temp_c: temperature })
      setLiveResult(result)
      setConnection('online')
      setStatus('complete')
      setMessage('Both controller simulations completed.')
    } catch (error) {
      if (error instanceof TypeError) setConnection('offline')
      setStatus('error')
      setMessage(error instanceof Error ? error.message : 'Unable to complete the simulation.')
    } finally {
      busy.current = false
    }
  }

  async function importCsv(file?: File) {
    if (!file || busy.current) return
    busy.current = true
    setStatus('running')
    setMessage('Reading CSV dataset…')
    setLiveResult(null)
    setCsvResult(null)
    try {
      const parsed = parseSimulationCsv(await file.text(), file.name)
      setCsvResult(parsed)
      setStatus('complete')
      setMessage(`Imported ${parsed.series.length} data points from ${file.name}.`)
    } catch (error) {
      setStatus('error')
      setMessage(error instanceof Error ? error.message : 'Unable to read the CSV file.')
    } finally {
      busy.current = false
    }
  }

  return <main className="thermal-dashboard" data-season={season}>
    <header className="td-topbar">
      <div className="td-brand"><IllinoisMark/><div><strong>Adaptive AI Controller</strong><small>University of Illinois · ME 470 Senior Design</small></div></div>
      <div className={`td-connection ${connection}`} role="status"><span/>{connection === 'online' ? 'API connected' : connection === 'checking' ? 'Checking API…' : 'API offline'}</div>
    </header>

    <section className="td-hero">
      <p className="td-eyebrow td-brand-accent">INTELLIGENT BUILDING SYSTEMS</p>
      <h1>Thermal Control Simulation</h1>
      <p>Evaluate energy efficiency and temperature regulation under dynamic environmental conditions.</p>
      <div className="td-meta"><span><Icon name="clock" size={16}/>24-hour simulation</span><span><Icon name="pin" size={16}/>Chicago, IL</span><span><Icon name="cpu" size={16}/>MATLAB + EnergyPlus</span></div>
    </section>

    <section className="td-card td-inputs" aria-label="Controller inputs">
      <h2>Controller inputs</h2>
      <p className="td-field-label">SELECT WEATHER CONDITIONS</p>
      <div className="td-two-grid">
        {(['summer', 'winter'] as const).map(value => <button type="button" key={value} className={`td-season-choice ${value} ${season === value ? 'selected' : ''}`} aria-pressed={season === value} disabled={loading} onClick={() => selectSeason(value)}>
          <Icon name={value === 'summer' ? 'sun' : 'snow'} size={38}/><strong>{value === 'summer' ? 'Summer' : 'Winter'}</strong><small>{value === 'summer' ? 'Cooling mode' : 'Heating mode'}</small>
          <span className="td-selection">{season === value ? <><Icon name="check" size={15}/>Selected</> : 'Select season'}</span>
        </button>)}
      </div>
      <div className="td-setpoint td-season-fill">
        <label className="td-field-label" htmlFor="td-temperature">DESIRED TEMPERATURE</label>
        <div className="td-temperature-value"><button type="button" aria-label="Decrease temperature" disabled={loading || temperature <= low} onClick={() => setTemperature(t => clamp(t - 1, season))}>−</button><output htmlFor="td-temperature">{temperature}°C</output><button type="button" aria-label="Increase temperature" disabled={loading || temperature >= high} onClick={() => setTemperature(t => clamp(t + 1, season))}>+</button></div>
        <input id="td-temperature" type="range" min={low} max={high} step={1} value={temperature} disabled={loading} onChange={e => setTemperature(Number(e.target.value))}/>
        <div className="td-range-labels"><span>{low}°C</span><span>{high}°C</span></div>
      </div>
      <button type="button" className="td-run" disabled={loading} onClick={() => void runSimulation()}>{loading ? <span className="td-spinner"/> : <Icon name="play" size={18}/>} {loading ? 'Simulation running…' : 'Run Simulation'}</button>
      <p className="td-input-note">Occupancy and cooking disturbances are automatically randomized.</p>
    </section>

    <section className="td-results-heading">
      <div><p className="td-eyebrow">SIMULATION OUTPUT</p><h2>Results</h2></div>
      <div className="td-result-actions">
        {status === 'complete' && <span className="td-complete"><Icon name="check" size={16}/>Complete</span>}
        <input ref={fileInput} type="file" accept=".csv,text/csv" hidden onChange={e => { void importCsv(e.target.files?.[0]); e.currentTarget.value = '' }}/>
        <button type="button" className="td-secondary" disabled={loading} onClick={() => fileInput.current?.click()}>Import CSV</button>
      </div>
    </section>
    {status === 'running' && <div className="td-status" role="status"><span className="td-spinner"/><div><strong>Processing simulation</strong><p>{message}</p></div></div>}
    {status === 'error' && <div className="td-status td-error" role="alert"><Icon name="info"/><div><strong>Simulation error</strong><p>{message}</p></div></div>}
    {changed && liveResult && <div className="td-status" role="status"><Icon name="info"/><div><strong>Previous simulation results</strong><p>Showing {liveResult.scenario.season} at {liveResult.scenario.target_c}°C. Run the new selection to update these results.</p></div></div>}
    {liveResult ? <LiveResultsPanel result={liveResult}/> : csvResult ? <ResultsPanel result={csvResult}/> : !loading && status !== 'error' ? <section className="td-card td-empty"><Icon name="chart" size={38}/><h3>No results available yet</h3><p>Run a simulation to compare both controllers under the same conditions.</p></section> : null}
    <footer className="td-footer"><IllinoisMark simple/><div><strong>UNIVERSITY OF ILLINOIS</strong><small>Mechanical Science and Engineering · Senior Design</small></div></footer>
  </main>
}
