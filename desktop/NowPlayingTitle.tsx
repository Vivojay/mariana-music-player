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
