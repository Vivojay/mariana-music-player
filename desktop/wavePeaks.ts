// One to five pages, no imports. Single reads start at 32 bytes. Batched columns require 16 each.
type Kernel = (start: number, end: number) => number
type Columns = (left: number, span: number, duration: number, width: number, samples: number) => void
type BatchReader = (...args: Parameters<Columns>) => Uint8Array | undefined
type Reader = {max: Kernel, columns?: BatchReader, bytes?: Uint8Array}
let moduleCache: WebAssembly.Module | undefined
let blockedCompiler: typeof WebAssembly.Module | undefined
let backend: 'javascript' | 'wasm' | 'wasm-simd' = 'javascript'

// Diagnostics for the benchmark. A compiled module is shared by eligible readers.
export function waveBackend() {
  return backend
}

function encodeKernel(body: number[]) {
  // A second export fills complete two-pixel columns in one call, using spare
  // bytes after the peaks. Keep JS operation order and f64 precision at edges.
  const get = (i: number) => [0x20, i]
  const left = get(0), span = get(1), duration = get(2), width = get(3), count = get(4), x = get(5)
  const next = [...x, 0x41, 2, 0x6a]
  const asDouble = 0xb8 // f64.convert_i32_u
  const edge = (column: number[], rounding: number) => [
    ...left, ...span, ...column, asDouble, 0xa2, ...width, asDouble, 0xa3, 0xa0,
    ...count, asDouble, 0xa2, ...duration, 0xa3, rounding, 0xab, // i32.trunc_f64_u
  ]
  const columns = [
    1, 3, 127, // x, first, end
    0x03, 0x40,
      ...edge(x, 0x9c), 0x21, 6, // floor
      ...edge(next, 0x9b), 0x21, 7, // ceil
      // Guard rounding at the track end, and never run SIMD on a short range.
      ...get(7), ...count, 0x4b, 0x04, 0x40, ...count, 0x21, 7, 0x0b,
      ...get(6), 0x41, 16, 0x6a, ...get(7), 0x4b, 0x04, 0x40, 0x00, 0x0b,
      ...count, ...x, 0x41, 1, 0x76, 0x6a, // destination = count + (x >> 1)
      ...get(6), ...get(7), 0x10, 0, 0x3a, 0, 0, // store8(max(first, end))
      ...next, 0x21, 5, ...next, ...width, 0x4d, 0x0d, 0, // while x + 2 <= width
    0x0b, 0x0b,
  ]
  const sized = (data: number[]) => data.length < 128
    ? [data.length, ...data] : [128 | (data.length & 127), data.length >>> 7, ...data]
  return new Uint8Array([
    0,97,115,109,1,0,0,0,
    1,...sized([2,96,2,127,127,1,127, 96,5,124,124,124,127,127,0]),
    3,3,2,0,1, 5,4,1,1,1,5,
    7,...sized([3,3,109,97,120,0,0,3,109,101,109,2,0,7,99,111,108,117,109,110,115,0,1]),
    10,...sized([2, ...sized(body), ...sized(columns)]),
  ])
}

function compileKernel() {
  // Fold 16 unsigned byte lanes at a time. Finish with [end-16,end), overlapping
  // the previous vector when necessary. Max is idempotent and no padding is read.
  const get = (local: number) => [0x20, local]
  const set = (local: number) => [0x21, local]
  const load = [0xfd, 0x00, 0, 0] // v128.load with alignment 1
  const max = [0xfd, 0x79]        // i8x16.max_u
  const lanes = 2
  const vector = encodeKernel([
    1,1,0x7b, // one v128 local
    ...get(1),0x41,16,0x6b,...set(1), // limit = end - 16
    0x03,0x40, // do
      ...get(lanes),...get(0),...load,...max,...set(lanes),
      ...get(0),0x41,16,0x6a,...set(0), // start += 16
      ...get(0),...get(1),0x49,0x0d,0, // while start < limit
    0x0b,
    ...get(lanes),...get(1),...load,...max,...set(lanes),
    // Horizontal reduction. Each shuffle aligns the upper half with the lower.
    ...[8,4,2,1].flatMap(step => [
      ...get(lanes),...get(lanes),...get(lanes),
      0xfd,0x0d,...Array.from({length:16}, (_, i) => i ^ step),
      ...max,...set(lanes),
    ]),
    ...get(lanes),0xfd,0x16,0,0x0b, // i8x16.extract_lane_u 0
  ])
  if (WebAssembly.validate(vector)) {
    const compiled = new WebAssembly.Module(vector)
    backend = 'wasm-simd'
    return compiled
  }
  const compiled = new WebAssembly.Module(encodeKernel([
    1,2,127,                         // two i32 locals, maximum and current
    2,64,3,64,                       // block, loop
    32,0,32,1,79,13,1,              // break if start >= end
    32,0,45,0,0,34,3,32,2,75,       // current = load8_u(start), current > maximum
    4,64,32,3,33,2,11,              // if so, update maximum
    32,0,65,1,106,33,0,12,0,11,11, // ++start, repeat
    32,2,11,
  ]))
  backend = 'wasm'
  return compiled
}

