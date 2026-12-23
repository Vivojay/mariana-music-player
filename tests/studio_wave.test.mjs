import test from 'node:test'
import assert from 'node:assert/strict'
import {peakReader, waveColumns} from '../desktop/wavePeaks.ts'
import {wavePainter} from '../desktop/wavePaint.ts'

test('byte peaks match JS for every window, with no repeated WASM calls on a fixed viewport',()=>{
  const peaks=Array.from({length:8192},(_,i)=>((i**2+19*i+53)%256))
  const fallback=peakReader(peaks,false)
  const fast=peakReader(peaks)
  for(const step of [1,3,31,32,45,63,64,65,128,1000,8192]){
    for(let i=0;i<peaks.length;i+=11){
      const end=Math.min(peaks.length,i+step)
      assert.equal(fast(i,end),fallback(i,end))
    }
  }
  const read=waveColumns(peaks)
  const first=read(0,10,319,10)
  assert.equal(first.length,160)
  assert.equal(first,read(0,10,319,10))
  assert.equal(read(2,4,320,10)[0],fallback(Math.floor(8192*.2),Math.ceil((2+4*2/320)*8192/10)))
  assert.equal(peakReader([.1,.9])(0,2),.9)
})

test('wave readers allocate on demand, isolate their peaks and survive missing WebAssembly',()=>{
  const original=globalThis.WebAssembly
  let instances=0
  const a=peakReader(Array(8192).fill(42))
  const b=peakReader(Array(8192).fill(80))
  try{
    globalThis.WebAssembly={validate:original.validate,Module:original.Module,Instance:class extends original.Instance{
      constructor(...args){super(...args);instances++}
    }}
    assert.equal(a(0,31),42)
    assert.equal(instances,0)
    assert.equal(a(0,32),42)
    assert.equal(instances,1)
    assert.equal(a(0,512),42)
    assert.equal(b(0,512),80)
    assert.equal(a(0,512),42)
    assert.equal(instances,2)
    globalThis.WebAssembly=undefined
    assert.equal(peakReader(Array(8192).fill(23))(0,512),23)
  }finally{globalThis.WebAssembly=original}
})

test('SIMD respects every lane, unaligned boundaries and the last byte of memory', async () => {
  const {peakReader, waveBackend} = await import('../desktop/wavePeaks.ts?edge')
  const peaks = Array(65536).fill(0)
  for (let lane = 0; lane < 16; lane++) {
    const start = 512 * lane + 3
    peaks[start - 1] = 255
    peaks[start + 64 + lane] = 255
    peaks[start + 32 + lane] = 128 + lane
  }
  peaks[65535] = 251
  const fast = peakReader(peaks)
  for (let lane = 0; lane < 16; lane++) {
    const start = 512 * lane + 3
    assert.equal(fast(start, start + 64 + lane), 128 + lane)
    assert.equal(fast(start, start + 65 + lane), 255)
  }
  assert.equal(fast(65536 - 65, 65536), 251)
  assert.equal(fast(65536 - 65, 65535), 0)
  assert.equal(fast(0, 65536), 255)
  // A v128.const expression probes SIMD support without relying on a user agent.
  const supportsSimd = WebAssembly.validate(new Uint8Array([
    0,97,115,109,1,0,0,0,1,4,1,96,0,0,3,2,1,0,10,23,1,21,
    0,253,12,...Array(16).fill(0),26,11,
  ]))
  assert.equal(waveBackend(), supportsSimd ? 'wasm-simd' : 'wasm')
})

