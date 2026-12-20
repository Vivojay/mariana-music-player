// Offline 48 kHz fixture renderer. Only reads the checked-in processor and bank assets.
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'

const load = file => readFileSync(new URL('../'+file, import.meta.url), 'utf8')
const [bank, time, volume, bpm] = process.argv.slice(2).map(Number)
if (![bank, time, volume].every(Number.isInteger) || bank<1 || bank>15 || time<0 || time>36 ||
    volume<0 || volume>36 || ![75,120,180].includes(bpm)) throw Error('Invalid fixture parameters')
const sampleRate = 48000
const frames = sampleRate * 60 * 12 / bpm
const source = readFileSync(0)
if (source.length!==frames*8) throw Error('The fixture should contain twelve beats of stereo Float32 PCM')
const input = new Float32Array(source.buffer.slice(source.byteOffset, source.byteOffset+source.length))
const result = new Float32Array(frames*2)
let Processor
const messages=[]
const env = {
  sampleRate, MarianaPulseLibrary:JSON.parse(load('mariana/pulse_presets.json')),
  AudioWorkletProcessor:class {constructor(){this.port={postMessage:data=>messages.push(data)}}},
  registerProcessor:(_name,klass)=>{Processor=klass}
}
runInNewContext(load('web/player/portable-pulse.js'),env)
runInNewContext(load('web/player/effect-worklet.js'),env)
const pulse=env.MarianaPortablePulse.create(), processor=new Processor()
for(const line of ['on','sync now','bank '+bank,'pair '+(time||1)+' '+(volume||1),
                   'bpm '+bpm,'mix time '+(time?100:0),'mix volume '+(volume?100:0)]){
  const plan=pulse.prepare(line.split(' '),0)
  if(typeof plan==='string') throw Error('Failed to load fixture settings')
  pulse.commit(plan)
}
processor.port.onmessage({data:{layers:[],pulse:pulse.plan()}})
for(let start=0;start<frames;start+=128){
  const count=Math.min(128,frames-start)
  const channels=[new Float32Array(count),new Float32Array(count)]
  const output=[new Float32Array(count),new Float32Array(count)]
  for(let i=0;i<count;i++){
    channels[0][i]=input[2*(start+i)]
    channels[1][i]=input[2*(start+i)+1]
  }
  if(!processor.process([channels],[output])) throw Error('Processor stopped during render')
  for(let i=0;i<count;i++){
    result[2*(start+i)]=output[0][i]
    result[2*(start+i)+1]=output[1][i]
  }
}
if(messages.some(item=>item?.fault||item?.error)||!result.every(Number.isFinite))throw Error('Processor failed')
process.stdout.write(Buffer.from(result.buffer))
