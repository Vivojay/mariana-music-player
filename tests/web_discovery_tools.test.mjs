import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

function node() {
  return {hidden:false, children:[],dataset:{},parentElement:{},classList:{add(){},remove(){}},
    append(item){this.children.push(item);},replaceChildren(){this.children=[];},
    setAttribute(){},removeAttribute(){},addEventListener(){}};
}

test('Console learns repeated search fragments and forgets them without host history',async()=>{
  const context={document:{createElement:node}};
  vm.runInNewContext(fs.readFileSync(new URL('../web/player/command-input.js',import.meta.url),'utf8'),context);
  const input={...node(),value:'find ima'};
  const ui=context.MarianaCommandInput.mount({input,list:node(),status:node(),suggest:async()=>[]});
  ui.restore(['f Simar','f Simar']);
  assert.equal((await ui.refresh()).length,0);
  ui.remember('f Simar Drive');
  assert.equal((await ui.refresh()).length,0);
  ui.remember('find Simar Studio');
  assert.equal((await ui.refresh())[0].value,'Simar');
  input.value='f simra';
  assert.equal((await ui.refresh())[0].value,'Simar');
  ui.forget();
  assert.equal((await ui.refresh()).length,0);
  ui.remember('find token Simar');
  ui.remember('find token Simar');
  assert.equal((await ui.refresh()).length,0);
});

test('Live panel collapses independently and clears stale queue info',async()=>{
  const source=fs.readFileSync(new URL('../mariana/live_rooms.py',import.meta.url),'utf8');
  const script=source.split('SCRIPT = b"""')[1].split('"""')[0];
  const dom={}, doc={querySelector:key=>(dom[key]??=node()), body:node()};
  let poll,media={title:'<Title>',artist:'Test',state:'playing',previous:'First',next:'Last',position:61,duration:120};
  const context={document:doc, AbortSignal,addEventListener(){},setInterval(fn){poll=fn;},
    fetch:async()=>({ok:true,json:async()=>({media,name:'Pilot'})})};
  vm.runInNewContext(script,context);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(dom['#title'].textContent,'<Title>');
  assert.equal(dom.progress.value,61);
  assert.equal(dom['#clock'].textContent,'1:01 / 2:00');
  assert.equal(dom['#next'].textContent,'Last');
  dom.details.open=false;
  media={title:'Another',state:'paused'};
  await poll();
  assert.equal(dom.details.open,false);
  assert.ok(dom['#next'].parentElement.hidden);
  assert.ok(dom.progress.hidden);
  media=undefined;
  await poll();
  assert.ok(dom.details.hidden);
  assert.equal(dom['#title'].textContent,'');
});

test('paired Lyrics requests each occurrence once, binds versions and stops after close',async()=>{
  const make = () => ({...node(),focus(){},style:{},classList:{toggle(){}}});
  const trigger=make(), body=make(), submitted=[];
  const context={document:{body,getElementById:()=>trigger,createElement:make},performance,
    cancelAnimationFrame(){},requestAnimationFrame(){return 1;}};
  vm.runInNewContext(fs.readFileSync(new URL('../web/player/listening-lyrics.js',import.meta.url),'utf8'),context);
  const panel=context.MarianaListeningLyrics.mount({paired:true,request:(...args)=>submitted.push(args)});
  const track={occurrence:'first'};
  panel.update(null,track);
  assert.equal(submitted.length,0);
  trigger.onclick();
  panel.update(null,track);
  panel.update(null,track);
  assert.deepEqual(submitted,[['lyrics current','first',undefined]]);
  const state={ticket:18,state:'timed',active:{text:'Sing'},matches:[{title:'Alternate'}]};
  panel.update(state,track);
  const box=body.children[0];
  assert.equal(box.children[1].textContent,'Sing');
  box.children.at(-1).children[1].children[0].onclick();
  assert.deepEqual(submitted.at(-1),['lyrics pick 1','first',18]);
  panel.update(null,{occurrence:'second'});
  assert.deepEqual(submitted.at(-1),['lyrics current','second',undefined]);
  panel.allow(false);
  panel.update(null,{occurrence:'third'});
  assert.equal(submitted.length,3);
  assert.equal(panel.opened(),false);
  assert.equal(trigger.hidden,true);
});