test('scalar WASM and blocked compilation preserve the same range semantics', async () => {
  const original = globalThis.WebAssembly
  const scalar = await import('../desktop/wavePeaks.ts?scalar')
  const blocked = await import('../desktop/wavePeaks.ts?blocked')
  const peaks = Array.from({length: 4096}, (_, i) => (i * 97 + i * i) % 256)
  const baseline = peakReader(peaks, false)
  try {
    globalThis.WebAssembly = {Module: original.Module, Instance: original.Instance, validate: () => false}
    const reader = scalar.peakReader(peaks)
    for (let start = 0; start < peaks.length - 201; start += 13) {
      assert.equal(reader(start, start + 201), baseline(start, start + 201))
    }
    assert.equal(scalar.waveBackend(), 'wasm')
    globalThis.WebAssembly = undefined
    assert.equal(blocked.peakReader(peaks)(0, 4096), baseline(0, 4096))
    assert.equal(blocked.waveBackend(), 'javascript')
  } finally {
    globalThis.WebAssembly = original
  }
})

test('non-byte values, sparse input and malformed ranges never get silently quantized', () => {
  for (const peak of [987, 232.5, NaN, Infinity]) {
    const peaks = Array(512).fill(0)
    peaks[511] = peak
    assert.equal(peakReader(peaks)(0, 512), peakReader(peaks, false)(0, 512))
  }
  const peaks = Array(512).fill(13)
  delete peaks[70]
  assert.ok(Number.isNaN(peakReader(peaks)(0, 512)))
  const dense = Array(512).fill(13)
  assert.ok(Number.isNaN(peakReader(dense)(0.5, 512)))
})

test('scrolling, zooming and resizing match JS across the SIMD threshold', () => {
  const peaks = Array.from({length:8192}, (_, i) => ((i * 331) ^ (i >> 5)) & 255)
  const baseline = waveColumns(peaks, false)
  const automatic = waveColumns(peaks)
  for (const width of [185, 255, 256, 257, 512, 1131]) {
    for (const span of [180, 90, 24]) {
      for (const left of [0, (180-span)/3, 180-span]) {
        const actual = automatic(left, span, width, 180)
        assert.deepEqual(actual, baseline(left, span, width, 180))
        assert.strictEqual(actual, automatic(left, span, width, 180))
      }
    }
  }
})

test('one WASM batch per viewport, shared peak storage and odd trailing column', async () => {
  const original=globalThis.WebAssembly
  const reader=await import('../desktop/wavePeaks.ts?batch')
  const peaks=Array.from({length:8192},(_,i)=>((i*31)^(i>>3))&255)
  const baseline=reader.waveColumns(peaks,false)
  const draw=reader.waveColumns(peaks)
  let batches=0, calls=0, instances=0
  try {
    globalThis.WebAssembly={validate:original.validate,Module:original.Module,Instance:class {
      constructor(...args) {
        const {columns,max,mem}=new original.Instance(...args).exports
        instances++
        this.exports={mem,columns(...params){batches++;return columns(...params)},
          max(...params){calls++;return max(...params)}}
      }
    }}
    for (const width of [360,511,512,255,176]) {
      for(const left of [0,.001,45.4,90]) {
        const first=draw(left,90,width,180)
        assert.deepEqual(first,baseline(left,90,width,180))
        assert.equal(first,draw(left,90,width,180))
      }
    }
    assert.equal(instances,1)
    assert.equal(batches,20)
    assert.ok(calls<=4)
    assert.equal(reader.peakReader(peaks)(0,8192),255)
    assert.equal(instances,1)
    draw(0,90,513,180)
    assert.equal(batches,20)
  } finally {globalThis.WebAssembly=original}
})

test('WASM allocates bounded output space at the larger peak limits',async()=>{
  const original=globalThis.WebAssembly
  const pages=[]
  try {
    const wave=await import('../desktop/wavePeaks.ts?large-pages')
    globalThis.WebAssembly={
      validate:original.validate,Module:original.Module,
      Instance:class {
        constructor(...args) {
          const {columns,max,mem}=new original.Instance(...args).exports
          this.exports={mem,max,columns:(...p)=>{pages.push(mem.buffer.byteLength/65536);columns(...p)}}
        }
      }
    }
    for(const n of [65536,65537,131072,262144,262145]){
      const peaks=Array.from({length:n},(_,i)=>i%233)
      assert.deepEqual(wave.waveColumns(peaks)(0,1,1024,1),wave.waveColumns(peaks,false)(0,1,1024,1))
    }
    assert.deepEqual(pages,[2,2,3,5])
  } finally {globalThis.WebAssembly=original}
})

