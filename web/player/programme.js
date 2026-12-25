/* Same device strip for the controller and the compact, read-only receiver. */
(() => {
  'use strict';
  function panel(container, button, label) {
    container.classList.add('programme');
    const identity=document.createElement('div'), name=document.createElement('strong');
    const status=document.createElement('span');
    name.textContent=label;
    status.setAttribute('role','status');
    identity.append(name,status);
    container.append(identity,button);
    return status;
  }
  function mime(bytes,video) {
    if(!video) return 'audio/mp4; codecs="mp4a.40.2"';
    const i=bytes.findIndex((b,k)=>b===97 && bytes[k+1]===118 && bytes[k+2]===99 && bytes[k+3]===67);
    if(i<0 || i+8>bytes.length) throw Error('Video header unavailable.');
    const codec=Array.from(bytes.slice(i+5,i+8),b=>b.toString(16).padStart(2,'0')).join('');
    return 'video/mp4; codecs="avc1.'+codec+', mp4a.40.2"';
  }
  function unpack(buffer) {
    const bytes=new Uint8Array(buffer), line=bytes.indexOf(10);
    if(line<1 || line>131072 || line+1>=bytes.length) throw Error('Invalid player output.');
    return [JSON.parse(new TextDecoder().decode(bytes.subarray(0,line))),bytes.subarray(line+1)];
  }
  function change(target,ready,fail,signal,start) {
    return new Promise((resolve,reject)=>{
      const done=err=>{
        clearTimeout(timeout);
        target.removeEventListener(ready,ok);
        target.removeEventListener(fail,bad);
        signal.removeEventListener('abort',bad);
        if(err)reject(Error('Decoder interrupted.'));else resolve();
      };
      const ok=()=>done(false),bad=()=>done(true),timeout=setTimeout(bad,8000);
      target.addEventListener(ready,ok);
      target.addEventListener(fail,bad);
      signal.addEventListener('abort',bad);
      try{ start(); }catch{ bad(); }
    });
  }
  const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  // Keep one muted video decoder for adjacent, independently encoded fMP4
  // windows. Only attach bytes after the host promotes that exact ticket.
  function pictureQueue(movie) {
    const Source=globalThis.MediaSource || globalThis.ManagedMediaSource;
    if(!Source?.isTypeSupported)return null;
    let active=null, disabled=false;
    function clear() {
      if(active)URL.revokeObjectURL(active.url);
      active=null;
    }
    async function feed(blob,sample,signal) {
      if(disabled || signal.aborted || !Number.isFinite(sample.end) || !blob.arrayBuffer)return null;
      try{
        const bytes=new Uint8Array(await blob.arrayBuffer());
        if(signal.aborted)return null;
        const codec=mime(bytes,true).split(',')[0]+'"';
        if(!Source.isTypeSupported(codec))return null;
        // Everything before the first window is outside this media element.
        // A seek beyond the overlap or a codec change needs a fresh timeline.
        const adjacent=active && active.codec===codec && active.source.readyState==='open' &&
          sample.ticket===active.next && sample.offset>active.offset && sample.offset<=active.end+.04;
        if(!adjacent){
          clear();
          const source=new Source();
          const url=URL.createObjectURL(source);
          active={source,url,codec,origin:sample.offset};
          movie.disableRemotePlayback=true;
          movie.muted=true;
          await change(source,'sourceopen','sourceclose',signal,()=>{movie.src=url;});
          if(signal.aborted || active?.source!==source)return null;
          active.buffer=source.addSourceBuffer(codec);
        }
        const entry=active, sb=entry.buffer;
        if(movie.currentTime>28 && sb.buffered.length && sb.buffered.start(0)<movie.currentTime-22)
          await change(sb,'updateend','error',signal,()=>sb.remove(0,movie.currentTime-10));
        if(signal.aborted || active!==entry)return null;
        sb.timestampOffset=sample.offset-entry.origin;
        await change(sb,'updateend','error',signal,()=>sb.appendBuffer(bytes));
        if(signal.aborted || active!==entry)return null;
        Object.assign(entry,{next:sample.nextTicket,end:sample.end,offset:sample.offset});
        return {origin:entry.origin,continued:!!adjacent};
      }catch{
        if(!signal.aborted){clear();disabled=true;}
        return null;
      }
    }
    return {clear,feed,remember(key){if(active)active.next=key;},fallback(){clear();disabled=true;}};
  }
  // A disjoint future range is not playable headroom.
  function runway(ranges,now) {
    let end=now;
    for(let i=0;i<ranges.length;i++){
      if(ranges.start(i)>end+.06)break;
      end=Math.max(end,ranges.end(i));
    }
    return end-now;
  }
  function mount({container, movie, quality, relay, request, begin, display, release}) {
    const Source=globalThis.MediaSource || globalThis.ManagedMediaSource;
    const button=document.createElement('button');
    button.type='button';
    const status=panel(container,button,'This device');
    const volume=document.createElement('input');
    volume.type='range';volume.min='0';volume.max='100';volume.value='100';
    volume.setAttribute('aria-label','Volume on this device');
    volume.oninput=()=>{ movie.volume=+volume.value/100; };
    container.append(volume);
    const supported=Source?.isTypeSupported?.('audio/mp4; codecs="mp4a.40.2"');
    let access=false, owner, url, buffer, media, header, blocked=false, index=0, playing=false;
    let fallback=globalThis.navigator?.connection?.saveData ? 360 : relay ? 720 : 1080, preference, stalls=0;
    const startGoal=relay?3.5:1.75;
    let goal=startGoal, recovering=false, interruptions=0, lastRead=0, receivedHeight=0;
    const meter=document.getElementById('picture-health');
    function inspect() {
      if(!meter)return;
      meter.hidden=!owner || !header;
      if(meter.hidden)return;
      const size=header.video?receivedHeight+'p limit':'Audio';
      meter.textContent=size+' · '+ahead().toFixed(1)+' s buffered · '+lastRead+' ms last request · '+
        interruptions+' rebuffer'+(interruptions===1?'':'s');
    }
    function note(text) { if(status.textContent!==text) status.textContent=text; }
    function draw() {
      const label=blocked?'Tap to play':owner?'Stop listening':'Listen here';
      if(globalThis.MarianaGlyph)globalThis.MarianaGlyph(button,blocked?'play':owner?'stop':'listen',label,true);
      else button.textContent=label;
      button.disabled=!supported;
      volume.hidden=!owner;
    }
    function clear() {
      header=buffer=media=null;
      index=0;playing=blocked=recovering=hostPaused=false;
      inspect();
      if(url) {
        movie.pause();movie.removeAttribute('src');movie.load();
        URL.revokeObjectURL(url);url=null;
      }
      draw();
    }
    function stop(message='Audio stays on the host') {
      if(owner) {
        owner.abort();owner=null;
        clear();
        movie.muted=true;movie.volume=1;
        release();
        void request({stop:true}).catch(()=>{});
      }
      note(message);
      draw();
    }
    function audible() {
      return header && movie.readyState>=1 ? header.start+movie.currentTime*header.speed : null;
    }
    let hostPaused=false;
    function resume() {
      if(!owner || recovering || hostPaused || blocked || !playing || !header || !movie.paused || movie.ended)return;
      // Some browsers pause a background element without firing a network error.
      // Resume that element in place. Never recreate MediaSource on visibility.
      playing=false;
      play(owner.signal);
    }
    function play(signal) {
      if(playing || blocked || !owner || signal.aborted) return;
      playing=true;
      const current=url;
      void Promise.resolve(movie.play()).catch(()=>{
        if(signal.aborted || current!==url || recovering || hostPaused)return;
        blocked=true;playing=false;draw();note('Playback needs a tap');
      });
    }
    async function initialize(h,bytes,signal) {
      clear();
      const type=mime(bytes,h.video);
      if(!Source.isTypeSupported(type))throw Error('This browser cannot play the combined format.');
      media=new Source();
      movie.disableRemotePlayback=true;
      movie.muted=false;movie.volume=+volume.value/100;
      movie.playbackRate=1;
      url=URL.createObjectURL(media);
      await change(media,'sourceopen','sourceclose',signal,()=>{movie.src=url;});
      if(signal.aborted)return;
      buffer=media.addSourceBuffer(type);
      header=h;
    }
    function ahead() { return header?runway(movie.buffered,movie.currentTime):0; }
    async function pump(signal) {
      let failures=0, resets=0, healthy=0;
      while(!signal.aborted) {
        if(movie.error && header)throw Error('Cannot decode output. Try another quality.');
        if(blocked){await sleep(200);continue;}
        if(ahead()>Math.max(8,goal+2)){await sleep(160);continue;}
        const chosen=Number(quality?.value)||fallback;
        if(preference!==chosen){preference=chosen;stalls=0;}
        let reply;
        const sent=Date.now();
        try{
          reply=await request({stream:header?.stream||'',index,batch:4,height:chosen,elapsed:header?movie.currentTime:0},signal);
          lastRead=Date.now()-sent;
        }catch(error){
          if(signal.aborted)return;
          if(error.denied||++failures>4)throw error;
          if(!ahead())note('Waiting for the connection…');
          await sleep(Math.min(4000,300*2**failures));continue;
        }
        if(signal.aborted)return;
        if(reply.phase) {
          if(reply.phase==='paused'){
            hostPaused=true;
            if(header && !movie.paused)movie.pause();
            note('Host paused');
            await sleep(300);
          }else if(reply.phase==='idle' || reply.phase==='ended'){
            if(header && media?.readyState==='open' && !buffer?.updating){
              try{media.endOfStream();}catch{}
              if(!playing && ahead()>0)play(signal);
            }
            if(header && (movie.ended || ahead()<.04))clear();
            note('Waiting for host playback');
            await sleep(380);
          }else if(reply.phase==='changed'||reply.phase==='expired'){
            if(++resets>2)throw Error('Connection too slow. Choose a lower quality.');
            clear();await sleep(450);
          }else if(reply.phase!=='waiting')throw Error(reply.error||'Player output unavailable.');
          else await sleep(60);
          continue;
        }
        hostPaused=false;
        const [h,bytes]=unpack(reply);
        if(h.stream!==header?.stream) {
          if(h.index!==0)throw Error('Missing stream header.');
          await initialize(h,bytes,signal);
        }
        if(signal.aborted)return;
        const next=h.next??h.index+1;
        if(h.index!==index || !Number.isSafeInteger(next) || next<=index || next>index+4)
          throw Error('Missing stream fragment.');
        const current=buffer;
        if(movie.currentTime>30 && current.buffered.length && current.buffered.start(0)<movie.currentTime-24) {
          await change(current,'updateend','error',signal,()=>current.remove(0,movie.currentTime-12));
        }
        if(signal.aborted)return;
        await change(current,'updateend','error',signal,()=>current.appendBuffer(bytes));
        if(signal.aborted)return;
        index=next;failures=0;receivedHeight=chosen;
        if(++healthy>24){resets=0;healthy=0;}
        display(h);
        inspect();
        if(!playing && ahead()>=goal){
          recovering=false;
          play(signal);
        }
        if(!blocked)note(!playing?'Buffering · '+ahead().toFixed(1)+' / '+goal.toFixed(1)+' s':
          h.video?'Video and audio together':'Listening here');
      }
    }
    movie.addEventListener('waiting',()=>{
      if(!owner || !header || !playing || hostPaused || blocked || movie.ended ||
         movie.seeking || movie.currentTime<.1 || ahead()>.16 || media?.readyState!=='open')return;
      // Count an actual empty buffer once. Let the existing source build a
      // reserve before restarting instead of playing each tiny arrival.
      interruptions++;
      recovering=true;playing=false;
      movie.pause();
      goal=Math.min(6,goal+1);
      inspect();
      note('Refilling buffer…');
      if(header.video && !Number(quality?.value) && ++stalls>=2 && fallback>360){
        fallback=fallback===1080?720:360;stalls=0;
      }
    });
    button.onclick=()=>{
      if(!access || !supported)return;
      if(blocked){blocked=false;draw();play(owner.signal);return;}
      if(owner){stop();return;}
      goal=startGoal;interruptions=stalls=0;
      begin();
      owner=new AbortController();
      const signal=owner.signal;
      note('Connecting…');draw();
      void pump(signal).catch(error=>{
        if(!signal.aborted)stop(error.message || 'Output unavailable.');
      });
    };
    return {
      active:()=>Boolean(owner),audible,resume,
      grant(on) {
        if(access===on)return;
        access=on;container.hidden=!on;
        if(!on)stop();
        else {draw();note(supported?'Host audio is on':'Use Tune-in in this browser');}
      },
      stop,
    };
  }
  globalThis.MarianaProgramme={mount,unpack,mime,panel,runway,pictureQueue};
})();
