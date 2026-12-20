import { useEffect, useRef, useState } from 'react'
import { LyricSweep } from './LyricSweep'
import { lanesFor, voiceSlots, type Highlight, type Token } from './lyricTiming'
import { DockIcon } from './DockIcon'
import type { PlaybackStatus } from './shared'

type Match = { recommended?: boolean; current?: boolean; title: string; artist: string; album: string; duration: number | null; timed: boolean; wordTimed?: boolean }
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
  const chosen = item.matches.find(row => row.current === true)
  const live = ['timed', 'plain'].includes(item.state)
  return <div className="lyric-picker">
    {live && <button type="button" className="version-summary" aria-expanded={editing} onClick={() => setEditing(!editing)}>
      {chosen ? <><strong>{chosen.recommended ? 'Best match' : 'Selected'}</strong>
        <span>{chosen.album || chosen.title} · {lengthLabel(chosen.duration) || chosen.artist}</span></> : <span>{item.matches.length ? 'Other recordings' : 'Find another version'}</span>}
      <b>{editing ? 'Close' : item.matches.length ? 'Versions (' + item.matches.length + ')' : 'Search'} {editing ? '▴' : '▾'}</b>
    </button>}
    {editing && <>
      {item.matches.length > 0 && <div className="lyric-results" role="group" aria-label="Choose lyrics">
        {item.matches.map((row, index) => <button type="button" key={index} disabled={disabled}
          aria-pressed={row.current === true} data-recommended={row.recommended === true}
          onClick={() => pick(index + 1)}>
          <span><strong>{row.title}</strong>
          {(row.current || row.recommended) && <em>{row.current ? row.recommended ? 'Playing · Best match' : 'Playing' : 'Best match'}</em>}
          <small>{[row.artist, row.album].filter(Boolean).join(' · ')}</small></span>
          <time>{lengthLabel(row.duration)}</time><b>{row.wordTimed === true ? 'Word' : row.timed ? 'Line' : 'Plain'}</b>
        </button>)}
      </div>}
      <form className={item.artist.length > 21 ? "lyric-many-artists" : ""} aria-label="Search for recording and lyrics" onSubmit={event => {
        event.preventDefault()
        if (!disabled && song.trim()) search(song.trim(), artist.trim())
      }}>
        <label>Song title<input value={song} maxLength={200} required autoComplete="off"
          onChange={event => setSong(event.target.value)} /></label>
        <label>Artist (optional)<input value={artist} maxLength={200} autoComplete="off"
          onChange={event => setArtist(event.target.value)} /></label>
        <button type="submit" disabled={disabled || !song.trim()} title="Search for another recording">
          <DockIcon name="search" />Search
        </button>
      </form>
      <small className="lyric-hint">Choose a version to remember it on this device. Your file tags stay unchanged.</small>
    </>}
  </div>
}

