import { useEffect, useRef, useState } from 'react'
import EnvironmentalContext from './components/EnvironmentalContext'
import LoadChangeModal from './components/LoadChangeModal'
import LiveResultsPanel from './components/LiveResultsPanel'
import ResultsPanel from './components/ResultsPanel'
import SimulationForm from './components/SimulationForm'
import {
  getInteractiveResult,
  getInteractiveStatus,
  startInteractiveSimulation,
  submitThermalLoadChange,
} from './services/interactiveApi'
import type { InteractiveResult } from './services/interactiveApi'
import type { InitialSimulationConfig, SimulationResult, ThermalLoadChange } from './types'
import { parseSimulationCsv } from './utils/csv'
import { clampTemperatureForSeason } from './utils/temperature'

const initialConfig: InitialSimulationConfig = {
  set_temperature_c: 22,
  season: 'summer',
  initial_occupancy: 1,
}

type Stage = 'idle' | 'initial-running' | 'checkpoint' | 'continuing' | 'complete' | 'error'
type ApiConnection = 'checking' | 'online' | 'offline'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '')
const POLL_INTERVAL_MS = 1800

export default function App() {
  const [config, setConfig] = useState<InitialSimulationConfig>(initialConfig)
  const [loadChange, setLoadChange] = useState<ThermalLoadChange>({
    additional_occupancy: 0,
    cooking_activity: 'skip',
  })
  // CSV import retains the original ResultsPanel. Live API output has a different shape.
  const [csvResult, setCsvResult] = useState<SimulationResult | null>(null)
  const [liveResult, setLiveResult] = useState<InteractiveResult | null>(null)
  const [status, setStatus] = useState<Stage>('idle')
  const [message, setMessage] = useState('')
  const [apiConnection, setApiConnection] = useState<ApiConnection>('checking')
  const [simulatedDay, setSimulatedDay] = useState('')
  const fileInput = useRef<HTMLInputElement>(null)
  const pollTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const requestGeneration = useRef(0)
  const activeJobId = useRef<string | null>(null)

  useEffect(() => {
    let active = true
    fetch(`${API_BASE_URL}/`, { cache: 'no-store' })
      .then((response) => { if (active) setApiConnection(response.ok ? 'online' : 'offline') })
      .catch(() => { if (active) setApiConnection('offline') })

    return () => {
      active = false
      requestGeneration.current += 1
      if (pollTimer.current !== null) clearTimeout(pollTimer.current)
    }
  }, [])

  const stopPolling = () => {
    requestGeneration.current += 1
    if (pollTimer.current !== null) {
      clearTimeout(pollTimer.current)
      pollTimer.current = null
    }
    return requestGeneration.current
  }

  const reportError = (error: unknown, generation: number) => {
    if (generation !== requestGeneration.current) return
    setStatus('error')
    setMessage(error instanceof Error ? error.message : 'Unable to complete the simulation.')
  }

  const pollStatus = async (generation: number, hasInvited: boolean): Promise<void> => {
    if (generation !== requestGeneration.current) return

    try {
      const progress = await getInteractiveStatus()
      if (generation !== requestGeneration.current) return

      // The backend manages a single active job. Never show results from another session.
      if (activeJobId.current && progress.job_id !== activeJobId.current) {
        throw new Error('The API is now serving a different simulation. Please restart this session.')
      }

      if (progress.status === 'failed') {
        throw new Error(progress.error || 'The MATLAB/EnergyPlus simulation failed.')
      }

      if (progress.status === 'completed') {
        const completed = await getInteractiveResult()
        if (generation !== requestGeneration.current) return
        if (!completed.pid?.graph?.length || !completed.mpc?.graph?.length) {
          throw new Error('The simulation finished but did not return PID and MPC graph data.')
        }
        setLiveResult(completed)
        setStatus('complete')
        setMessage('Real PID and MPC simulation results are ready.')
        return
      }

      if (progress.status === 'waiting_for_guests' && !hasInvited) {
        setStatus('checkpoint')
        setMessage('Simulation paused at 1:00 PM. Choose guests and cooking to continue.')
        return
      }

      setMessage(
        progress.status === 'running_mpc'
          ? 'Running the MPC comparison using the same 1:00 PM load change…'
          : hasInvited
            ? 'Continuing the PID simulation with your updated thermal loads…'
            : `Running the PID simulation toward 1:00 PM${simulatedDay ? ` (${simulatedDay})` : ''}…`,
      )
      pollTimer.current = setTimeout(() => { void pollStatus(generation, hasInvited) }, POLL_INTERVAL_MS)
    } catch (error) {
      reportError(error, generation)
    }
  }

  const runInitial = async () => {
    if (status === 'initial-running' || status === 'continuing' || status === 'checkpoint') return
    const generation = stopPolling()
    const validatedConfig: InitialSimulationConfig = {
      ...config,
      set_temperature_c: clampTemperatureForSeason(config.set_temperature_c, config.season),
    }
    setConfig(validatedConfig)
    activeJobId.current = null
    setLiveResult(null)
    setCsvResult(null)
    setSimulatedDay('')
    setLoadChange({ additional_occupancy: 0, cooking_activity: 'skip' })
    setStatus('initial-running')
    setMessage('Starting MATLAB/EnergyPlus simulation…')

    try {
      const started = await startInteractiveSimulation({
        location: 'Chicago', // Current UI has no location input; use the tested scenario.
        season: validatedConfig.season,
        desired_temp_c: validatedConfig.set_temperature_c,
        starting_occupants: validatedConfig.initial_occupancy === 2 ? 2 : 1,
      })
      if (generation !== requestGeneration.current) return
      activeJobId.current = started.job_id
      setApiConnection('online')
      setSimulatedDay(started.simulated_day)
      setMessage(`PID simulation started for ${started.simulated_day}; waiting for 1:00 PM…`)
      void pollStatus(generation, false)
    } catch (error) {
      if (generation === requestGeneration.current && error instanceof TypeError) setApiConnection('offline')
      reportError(error, generation)
    }
  }

  const continueSimulation = async () => {
    if (status !== 'checkpoint') return
    const generation = requestGeneration.current
    const guests = loadChange.additional_occupancy
    const cooking = loadChange.cooking_activity
    if (guests !== 0 && guests !== 2 && guests !== 4) {
      setMessage('Choose 0, 2, or 4 additional visitors.')
      return
    }
    if (cooking !== 'skip' && cooking !== 'light' && cooking !== 'heavy') {
      setMessage('Choose skip, light, or heavy cooking.')
      return
    }

    setStatus('continuing')
    setMessage('Submitting the 1:00 PM occupancy and cooking changes…')
    try {
      await submitThermalLoadChange({ guests, cooking })
      if (generation !== requestGeneration.current) return
      setMessage('Thermal load changes submitted. Completing PID, then running MPC…')
      void pollStatus(generation, true)
    } catch (error) {
      if (generation !== requestGeneration.current) return
      // Reopen the modal so the user can retry a rejected invite request.
      setStatus('checkpoint')
      setMessage(error instanceof Error ? `Could not continue: ${error.message}` : 'Could not continue simulation.')
    }
  }

  const importCsv = async (file?: File) => {
    if (!file || status === 'checkpoint' || status === 'initial-running' || status === 'continuing') return
    stopPolling()
    activeJobId.current = null
    setStatus('initial-running')
    setLiveResult(null)
    setMessage('Parsing CSV dataset…')
    try {
      const parsed = parseSimulationCsv(await file.text(), file.name)
      setCsvResult(parsed)
      setStatus('complete')
      setMessage(`Imported ${parsed.series.length} data points from ${file.name}.`)
    } catch (error) {
      setStatus('error')
      setMessage(error instanceof Error ? error.message : 'Unable to parse this CSV file.')
    }
  }

  const loading = status === 'initial-running' || status === 'continuing'
  const importDisabled = loading || status === 'checkpoint'

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand"><span className="brand-mark">A</span><span>Adaptive AI Controller</span></div>
        <div className="system-label"><i /> MATLAB + EnergyPlus interface</div>
      </header>

      <section className="hero">
        <div>
          <p className="eyebrow">MODEL PREDICTIVE HVAC CONTROL</p>
          <h1>Two-stage thermal simulation</h1>
          <p>Run to the 1:00 PM checkpoint, adjust thermal loads, and observe the controller response.</p>
        </div>
        <span className="connection-badge">
          {apiConnection === 'checking' ? 'Checking API…' : apiConnection === 'online' ? 'API connected' : 'API offline'}
        </span>
      </section>

      <SimulationForm config={config} onChange={setConfig} onRun={() => { void runInitial() }} loading={loading} />
      <EnvironmentalContext config={config} />

      <section className="results-heading">
        <div><p className="eyebrow">SIMULATION OUTPUT</p><h2>Results</h2></div>
        <div className="result-actions">
          <input ref={fileInput} type="file" accept=".csv,text/csv" onChange={(event) => {
            void importCsv(event.target.files?.[0])
            event.currentTarget.value = ''
          }} hidden />
          <button className="secondary-button" disabled={importDisabled} onClick={() => fileInput.current?.click()}>Import CSV</button>
        </div>
      </section>

      {status !== 'idle' && (
        <div className={`status-banner ${status === 'error' ? 'error' : status === 'complete' || status === 'checkpoint' ? 'success' : ''}`} role="status">
          <span className={loading ? 'spinner' : 'status-dot'} />
          <div>
            <strong>{loading ? 'Simulation running' : status === 'error' ? 'Simulation error' : status === 'checkpoint' ? 'Checkpoint reached' : 'Results ready'}</strong>
            <p>{message}</p>
          </div>
        </div>
      )}

      {liveResult ? <LiveResultsPanel result={liveResult} /> : csvResult ? <ResultsPanel result={csvResult} /> : (
        <section className="empty-results card">
          <div className="empty-graphic"><i /><i /><i /><i /><i /></div>
          <h3>No results available yet</h3>
          <p>
            {status === 'checkpoint'
              ? 'The simulation is paused at 1:00 PM. Select guests and cooking to finish the PID/MPC comparison.'
              : status === 'initial-running' || status === 'continuing'
                ? 'The actual controller is running. Both complete graph datasets become available at the end.'
                : 'Run the live simulation or import a CSV dataset. Backend: Chicago weather.'}
          </p>
          {!importDisabled && <button className="text-button" onClick={() => fileInput.current?.click()}>Test with an existing dataset</button>}
        </section>
      )}

      {status === 'checkpoint' && (
        <LoadChangeModal
          value={loadChange}
          onChange={setLoadChange}
          onContinue={() => { void continueSimulation() }}
          loading={false}
        />
      )}
    </main>
  )
}
