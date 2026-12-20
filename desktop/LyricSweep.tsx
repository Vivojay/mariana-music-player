import { useEffect, useRef } from 'react'

import { progress, voiceSlots, type Highlight, type Token } from './lyricTiming'

export function LyricSweep({ lanes, mode, position, playing, rate, voices = [] }: {
  voices?: number[]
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
  const slots = voiceSlots(voices, lanes.length)
  return <span ref={root} className="lyric-sweep">{lanes.map((lane, i) =>
    <span key={slots[i] ?? i} data-lyric-voice={slots[i]} className="lyric-lane" dir="auto">{lane.map((word, j) =>
      <span key={j} data-token="">{word.text}</span>)}</span>)}</span>
}
