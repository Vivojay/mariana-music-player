import {useCallback, useEffect, useRef, useState} from 'react'
import type {PlaybackStatus, StageData, PlayerStageResult} from './shared'

export function FrameControls() {
  if (window.mariana.platform === 'darwin') return null
  return <div className="frame-controls" role="group" aria-label="Window">
    {(['minimize','maximize','close'] as const).map((action,i) =>
      <button type="button" key={action} title={['Minimize','Maximize or restore','Close window'][i]}
        aria-label={['Minimize','Maximize or restore','Close window'][i]}
        onClick={() => void window.mariana.app.windowControl?.(action)}>
        <svg aria-hidden="true" viewBox="0 0 20 20"><path d={['M4 10h12','M5 5h10v10H5Z','M5 5l10 10M5 15L15 5'][i]}/></svg>
      </button>)}
  </div>
}

export function TrackTools({status, error}: {status:PlaybackStatus; error:(s:string)=>void}) {
  const id = status.media_id
  const api = window.mariana.backend
  const [info,setInfo] = useState<StageData>()
  const [busy,setBusy] = useState(false)
  const [downloadNote,setDownloadNote] = useState('')
  const token = useRef(0)
  const dialog = useRef<HTMLDialogElement>(null)
  const eligible = !!id && status.finite && !status.live && !status.policy?.blocked
  useEffect(() => {
    if (!id || !eligible || !api.playerStage) return
    let alive = true
    let timer = 0
    const refresh = async () => {
      const revision = token.current
      let wait = 5000
      try {
        const response = await api.playerStage?.(id,'status')
        if (alive && response?.stage && revision === token.current) {
          setInfo(response.stage)
          if (response.stage.cache === 'saving') wait = 1500
        }
      } catch { /* Reconnect on the next refresh. */ }
      if (alive) timer = window.setTimeout(refresh,wait)
    }
    void refresh()
    const invalidate = () => { token.current++ }
    return () => { alive=false; invalidate(); window.clearTimeout(timer) }
  },[id,eligible,api])
  if (!id || !eligible) return null
  const mode = info?.mode ?? 'off'
  const next = {off:'Repeat once', once:'Repeat continuously', infinite:'Turn repeat off'}[mode]
  const cache = info?.cache === 'saving' ? 'Saving audio…' : info?.cache === 'cached' ? 'Cached audio'
    : info?.cache === 'stream' && mode !== 'off' ? 'Streaming' : ''
  async function run(action:'loop'|'mp3'|'mp4') {
    if (!id || busy) return
    const revision = ++token.current
    setBusy(true)
    setDownloadNote('')
    error('')
    try {
      const result: PlayerStageResult | undefined = action === 'loop' ? await api.playerStage?.(id,'loop') : await api.downloadCurrent(id,action)
      if (revision !== token.current) return
      if (result?.stage) setInfo(result.stage)
      if (action !== 'loop') {
        setDownloadNote(result?.ok ? 'Queued. Follow progress in Media → Downloads.' :
          result?.error || 'Download unavailable for this recording.')
      } else if (!result?.ok) error(result?.error || 'Repeat unavailable for this track.')
    } catch {
      if (revision === token.current) {
        if (action === 'loop') error('Could not reach the player.')
        else setDownloadNote('Could not reach the player.')
      }
    } finally { if (revision===token.current) { token.current++; setBusy(false) } }
  }
  return <div className="track-tools">
    <button type="button" className="stage-loop" aria-label={'Repeat ' + mode + '. ' + next}
      aria-pressed={mode !== 'off'} data-shortcut={next + ' · R'} title={next + ' (R)'}
      disabled={busy || !info} onClick={()=>void run('loop')}>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11V8a3 3 0 0 1 3-3h13m-3-3 3 3-3 3m5 5v3a3 3 0 0 1-3 3H5m3 3-3-3 3-3"/></svg>
      {mode !== 'off' && <b>{mode === 'once' ? '1' : '∞'}</b>}
    </button>
    {info?.download && <button type="button" aria-label="Download current track" title="Download audio or video"
      onClick={()=>{setDownloadNote('');dialog.current?.showModal()}} disabled={busy}>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/></svg>
      <span>Download</span>
    </button>}
    {cache && <small role="status">{cache}</small>}
    <dialog ref={dialog} className="stage-dialog" aria-label="Download current track">
      <header>Download to your music folder<button type="button" onClick={()=>dialog.current?.close()}>Close</button></header>
      <p dir="auto">{status.title}</p>
      <button type="button" disabled={busy} onClick={()=>void run('mp3')}>Save audio · MP3</button>
      {status.source === 'youtube' && <button type="button" disabled={busy} onClick={()=>void run('mp4')}>Save video · MP4</button>}
    {downloadNote && <p role="status">{downloadNote}</p>}
    </dialog>
  </div>
}

