import assert from 'node:assert/strict';
import test from 'node:test';
import '../web/player/companion-flow.js';
const {positionAt} = globalThis.MarianaPairedFlow;

test('interpolates playing clocks and stops extrapolating after missed updates', () => {
  const playing = {state:'playing',position_seconds:25,duration_seconds:40,playback_rate:1.5};
  assert.equal(positionAt(playing,.5),25.75);
  assert.equal(positionAt(playing,300),27.025);
  assert.equal(positionAt({...playing,state:'paused'},.5),25);
  assert.equal(positionAt({...playing,state:'seeking'},.5),25);
  assert.equal(positionAt({...playing,duration_seconds:25.3},.5),25.3);
  assert.equal(positionAt({...playing,region:{active:true,end_seconds:25.4}},.5),25.4);
});

test('the paired transport selects the visible pause glyph during playback and crossfades', async () => {
  const {readFile} = await import('node:fs/promises');
  const css = await readFile(new URL('../web/player/companion.css', import.meta.url), 'utf8');
  const elements = new Map();
  function byId(id) {
    if (!elements.has(id)) elements.set(id, {
      dataset:{}, options:[{value:'1'}], addEventListener(){}, setAttribute(){},
    });
    return elements.get(id);
  }
  const original = globalThis.document;
  try {
    globalThis.document = {activeElement:null};
    const flow = globalThis.MarianaPairedFlow.mount({byId});
    const button = byId('native-play-pause');
    for (const state of ['playing','crossfading','paused']) {
      flow.update({state});
      assert.equal(button.dataset.glyph, state === 'paused' ? 'play' : 'pause');
      assert.equal(button.textContent, state === 'paused' ? 'Play' : 'Pause');
      if (state !== 'paused') assert.ok(css.includes(`#native-play-pause[data-glyph=${button.dataset.glyph}]::before`));
    }
  } finally {
    if (original === undefined) delete globalThis.document;
    else globalThis.document = original;
  }
});

test('window-relative picture clock respects pauses, caps latency and follows seeks', () => {
  const {pictureClock} = globalThis.MarianaPairedFlow;
  const data = {playing:true, offset:20, end:30, position:24, rate:2};
  assert.deepEqual(pictureClock(data, 0, 1.5), {seconds:4.3, seek:true, rate:2});
  assert.deepEqual(pictureClock({...data, playing:false}, 4.08, 1), {seconds:4, seek:true, rate:2});
  assert.deepEqual(pictureClock({...data, position:8}, 0, 0), {seconds:0, seek:false, rate:2});
  assert.equal(pictureClock({...data, position:29.99}, 8, 1).seconds, 10);
  assert.equal(pictureClock({...data, rate:NaN}, 4, 0).rate, 1);
});

test('small drift preserves cadence without repeated picture seeks', () => {
  const {pictureClock} = globalThis.MarianaPairedFlow;
  const data = {playing:true, offset:5, position:7, rate:1};
  assert.deepEqual(pictureClock(data, 2.1, 0), {seconds:2, seek:false, rate:1});
  assert.deepEqual(pictureClock(data, 1.9, 0), {seconds:2, seek:false, rate:1});
  assert.deepEqual(pictureClock(data, 2.02, 0), {seconds:2, seek:false, rate:1});
});

