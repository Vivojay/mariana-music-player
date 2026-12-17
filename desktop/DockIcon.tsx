const shapes = {
  lyrics: 'M4 4h16v13H9l-5 4V4ZM8 9h8M8 13h5',
  chapters: 'M4 5h16v15H4zM9 5v15M13 10h3M13 14h3',
  streams: 'M4 15V9m4 10V5m4 16V3m4 14V7m4 7v-4',
  karaoke: 'M9 6a3 3 0 0 1 6 0v5a3 3 0 1 1-6 0zM5 10v1a7 7 0 0 0 14 0v-1m-7 8v3m-4 0h8',
  clip: 'M5 11v8a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-8m-7 4V3m-5 5 5-5 5 5',
  station: 'M10 12a2 2 0 1 0 4 0 2 2 0 1 0-4 0M8 7a6.5 6.5 0 0 0 0 10m8-10a6.5 6.5 0 0 1 0 10M5 4a10.5 10.5 0 0 0 0 16M19 4a10.5 10.5 0 0 1 0 16',
  queue: 'M3 5h18M3 11h10M3 17h7m6-5 6 4-6 4z',
  downloads: 'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',
  motion: 'M3 7h7M2 12h5M4 17h6m0-5a6 6 0 1 0 12 0 6 6 0 0 0-12 0',
  refresh: 'M20 5v6h-6m6-1a8.25 8.25 0 1 0-1.25 7',
  close: 'M5 5l14 14M5 19 19 5',
  search: 'M3 10a7 7 0 1 0 14 0 7 7 0 1 0-14 0m12 5 6 6',
}
export function DockIcon({ name }: { name: keyof typeof shapes }) {
  return <svg className="dock-symbol" viewBox="0 0 24 24" width="16" height="16" fill="none"
    aria-hidden="true" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d={shapes[name]} />
  </svg>
}