const bindings = [
  ['Space / K','Play or pause','.desktop-transport button:nth-child(2)'],
  ['J','Back 10 seconds','-10'], ['L','Forward 10 seconds','+10'],
  ['←','Back 5 seconds','-5'], ['→','Forward 5 seconds','+5'],
  ['0–9','Jump to 0–90%','percent'], ['Home','Restart track','.playback-replay'],
  ['Shift + P','Previous track','.desktop-transport button:first-child'],
  ['Shift + N','Next track','.desktop-transport button:last-child'],
  ['R','Cycle repeat','.stage-loop'], ['F','Toggle favourite','.desktop-player-row .favorite-toggle'],
  ['Y','Show or hide lyrics','button[aria-label="Lyrics"]'], ['W','Pin or unpin waveform','waveform'],
  ['/','Explore commands','input[aria-label="Explore commands"]'],
] as const

export function Shortcuts({status,seek}: {status:PlaybackStatus|null;seek:(seconds:number)=>void}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [query,setQuery] = useState('')
  const label = window.mariana.platform === 'darwin' ? '⌘ K' : 'Ctrl + K'
  function show() { setQuery(''); dialog.current?.showModal(); dialog.current?.querySelector('input')?.focus() }
  const invoke = useCallback((action:string) => {
    if (dialog.current?.open) dialog.current.close()
    if (action === 'waveform') {
      window.dispatchEvent(new Event('mariana:toggle-waveform'))
      return
    }
    const duration = status?.duration_seconds
    if (/^[-+%]/.test(action)) {
      if (duration && status?.seekable && !status.live) {
        const target = action.startsWith('%') ? duration * Number(action.slice(1)) / 10
          : status.position_seconds + Number(action)
        seek(Math.min(Math.max(0,duration-.05), Math.max(0,target)))
      }
    } else {
      const node = document.querySelector<HTMLElement>(action)
      if (node instanceof HTMLInputElement) node?.focus()
      else node?.click()
    }
  }, [status, seek])
  const current = useRef(invoke)
  useEffect(()=>{ current.current = invoke },[invoke])
  useEffect(()=>{
    const key = (e:KeyboardEvent) => {
      if (e.defaultPrevented || e.isComposing || e.altKey) return
      const k=e.key.toLowerCase()
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && (k==='k' || k==='/')) {
        if (document.querySelector('dialog[open]:not(.shortcut-list), [aria-modal="true"]:not(.shortcut-list)')) return
        if (k==='/' && e.target instanceof Element && e.target.closest('input,textarea,select,[contenteditable],.xterm')) return
        e.preventDefault()
        if (!e.repeat) { if (dialog.current?.open) dialog.current.close(); else show() }
        return
      }
      if (e.ctrlKey || e.metaKey || document.querySelector('dialog[open], [aria-modal="true"]')
          || (e.target instanceof Element && e.target.closest('input,textarea,select,[contenteditable],.xterm,[role="slider"],video,.playback-seek-target,.seek-precision-panel'))) return
      if (k===' ' && e.target instanceof Element && e.target.closest('button,a,summary,[role="button"]')) return
      const keyName = e.shiftKey ? 'Shift + '+k.toUpperCase() :
        ({' ':'Space / K', k:'Space / K', arrowleft:'←', arrowright:'→', home:'Home'} as Record<string,string>)[k] || k.toUpperCase()
      const action = !e.shiftKey && /^\d$/.test(k) ? '%'+k : bindings.find(row=>row[0]===keyName)?.[2]
      // The shared timeline handles W, including when the timeline has focus.
      if (!action || action === 'waveform') return
      e.preventDefault()
      if (e.repeat && !/^[-+]/.test(action)) return
      current.current(action)
    }
    window.addEventListener('keydown',key,true)
    return ()=>window.removeEventListener('keydown',key,true)
  },[])
  return <>
    <button type="button" title={'Keyboard shortcuts · '+label} aria-label="Keyboard shortcuts" aria-keyshortcuts="Control+k Meta+k Control+/ Meta+/" onClick={show}>⌨</button>
    <dialog ref={dialog} className="stage-dialog shortcut-list" aria-label="Keyboard shortcuts">
      <header>Keyboard shortcuts <kbd>{label}</kbd><button type="button" aria-label="Close keyboard shortcuts" onClick={()=>dialog.current?.close()}>Close</button></header>
      <input type="search" aria-label="Filter shortcuts" value={query} placeholder="Find an action" onChange={e=>setQuery(e.target.value)} />
      {bindings.filter(row=>row.slice(0,2).join(' ').toLowerCase().includes(query.toLowerCase())).map(([key,name,action])=>
        action==='percent' ? <div className="key-digits" key={key}>{name}
          {Array.from({length:10},(_,i)=><button type="button" key={i} onClick={()=>invoke('%'+i)}>{i}</button>)}</div>
          : <button className="shortcut-row" type="button" key={key} onClick={()=>invoke(action)}>{name}<kbd>{key}</kbd></button>)}
    </dialog>
  </>
}
