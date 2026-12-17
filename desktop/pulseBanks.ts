export type Lane = 'time' | 'volume'
export const shapes = ['line', 'hold', 'smooth', 'in', 'out'] as const
export type Shape = typeof shapes[number]
export type Point = [number, number, Shape]
export type Slot = { name: string; points: Point[] }
export type Bank = { time: Slot[]; volume: Slot[] }
export const defaults = {
  bpm:120, phase:0, beats:4, sync:'beat', timeSlot:1, volumeSlot:0, timeMix:1, volumeMix:1,
  attack:3, release:8, tension:0, declick:true, compensate:false, dc:false, hq:false,
}
export type Knobs = typeof defaults
export const storage = 'mariana.pulse.v1'
export const clamp = (n:number, a:number, b:number) => Math.max(a, Math.min(b, n))
export const round = (n:number) => Math.round(n * 100000) / 100000

function slot(name:string, ...points:Point[]): Slot { return {name,points} }
function ramp(name:string, from:number, to:number, curve:Shape='line') {
  return slot(name,[0,from,curve],[1,to,'line'])
}
function sequence(name:string, values:number[], shape:Shape='hold'): Slot {
  const points = values.map((y,i):Point => [i/values.length,y,shape])
  return slot(name,...points,[1,shape === 'hold' ? values[values.length-1] : values[0],'line'])
}
function pattern(name:string, count:number, fn:(i:number)=>number, shape:Shape='hold') {
  return sequence(name,Array.from({length:count},(_,i)=>fn(i)),shape)
}
function scratch(name:string, height:number, count:number) {
  return pattern(name,count*2,i => i%2 ? height : 0,'smooth')
}
function gate(name:string, count:number, width:number, depth=0) {
  const points: Point[] = []
  for (let i=0;i<count;i++) points.push([i/count,1,'hold'],[(i+width)/count,depth,'hold'])
  return slot(name,...points,[1,depth,'line'])
}
export function factory(): Bank {
  const time = [
    ramp('Straight',0,0), ramp('Half speed',0,2), ramp('Reverse',0,8),
    ramp('Double speed',4,0), ramp('Tape stop',0,2,'in'), ramp('Wind up',2,0,'out'),
    ...[2,4,8,16,32,12].map(n=>pattern('Repeat ×'+n,n,i=>i*4/n)),
    ...[2,4,8,16,32,12].map(n=>pattern('Skip ×'+n,n,i=>i%2*4/n)),
    scratch('Scratch',1,1), scratch('Zigzag',.75,2), scratch('Ripple',.25,4),
    scratch('Flutter',.0625,8), scratch('Drag',2,1), scratch('Wobble',.02,3),
    sequence('Backstep',[0,0,1,0]),sequence('Shuffle',[0,.25,0,.25,0,.25,.5,.25]),
    sequence('Cascade',[0,0,.25,.5,.75,1,1.25,1.5]),sequence('Chop',[0,0,.5,.5,0,.5,1.5,0]),
    sequence('Offbeat',[.5,0,.5,0]),sequence('Rewind',[0,0,0,2,0,0,0,3]),
    ...[.125,.25,.5,1,2,4].map(n=>ramp('Delay '+n+' beats',n,n)),
  ]
  const volume = [
    ramp('Full',1,1),gate('Quarter gate',4,.5),gate('Eighth gate',8,.5),gate('Chopper',16,.5),
    gate('Triplet',12,.65),gate('Flicker',32,.6),
    ...[1,2,4,8,12,16].map(n=>gate('Pluck ×'+n,n,.25)),
    ...[1,2,4,8,12,16].map(n=>gate('Pulse ×'+n,n,.7,.18)),
    ...[1,2,4,8,12,16].map(n=>pattern('Pump ×'+n,n*4,i=>[.04,.53,.92,1][i%4],'smooth')),
    ramp('Fade in',0,1,'smooth'),ramp('Fade out',1,0,'smooth'),sequence('Breath',[0,1],'smooth'),
    sequence('Swell',[.2,.45,1,.5],'smooth'),sequence('Duck',[0,1,1,1],'out'),sequence('Sway',[.4,1,.4,1],'smooth'),
    sequence('Bounce',[1,.2,.66,.2,1,.2,.5,.7]),sequence('Switch',[1,0,0,1,0,1,1,0]),
    sequence('Syncopate',[1,0,0,1,0,0,1,0]),sequence('Double cut',[1,1,1,0,1,1,1,0,1,1,1,1,0,1,0,1]),
    sequence('Accent',[1,.45,.8,.45,1,.35,.7,.35]),ramp('Mute',0,0),
  ]
  return {time,volume}
}
export function decodeBank(text:string) {
  if (text.length > 400000) throw Error('Preset file is too large')
  const data = JSON.parse(text)
  if (data?.version !== 1) throw Error('Use a Mariana Pulse bank')
  const bank:Bank={time:[],volume:[]}
  for (const key of ['time','volume'] as const) {
    const slots = data.bank?.[key]
    if (!Array.isArray(slots) || slots.length !== 36) throw Error('Invalid slot count')
    for (const row of slots) {
      if (typeof row?.name !== 'string' || row.name.length > 40 || !Array.isArray(row.points)
          || row.points.length < 2 || row.points.length > 129) throw Error('Invalid slot')
      let previous = -1
      for (const pt of row.points) {
        if (!Array.isArray(pt) || pt.length !== 3 || !Number.isFinite(pt[0]) || !Number.isFinite(pt[1])
            || pt[0]-previous < .0001 || pt[1]<0 || pt[1]>(key==='time'?8:1) || !shapes.includes(pt[2])) throw Error('Invalid envelope')
        previous=pt[0]
      }
      if (row.points[0][0] !== 0 || previous !== 1) throw Error('Incomplete envelope')
      bank[key].push({name:row.name,points:row.points})
    }
  }
  const knobs={...defaults}
  for (const key of Object.keys(knobs) as (keyof Knobs)[]) {
    const value=data.knobs?.[key]
    if (typeof value !== typeof knobs[key]) throw Error('Unexpected control')
    if (typeof value==='number' && !Number.isFinite(value)) throw Error('Invalid number')
    Object.assign(knobs,{[key]:value})
  }
  if (!Number.isInteger(knobs.timeSlot) || !Number.isInteger(knobs.volumeSlot) || !bank.time[knobs.timeSlot]
      || !bank.volume[knobs.volumeSlot] || ![1,2,4,8].includes(knobs.beats) || !['now','beat','bar'].includes(knobs.sync)
      || knobs.bpm<40 || knobs.bpm>240 || Math.abs(knobs.phase)>4 || Math.abs(knobs.tension)>1
      || knobs.attack<0 || knobs.attack>500 || knobs.release<0 || knobs.release>1000 ||
      [knobs.timeMix,knobs.volumeMix].some(n=>n<0||n>1)) throw Error('Control out of range')
  return {bank,knobs}
}
export function loadBank() {
  try { const text=localStorage.getItem(storage); if (text) return decodeBank(text) } catch { /* Fresh session */ }
  return {bank:factory(),knobs:{...defaults}}
}
export function draw(points: Point[], max:number, tension=0) {
  const y=(v:number)=>round(200*(1-Math.pow(v/max,2**(2*tension))))
  let path='M0 '+y(points[0][1])
  for (let i=1;i<points.length;i++) {
    const [x0,y0,shape]=points[i-1], [x1,y1]=points[i]
    if (shape==='hold') {path+=' H'+round(x1*800)+' V'+y(y1);continue}
    const count=(shape==='line' && !tension) ? 1 : 12
    for (let j=1;j<=count;j++) {
      const f=j/count, z=shape==='smooth'?f*f*(3-2*f):shape==='in'?f*f:shape==='out'?f*(2-f):f
      path+=' L'+round((x0+(x1-x0)*f)*800)+' '+y(y0+(y1-y0)*z)
    }
  }
  return path
}