test('batched scalar and JavaScript fallback match near the last page and odd edges',async()=>{
  const original=globalThis.WebAssembly
  try {
    for (const mode of ['scalar','blocked','trap']) {
      const wave=await import('../desktop/wavePeaks.ts?mode='+mode)
      globalThis.WebAssembly=mode==='blocked'?undefined:{
        validate:()=>false,Module:original.Module,
        Instance:class {
          constructor(...args) {
            const {columns,max,mem}=new original.Instance(...args).exports
            this.exports={mem,max,columns:mode==='trap'?()=>{throw Error('unavailable')}:columns}
          }
        },
      }
      for (const n of [512,8192,65408,65409,65536,65537,262144,262145]) {
        const peaks=Array.from({length:n},(_,i)=>(i**3%191))
        peaks[n-1]=251
        const automatic=wave.waveColumns(peaks), reference=wave.waveColumns(peaks,false)
        for(const width of [16,31,255,256,257,513]) {
          assert.deepEqual(automatic(0,10,width,10),reference(0,10,width,10))
          assert.deepEqual(automatic(1.3,8.7,width,10),reference(1.3,8.7,width,10))
        }
      }
    }
  } finally {globalThis.WebAssembly=original}
})

// Track every layer touching each device-pixel column, including translucent
// fills and their exact geometry. No browser rasterizer is required.
function recordingCanvas() {
  let scale = 1, clip, box
  const layers = []
  return {
    canvas:{width:0,height:0}, layers, fills:0,
    setTransform(ratio){scale = ratio},
    save(){assert.ok(!clip)},
    beginPath(){box = undefined},
    rect(x,y,w,h){
      assert.equal(scale,1)
      assert.ok(Number.isInteger(x) && Number.isInteger(w))
      assert.equal(y,0)
      assert.equal(h,this.canvas.height)
      box = [x,x+w]
    },
    clip(){clip = box},
    restore(){clip = undefined},
    clearRect(x,y,w,h){
      assert.equal(scale,1)
      assert.equal(h,this.canvas.height)
      assert.deepEqual(clip ?? [0,this.canvas.width],[x,x+w])
      layers.length = this.canvas.width
      layers.fill('',x,x+w)
    },
    fillRect(x,y,w,h){
      this.fills++
      if (!(w>0 && h>0)) return
      const lo = Math.max(clip?.[0] ?? 0,Math.floor(x*scale))
      const hi = Math.min(clip?.[1] ?? this.canvas.width,Math.ceil((x+w)*scale))
      for (let col=lo; col<hi; col++) layers[col]+=[this.fillStyle,x,y,w,h,scale].join('/')+';'
    },
  }
}

test('partial waveform redraw matches a complete repaint across seeks, chapters, clipping, pan and scale changes',()=>{
  const peaks = Array.from({length:8192},(_,i)=>(i**2+i*13)&255)
  const compute = waveColumns(peaks)
  const chapters = [{start_time:0,end_time:21,liked:true},{start_time:21,end_time:65,liked:false},
    {start_time:65,end_time:120,liked:true}]
  const partial = recordingCanvas(), full = recordingCanvas()
  const make = ctx => wavePainter(ctx,90,'#cc0055',chapters,[15,77])
  const draw = make(partial)
  for(const [width,height,ratio] of [[301,39,1],[301,39,1.25],[201,26,1.5],[151,20,2],[118,29,.9],[375,51,1]]) {
    for(const left of [0,5.3,30]) {
      for(const [play,hover] of [[0,null],[.001,null],[2,15],[20.98,21],[21,21],[22,21],
          [22,null],[20.9,null],[64.7,76.2],[78,76.21],[79,null],[90,null],[120,null],[120,120],[0,null]]) {
        const args = [compute(left,90,width,120),width,height,ratio,left,play,hover]
        draw(...args)
        make(full)(...args)
        assert.deepEqual(partial.layers,full.layers)
      }
    }
  }
  assert.ok(partial.fills<full.fills*.6)
})

