import library from '../mariana/pulse_presets.json'
export type Lane = 'time' | 'volume'
export const shapes = ['line', 'hold', 'smooth', 'in', 'out'] as const
export type Shape = typeof shapes[number]
export type Point = [number, number, Shape]
export type Slot = { name: string; points: Point[] }
export type Bank = { time: Slot[]; volume: Slot[] }
export const defaults = library.knobs
export type Knobs = typeof defaults
export const storage = 'mariana.pulse.v1'
export const clamp = (n:number, a:number, b:number) => Math.max(a, Math.min(b, n))
export const round = (n:number) => Math.round(n * 100000) / 100000

type Section = {name:string; slots:Slot[]}
export function collections(): Record<Lane,Section[]> {
  return library.sections as unknown as Record<Lane,Section[]>
}
export const bankNames = library.banks
export function factory(index = library.layouts.length): Bank {
  if (!Number.isInteger(index) || !bankNames[index]) throw Error('Unknown Pulse bank')
  if(index < library.layouts.length) return structuredClone(library.layouts[index]) as unknown as Bank
  index -= library.layouts.length
  const groups=collections()
  const pads=(lane:Lane)=>groups[lane].flatMap(group=>group.slots).slice(index*36,(index+1)*36)
  return structuredClone({time:pads('time'),volume:pads('volume')})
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
      if (typeof row?.name !== 'string' || row.name.length > 40 || /\p{Cc}/u.test(row.name) || !Array.isArray(row.points)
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


const signatures = bankNames.map((_, index) => {
  const bank = factory(index)
  return {time: JSON.stringify(bank.time), volume: JSON.stringify(bank.volume)}
})
export function bankIndex(bank: Bank, scope: Lane | 'both') {
  const time = JSON.stringify(bank.time), volume = JSON.stringify(bank.volume)
  return signatures.findIndex(item =>
    (scope === 'volume' || item.time === time) && (scope === 'time' || item.volume === volume))
}