function livePage(channel) {
  const script=fs.readFileSync(new URL('../mariana/live_rooms.py',import.meta.url),'utf8').split('SCRIPT = b"""')[1].split('"""')[0];
  const dom={}, intervals=[], tick={time:10}, started=[], waiting=[], events={};
  const ctx={get currentTime(){return tick.time;},outputLatency:.08,state:'running',
    async resume(){}, close(){this.closed=true;},
    async decodeAudioData(){return {sampleRate:48000,length:34560,numberOfChannels:0};},
    createBuffer(){return {duration:.48};},
    createBufferSource(){return {connect(){},start(when,offset){started.push({when,offset,node:this});},stop(){this.stopped=true;}};}};
  const state={name:'Room',first:1,last:20,sync:{head:10,target:1.8,revision:1,cut:0},
    media:{title:'Second'},timeline:[
      {at:7,media:{title:'First',position:47,state:'playing',duration:50},rate:1.5},
      {at:9,media:{title:'Second',position:0,state:'playing'},rate:1}]};
  const browser={window:{AudioContext:function(){return ctx;}},document:{
    querySelector:key=>(dom[key]??=node()),body:node(),addEventListener:(name,cb)=>events[name]=cb},
    crypto:{getRandomValues:array=>array.fill(12345678)},performance:{now:()=>tick.time*1000},AbortSignal,AbortController,setTimeout,addEventListener:(name,cb)=>events[name]=cb,
    setInterval(cb){intervals.push(cb);},
    fetch:async(path,opts)=>{
      if (path==='./state' && state.offline)return {ok:false,status:404};
      if (path==='./state')return {ok:true,json:async()=>structuredClone(state)};
      return new Promise(resolve=>waiting.push({path,headers:opts.headers,signal:opts.signal,resolve}));
    }};
  if(channel){
    browser.BroadcastChannel=channel;
    state.timingRoom='r'.repeat(22);
    dom['#clock-enabled']={...node(),checked:true};
  }
  vm.runInNewContext(script,browser);
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  async function packet(count=1,status=200) {
    const task=waiting.shift();
    task.resolve({ok:status===200,status,arrayBuffer:async()=>new ArrayBuffer(count*7680)});
    await flush();
    return task;
  }
  return {state,tick,events,started,waiting,dom,ctx,flush,packet,paint:intervals[0],poll:intervals[1]};
}

test('Tune-in follows output time across a natural track boundary and clears hidden metadata',async()=>{
  const {state,tick,dom,flush,packet,paint,poll,started}=livePage();
  await flush();
  dom.button.onclick();
  await flush();
  assert.equal((await packet(4)).path,'./17.mp3?v=1');
  assert.equal(started.length,2);
  tick.time=10.2;
  paint();
  assert.equal(dom['#title'].textContent,'First');
  assert.ok(Math.abs(dom.progress.value-49.1)<.001);
  assert.match(dom['#lag'].textContent,/1\.8 s/);
  tick.time=10.85;
  paint();
  assert.equal(dom['#title'].textContent,'Second');
  delete state.timeline;
  delete state.media;
  state.sync.head=tick.time;
  await poll();
  assert.equal(dom.details.hidden,true);
  assert.equal(dom['#title'].textContent,'');
  dom.button.onclick();
});

test('a temporary metadata failure hides labels without disconnecting a working Tune-in',async()=>{
  const {state,dom,flush,packet,poll,ctx,tick}=livePage();
  await flush();dom.button.onclick();await flush();
  await packet(4);tick.time=10.2;
  state.offline=true;
  await poll();
  assert.equal(dom.details.hidden,true);
  assert.equal(dom.button.textContent,'Stop listening');
  assert.ok(!ctx.closed);
  state.offline=false;state.sync.head=tick.time;
  await poll();
  assert.equal(dom.details.hidden,false);
  dom.button.onclick();
});

test('a seek cancels scheduled audio and old HTTP completions cannot play after manual re-sync',async()=>{
  const {state,tick,dom,flush,packet,waiting,started,ctx}=livePage();
  await flush(); dom.button.onclick(); await flush();
  await packet(4);
  assert.equal(started.length,2);
  state.sync={head:10,target:1.8,revision:2,cut:10};
  await packet(0,409);
  assert.ok(started.every(row=>row.node.stopped));
  assert.equal(waiting[0].path,'./20.mp3?v=2');
  tick.time=11;
  await packet(3);
  const first=started.at(-1);
  assert.ok(Math.abs(first.offset-.4)<.001);
  assert.ok(Math.abs(first.when-11.72)<.001);
  const stale=waiting[0];
  state.sync.head=11;
  dom['#resync'].onclick(); await flush();
  assert.ok(stale.signal.aborted);
  assert.ok(first.node.stopped);
  await packet(3);
  assert.equal(started.length,3);
  dom.button.onclick();
  assert.ok(ctx.closed);
});

test('late packets after a network stall discard the drained queue and rejoin at the current boundary',async()=>{
  const {state,tick,dom,flush,packet,waiting,started}=livePage();
  await flush();dom.button.onclick();await flush();
  await packet(4);
  tick.time=15;state.sync.head=15;state.last=31;
  await packet(1);
  assert.ok(started.every(row=>row.node.stopped));
  assert.equal(waiting[0].path,'./27.mp3?v=1');
  await packet(5);
  assert.ok(started.at(-1).when>tick.time);
  dom.button.onclick();
});

