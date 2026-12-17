import { useEffect, useLayoutEffect, useRef, useState, type PointerEvent as ReactPointer, type RefObject } from 'react'
import { chapterAtTarget, effectiveSeekTarget, formatSeekTime, seekBounds, timelineChapters } from './playbackSeek'
import type { PlaybackStatus, StageData } from './shared'

type View = { zoom: number; pan: number | null }
type Drag = { id: number; x: number; from: number; moved: boolean }
const clamp = (n: number, max: number) => Math.min(max, Math.max(0, n))
const shortTime = (n: number) => formatSeekTime(n).split('.')[0]

// Only one timeline owns the shortcut, even with both picture and main controls mounted.
function activeRail() {
  const scope = document.fullscreenElement || document
  const selector = '.wave-rail[data-available="true"]'
  return scope.querySelector(selector + ':hover') ?? scope.querySelector(selector + '[data-zone="true"]')
    ?? scope.querySelector(selector + '[data-pinned="true"]')
    ?? scope.querySelector(selector + ':focus-within') ?? scope.querySelector('.local-video-panel ' + selector)
    ?? scope.querySelector(selector)
}

export function useInlineWave(
  status: PlaybackStatus, enabled: boolean, pending: boolean, track: RefObject<HTMLButtonElement | null>,
  snap: boolean | ReadonlySet<number>, closePrecision: () => void,
) {
  const request = typeof window === 'undefined' ? undefined
    : window.mariana?.backend?.playerStage ?? window.marianaMini?.waveform
  const id = status.media_id
  const duration = status.duration_seconds || 1
  const available = !!(id && request && (enabled || pending) && !status.policy?.blocked)
  const rail = useRef<HTMLSpanElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const label = useRef<HTMLSpanElement>(null)
  const drag = useRef<Drag | null>(null)
  const swallowClick = useRef(false)
  const pointer = useRef<number | null>(null)
  const origin = useRef(0)
  const [over, setOver] = useState(false)
  const [zone, setZone] = useState(false)
  const [pinned, setPinned] = useState(false)
  const [suppressed, setSuppressed] = useState(false)
  const [precision, setPrecision] = useState(false)
  const [view, setView] = useState<View>({ zoom: 1, pan: null })
  const [data, setData] = useState<StageData>()
  const [failed, setFailed] = useState(false)
  const [prepare, setPrepare] = useState(false)
  const [retry, setRetry] = useState(0)
  const showing = available && !precision && (pinned || ((over || zone) && !suppressed))
  const ready = showing && data?.wave === 'ready' && data.peaks.length > 0
  const span = duration / view.zoom
  const close = () => {
    setPinned(false)
    setSuppressed(true)
    drag.current = null
    setView({ zoom: 1, pan: null })
  }

  useEffect(() => {
    if (!available) return
    const toggle = (event?: Event) => {
      if (event instanceof CustomEvent && event.detail !== id) return
      if (activeRail() !== rail.current) return
      if (pinned) close()
      else {
        closePrecision()
        setPrecision(false)
        setSuppressed(false)
        setPinned(true)
      }
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.isComposing || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey
        || (e.target instanceof Element && e.target.closest('input,textarea,select,[contenteditable],.xterm'))
        || document.querySelector('dialog[open], [aria-modal="true"]')) return
      if (e.key.toLowerCase() === 'w' && activeRail() === rail.current) {
        e.preventDefault()
        if (!e.repeat) toggle()
      } else if (e.key === 'Escape' && showing && activeRail() === rail.current) {
        e.preventDefault()
        close()
      }
    }
    window.addEventListener('keydown', onKey, true)
    window.addEventListener('mariana:toggle-waveform', toggle)
    return () => {
      window.removeEventListener('keydown', onKey, true)
      window.removeEventListener('mariana:toggle-waveform', toggle)
    }
  }, [available, pinned, showing, closePrecision, id])

  // Delegating hover to the controller keeps play, like, artwork and the
  // operations strip clickable. Only the actual rail owns seek, drag and wheel.
  useLayoutEffect(() => {
    const root = rail.current
    if (!root || !available) { setZone(false); return }
    const mini = root.closest('.mini-player')
    const local = root.closest('.local-video-bottom')
    const parent = root.closest('.statusbar') || root.closest('.desktop-player-row')
    const controls = mini?.querySelector('.mini-player-controls')
    const areas = [local || parent || mini, local && controls].filter((v): v is HTMLElement => v instanceof HTMLElement)
    const enterZone = (event?: PointerEvent) => {
      if (event?.pointerType === 'touch') return
      // Floating tools (lyrics, queue, etc.) are DOM descendants of the footer,
      // but their off-strip area should not hold the waveform open.
      if (event && !areas.some(area => {
        const box = area.getBoundingClientRect()
        return event.clientX >= box.left && event.clientX <= box.right
          && event.clientY >= box.top && event.clientY <= box.bottom
      })) {
        setZone(false)
        leave()
        return
      }
      if (event?.type === 'pointerenter') setSuppressed(false)
      setZone(true)
    }
    const exitZone = (event: PointerEvent) => {
      if (event.pointerType === 'touch' || areas.some(v => event.relatedTarget instanceof Node && v.contains(event.relatedTarget))) return
      setZone(false)
      leave()
    }
    const blur = () => { setZone(false); leave() }
    for (const area of areas) {
      area.addEventListener('pointerenter', enterZone)
      area.addEventListener('pointerover', enterZone)
      area.addEventListener('pointerleave', exitZone)
      if (area.matches(':hover') && window.matchMedia?.('(hover: hover)').matches) enterZone()
    }
    window.addEventListener('blur', blur)
    return () => {
      window.removeEventListener('blur', blur)
      for (const area of areas) {
        area.removeEventListener('pointerenter', enterZone)
      area.removeEventListener('pointerover', enterZone)
        area.removeEventListener('pointerleave', exitZone)
      }
    }
  }, [id, available, pinned])

  // Do not download a track on hover. Only the explicit Cache action can send "prepare".
  // The surrounding timeline is keyed by media and duration. Keep peaks across hover cycles.
  const loaded = data?.wave === 'ready'
  useEffect(() => {
    if (!showing || !id || !request || loaded) return
    let cancelled = false
    let timer = 0
    let attempts = 0
    setFailed(false)
    const load = async () => {
      try {
        const response = await request(id, prepare && !attempts ? 'prepare' : 'wave')
        if (cancelled) return
        const result = response?.stage
        if (!response?.ok || !result || result.wave === 'unavailable' ||
            (result.wave === 'ready' && !result.peaks.length) || (prepare && result.wave === 'offer')) {
          setFailed(true)
          return
        }
        setData(result)
        if (result.wave === 'pending' || result.wave === 'offer') {
          if (++attempts > 160) {
            if (result.wave !== 'offer') setFailed(true)
          } else timer = window.setTimeout(load, result.wave === 'offer' ? 4000 : 650)
        }
      } catch { if (!cancelled) setFailed(true) }
    }
    timer = window.setTimeout(load, prepare ? 0 : 100)
    return () => { cancelled = true; window.clearTimeout(timer) }
  }, [request, id, showing, loaded, prepare, retry])

  function zoomBy(factor: number, anchor = .5) {
    const left = origin.current
    setView(old => {
      const zoom = Math.max(1, Math.min(64, old.zoom * factor))
      if (zoom === old.zoom) return old
      const width = duration / zoom
      return { zoom, pan: zoom === 1 ? null : clamp(left + anchor * (duration / old.zoom - width), duration - width) }
    })
  }
  useEffect(() => {
    const el = track.current
    if (!ready || !el) return
    const scroll = (e: WheelEvent) => {
      if (e.ctrlKey || e.metaKey || pending) return
      const rect = el.getBoundingClientRect()
      if (rect.width <= 0) return
      e.preventDefault()
      e.stopPropagation()
      if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
        setView({ zoom: view.zoom, pan: clamp(origin.current + e.deltaX * span / rect.width, duration - span) })
      } else if (e.deltaY) zoomBy(e.deltaY < 0 ? 2 : .5, clamp((e.clientX - rect.left) / rect.width, 1))
    }
    el.addEventListener('wheel', scroll, { passive: false })
    return () => el.removeEventListener('wheel', scroll)
  }, [ready, track, duration, span, pending, view.zoom])

  // Use the same interpolated clock as the ordinary progress bar. Read the current
  // viewport at click time so a following waveform seeks exactly where it was drawn.
  useLayoutEffect(() => {
    const el = canvas.current
    const ctx = el?.getContext('2d')
    if (!el || !ctx || !ready || !data) return
    const progress = track.current?.querySelector('progress')
    const ink = getComputedStyle(el).getPropertyValue('--accent').trim() || '#66dbff'
    const chapters = timelineChapters(status)
    const bounds = seekBounds(status, duration)
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    const peaks = data.peaks
    let frame = 0, last = -1, lastPlay = -1, lastPointer = -1, lastWidth = 0, lastHeight = 0
    const draw = (now: number) => {
      frame = requestAnimationFrame(draw)
      if (last >= 0 && now - last < (reduced ? 140 : 24)) return
      last = now
      const width = el.clientWidth, height = el.clientHeight
      if (!width || !height) return
      const play = progress ? progress.value * duration / 100 : status.position_seconds
      const ratio = Math.min(2, window.devicePixelRatio || 1)
      if (lastPlay === play && lastPointer === (pointer.current ?? -1)
          && width * ratio === lastWidth && height * ratio === lastHeight) return
      lastWidth = width * ratio
      lastHeight = height * ratio
      lastPlay = play
      lastPointer = pointer.current ?? -1
      if (el.width !== Math.round(width * ratio) || el.height !== Math.round(height * ratio)) {
        el.width = Math.round(width * ratio)
        el.height = Math.round(height * ratio)
      }
      const left = clamp(view.pan ?? play - span / 2, duration - span)
      origin.current = left
      const xAt = (time: number) => (time - left) / span * width
      const cursor = xAt(play)
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
      ctx.clearRect(0, 0, width, height)
      for (let x = 0; x < width; x += 2) {
        const first = Math.floor((left + span * x / width) * peaks.length / duration)
        const end = Math.min(peaks.length, Math.ceil((left + span * (x + 2) / width) * peaks.length / duration))
        let peak = 0
        for (let i = first; i < end; i++) peak = Math.max(peak, peaks[i])
        const size = Math.max(1, (height - 4) * peak / 255)
        ctx.fillStyle = x < cursor ? ink : '#a6b9cd'
        ctx.fillRect(x, (height - size) / 2, 1.55, size)
      }
      for (const chapter of chapters) {
        const x = xAt(chapter.start_time)
        if (chapter.liked) {
          ctx.fillStyle = '#ff0000'
          ctx.fillRect(x, height - 2, xAt(chapter.end_time) - x, 2)
        }
        if (x > 0 && x < width) {
          ctx.fillStyle = '#ffffff94'
          ctx.fillRect(x, 0, 1, height)
        }
      }
      if (bounds && status.region.active) {
        ctx.fillStyle = '#070f1ec7'
        ctx.fillRect(0, 0, clamp(xAt(bounds[0]), width), height)
        ctx.fillRect(clamp(xAt(bounds[1]), width), 0, width, height)
      }
      if (cursor >= 0 && cursor <= width) {
        ctx.fillStyle = '#fff'
        ctx.fillRect(clamp(cursor - 1, width - 2), 0, 2, height)
      }
      let value = shortTime(left) + ' – ' + shortTime(left + span)
      if (pointer.current !== null) {
        const seconds = effectiveSeekTarget(status, left + pointer.current * span, width, snap,
          { start: left, end: Math.min(duration, left + span) })
        if (seconds !== null) {
          const name = chapterAtTarget(status, seconds)
          value = formatSeekTime(seconds) + (name ? ' · ' + name : '')
          ctx.fillStyle = '#ffffffb5'
          ctx.fillRect(xAt(seconds), 0, 1, height)
        }
      }
      if (label.current && label.current.textContent !== value) label.current.textContent = value
    }
    draw(performance.now())
    return () => cancelAnimationFrame(frame)
  }, [data, ready, duration, span, view, track, status, snap])

  function notePointer(e: ReactPointer<HTMLButtonElement>) {
    const rect = e.currentTarget.getBoundingClientRect()
    if (rect.width > 0) pointer.current = clamp((e.clientX - rect.left) / rect.width, 1)
  }
  const enter = (e: ReactPointer<HTMLButtonElement>) => {
    if (!available || e.pointerType === 'touch') return false
    setOver(true)
    setPrecision(e.shiftKey)
    notePointer(e)
    if (e.shiftKey) return false
    if (suppressed) return true
    closePrecision()
    return true
  }
  function move(e: ReactPointer<HTMLButtonElement>) {
    const d = drag.current
    if (d && d.id === e.pointerId) {
      const dx = e.clientX - d.x
      if (Math.abs(dx) > 3) d.moved = swallowClick.current = true
      if (d.moved) {
        const width = e.currentTarget.getBoundingClientRect().width
        if (width) setView({ zoom: view.zoom, pan: clamp(d.from - dx * span / width, duration - span) })
      }
      notePointer(e)
      return true
    }
    return enter(e)
  }
  function down(e: ReactPointer<HTMLButtonElement>) {
    swallowClick.current = false
    if (!ready || e.button !== 0 || pending || !e.isPrimary) return
    drag.current = { id: e.pointerId, x: e.clientX, from: origin.current, moved: false }
    e.currentTarget.setPointerCapture?.(e.pointerId)
  }
  function seekAt(clientX: number) {
    const rect = track.current?.getBoundingClientRect()
    if (!rect?.width || !Number.isFinite(clientX)) return null
    const left = origin.current
    return effectiveSeekTarget(status, left + clamp((clientX - rect.left) / rect.width, 1) * span,
      rect.width, snap, { start: left, end: Math.min(duration, left + span) })
  }
  function leave() {
    setOver(false)
    setSuppressed(false)
    setPrecision(false)
    pointer.current = null
    drag.current = null
    if (!pinned) setView({ zoom: 1, pan: null })
  }
  const toolbar = showing && <span className="wave-tools" role="group" aria-label="Waveform controls">
    {ready ? <>
      <span ref={label} className="wave-clock" />
      <button type="button" aria-label="Zoom waveform out" disabled={view.zoom === 1} onClick={() => zoomBy(.5)}>−</button>
      <button type="button" title="Show whole track" onClick={() => setView({ zoom: 1, pan: null })}>{view.zoom}×</button>
      <button type="button" aria-label="Zoom waveform in" disabled={view.zoom === 64} onClick={() => zoomBy(2)}>+</button>
      {view.zoom > 1 && <button type="button" aria-pressed={view.pan === null}
        onClick={() => setView({ zoom: view.zoom, pan: null })}>Follow</button>}
    </> : failed
      ? <button type="button" onClick={() => { setPrepare(false); setRetry(v => v + 1) }}>Peaks unavailable · Retry</button>
      : data?.wave === 'offer' && !prepare
        ? <button type="button" onClick={() => setPrepare(true)}>Cache audio for waveform</button>
        : <span role="status">{data?.cache === 'saving' || prepare ? 'Caching audio…' : 'Reading audio…'}</span>}
    <button type="button" aria-label={pinned ? 'Unpin waveform' : 'Pin waveform'} aria-pressed={pinned}
      title="Pin waveform · W" onClick={() => pinned ? close() : setPinned(true)}>W</button>
  </span>
  return {
    available, rail, pinned, zone, showing, ready, enter, move, down, seekAt, toolbar,
    leave: () => {
      if (!zone) { leave(); return }
      setOver(false)
      setPrecision(false)
      pointer.current = null
    },
    end: () => { drag.current = null },
    pointerOut: () => { pointer.current = null },
    didDrag: () => { const moved = swallowClick.current; swallowClick.current = false; return moved },
    classic: () => { setPrecision(true) },
    drawing: ready && <canvas ref={canvas} className="inline-wave" aria-hidden="true" />,
  }
}
