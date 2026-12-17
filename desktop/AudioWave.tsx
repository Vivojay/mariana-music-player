import {useEffect, useRef, useState} from 'react'
import type {PlaybackStatus,StageData} from './shared'
import {formatSeekTime} from './playbackSeek'

export function AudioWave({status,seek,disabled}: {
  status:PlaybackStatus; seek:(s:number)=>void; disabled:boolean
}) {
  const id=status.media_id, duration=status.duration_seconds || 1
  const [data,setData]=useState<StageData>()
  const [failed,setFailed]=useState(false)
  const [prepare,setPrepare]=useState(false)
  const [zoom,setZoom]=useState(4)
  const [pan,setPan]=useState<number|null>(null)
  const canvas=useRef<HTMLCanvasElement>(null)
  const leftLabel=useRef<HTMLTimeElement>(null), rightLabel=useRef<HTMLTimeElement>(null)
  const drag=useRef<{x:number; start:number; moved:boolean}|null>(null)
  const start=useRef(0)
  const span=duration/zoom
  const playing=status.state==='playing'||status.state==='crossfading'
  const sample=useRef({position:0,at:0,rate:0})
  useEffect(()=>{
    sample.current={position:status.position_seconds,at:performance.now(),rate:playing ? status.playback_rate||1 : 0}
  },[status.position_seconds,status.playback_rate,playing])
  useEffect(()=>{
    if (!id) return
    let cancelled=false, timer=0, attempts=0
    const load=async()=>{
      try {
        const response=await window.mariana.backend.playerStage?.(id,prepare && !attempts ? 'prepare':'wave')
        if (cancelled) return
        if (!response?.stage) return setFailed(true)
        setData(response.stage)
        if (prepare && response.stage.wave==='offer') setFailed(true)
        if (response.stage.wave==='pending') {
          if (++attempts > 120) setFailed(true)
          else timer=window.setTimeout(load,850)
        }
      } catch { if (!cancelled) setFailed(true) }
    }
    timer=window.setTimeout(load,prepare ? 0 : 160)
    return ()=>{ cancelled=true;window.clearTimeout(timer) }
  },[id,prepare])
  const ready=data?.wave==='ready' && data.peaks.length>0
  useEffect(()=>{
    const el=canvas.current
    if (!el || !ready || !data) return
    const ctx=el.getContext('2d')
    if (!ctx) return
    let frame=0, last=-1
    const peaks=data.peaks
    const style=getComputedStyle(el)
    const color=style.getPropertyValue('--accent').trim() || '#66dbff'
    const reduced=window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const draw=(now:number)=>{
      frame=requestAnimationFrame(draw)
      if (last>=0 && now-last<(reduced ? 200 : 30)) return
      last=now
      const width=el.clientWidth,height=el.clientHeight
      if (!width || !height) return
      const scale=Math.min(2,window.devicePixelRatio||1)
      if (el.width!==Math.round(width*scale)||el.height!==Math.round(height*scale)) {
        el.width=Math.round(width*scale); el.height=Math.round(height*scale)
      }
      ctx.setTransform(scale,0,0,scale,0,0)
      ctx.clearRect(0,0,width,height)
      const {position,at,rate}=sample.current
      const play=Math.min(duration,position+Math.min(1.5,Math.max(0,now-at)/1000)*rate)
      const from=Math.max(0,Math.min(duration-span,pan ?? play-span*.5))
      start.current=from
      const cursor=(play-from)/span*width
      for(let x=0;x<width;x+=2) {
        const first=Math.floor((from+span*x/width)*peaks.length/duration)
        const end=Math.min(peaks.length,Math.ceil((from+span*(x+2)/width)*peaks.length/duration))
        let peak=0
        for(let i=first;i<end;i++) peak=Math.max(peak,peaks[i])
        const size=Math.max(1,height*peak/255)
        ctx.fillStyle=x<cursor ? color : '#a6b9cd'
        ctx.fillRect(x,(height-size)/2,1.55,size)
      }
      ctx.fillStyle='#fff'; ctx.fillRect(cursor-1,0,2,height)
      if (leftLabel.current) leftLabel.current.textContent=formatSeekTime(from)
      if (rightLabel.current) rightLabel.current.textContent=formatSeekTime(from+span)
    }
    const stopScroll=(event:WheelEvent)=>event.preventDefault()
    el.addEventListener('wheel',stopScroll,{passive:false})
    frame=requestAnimationFrame(draw)
    return ()=>{cancelAnimationFrame(frame);el.removeEventListener('wheel',stopScroll)}
  },[ready,data,pan,duration,span])
  const bound=(v:number)=>Math.max(0,Math.min(duration-span,v))
  function magnify(factor:number,anchor?:number) {
    const next=Math.min(64,Math.max(1,zoom*factor))
    if (anchor!==undefined || pan!==null) {
      setPan(Math.max(0,Math.min(duration-duration/next,start.current+(span-duration/next)*(anchor??.5))))
    }
    setZoom(next)
  }
  if (failed || data?.wave==='unavailable') return <small>Audio peaks unavailable. Precision seeking is still available.</small>
  if (!ready) return <div className="wave-actions">
    {data?.wave==='offer' && !prepare ? <button type="button" onClick={()=>setPrepare(true)}>Cache audio to see waveform</button>
      : <span role="status">{data?.cache==='saving' ? 'Caching audio…' : 'Reading audio peaks…'}</span>}
  </div>
  return <div className="audio-wave">
    <canvas ref={canvas} title="Scroll to zoom · Drag to pan · Click to seek" aria-label="Audio waveform. Click to seek, drag to pan, scroll to zoom."
      onWheel={e=>{e.stopPropagation(); const rect=e.currentTarget.getBoundingClientRect()
        if (Math.abs(e.deltaX)>Math.abs(e.deltaY)) setPan(bound(start.current+span*e.deltaX/rect.width))
        else magnify(e.deltaY<0?2:.5,(e.clientX-rect.left)/rect.width)}}
      onPointerDown={e=>{ if (!e.isPrimary||e.button!==0) return
        e.currentTarget.setPointerCapture(e.pointerId); drag.current={x:e.clientX,start:start.current,moved:false} }}
      onPointerMove={e=>{const d=drag.current
        if (!d || !e.isPrimary) return
        if (Math.abs(e.clientX-d.x)>3) d.moved=true
        if (d.moved) setPan(bound(d.start-(e.clientX-d.x)*span/e.currentTarget.clientWidth))}}
      onPointerCancel={()=>{drag.current=null}}
      onPointerUp={e=>{const d=drag.current
        if (!d || !e.isPrimary) return
        drag.current=null
        if (!d.moved && !disabled) {
          const rect=e.currentTarget.getBoundingClientRect()
          seek(Math.max(0,Math.min(duration,start.current+span*(e.clientX-rect.left)/rect.width)))
        }}} />
    <div className="wave-actions"><time ref={leftLabel}/>
      <button type="button" aria-label="Pan earlier" onClick={()=>setPan(bound(start.current-span/3))}>‹</button>
      <button type="button" aria-label="Zoom out" disabled={zoom===1} onClick={()=>magnify(.5)}>−</button>
      <span>{zoom}×</span>
      <button type="button" aria-label="Zoom in" disabled={zoom===64} onClick={()=>magnify(2)}>+</button>
      <button type="button" aria-label="Pan later" onClick={()=>setPan(bound(start.current+span/3))}>›</button>
      <button type="button" aria-pressed={pan===null} onClick={()=>setPan(null)}>Follow</button>
      <time ref={rightLabel}/>
    </div>
  </div>
}
