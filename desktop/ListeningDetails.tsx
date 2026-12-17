import { useEffect, useId, useRef, useState } from 'react'
import { DockIcon } from './DockIcon'
import { formatSeekTime } from './playbackSeek'
import { useChapters } from './chapterChoices'
import type { PlaybackStatus, DesktopControlResult } from './shared'

function elapsed(value: number) {
  const total = Math.round(value)
  if (value > 0 && total === 0) return '<1s'
  const h = Math.floor(total / 3600)
  const m = Math.floor(total / 60) % 60
  return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(total % 60).padStart(2, '0')
}

function StreamList({ mediaId }: { mediaId: string }) {
  const [offset, setOffset] = useState(0)
  const [result, setResult] = useState<DesktopControlResult>()
  useEffect(() => {
    let done = false
    let timer: number | undefined
    const load = async () => {
      try {
        const response = await window.mariana.backend.streamTimes(mediaId, offset)
        if (!done) setResult(response)
      } catch {
        if (!done) setResult({ ok: false })
      }
      if (!done && offset === 0) timer = window.setTimeout(load, 3000)
    }
    void load()
    return () => { done = true; window.clearTimeout(timer) }
  }, [mediaId, offset])
  const page = result?.streams
  const change = (delta: number) => { setResult(undefined); setOffset(offset + delta) }
  if (!result) return <p role="status">Loading listening time…</p>
  if (!page) return <p role="alert">{result.error || 'Listening time unavailable.'}
    {offset > 0 && <button onClick={() => change(-offset)}>Latest</button>}</p>
  return <>
    <div className="listen-metrics">
      <div><strong>{elapsed(page.seconds)}</strong><small>Total listening time</small></div>
      <div><strong>{page.count.toLocaleString()}</strong><small>Timed streams</small></div>
    </div>
    <p>{result.capture ? 'Seek hotspots appear above the timeline after deliberate seeks.'
      : 'Seek tracking is off. Run hotspots enable to start recording peaks.'}</p>
    {page.partial && <p role="status">Some listening time could not be recorded.</p>}
    <div className="listen-scroll" key={offset}>
      {page.plays.map((row, i) => <div className="listen-row" key={offset + i}>
        <small>#{page.count - offset - i}</small>
        <time>{new Date(row.started * 1000).toLocaleString()}</time>
        <strong>{elapsed(row.seconds)}</strong>
      </div>)}
    </div>
    <div className="listen-pages">
      <small>Earlier plays without timing are excluded.</small>
      {offset > 0 && <button onClick={() => change(-20)}>Newer</button>}
      {offset + 20 < page.count && <button onClick={() => change(20)}>Older</button>}
    </div>
  </>
}

