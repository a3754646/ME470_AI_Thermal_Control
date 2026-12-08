import type { GraphPoint, Scenario } from '../services/randomApi'

export const BAND = 0.5
export const HOLD_MINUTES = 30
export const SAMPLE_MINUTES = 5
export const DAY_MINUTES = 1440

export type Metric = number | 'Not reached' | 'Not applicable' | 'Data unavailable' | 'No crossing'

export function improvement(pid: number, mpc: number): number | null {
  return Number.isFinite(pid) && Number.isFinite(mpc) && pid > 0 ? 100 * (pid - mpc) / pid : null
}

export function hasDisturbance(s: Scenario) {
  return s.guests > 0 || s.cooking_duration_min > 0
}

export function disturbanceEnd(s: Scenario) {
  return Math.max(s.guests > 0 ? s.guest_end_minute : s.event_minute,
    s.cooking_duration_min > 0 ? s.cooking_end_minute : s.event_minute)
}

export function clock(minutes: number) {
  const total = Math.round(minutes)
  const h = Math.floor(total / 60) % 24
  const m = total % 60
  return `${h % 12 || 12}:${String(m).padStart(2, '0')} ${h < 12 ? 'AM' : 'PM'}`
}

export function duration(minutes: number) {
  return minutes >= 60 && minutes % 60 === 0 ? `${minutes / 60} ${minutes === 60 ? 'hour' : 'hours'}` : `${minutes} min`
}

function completeDay(points: GraphPoint[]) {
  return points.length > 1 && points[0].time_minutes <= SAMPLE_MINUTES &&
    points[points.length - 1].time_minutes === DAY_MINUTES &&
    points.every((p, i) => i === 0 || p.time_minutes - points[i - 1].time_minutes <= SAMPLE_MINUTES)
}

function firstSustainedEntry(points: GraphPoint[], target: number, start: number, end: number, includeEnd: boolean): Metric {
  let entered: number | null = null
  let previous: number | null = null
  for (const p of points) {
    const t = p.time_minutes
    if (t < start || t > end || (!includeEnd && t === end)) continue
    if (previous !== null && t - previous > SAMPLE_MINUTES) entered = null
    if (Math.abs(p.indoor_c - target) <= BAND + 1e-9) {
      if (entered === null) entered = t
      if (t - entered >= HOLD_MINUTES) return entered - start
    } else {
      entered = null
    }
    previous = t
  }
  return 'Not reached'
}

export function calculateMetrics(points: GraphPoint[] | undefined, s: Scenario) {
  const event = hasDisturbance(s)
  const unavailable: Metric = 'Data unavailable'
  const notApplicable: Metric = 'Not applicable'
  if (!points || !completeDay(points)) return {
    overshoot: unavailable, settling: unavailable,
    disturbancePeak: event ? unavailable : notApplicable,
    recovery: event ? unavailable : notApplicable,
  }
  const initial = event ? points.filter(p => p.time_minutes < s.event_minute) : points
  const end = disturbanceEnd(s)
  const during = event ? points.filter(p => p.time_minutes >= s.event_minute && p.time_minutes < end) : []
  let overshoot: Metric = unavailable
  if (initial.length > 1) {
    const direction = Math.sign(s.target_c - initial[0].indoor_c)
    if (Math.abs(initial[0].indoor_c - s.target_c) <= BAND) {
      overshoot = notApplicable
    } else {
      const crossing = initial.findIndex(p => direction * (p.indoor_c - s.target_c) >= 0)
      overshoot = crossing === -1 ? 'No crossing' : Math.max(0, ...initial.slice(crossing).map(p => direction * (p.indoor_c - s.target_c)))
    }
  }
  return {
    overshoot,
    settling: firstSustainedEntry(initial, s.target_c, 0, event ? s.event_minute : DAY_MINUTES, !event),
    disturbancePeak: !event ? notApplicable : during.length ? Math.max(...during.map(p => Math.abs(p.indoor_c - s.target_c))) : unavailable,
    recovery: event ? firstSustainedEntry(points, s.target_c, end, DAY_MINUTES, true) : notApplicable,
  }
}