test('all relative assets in the shared Flow home stylesheet ship with the app', async () => {
  const {readFile, stat} = await import('node:fs/promises');
  const sheet = new URL('../desktop/editorialHome.css', import.meta.url);
  const css = await readFile(sheet, 'utf8');
  const assets = [...css.matchAll(/url\(\s*(['"]?)([^'")]+)\1\s*\)/gi)]
    .map(match => match[2].trim()).filter(path => !/^(?:[a-z]+:|#|\/\/)/i.test(path));
  assert.ok(assets.includes('./home-cover.webp'));
  for (const path of assets) {
    const asset = await stat(new URL(path, sheet));
    assert.ok(asset.isFile() && asset.size > 0, path);
  }
});

test('a missing editorial bundle cannot interrupt native session startup', async () => {
  await import('../web/player/companion-home.js');
  assert.equal(globalThis.MarianaPairedHome.mount({root:{}}), null);
});

test('Flow uses the shared image and only requests confirmed, current-item host downloads', async () => {
  const {readFileSync} = await import('node:fs');
  const {runInNewContext} = await import('node:vm');
  const elements = new Map(), jobs = [];
  function byId(key) {
    if (!elements.has(key)) elements.set(key,{
      dataset:{},options:[{value:'1'}],setAttribute(){},getAttribute(){},removeAttribute(k){delete this[k];},
      querySelectorAll:()=>[],addEventListener(){},
    });
    return elements.get(key);
  }
  let art, image, confirm = false;
  const browser = {document:{},performance,clearTimeout,confirm:()=>confirm,requestAnimationFrame(){},cancelAnimationFrame(){},
    MarianaListeningTools:(seek,clock,request,options)=>{
      art = options.art;
      return {share(){},update(state){image = state;}};
    }};
  runInNewContext(readFileSync(new URL('../web/player/companion-flow.js',import.meta.url),'utf8'),browser);
  const flow = browser.MarianaPairedFlow.mount({byId,send:data=>jobs.push(JSON.stringify(data)),clock:String});
  const state = {occurrence:'one',media_id:'track',state:'playing',audio_downloadable:true,cover_state:'disabled'};
  const audio = byId('native-audio-request'), lookup = byId('native-cover-request'), link = byId('native-cover-save');
  flow.setEnabled(true,true,['library']);
  flow.update(state);
  assert.ok(audio.hidden && lookup.hidden);
  flow.setEnabled(true,true,['downloads','library']);
  flow.update(state);
  assert.ok(!audio.hidden && !lookup.hidden);
  audio.onclick();
  assert.equal(jobs.length,0);
  confirm = true;
  audio.onclick();
  await new Promise(resolve=>setImmediate(resolve));
  lookup.onclick();
  await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(jobs.map(text=>JSON.parse(text)),[
    {action:'download-audio',occurrence:'one'},{action:'download-art',occurrence:'one'},
  ]);
  flow.update({...state,cover_key:'available',cover_state:'ready',live:true});
  assert.ok(lookup.hidden && audio.hidden);
  assert.equal(art.trigger,byId('native-artwork'));
  assert.equal(image.key,'available');
  art.onImage('blob:example','image/jpeg',{title:'../../A'});
  assert.equal(link.href,'blob:example');
  assert.equal(link.download,'A-cover.jpg');
  art.onImage(null,null,{});
  assert.ok(link.hidden && !link.href);
});

async function pairedWidget(file) {
  const {readFileSync} = await import('node:fs');
  const {runInNewContext} = await import('node:vm');
  function node(tagName) {
    return {tagName,children:[],events:{},setAttribute(){},removeAttribute(){},focus(){},
      append(...items){this.children.push(...items);},replaceChildren(...items){this.children=items;},
      addEventListener(type,fn){this.events[type]=fn;},removeEventListener(type){delete this.events[type];}};
  }
  const button = node('button');
  const document = {body:node('body'),createElement:node,getElementById:()=>button};
  const env = {performance,document,clearTimeout,setTimeout,cancelAnimationFrame(){}};
  runInNewContext(readFileSync(new URL('../web/player/'+file,import.meta.url),'utf8'),env);
  return {env,node};
}

test('paired library scrolls the workspace through 400 rows and returns to a new match', async () => {
  const {env,node} = await pairedWidget('library-view.js');
  const list = node('UL'), input = node('input'), workspace = node('main'), more = node('button');
  workspace.getBoundingClientRect = ()=>({top:40,bottom:730});
  list.getClientRects = ()=>[{}];
  list.getBoundingClientRect = ()=>({top:140-workspace.scrollTop,bottom:740});
  input.form = {getBoundingClientRect:()=>({bottom:132})};
  const loads = [];
  const view = env.MarianaLibraryView.mount({list,input,workspace,more,status:node('span'),actions:()=>[],
    load:async (q,offset)=>{
      loads.push([q,offset]);
      return {total:q ? 1 : 440,rows:Array.from({length:q ? 1 : 40},(_,i)=>({title:'Item '+(offset+i)}))};
    }});
  const flush = ()=>new Promise(resolve=>setImmediate(resolve));
  view.search('',true);
  await flush();
  assert.equal(list.events.scroll,undefined);
  for (let i=0; i<10; i++) {
    workspace.scrollTop = 500+i*1000;
    workspace.events.scroll();
    workspace.events.scroll();
    await flush();
  }
  assert.equal(list.children.length,440);
  assert.equal(loads.length,11);
  assert.deepEqual(loads.at(-1),['',400]);
  assert.ok(more.hidden);
  view.search('one',true);
  await flush();
  assert.equal(list.children.length,1);
  assert.equal(workspace.scrollTop,0);
  view.destroy();
  assert.equal(workspace.events.scroll,undefined);
});

test('listener timing remembers a device base and a distinct trim per recording without host commands', async () => {
  const storage = new Map(), commands = [];
  async function open(store) {
    const {env} = await pairedWidget('listening-lyrics.js');
    env.localStorage={getItem:key=>store.get(key),setItem:(key,value)=>store.set(key,value)};
    const panel=env.MarianaListeningLyrics.mount({paired:true,publicListener:true,request:cmd=>commands.push(cmd)});
    panel.toggle(true);
    const timing=env.document.body.children[0].children.find(el=>el.className==='lyric-adjust').children[1];
    const track=(id,n)=>({occurrence:n,media_id:id,state:'playing',listener_target:{delay:1.8}});
    const cue=(id,n)=>panel.update({state:'timed',offset_ms:150},track(id,n));
    cue('A','one');
    const [out,earlier,reset,later]=timing.children;
    const fields=timing.children.find(el=>el.tagName==='details').children;
    const click=name=>fields.find(el=>el.textContent===name).onclick();
    const [code,base]=fields.filter(el=>el.tagName==='input');
    return {panel,timing,track,cue,out,earlier,reset,later,click,code,base};
  }
  const a=await open(storage);
  assert.match(a.out.textContent,/1800 ms · room target/);
  a.base.value='5800'; a.click('Set delay');
  a.earlier.onclick(); a.earlier.onclick();
  assert.match(a.out.textContent,/5800 ms · manual/);
  assert.match(a.out.textContent,/device -200 ms/);
  assert.match(a.out.textContent,/PC1 recording \+150 ms/);
  a.panel.setBusy(true);a.later.onclick();a.panel.setBusy(false);
  a.cue('B','two');
  assert.match(a.out.textContent,/device 0 ms/);
  assert.match(a.out.textContent,/5800 ms/);
  a.later.onclick();
  const b=await open(storage), other=await open(new Map());
  assert.match(other.out.textContent,/1800 ms/);
  assert.match(other.out.textContent,/device 0 ms/);
  assert.match(b.out.textContent,/5800 ms/);
  assert.match(b.out.textContent,/device -200 ms/);
  b.cue('B','three');
  assert.equal(b.panel.clockRequest(b.track('B','three')).trimMs,100);
  b.reset.onclick();assert.match(b.out.textContent,/device 0 ms/);
  b.cue('A','four');assert.match(b.out.textContent,/device -200 ms/);
  b.code.value='11223344';b.click('Link');
  assert.equal(b.panel.clockRequest(b.track('A','four')).code,'11223344');
  assert.equal(b.panel.clockRequest(b.track('A','four')).baseMs,null);
  assert.doesNotMatch(JSON.stringify([...storage]),/11223344/);
  b.panel.update({state:'plain'},b.track('A','four'));
  assert.equal(b.timing.hidden,true);
  b.panel.allow(false);
  assert.equal(b.panel.clockRequest({}).code,'');
  assert.deepEqual(commands,[]);
});

test('a named device writes a bounded trim to its own profile and never sends a shared offset',async()=>{
  const {env}=await pairedWidget('listening-lyrics.js');
  const requests=[];
  const panel=env.MarianaListeningLyrics.mount({paired:true,request:()=>assert.fail(),publicListener:true,
    saveTiming:data=>requests.push({...data})});
  panel.toggle(true);
  const timing=env.document.body.children[0].children.find(el=>el.className==='lyric-adjust').children[1];
  panel.update({state:'timed',offset_ms:75},{occurrence:'one',media_id:'A',listener_target:{delay:1.8}},
    {baseMs:null,lagMs:5800,source:'measured',profile:true,trimMs:-59980});
  assert.match(timing.children[0].textContent,/5800 ms · linked estimate/);
  timing.children[1].onclick();
  await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(requests,[{occurrence:'one',baseMs:null,trimMs:-60000}]);
  assert.equal(timing.children[1].disabled,true);
  assert.match(timing.children[0].textContent,/PC1 recording \+75 ms/);
});

test('host and listener estimates stay separate, rate-aware and bounded during reconnects', () => {
  const {listenerLabel} = globalThis.MarianaPairedFlow;
  const state = {state:'playing',position_seconds:23.6,playback_rate:2};
  const clock = seconds => seconds.toFixed(2);
  assert.equal(listenerLabel(state,0,clock),'');
  state.listener_target={delay:1.8,age:3};
  assert.match(listenerLabel(state,0,clock),/20\.00/);
  assert.match(listenerLabel(state,.25,clock),/20\.50/);
  assert.match(listenerLabel(state,2,clock),/stale/);
  assert.match(listenerLabel({...state,state:'paused'},0,clock),/follows the host/);
  state.listener_target.age=.5;
  assert.match(listenerLabel(state,.25,clock),/syncing/);
});

test('following Tune-in is a per-tab display choice with no adjustment command', async () => {
  const {env} = await pairedWidget('listening-lyrics.js');
  const jobs=[];
  const panel=env.MarianaListeningLyrics.mount({paired:true,request:cmd=>jobs.push(cmd)});
  panel.toggle(true);
  const timing=env.document.body.children[0].children.find(el=>el.className==='lyric-adjust').children[1];
  const toggle=timing.children.at(-1);
  const playback={occurrence:'song',listener_target:{delay:1.8,age:3}};
  panel.update({state:'timed',offset_ms:150},playback);
  assert.equal(toggle.hidden,false);
  toggle.onclick();
  assert.equal(panel.followingRoom(),true);
  assert.match(timing.children[0].textContent,/PC1 recording \+150 ms/);
  panel.update({state:'timed'}, {occurrence:'song'});
  assert.equal(toggle.hidden,true);
  assert.equal(panel.followingRoom(),false);
  assert.deepEqual(jobs,[]);
});

test('browser delay tracks a single listener and drops old, stale or stopped samples',async()=>{
  const {env}=await pairedWidget('listening-lyrics.js');
  const channels=[];
  env.BroadcastChannel=class {
    constructor(name){this.name=name;channels.push(this);}
    close(){this.closed=true;}
  };
  let time=10000;
  env.Date={now:()=>time};
  const panel=env.MarianaListeningLyrics.mount({paired:true,publicListener:true,request:()=>assert.fail()});
  const target={listener_target:{timingRoom:'r'.repeat(22)},occurrence:'test'};
  const get=()=>panel.clockRequest(target);
  assert.equal(get().autoLag,undefined);
  const ch=channels[0];
  assert.equal(ch.name,'mariana.delay.'+'r'.repeat(22));
  ch.onmessage({data:{at:time,ms:5800,sender:'A'}});
  assert.equal(get().autoLag,5800);
  ch.onmessage({data:{at:time,ms:4300,sender:'B'}});
  assert.equal(get().autoLag,5800);
  time+=4600;
  assert.equal(get().autoLag,undefined);
  ch.onmessage({data:{at:time,ms:4300,sender:'B'}});
  assert.equal(get().autoLag,4300);
  ch.onmessage({data:{ended:true,sender:'B'}});
  assert.equal(get().autoLag,undefined);
  target.listener_target.timingRoom='z'.repeat(22);
  assert.equal(get().autoLag,undefined);
  assert.equal(ch.closed,true);
  ch.onmessage({data:{at:time,ms:5800,sender:'A'}});
  assert.equal(get().autoLag,undefined);
  panel.allow(false);
  assert.equal(channels[1].closed,true);
});

async function phoneLyrics() {
  const {env}=await pairedWidget('listening-lyrics.js');
  let time=10000, next, bus;
  env.performance={now:()=>time};
  env.Date={now:()=>time};
  env.requestAnimationFrame=fn=>{next=fn;return 1;};
  env.cancelAnimationFrame=()=>{next=null;};
  env.BroadcastChannel=class {
    constructor(){bus=this;}
    close(){}
  };
  const panel=env.MarianaListeningLyrics.mount({paired:true,publicListener:true,request:()=>assert.fail()});
  const room='r'.repeat(22), target={listener_target:{timingRoom:room},occurrence:'one',media_id:'A',state:'playing'};
  panel.toggle(true);
  assert.equal(panel.clockRequest(target).precise,true);
  const send=(frameMs,ms=5800)=>bus.onmessage({data:{at:time,ms,frameMs,sender:'A'}});
  const clock={positionMs:16000,rate:1,headMs:44000,room,delayMs:5800,trimMs:100};
  const view={state:'timed',offset_ms:150,source_offset_ms:50,frameClock:clock,ticket:1,
    cueWindow:[{start_ms:0,text:'A'},{start_ms:10000,text:'B'},{start_ms:10400,text:'C'}]};
  const timing={profile:true,baseMs:null,trimMs:100,following:true,source:'browser',lagMs:5800};
  const draw=(transit=0)=>panel.update(view,target,timing,transit);
  const box=env.document.body.children[0];
  const advance=(ms,update)=>{time+=ms;update?.();const cb=next;next=null;cb?.();};
  return {panel,send,draw,clock,view,target,timing,advance,active:box.children[1],following:box.children[2]};
}

test('Auto crosses a line between polls and follows changes in the same song without double counting transit',async()=>{
  const {panel,send,draw,advance,active,following}=await phoneLyrics();
  send(38200);
  draw(340);
  assert.equal(active.textContent,'A');
  assert.equal(following.textContent,'B');
  advance(99);
  assert.equal(active.textContent,'A');
  advance(1);
  assert.equal(active.textContent,'B');
  assert.equal(following.textContent,'C');
  advance(60,()=>send(38000,6160));
  assert.equal(active.textContent,'A');
  advance(60,()=>send(38900,5320));
  assert.equal(active.textContent,'C');
  advance(60,()=>send(null,0));
  assert.match(active.textContent,/Waiting/);
  advance(60,()=>send(38500,5840));
  assert.equal(active.textContent,'B');
  advance(1510);
  assert.equal(active.textContent,'B');
  panel.allow(false);
  advance(60);
  assert.equal(active.textContent,'');
});

test('Auto slews small output corrections and handles a paused host and manual override',async()=>{
  const {send,draw,advance,active,timing,clock}=await phoneLyrics();
  send(38200);draw();
  advance(60,()=>send(38320)); // 60 ms ahead, ease forward instead of jumping over the boundary.
  assert.equal(active.textContent,'A');
  advance(30);
  assert.equal(active.textContent,'B');
  clock.rate=0;
  clock.positionMs=10250;
  draw();
  assert.equal(active.textContent,'A');
  advance(500,()=>send(39900));
  assert.equal(active.textContent,'A');
  clock.rate=2;
  clock.positionMs=21700;
  timing.baseMs=5800;
  timing.source='manual';
  draw(50); // 21700 - 5750 * 2 - 300 = 9900.
  assert.equal(active.textContent,'A');
  advance(51);
  assert.equal(active.textContent,'B');
  advance(1600);
  assert.equal(active.textContent,'B');
});

test('changing rooms discards an old frame and timed selection survives loss of word lanes',async()=>{
  const {send,draw,advance,active,target,panel,clock,timing}=await phoneLyrics();
  send(38900);draw();
  assert.equal(active.textContent,'C');
  target.listener_target.timingRoom=clock.room='t'.repeat(22);
  target.occurrence='two';
  assert.equal(panel.clockRequest(target).autoLag,undefined);
  timing.source='target';
  draw();
  assert.equal(active.textContent,'A');
  advance(110);
  assert.equal(active.textContent,'B');
});

test('per-viewer quality uses measured throughput, a cooldown and independent manual limits',()=>{
  const auto=globalThis.MarianaPairedFlow.pictureQuality(true);
  const other=globalThis.MarianaPairedFlow.pictureQuality(true);
  const high=()=>auto.received(300000,150);
  assert.deepEqual(auto.request('auto'),{autoHeight:360});
  high();
  assert.equal(auto.request().autoHeight,360);
  high();
  assert.equal(auto.request().autoHeight,720);
  high(); high();
  assert.equal(auto.request().autoHeight,1080);
  assert.equal(other.request().autoHeight,360);
  auto.received(2000000,5000);
  assert.equal(auto.request().autoHeight,720);
  high(); high(); high();
  assert.equal(auto.request().autoHeight,720);
  auto.slow();
  assert.equal(auto.request().autoHeight,360);
  for(const height of [360,720,1080])assert.deepEqual(auto.request(String(height)),{quality:height});
  assert.deepEqual(auto.request('anything'),{autoHeight:360});
  assert.equal(globalThis.MarianaPairedFlow.pictureQuality(false).request().autoHeight,1080);
  const saving=globalThis.MarianaPairedFlow.pictureQuality(false,true);
  for(let n=0;n<5;n++)saving.received(400000,80);
  assert.equal(saving.request().autoHeight,360);
});
