// Node 24. Exercise the same reader used by Electron. No network, audio device or profile.
import assert from 'node:assert/strict'
import {performance} from 'node:perf_hooks'
import {peakReader, waveColumns, waveBackend} from '../desktop/wavePeaks.ts'
import {wavePainter} from '../desktop/wavePaint.ts'
import '../web/player/dj-engine.js'

const cpuStart = process.cpuUsage()
const rssStart = process.memoryUsage().rss
const peaks = Array.from({length:8192}, (_,i)=>((i*1640531513)>>>24))
const plain = peakReader(peaks,false)
const automatic = peakReader(peaks)
const iterations=18000
function measure(fn, count = iterations) {
  const measurements=[]
  let checksum=0
  for(let trial=0;trial<7;trial++){
    const start=performance.now()
    let total=0
    for (let i=0;i<count;i++) total+=fn(i)
    if(trial>1)measurements.push(performance.now()-start)
    checksum=total
  }
  return {ms:Number(measurements.sort((a,b)=>a-b)[2].toFixed(3)),checksum}
}
const results=[]
for(const size of [8,31,32,64,256,1024]){
  const task=reader=>i=>{
    const start=(i*17)%(peaks.length-size)
    return reader(start,start+size)
  }
  const js=measure(task(plain)), selected=measure(task(automatic))
  assert.equal(js.checksum,selected.checksum)
  results.push({size,jsMs:js.ms,automaticMs:selected.ms,checksum:js.checksum})
}
// Use the desktop limit of 8,192 peaks. Pan a half-track viewport so every
// frame invalidates the cache. Compare full columns before timing the two paths.
const frames = 256
const viewports = []
for (const width of [180, 255, 360, 512, 513, 1200]) {
  const jsColumns = waveColumns(peaks, false)
  const individual = waveColumns(peaks, true, false)
  const selectedColumns = waveColumns(peaks)
  const draw = (columns, i) => columns(i * 90 / (frames - 1), 90, width, 180)
  for (let i = 0; i < frames; i++) {
    assert.deepEqual(draw(jsColumns, i), draw(individual, i))
    assert.deepEqual(draw(jsColumns, i), draw(selectedColumns, i))
  }
  const pan = columns => i => draw(columns, i)[i % Math.ceil(width / 2)]
  const js = measure(pan(jsColumns), frames)
  const ranges = measure(pan(individual), frames)
  const selected = measure(pan(selectedColumns), frames)
  assert.equal(js.checksum, ranges.checksum)
  assert.equal(js.checksum, selected.checksum)
  viewports.push({width, frames, jsMs:js.ms, individualMs:ranges.ms, automaticMs:selected.ms, checksum:js.checksum})
}
const alternate=reader=>measure(i=>reader(i%2*40,90,360,180)[i%180],4096)
const alternating={js:alternate(waveColumns(peaks,false)),automatic:alternate(waveColumns(peaks))}
assert.equal(alternating.js.checksum,alternating.automatic.checksum)
const compute=waveColumns(peaks)
const first=compute(0,180,1200,180)
assert.strictEqual(first,compute(0,180,1200,180))
// Wall time covers copying PCM, channel merging and cooperative timer yields.
// Keep one cold reading, then alternate the order for the warmed comparisons.
function distribution(samples, digits = 3) {
  samples.sort((a,b)=>a-b)
  const at = p => Number(samples[Math.ceil(samples.length*p)-1].toFixed(digits))
  return {median:at(.5),p95:at(.95)}
}
async function analyzeDeck(){
  const {waveformPeaks,waveformBackend} = globalThis.MarianaDJEngine
  const length=131072*6, sampleRate=48000
  const channels=[.098,.157].map(step=>Float32Array.from({length},(_,i)=>Math.sin(i*step)*.85))
  const buffer={length,sampleRate,numberOfChannels:2,getChannelData:i=>channels[i]}
  async function time(enabled){
    const start=performance.now()
    const result=await waveformPeaks(buffer,()=>true,enabled)
    return {result,ms:performance.now()-start}
  }
  const cold=await time(true)
  const baseline=await time(false)
  assert.deepEqual(cold.result,baseline.result)
  const trials=21, times=[[],[]]
  for(let i=0;i<trials;i++){
    for(const mode of i%2 ? [1,0] : [0,1]){
      const {result,ms}=await time(Boolean(mode))
      assert.deepEqual(result,baseline.result)
      times[mode].push(ms)
    }
  }
  return {backend:waveformBackend(),length,sampleRate,channels:2,trials,
    firstAutomaticMs:Number(cold.ms.toFixed(3)),jsMs:distribution(times[0]),automaticMs:distribution(times[1])}
}

// Count the real painter's rectangle submissions. This canvas sink deliberately
// omits rasterization and compositing, so these counts are not GPU frame times.
function paintTrace(forceFull,pan) {
  const width=1200, height=46, ratio=1.25, span=pan?90:180
  let fills=0, cleared=0
  const ctx={canvas:{width:0,height:0},setTransform(){},save(){},restore(){},
    beginPath(){},rect(){},clip(){},fillRect(){fills++},clearRect(x,y,w,h){cleared+=w*h}}
  const paint=wavePainter(ctx,span,'#66dbff',[{start_time:60,end_time:85,liked:true}],[15,150])
  const columns=waveColumns(peaks)
  const copy=columns(0,span,width,180).slice()
  const timings=[]
  for(let i=0;i<frames;i++){
    const play=60+i*.025, left=pan?play-span/2:0
    const start=performance.now()
    const levels=columns(left,span,width,180)
    // Alternate identical arrays to invalidate the painter on stationary frames.
    paint(forceFull && i%2 ? copy : levels,width,height,ratio,left,play,null)
    timings.push((performance.now()-start)*1000)
  }
  return {fills,clearedPixels:cleared,submissionUs:distribution(timings)}
}
const painting={frames,width:1200,ratio:1.25,full:paintTrace(true,false),stationary:paintTrace(false,false),
  following:paintTrace(false,true)}
assert.ok(painting.stationary.fills<painting.full.fills/10)
assert.equal(painting.following.fills,painting.full.fills)
const deckPcm=await analyzeDeck()
const cpu = process.cpuUsage(cpuStart)
const resources = {userMs:cpu.user / 1000, systemMs:cpu.system / 1000, rssStartBytes:rssStart,
  rssEndBytes:process.memoryUsage().rss, peakRssKiB:process.resourceUsage().maxRSS}
console.log(JSON.stringify({resources,painting,deckPcm,node:process.version,platform:process.platform,architecture:process.arch,iterations,
  compiledKernel:waveBackend(), wasmAvailable:typeof WebAssembly!=='undefined',results,viewports,alternating,cachedMs:measure(i=>compute(0,180,1200,180)[i%first.length]).ms},null,2))