type Display = {
  count:number
  offset:number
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
  wordTimed: boolean
  lanes: Token[][]
  voices: number[]
  position: number
  extras: boolean
  detail: string
  unsaved: boolean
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
    id, state, offset:Number(value.offset_ms || 0), count:Number(value.line_count || 0),
    extras: value.extras === true,
    unsaved: info.unsaved === true,
    wordTimed: value.word_timed === true,
    lanes: lanesFor(value.word_lanes),
    voices: state === 'timed' ? voiceSlots(value.voice_slots, line(value.active).split('\n').length) : [],
    position: Number(value.position_ms || 0) - Number(value.offset_ms || 0) - Number(value.source_offset_ms || 0),
    detail: [typeof info.http === 'number' && typeof info.hits === 'number'
      ? info.http + ' network ' + (info.http === 1 ? 'call' : 'calls') + ' · ' + info.hits +
        (info.hits === 1 ? ' cache hit' : ' cache hits') : '',
      textField('alternate') && 'Alternate spelling · ' + textField('alternate'), textField('other')].filter(Boolean).join(' · '),
    album: textField('album'), artistSource: textField('source'), recordingStatus: textField('musicbrainz'),
    lyricsStatus: typeof info.requests === 'number' && typeof info.records === 'number'
      ? 'LRCLIB · ' + info.records + (info.records === 1 ? ' distinct record' : ' distinct records')
        + ' in ' + info.requests + (info.requests === 1 ? ' lookup' : ' lookups') : '',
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
  const [mode, setMode] = useState<Highlight>(() => {
    try {
      const stored = localStorage.getItem('mariana.lyrics.highlight')
      if (stored === 'word' || stored === 'line' || stored === 'sweep') return stored
    } catch { /* Storage may be disabled. */ }
    return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'word' : 'sweep'
  })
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
  const ticket = current?.state === 'loading' ? current.ticket : null
  const [waiting, setWaiting] = useState(false)
  const [scope, setScope] = useState({ id, ready, ticket })
  if (scope.id !== id || scope.ready !== ready || scope.ticket !== ticket) {
    setScope({ id, ready, ticket })
    setWaiting(false)
    if (scope.id !== id || scope.ready !== ready) {
      setPending(false)
      setProblem('')
      // Song and lyric events can arrive in either order.
      if (!ready) setDisplay(null)
    }
  }
  useEffect(() => {
    if (ticket === null) return
    const timeout = window.setTimeout(() => setWaiting(true), 4500)
    return () => window.clearTimeout(timeout)
  }, [id, ready, ticket])
  useEffect(() => { generation.current++ }, [id, ready])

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
      setDisplay(last => last && next && last.id === next.id && last.offset === next.offset && last.state === next.state
        && last.index === next.index && last.text === next.text && last.active === next.active
        && last.previous === next.previous && last.following === next.following
        && last.artist === next.artist && last.recordingStatus === next.recordingStatus
        && last.lyricsStatus === next.lyricsStatus && last.artistSource === next.artistSource
        && last.wordTimed === next.wordTimed && last.extras === next.extras && last.detail === next.detail
        && last.voices.join() === next.voices.join()
        && (!next.lanes.length || last.position === next.position)
        && last.credit === next.credit && last.ticket === next.ticket ? last : next)
      if (next) setProblem('')
    })
    void api.lyricsStatus?.()?.catch(() => undefined)
    const invalidate = () => { generation.current++ }
    return () => { invalidate(); unsubscribe() }
  }, [api])

  async function load(refresh: boolean, action?: { song: string; artist: string } | { choice: number; ticket: number }, extras?: boolean) {
    if (!enabled || !id) return
    hiding.current = false
    const token = ++generation.current
    setPending(true)
    setProblem('')
    try {
      const response = !action ? await api.lyricsRequest(id, refresh, extras)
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
    <button type="button" className={open ? 'active' : ''} aria-expanded={open} data-shortcut="Lyrics · Y" aria-label="Lyrics"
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
            <p aria-current="true" aria-live="polite" dir="auto">{current.lanes.length && mode !== 'line'
              ? <LyricSweep lanes={current.lanes} voices={current.voices} mode={mode} position={current.position}
                  playing={status?.state === 'playing' || status?.state === 'crossfading'} rate={status?.playback_rate || 1} />
              : current.voices.length ? <span className="lyric-sweep">{current.active.split('\n').map((text, i) =>
                  <span className="lyric-lane" key={i} data-lyric-voice={current.voices[i]} dir="auto">{text}</span>
                )}</span> : current.active || '♪'}</p>
            <p>{current.following}</p>
          </div>
        : current?.state === 'plain' ? <div className="lyric-text" tabIndex={0}>{current.text}</div>
        : <p role="status">{waiting && current?.state === 'loading'
          ? 'Still checking for lyrics. You can keep listening while the search finishes.'
          : !id ? 'Waiting for the next track…' : current?.text || 'Looking for lyrics…'}</p>}
      {current && current.state !== 'loading' && current.state !== 'idle' && <VersionPicker key={'picker:' + current.id + ':' + current.ticket}
        item={current} title={(status?.title || '').slice(0, 200)} disabled={!enabled || pending}
        search={(song, artist) => void load(true, { song, artist })}
        pick={choice => void load(true, { choice, ticket: current.ticket })} />}
      {current && ['plain','timed','unavailable','error'].includes(current.state) &&
        <LyricTools item={current} key={'tools:' + current.id + ':' + current.ticket} />}
      {current?.state === 'timed' && current.wordTimed && (
        <div className="lyric-modes" role="group" aria-label="Highlight style">
          {(['line', 'word', 'sweep'] as const).map(kind => <button type="button" key={kind}
            aria-pressed={mode === kind} onClick={() => {
              setMode(kind)
              try { localStorage.setItem('mariana.lyrics.highlight', kind) } catch { /* Session only. */ }
            }}>{kind[0].toUpperCase() + kind.slice(1)}</button>)}
        </div>
      )}
      {current?.unsaved && <small role="status">Could not save this selection. It will last for this playback.</small>}
      {current?.credit && ['timed', 'plain'].includes(current.state) && <small>{current.credit}</small>}
      {current && (current.detail || current.recordingStatus || current.lyricsStatus) && (
        <details className="lyric-trace">
          <summary>Lookup details</summary>
          {current.detail && <div>{current.detail}</div>}
          {current.recordingStatus && <div>MusicBrainz · {current.recordingStatus}</div>}
          {current.lyricsStatus && <div>{current.lyricsStatus}</div>}
        </details>
      )}
      {current && current.state !== 'idle' && <label className="lyric-extras">
        <input type="checkbox" checked={current.extras} disabled={!enabled || pending || current.state === 'loading'}
          onChange={e => void load(false, undefined, e.currentTarget.checked)} />
        <span>Try Better Lyrics while open
          <small>Shares title, artist, album and duration when more timing is needed.</small></span>
      </label>}
    </section>}
  </>
}

