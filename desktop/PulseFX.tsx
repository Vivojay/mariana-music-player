import {useCallback,useEffect,useEffectEvent,useMemo,useRef,useState,type PointerEvent as Pointer} from 'react'
import {createPortal} from 'react-dom'
import type {PlaybackStatus,PulseMeter} from './shared'
import {bankNames,bankIndex,collections,clamp,decodeBank,draw,factory,loadBank,round,shapes,storage,type Bank,type Knobs,
  type Lane,type Point,type Shape,type Slot} from './pulseBanks'
import './pulse.css'

const pad = (n:number) => String(n+1).padStart(2,'0')
const empty:PulseMeter = {enabled:false,pending:false,fault:false}
type Props={ ready:boolean; status:PlaybackStatus|null; explore?:(prefix:string)=>void }
const original=factory()
const library=collections()
const colors=['time','volume'] as const
function Plot({points,max,tension=0}:{points:Point[];max:number;tension?:number}) {
  const d=draw(points,max,tension)
  return <><path fill="currentColor" opacity=".12" d={d+' V200 H0 Z'}/>
    <path fill="none" stroke="currentColor" vectorEffect="non-scaling-stroke" strokeWidth="1.8" d={d}/></>
}

function Editor({slot,lane,beats,meter,change,other,tension}:{
  slot:Slot;lane:Lane;beats:number;meter:PulseMeter;change:(s:Slot,commit?:boolean)=>void;other:Slot;tension:number
}) {
  const [selected,setSelected]=useState(0)
  const [grid,setGrid]=useState(16)
  const [tool,setTool]=useState<Shape>('line')
  const [ghost,setGhost]=useState(false)
  const drag=useRef<{pointer:number; index:number}|null>(null)
  const points=slot.points, max=lane==='time'?8:1, index=Math.min(points.length-1,selected)
  const point=points[index]
  const valueLabel=(v:number)=>lane==='time'?round(v)+' beats':Math.round(v*100)+'%'
  function replace(i:number,x:number,y:number,shape:Shape,remember=true) {
    const updated=points.slice()
    const pos=i===0?0:i===points.length-1?1:clamp(x,points[i-1][0]+.0002,points[i+1][0]-.0002)
    updated[i]=[round(pos),round(clamp(y,0,max)),shape]
    change({...slot,points:updated},remember)
  }
  const power=lane==='time'?1:2**(tension*2)
  function position(e:Pointer<HTMLDivElement>){
    const box=e.currentTarget.getBoundingClientRect()
    const x=clamp((e.clientX-box.left)/box.width,0,1), y=clamp((box.bottom-e.clientY)/box.height,0,1)
    const snap=grid&&!e.altKey
    return [round(snap?Math.round(x*grid)/grid:x),round((snap?Math.round(y*32)/32:y)**(1/power)*max)]
  }
  function remove(i:number){
    if (i<=0||i>=points.length-1) return
    change({...slot,points:points.filter((_,k)=>k!==i)})
    setSelected(i-1)
  }
  function down(e:Pointer<HTMLDivElement>){
    if(e.button!==0||!e.isPrimary) return
    const [x,y]=position(e)
    const node=(e.target as HTMLElement).closest<HTMLElement>('[data-point]')
    let i=node ? Number(node.dataset.point):points.findIndex(p=>Math.abs(p[0]-x)<.0003)
    if(i<0) {
      if(points.length>=129) return
      i=points.findIndex(p=>p[0]>x)
      if(i<1)return
      const copy=points.slice()
      copy.splice(i,0,[x,y,tool])
      change({...slot,points:copy})
    } else if(!node) replace(i,x,y,points[i][2])
    else change(slot)
    setSelected(i)
    drag.current={pointer:e.pointerId,index:i}
    e.currentTarget.setPointerCapture(e.pointerId)
  }
  function move(e:Pointer<HTMLDivElement>){
    if(drag.current?.pointer!==e.pointerId)return
    const [x,y]=position(e),i=drag.current.index
    if(points[i])replace(i,x,y,points[i][2],false)
  }
  return <div className="pf-editor">
    <div className="pf-tools">
      <span>Grid</span><select aria-label="Point snap" value={grid} onChange={e=>setGrid(+e.target.value)}>
        {[0,4,8,12,16,24,32,64].map(n=><option key={n} value={n}>{n?'1/'+n:'Free'}</option>)}</select>
      <span>Curve</span><select aria-label="Segment curve" value={point[2]} onChange={e=>{
        const s=e.target.value as Shape;setTool(s);replace(index,point[0],point[1],s)
      }}>{shapes.map(s=><option key={s} value={s}>{s==='hold'?'Step':s==='line'?'Linear':s==='in'?'Ease in':s==='out'?'Ease out':'Smooth'}</option>)}</select>
      <button aria-pressed={ghost} onClick={()=>setGhost(!ghost)}>Overlay</button>
      <button disabled={!index||index===points.length-1} onClick={()=>remove(index)}>Delete point</button>
      <output>{round(point[0]*beats)} b · {valueLabel(point[1])}</output>
    </div>
    <div className="pf-graph" style={{backgroundSize:(100/(grid||16))+'% 12.5%'}} onPointerDown={down} onPointerMove={move}
      onPointerUp={()=>drag.current=null} onPointerCancel={()=>drag.current=null} onLostPointerCapture={()=>drag.current=null}>
      {Array.from({length:beats},(_,i)=><i key={i} style={{left:100*i/beats+'%'}}>{i+1}</i>)}
      <svg viewBox="0 0 800 200" preserveAspectRatio="none" aria-hidden="true">
        {ghost&&<g opacity=".4" style={{color:lane==='time'?'#f7b277':'#60dcf6'}}><Plot points={other.points} max={lane==='time'?1:8} tension={lane==='time'?tension:0}/></g>}
        <Plot points={points} max={max} tension={lane==='volume'?tension:0}/>
      </svg>
      {meter.enabled && <div className="pf-head" style={{left:100*(meter.phase||0)+'%'}}/>}
      {points.map(([x,y,mode],i)=><button type="button" key={i} data-point={i} aria-pressed={index===i}
        style={{left:(100*x)+'%',bottom:100*(y/max)**power+'%'}}
        onFocus={()=>setSelected(i)} aria-label={'Point '+(i+1)+', beat '+round(x*beats)+', '+valueLabel(y)}
        title={'Beat '+round(x*beats)+' · '+valueLabel(y)} onContextMenu={e=>{e.preventDefault();remove(i)}}
        onKeyDown={e=>{
          if(e.key==='Delete'||e.key==='Backspace'){e.preventDefault();remove(i);return}
          if(!e.key.startsWith('Arrow'))return
          e.preventDefault();e.stopPropagation()
          const dx=e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0
          const dy=e.key==='ArrowUp'?1:e.key==='ArrowDown'?-1:0
          replace(i,x+dx/(grid||100),y+dy*max/(e.shiftKey?128:32),mode)
        }}/>)}
    </div>
    <div className="pf-tip"><span>{lane==='time'?'↑ Earlier audio · 0–8 beats':'↑ Volume · 0–100%'}</span>
      <span>Click to add · Drag to edit · Alt for free movement · Right-click to remove</span></div>
  </div>
}

