"""Anonymous listen-only rooms. No controller, filesystem or pairing routes."""
from __future__ import annotations

import http.client
import json
import os
import re
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import threading
import time
from collections import deque
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from . import relay_setup
from .room_mix import RoomRack
from .toolchain import find_tool_executable

HELP = """live start [--info] [room name]    Publish programme audio over HTTPS
live local [--private] [room name]    Preview on this computer only
live info on|off          Share titles, artist, album, progress and queue neighbours
Public info defaults off. Local preview shares details, including untagged filenames.
live fx on|off            Follow the player rack (default) or send dry audio
live status | live stop   Show the link or end the room
Anyone with the public link can listen and record. Muting speakers does not mute the room.
Share only audio you may broadcast. Requires FFmpeg and, for managed links, tmole or cloudflared."""
# 48 kHz MPEG-1 Layer III, constant 128 kbps, no bit reservoir or prepended tags.
# Short, finite responses also work with relays that buffer a response until EOF.
CHUNK = 384 * 20
WINDOW = 25
TARGET = 1.8
# Preserve titles for the browser's six-second adaptive margin and the
# preceding metadata sample. The queue is still bounded and cleared on opt-out.
HISTORY_SECONDS = TARGET + 6 + 2
# MP3 codec delay, expressed on the continuous decoded programme timeline.
CODEC_DELAY = 1105
SAMPLE_RATE = 48000
FRAME_BYTES = 8
FEED_GRACE = .125
PAGE = b"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Mariana Live</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#f6eee3;background:#141319;font:17px system-ui;
min-height:100svh;display:grid;place-items:center;padding:1rem}
main{width:min(100%,32rem);padding:clamp(1.4rem,6vw,3rem);background:#232128;border-radius:2rem}
strong{display:flex;align-items:center;gap:.6em;font-size:.77rem;letter-spacing:.18em}
strong:before{content:"";width:9px;height:9px;background:#ff8463;border-radius:50%}
figure{position:relative;width:62%;aspect-ratio:1;margin:2rem auto;border-radius:50%;
background:#14131a;box-shadow:10px 10px 0 #bfa4f4}
figure::before{content:"";position:absolute;inset:0;border-radius:50%;
background:radial-gradient(circle at 50% 41%,#302335 0 1.3%,transparent 1.7%),
radial-gradient(circle,#232128 3%,#fc8b66 3% 19%,transparent 19%),
repeating-radial-gradient(circle,#14131ad9 0 3px,#494154a6 4px),
conic-gradient(from 20deg,#17151c,#bb91ff 14%,#17151c 27% 52%,#9476b6 65%,#17151c 78%);
animation:spin 8s linear infinite paused}
body.on figure::before{animation-play-state:running}@keyframes spin{to{transform:rotate(360deg)}}
@media(prefers-reduced-motion:reduce){figure::before{animation:none}}
h1{font-size:clamp(1.8rem,7vw,3.5rem);line-height:1;letter-spacing:-.04em;overflow-wrap:anywhere}
button{color:#151118;background:#c9acff;border:none;border-radius:3rem;width:100%;
padding:1em;font:inherit;font-weight:700}p{color:#d1c9d9}small{display:block;margin-top:1rem}
main{width:min(100%,55rem);display:grid;gap:1.25rem;align-items:center}
section,details{min-width:0}section{width:min(100%,26rem);margin:auto}
details{padding:1.2rem;background:#302b38;border-radius:1.3rem;overflow-wrap:anywhere}
summary{cursor:pointer;font-weight:700;color:#d7beff;padding:.3rem}
summary:focus-visible,button:focus-visible{outline:3px solid #ff996f;outline-offset:3px}
h2{font-size:1.6rem;letter-spacing:-.035em;margin:.5rem 0}
details small{text-transform:uppercase;letter-spacing:.12em;color:#ffae8b;font-size:.72rem}
progress{width:100%;accent-color:#c9acff;height:.55rem;display:block;margin:.7rem 0}
#link-clock,#resync{background:transparent;color:#d7beff;border:1px solid #71637c;padding:.65em;width:auto;font-size:.9rem}
#auto-clock:not([hidden]){display:block;font-size:.9rem;margin:.85rem 0;padding:.6rem;cursor:pointer}
#clock-enabled{accent-color:#d7beff;vertical-align:middle}
#lag{font-size:.86rem;margin:1em 0;color:#e4cfff}
#clock,#lag{font-variant-numeric:tabular-nums}details p{margin:.4rem 0}
@media(min-width:46rem){main:has(details:not([hidden])){grid-template-columns:1.1fr 1fr}
main:has(details[hidden]){max-width:32rem}}

/* A shared occasion palette. Keep text, focus rings and artwork intact. */
html[data-occasion="winter"] { --festive:#99e7cc; --foil:#ffab9c; --evergreen:#14362f }
html[data-occasion="lights"] { --festive:#ffe094; --foil:#ffac66; --evergreen:#39263c }
html[data-occasion="colour"] { --festive:#ffd18b; --foil:#ea92ec; --evergreen:#37225b }
html[data-occasion="spring"] { --festive:#b6ecc0; --foil:#ffb7d7; --evergreen:#192f3d }
html[data-occasion="festival"] { --festive:#b4e3ff; --foil:#fad493; --evergreen:#252442 }
html[data-occasion]:not([data-occasion=""]) {
  --garland:radial-gradient(circle at 12px 7px,var(--foil) 1.5px,transparent 2px) 0 0/56px 18px repeat-x,
    radial-gradient(circle at 34px 12px,var(--festive) 1px,transparent 1.7px) 0 0/56px 18px repeat-x,
    linear-gradient(108deg,var(--evergreen),#141920 76%);
}

html[data-occasion]:not([data-occasion=""]) main{background:var(--garland);border:1px solid var(--festive)}
html[data-occasion]:not([data-occasion=""]) figure{box-shadow:9px 9px var(--foil)}
html[data-occasion]:not([data-occasion=""]) strong{color:var(--festive)}
html[data-occasion]:not([data-occasion=""]) :is(progress,input){accent-color:var(--festive)}
html[data-occasion]:not([data-occasion=""]) button{border:1px solid var(--festive)}
html[data-occasion="winter"] strong:after{content:"\\2744";color:var(--foil)}
</style><link rel="stylesheet" href="./device.css"><main><section><strong>MARIANA &nbsp; / &nbsp; LIVE</strong><figure aria-hidden="true"></figure>
<h1>Listening room</h1><p role="status">Checking the room...</p><div id="guest-output"><button disabled>Tune in</button></div><div id="regional-theme"></div>
<p id="lag"></p><button type="button" id="resync" hidden>Re-sync</button>
<button id="link-clock" hidden>Link timing to Flow</button>
<p id="link-note" role="status" hidden></p>
<label id="auto-clock" hidden><input id="clock-enabled" type="checkbox" checked> Sync lyrics in Flow on this browser</label>
<small>Listen only &middot; No account required</small></section>
<details hidden open><summary>Media info</summary><small id="phase"></small>
<h2 id="title"></h2><p id="artist"></p><p id="album"></p>
<progress aria-label="Track progress" hidden></progress><p id="clock"></p>
<div hidden><small>Previous in queue</small><p id="previous"></p></div>
<div hidden><small>Next in queue</small><p id="next"></p></div></details></main><script src="./region.js"></script><script src="./programme.js"></script><script src="./listen.js"></script></html>"""
SCRIPT = b"""
const btn=document.querySelector('button'), msg=document.querySelector('p');
if(globalThis.MarianaProgramme) {
  const label=globalThis.MarianaProgramme.panel(document.getElementById('guest-output'),btn,'This device');
  label.textContent='Listen only';
}
let owner=null;
async function get(path, audio=false, cancel){
  const headers={};
  // The listening tab only sends a timing header for an explicit code link.
  if(audio && owner?.sync)shareClock(owner);
  if(audio && pairing && owner?.sync){
    const point=audible(owner);
    const value=point==null ? 0 : Math.round(1000*(owner.host+now()-point));
    headers['X-Mariana-Timing']=pairing+'-'+(value>0 && value<=30000 ? value : 0);
  }
  const r=await fetch('./'+path,{headers,cache:'no-store',credentials:'omit',redirect:'error',
    signal:cancel && AbortSignal.any ? AbortSignal.any([cancel,AbortSignal.timeout(4500)]) : AbortSignal.timeout(4500)});
  if(!r.ok) throw Object.assign(Error('Offline'),{status:r.status});
  if(audio)return r.arrayBuffer();
  const state=await r.json();
  if(!state || typeof state.name!=='string')throw Error('Invalid room response');
  return state;
}
const panel=document.querySelector('details');
function clock(s){return Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');}
function display(data){
  if(!panel)return;
  panel.hidden=!data?.title;
  const item=data||{};
  for(const field of ['title','artist','album','previous','next']){
    const el=document.querySelector('#'+field);
    el.textContent=item[field]||'';
    if(field==='previous'||field==='next')el.parentElement.hidden=!item[field];
  }
  document.querySelector('#phase').textContent=[item.state,item.source].filter(Boolean).join(' / ');
  const meter=document.querySelector('progress');
  meter.hidden=!item.duration;
  meter.max=item.duration||1;
  meter.value=Math.min(meter.max,item.position||0);
  document.querySelector('#clock').textContent=item.title?
    clock(item.position||0)+(item.duration?' / '+clock(item.duration):' elapsed'):'';
}
const again=document.querySelector('#resync'), delay=document.querySelector('#lag');
const now=()=> (globalThis.performance?.now() ?? Date.now())/1000;
let reading=false, page=0, pairing='';
const link=document.querySelector('#link-clock'), note=document.querySelector('#link-note');
function unlink(){
  pairing='';
  if(link)link.textContent='Link timing to Flow';
  if(note){ note.hidden=true; note.textContent=''; }
}
if(link && note)link.onclick=()=>{
  if(pairing || !owner){unlink();return;}
  const values=crypto.getRandomValues(new Uint32Array(3));
  const code=String(10000000+values[0]%90000000);
  pairing=code+'-'+Array.from(values.slice(1),v=>v.toString(16).padStart(8,'0')).join('');
  link.textContent='Stop sharing timing';
  note.hidden=false;
  note.textContent='Enter '+code+' in Flow lyrics on this device. Sharing only the playback delay with the host.';
};
function audible(run) {
  if(run.origin==null || run.ctx.state==='suspended' || run.ctx.state==='interrupted')return null;
  // Prefer the browser's estimate of the frame at the output device. Some
  // browsers return zero timestamps until the first buffer actually plays.
  const stamp=run.ctx.getOutputTimestamp?.();
  const elapsed=now()-stamp?.performanceTime/1000;
  let position=run.ctx.currentTime-run.latency;
  if(stamp?.contextTime>0 && elapsed>=0 && elapsed<.25){
    const actual=stamp.contextTime+elapsed;
    if(actual<=run.ctx.currentTime+.01 && actual>=run.ctx.currentTime-1)position=actual;
  }
  if(position<run.begin || position>=run.end)return null;
  return run.origin+position;
}
// Same-origin tabs can compare the output and room clocks. The room ID is
// independent of the invitation, listener path, credentials and recording.
const autoLabel=document.querySelector('#auto-clock'), autoBox=document.querySelector('#clock-enabled');
let channel, channelId, sender, lastSent=-Infinity;
function closeClock(){
  if(channel){
    try{channel.postMessage({sender,ended:true});channel.close();}catch{}
  }
  channel=channelId=undefined;
  lastSent=-Infinity;
}
function shareClock(run){
  if(owner!==run || !run.timingRoom || !autoBox?.checked || !globalThis.BroadcastChannel)return;
  try{
    if(channelId!==run.timingRoom){
      closeClock();
      sender=crypto.getRandomValues(new Uint32Array(2)).join('-');
      channel=new BroadcastChannel('mariana.delay.'+run.timingRoom);
      channelId=run.timingRoom;
    }
    if(now()-lastSent<.05)return;
    const point=audible(run), ms=point==null?0:Math.round((run.host+now()-point)*1000);
    if(Number.isInteger(ms)&&ms>=0&&ms<=30000){
      // Absolute decoded programme time avoids using the relay round trip
      // as a proxy for what this device is hearing. Keep it in the browser.
      const frameMs=point==null?null:Math.round(point*1000);
      channel.postMessage({sender,ms,frameMs,at:Date.now()});
      lastSent=now();
    }
  }catch{closeClock();}
}
if(autoBox)autoBox.onchange=()=>{if(!autoBox.checked)closeClock();else if(owner)shareClock(owner);};
function titleAt(timeline, point) {
  let entry;
  for(const row of timeline||[])if(row.at<=point)entry=row;
  if(!entry?.media?.title)return null;
  const item=entry.media;
  const playing=['playing','crossfading'].includes(item.state);
  const elapsed=playing ? (point-entry.at)*entry.rate : 0;
  return {...item,position:Math.min(item.duration||Infinity,(item.position||0)+elapsed)};
}
function paint(run) {
  if(owner!==run || !run.sync)return;
  shareClock(run);
  const point=audible(run);
  if(point==null){
    display(null);
    if(delay)delay.textContent='';
    document.body.classList.remove('on');
    msg.textContent=run.ctx.state==='suspended'?'Audio suspended. Tap Re-sync.':'Buffering...';
    return;
  }
  display(titleAt(run.timeline,point));
  const behind=run.host+now()-point;
  if(delay)delay.textContent='Estimated delay from host: '+Math.max(0,behind).toFixed(1)+' s'+
    (run.extra>.01?' (extra buffering)':'');
  msg.textContent='Listening live';
  document.body.classList.add('on');
}
async function info(run) {
  const started=now(), ticket=++page;
  const state=await get('state');
  if(ticket!==page || run!==owner)return;
  document.querySelector('h1').textContent=state.name;
  if(document.documentElement&&!globalThis.MarianaRegion)document.documentElement.dataset.occasion=state.occasion||'';
  if(!run){ display(state.media); return state; }
  const sample=state.sync, half=Math.min(.6,(now()-started)/2);
  if(!sample || !Number.isFinite(sample.head)) throw Error('Missing room clock');
  const host=sample.head+half-now();
  if(run.sync && run.sync.revision!==sample.revision){
    restart(run);
    return;
  }
  // The status route and audio travel independently. A noisy clock sample
  // can adjust the displayed delay but cannot discard playable audio.
  if(!run.sync || run.origin==null){
    run.host=host;
    run.estimates=[host];
  }else if(half<.45){
    run.estimates.push(host);
    if(run.estimates.length>5)run.estimates.shift();
    const sorted=[...run.estimates].sort((a,b)=>a-b);
    const median=sorted[Math.floor((sorted.length-1)/2)];
    run.host+=Math.max(-.12,Math.min(.12,median-run.host));
  }
  run.sync=sample;
  run.timingRoom=state.timingRoom;
  if(autoLabel)autoLabel.hidden=!run.timingRoom||!globalThis.BroadcastChannel;
  run.timeline=state.timeline;
  paint(run);
  return state;
}
function clearRun(run) {
  closeClock();
  if(autoLabel)autoLabel.hidden=true;
  run.abort.abort();
  const time=run.ctx.currentTime;
  if(run.bus){
    run.bus.gain.setValueAtTime(1,time);
    run.bus.gain.linearRampToValueAtTime(0,time+.008);
  }
  for(const node of run.nodes) { try { node.stop(time+.009); } catch {} }
  run.reserve=[];
  if(run.bus && !run.nodes.size)run.bus.disconnect();
  run.timeline=null;
  if(delay)delay.textContent='';
  display(null);
  document.body.classList.remove('on');
}
function stop(text){
  page++;
  if(owner){
    clearRun(owner);
    void owner.ctx.close();
  }
  owner=null;
  unlink();
  if(link)link.hidden=true;
  if(again)again.hidden=true;
  btn.textContent='Tune in';
  msg.textContent=text;
}
const unavailable='Room unreachable. Try Tune in again. If that fails, ask the host to check live status and send a new room link.';
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
// Twenty 24 ms MP3 frames, with five frames from each neighbour for decoding.
const PACKET=384*20, GUARD=384*5, PART=.48;
async function decodeBlock(ctx, prefix, current, following) {
  const bytes = new Uint8Array(PACKET + 2 * GUARD);
  bytes.set(prefix);
  bytes.set(current, GUARD);
  bytes.set(following.subarray(0, GUARD), GUARD + PACKET);
  const decoded = await ctx.decodeAudioData(bytes.buffer);
  const frames = Math.round(decoded.sampleRate * PART);
  const start = decoded.length - Math.round(decoded.sampleRate * .12) - frames;
  if (start < 0 || start > frames) throw Error('Incomplete sound');
  const buffer = ctx.createBuffer(decoded.numberOfChannels, frames, decoded.sampleRate);
  for (let c = 0; c < decoded.numberOfChannels; c++) {
    buffer.copyToChannel(decoded.getChannelData(c).subarray(start, start + frames), c);
  }
  return buffer;
}
// Give only the exposed edges a short fade. A contiguous successor cancels
// the pending fade before it starts, so packet boundaries stay sample-aligned.
function playBlock(run,buffer,at,skip,edge){
  const {ctx}=run;
  const node=ctx.createBufferSource();
  node.buffer=buffer;
  const end=at+buffer.duration-skip;
  if(run.bus){
    const level=ctx.createGain(), gain=level.gain;
    if(!edge && run.tail)run.tail.gain.cancelScheduledValues(run.tail.fade);
    if(edge){
      gain.setValueAtTime(0,at);
      gain.linearRampToValueAtTime(1,at+Math.min(.008,(end-at)/3));
    }
    const fade=end-Math.min(.008,(end-at)/3);
    gain.setValueAtTime(1,fade);
    gain.linearRampToValueAtTime(0,end);
    run.tail={gain,fade};
    node.connect(level);
    level.connect(run.bus);
  }else node.connect(ctx.destination);
  run.nodes.add(node);
  node.onended=()=>{
    run.nodes.delete(node);
    if(run.bus && run.abort.signal.aborted && !run.nodes.size)run.bus.disconnect();
  };
  node.start(at,skip);
  run.end=end;
}
function schedule(run, buffer, start, latestEnd) {
  const {ctx,sync}=run;
  const time=ctx.currentTime, head=run.host+now()+run.latency;
  if(start+buffer.duration<=sync.cut+.003)return;
  if(run.origin!=null && run.end>=time+.012){
    playBlock(run,buffer,run.end,0,false);
    return;
  }
  if(run.origin!=null && !run.reserve.length){
    if(time-run.end>2.5 && now()-run.lastRejoin>10){
      // A long suspension can outlive the server cache. Rejoin only once
      // and require real decoded audio before restarting the output.
      run.lastRejoin=now();
      restart(run,false,false,true);
      return;
    }
    run.starves=now()-run.lastStarve<30 ? Math.min(3,run.starves+1) : 1;
    run.lastStarve=now();
    run.minimum=run.starves*2;
  }
  if(run.minimum){
    // An expired stream can rejoin just after a seek. Do not put the
    // pre-seek part of a straddling block back into the reserve.
    if(start<sync.cut)return;
    // Never unmute a single late packet. A repeat outage needs a wider
    // contiguous buffer, even if the fetches arrive one at a time.
    run.reserve.push({buffer,start});
    if(run.reserve.length<run.minimum)return;
    const first=run.reserve[0].start;
    const lead=run.starves>=2 ? .65 : .4;
    const at=time+lead;
    run.extra=Math.min(6,Math.max(run.extra+.48,head-first-sync.target+lead));
    run.origin=first-at;
    run.begin=at;
    run.end=at;
    for(const block of run.reserve)playBlock(run,block.buffer,run.end,0,block===run.reserve[0]);
    run.reserve=[];
    run.minimum=0;
    return;
  }
  // The initial join targets the live clock. Never steer a playing stream
  // to chase polling jitter or to adjust the timing of the displayed lyrics.
  const slack=latestEnd+sync.target+run.extra-head;
  if(slack<.16)run.extra=Math.min(6,Math.max(run.extra,head-latestEnd-sync.target+.85));
  const due=time+start+sync.target+run.extra-head;
  const skip=Math.max(0,sync.cut-start,time+.06-due);
  if(skip>=buffer.duration-.003)return;
  const at=due+skip;
  run.origin=start+skip-at;
  run.begin=at;
  playBlock(run,buffer,at,skip,true);
}
async function listen(run) {
  const {ctx}=run;
  await ctx.resume();
  if(owner!==run)return;
  let next=0, failures=0, prefix=null, current=null;
  while(owner===run) {
    try {
      if(!next){
        const state=await info(run);
        if(owner!==run)return;
        if(!state)continue;
        // Request a preceding block for decoder context, then trim to the
        // target timestamp after network transfer and decode have finished.
        const first=Math.max(run.sync.cut,run.sync.head-run.sync.target-run.extra);
        next=Math.max(state.first,Math.floor(first/PART),1);
        next=Math.min(next,state.last+1);
      }
      if(ctx.state==='suspended'){ await wait(250); continue; }
      const data=new Uint8Array(await get(next+'.mp3?v='+run.sync.revision,true,run.abort.signal));
      if(owner!==run)return;
      if(!data.length || data.length%PACKET || data.length>6*PACKET)throw Error('Incomplete block');
      const latestEnd=(next+data.length/PACKET-2)*PART;
      for(let i=0;i<data.length;i+=PACKET) {
        const packet=data.subarray(i,i+PACKET);
        if(prefix && current){
          const block=await decodeBlock(ctx,prefix,current,packet);
          if(owner!==run)return;
          schedule(run,block,(next-2)*PART,latestEnd);
          if(owner!==run)return;
        }
        if(current)prefix=current.slice(-GUARD);
        current=packet;
        next++;
      }
      failures=0;
      run.retries=0;
    } catch(error) {
      if(owner!==run)return;
      if(error.status===409 || error.status===404){
        // A relay page alone is not evidence of a seek or expired block.
        // Confirm against a fresh room clock before cutting any audio.
        const state=await info(run).catch(()=>null);
        if(owner!==run)return;
        if(state && next && next<state.first){restart(run,true);return;}
      }
      // A run of fast 5xx responses can otherwise end listening in five
      // seconds. Bound retries and keep the existing context and timing.
      if(++failures>=12 || error.status===403){stop(unavailable);return;}
      if(run.end<=ctx.currentTime)msg.textContent='Reconnecting...';
      await wait(Math.min(5000,350*2**(failures-1)));
      if(owner!==run)return;
    }
  }
}
function restart(previous,missing=false,manual=false,drained=false){
  if(previous!==owner)return;
  const ctx=previous?.ctx ?? new (window.AudioContext||window.webkitAudioContext)();
  if(previous)clearRun(previous);
  page++;
  const retries=missing ? previous.retries+1 : 0;
  if(retries>2){stop(unavailable);return;}
  const resets=manual ? [] : (previous?.resets??[]).filter(t=>now()-t<6);
  if(previous && !manual)resets.push(now());
  const run=owner={ctx,retries,resets,abort:new AbortController(),nodes:new Set(),end:0,
                   extra:manual?0:(previous?.extra??0),lastRejoin:manual?-Infinity:(previous?.lastRejoin??-Infinity),
                   latency:Math.max(0,Math.min(.5,ctx.outputLatency || ctx.baseLatency || 0))};
  run.bus=ctx.createGain?.();
  run.bus?.connect(ctx.destination);
  run.reserve=[];
  run.minimum=drained || missing ? 3 : 0;
  run.starves=run.minimum ? 1 : 0;
  run.lastStarve=run.minimum ? now() : -Infinity;
  display(null);
  btn.textContent='Stop listening';
  if(link)link.hidden=!globalThis.crypto?.getRandomValues;
  if(again)again.hidden=false;
  // Coalesce rapid transport changes. Use the most recent revision when the
  // host settles. Stop and manual re-sync invalidate any pending join.
  const settle=resets.length>=3;
  msg.textContent=settle?'Waiting for host playback...':manual?'Re-syncing to host...':'Buffering...';
  const begin=()=>{
    if(run===owner)listen(run).catch(()=>{if(run===owner)stop('Audio unavailable. Try again.');});
  };
  if(settle)setTimeout(begin,1500);else begin();
}
btn.onclick=()=>{
  if(owner){stop('Stopped. Tune in to return to live audio.');return;}
  try { restart(null); } catch { stop('Try a browser with Web Audio.'); }
};
if(again)again.onclick=()=>{if(owner)restart(owner,false,true);};
let unavailableAtJoin=false;
info(null).then(()=>msg.textContent='Ready to listen').catch(()=>{
  unavailableAtJoin=true;
  msg.textContent=unavailable;
}).finally(()=>btn.disabled=false);
if(panel){
  setInterval(()=>{
    if(!owner || !owner.sync)return;
    if(document.hidden)shareClock(owner);
    else paint(owner);
  },60);
  setInterval(async()=>{
    if(reading||(document.hidden && !pairing)||(owner && !owner.sync))return;
    reading=true;
    const run=owner;
    try{
      const state=await info(run);
      if(!run && !owner && state && unavailableAtJoin){
        msg.textContent='Ready to listen';
        unavailableAtJoin=false;
      }
    }catch{
      if(owner===run){
        // A failed metadata request must not terminate healthy audio.
        if(run)run.timeline=null;
        else { unavailableAtJoin=true; msg.textContent=unavailable; }
        display(null);
      }
    }finally{reading=false;}
  },1100);
}
document.addEventListener?.('visibilitychange',()=>{
  if(owner && !document.hidden && owner.ctx.state!=='suspended'){
    const run=owner;
    if(run.end && !run.reserve.length && run.ctx.currentTime-run.end>2.5) restart(run,false,false,true);
    else if(run.sync && !reading)void info(run).catch(()=>{});
  }
});
addEventListener('pagehide',()=>{stop('Stopped.');display(null);});
"""


class RelayHealth:
    """Check a managed public route from the host, independently of device grants."""

    def __init__(self):
        self.path = self.probe_path()
        self.marker = secrets.token_hex(16).encode("ascii")
        self.result = ""
        self.checked = 0.

    @staticmethod
    def probe_path():
        return "/.well-known/mariana-check/" + secrets.token_urlsafe(16)

    @property
    def warning(self):
        return bool(self.result and self.result != "OK")

    def describe(self):
        if not self.result:
            return "Public route check pending."
        age = max(0, int(time.monotonic() - self.checked))
        return f"Route check from host · {self.result} · {age}s ago."

    def check(self, host):
        # Only a host captured from the managed relay's announcement. No room
        # URL, invitation, cookies, device credentials, redirects or proxy config.
        if not any(re.fullmatch(pattern, host) for _, pattern in _PROVIDER.values()):
            return "unexpected relay address"
        client = http.client.HTTPSConnection(host, timeout=4)
        try:
            client.request("GET", self.path, headers={"Cache-Control": "no-cache"})
            response = client.getresponse()
            if response.status not in {200, 404}:
                return f"HTTP {response.status}"
            data = response.read(len(self.marker) + 1)
            if data.lower().lstrip().startswith(b"no matching"):
                return "unexpected reply (no matching relay domain)"
            if response.status != 200:
                return f"HTTP {response.status}"
            if data != self.marker:
                return "unexpected relay reply"
            return "OK"
        except ssl.SSLCertVerificationError:
            if os.name == "nt":
                return self.windows_check(host)
            return "TLS check failed"
        except ssl.SSLError:
            return "TLS check failed"
        except socket.gaierror:
            return "DNS lookup failed"
        except (OSError, http.client.HTTPException):
            return "no response"
        finally:
            client.close()

    def windows_check(self, host):
        # Use Windows certificate trust when Python cannot build the certificate chain.
        root = os.environ.get("SYSTEMROOT")
        if not root:
            return "TLS check failed"
        curl = os.path.join(root, "System32", "curl.exe")
        try:
            result = subprocess.run([curl, "--disable", "--silent", "--proto", "=https", "--noproxy", "*",
                                     "--max-time", "5", "--max-filesize", "256", "--write-out", "%{http_code}",
                                     f"https://{host}{self.path}"], timeout=6, capture_output=True,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            return "TLS check failed"
        if result.returncode:
            return "TLS check failed"
        return "OK" if result.stdout == self.marker + b"200" else "unexpected relay reply"

    def verify(self, url, ended, done):
        host = urlsplit(url).hostname or ""
        # Require two consecutive matches, with different paths and responses.
        # A client can print a domain before the upstream routing table is ready.
        matched = False
        for wait in (0, .4, .8, 1.6, 2.4):
            if ended.wait(wait) or done.is_set():
                raise ValueError("relay stopped")
            self.path = self.probe_path()
            self.marker = secrets.token_hex(16).encode("ascii")
            self.result = self.check(host)
            self.checked = time.monotonic()
            if self.result == "OK" and matched:
                return
            matched = self.result == "OK"
            if self.result in {"unexpected relay address", "TLS check failed", "no response"}:
                break
        raise ValueError("route did not stabilize" if matched else self.result)

    def start(self, url, done):
        host = urlsplit(url).hostname or ""

        def watch():
            if self.checked and done.wait(30):
                return
            while not done.is_set():
                path = self.path
                result = self.check(host)
                if path == self.path:
                    self.result = result
                    self.checked = time.monotonic()
                if done.wait(30):
                    return

        threading.Thread(target=watch, name="Mariana link check", daemon=True).start()


class _Server(ThreadingHTTPServer):
    relay: _Tunnel | None = None
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, *args):
        self.slots = threading.BoundedSemaphore(32)
        super().__init__(*args)

    def process_request(self, request, client_address):
        if not self.slots.acquire(False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, *args):
        try:
            super().process_request_thread(*args)
        finally:
            self.slots.release()


def _handler(room):
    class Listener(BaseHTTPRequestHandler):
        timeout = 5

        def log_message(self, *args):
            pass

        def do_GET(self):
            _listen(self, room)

    return Listener


def _listen(self, room):
    with suppress(ConnectionError, TimeoutError):
        _serve_listener(self, room)


def _serve_listener(self, room):
    request = urlsplit(self.path)
    path = request.path
    if not room.done.is_set() and self.path == room.health.path and room.tunnel is not None:
        return _marker(self, room.health)
    if room.done.is_set() or not path.startswith(room.prefix):
        return self.send_error(404)
    key = path[len(room.prefix):]
    if key == "":
        mime, data = "text/html; charset=utf-8", PAGE
    elif key == "occasion":
        from .occasions import device_calendar

        mime, data = "application/json", json.dumps(device_calendar(request.query, self.headers)).encode()
    elif key in {"programme.js", "region.js", "device.css"}:
        from .paths import runtime_paths

        mime = "text/css" if key == "device.css" else "text/javascript"
        data = runtime_paths().resource("web", "player", key).read_bytes()
    elif key == "listen.js":
        mime, data = "text/javascript", SCRIPT
    elif key == "state":
        data = json.dumps(room.state()).encode()
        mime = "application/json"
    elif re.fullmatch(r"[1-9][0-9]{0,10}\.mp3", key):
        wanted = int(key[:-4])
        version = re.fullmatch(r"v=([0-9]{1,15})", request.query)
        if request.query and not version:
            return self.send_error(400)
        status, data = room.packets(wanted, int(version[1]) if version else None)
        if status != 200:
            return self.send_error(status)
        report = self.headers.get("X-Mariana-Timing")
        if report and version:
            room.note_delay(report, int(version[1]))
        mime = "audio/mpeg"
    else:
        return self.send_error(404)
    self.send_response(200)
    self.send_header("Content-Type", mime)
    self.send_header("Content-Length", str(len(data)))
    self.send_header("Cache-Control", "no-store")
    self.send_header("X-Robots-Tag", "noindex, nofollow")
    self.send_header("Referrer-Policy", "no-referrer")
    self.send_header("X-Content-Type-Options", "nosniff")
    self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                     "style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
    self.end_headers()
    self.wfile.write(data)



def _kill(process):
    if process is None:
        return
    if process.poll() is None:
        with suppress(OSError, subprocess.TimeoutExpired):
            if os.name == "nt":
                subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                               capture_output=True, timeout=4, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                os.killpg(process.pid, signal.SIGTERM)
        with suppress(OSError, subprocess.TimeoutExpired):
            process.wait(timeout=2)
        if process.poll() is None:
            with suppress(OSError):
                process.kill()
                process.wait()
    for pipe in (process.stdin, process.stdout):
        if pipe:
            with suppress(OSError):
                pipe.close()


def _spawn(args, *, reader=False):
    env = os.environ.copy()
    if reader:
        # Node may prefer ::1, while the room intentionally binds only IPv4 loopback.
        env["NODE_OPTIONS"] = "--dns-result-order=ipv4first"
    return subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL if reader else subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT if reader else subprocess.DEVNULL,
                            start_new_session=os.name != "nt", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


_PROVIDER = {
    "tmole": ("Tunnelmole", r"[a-z0-9-]{1,63}\.tunnelmole\.(?:net|com)"),
    "cloudflared": ("Cloudflare", r"[a-z0-9-]{1,63}\.trycloudflare\.com"),
}


def _providers():
    choice = os.environ.get("MARIANA_RELAY", "auto").strip().lower()
    if choice not in {*_PROVIDER, "auto"}:
        raise ValueError("Choose tmole, cloudflared or auto for MARIANA_RELAY.")
    names = ("cloudflared", "tmole") if choice == "auto" else (choice,)
    paths = []
    for name in names:
        path = relay_setup.client() if name == "cloudflared" else shutil.which(name)
        if path:
            paths.append((name, path))
    if not paths:
        raise ValueError("Missing public relay. Run tools setup for cloudflared or install Tunnelmole (tmole).")
    return paths


class _RouteHandler(BaseHTTPRequestHandler):
    """Dispatch directly to the two native handlers. Never proxy a client-supplied target."""

    timeout = 5

    def log_message(self, *args):
        pass

    def do_GET(self):
        server = self.server
        if not isinstance(server, _Server):
            return self.send_error(503)
        tunnel = server.relay
        if not tunnel or tunnel.ended.is_set() or not tunnel.origin:
            return self.send_error(503)
        port = server.server_port
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or hosts[0].lower() not in {
            tunnel.origin[8:], f"127.0.0.1:{port}", f"localhost:{port}",
        }:
            return self.send_error(403)
        # Only expose a random marker while verifying the public route.
        for key, owner in tunnel.routes.copy().items():
            if owner.done.is_set():
                continue
            if self.path == owner.health.path and self.command == "GET":
                return _marker(self, owner.health)
            if key not in tunnel.confirmed:
                continue
            if key == "live" and self.path.startswith(owner.prefix) and self.command == "GET":
                return _listen(self, owner)
            if key == "web" and not self.path.startswith(("/r/", "/.well-known/")):
                return owner.handle(self)
        return self.send_error(404)

    do_POST = do_GET


def _marker(request, health):
    request.send_response(200)
    request.send_header("Content-Type", "text/plain")
    request.send_header("Cache-Control", "no-store")
    request.send_header("Content-Length", str(len(health.marker)))
    request.end_headers()
    request.wfile.write(health.marker)


class _Tunnel:
    def __init__(self, name):
        self.name = name
        self.server = _Server(("127.0.0.1", 0), _RouteHandler)
        self.server.relay = self
        self.origin = ""
        self.explanation = ""
        self.ready = threading.Event()
        self.ended = threading.Event()
        self.process: subprocess.Popen | None = None
        self.routes: dict = {}
        self.confirmed: set[str] = set()
        self.thread = threading.Thread(target=self.server.serve_forever, args=(.1,), daemon=True)

    def read(self, pipe):
        pattern = re.compile(r"https://(" + _PROVIDER[self.name][1] + r")(?=[\s/]|$)", re.I)
        try:
            for raw in pipe:
                line = re.sub(rb"\x1b\[[0-9;]*m", b"", raw).decode("ascii", "replace")
                match = pattern.search(line)
                if match and not self.origin:
                    self.origin = match[0].lower()
                    self.ready.set()
                elif "concurrent" in line.lower() and not self.origin:
                    self.explanation = "relay reports a concurrent connection limit"
                    self.ready.set()
        except (OSError, ValueError):
            pass
        finally:
            if not self.ended.is_set():
                paired = self.routes.copy()
                confirmed = self.confirmed.copy()
                self.ended.set()
                for key, owner in paired.items():
                    if not owner.done.is_set() and key in confirmed:
                        if key == "live":
                            owner.error = "Public relay disconnected. Start a new room with live start and share the new link."
                        else:
                            owner.failure = "Web relay disconnected. Run web session --public and share the new invitation."
                        owner.done.set()
            self.ready.set()

    def launch(self, path):
        port = self.server.server_port
        args = ([path, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"]
                if self.name == "cloudflared" else [path, str(port)])
        self.thread.start()
        process = _spawn(args, reader=True)
        self.process = process
        threading.Thread(target=self.read, args=(process.stdout,), daemon=True).start()
        if not self.ready.wait(18) or not self.origin or self.ended.is_set():
            raise ValueError(self.explanation or "no active HTTPS address")

    def close(self):
        self.ended.set()
        if self.thread.is_alive():
            self.server.shutdown()
            self.thread.join(1)
        self.server.server_close()
        _kill(self.process)
        self.server.relay = None
        self.routes.clear()
        self.confirmed.clear()


class _PublicRoutes:
    """One managed HTTPS process per player. Keep room and device lifetimes independent."""

    def __init__(self):
        self.lock = threading.Lock()
        self.tunnel: _Tunnel | None = None

    def attach(self, key, owner):
        with self.lock:
            active = self.tunnel
            if active and active.ended.is_set():
                active.close()
                self.tunnel = active = None
            if active and key in active.routes:
                raise ValueError("This public route is already running.")
            errors = []
            choices = [(active.name, "")] if active else _providers()
            if not active and len(choices) == 1:
                choices *= 2
            for name, path in choices:
                link = active or _Tunnel(name)
                label = _PROVIDER[name][0]
                keep = False
                try:
                    if not active:
                        link.launch(path)
                    link.routes[key] = owner
                    owner.health.verify(link.origin, link.ended, owner.done)
                    owner.origin = link.origin
                    owner.tunnel = link
                    link.confirmed.add(key)
                    if link.ended.is_set() or owner.done.is_set():
                        raise ValueError("relay disconnected during verification")
                    owner.health.start(link.origin, owner.done)
                    self.tunnel = link
                    keep = True
                    return link.origin
                except OSError:
                    errors.append(label + " could not start")
                except ValueError as exc:
                    errors.append(f"{label} · {exc}")
                finally:
                    if not keep:
                        link.confirmed.discard(key)
                        link.routes.pop(key, None)
                        owner.tunnel = None
                        owner.origin = ""
                        if not active:
                            link.close()
                if owner.done.is_set() or (link.explanation and len(set(choices)) == 1):
                    break
            detail = " / ".join(errors)
            hint = ("The existing route was left alone. Check live status or web status."
                    if active else "Check host connectivity and the selected relay.")
            raise ValueError(f"No verified public link. {detail}. {hint}")

    def detach(self, key, owner):
        with self.lock:
            link = self.tunnel
            if link and link.routes.get(key) is owner:
                link.confirmed.discard(key)
                del link.routes[key]
                if not link.routes:
                    self.tunnel = None
                    link.close()
            owner.tunnel = None


PUBLIC_ROUTES = _PublicRoutes()


class _Room:
    def __init__(self, name, ring, *, projection=None, source=None, info=False, clock=None, occasion=None):
        self.occasion = occasion
        self.projection = projection
        self.info_enabled = info
        self.metadata = {}
        self.clock = clock
        self.frames_in = 0
        self.revision = 0
        self.cut = 0.0
        self.transition_at = 0.0
        self.last_clock: tuple | None = None
        self.changes = 0
        self.markers = deque(maxlen=20)
        self.delays: dict[str, tuple[str, float, int]] = {}
        self.tail_until = 0.0
        self.rack = RoomRack(source)
        self.fx_enabled = True
        self.name, self.ring = name, ring
        self.done = threading.Event()
        self.available = threading.Condition()
        self.audio = deque(maxlen=WINDOW)
        self.seq = 0
        self.timing_id = secrets.token_urlsafe(16)
        self.prefix = "/r/" + secrets.token_urlsafe(18) + "/"
        self.encoder: subprocess.Popen | None = None
        self.tunnel: _Tunnel | None = None
        self.origin = ""
        self.server: _Server | None = None
        self.url = ""
        self.health = RelayHealth()
        self.error = ""
        self.encoded = threading.Event()
        self.threads = []
        self.serving = False

    def worker(self, target):
        thread = threading.Thread(target=target, daemon=True, name="Mariana Live " + target.__name__)
        thread.start()
        self.threads.append(thread)

    def head(self):
        return (self.frames_in + CODEC_DELAY) / SAMPLE_RATE

    def state(self):
        theme = self.occasion() if self.occasion else ""
        with self.available:
            state: dict[str, object] = {"name": self.name, "first": self.seq - len(self.audio) + 1, "last": self.seq}
            if theme:
                state["occasion"] = theme
            state["sync"] = {"head": self.head(), "revision": self.revision, "cut": self.cut, "target": TARGET}
            if self.tunnel and self.clock:
                state["timingRoom"] = self.timing_id
            if self.info_enabled:
                if self.metadata:
                    state["media"] = self.metadata
                if self.markers:
                    state["timeline"] = list(self.markers)
            return state

    def packets(self, wanted, version):
        # Wake a waiting client on a transport change, even before the next MP3
        # frame arrives. Include contiguous backlog to recover in one round trip.
        with self.available:
            def changed():
                return version is not None and self.revision != version

            if wanted == self.seq + 1:
                self.available.wait_for(lambda: self.seq >= wanted or changed() or self.done.is_set(), timeout=3)
            if self.done.is_set():
                return 404, b""
            if changed():
                return 409, b""
            index = self.seq - wanted
            if index == -1:
                return 503, b""
            if not 0 <= index < len(self.audio):
                return 404, b""
            size = 1 if version is None else min(6, index + 1)
            return 200, b"".join(self.audio[i - 1 - index] for i in range(size))

    def note_delay(self, report: str, revision: int):
        """Ephemeral clock samples only. No controls, presence list or media identifiers."""
        parts = re.fullmatch(r"([0-9]{8})-([a-f0-9]{16})-([0-9]{1,5})", report)
        if not parts or int(parts[3]) > 30000:
            return
        code, owner, lag = parts.groups()
        with self.available:
            if revision != self.revision or self.done.is_set():
                return
            now = time.monotonic()
            self.delays = {k: row for k, row in self.delays.items() if now - row[1] < 5}
            previous = self.delays.get(code)
            if previous and previous[0] != owner:
                return
            if previous or len(self.delays) < 64:
                self.delays[code] = (owner, now, int(lag))

    def delay_for(self, code: str):
        with self.available:
            row = self.delays.get(code)
            if row and time.monotonic() - row[1] < 5 and not self.done.is_set():
                return row[2]
            self.delays.pop(code, None)
            return None

    def set_info(self, enabled):
        with self.available:
            self.changes += 1
            self.info_enabled = enabled
            self.metadata = {}
            self.markers.clear()

    def observe(self, snapshot):
        """Compare private playback occurrences. Only room-local numbers cross the wire."""
        playing = snapshot.state in {"playing", "crossfading"}
        speed = snapshot.playback_rate if playing else 0.0
        identity = (snapshot.session_id, snapshot.audio_clock_id)
        with self.available:
            at = self.head()
            previous = self.last_clock
            self.last_clock = (identity, at, snapshot.position, speed, snapshot.duration, snapshot.state)
            if previous is None:
                return True
            old, then, position, rate, duration, phase = previous
            expected = position + rate * (at - then)
            # Seeks replace the decoder clock, including sub-second seeks.
            # A busy encoder or delayed callback can skew two snapshots of
            # the same clock. Keep the queued sound across that jitter.
            tolerance = 3.0 if identity[1] and (speed or rate) else .45
            jump = abs(snapshot.position - expected) > tolerance
            # Fluctuating decoder readiness is not a transport seek. Audio
            # already queued in the listener is still valid across these edges.
            buffering = "buffering" in (phase, snapshot.state) and (rate > 0 or speed > 0)
            if old == identity and (rate == speed or buffering) and not jump:
                return phase != snapshot.state
            self.transition_at = at
            # Preserve the end of a naturally finished song, including a short
            # decoder handover. A seek within the same occurrence is a hard cut.
            near_end = bool(rate and duration and abs(duration - expected) < .35 * rate)
            if (old[0] != identity[0] or snapshot.state == "idle") and (near_end or phase == "crossfading"):
                self.tail_until = at + .65
                return True
            if at < self.tail_until and snapshot.state not in {"paused", "seeking"}:
                if playing:
                    self.tail_until = 0.0
                return True
            self.tail_until = 0.0
            self.revision += 1
            self.timing_id = secrets.token_urlsafe(16)
            self.delays.clear()
            self.cut = at
            self.markers.clear()
            self.metadata = {}
            self.available.notify_all()
            return True

    def refresh_info(self):
        # No database queries, locks or network operations on the sound callback.
        refresh = 0.0
        policy = -1
        while not self.done.is_set():
            try:
                snapshot = self.clock() if self.clock else None
                changed = self.observe(snapshot) if snapshot is not None else False
                now = time.monotonic()
                if self.projection and self.info_enabled and (changed or policy != self.changes or now >= refresh):
                    policy = self.changes
                    refresh = now + 1
                    at = self.head()
                    data = self.projection(snapshot) if self.clock else self.projection()
                    with self.available:
                        if policy == self.changes and self.info_enabled:
                            self.metadata = data
                            while self.markers and self.markers[0]["at"] < at - HISTORY_SECONDS:
                                self.markers.popleft()
                            rate = snapshot.playback_rate if snapshot is not None else 1.
                            self.markers.append({"at": at, "media": data, "rate": rate})
            except Exception:
                with self.available:
                    self.metadata = {}
                    self.markers.clear()
            self.done.wait(.08 if self.clock else 1)

    def feed(self):
        assert self.encoder is not None and self.encoder.stdin is not None
        # The audio device supplies the clock during playback. A callback
        # arriving a few ms late is not a missing 1024-frame audio block.
        # Keep the encoder alive when the device really is idle, including
        # before the first track starts. Account for timer jitter on Windows.
        silence = bytes(int(SAMPLE_RATE * .25) * FRAME_BYTES)
        idle_since = time.monotonic()
        try:
            while not self.done.is_set():
                block = self.ring.read(FEED_GRACE)
                if self.done.is_set():
                    break
                now = time.monotonic()
                if block:
                    idle_since = now
                    self.encoder.stdin.write(self.rack.process(block, self.fx_enabled))
                    self.frames_in += len(block) // FRAME_BYTES
                else:
                    frames = min(len(silence) // FRAME_BYTES, int((now - idle_since) * SAMPLE_RATE))
                    if frames > 0:
                        self.encoder.stdin.write(silence[:frames * FRAME_BYTES])
                        self.frames_in += frames
                        idle_since += frames / SAMPLE_RATE
        except (OSError, ValueError):
            pass

    def collect(self):
        assert self.encoder is not None and self.encoder.stdout is not None
        try:
            while not self.done.is_set():
                block = self.encoder.stdout.read(CHUNK)
                if len(block) != CHUNK or block[:2] != b"\xff\xfb":
                    break
                with self.available:
                    self.seq += 1
                    self.audio.append(block)
                    self.available.notify_all()
                self.encoded.set()
        finally:
            if not self.done.is_set():
                self.error = "Live encoder stopped. Check FFmpeg and libmp3lame."
                self.done.set()
            self.encoded.set()

    def open(self, ffmpeg, public):
        origin = os.environ.get("MARIANA_LIVE_ORIGIN", "").rstrip("/") if public else ""
        if origin and not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", origin):
            raise ValueError("Set MARIANA_LIVE_ORIGIN to your HTTPS origin without a path.")
        managed = public and not origin
        if managed:
            _providers()
        port = int(os.environ.get("MARIANA_LIVE_PORT", "48761")) if origin else 0
        if origin and not 1024 <= port <= 65535:
            raise ValueError("Choose a port from 1024 to 65535.")
        if not managed:
            self.server = _Server(("127.0.0.1", port), _handler(self))
        self.encoder = _spawn([ffmpeg, "-nostdin", "-loglevel", "error", "-probesize", "32", "-analyzeduration", "0",
                               "-f", "f32le", "-ar", "48000",
                               "-ac", "2", "-i", "pipe:0", "-c:a", "libmp3lame", "-b:a", "128k",
                               "-reservoir", "0", "-id3v2_version", "0", "-write_xing", "0",
                               "-flush_packets", "1", "-f", "mp3", "pipe:1"])
        if self.projection or self.clock:
            self.worker(self.refresh_info)
        self.worker(self.feed)
        self.worker(self.collect)
        if not self.encoded.wait(8) or self.done.is_set():
            raise ValueError(self.error or "Could not initialize the live encoder.")
        if managed:
            self.url = PUBLIC_ROUTES.attach("live", self) + self.prefix
        else:
            assert self.server is not None
            self.worker(self.server.serve_forever)
            self.serving = True
            self.url = (origin or f"http://127.0.0.1:{self.server.server_port}") + self.prefix

    def close(self):
        self.done.set()
        with self.available:
            self.available.notify_all()
        if self.server:
            if self.serving:
                self.server.shutdown()
            self.server.server_close()
        if self.tunnel is not None:
            PUBLIC_ROUTES.detach("live", self)
        _kill(self.encoder)
        for thread in self.threads:
            thread.join(timeout=1)
        with self.available:
            self.audio.clear()
            self.delays.clear()


class LiveRooms:
    def __init__(self, configured=None, ring_factory=None, *, projection=None, source=None, clock=None, occasion=None):
        self.occasion = occasion
        self.clock = clock
        self.projection = projection
        self.source = source
        self.configured = configured
        self.room: _Room | None = None
        self.lock = threading.RLock()
        self.ring_factory = ring_factory
        self.failure = ""

    def listener_delay(self, code: str):
        room = self.room
        return room.delay_for(code) if room and room.clock else None

    def listener_target(self):
        room = self.room
        if not room or room.done.is_set() or not room.clock:
            return None
        with room.available:
            head = room.head()
            target: dict[str, float | str] = {"delay": TARGET, "age": max(0., head - room.transition_at)}
            if room.tunnel:
                target["timingRoom"] = room.timing_id
                target["headMs"] = round(head * 1000)
            return target

    def _reap(self, room):
        room.done.wait()
        with self.lock:
            if self.room is room:
                self.failure = room.error
                self.close()

    def offer(self, samples, frames):
        room = self.room
        if room and not room.done.is_set():
            room.ring.write(samples, frames)

    def close(self):
        with self.lock:
            room, self.room = self.room, None
            if room:
                room.close()

    def command(self, args):
        action, *rest = args or ["status"]
        action = action.casefold()
        with self.lock:
            if self.room and self.room.done.is_set():
                error = self.room.error
                self.failure = error
                self.close()
                if action == "status":
                    return error or "Room ended."
            if action == "stop" and not rest:
                self.close()
                self.failure = ""
                return "Room closed. Listeners may hear a few buffered seconds."
            if action in {"info", "fx"}:
                if rest not in (["on"], ["off"]) or not self.room:
                    raise ValueError(f"Use live {action} on|off with an open room.")
                enabled = rest == ["on"]
                if action == "info":
                    self.room.set_info(enabled)
                else:
                    self.room.fx_enabled = enabled
                return f"Listener {action} {rest[0]}. Allow for buffering."
            if action in {"start", "local"}:
                if self.room:
                    raise ValueError("A room is already running. Use live status or live stop.")
                flags = [value for value in rest if value.startswith("--")]
                if len(flags) > 1 or any(flag not in {"--private", "--info"} for flag in flags):
                    raise ValueError("Choose --info or --private.")
                info = "--info" in flags or (not flags and action == "local")
                title = " ".join(word for word in rest if word not in flags).strip() or "Mariana Live"
                if len(title) > 80 or not title.isprintable():
                    raise ValueError("Use a printable room title of up to 80 characters.")
                ffmpeg = find_tool_executable("ffmpeg", self.configured)
                if not ffmpeg:
                    raise ValueError("FFmpeg is required. Run tools setup.")
                factory = self.ring_factory
                if not factory:
                    from .broadcast import ProgramRing
                    factory = ProgramRing
                room = _Room(title, factory(), projection=self.projection, source=self.source, info=info, clock=self.clock, occasion=self.occasion)
                try:
                    room.open(ffmpeg, action == "start")
                except BaseException as exc:
                    room.close()
                    if isinstance(exc, OSError):
                        raise ValueError("Could not start the live server, encoder or relay.") from exc
                    raise
                self.room = room
                self.failure = ""
                threading.Thread(target=self._reap, args=(room,), daemon=True, name="Mariana Live cleanup").start()
            elif action != "status" or rest:
                return HELP
            if not self.room:
                return self.failure or "Live Rooms off. Use live local for a private preview or live start to go public."
            mode = "Public" if self.room.url.startswith("https:") else "Local preview"
            info_mode = "media + queue titles" if self.room.info_enabled else "audio only"
            fx_mode = self.room.rack.warning or ("rack FX" if self.room.fx_enabled else "dry")
            check = ""
            if self.room.tunnel is not None:
                check = self.room.health.describe() + "\n"
                if self.room.health.warning:
                    check += "If both links fail, close both before restarting. Check web status if a controller is open.\n"
            url = self.room.url if not self.room.health.warning else "Link withheld while the route check is failing."
            return (f"{mode} · {self.room.name} · {info_mode} · {fx_mode} · Tune-in target {TARGET:g}s behind host · programme before speaker volume · live stop to end\n"
                    f"{check}{url}")
