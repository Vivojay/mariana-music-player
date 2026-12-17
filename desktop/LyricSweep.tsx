import { useEffect, useRef } from 'react'

export type Highlight = 'line' | 'word' | 'sweep'
export type Token = { text: string; start_ms: number; end_ms: number }
export function lanesFor(value: unknown): Token[][] {
  if (!Array.isArray(value) || value.length > 4) return []
  for (const lane of value) {
    if (!Array.isArray(lane) || !lane.length || lane.length > 128) return []
    let previous = 0
    for (const word of lane) {
      if (!word || typeof word.text !== 'string' || word.text.length > 256 ||
          !Number.isSafeInteger(word.start_ms) || !Number.isSafeInteger(word.end_ms) ||
          word.start_ms < previous || word.start_ms >= word.end_ms || word.end_ms > 86400000) return []
      previous = word.end_ms
    }
  }
  return value
}

export function progress(ms: number, word: Token, mode: Highlight) {
  if (mode === 'line' || ms >= word.end_ms) return 100
  if (ms < word.start_ms) return 0
  if (mode === 'word') return 100
  return (ms - word.start_ms) * 100 / (word.end_ms - word.start_ms)
}

export function LyricSweep({ lanes, mode, position, playing, rate }: {
  lanes: Token[][]; mode: Highlight; position: number; playing: boolean; rate: number
}) {
  const root = useRef<HTMLSpanElement>(null)
  useEffect(() => {
    if (!root.current) return
    const spans = root.current.querySelectorAll<HTMLElement>('[data-token]')
    const words = lanes.flat()
    const start = performance.now()
    let id = 0
    function draw() {
      const elapsed = playing ? Math.max(0, performance.now() - start) : 0
      const ms = position + Math.min(elapsed, 350) * rate
      spans.forEach((span, i) => {
        const word = words[i]
        if (!word) return
        const value = progress(ms, word, mode)
        const pct = value.toFixed(2) + '%'
        if (span.style.getPropertyValue('--lyric-fill') !== pct) span.style.setProperty('--lyric-fill', pct)
        span.classList.toggle('is-current', mode !== 'line' && ms >= word.start_ms && ms < word.end_ms)
      })
      // The backend samples at 100 ms. Freeze on a stalled clock until the next real position.
      if (playing && mode !== 'line' && elapsed < 350) id = window.requestAnimationFrame(draw)
    }
    draw()
    return () => window.cancelAnimationFrame(id)
  }, [lanes, mode, position, playing, rate])
  return <span ref={root} className="lyric-sweep">{lanes.map((lane, i) =>
    <span key={i} className="lyric-lane" dir="auto">{lane.map((word, j) =>
      <span key={j} data-token="">{word.text}</span>)}</span>)}</span>
}
