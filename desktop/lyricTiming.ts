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

export function voiceSlots(value: unknown, count: number): number[] {
  if (count < 1 || count > 4) return []
  if (Array.isArray(value) && value.length === count && new Set(value).size === count &&
      value.every(v => Number.isInteger(v) && v >= 0 && v < 16)) return value
  return count > 1 ? Array.from({ length: count }, (_, i) => i) : []
}
