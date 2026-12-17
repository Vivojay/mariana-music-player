import { useSyncExternalStore } from 'react'
import { timelineChapters } from './playbackSeek'
import type { PlaybackStatus } from './shared'

type Mode = 'off' | 'all' | 'selected'
type Choice = { mode: Mode; starts: number[] }
const changed = 'mariana:chapter-selection'
const temporary = new Map<string, string>()

function subscribe(notify: () => void) {
  window.addEventListener('storage', notify)
  window.addEventListener(changed, notify)
  return () => {
    window.removeEventListener('storage', notify)
    window.removeEventListener(changed, notify)
  }
}

function read(key: string) {
  if (temporary.has(key)) return temporary.get(key)!
  try { return localStorage.getItem(key) } catch { return null }
}

export function useChapters(status: PlaybackStatus | null, defaultEnabled: boolean) {
  const markers = status ? timelineChapters(status) : []
  const key = 'mariana.seek.choices.' + status?.media_id
  const raw = useSyncExternalStore(subscribe, () => read(key), () => null)
  let choice: Choice = { mode: defaultEnabled ? 'all' : 'off', starts: [] }
  if (raw) {
    try {
      const saved = JSON.parse(raw)
      if (saved && ['off', 'all', 'selected'].includes(saved.mode) && Array.isArray(saved.starts)) {
        const available = new Set(markers.map(marker => marker.start_time))
        choice = { mode: saved.mode, starts: saved.starts.filter((t: unknown) => typeof t === 'number' && available.has(t)) }
      }
    } catch { /* Fall back to the desktop default. */ }
  }
  function save(mode: Mode, starts = choice.starts) {
    const next = JSON.stringify({ mode, starts })
    try {
      localStorage.setItem(key, next)
      temporary.delete(key)
    } catch { temporary.set(key, next) }
    window.dispatchEvent(new Event(changed))
  }
  return { ...choice, save, markers, temporary: temporary.has(key),
    snap: choice.mode === 'selected' ? new Set(choice.starts) : choice.mode === 'all' }
}