export function ListeningDetails({ status, defaultSnap }: { status: PlaybackStatus; defaultSnap: boolean }) {
  const [view, setView] = useState<'chapters' | 'streams' | null>(null)
  const { markers, mode, starts, save, temporary } = useChapters(status, defaultSnap)
  const [problem, setProblem] = useState('')
  const [saving, setSaving] = useState(false)
  const id = useId()
  async function setLiked(start: number, value: boolean) {
    if (!status.media_id || saving) return
    setProblem('')
    setSaving(true)
    try {
      const result = await window.mariana.backend.chapterLike(status.media_id, start, value)
      if (!result.ok) setProblem(result.error || 'Could not save this chapter.')
    } catch { setProblem('Could not save this chapter.') } finally { setSaving(false) }
  }
  const panel = useRef<HTMLElement>(null)
  const controls = useRef<HTMLSpanElement>(null)
  const trigger = useRef<HTMLButtonElement | null>(null)
  function close() {
    setView(null)
    trigger.current?.focus()
  }
  useEffect(() => {
    if (!view) return
    panel.current?.focus()
    const dismiss = (e: PointerEvent) => {
      if (e.target instanceof Node && !panel.current?.contains(e.target) && !controls.current?.contains(e.target)) setView(null)
    }
    const escape = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopPropagation(); close() } }
    document.addEventListener('pointerdown', dismiss, true)
    document.addEventListener('keydown', escape, true)
    return () => {
      document.removeEventListener('pointerdown', dismiss, true)
      document.removeEventListener('keydown', escape, true)
    }
  }, [view])
  if (!status.media_id) return null
  const chapters = markers.length > 0 && status.seekable
  return <>
    <span className="listen-actions" ref={controls}>
      {chapters && <button type="button" aria-controls={id} aria-label="Chapters" title="Chapters and snapping" aria-expanded={view === 'chapters'}
        onClick={e => { trigger.current = e.currentTarget; setView(view === 'chapters' ? null : 'chapters') }}>
        <DockIcon name="chapters" /><span>Chapters</span><small>{mode === 'off' ? 'Off' : mode === 'all' ? 'All' : starts.length + '/' + markers.length}</small>
      </button>}
      <button type="button" aria-controls={id} aria-label="Streams" title="Listening time and streams" aria-expanded={view === 'streams'}
        onClick={e => { trigger.current = e.currentTarget; setView(view === 'streams' ? null : 'streams') }}><DockIcon name="streams" /><span>Streams</span></button>
    </span>
    {view && <aside id={id} ref={panel} tabIndex={-1} className="listen-card" role="dialog"
      aria-label={view === 'streams' ? 'Listening time' : 'Chapter snapping'}>
      <header><div><strong>{view === 'streams' ? 'Listening time' : 'Chapter snapping'}</strong>
        <small title={status.title || ''}>{status.title || 'Current recording'}</small></div>
        <button type="button" aria-label="Close details" onClick={close}>×</button>
      </header>
      {view === 'streams' ? <StreamList mediaId={status.media_id} /> : <>
        <div role="group" aria-label="Snap mode" className="listen-modes">
          {(['off', 'all', 'selected'] as const).map(item =>
            <button type="button" key={item} aria-pressed={mode === item} onClick={() => save(item)}>
              {item === 'off' ? 'Off' : item === 'all' ? 'All' : 'Selected'}
            </button>)}
        </div>
        <p>{mode === 'off' ? 'Seek freely. Chapter names still appear on hover.'
          : mode === 'all' ? 'Snap within 6 px of any chapter boundary.'
            : 'Check the chapter starts to snap to within 6 px. Unchecked starts stay free.'}</p>
        {temporary && <small>Saved only for this session.</small>}
        <div className="listen-scroll">
          <small>Hearts mark liked chapters in red. Checkboxes control snapping.</small>
          {problem && <p role="alert">{problem}</p>}
          {markers.map(ch => <div key={ch.start_time} className="chapter-choice">
            <label className="listen-row" aria-current={ch.current || undefined}>
            <input type="checkbox" checked={mode === 'all' || (mode === 'selected' && starts.includes(ch.start_time))}
              onChange={e => {
                const selected = new Set(mode === 'all' ? markers.map(m => m.start_time) : mode === 'off' ? [] : starts)
                if (e.currentTarget.checked) selected.add(ch.start_time)
                else selected.delete(ch.start_time)
                save('selected', [...selected])
              }} />
            <span>{ch.title}</span><time>{formatSeekTime(ch.start_time).split('.')[0]}</time>
            </label>
            <button className="chapter-heart" type="button" disabled={saving} aria-pressed={!!ch.liked}
              aria-label={(ch.liked ? 'Unlike ' : 'Like ') + ch.title}
              onClick={() => void setLiked(ch.start_time, !ch.liked)}>
              <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M12 21 3.6 13C-3 5.8 6.4-.6 12 6.4 17.6-.6 27 5.8 20.4 13Z"
                  stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" fill={ch.liked ? 'currentColor' : 'none'} />
              </svg>
            </button>
          </div>)}
        </div>
      </>}
    </aside>}
  </>
}
