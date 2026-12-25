// Native mirroring never starts a lookup. Portable playback uses the local media clock.
(() => {
  'use strict';
  const day = 86400000;
  const valid = n => Number.isSafeInteger(n) && n >= 0 && n <= day;
  function lane(words) {
    let end = 0;
    return Array.isArray(words) && words.length > 0 && words.length <= 128 && words.every(w => {
      if (!w || !valid(w.start_ms) || !valid(w.end_ms) || w.start_ms < end || w.start_ms >= w.end_ms ||
          typeof w.text !== 'string' || !w.text.length || w.text.length > 256) return false;
      end = w.end_ms;
      return true;
    });
  }
  function progress(word, position, mode) {
    if (mode === 'Line' || position >= word.end_ms) return 100;
    if (position < word.start_ms) return 0;
    return mode === 'Word' ? 100 : 100 * (position - word.start_ms) / (word.end_ms - word.start_ms);
  }
  function lrc(source) {
    const rows = [];
    const ms = m => 60000 * Number(m[1]) + Math.round(Number(m[2]) * 1000);
    const offset = Number(source.match(/^\[offset:\s*([+-]?\d{1,5})\]\s*$/im)?.[1] || 0);
    for (const s of source.split(/\r?\n/)) {
      const stamp = /^\[(\d{1,4}):([0-5]\d(?:\.\d{1,3})?)\]/;
      let rest = s.trim(), match;
      const starts = [];
      while ((match = rest.match(stamp))) {
        if (starts.length >= 20) throw Error();
        starts.push(ms(match));
        rest = rest.slice(match[0].length);
      }
      for (const start of starts) {
        const marker = /<(\d{1,4}):([0-5]\d(?:\.\d{1,3})?)>/g;
        const words = [];
        let at = start, index = 0;
        for (const tick of rest.matchAll(marker)) {
          const text = rest.slice(index, tick.index);
          if (text) words.push({text,start_ms:at + offset,end_ms:ms(tick) + offset});
          index = tick.index + tick[0].length;
          at = ms(tick);
        }
        rows.push({start_ms:Math.max(0, start + offset),text:rest.replace(marker,''),
          words:rest.slice(index).trim() || !lane(words) ? [] : words});
        if (rows.length > 3000) throw Error();
      }
    }
    return rows.sort((a,b) => a.start_ms - b.start_ms);
  }
  function parse(source, json) {
    if (typeof source !== 'string' || source.length > 786432) throw Error();
    const rows = json ? JSON.parse(source).lines : lrc(source);
    if (!Array.isArray(rows) || !rows.length || rows.length > 3000) throw Error();
    let previous = -1;
    for (const row of rows) {
      if (!row || !valid(row.start_ms) || row.start_ms < previous || typeof row.text !== 'string' ||
          row.text.length > 2000 || row.end_ms != null && (!valid(row.end_ms) || row.end_ms <= row.start_ms)) throw Error();
      previous = row.start_ms;
      if (!lane(row.words) || row.words.map(w => w.text).join('').trim() !== row.text.trim() ||
          row.words[0].start_ms < row.start_ms || row.words[row.words.length-1].end_ms > (row.end_ms ?? day)) row.words = [];
    }
    return rows;
  }
  function voiceFrames(rows) {
    // Precompute each phrase's slot once. Scrubbing then only selects an existing frame.
    const singers = new Map(), starts = new Map(), times = new Set();
    let next = day;
    const parts = new Array(rows.length);
    for (let i = rows.length-1; i >= 0; i--) {
      const row = rows[i];
      if (i+1 < rows.length && rows[i+1].start_ms !== row.start_ms) next = rows[i+1].start_ms;
      parts[i] = {row, end:row.end_ms ?? next, colored:false};
    }
    for (const part of parts) {
      const {row} = part;
      const who = row.voice ?? row.singer ?? row.agent;
      const named = Number.isSafeInteger(who) || typeof who === 'string' && who.length && who.length <= 128;
      if (named && !singers.has(who)) singers.set(who,singers.size);
      part.named = named;
      if (named) part.preferred = singers.get(who) % 16;
    }
    const palette = Array.from({length:16},(_,i) => i);
    const fallback = palette.slice(singers.size).concat(palette.slice(0,singers.size));
    let live = [];
    for (const part of parts) {
      const {row, end} = part;
      live = live.filter(v => v.end > row.start_ms);
      if (live.length >= 4) throw Error('Too many simultaneous voices');
      const used = new Set(live.map(v => v.slot));
      const preferred = part.preferred ?? fallback[0];
      part.slot = used.has(preferred) ? fallback.find(n => !used.has(n)) : preferred;
      live.push(part);
      if (live.length > 1) for (const v of live) v.colored = true;
      if (!starts.has(row.start_ms)) starts.set(row.start_ms,[]);
      starts.get(row.start_ms).push(part);
      times.add(row.start_ms);
      if (end < day) times.add(end);
    }
    live = [];
    return [...times].sort((a,b) => a-b).map(start_ms => {
      live = live.filter(v => v.end > start_ms).concat(starts.get(start_ms) || []);
      return {start_ms, text:live.map(v => v.row.text.replace(/\r?\n/g,' ')).join('\n'),
        lanes:live.every(v => v.row.words.length) ? live.map(v => v.row.words) : [],
        voices:live.filter(v => v.colored || (v.named && singers.size > 1)).map(v => v.slot)};
    });
  }
  function mount({audio, item, paired = false, request, publicListener=false, saveTiming}) {
    const button = document.getElementById('listening-lyrics');
    if (!button) return;
    function add(parent, tag, text = '') {
      const el = document.createElement(tag);
      el.textContent = text;
      parent.append(el);
      return el;
    }
    const box = add(document.body,'section');
    box.className = 'listening-lyrics';
    box.hidden = true;
    box.setAttribute('aria-label','Listening lyrics');
    const bar = add(box,'header');
    add(bar,'strong',paired ? 'Live lyrics' : 'Local lyrics');
    const close = add(bar,'button','Close');
    const active = add(box,'p'), next = add(box,'p'), modes = add(box,'div');
    active.dir = next.dir = 'auto';
    const source = add(box,'small');
    modes.className='lyric-modes';
    function drawer(name,label){
      if(!paired || !request)return {};
      const panel=add(box,'details');
      panel.className=name;
      panel.hidden=true;
      const summary=add(panel,'summary',label);
      return {panel,summary,body:add(panel,'div')};
    }
    const syncDrawer=drawer('lyric-adjust','Timing');
    const versionsDrawer=drawer('lyric-versions','Versions');
    const timing=syncDrawer.body, matches=versionsDrawer.body;
    if(matches)matches.className='lyric-options';
    // The host correction belongs to the recording. The listener owns the
    // wall-clock delay and a separate fine adjustment for this device/song.
    const cacheKey='mariana.listener.timing.v1';
    const signed=n=>(n>0?'+':'')+n+' ms';
    const validBase=n=>Number.isInteger(n)&&n>=1&&n<=30000;
    const validTrim=n=>Number.isInteger(n)&&Math.abs(n)<=60000;
    let local={baseMs:null,songs:[]}, volatile=false, loaded=false;
    let adjustment, follow, clockPanel, baseField, linkField, readout, hint, code='', busySave=false;
    let preference=null, following=false, liveData, dirty=false, lastBase, lastSong;
    let savedRevision=0;
    function prefs(){
      if(loaded)return local;
      loaded=true;
      try{
        const saved=JSON.parse(localStorage.getItem(cacheKey)||'{}');
        if(validBase(saved.baseMs))local.baseMs=saved.baseMs;
        if(Array.isArray(saved.songs))local.songs=saved.songs.filter(row=>Array.isArray(row)&&
          typeof row[0]==='string'&&validTrim(row[1])).slice(0,200);
      }catch{volatile=true;}
      return local;
    }
    function localTrim(id) {return id ? prefs().songs.find(row=>row[0]===id)?.[1]||0 : 0;}
    let binding,roomId,reading, cursor;
    function bindRoom(id){
      if(id===roomId)return;
      binding?.close();
      binding=reading=roomId=undefined;
      if(!globalThis.BroadcastChannel || typeof id!=='string' || !/^[A-Za-z0-9_-]{22}$/.test(id))return;
      try{
        const channel=new BroadcastChannel('mariana.delay.'+id);
        binding=channel;
        roomId=id;
        channel.onmessage=({data})=>{
          if(binding!==channel || typeof data?.sender!=='string' || data.sender.length>24)return;
          if(data.ended){if(reading?.sender===data.sender)reading=undefined;return;}
          if(!Number.isSafeInteger(data.at)||!Number.isInteger(data.ms)||data.ms<0||data.ms>30000)return;
          const age=Date.now()-data.at;
          if(age<0||age>4500)return;
          if(reading && Date.now()-reading.at<4500 &&
              (reading.sender!==data.sender || data.at<reading.at))return;
          const frameMs=Number.isSafeInteger(data.frameMs)&&data.frameMs>=0?data.frameMs:null;
          reading={...data,frameMs,observed:performance.now()-age};
        };
      }catch{roomId=undefined;}
    }
    function clockRequest(playback,transitMs=0,picture=false){
      const want=preference??publicListener;
      bindRoom((picture || (publicListener && want)) && !code ? playback?.listener_target?.timingRoom : undefined);
      const age=reading ? Date.now()-reading.at : Infinity;
      const measured=age>=0&&age<4500?{autoRoom:roomId,autoLag:reading.ms}:{};
      return {...measured,precise:opened(),occurrence:playback?.occurrence,code,follow:want,
        baseMs:liveData?.profile?null:prefs().baseMs,trimMs:liveData?.profile?0:localTrim(playback?.media_id),transitMs};
    }
    function setFollow(value) {
      following=value;
      if(follow) {
        follow.setAttribute('aria-pressed',String(value));
        follow.textContent=value ? 'Following Tune-in · switch to host' : 'Follow Tune-in';
      }
    }
    function refreshLabel(){
      if(!adjustment)return;
      const {trimMs,hostMs,baseMs,playback}=adjustment;
      const [out,earlier,reset,later]=timing.children;
      const lag=baseMs??liveData?.lagMs??Math.round((playback.listener_target?.delay||0)*1000);
      let source=baseMs?'manual':liveData?.source==='browser'?'this browser':liveData?.source==='measured'?'linked estimate':'room target';
      if(code && !liveData?.linked)source+=' · waiting for link';
      if(liveData?.buffering)source+=' · buffering';
      const base=following?'Tune-in delay '+lag+' ms · '+source:'Host clock';
      const clockText=following?(liveData?.buffering?'Buffering':(lag/1000).toFixed(1)+' s · '+source):'Host';
      const summary='Timing  ·  '+clockText+(trimMs?'  ·  '+signed(trimMs):'');
      if(syncDrawer.summary.textContent!==summary)syncDrawer.summary.textContent=summary;
      out.textContent=base+'\nThis song on this device '+signed(trimMs)+'\nPC1 recording '+signed(hostMs);
      earlier.disabled=busySave||trimMs<=-60000;
      reset.disabled=busySave||trimMs===0;
      later.disabled=busySave||trimMs>=60000;
      readout.textContent=liveData?.profile?'Saved in the timing profile on PC1':
        volatile?'Browser storage unavailable · this tab only':'Saved in this browser for this site';
    }
    async function change(baseMs,trimMs) {
      if(!adjustment||busySave||timing.inert)return;
      const {playback}=adjustment, id=playback.media_id;
      if(!id){hint.textContent='Wait for a recording to load.';return;}
      hint.textContent='';
      if(liveData?.profile && baseMs===adjustment.baseMs && trimMs===adjustment.trimMs){
        dirty=false;
        baseField.value=baseMs==null?'':String(baseMs);
        refreshLabel();
        return;
      }
      if(liveData?.profile){
        busySave=true;
        refreshLabel();
        try{await saveTiming({occurrence:playback.occurrence,baseMs,trimMs});}
        catch(e){hint.textContent=e.message||'Timing could not be saved.';return;}
        finally{busySave=false;refreshLabel();}
        if(adjustment?.playback.occurrence!==playback.occurrence)return;
        liveData={...liveData,baseMs,trimMs};
      }else{
        const songs=prefs().songs.filter(row=>row[0]!==id);
        if(trimMs)songs.unshift([id,trimMs]);
        local={baseMs,songs:songs.slice(0,200)};
        try{localStorage.setItem(cacheKey,JSON.stringify(local));volatile=false;}catch{volatile=true;}
      }
      savedRevision++;
      adjustment.baseMs=baseMs;
      adjustment.trimMs=trimMs;
      dirty=false;
      lastBase=baseMs;
      baseField.value=baseMs==null?'':String(baseMs);
      refreshLabel();
    }
    if(timing){
      timing.className='lyric-timing';
      const offset=add(timing,'output');
      offset.setAttribute('aria-label','Lyrics timing');
      for(const [label,step] of [['Earlier',-100],['Reset',0],['Later',100]]){
        const button=add(timing,'button',label);
        button.type='button';
        button.title=step ? label+' by 100 ms on this device' : 'Reset this song on this device';
        button.onclick=()=>{
          if(!adjustment||button.disabled||timing.inert)return;
          const {baseMs,trimMs}=adjustment;
          void change(baseMs,step?Math.min(60000,Math.max(-60000,trimMs+step)):0);
        };
      }
      readout=add(timing,'small');
      hint=add(timing,'small');
      hint.setAttribute('role','status');
      clockPanel=add(timing,'details');
      add(clockPanel,'summary','Device delay & timing code');
      const buttons=(label,callback)=>{
        const el=add(clockPanel,'button',label);
        el.type='button';
        el.onclick=()=>{if(adjustment&&!busySave&&!timing.inert)callback();};
        return el;
      };
      const field=(name,placeholder,max)=>{
        const el=add(clockPanel,'input');
        el.type='text';el.inputMode='numeric';el.maxLength=max;
        el.setAttribute('aria-label',name);el.placeholder=placeholder;el.autocomplete='off';
        return el;
      };
      add(clockPanel,'small','Same browser? Leave Auto on. Otherwise use Link timing to Flow on Tune-in.');
      linkField=field('Tune-in timing code','8-digit code',8);
      buttons('Link',()=>{
        const value=linkField.value.trim();
        if(!/^[0-9]{8}$/.test(value)){hint.textContent='Enter all 8 digits from Tune-in.';return;}
        code=value;
        linkField.value='';
        preference=true;setFollow(true);
        void change(null,adjustment.trimMs);
      });
      buttons('Unlink',()=>{code='';linkField.value='';hint.textContent='';refreshLabel();});
      add(clockPanel,'small','Or set the full delay in milliseconds for this device. Auto uses the linked estimate or the room target.');
      baseField=field('Device delay in milliseconds','e.g. 5800',5);
      baseField.oninput=()=>{dirty=true;};
      buttons('Set delay',()=>{
        const value=Number(baseField.value);
        if(!/^[0-9]+$/.test(baseField.value)||!validBase(value)){
          hint.textContent='Choose a delay from 1 to 30000 ms.';return;
        }
        preference=true;setFollow(true);
        void change(value,adjustment.trimMs);
      });
      buttons('Auto',()=>{code='';linkField.value='';preference=true;setFollow(true);void change(null,adjustment.trimMs);});
      add(clockPanel,'small','Fine adjustment for this song on this device');
      for(const [label,delta] of [['20 ms earlier',-20],['20 ms later',20]]){
        buttons(label,()=>void change(adjustment.baseMs,Math.min(60000,Math.max(-60000,adjustment.trimMs+delta))));
      }
      follow=add(timing,'button');
      follow.type='button';follow.hidden=true;follow.className='lyric-follow';
      setFollow(false);
      follow.onclick=()=>{
        if(follow.hidden||timing.inert)return;
        preference=!following;
        setFollow(preference);
        refreshLabel();
      };
    }
    function syncTiming(state,playback){
      if(!timing)return;
      follow.hidden=clockPanel.hidden=!playback?.listener_target;
      if(playback)setFollow(!follow.hidden&&(preference??publicListener));
      timing.hidden=!['timed','syncing'].includes(state?.state)||!playback?.occurrence;
      syncDrawer.panel.hidden=timing.hidden;
      if(timing.hidden){adjustment=null;return;}
      const baseMs=liveData?.profile?liveData.baseMs:prefs().baseMs;
      const trimMs=liveData?.profile?liveData.trimMs:localTrim(playback.media_id);
      adjustment={playback,baseMs,trimMs,hostMs:Number.isInteger(state.offset_ms)?state.offset_ms:0};
      if(playback.occurrence!==lastSong){lastSong=playback.occurrence;dirty=false;hint.textContent='';}
      if(!dirty&&lastBase!==baseMs){
        baseField.value=baseMs==null?'':String(baseMs);
        lastBase=baseMs;
      }
      refreshLabel();
    }
    let requested, versions, notice = '';
    function fetchLyrics(command, playback, ticket) {
      if (!request || !playback?.occurrence) return;
      requested = playback.occurrence;
      const target = requested;
      notice = '';
      void Promise.resolve(request(command,target,ticket)).catch(error => {
        if (!opened() || requested !== target) return;
        notice = error.message || 'Request failed. Try again.';
        source.textContent = notice;
      });
    }
    function showMatches(state, playback) {
      if (!matches) return;
      const key = JSON.stringify([playback?.occurrence,state?.ticket,state?.matches,notice]);
      if (key === versions) return;
      versions = key;
      matches.replaceChildren();
      versionsDrawer.panel.hidden=!playback?.occurrence;
      if (!playback?.occurrence) return;
      const count=state?.matches?.length||0;
      versionsDrawer.summary.textContent=count?'Versions  ·  '+count:'Versions & refresh';
      for (const [index,row] of (state?.matches || []).entries()) {
        const label = [row.title,row.artist,row.wordTimed ? 'Words' : row.timed ? 'Timed' : 'Text'].filter(Boolean).join(' · ');
        const pick = add(matches,'button',label);
        pick.setAttribute('aria-pressed',String(Boolean(row.current)));
        pick.onclick = () => fetchLyrics('lyrics pick '+(index+1),playback,state.ticket);
      }
      const retry = add(matches,'button','Refresh lyrics');
      retry.onclick = () => fetchLyrics('lyrics current --refresh',playback);
    }
    let mode = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'Word' : 'Sweep';
    try {
      const saved = localStorage.getItem('mariana.lyrics.highlight');
      mode = ['Line','Word','Sweep'].find(m => m.toLowerCase() === saved) || mode;
    } catch { /* Preferences are optional. */ }
    for (const label of ['Line','Word','Sweep']) {
      const choice = add(modes,'button',label);
      choice.onclick = () => {
        mode = label;
        try { localStorage.setItem('mariana.lyrics.highlight', mode.toLowerCase()); } catch { /* Session only */ }
        paint();
      };
    }
    let frame = 0, latest = null, lastKey, nodes = [], rows = [], generation = 0, index = -2, file;
    const opened = () => !box.hidden;
    function fill(ms) {
      for (const [span,w] of nodes) {
        const value = progress(w,ms,mode).toFixed(2) + '%';
        if (span.style.getPropertyValue('--fill') !== value) span.style.setProperty('--fill',value);
        span.classList.toggle('lyric-now',mode !== 'Line' && ms >= w.start_ms && ms < w.end_ms);
      }
    }
    function paint() {
      const {text = '', following = '', lanes = [], voices = [], words, credit = ''} = latest || {};
      for (const choice of modes.children) choice.setAttribute('aria-pressed',String(choice.textContent === mode));
      modes.hidden = !words;
      const key = JSON.stringify([text,following,lanes,voices,credit,mode]);
      if (key === lastKey) return;
      lastKey = key;
      active.textContent = '';
      nodes = [];
      const timed = mode !== 'Line' && lanes.length && lanes.length <= 4 && lanes.every(lane);
      const lines = text.split('\n');
      const count = timed ? lanes.length : lines.length;
      const mapped = Array.isArray(voices) && voices.length === count && new Set(voices).size === count &&
        voices.every(n => Number.isInteger(n) && n >= 0 && n < 16);
      if (count <= 4 && (timed || mapped || (words != null && count > 1))) {
        for (let i = 0; i < count; i++) {
          const group = add(active,'span');
          group.className = 'lyric-lane';
          group.dir = 'auto';
          if (mapped || count > 1) group.dataset.lyricVoice = String(mapped ? voices[i] : i);
          if (timed) {
            for (const word of lanes[i]) nodes.push([add(group,'span',word.text),word]);
          } else group.textContent = lines[i];
        }
      } else active.textContent = text;
      next.textContent = following;
      source.textContent = credit;
      fill(latest?.position || 0);
    }
    // A short cue window lets both lines and individual words change on the
    // display clock. The host still owns transport, selection and permissions.
    function runClock(state,playback,timingInfo,transitMs) {
      const clock=state.frameClock, cues=state.cueWindow;
      if(state.state!=='timed' || !Number.isFinite(clock?.positionMs) || !Number.isFinite(clock.rate) ||
         !Array.isArray(cues) || !cues.length || cues.length>5 || !globalThis.requestAnimationFrame)return false;
      const start=performance.now(), rate=clock.rate;
      const correction=(state.offset_ms||0)+(state.source_offset_ms||0);
      const direct=rate>0 && following && !code && timingInfo?.following && timingInfo.baseMs==null &&
        roomId && roomId===clock.room && Number.isFinite(clock.headMs);
      const key=JSON.stringify([playback?.occurrence,state.ticket,clock.room,rate,correction,
        clock.trimMs,timingInfo?.baseMs,timingInfo?.following,code]);
      const stamp=generation;
      let previous;
      function draw() {
        if(stamp!==generation || !opened())return;
        const now=performance.now(), elapsed=Math.max(0,now-start);
        // Stop extrapolating when the host disappears or a hidden tab wakes.
        if(elapsed>1500)return;
        const sample=direct && roomId===clock.room && reading;
        const age=sample?Math.max(0,now-sample.observed):Infinity;
        const measured=age<=1500 && sample.frameMs!=null && sample.ms>0;
        const programmeTime=globalThis.MarianaProgramme?.audible?.();
        const waiting=!Number.isFinite(programmeTime) && direct && ((age<4500 && !sample.ms) ||
          (age>1500 && timingInfo?.source==='browser'));
        // A room frame is already delayed. Never subtract lag or add network
        // transit again on the direct path. Estimate only when no frame exists.
        const delta=measured ? sample.frameMs+age-clock.headMs : elapsed+transitMs-clock.delayMs;
        const trim=adjustment?.trimMs??clock.trimMs;
        const point=Number.isFinite(programmeTime)?programmeTime*1000:clock.positionMs+delta*rate;
        const target=Math.max(0,point-trim)-correction;
        let position=target;
        if(waiting)cursor=null;
        else {
          if(!Number.isFinite(programmeTime) && cursor?.key===key && cursor.measured===measured && rate>0 && now-cursor.at<250){
            // Slew small clock jitter. Large shifts and seeks take effect in one frame.
            const dt=Math.max(0,now-cursor.at), predicted=cursor.ms+dt*rate;
            const error=target-predicted, limit=dt*Math.min(.25,rate*.5);
            if(Math.abs(error)<120 && cursor.trim===trim)
              position=predicted+Math.max(-limit,Math.min(limit,error));
          }
          cursor={key,measured,at:now,ms:position,trim};
        }
        let i=-1;
        while(i+1<cues.length && cues[i+1].start_ms<=position)i++;
        const slot=waiting?-2:i;
        if(previous!==slot){
          previous=slot;
          const cue=cues[i];
          latest={text:waiting?'Waiting for Tune-in…':cue?.text||'♪',
            following:waiting?'':cues[i+1]?.text, words:state.word_timed,
            credit:notice||state.attribution,position,
            lanes:waiting?[]:cue?.lanes||[],voices:waiting?[]:cue?.voices||[]};
          paint();
        }else if(!waiting){
          latest.position=position;
          fill(position);
        }
        if(rate>0)frame=requestAnimationFrame(draw);
      }
      draw();
      return true;
    }
    function reset() {
      cursor=null;
      generation++;
      cancelAnimationFrame(frame);
      rows = [];
      index = -2;
      latest = null;
      requested = versions = undefined;
      notice = '';
      matches?.replaceChildren();
      if(matches)versionsDrawer.panel.hidden=true;
      syncTiming();
      if (opened()) latest = {text:paired ? 'Checking the current track…' :
        item() ? 'Choose an LRC or Mariana alignment file for this recording.' : 'Select a recording to begin.'};
      if (file) file.disabled = !item();
      paint();
    }
    function toggle(show) {
      if (show === opened()) return;
      box.hidden = !show;
      button.setAttribute('aria-expanded',String(show));
      reset();
      if(!show && timing){
        syncDrawer.panel.open=versionsDrawer.panel.open=clockPanel.open=false;
        box.scrollTop=0;
      }
      (show ? close : button).focus();
    }
    button.onclick = () => toggle(!opened());
    close.onclick = () => toggle(false);
    box.onkeydown = event => {
      if (event.key === 'Escape') { event.stopPropagation(); toggle(false); }
    };
    if (!paired) {
      file = add(add(box,'label','Choose timing file '),'input');
      file.type = 'file'; file.accept = '.lrc,.json';
      file.onchange = async () => {
        const selected = file.files[0];
        file.value = '';
        if (!selected || !item()) return;
        reset();
        const ticket = generation;
        try {
          if (selected.size > 786432) throw Error();
          const raw = await selected.text();
          if (ticket !== generation || !opened()) return;
          const json = /\.json$/i.test(selected.name);
          rows = voiceFrames(parse(raw,json));
          const words = rows.some(row => row.lanes.length);
          function draw() {
            if (!opened() || ticket !== generation) return;
            const ms = audio().currentTime * 1000;
            let lo = 0, hi = rows.length;
            while (lo < hi) {
              const mid = (lo + hi) >>> 1;
              if (rows[mid].start_ms <= ms) lo = mid + 1;
              else hi = mid;
            }
            const idx = lo - 1, row = rows[idx];
            const live = row && ms < (row.end_ms ?? day);
            const slot = live ? idx : idx + .5;
            if (index !== slot) {
              index = slot;
              latest = {text:live && row.text || '♪', following:rows[lo]?.text, lanes:live ? row.lanes : [],
                        voices:live ? row.voices : [],
                        words, credit:json ? 'Local alignment · estimated' : 'Local LRC'};
              paint();
            }
            latest.position = ms;
            fill(ms);
            frame = requestAnimationFrame(draw);
          }
          draw();
        } catch {
          if (ticket === generation) { latest = {text:'Cannot read this timing file. Choose a valid LRC or alignment under 768 KiB.'}; paint(); }
        }
      };
    }
    return {opened, toggle, change:reset, clockRequest, timingRevision:()=>savedRevision, followingRoom:()=>following,
      setBusy(value) {
        if (timing) timing.inert = value;
        if (matches) matches.inert = value;
      },
      allow(ok) {
        if (!ok) {
          bindRoom(undefined);
          code=''; preference=null; liveData=null; dirty=false; lastBase=lastSong=undefined;
          if(linkField){linkField.value='';baseField.value='';hint.textContent='';}
          setFollow(false);
        }
        if (!ok && opened()) toggle(false);
        button.hidden = !ok;
      },
      update(state, playback, timingInfo, transitMs=0) {
        if (!opened()) return;
        if(!busySave || lastSong!==playback?.occurrence)liveData=timingInfo;
        if (paired && request) {
          const track = playback?.occurrence;
          if (requested !== track) {
            reset();
            if (track && !state) fetchLyrics('lyrics current',playback);
            else requested = track;
          }
          syncTiming(state,playback);
          showMatches(state,playback);
          if (!state) {
            cursor=null;
            cancelAnimationFrame(frame);
            latest = {text:!track ? 'Play a track to see lyrics.' : notice || 'Waiting for lyrics…',credit:notice};
            paint();
            return;
          }
        } else if (!state) { reset(); return; }
        cancelAnimationFrame(frame);
        if(runClock(state,playback,timingInfo,transitMs))return;
        cursor=null;
        const base = (state.position_ms || 0) - (state.offset_ms || 0) - (state.source_offset_ms || 0);
        latest = {text:state.active?.text || state.plain || (state.state === 'timed' ? '♪' :
          state.state === 'syncing' ? 'Waiting for Tune-in…' : state.state === 'loading' ? 'Loading lyrics…' : 'No lyrics found. Try another version or search by song title.'),
          following:state.following?.text, credit:notice || state.attribution, words:state.state === 'timed' ? state.word_timed : undefined,
          lanes:state.word_lanes || [], voices:state.voice_slots || [], position:base};
        paint();
        const start = performance.now();
        function animate() {
          const elapsed = ['playing','crossfading'].includes(playback?.state) ? performance.now() - start : 0;
          latest.position = base + Math.min(600,elapsed) * (playback?.playback_rate || 1);
          fill(latest.position);
          if (elapsed > 0 && elapsed < 600 && nodes.length) frame = requestAnimationFrame(animate);
        }
        fill(base);
        if (nodes.length) frame = requestAnimationFrame(animate);
      },
    };
  }
  globalThis.MarianaListeningLyrics = {mount,parse,progress,voiceFrames};
})();
