// Node 24. Time the first call and warmed calls in a fresh process per fixture.
// Example command from the source root: node tools/benchmark_wave_tail.mjs . 8191
import assert from 'node:assert/strict'
import {resolve} from 'node:path'
import {performance} from 'node:perf_hooks'
import {pathToFileURL} from 'node:url'

const [root = '.', extra = '8191'] = process.argv.slice(2)
const tail = Number(extra)
assert.ok(Number.isInteger(tail) && tail >= 0 && tail <= 8192)
await import(pathToFileURL(resolve(root, 'web/player/dj-engine.js')))
const {waveformPeaks, waveformBackend} = globalThis.MarianaDJEngine
const length = 131072 * 6 + tail
const channels = [.098, .157].map(step => Float32Array.from({length}, (_, i) => Math.sin(i * step) * .85))
const buffer = {length, sampleRate:48000, numberOfChannels:2, getChannelData:i => channels[i]}
const start = performance.now()
const initial = await waveformPeaks(buffer)
const firstMs = performance.now() - start
const reference = await waveformPeaks(buffer, () => true, false)
assert.deepEqual(initial, reference)
const times = []
for (let i = 0; i < 35; i++) {
  const before = performance.now()
  const actual = await waveformPeaks(buffer)
  times.push(performance.now() - before)
  assert.deepEqual(actual, reference)
}
times.sort((a,b) => a-b)
console.log(JSON.stringify({
  node:process.version, platform:process.platform, length, tail, backend:waveformBackend(),
  firstMs, trials:times.length, medianMs:times[17], p95Ms:times[33],
}))
