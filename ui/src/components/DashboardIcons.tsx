import type { ReactNode } from 'react'

const paths: Record<string, ReactNode> = {
  sun: <><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"/></>,
  snow: <><path d="M12 2v20M3.34 7l17.32 10M3.34 17 20.66 7M9 4l3 3 3-3M9 20l3-3 3 3M3.5 10.5l4.1-1.1-1.1-4.1M20.5 13.5l-4.1 1.1 1.1 4.1M3.5 13.5l4.1 1.1-1.1 4.1M20.5 10.5l-4.1-1.1 1.1-4.1"/></>,
  flame: <path d="M12 22c-4 0-7-3-7-7 0-3 2-5 4-7 0 2 1 3 2 3 2-2 3-5 2-9 4 3 7 8 7 13 0 4-3 7-8 7Zm0 0c-2 0-3-2-3-4 0-2 2-4 3-5 1 2 3 3 3 5 0 2-1 4-3 4Z"/>,
  user: <><circle cx="12" cy="7" r="4"/><path d="M4 22v-2a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v2"/></>,
  users: <><circle cx="9" cy="7" r="3.5"/><path d="M2 21v-2a6 6 0 0 1 6-6h2a6 6 0 0 1 6 6v2M16 4a3.5 3.5 0 0 1 0 7m2 3a5 5 0 0 1 4 5v2"/></>,
  pot: <><path d="M3 10h18v5a5 5 0 0 1-5 5H8a5 5 0 0 1-5-5zM1 12h2m18 0h2M3 7h18M10 7V4h4v3"/></>,
  calendar: <><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/></>,
  clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
  thermometer: <><path d="M14 14.8V5a2 2 0 0 0-4 0v9.8a4 4 0 1 0 4 0Z"/><path d="M12 10v7"/></>,
  shuffle: <><path d="M3 6h3c4 0 6 12 10 12h5m-4-4 4 4-4 4M3 18h3c4 0 6-12 10-12h5m-4-4 4 4-4 4"/></>,
  zap: <path d="m13 2-9 12h7l-1 8 10-12h-7z"/>,
  target: <><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/></>,
  chart: <><path d="M3 3v18h18M6 15l5-5 4 3 6-7"/></>,
  check: <><circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/></>,
  play: <path d="m7 4 14 8-14 8z"/>,
  info: <><circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8h.01"/></>,
  pin: <><path d="M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/></>,
  cpu: <><rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6" rx="1"/><path d="M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3"/></>,
  settings: <><circle cx="12" cy="12" r="3"/><path d="m10 3-1 3-3 1-2 3 2 2-1 3 2 3 3-1 2 4 3-2 1-3 3-1 2-3-2-2 1-3-2-3-3 1-2-4z"/></>,
}

export function Icon({ name, size = 20, className = '' }: { name: string; size?: number; className?: string }) {
  return <svg className={`td-icon ${className}`} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>
}

export function IllinoisMark({ simple = false }: { simple?: boolean }) {
  if (simple) return <svg viewBox="0 0 30 36" width="24" height="29" aria-hidden="true"><path d="M2 2H28V10H21V26H28V34H2V26H9V10H2Z" fill="#e84a27" stroke="#13294b" strokeWidth="2"/></svg>
  return <svg className="td-brand-mark" viewBox="0 0 72 72" width="56" height="56" aria-hidden="true">
    <rect x="1" y="1" width="70" height="70" rx="13" fill="#13294b"/>
    <path d="M19 12H53V24H44V48H53V60H19V48H28V24H19Z" fill="white"/>
    <path d="M21 14H51V22H42V50H51V58H21V50H30V22H21Z" fill="#e84a27"/>
    <path d="M6 30H16L23 37H30M42 34H49L56 27H65M42 43H53L59 49H65" stroke="white" strokeWidth="1.5" fill="none" strokeLinejoin="round"/>
    {[[7,30],[65,27],[65,49]].map(([x,y]) => <circle key={`${x}-${y}`} cx={x} cy={y} r="2.4" fill="#13294b" stroke="white" strokeWidth="1.3"/>)}
  </svg>
}
