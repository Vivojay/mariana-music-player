import { useEffect, useRef, useState } from 'react'
import type { PlaybackStatus } from './shared'

type Display = {
  id: string
  state: string
  previous: string
  active: string
  following: string
  text: string
  credit: string
  index: number
}

function line(cue: unknown) {
  const value = (cue as {text?: unknown} | null)?.text
  return typeof value === 'string' ? value.slice(0, 2000) : ''
}

function project(value: Record<string, unknown>): Display | null {
  const { state, media_id: id } = value
  if (value.visible !== true || typeof id !== 'string' || typeof state !== 'string'
    || !['loading', 'plain', 'timed', 'unavailable', 'error'].includes(state)) return null
  const text = state === 'plain' ? value.plain : value.unavailable_reason
  return {
    id, state,
    active: line(value.active), previous: line(value.previous), following: line(value.following),
    text: typeof text === 'string' ? text.slice(0, 64000) : '',
    credit: typeof value.attribution === 'string' ? value.attribution.slice(0, 240) : '',
    index: typeof value.active_index === 'number' ? value.active_index : -1,
  }
}

export function LyricsDock({ status, ready }: { status: PlaybackStatus | null; ready: boolean }) {
  const id = status?.media_id
  const [display, setDisplay] = useState<Display | null>(null)
  const [problem, setProblem] = useState('')
  const [pending, setPending] = useState(false)
  const generation = useRef(0)
  const latest = useRef(-1)
  const api = window.mariana.backend
  const current = display && display.id === id ? display : null
  const open = Boolean(current || pending || problem)
  const enabled = Boolean(ready && id && !status?.policy?.blocked)
  useEffect(() => {
    generation.current++
    setPending(false)
    setProblem('')
    setDisplay(old => ready && old?.id === id ? old : null)
  }, [id, ready])

  useEffect(() => {
    const unsubscribe = api.onEvent(event => {
      if (event.event === 'starting' || event.event === 'fatal-error') {
        latest.current = -1
        setDisplay(null)
        return
      }
      if (event.event !== 'lyrics') return
      const data = event.payload
      if (typeof data.revision !== 'number' || data.revision < latest.current) return
      latest.current = data.revision
      const next = project(data)
      setDisplay(last => last && next && last.id === next.id && last.state === next.state
        && last.index === next.index && last.text === next.text && last.active === next.active
        && last.previous === next.previous && last.following === next.following
        && last.credit === next.credit ? last : next)
      if (next) setProblem('')
    })
    void api.lyricsStatus().catch(() => undefined)
    return () => { generation.current++; unsubscribe() }
  }, [api])

  async function load(refresh: boolean) {
    if (!enabled || !id) return
    const token = ++generation.current
    setPending(true)
    setProblem('')
    try {
      const response = await api.lyricsRequest(id, refresh)
      if (generation.current === token && !response.ok) setProblem(response.error || 'Lyrics request failed.')
    } catch {
      if (generation.current === token) setProblem('Could not connect to the lyrics service.')
    } finally {
      if (generation.current === token) setPending(false)
    }
  }

  function close() {
    generation.current++
    setDisplay(null)
    setProblem('')
    setPending(false)
    void api.lyricsHide().catch(() => undefined)
  }

  return <>
    <button type="button" className={open ? 'active' : ''} aria-expanded={open}
      disabled={!enabled && !open} title={enabled ? 'Show or hide lyrics' : 'Play a track to request lyrics'}
      onClick={() => open ? close() : void load(false)}>Lyrics</button>
    {open && <section className="dock-lyrics" role="region" aria-label="Current lyrics"
      onKeyDown={event => { if (event.key === 'Escape') { event.stopPropagation(); close() } }}>
      <header>
        <strong>{status?.title || 'Lyrics'}</strong>
        <button type="button" disabled={!enabled || pending || current?.state === 'loading'}
          onClick={() => void load(true)}>Refresh</button>
        <button type="button" aria-label="Close lyrics" onClick={close}>Close</button>
      </header>
      {problem ? <p role="status">{problem}</p>
        : current?.state === 'timed' ? <div className="lyric-lines" key={current.index}>
            <p>{current.previous}</p>
            <p aria-current="true" aria-live="polite">{current.active || '♪'}</p>
            <p>{current.following}</p>
          </div>
        : current?.state === 'plain' ? <div className="lyric-text" tabIndex={0}>{current.text}</div>
        : <p role="status">{current?.text || 'Looking for lyrics…'}</p>}
      {current?.credit && <small>{current.credit}</small>}
    </section>}
  </>
}
