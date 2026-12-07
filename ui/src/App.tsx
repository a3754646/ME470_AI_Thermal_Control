
import { useEffect, useRef, useState } from 'react'
import EnvironmentalContext from './components/EnvironmentalContext'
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
import type { InitialSimulationConfig, SimulationResult } from './types'
import { parseSimulationCsv } from './utils/csv'
import { clampTemperatureForSeason } from './utils/temperature'

const initialConfig: InitialSimulationConfig = {
  set_temperature_c: 22,
  season: 'summer',
  initial_occupancy: 1,
}

type Stage = 'idle' | 'initial-running' | 'continuing' | 'complete' | 'error'
type ApiConnection = 'checking' | 'online' | 'offline'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '')
const POLL_INTERVAL_MS = 1800

export default function App() {
  const [config, setConfig] = useState<InitialSimulationConfig>(initialConfig)
  const [csvResult, setCsvResult] = useState<SimulationResult | null>(null)
  const [liveResult, setLiveResult] = useState<InteractiveResult | null>(null)
  const [status, setStatus] = useState<Stage>('idle')
  const [message, setMessage] = useState('')
  const [apiConnection, setApiConnection] = useState<ApiConnection>('checking')

  const fileInput = useRef<HTMLInputElement>(null)
  const pollTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const requestGeneration = useRef(0)
  const activeJobId = useRef<string | null>(null)

  const loading = status === 'initial-running' || status === 'continuing'

  useEffect(() => {
    let active = true

    fetch(`${API_BASE_URL}/`, { cache: 'no-store' })
      .then((response) => {
        if (active) setApiConnection(response.ok ? 'online' : 'offline')
      })
      .catch(() => {
        if (active) setApiConnection('offline')
      })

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
    setMessage(
      error instanceof Error
        ? error.message
        : 'Unable to complete the simulation.'
    )
  }

  const pollStatus = async (
    generation: number,
    hasInvited: boolean
  ): Promise<void> => {
    if (generation !== requestGeneration.current) return

    try {
      const progress = await getInteractiveStatus()

      if (generation !== requestGeneration.current) return

      if (activeJobId.current && progress.job_id !== activeJobId.current) {
        throw new Error('A different simulation is running. Please restart.')
      }

      if (progress.status === 'failed') {
        throw new Error(progress.error || 'The simulation failed.')
      }

      if (progress.status === 'completed') {
        const completed = await getInteractiveResult()

        if (generation !== requestGeneration.current) return

        if (!completed.pid?.graph?.length || !completed.mpc?.graph?.length) {
          throw new Error('The simulation did not return graph data.')
        }

        setLiveResult(completed)
        setStatus('complete')
        setMessage('PID and MPC simulation results are ready.')
        return
      }

      if (progress.status === 'waiting_for_guests' && !hasInvited) {
        setStatus('continuing')
        setMessage('Continuing the simulation…')

        await submitThermalLoadChange({
          guests: 0,
          cooking: 'skip',
        })

        if (generation !== requestGeneration.current) return

        hasInvited = true
      }

      if (progress.status === 'running_mpc') {
        setMessage('Running MPC simulation…')
      } else {
        setMessage('Running PID simulation…')
      }

      pollTimer.current = setTimeout(() => {
        void pollStatus(generation, hasInvited)
      }, POLL_INTERVAL_MS)

    } catch (error) {
      reportError(error, generation)
    }
  }

  const runSimulation = async () => {
    if (loading) return

    const generation = stopPolling()

    const validatedConfig: InitialSimulationConfig = {
      ...config,
      set_temperature_c: clampTemperatureForSeason(
        config.set_temperature_c,
        config.season
      ),
      initial_occupancy: 1,
    }

    setConfig(validatedConfig)
    activeJobId.current = null
    setLiveResult(null)
    setCsvResult(null)
    setStatus('initial-running')
    setMessage('Starting MATLAB/EnergyPlus simulation…')

    try {
      const started = await startInteractiveSimulation({
        location: 'Chicago',
        season: validatedConfig.season,
        desired_temp_c: validatedConfig.set_temperature_c,
        starting_occupants: 1,
      })

      if (generation !== requestGeneration.current) return

      activeJobId.current = started.job_id
      setApiConnection('online')
      setMessage('Running PID simulation…')

      void pollStatus(generation, false)

    } catch (error) {
      if (
        generation === requestGeneration.current &&
        error instanceof TypeError
      ) {
        setApiConnection('offline')
      }

      reportError(error, generation)
    }
  }

  const importCsv = async (file?: File) => {
    if (!file || loading) return

    stopPolling()
    activeJobId.current = null
    setStatus('initial-running')
    setLiveResult(null)
    setMessage('Parsing CSV dataset…')

    try {
      const parsed = parseSimulationCsv(await file.text(), file.name)

      setCsvResult(parsed)
      setStatus('complete')
      setMessage(`Imported ${parsed.series.length} data points.`)

    } catch (error) {
      setStatus('error')
      setMessage(
        error instanceof Error
          ? error.message
          : 'Unable to parse this CSV file.'
      )
    }
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">A</span>
          <span>Adaptive AI Controller</span>
        </div>

        <div className="system-label">
          <i /> MATLAB + EnergyPlus interface
        </div>
      </header>

      <section className="hero">
        <div>
          <p className="eyebrow">MODEL PREDICTIVE HVAC CONTROL</p>
          <h1>Thermal Control Simulation</h1>
          <p>
            Select your desired temperature and weather conditions to
            compare controller performance and energy consumption.
          </p>
        </div>

        <span className="connection-badge">
          {apiConnection === 'checking'
            ? 'Checking API…'
            : apiConnection === 'online'
              ? 'API connected'
              : 'API offline'}
        </span>
      </section>

      <SimulationForm
        config={config}
        onChange={setConfig}
        onRun={() => { void runSimulation() }}
        loading={loading}
      />

      <EnvironmentalContext config={config} />

      <section className="results-heading">
        <div>
          <p className="eyebrow">SIMULATION OUTPUT</p>
          <h2>Results</h2>
        </div>

        <div className="result-actions">
          <input
            ref={fileInput}
            type="file"
            accept=".csv,text/csv"
            onChange={(event) => {
              void importCsv(event.target.files?.[0])
              event.currentTarget.value = ''
            }}
            hidden
          />

          <button
            className="secondary-button"
            disabled={loading}
            onClick={() => fileInput.current?.click()}
          >
            Import CSV
          </button>
        </div>
      </section>

      {status !== 'idle' && (
        <div
          className={`status-banner ${
            status === 'error'
              ? 'error'
              : status === 'complete'
                ? 'success'
                : ''
          }`}
          role="status"
        >
          <span className={loading ? 'spinner' : 'status-dot'} />

          <div>
            <strong>
              {loading
                ? 'Simulation running'
                : status === 'error'
                  ? 'Simulation error'
                  : 'Results ready'}
            </strong>
            <p>{message}</p>
          </div>
        </div>
      )}

      {liveResult ? (
        <LiveResultsPanel result={liveResult} />
      ) : csvResult ? (
        <ResultsPanel result={csvResult} />
      ) : (
        <section className="empty-results card">
          <div className="empty-graphic">
            <i /><i /><i /><i /><i />
          </div>

          <h3>No results available yet</h3>

          <p>
            {loading
              ? 'The controller is running. Results will appear once the simulation is complete.'
              : 'Run a simulation to compare temperature tracking and energy consumption.'}
          </p>

          {!loading && (
            <button
              className="text-button"
              onClick={() => fileInput.current?.click()}
            >
              Test with an existing dataset
            </button>
          )}
        </section>
      )}
    </main>
  )
}
