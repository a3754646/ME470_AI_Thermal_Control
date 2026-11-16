import { useState } from 'react'

interface Series {
  name: string
  values: (number | undefined)[]
  color: 'blue' | 'orange'
}

interface Props {
  title: string
  subtitle: string
  times: string[]
  series: Series[]
  unit: string
  checkpointIndex?: number
}

export default function LineChart({ title, subtitle, times, series, unit, checkpointIndex }: Props) {
  const [active, setActive] = useState<number | null>(null)
  const width = 720
  const height = 250
  const pad = 36
  const allValues = series.flatMap(item => item.values).filter((value): value is number => value !== undefined)
  const includeZero = unit !== '°C'
  const rawMin = Math.min(...allValues, ...(includeZero ? [0] : []))
  const rawMax = Math.max(...allValues, ...(includeZero ? [1] : []))
  const margin = Math.max((rawMax - rawMin) * 0.12, 0.4)
  const min = rawMin - margin
  const max = rawMax + margin
  const x = (index: number) => pad + (index / Math.max(times.length - 1, 1)) * (width - pad * 2)
  const y = (value: number) => pad + ((max - value) / (max - min)) * (height - pad * 2)
  const markerX = checkpointIndex === undefined ? undefined : x(checkpointIndex)

  return (
    <article className="chart-card card">
      <div className="chart-head">
        <div><h3>{title}</h3><p>{subtitle}</p></div>
        <div className="chart-legend">{series.map(item => <span className={`series-key ${item.color}`} key={item.name}><i />{item.name}</span>)}</div>
      </div>
      <div className="interactive-chart">
        <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${title} chart`}>
          {[0, 1, 2, 3].map(line => <line key={line} x1={pad} x2={width - pad} y1={pad + line * 56} y2={pad + line * 56} className="grid-line" />)}
          {markerX !== undefined && <>
            <line x1={markerX} x2={markerX} y1={pad - 8} y2={height - pad} className="checkpoint-line" />
            <text x={markerX + 7} y={pad - 12} className="checkpoint-label">Thermal Load Change</text>
          </>}
          {series.map(item => {
            const path = item.values.map((value, index) => value === undefined ? '' : `${index === 0 ? 'M' : 'L'} ${x(index)} ${y(value)}`).join(' ')
            return <path key={item.name} d={path} className={`chart-line ${item.color}`} />
          })}
          {times.map((_, index) => (
            <rect key={index} x={x(index) - 10} y={pad} width="20" height={height - pad * 2} className="hover-target" onMouseEnter={() => setActive(index)} onMouseLeave={() => setActive(null)} />
          ))}
          {active !== null && <line x1={x(active)} x2={x(active)} y1={pad} y2={height - pad} className="hover-line" />}
        </svg>
        {active !== null && (
          <div className="chart-tooltip">
            <b>{times[active]}</b>
            {series.map(item => item.values[active] !== undefined && <span key={item.name}><i className={item.color} />{item.name}: <strong>{item.values[active]?.toFixed(2)} {unit}</strong></span>)}
          </div>
        )}
      </div>
      <div className="axis-labels"><span>{times[0]}</span><strong>Simulation time of day</strong><span>{times.at(-1)}</span></div>
    </article>
  )
}