test('only an opted-in listener reports its clock with audio reads and the code stays out of the URL',async()=>{
  const {tick,dom,flush,packet,waiting}=livePage();
  await flush();dom.button.onclick();await flush();
  assert.equal((await packet(4)).headers['X-Mariana-Timing'],undefined);
  tick.time=10.2;
  dom['#link-clock'].onclick();
  await packet();
  assert.match(dom['#link-note'].textContent,/22345678/);
  assert.match(waiting[0].headers['X-Mariana-Timing'],/^22345678-[a-f0-9]{16}-1800$/);
  assert.doesNotMatch(waiting[0].path,/22345678/);
  dom['#link-clock'].onclick();
  await packet();
  assert.equal(waiting[0].headers['X-Mariana-Timing'],undefined);
  dom.button.onclick();
  assert.equal(dom['#link-note'].textContent,'');
});

test('link reports the output timestamp in preference to the generic latency estimate',async()=>{
  const {tick,dom,flush,packet,waiting,ctx}=livePage();
  await flush();dom.button.onclick();await flush();
  await packet(4);
  tick.time=10.4;
  ctx.getOutputTimestamp=()=>({contextTime:10.17,performanceTime:10400});
  dom['#link-clock'].onclick();
  await packet();
  assert.match(waiting[0].headers['X-Mariana-Timing'],/-1950$/);
  dom.button.onclick();
});

test('thirty noisy status samples cannot restart continuous audio or change its speed',async()=>{
  const {dom,flush,packet,poll,waiting,state,tick,started}=livePage();
  await flush();dom.button.onclick();await flush();await packet(4);
  const signal=waiting[0].signal;
  for(let i=0;i<30;i++){
    tick.time+=.48;
    await packet();
    state.sync.head=tick.time+(i%3===0 ? 1.4 : -.5);
    await poll();
    assert.equal(signal.aborted,false);
    assert.equal(waiting[0].path,'./'+(22+i)+'.mp3?v=1');
  }
  assert.equal(started.length,32);
  for(let i=1;i<started.length;i++){
    assert.ok(Math.abs(started[i].when-started[i-1].when+started[i-1].offset-.48)<1e-6);
  }
  dom.button.onclick();
});

test('a small underrun increases the lead once and keeps the same audio requests and timing code',async()=>{
  const {dom,paint,flush,packet,poll,waiting,state,tick,started}=livePage();
  await flush();dom.button.onclick();await flush();await packet(4);
  dom['#link-clock'].onclick();
  const signal=waiting[0].signal;
  tick.time=11.06;
  await packet(2);
  assert.equal(signal.aborted,false);
  assert.equal(started.length,4);
  assert.ok(started[2].when>tick.time+.3);
  for(let i=0;i<14;i++){
    tick.time+=.48;
    state.sync.head=tick.time;
    await poll();await packet();
    assert.equal(signal.aborted,false);
    assert.equal(waiting[0].path,'./'+(24+i)+'.mp3?v=1');
  }
  paint();
  assert.match(dom['#lag'].textContent,/extra buffering/);
  assert.equal(dom.p.textContent,'Listening live');
  const timing=waiting[0].headers['X-Mariana-Timing'];
  assert.ok(Number(timing.split('-').at(-1))>2000);
  assert.ok(started.every(row=>!row.node.stopped));
  dom.button.onclick();
});

test('slow first delivery gets a usable buffer and manual re-sync returns to the normal target',async()=>{
  const {dom,paint,flush,packet,waiting,state,tick,started}=livePage();
  await flush();dom.button.onclick();await flush();
  const first=waiting[0].signal;
  tick.time=12.6;
  await packet(4);
  assert.ok(started.length>=1);
  assert.equal(first.aborted,false);
  tick.time+=.5;
  paint();
  assert.match(dom['#lag'].textContent,/extra buffering/);
  state.sync.head=tick.time;state.last=27;
  dom['#resync'].onclick();await flush();
  assert.equal(first.aborted,true);
  await packet(1); // An already cancelled request may still settle.
  await packet(5);
  tick.time+=.25;
  paint();
  assert.match(dom['#lag'].textContent,/1\.8 s$/);
  dom.button.onclick();
});

test('a burst of transport cuts is coalesced and stop cancels the pending join',async()=>{
  const {dom,flush,packet,waiting,state}=livePage();
  await flush();dom.button.onclick();await flush();
  for(let i=0;i<3;i++){
    state.sync.revision++;
    await packet(0,409);
  }
  assert.equal(waiting.length,0);
  assert.match(dom.p.textContent,/Waiting for host/);
  dom.button.onclick();
  await new Promise(resolve=>setTimeout(resolve,1550));
  assert.equal(waiting.length,0);
});