test('unchanged frames issue no paints, normal playback repaints a narrow strip and replacement peaks invalidate it',()=>{
  const ctx = recordingCanvas()
  const draw = wavePainter(ctx,180,'#66dbff',[],null)
  const levels = Array(600).fill(88)
  draw(levels,1200,40,1.25,0,0,null)
  assert.equal(ctx.fills,601)
  draw(levels,1200,40,1.25,0,0,null)
  assert.equal(ctx.fills,601)
  draw(levels,1200,40,1.25,0,.04,null)
  assert.ok(ctx.fills>601 && ctx.fills<610)
  const count = ctx.fills
  draw([...levels],1200,40,1.25,0,.04,null)
  assert.equal(ctx.fills-count,601)
})

test('without WebAssembly a narrow read never scans the full track',async()=>{
  const {peakReader}=await import('../desktop/wavePeaks.ts?no-runtime')
  const wasm=globalThis.WebAssembly
  let reads=0
  const peaks=new Proxy(Array(262144).fill(41),{get(target,key){
    if(typeof key==='string' && /^\d+$/.test(key))reads++
    return Reflect.get(target,key)
  }})
  try{
    globalThis.WebAssembly=undefined
    assert.equal(peakReader(peaks)(1000,1032),41)
    assert.equal(reads,32)
  }finally{globalThis.WebAssembly=wasm}
})

test('blocked compiler falls back once across tracks and a replacement runtime can accelerate',async()=>{
  const {peakReader,waveBackend}=await import('../desktop/wavePeaks.ts?denied')
  const original=globalThis.WebAssembly
  let attempts=0,reads=0
  try{
    globalThis.WebAssembly={validate:()=>true,Module:class{constructor(){attempts++;throw Error('denied')}}}
    assert.equal(peakReader(Array(4096).fill(5))(4,40),5)
    const peaks=new Proxy(Array(262144).fill(15),{get(target,key){
      if(typeof key==='string' && /^\d+$/.test(key))reads++
      return Reflect.get(target,key)
    }})
    assert.equal(peakReader(peaks)(11,43),15)
    assert.equal(attempts,1)
    assert.equal(reads,32)
  }finally{globalThis.WebAssembly=original}
  assert.equal(peakReader(Array(4096).fill(22))(11,43),22)
  assert.match(waveBackend(),/^wasm/)
})


test('deep zoom reads one sample once across repeated columns, including fallback values',()=>{
  for(const value of [17,-3,1.25,NaN]){
    const peaks=Array(2048).fill(value)
    let reads=0
    const source=new Proxy(peaks,{get(target,key){
      if(typeof key==='string'&&/^\d+$/.test(key))reads++
      return Reflect.get(target,key)
    }})
    const fast=waveColumns(source)
    const plain=waveColumns(peaks,false)
    assert.deepEqual(fast(0,0.5,800,2048),plain(0,0.5,800,2048))
    assert.equal(reads,1)
    assert.deepEqual(fast(0.25,3.5,801,2048),plain(0.25,3.5,801,2048))
  }
})

test('two wave views share only the last complete WASM batch and recover after a partial write',async()=>{
  const original=globalThis.WebAssembly
  const mod=await import('../desktop/wavePeaks.ts?sharedBatch')
  const peaks=Array.from({length:16384},(_,i)=>i%187)
  const plain=mod.waveColumns(peaks,false)
  let calls=0
  try{
    globalThis.WebAssembly={validate:original.validate,Module:original.Module,Instance:class {
      constructor(...args){
        const {columns,mem,max}=new original.Instance(...args).exports
        this.exports={mem,max,columns(...p){
          calls++
          if(calls===2){
            new Uint8Array(mem.buffer)[peaks.length]=255
            throw new Error('interrupted')
          }
          columns(...p)
        }}
      }
    }}
    const a=mod.waveColumns(peaks), b=mod.waveColumns(peaks)
    const p=[0,55,512,120], q=[20,55,512,120]
    const first=a(...p)
    assert.deepEqual(first,plain(...p))
    first[0]=-1
    assert.deepEqual(b(...p),plain(...p))
    assert.equal(calls,1)
    assert.deepEqual(b(...q),plain(...q))
    assert.equal(calls,2)
    assert.deepEqual(b(...p),plain(...p))
    assert.equal(calls,3)
    assert.deepEqual(mod.waveColumns([...peaks])(...p),plain(...p))
    assert.equal(calls,4)
  }finally{globalThis.WebAssembly=original}
})

