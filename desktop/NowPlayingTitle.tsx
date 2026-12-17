import { useLayoutEffect, useRef, useState } from 'react'
import type { ArtworkStatus, MarianaDesktopApi } from './shared'

const END_HOLD_MS = 4500
const PIXELS_PER_SECOND = 32

export function NowPlayingTitle({ title, animate }: { title: string; animate: boolean }) {
  const viewport = useRef<HTMLSpanElement>(null)
  const text = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    const frame = viewport.current
    const label = text.current
    if (!animate || !frame || !label) return

    const motion = window.matchMedia('(prefers-reduced-motion: reduce)')
    let animation: Animation | undefined
    let overflow = 0
    const measure = () => {
      const width = frame.getBoundingClientRect().width
      const distance = !motion.matches && width > 0
        ? Math.max(0, label.getBoundingClientRect().width - width) : 0
      if (distance === overflow) return
      overflow = distance
      animation?.cancel()
      if (distance === 0) return

      const trip = distance / PIXELS_PER_SECOND * 1000
      const cycle = 2 * trip + END_HOLD_MS
      const start = 'translateX(0px)'
      const end = `translateX(-${distance}px)`
      const easing = 'cubic-bezier(.18,.04,.82,.96)'
      animation = label.animate([
        { transform: start, offset: 0, easing },
        { transform: end, offset: trip / cycle },
        { transform: end, offset: (trip + END_HOLD_MS) / cycle, easing },
        { transform: start, offset: 1 },
      ], { duration: cycle, iterations: Infinity })
    }
    const observer = new ResizeObserver(measure)
    observer.observe(frame)
    observer.observe(label)
    motion.addEventListener('change', measure)
    measure()
    return () => {
      observer.disconnect()
      motion.removeEventListener('change', measure)
      animation?.cancel()
    }
  }, [title, animate])

  return <span ref={viewport} className="now-playing-title">
    <strong ref={text} className="playback-title now-playing-title-text">{title}</strong>
  </span>
}

type LoadArtwork = MarianaDesktopApi['backend']['artworkData']

const saveNotes: Record<string, string> = {
  embedded: 'Front cover embedded in the audio file.',
  cached: 'Cover saved in Mariana’s cache. The source file is unchanged.',
  readonly: 'Cover cached. This file is read-only.',
  changed: 'The source file changed. No tags were written.',
  locked: 'Cover cached. Mariana will retry embedding when this track is released.',
  unavailable: 'No reliable front cover was found.',
}

export function coverMessage(art: ArtworkStatus) {
  if (art.save_result === 'unavailable') return art.unavailable_reason || saveNotes.unavailable
  return art.save_result ? saveNotes[art.save_result] : ''
}

export function CurrentCover({ artwork, load, mediaId, local, blocked }: {
  artwork: ArtworkStatus | null; load: LoadArtwork; mediaId: string; local: boolean; blocked: boolean
}) {
  const [pending, setPending] = useState(false)
  const [problem, setProblem] = useState('')
  const loading = pending || artwork?.state === 'loading'
  async function download() {
    if (loading || blocked || artwork?.available) return
    setPending(true)
    setProblem('')
    try {
      const result = await window.mariana.backend.artworkDownload(mediaId)
      if (!result.ok) setProblem(result.error || 'Cover lookup could not start.')
    } catch {
      setProblem('Restart the desktop player to connect cover lookup.')
    } finally {
      setPending(false)
    }
  }
  if (artwork?.available) {
    return <button type="button" className="art-opener" aria-label="Open artwork"
      title={coverMessage(artwork) || 'Open artwork'}
      onClick={() => window.dispatchEvent(new Event('mariana:open-art'))}>
      <NowPlayingArtwork artwork={artwork} load={load} />
    </button>
  }
  const action = local ? 'Download and embed front cover' : 'Download and cache front cover'
  const message = loading ? 'Looking for artwork…' : blocked ? 'Artwork unavailable for blocked media'
    : [problem || (artwork && coverMessage(artwork)), action].filter(Boolean).join(' · ')
  return <button type="button" className="art-opener missing-cover" aria-label={message}
    aria-busy={loading} disabled={loading || blocked} title={message} onClick={() => void download()}>
    <span className="now-playing-cover" aria-hidden="true">
      <svg width="28" height="28" viewBox="0 0 32 32" fill="none" stroke="currentColor" strokeLinecap="round">
        <circle cx="16" cy="16" r="13.6" strokeWidth="1.9" strokeDasharray=".2 3.35" />
        <path d={loading ? 'M11 16h.1M16 16h.1M21 16h.1' : 'M16 8.7v10m-4.4-4.1 4.4 4.5 4.4-4.5M10.5 22.7h11'}
          strokeWidth="2.1" strokeLinejoin="round" />
      </svg>
    </span>
  </button>
}


export function NowPlayingArtwork({ artwork, load }: { artwork: ArtworkStatus | null; load: LoadArtwork }) {
  const key = artwork?.available ? artwork.cache_key : null
  const [loaded, setLoaded] = useState<{ key: string; url: string } | null>(null)
  useLayoutEffect(() => {
    if (!key) return
    let active = true
    void load(key).then(result => {
      if (active && result.ok && result.dataUrl) setLoaded({ key, url: result.dataUrl })
    }).catch(() => {})
    return () => { active = false }
  }, [key, load])
  const url = loaded && key === loaded.key ? loaded.url : null
  const description = url ? 'Current track artwork' : artwork?.state === 'loading' ? 'Loading cover art' : 'No cover art available'
  return <span className="now-playing-cover" role="img" aria-label={description} title={description}>
    {url ? <img src={url} alt="" onError={() => setLoaded(null)} /> : (
      <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.5">
        <path d="M10 18V6l9-2v12M10 9l9-2" strokeLinecap="round" strokeLinejoin="round" />
        <ellipse cx="7" cy="18" rx="3" ry="2" /><ellipse cx="16" cy="16" rx="3" ry="2" />
      </svg>
    )}
  </span>
}