test('automatic tab clock reads audible samples, opts out and never moves a playing source',async()=>{
  const messages=[], channels=[];
  const {tick,dom,flush,packet,paint,started,waiting}=livePage(class {
    constructor(name){channels.push(name);}
    postMessage(data){messages.push(data);}
    close(){}
  });
  await flush();dom.button.onclick();await flush();
  await packet(4);
  const count=started.length;
  tick.time=10.5;paint();
  assert.deepEqual(channels,['mariana.delay.'+'r'.repeat(22)]);
  const sample=messages.at(-1);
  assert.deepEqual(Object.keys(sample).sort(),['at','frameMs','ms','sender']);
  assert.ok(sample.ms>=1700 && sample.ms<=2600);
  assert.equal(sample.frameMs+sample.ms,10500);
  tick.time=10.56;paint();
  assert.equal(messages.at(-1).frameMs-sample.frameMs,60);
  assert.equal(waiting[0].headers['X-Mariana-Timing'],undefined);
  dom['#clock-enabled'].checked=false;
  dom['#clock-enabled'].onchange();
  tick.time=10.9;paint();
  assert.equal(messages.at(-1).ended,true);
  assert.equal(started.length,count);
  assert.ok(started.every(entry=>!entry.node.stopped));
  dom.button.onclick();
});

test('a burst of late audio never unmutes one isolated packet or fades every boundary',async()=>{
  const {dom,tick,packet,flush,started,waiting,ctx,paint}=livePage();
  const envelopes=[];
  ctx.createGain=()=>{
    const events=[];
    envelopes.push(events);
    return {connect(){},gain:{
      setValueAtTime:(v,t)=>events.push(['set',v,t]),
      linearRampToValueAtTime:(v,t)=>events.push(['ramp',v,t]),
      cancelScheduledValues:t=>events.push(['cancel',t]),
    }};
  };
  await flush();dom.button.onclick();await flush();await packet(4);
  const signal=waiting[0].signal;
  assert.equal(envelopes[1].at(-1)[0],'cancel');
  assert.equal(envelopes[2].at(-1)[1],0);
  for(const count of [2,4,6]){
    tick.time=started.at(-1).when+.56;
    const prior=started.length;
    for(let i=1;i<count;i++){
      await packet();
      assert.equal(started.length,prior);
      tick.time+=.27;
    }
    paint();
    assert.equal(dom.p.textContent,'Buffering...');
    await packet();
    assert.equal(started.length,prior+count);
    assert.ok(started[prior].when>=tick.time+.38);
    assert.equal(started[prior].offset,0);
    assert.equal(envelopes[prior+1][0][1],0);
    for(let j=prior+1;j<started.length;j++){
      assert.ok(Math.abs(started[j].when-started[j-1].when-.48)<1e-6);
    }
    assert.equal(signal.aborted,false);
  }
  dom.button.onclick();
});

test('a transient relay error cannot authorize a cut and a seek during refill cancels the old blocks',async()=>{
  const {dom,packet,flush,started,waiting,state,tick}=livePage();
  await flush();dom.button.onclick();await flush();await packet(4);
  const original=waiting[0];
  await packet(0,409);
  assert.equal(original.signal.aborted,false);
  assert.ok(started.every(row=>!row.node.stopped));
  await new Promise(resolve=>setTimeout(resolve,420));
  assert.equal(waiting[0].path,original.path);
  tick.time=11.2;
  await packet();
  assert.equal(started.length,2);
  state.sync.revision++;
  await packet(0,409);
  assert.equal(original.signal.aborted,true);
  assert.equal(started.length,2);
  assert.ok(waiting[0].path.endsWith('v=2'));
  dom.button.onclick();
});

test('six minutes of irregular arrivals recover in place, with no seek or overlapping nodes',async()=>{
  const {dom,packet,flush,started,waiting,state,tick,poll}=livePage();
  await flush();dom.button.onclick();await flush();await packet(4);
  const signal=waiting[0].signal;
  for(let i=1;i<=750;i++){
    const k=i%120;
    tick.time=10+i*.48+(k===0 ? 1.9 : k<5 && i>=120 ? 1.9-k*.45 : 0);
    state.sync.head=tick.time;
    state.last=Math.floor(tick.time/.48);
    if(i%3===0)await poll();
    await packet();
    assert.equal(waiting.length,1);
    assert.equal(signal.aborted,false);
  }
  assert.equal(started.length,752);
  for(let i=1;i<started.length;i++){
    assert.ok(started[i].when+1e-6>=started[i-1].when+.48-started[i-1].offset);
  }
  assert.ok(started.every(row=>!row.node.stopped));
  dom.button.onclick();
});