test('alternating WASM views reuse two exact batches after warmup with independent output',async()=>{
  const original=globalThis.WebAssembly
  const mod=await import('../desktop/wavePeaks.ts?alternate')
  const peaks=Array.from({length:16384},(_,i)=>(i*13)%197)
  const plain=mod.waveColumns(peaks,false)
  let calls=0
  try{
    globalThis.WebAssembly={validate:original.validate,Module:original.Module,Instance:class {
      constructor(...args){
        const {columns,mem,max}=new original.Instance(...args).exports
        this.exports={mem,max,columns(...p){calls++;columns(...p)}}
      }
    }}
    const draw=mod.waveColumns(peaks)
    for(let i=0;i<16;i++){
      const view=i%2?[1,60,513,120]:[31,55,416,120]
      const values=draw(...view)
      assert.deepEqual(values,plain(...view))
      values[0]=-1
    }
    assert.equal(calls,3)
    assert.deepEqual(draw(0,55,416,120),plain(0,55,416,120))
    assert.equal(calls,4)
  }finally{globalThis.WebAssembly=original}
})

test('dense chapter markers only submit draws intersecting the dirty strip', () => {
  const chapters = Array.from({length:500}, (_,i) => ({start_time:i,end_time:i+1,liked:true}))
  chapters.push({start_time:0,end_time:499,liked:true})
  for (const ratio of [1, 1.25, 1.5, 2]) {
    const ctx=recordingCanvas(), full=recordingCanvas()
    const make=c=>wavePainter(c,500,'#0055aa',chapters,null)
    const paint=make(ctx), peaks=Array(600).fill(131)
    paint(peaks,1200,60,ratio,0,200,null)
    const before=ctx.fills
    paint(peaks,1200,60,ratio,0,200.1,null)
    make(full)(peaks,1200,60,ratio,0,200.1,null)
    assert.deepEqual(ctx.layers,full.layers)
    assert.ok(ctx.fills-before<25)
  }
})

test('large ordered chapter lists skip distant entries and preserve overlapping intervals', () => {
  let inspected=0
  const events=[]
  const items=Array.from({length:10000},(_,i)=>({
    get start_time(){inspected++;return i},
    end_time:i+2,liked:true,
  }))
  const ctx={canvas:{},fillRect(...r){if(this.fillStyle==='#ff0000')events.push(r)},
    setTransform(){},save(){},beginPath(){},rect(){},clip(){},clearRect(){},restore(){}}
  const draw=wavePainter(ctx,10,'blue',items,null)
  const samples=Array(100).fill(2)
  draw(samples,200,20,1.25,5000,5005,null)
  inspected=0
  events.length=0
  draw(samples,200,20,1.25,5000,5005.01,null)
  assert.ok(inspected < 12)
  assert.equal(events.length,3)
  const reversed=[...items,{start_time:5009,end_time:5001,liked:true}]
  events.length=0
  wavePainter(ctx,10,'blue',reversed,null)(samples,200,20,1,5000,5005,null)
  assert.ok(events.some(row=>row[2]<0))
})

