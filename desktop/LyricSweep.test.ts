import { describe, expect, it } from 'vitest'
import { lanesFor, progress } from './LyricSweep'

describe('listening lyrics', () => {
  const word = { text: 'रात', start_ms: 300, end_ms: 700 }
  it('follows the current playback position even after a backward seek', () => {
    expect([200, 300, 500, 700, 400].map(at => progress(at, word, 'sweep'))).toEqual([0, 0, 50, 100, 25])
    expect(progress(300, word, 'word')).toBe(100)
    expect(progress(100, word, 'line')).toBe(100)
  })
  it('allows simultaneous voices but rejects overlapping tokens on the same lane', () => {
    expect(lanesFor([[word], [word]])).toHaveLength(2)
    expect(lanesFor([[word, word]])).toEqual([])
    expect(lanesFor([[{ ...word, start_ms: NaN }]])).toEqual([])
  })
})