function Range({label,value,min=0,max=1,step=.01,set,unit='%'}:{
  label:string;value:number;min?:number;max?:number;step?:number;set:(n:number)=>void;unit?:string
}) {
  return <label className="pf-range"><span>{label}<output>{unit==='%'?Math.round(value*100):round(value)}{unit}</output></span>
    <input type="range" min={min} max={max} step={step} value={value} aria-label={label} onChange={e=>set(+e.target.value)}/></label>
}

export function PulseFX({ready,status,explore}:Props){
  const api=typeof window==='undefined'?undefined:window.mariana?.backend?.pulse
  const [initial]=useState(loadBank)
  const [bank,setBank]=useState(initial.bank)
  const [k,setKnobs]=useState(initial.knobs)
  const [lane,setLane]=useState<Lane>('time')
  const [scope,setScope]=useState<Lane|'both'>('both')
  const [filter,setFilter]=useState('')
  const selectedBank=useMemo(()=>bankIndex(bank,scope),[bank,scope])
  const [link,setLink]=useState(false)
  const [open,setOpen]=useState(false)
  const [live,setLive]=useState(false)
  const [problem,setProblem]=useState('')
  const [storageNote,setStorageNote]=useState('')
  const [meter,setMeter]=useState<PulseMeter>(empty)
  const [advanced,setAdvanced]=useState(false)
  const [hold,setHold]=useState(false)
  const [scratch,setScratch]=useState(0)
  const [ports,setPorts]=useState<string[]>([])
  const [midi,setMidi]=useState(-1)
  const [copied,setCopied]=useState<{lane:Lane;slot:Slot}>()
  const [bpm,setBpm]=useState(String(k.bpm))
  const [moving,setMoving]=useState(false)
  const panel=useRef<HTMLDialogElement>(null)
  const [past,setPast]=useState<Bank[]>([]),[future,setFuture]=useState<Bank[]>([])
  const taps=useRef<number[]>([])
  const scratchStart=useRef(0)
  const seq=useRef(0),lastSent=useRef(-100)
  const idx=lane==='time'?k.timeSlot:k.volumeSlot
  const active=bank[lane][idx]
  const playing=lane==='time'?meter.timeSlot:meter.volumeSlot
  const opposite=lane==='time'?bank.volume[k.volumeSlot]:bank.time[k.timeSlot]
  const update=useCallback((patch:Partial<Knobs>)=>setKnobs(last=>({...last,...patch})),[])
  const choose=useCallback((which:Lane,n:number)=>{
    if(link)update({timeSlot:n,volumeSlot:n})
    else update(which==='time'?{timeSlot:n}:{volumeSlot:n})
  },[link,update])
  function storeBank(next:Bank,commit=true){
    if(commit){
      setPast(previous=>[...previous.slice(-39),bank])
      setFuture([])
    }
    setBank(next)
  }
  function loadPage(index:number){
    const next = factory(index)
    storeBank(scope==='both'?next:{...bank,[scope]:next[scope]})
    setMoving(false)
    setFilter('')
  }
  function blendBank(randomize:boolean) {
    const next = structuredClone(bank)
    for (const l of colors) {
      if (scope !== 'both' && scope !== l) continue
      const pool = library[l].flatMap(section=>section.slots)
      next[l] = next[l].map((slot,i)=>{
        if (randomize) return structuredClone(pool[Math.floor(Math.random()*pool.length)])
        return i%2===0 ? slot : structuredClone(pool[Math.floor(Math.random()*pool.length)])
      })
    }
    storeBank(next)
    setMoving(false)
  }
  function change(next:Slot,commit=true){
    const slots=bank[lane].slice();slots[idx]=next
    storeBank({...bank,[lane]:slots},commit)
  }
  const setTempo=(n:number)=>{
    const t=Number.isFinite(n)&&n>=40&&n<=240?Math.round(n*10)/10:k.bpm
    setBpm(String(t));update({bpm:t})
  }
  function tap(){
    const now=performance.now(),list=taps.current
    if (now-list[list.length-1]>1550)list.length=0
    list.push(now)
    if(list.length>7)list.shift()
    if(list.length>=2)setTempo(60000*(list.length-1)/(now-list[0]))
  }
  // Console changes invalidate queued editor writes. Loading a snapshot never
  // sends it back to the engine, except for the one-time legacy bank migration.
  const revision=useRef(-1)
  const [refresh,setRefresh]=useState(0)
  const [hydrated,setHydrated]=useState(false)
  const accepted=useRef<{bank:Bank;k:Knobs;live:boolean;hold:boolean;scratch:number}|null>(null)
  const persistTimer=useRef(0)
  const closeEditor=useEffectEvent(()=>close())
  const connected=Boolean(ready&&api)
  const [wasConnected,setWasConnected]=useState(connected)
  if(wasConnected!==connected){
    setWasConnected(connected)
    if(!connected){
      setHydrated(false);setLive(false);setMeter(empty)
      setHold(false);setScratch(0)
    }
  }
  function reload(){
    revision.current=-1
    ++seq.current
    setHydrated(false)
    setRefresh(n=>n+1)
  }
  useEffect(()=>{
    if(!api||!ready)return
    return window.mariana?.backend?.onEvent?.(event=>{
      if(event.event!=='fx-pulse')return
      if(event.payload.view==='open')setOpen(true)
      if(event.payload.view==='close')closeEditor()
      if(event.payload.view==='changed')reload()
    })
  },[api,ready])
  useEffect(()=>{
    if(!api||!ready){
      revision.current=-1
      return
    }
    let alive=true
    const token=++seq.current
    void api({op:'editor'}).then(({pulse})=>{
      if(!alive||token!==seq.current)return
      if(!pulse||typeof pulse.revision!=='number'||!pulse.editor)throw Error()
      let migrate=false
      try {migrate=!!pulse.fresh&&!!localStorage.getItem(storage)&&!localStorage.getItem(storage+'.migrated')} catch { /* Storage is optional. */ }
      const next=migrate?initial:decodeBank(JSON.stringify(pulse.editor))
      const current={bank:next.bank,k:next.knobs,live:pulse.enabled,hold:false,scratch:0}
      revision.current=pulse.revision
      accepted.current=migrate?null:current
      setPast([]);setFuture([])
      setBank(next.bank);setKnobs(next.knobs);setBpm(String(next.knobs.bpm))
      setHold(false);setScratch(0);setLive(pulse.enabled);setMeter(pulse)
      setStorageNote(pulse.warning||'');setProblem('');setHydrated(true)
    }).catch(()=>{
      if(alive&&token===seq.current)setProblem('Could not load the FX rack. Reopen the editor to retry.')
    })
    const invalidate=()=>{++seq.current}
    return ()=>{alive=false;invalidate()}
  },[api,ready,refresh,initial])
  useEffect(()=>{
    if(!api||!ready||!hydrated||revision.current<0)return
    const prior=accepted.current
    if(prior&&prior.bank===bank&&prior.k===k&&prior.live===live&&prior.hold===hold&&prior.scratch===scratch)return
    const token=++seq.current
    const version=revision.current
    const timer=window.setTimeout(async()=>{
      if(token!==seq.current)return
      try{
        lastSent.current=performance.now()
        const edit={revision:version,knobs:k,enabled:live,hold,scratch,...(prior?.bank!==bank?{bank}:{})}
        const result=await api({edit})
        if(token!==seq.current)return
        const state=result.pulse
        if(!result.ok||!state)throw Error()
        if(state.revision!==version){reload();return}
        if(state.enabled!==live)throw Error()
        accepted.current={bank,k,live,hold,scratch}
        setMeter(state);setProblem('')
        if(prior?.bank!==bank||prior?.k!==k){
          window.clearTimeout(persistTimer.current)
          persistTimer.current=window.setTimeout(async()=>{
            try {
              const saved=await api({op:'persist'})
              if(!saved.ok||!saved.pulse)throw Error()
              setStorageNote(saved.pulse.warning||'')
              if(!saved.pulse.warning){
                try {localStorage.setItem(storage+'.migrated','1')} catch { /* Storage is optional. */ }
              }
            }catch{setStorageNote('Could not save the bank. Export a copy to keep your edits.')}
          },250)
        }
      }catch{
        if(token===seq.current){
          setLive(!!accepted.current?.live)
          setProblem('FX changes were not confirmed. Check playback or run fx pulse off.')
        }
      }
    },Math.max(0,24-(performance.now()-lastSent.current)))
    return ()=>window.clearTimeout(timer)
  },[bank,k,live,hold,scratch,ready,api,hydrated,initial])
  const keepAlive=hold||scratch!==0
  useEffect(()=>{
    if(!api||!ready||!hydrated||(!open&&!live))return
    let alive=true,timer=0
    const poll=async()=>{
      try{
        const result=await api({op:keepAlive?'keep':'status'})
        if(!alive)return
        const state=result.pulse
        if(state){
          if(revision.current<0)return
          if(state.revision!==revision.current){reload();return}
          setMeter(state)
          if(state.fault){
            if(accepted.current)accepted.current.live=false
            setLive(false);setProblem('Audio returned to bypass. Enable to retry.')
          }
          for(const n of state.notes||[])choose(n<60?'volume':'time',n<60?n-24:n-60)
          if(state.midiError){setMidi(-1);setProblem('MIDI input disconnected')}
        }
      }catch{ /* A backend restart is handled through ready. */ }
      if(alive)timer=window.setTimeout(poll,!open?1800:midi!==-1?36:live?80:600)
    }
    timer=window.setTimeout(poll,80)
    return ()=>{alive=false;window.clearTimeout(timer)}
  },[api,ready,live,open,keepAlive,midi,hydrated,choose])
  function release(){setScratch(0);setHold(false)}
  useEffect(()=>{
    const reset=()=>{setScratch(0);setHold(false)}
    window.addEventListener('blur',reset)
    return ()=>window.removeEventListener('blur',reset)
  },[])
  useEffect(()=>{
    if(open&&!panel.current?.open)panel.current?.showModal()
  },[open])
  function close(){
    release()
    if(midi!==-1)void api?.({midi:-1}).catch(()=>{})
    setMidi(-1);setOpen(false)
  }
  async function toggle(){
    if(!api)return
    if(!live&&!meter.enabled){setLive(true);return}
    ++seq.current
    revision.current=-1
    setHydrated(false);setLive(false);release()
    try{
      const r=await api({op:'off'})
      if(!r.pulse||r.pulse.enabled)throw Error()
      if(revision.current===-1)reload()
    }catch{setProblem('Bypass unconfirmed. Run fx off or stop playback.');reload()}
  }
  async function align(){
    const fallback=round(((status?.position_seconds||0)*k.bpm/60+4)%8-4)
    if(!api||!meter.enabled){update({phase:fallback});return}
    try {
      // Prefer the actual audio callback position. Track status can be a second old.
      const r=await api({op:'align'})
      if(r.ok&&r.pulse&&r.pulse.revision===revision.current)update({phase:r.pulse.alignment??fallback})
      else setProblem('Could not align to the current beat.')
    }catch{setProblem('Could not align to the current beat.')}
  }
  async function midiInput(choice?:number){
    if(!api)return
    try{
      const r=await api(choice===undefined?{op:'ports'}:{midi:choice})
      if(!r.pulse||r.pulse.midiError)throw Error()
      if(choice===undefined){
        setPorts(r.pulse.ports||[])
        setProblem(r.pulse.ports?.length?'':'No MIDI inputs found')
      } else {setMidi(choice);setProblem('')}
    } catch {setProblem('MIDI unavailable. Check the device and python-rtmidi.')}
  }
  function save(){
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([JSON.stringify({version:1,bank,knobs:k})],{type:'application/json'}))
    a.download='Mariana-Pulse.json';a.click()
    window.setTimeout(()=>URL.revokeObjectURL(a.href),1000)
  }
  async function restore(file?:File){
    if(!file)return
    try{
      if(file.size>600000)throw Error()
      const data=decodeBank(await file.text())
      storeBank(data.bank);setKnobs(data.knobs);setBpm(String(data.knobs.bpm));setProblem('')
    }catch{setProblem('Invalid Mariana Pulse bank. Nothing was imported.')}
  }
  if(!api)return null
  const engaged=live||meter.enabled
  return <>
    <button type="button" className="pulse-launch" aria-label="Pulse FX editor" aria-haspopup="dialog" aria-expanded={open} data-active={meter.enabled}
      onClick={()=>{if(ready&&!hydrated)reload();setOpen(true)}} title="Sound design · fx pulse open">
      <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><path d="M1 11h4l3-8 4 14 3-8 2 2h2" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round"/></svg>
      <span>FX · Pulse</span>{meter.enabled&&<small>ON</small>}</button>
    {open&&createPortal(<dialog ref={panel} className="pulse-fx" data-lane={lane} aria-label="Pulse FX"
      onClose={close} onCancel={e=>{e.preventDefault();close()}}
      onKeyDown={e=>{
        if((e.target as Element).closest('input,select,textarea')||e.repeat||e.metaKey||e.altKey||e.ctrlKey)return
        if(/^[1-9]$/.test(e.key)){e.preventDefault();choose(lane,Number(e.key)-1)}
      }}>
      <header><div className="pf-brand"><strong>Pulse <i>FX</i></strong>
        {explore&&<button type="button" className="pf-commands" title="Open Explore commands with fx pulse"
          onClick={()=>{close();requestAnimationFrame(()=>explore('fx pulse '))}}>Commands ↗</button>}
        <small>{status?.title||'Local monitor'} · {status?.state||'Waiting for audio'}</small></div>
        <div className="pf-meter">{(['input','output'] as const).map((m,i)=><div key={m}>{i?'OUT':'IN'}
          <meter low={0} high={.94} optimum={.5} min={0} max={1} value={meter.enabled&&(status?.state==='playing'||status?.state==='crossfading')?Math.min(1,meter[m]||0):0} /></div>)}</div>
        <span className="pf-state" data-live={meter.enabled}>{!ready?'Offline':meter.pending?'Queued':meter.enabled?'Live':'Bypassed'}</span>
        <button className="pf-power" disabled={!ready||(!hydrated&&!engaged)} title={engaged?'fx pulse off':'fx pulse on'} aria-pressed={engaged} onClick={()=>void toggle()}>{engaged?'Bypass':'Enable'}</button>
        <button className="pf-x" aria-label="Close Pulse FX" title="Close editor · Audio setting stays active" onClick={close}>×</button>
      </header>
      {(problem||storageNote)&&<div role="alert">{problem||storageNote}</div>}
      <div className="pf-tempo">
        <label>BPM <input aria-label="Tempo" type="number" min="40" max="240" step=".1" value={bpm}
          onChange={e=>setBpm(e.target.value)} onBlur={()=>setTempo(+bpm)} onKeyDown={e=>{if(e.key==='Enter')e.currentTarget.blur()}}/></label>
        <button onClick={tap} title="Tap two or more beats">Tap</button>
        <button title="Align beat one to the current track position" onClick={()=>void align()}>Set downbeat</button>
        <label>Cycle <select value={k.beats} onChange={e=>update({beats:+e.target.value})}>
          {[1,2,4,8].map(n=><option key={n} value={n}>{n} beat{n>1?'s':''}</option>)}</select></label>
        <label>Switch <select value={k.sync} onChange={e=>update({sync:e.target.value})}>
          <option value="now">Instant</option><option value="beat">Next beat</option><option value="bar">Next bar</option></select></label>
        <button aria-pressed={link} title="Choose matching time and volume slots together" onClick={()=>{
          if(!link)update({timeSlot:idx,volumeSlot:idx});setLink(!link)
        }}>{link?'Linked':'Link slots'}</button>
        <button className="pf-hold" disabled={!live} aria-pressed={hold} title="Hold to repeat the last complete four beats"
          onPointerDown={e=>{e.currentTarget.setPointerCapture(e.pointerId);setHold(true)}} onPointerUp={release}
          onLostPointerCapture={release} onPointerCancel={release} onBlur={release}
          onKeyDown={e=>{if(e.key===' '||e.key==='Enter')setHold(true)}} onKeyUp={release}>{meter.hold?'Holding':hold?'Filling…':'Hold bar'}</button>
      </div>
      <div className="pf-work">
        <aside>
          <div className="pf-switch">
            <label>Bank <select aria-label="Factory bank" value={selectedBank} disabled={!hydrated}
              onChange={e=>loadPage(Number(e.target.value))}>
              <option disabled value={-1}>Custom pads</option>
              {bankNames.map((name,i)=><option key={name} value={i}>{pad(i)} · {name}</option>)}
            </select></label>
            <select aria-label="Replace lanes" value={scope} onChange={e=>setScope(e.target.value as Lane|'both')}>
              <option value="both">Both lanes</option><option value="time">Time only</option>
              <option value="volume">Volume only</option>
            </select>
          </div>
          <div className="pf-caption">{selectedBank<0?'Custom layout':selectedBank<9?'Reference layout · Mariana curves':'Mariana originals'} · Undo to restore</div>
          <div className="pf-step">
            <button aria-label="Previous bank" disabled={!hydrated} onClick={()=>loadPage((Math.max(0,selectedBank)+bankNames.length-1)%bankNames.length)}>‹</button>
            <button disabled={!hydrated} title="Replace every pad in the selected lanes" onClick={()=>blendBank(true)}>Randomize</button>
            <button disabled={!hydrated} title="Keep odd pads and replace even pads in the selected lanes" onClick={()=>blendBank(false)}>Hybridize</button>
            <button aria-label="Next bank" disabled={!hydrated} onClick={()=>loadPage((selectedBank+1)%bankNames.length)}>›</button>
          </div>
          <div className="pf-tabs">{colors.map(l=><button key={l} data-bank={l} aria-pressed={lane===l}
            onClick={()=>{setLane(l);setMoving(false)}}>{l} <b>{pad(l==='time'?k.timeSlot:k.volumeSlot)}</b></button>)}</div>
          <input className="pf-search" aria-label="Search factory presets" type="search" placeholder="Search sounds or families"
            value={filter} onChange={e=>setFilter(e.target.value)}/>
          <select className="pf-library" aria-label={lane+' preset library'} value=""
            title="Replace the selected pad with a factory preset · Undo restores the previous sound"
            onChange={e=>{
              if(!e.target.value)return
              const [section,item]=e.target.value.split('/').map(Number)
              change(library[lane][section].slots[item])
              setMoving(false)
            }}>
            <option value="" disabled>Load preset into pad {pad(idx)}…</option>
            {library[lane].map((section,a)=><optgroup key={section.name} label={section.name}>
              {section.slots.map((preset,b)=>(section.name+" "+preset.name).toLowerCase().includes(filter.trim().toLowerCase())&&<option key={b} value={a+'/'+b}>{preset.name}</option>)}
            </optgroup>)}
          </select>
          <div className="pf-slots" role="group" aria-label={lane+' slots'}>
            {bank[lane].map((s,i)=><button key={i} type="button" data-empty={s.name==='Slot '+(i+1)} aria-pressed={idx===i} data-playing={meter.enabled&&i===playing}
              title={pad(i)+' · '+s.name+' · fx pulse '+lane+' '+(i+1)} aria-label={pad(i)+' '+s.name} onClick={e=>{
                if(e.ctrlKey||e.metaKey||moving){
                  const group=bank[lane].slice()
                  ;[group[i],group[idx]]=[group[idx],group[i]]
                  storeBank({...bank,[lane]:group});setMoving(false)
                }
                choose(lane,i)
              }}><b>{pad(i)}</b><span>{s.name}</span><svg viewBox="0 0 800 200" preserveAspectRatio="none" aria-hidden="true">
                <Plot points={s.points} max={lane==='time'?8:1}/></svg></button>)}
          </div>
          <details className="pf-other" open><summary>{lane==='time'?'Volume':'Time'} · other lane</summary>
            {colors.filter(l=>l!==lane).map(l=><div className="pf-compact" data-bank={l} key={l}>
              {bank[l].map((s,i)=><button type="button" key={i} aria-pressed={i===k[l==='time'?'timeSlot':'volumeSlot']}
                title={s.name} onClick={()=>{setLane(l);choose(l,i)}}>{s.name}</button>)}
            </div>)}
          </details>
          <div className="pf-slot-info"><b>{pad(idx)}</b><input aria-label="Slot name" value={active.name} maxLength={40}
            onChange={e=>change({...active,name:e.target.value})}/></div>
        </aside>
        <main>
          <Editor key={lane+idx} slot={active} other={opposite} lane={lane} beats={k.beats} meter={meter} change={change} tension={k.tension}/>
          <div className="pf-edit">
            <button disabled={!past.length} onClick={()=>{setFuture([...future,bank]);setBank(past[past.length-1]);setPast(past.slice(0,-1))}}>Undo</button>
            <button disabled={!future.length} onClick={()=>{setPast([...past,bank]);setBank(future[future.length-1]);setFuture(future.slice(0,-1))}}>Redo</button>
            <button onClick={()=>setCopied({lane,slot:active})}>Copy</button>
            <button disabled={copied?.lane!==lane} onClick={()=>{if(copied?.lane===lane)change(copied.slot)}}>Paste</button>
            <button aria-pressed={moving} onClick={()=>setMoving(!moving)}>{moving?'Choose pad…':'Swap'}</button>
            <button onClick={()=>change(original[lane][0])}>Clear</button>
            <button onClick={()=>change(original[lane][idx])}>Reset slot</button>
            <output>History {(meter.history||0).toFixed(1)} / 8 b</output>
          </div>
        </main>
      </div>
      <div className="pf-mix">
        <Range label="Time mix" value={k.timeMix} set={n=>update({timeMix:n})}/>
        <Range label="Volume mix" value={k.volumeMix} set={n=>update({volumeMix:n})}/>
        <Range label="Attack" value={k.attack} max={500} step={1} unit=" ms" set={n=>update({attack:n})}/>
        <Range label="Release" value={k.release} max={1000} step={1} unit=" ms" set={n=>update({release:n})}/>
        <Range label="Tension" value={k.tension} min={-1} set={n=>update({tension:n})}/>
        <button className="pf-scratch" disabled={!live} title="Drag left or down to scratch. Release to return."
          onPointerDown={e=>{scratchStart.current=e.clientX+e.clientY*-1;e.currentTarget.setPointerCapture(e.pointerId)}}
          onPointerMove={e=>{if(e.currentTarget.hasPointerCapture(e.pointerId))setScratch(clamp((scratchStart.current-e.clientX+e.clientY)/50,0,8))}}
          onPointerUp={release} onPointerCancel={release} onLostPointerCapture={release}
          onKeyDown={e=>{if(e.key===' '||e.key==='Enter')setScratch(.5)}} onKeyUp={release} onBlur={release}>
          {scratch?scratch.toFixed(2)+' b':'Scratch ↙'}</button>
      </div>
      <footer>
        <span>Time <b>{bank.time[k.timeSlot].name}</b></span><span>Volume <b>{bank.volume[k.volumeSlot].name}</b></span>
        <button aria-expanded={advanced} onClick={()=>setAdvanced(!advanced)}>Options &amp; MIDI {advanced?'▴':'▾'}</button>
        <button onClick={save}>Export</button>
        <label className="pf-import">Import<input type="file" accept=".json" onChange={e=>{void restore(e.target.files?.[0]);e.target.value=''}}/></label>
      </footer>
      {advanced&&<div className="pf-options">
        {(['declick','dc','hq','compensate'] as const).map((name,i)=><label key={name}>
          <input type="checkbox" checked={k[name]} onChange={e=>update({[name]:e.target.checked})}/>
          {['Reduce clicks','Remove DC','HQ interpolation','Attack compensation'][i]}</label>)}
        <Range label="Beat offset" value={k.phase} min={-4} max={4} unit=" b" set={n=>update({phase:n})}/>
        <button onClick={()=>void midiInput()}>Find MIDI inputs</button>
        {!!ports.length&&<select aria-label="MIDI input" value={midi} onChange={e=>void midiInput(+e.target.value)}>
          <option value={-1}>MIDI off</option>{ports.map((name,i)=><option key={i} value={i}>{name}</option>)}</select>}
        <small>Keys 1–9 trigger pads · MIDI 24–59 volume, 60–95 time while open · Edits save on this device</small>
      </div>}
    </dialog>,document.body)}
  </>
}