test('signed SIMD preserves odd and even extrema, invalid samples and the padded tail',async()=>{
  await import('../web/player/dj-engine.js')
  const {waveformPeaks}=globalThis.MarianaDJEngine
  const length=131072+43
  for(const count of [1,2,4]){
    const channels=Array.from({length:count},(_,k)=>Float32Array.from({length},(_,i)=>
      [NaN,-0,0,-k-1,k+1,Infinity,-Infinity,0][(i*7+k)%8]))
    for(const channel of channels){
      channel.fill(-0,128,256)
      channel.fill(NaN,256,384)
      channel.fill(0,131072)
      channel[length-1]=-88
    }
    const input={length,numberOfChannels:count,getChannelData:i=>channels[i],sampleRate:48000}
    const scalar=await waveformPeaks(input,()=>true,false)
    const fast=await waveformPeaks(input)
    assert.deepEqual(fast,scalar)
    assert.equal(fast.points.at(-2),-88)
  }
})

test('native dirty updates reuse one scratch canvas and copy integral unscaled strips',()=>{
  const prior=globalThis.document
  try{
    const copies=[]
    let allocations=0
    const stub=()=>({canvas:{},fillRect(){},setTransform(){},clearRect(){}})
    const surface={...stub(),drawImage(...args){copies.push(args)}}
    const temp=stub()
    globalThis.document={createElement(name){
      assert.equal(name,'canvas')
      allocations++
      return {getContext:()=>temp}
    }}
    const draw=wavePainter(surface,60,'blue',[],null), amplitudes=Array(400).fill(120)
    for(const play of [1,1.02,1.05,56])draw(amplitudes,800,32,1.25,0,play,null)
    assert.equal(allocations,1)
    assert.equal(copies.length,2)
    for(const [source,x,y,w,h,...dest] of copies){
      assert.equal(source,temp.canvas)
      assert.ok(Number.isInteger(x)&&Number.isInteger(w)&&w>0&&w<30)
      assert.deepEqual([x,y,w,h],dest)
    }
  }finally{
    if(prior===undefined)delete globalThis.document
    else globalThis.document=prior
  }
})

test('a readback surface copies exact device pixels and recovers from a rejected read',()=>{
  const prior=globalThis.document
  try {
    const events=[]
    const draw=()=>({canvas:{},setTransform(){},fillRect(){},clearRect(){}})
    const temp={...draw(),getImageData(...rect){events.push(rect);return {rect}}}
    const surface={...draw(),
      getContextAttributes:()=>({alpha:true,colorSpace:'srgb',willReadFrequently:true}),
      clearRect(...rect){events.push(['clear',...rect])},
      drawImage(){events.push('unexpected composite')},
      putImageData(strip,x,y){events.push(['copy',...strip.rect,x,y])}}
    globalThis.document={createElement(){return {getContext:(name,settings)=>{
      assert.equal(settings.willReadFrequently,true)
      assert.equal(settings.colorSpace,'srgb')
      return temp
    }}}}
    const paint=wavePainter(surface,60,'blue',[],null), peaks=Array(400).fill(130)
    for(const play of [1,1.02])paint(peaks,800,32,1.25,0,play,null)
    assert.deepEqual(events,[['clear',0,0,1000,40],[12,0,9,40],['copy',12,0,9,40,12,0]])
    temp.getImageData=()=>{throw Error('readback unavailable')}
    for(const play of [1.03,1.04])paint(peaks,800,32,1.25,0,play,null)
    assert.deepEqual(events.slice(3),[['clear',0,0,1000,40],['clear',0,0,1000,40]])
  }finally{
    if(prior===undefined)delete globalThis.document
    else globalThis.document=prior
  }
})

test('offscreen indicators skip unchanged frames but crossing the viewport still recolours all bars',()=>{
  const ctx=recordingCanvas(), expected=recordingCanvas(), peaks=Array(160).fill(87)
  const draw=wavePainter(ctx,8,'blue',[],null)
  draw(peaks,320,90,1.25,0,10.01,44)
  const count=ctx.fills
  for(const [play,hover] of [[10.05,44.1],[21.4,null],[70.9,71]])draw(peaks,320,90,1.25,0,play,hover)
  assert.equal(ctx.fills,count)
  draw(peaks,320,90,1.25,0,-2,null)
  wavePainter(expected,8,'blue',[],null)(peaks,320,90,1.25,0,-2,null)
  assert.deepEqual(ctx.layers,expected.layers)
})
