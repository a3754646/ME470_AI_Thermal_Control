import { useRef, useState } from 'react'
import EnvironmentalContext from './components/EnvironmentalContext'
import LoadChangeModal from './components/LoadChangeModal'
import ResultsPanel from './components/ResultsPanel'
import SimulationForm from './components/SimulationForm'
import { continueDemoResult, createInitialDemoResult } from './data/demo'
import type { InitialSimulationConfig, SimulationResult, ThermalLoadChange } from './types'
import { parseSimulationCsv } from './utils/csv'
import { clampTemperatureForSeason } from './utils/temperature'

const initialConfig: InitialSimulationConfig = {
  set_temperature_c: 22,
  season: 'summer',
  initial_occupancy: 1,
}

export default function App() {
  const [config, setConfig] = useState(initialConfig)
  const [loadChange, setLoadChange] = useState<ThermalLoadChange>({ additional_occupancy: 0, cooking_activity: 'skip' })
  const [result, setResult] = useState<SimulationResult | null>(null)
  const [status, setStatus] = useState<'idle' | 'initial-running' | 'checkpoint' | 'continuing' | 'complete' | 'error'>('idle')
  const [message, setMessage] = useState('')
  const fileInput = useRef<HTMLInputElement>(null)

  const runInitial = () => {
    const validatedConfig = {
      ...config,
      set_temperature_c: clampTemperatureForSeason(config.set_temperature_c, config.season),
    }
    setConfig(validatedConfig)
    setStatus('initial-running')
    setResult(null)
    setMessage('Running the initial stage to the 1:00 PM checkpoint…')
    window.setTimeout(() => {
      const checkpointResult = createInitialDemoResult(validatedConfig)
      setResult(checkpointResult)
      setStatus('checkpoint')
      setMessage('Initial stage complete. The simulation is paused at 1:00 PM.')
    }, 1100)
  }

  const continueSimulation = () => {
    if (!result) return
    setStatus('continuing')
    setMessage('Applying thermal load changes after 1:00 PM…')
    window.setTimeout(() => {
      setResult(continueDemoResult(result, config, loadChange))
      setStatus('complete')
      setMessage('Two-stage demo simulation complete.')
    }, 1000)
  }

  const importCsv = async (file?: File) => {
    if (!file) return
    setStatus('initial-running')
    setMessage('Parsing CSV dataset…')
    try {
      const parsed = parseSimulationCsv(await file.text(), file.name)
      setResult(parsed)
      setStatus('complete')
      setMessage(`Imported ${parsed.series.length} data points from ${file.name}.`)
    } catch (error) {
      setStatus('error')
      setMessage(error instanceof Error ? error.message : 'Unable to parse this CSV file.')
    }
  }

  const loading = status === 'initial-running' || status === 'continuing'
  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand"><span className="brand-mark">A</span><span>Adaptive AI Controller</span></div>
        <div className="system-label"><i /> MATLAB/Simulink interface</div>
      </header>

      <section className="hero">
        <div><p className="eyebrow">MODEL PREDICTIVE HVAC CONTROL</p><h1>Two-stage thermal simulation</h1><p>Run to the 1:00 PM checkpoint, adjust thermal loads, and observe the controller response.</p></div>
        <span className="connection-badge">API not connected</span>
      </section>

      <SimulationForm config={config} onChange={setConfig} onRun={runInitial} loading={loading} />
      <EnvironmentalContext config={config} />

      <section className="results-heading">
        <div><p className="eyebrow">SIMULATION OUTPUT</p><h2>Results</h2></div>
        <div className="result-actions">
          <input ref={fileInput} type="file" accept=".csv,text/csv" onChange={(event) => {
            void importCsv(event.target.files?.[0])
            event.currentTarget.value = ''
          }} hidden />
          <button className="secondary-button" onClick={() => fileInput.current?.click()}>Import CSV</button>
        </div>
      </section>

      {status !== 'idle' && (
        <div className={`status-banner ${status === 'error' ? 'error' : status === 'complete' || status === 'checkpoint' ? 'success' : ''}`} role="status">
          <span className={loading ? 'spinner' : 'status-dot'} />
          <div><strong>{loading ? 'Simulation running' : status === 'error' ? 'Import failed' : status === 'checkpoint' ? 'Checkpoint reached' : 'Results ready'}</strong><p>{message}</p></div>
        </div>
      )}

      {result ? <ResultsPanel result={result} /> : (
        <section className="empty-results card">
          <div className="empty-graphic"><i /><i /><i /><i /><i /></div>
          <h3>No simulation results yet</h3>
          <p>Run stage one or import a CSV with time, energy, indoor temperature, and setpoint columns.</p>
          <button className="text-button" onClick={() => fileInput.current?.click()}>Test with an existing dataset</button>
        </section>
      )}

      {status === 'checkpoint' && (
        <LoadChangeModal value={loadChange} onChange={setLoadChange} onContinue={continueSimulation} loading={false} />
      )}
    </main>
  )
}
