import { useEffect, useRef, useState } from 'react'
import { DockIcon } from './DockIcon'
import type { PlaybackStatus } from './shared'

type Match = { title: string; artist: string; album: string; duration: number | null; timed: boolean }
function isMatch(row: unknown): row is Match {
  const item = row as Partial<Match> | null
  return typeof item?.title === 'string' && typeof item.artist === 'string'
    && typeof item.album === 'string' && typeof item.timed === 'boolean'
    && (item.duration === null || typeof item.duration === 'number' && Number.isFinite(item.duration))
}
function lengthLabel(value: number | null) {
  const seconds = Math.round(value || 0)
  return seconds ? Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0') : ''
}
function VersionPicker({ item, title, disabled, search, pick }: {
  item: Display; title: string; disabled: boolean
  search: (song: string, artist: string) => void; pick: (choice: number) => void
}) {
  const [song, setSong] = useState(item.title || title)
  const [artist, setArtist] = useState(item.artist)
  const [editing, setEditing] = useState(!['timed', 'plain'].includes(item.state))
  return <div className="lyric-picker">
    {!editing ? <button type="button" onClick={() => setEditing(true)}><DockIcon name="search" />Find another version</button> : <>
      <form className={item.artist.length > 21 ? "lyric-many-artists" : ""} aria-label="Search for recording and lyrics" onSubmit={event => {
        event.preventDefault()
        if (!disabled && song.trim()) search(song.trim(), artist.trim())
      }}>
        <label>Song title<input value={song} maxLength={200} required autoComplete="off"
          onChange={event => setSong(event.target.value)} /></label>
        <label>Artist (optional)<input value={artist} maxLength={200} autoComplete="off"
          onChange={event => setArtist(event.target.value)} /></label>
        <button type="submit" disabled={disabled || !song.trim()} title="Search LRCLIB">
          <DockIcon name="search" />Search
        </button>
      </form>
      {item.matches.length > 0 && <div className="lyric-results" role="group" aria-label="Choose lyrics">
        {item.matches.map((row, index) => <button type="button" key={index} disabled={disabled}
          onClick={() => pick(index + 1)}>
          <span><strong>{row.title}</strong><small>{[row.artist, row.album].filter(Boolean).join(' · ')}</small></span>
          <time>{lengthLabel(row.duration)}</time><b>{row.timed ? 'Synced' : 'Plain'}</b>
        </button>)}
      </div>}
      <small className="lyric-hint">Search MusicBrainz and LRCLIB for this playback. Your file tags stay unchanged.</small>
    </>}
  </div>
}

