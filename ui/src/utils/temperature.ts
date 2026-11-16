import type { Season } from '../types'

export const seasonalTemperatureRanges = {
  summer: { min: 22, max: 30, label: 'Summer' },
  winter: { min: 18, max: 24, label: 'Winter' },
} as const

export function clampTemperatureForSeason(temperature: number, season: Season) {
  const { min, max } = seasonalTemperatureRanges[season]
  return Math.min(max, Math.max(min, Math.round(temperature)))
}