function LyricTools({item}:{item:Display}) {
  const hasOriginal = item.state==='timed' || item.state==='plain'
  const [language,setLanguage]=useState('latin')
  const [text,setText]=useState('')
  const [busy,setBusy]=useState(false)
  const [saving,setSaving]=useState(false)
  const [message,setMessage]=useState('')
  const generation=useRef(0)
  const timer=useRef(0)
  useEffect(()=>()=>{generation.current++;window.clearTimeout(timer.current)},[])
  const offset=async (ms:number)=>{
    if (saving) return
    setSaving(true);setMessage('')
    try {
      const result=await window.mariana.backend.lyricsOffset(item.id,ms)
      if (!result.ok) setMessage(result.error || 'Could not save timing.')
    } catch { setMessage('Timing unavailable.') }
    finally { setSaving(false) }
  }
  function convert() {
    setBusy(true);setText('');setMessage('')
    const ticket=++generation.current
    const run=async (count:number)=>{
      try {
        const result=await window.mariana.backend.languageText?.(item.id,item.ticket,language,count===0)
        if (generation.current!==ticket) return
        if (result?.pending && count < 90) {
          timer.current=window.setTimeout(()=>void run(count+1),850)
          return
        }
        if (result?.languageText) setText(result.languageText)
        else setMessage(language==='latin' ? 'No supported script found. You can load a romanization file.'
          : 'No translation available. Load a text file or configure MARIANA_TRANSLATORS.')
      } catch { if (generation.current===ticket) setMessage('Translation unavailable.') }
      if (generation.current===ticket) setBusy(false)
    }
    void run(0)
  }
  const lines=language==='latin' && item.state==='timed' && text ? text.split('\n') : []
  return <div className="lyric-tools">
    {item.state==='timed' && <div role="group" aria-label="Lyrics timing">
      <button type="button" disabled={saving || item.offset<=-60000}
        title="Show lyrics 100 ms earlier" onClick={()=>void offset(item.offset-100)}>−100</button>
      <output title="Negative shows lyrics earlier. Positive shows lyrics later. Saved for this recording.">
        {item.offset>0?'+':''}{item.offset} ms</output>
      <button type="button" disabled={saving || item.offset>=60000}
        title="Show lyrics 100 ms later" onClick={()=>void offset(item.offset+100)}>+100</button>
      <button type="button" disabled={saving || !item.offset} onClick={()=>void offset(0)}>Reset</button>
      <small>Earlier − / + Later</small>
    </div>}
    <details onToggle={e=>{if(!e.currentTarget.open){generation.current++;window.clearTimeout(timer.current);setBusy(false)}}}>
      <summary>Translation &amp; romanization</summary>
      <div>
        {hasOriginal && <><select aria-label="Lyrics language" disabled={busy} value={language} onChange={e=>{
          setLanguage(e.target.value);setText('');setMessage('')}}>
          {Object.entries({latin:'Latin script',en:'English',hi:'हिन्दी',ar:'العربية',es:'Español',fr:'Français',
            de:'Deutsch',ja:'日本語',ko:'한국어',pt:'Português'}).map(([code,name])=>
              <option key={code} value={code}>{name}</option>)}
        </select>
        <button type="button" disabled={busy} onClick={convert}>
          {busy?'Working…':language==='latin'?'Romanize':'Translate'}</button></>}
        <label className="language-file">Load text<input type="file" accept=".txt,.lrc" disabled={busy}
          onChange={async e=>{
            const file=e.currentTarget.files?.[0]
            if (!file) return
            if (file.size>256000) return setMessage('Choose a smaller file.')
            try {
              setText((await file.text()).replace(/\[\d{1,3}:\d{2}(?:\.\d+)?\]/g,'').slice(0,64000))
              setMessage('')
            } catch {setMessage('Unable to read that file.')}
          }} /></label>
      </div>
      <small>{!hasOriginal?'Load a translation or romanization as text. Automatic conversion needs source lyrics.'
        :language==='latin'?'Approximate phonetic reading on this device.'
        :'Translate sends lyrics to your configured services on a cache miss. Load text stays local.'}</small>
      {lines.length===item.count && item.index>=0 && <strong dir="auto">{lines[item.index]}</strong>}
      {text && <div className="lyric-text alternate-text" dir="auto" tabIndex={0}>{text}</div>}
    </details>
    {message && <small role="status">{message}</small>}
  </div>
}