type Display = {
  id: string
  ticket: number
  matches: Match[]
  album: string
  artistSource: string
  recordingStatus: string
  lyricsStatus: string
  title: string
  artist: string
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
  const state = value.state
  const id = value.media_id ?? (state === 'idle' ? '' : null)
  if (value.visible !== true || typeof id !== 'string' || typeof state !== 'string'
    || !['idle', 'loading', 'plain', 'timed', 'unavailable', 'error'].includes(state)) return null
  const text = state === 'plain' ? value.plain : value.unavailable_reason
  const info = (value.lookup && typeof value.lookup === 'object' ? value.lookup : {}) as Record<string, unknown>
  const textField = (key: string) => typeof info[key] === 'string' ? String(info[key]).slice(0, 200) : '' 
  return {
    id, state,
    album: textField('album'), artistSource: textField('source'), recordingStatus: textField('musicbrainz'),
    lyricsStatus: typeof info.requests === 'number' && typeof info.records === 'number'
      ? 'LRCLIB returned ' + info.records + (info.records === 1 ? ' distinct record' : ' distinct records')
        + ' across ' + info.requests + (info.requests === 1 ? ' lookup.' : ' lookups.') : '',
    ticket: typeof value.ticket === 'number' ? value.ticket : -1,
    matches: Array.isArray(value.matches) ? value.matches.slice(0, 6).filter(isMatch) : [],
    title: Array.isArray(value.query) && typeof value.query[0] === 'string' ? value.query[0] : '',
    artist: Array.isArray(value.query) && typeof value.query[1] === 'string' ? value.query[1] : '',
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
  const open = Boolean(display || pending || problem)
  const hiding = useRef(false)
  const enabled = Boolean(ready && id && !status?.policy?.blocked)
  const [waiting, setWaiting] = useState(false)
  useEffect(() => {
    setWaiting(false)
    if (current?.state !== 'loading') return
    const timeout = window.setTimeout(() => setWaiting(true), 4500)
    return () => window.clearTimeout(timeout)
  }, [current?.state, current?.ticket])
  useEffect(() => {
    generation.current++
    setPending(false)
    setProblem('')
    // Song events and lyric events can arrive in either order.
    if (!ready) setDisplay(null)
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
      if (data.visible === false) hiding.current = false
      if (hiding.current) return
      const next = project(data)
      setDisplay(last => last && next && last.id === next.id && last.state === next.state
        && last.index === next.index && last.text === next.text && last.active === next.active
        && last.previous === next.previous && last.following === next.following
        && last.artist === next.artist && last.recordingStatus === next.recordingStatus
        && last.lyricsStatus === next.lyricsStatus && last.artistSource === next.artistSource
        && last.credit === next.credit && last.ticket === next.ticket ? last : next)
      if (next) setProblem('')
    })
    void api.lyricsStatus().catch(() => undefined)
    return () => { generation.current++; unsubscribe() }
  }, [api])

  async function load(refresh: boolean, action?: { song: string; artist: string } | { choice: number; ticket: number }) {
    if (!enabled || !id) return
    hiding.current = false
    const token = ++generation.current
    setPending(true)
    setProblem('')
    try {
      const response = !action ? await api.lyricsRequest(id, refresh)
        : 'choice' in action ? await api.lyricsPick(id, action.choice, action.ticket)
        : await api.lyricsSearch(id, action.song, action.artist)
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
    hiding.current = true
    const token = generation.current
    void api.lyricsHide().then(result => {
      if (!result.ok && generation.current === token) {
        hiding.current = false
        setProblem('Could not stop lyrics. Close again to retry.')
      }
    }).catch(() => {
      if (generation.current === token) {
        hiding.current = false
        setProblem('Could not stop lyrics. Close again to retry.')
      }
    })
  }

  return <>
    <button type="button" className={open ? 'active' : ''} aria-expanded={open} aria-label="Lyrics"
      disabled={!enabled && !open} title={enabled ? 'Show or hide lyrics' : 'Play a track to request lyrics'}
      onClick={() => open ? close() : void load(false)}><DockIcon name="lyrics" /><span>Lyrics</span></button>
    {open && <section className="dock-lyrics" role="region" aria-label="Current lyrics"
      onKeyDown={event => { if (event.key === 'Escape') { event.stopPropagation(); close() } }}>
      <header>
        <strong>{status?.title || 'Lyrics'}</strong>
        <button type="button" disabled={!enabled || pending || current?.state === 'loading'}
          title="Retry automatic lookup" onClick={() => void load(true)}><DockIcon name="refresh" />Refresh</button>
        <button type="button" aria-label="Close lyrics" title="Close lyrics" onClick={close}><DockIcon name="close" /></button>
      </header>
      {current && current.state !== 'loading' && current.artist && (
        <div className="lyric-identity">
          <strong>{current.artist}</strong>
          {current.album && <span> · {current.album}</span>}
          {current.artistSource && <small>{current.artistSource}</small>}
        </div>
      )}
      {problem ? <p role="status">{problem}</p>
        : current?.state === 'timed' ? <div className="lyric-lines" key={current.index}>
            <p>{current.previous}</p>
            <p aria-current="true" aria-live="polite">{current.active || '♪'}</p>
            <p>{current.following}</p>
          </div>
        : current?.state === 'plain' ? <div className="lyric-text" tabIndex={0}>{current.text}</div>
        : <p role="status">{waiting && current?.state === 'loading'
          ? 'Still checking for lyrics. You can keep listening while the search finishes.'
          : !id ? 'Waiting for the next track…' : current?.text || 'Looking for lyrics…'}</p>}
      {current?.credit && ['timed', 'plain'].includes(current.state) && <small>{current.credit}</small>}
      {current && (current.recordingStatus || current.lyricsStatus) && (
        <details className="lyric-trace">
          <summary>Lookup details</summary>
          {current.recordingStatus && <div>MusicBrainz · {current.recordingStatus}</div>}
          {current.lyricsStatus && <div>{current.lyricsStatus}</div>}
        </details>
      )}
      {current && current.state !== 'loading' && current.state !== 'idle' && <VersionPicker key={current.id + ':' + current.ticket}
        item={current} title={(status?.title || '').slice(0, 200)} disabled={!enabled || pending}
        search={(song, artist) => void load(true, { song, artist })}
        pick={choice => void load(true, { choice, ticket: current.ticket })} />}
    </section>}
  </>
}