function makeKernel(peaks: readonly number[]): Reader | undefined {
  if (peaks.length < 512 || peaks.length > 262144) return
  // Reject immediately on hosts without a runtime. Validate dense inputs by
  // index so a cold reader does not create an iterator over up to 256 KiB.
  if (typeof WebAssembly === 'undefined' || !WebAssembly?.Module || WebAssembly.Module === blockedCompiler) return
  for (let i = 0; i < peaks.length; i++) {
    const n = peaks[i]
    if (!Number.isInteger(n) || n < 0 || n > 255) return
  }
  if (!moduleCache) {
    try {
      moduleCache = compileKernel()
    } catch {
      // An unsupported or policy-blocked compiler should not scan every
      // subsequent track. A different compiler may still be tried.
      blockedCompiler = WebAssembly.Module
      return
    }
  }
  try {
    const { max, mem, columns } = new WebAssembly.Instance(moduleCache).exports
    const memory = mem as WebAssembly.Memory
    // Reserve one output byte per 16 input samples, including at exact page boundaries.
    const pages = Math.ceil((peaks.length + Math.floor(peaks.length / 16)) / 65536)
    if (pages > 1) memory.grow(pages - 1)
    const bytes = new Uint8Array(memory.buffer)
    bytes.set(peaks)
    // Simultaneous views share a reader for the same immutable peak array.
    // The WASM output area is disjoint from max() input, so the last complete
    // batch can be copied into another canvas without traversing the peaks again.
    let valid = false, lastLeft = 0, lastSpan = 0, lastDuration = 0, lastWidth = 0
    // Save one secondary view only after detecting an A/B/A pattern. Linear
    // pans do not allocate or copy another frame. Never cache a partial write.
    let priorLeft = -1, priorSpan = -1, priorDuration = -1, priorWidth = -1
    let secondary: Uint8Array | undefined
    const render: BatchReader = (left, span, duration, width, samples) => {
      if (valid && left === lastLeft && span === lastSpan && duration === lastDuration && width === lastWidth) return
      const revisit = valid && left === priorLeft && span === priorSpan && duration === priorDuration && width === priorWidth
      if (revisit && secondary) return secondary
      secondary = revisit ? bytes.slice(samples, samples + Math.floor(lastWidth / 2)) : undefined
      priorLeft = valid ? lastLeft : -1
      priorSpan = lastSpan
      priorDuration = lastDuration
      priorWidth = lastWidth
      valid = false
      const batch = columns as Columns
      batch(left, span, duration, width, samples)
      lastLeft = left
      lastSpan = span
      lastDuration = duration
      lastWidth = width
      valid = true
    }
    return {max: max as Kernel, columns: render, bytes}
  } catch {
    return undefined
  }
}

const maps = new WeakMap<readonly number[], ReturnType<typeof createReader>>()
function createReader(peaks: readonly number[], accelerated: boolean) {
  const fallback = (start:number,end:number) => {
    let value = 0
    for (let i=start;i<end;i++) value=Math.max(value,peaks[i])
    return value
  }
  let kernel: Reader | undefined
  function prime() {
    kernel ??= (accelerated && makeKernel(peaks)) || {max: fallback}
    return kernel
  }
  const read: Kernel = (a,b) => {
    if (b-a<32 || a<0 || b>peaks.length || !Number.isInteger(a) || !Number.isInteger(b)) return fallback(a,b)
    // Large viewports typically have no wide ranges. Allocate only on first use.
    return prime().max(a,b)
  }
  return {read: accelerated ? read : fallback, prime}
}

function readerFor(peaks: readonly number[], accelerated: boolean) {
  if (!accelerated) return createReader(peaks, false)
  let reader = maps.get(peaks)
  if (!reader) {
    reader = createReader(peaks, true)
    maps.set(peaks, reader)
  }
  return reader
}

export function peakReader(peaks: readonly number[], accelerated = true): Kernel {
  return readerFor(peaks, accelerated).read
}

// Most frames only move the cursor. Reuse the same columns until the viewport changes.
export function waveColumns(peaks: readonly number[], accelerated = true, batch = true) {
  const {read, prime}=readerFor(peaks, accelerated)
  let previous: number[] = [], lastLeft=-1, lastSpan=-1, lastWidth=-1, lastDuration=-1
  return (left:number, span:number, width:number, duration:number) => {
    if (left===lastLeft && span===lastSpan && width===lastWidth && duration===lastDuration) return previous
    if (previous.length!==Math.ceil(width/2)) previous=new Array(Math.ceil(width/2))
    let x=0
    const n=peaks.length, pairs=Math.floor(width/2)
    const samplesPerColumn=2*span*n/width/duration
    if (accelerated && batch && samplesPerColumn>=16 && pairs>=8 && Number.isInteger(width) && n+pairs<=327680
        && left>=0 && span>0 && left+span<=duration && Number.isFinite(duration*n)
        && Number.isFinite(span*width)) {
      const {columns,bytes}=prime()
      if (columns && bytes && n+pairs<=bytes.length) {
        try {
          const cached=columns(left,span,duration,width,n)
          if (cached) {
            for (let i=0;i<pairs;i++) previous[i]=cached[i]
          } else {
            for (let i=0;i<pairs;i++) previous[i]=bytes[n+i]
          }
          x=pairs*2
        } catch {
          // A rounding edge or a blocked module still paints via the ordinary reader.
        }
      }
    }
    let lastSample = -1
    for(;x<width;x+=2) {
      const first=Math.floor((left+span*x/width)*peaks.length/duration)
      const end=Math.min(peaks.length,Math.ceil((left+span*(x+2)/width)*peaks.length/duration))
      if (accelerated && batch && samplesPerColumn<16) {
        // A very tight zoom can paint a single sample into many adjacent columns.
        if (first >= 0 && end === first + 1) {
          previous[x/2] = first === lastSample ? previous[x/2-1] : Math.max(0, peaks[first])
          lastSample = first
          continue
        }
        lastSample = -1
        // Zoomed-in columns never use the kernel. Avoid dispatch and range validation.
        let value=0
        for (let i=first;i<end;i++) value=Math.max(value,peaks[i])
        previous[x/2]=value
      } else {
        previous[x/2]=read(first,end)
      }
    }
    lastLeft=left;lastSpan=span;lastWidth=width;lastDuration=duration
    return previous
  }
}
