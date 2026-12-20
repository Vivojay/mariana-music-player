import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const src=file=>readFileSync(new URL('../web/player/'+file,import.meta.url),'utf8');
const library=JSON.parse(readFileSync(new URL('../mariana/pulse_presets.json',import.meta.url)));
function local(sampleRate=48000) {
  let Processor;
  const messages=[];
  const box=vm.createContext({MarianaPulseLibrary:library,URL,sampleRate,
    AudioWorkletProcessor:class {constructor(){this.port={postMessage:m=>messages.push(m)};}},
    registerProcessor:(_name,ctor)=>{Processor=ctor;}});
  vm.runInContext(src('portable-pulse.js'),box);
  vm.runInContext(src('effect-worklet.js'),box);
  const pulse=box.MarianaPortablePulse.create(), processor=new Processor();
  const send=data=>processor.port.onmessage({data});
  const publish=(extra={})=>send({layers:[],pulse:pulse.plan(),...extra});
  function edit(line,position=0) {
    const result=pulse.prepare(line.split(' '),position);
    if (typeof result==='string') return result;
    pulse.commit(result);
    return pulse.status();
  }
  function render(l,r=l,quantum=128) {
    const out=[new Float32Array(l.length),new Float32Array(l.length)];
    for (let i=0;i<l.length;i+=quantum) {
      const slice=x=>x.subarray(i,i+quantum);
      assert.equal(processor.process([r?[slice(l),slice(r)]:[slice(l)]],[out.map(slice)]),true);
    }
    return out;
  }
  return {box,pulse,publish,send,edit,render,messages};
}
const fill=(len,value=1)=>new Float32Array(len).fill(value);

test('all paired bank choices commit atomically and undo a mixed selection',()=>{
  const {pulse,edit}=local();
  const view=()=>pulse.view('pulse');
  for(let time=1;time<=15;time++) for(let volume=1;volume<=15;volume++) {
    edit('combine '+time+' '+volume);
    const result=view();
    assert.ok(result.matches.time.includes(time));
    assert.ok(result.matches.volume.includes(volume));
  }
  edit('combine 4 11');
  for(const bad of ['1','2 16','3 0','2 3 4']) assert.throws(()=>edit('combine '+bad));
  edit('combine 4 11');
  edit('undo-bank');
  for(const lane of ['time','volume']) assert.ok(view().matches[lane].includes(15));
});

test('local catalogue covers all 15 layouts, 1,080 pad addresses and 432 assignments',()=>{
  const {pulse,edit,publish,render}=local(1000);
  assert.equal(edit('banks').split('\n').length,15);
  assert.match(edit('find time 1/2 Speed'),/bank-4-pad-31/);
  assert.match(edit('presets time half'),/half-speed/);
  assert.match(edit('pads volume'),/36\./);
  const {time,volume}=pulse.view('presets');
  assert.equal(time.flatMap(g=>g.slots).length,216);
  assert.equal(volume.flatMap(g=>g.slots).length,216);
  edit('on'); edit('sync now');
  const signal=Float32Array.from({length:128},(_,i)=>.5*Math.sin(2*Math.PI*i/17));
  for(let bank=1;bank<=15;bank++) {
    edit('bank '+bank);
    const view=pulse.view('pulse');
    for (const lane of ['time','volume']) {
      assert.ok(view.matches[lane].includes(bank));
      assert.equal(view.pads[lane].length,36);
      assert.equal(view.padCurves[lane].length,36);
    }
    for(let slot=1;slot<=36;slot++) {
      edit('pair '+slot+' '+slot);
      publish();
      const [l,r]=render(signal,null);
      assert.ok(l.every(x=>Number.isFinite(x)&&Math.abs(x)<=1));
      assert.deepEqual(l,r);
    }
  }
});

test('lane edits preserve bypass and undo, detect stale writes, reject malformed or excessive snapshots',()=>{
  const {pulse,edit}=local();
  assert.equal(pulse.plan(),null);
  edit('bank 4 time');
  const saved=pulse.snapshot();
  assert.equal(saved.bank.volume[0].name,'Full');
  edit('assign volume 2 bank-4-pad-5');
  edit('undo-bank');
  assert.equal(pulse.snapshot().bank,saved.bank);
  edit('assign time 2 half-speed');
  edit('steps volume 3 100 20 65 0');
  const stamp=pulse.view('pulse').padVersions.volume;
  edit('point volume 3 '+stamp+' add 12 35 smooth');
  assert.throws(()=>edit('point volume 3 '+stamp+' 2 13 20 in'),/active pad changed/);
  assert.match(edit('curve volume 3'),/35% · smooth/);
  edit('remove volume 3 2');
  edit('transform volume 3 invert');
  edit('transform volume 3 repeat');
  assert.equal(pulse.snapshot().bank.volume[2].points.length,9);
  edit('transform volume 3 flatten');
  assert.equal(pulse.snapshot().bank.volume[2].points[0][1],1);
  const before=pulse.snapshot();
  edit('hybridize time');
  assert.ok(pulse.snapshot().bank.time.every((slot,i)=>i%2===1 || slot===before.bank.time[i]));
  edit('randomize volume');
  assert.equal(new Set(pulse.snapshot().bank.volume).size,36);
  assert.equal(pulse.plan(),null);
  for (const bad of ['bank 16','point time 2 1 4 2 out','steps volume 3 -1 1','steps time 1 9 1',
    'remove time 1 1','set hq true','set phase NaN','time 37','bpm 39','mix time 101','sync bad','assign time 1 nope',
    'beats 3','set tension Infinity','pair 0 4','set attack 501','set release -1','align']) assert.throws(()=>edit(bad));
  for (const corrupt of [s=>s.version++,s=>s.knobs.dc=1,s=>s.knobs.volumeSlot=99,
    s=>s.bank.time[0].name='\x00',s=>s.bank.volume.length--,s=>s.bank.time[0].points[0][1]=9,
    s=>s.bank.time[0].points=Array(130).fill([0,0,'hold']),s=>s.knobs.tension=NaN]) {
    const copy=structuredClone(saved);
    corrupt(copy);
    assert.throws(()=>pulse.restore(copy));
  }
  assert.equal(pulse.restore(saved),saved);
});

test('stereo worklet matches native 48 kHz Pulse at 14 sample offsets including quantum boundaries',()=>{
  const {edit,publish,render}=local();
  for (const cmd of ['bank 4','bpm 180','beats 1','pair 31 5','set hq on','set dc on','set compensate on',
    'set tension 30','set phase 0.0625','set attack 8','set release 40','on']) edit(cmd);
  publish();
  const [l,r]=render(Float32Array.from({length:48000},(_,i)=>.35*Math.sin(2*Math.PI*223*i/48000)),
    Float32Array.from({length:48000},(_,i)=>.4*Math.cos(2*Math.PI*510*i/48000)));
  // Native Pulse.render, identical stereo signal, 128-frame buffers at 180 BPM.
  const native=[
    [0,0,.3993721902],[1,.0101992367,.3978556991],[64,.3109395206,-.1616661996],
    [127,-.2181011438,-.2412274480],[128,-.2262898237,-.2619437575],
    [1007,-.2043097466,-.2516301572],[2176,.1621033996,.1897406429],
    [2800,.0336264893,.0024280886],[5001,.2279967219,.1665694118],
    [11977,-.2864168286,-.0232775118],[16392,.2908110619,.1892233938],
    [20007,.3441302180,-.3162651062],[31700,-.1319651902,-.1695680618],
    [47321,-.0136019131,-.2606583536],
  ];
  for (const [i,a,b] of native) {
    assert.ok(Math.abs(l[i]-a)<1e-6 && Math.abs(r[i]-b)<1e-6,'sample '+i+' · '+l[i]+' / '+r[i]);
  }
});

test('pad quantization lands inside a buffer, meters report active pads, seek and bypass drop old audio',()=>{
  const {edit,publish,render,send,messages}=local(1000);
  for (const cmd of ['pair 1 1','beats 1','set attack 0','set release 0','set declick off','on']) edit(cmd);
  publish();
  render(fill(210,.3));
  edit('steps volume 4 0 0');
  publish();
  const [left]=render(fill(310,.38),null,41);
  assert.equal(left[289],Math.fround(.38));
  assert.equal(left[290],0);
  assert.ok(messages.some(m=>m.meters[0][5].pending));
  render(fill(130));
  assert.equal(messages.at(-1).meters[0][5].volume,4);
  edit('sync now');edit('volume 1');edit('steps time 1 0.5 0.5');
  publish();
  assert.equal(render(fill(20,0))[0][0],Math.fround(.38));
  send({pulseTransport:{paused:true,position:0}});
  assert.deepEqual(render(fill(10,0))[0],fill(10,0));
  send({pulseTransport:{paused:false,position:1}});
  assert.deepEqual(render(fill(100,0))[0],fill(100,0));
  edit('align',1.2);
  assert.match(edit('status'),/Phase 2.4/);
  edit('bypass'); publish();
  assert.deepEqual(render(fill(40,.7))[0],fill(40,.7));
});

test('Pulse runs after the local effects rack, controls both mixes and keeps a bounded history',()=>{
  const {edit,publish,render}=local(1000);
  for(const cmd of ['steps time 1 8 8','steps volume 1 0 0','mix volume 50','mix time 50','bpm 40',
    'set attack 0','set release 0','set declick off','on']) edit(cmd);
  publish({layers:[{rack:{swap:100}}]});
  const a=fill(25000,0), b=fill(25000,0);
  b[1]=.9;
  const [l,r]=render(a,b);
  assert.equal(l[1],Math.fround(.45));
  assert.equal(l[12001],Math.fround(.225));
  assert.equal(l[24001],0);
  assert.ok(r.every(x=>x===0));
});

class Element {
  children=[]; dataset={}; attrs={}; events={};
  constructor(tag){this.tag=tag;}
  append(e){this.children.push(e);}
  replaceChildren(){this.children=[];}
  setAttribute(k,v){this.attrs[k]=v;}
  addEventListener(name,fn){this.events[name]=fn;}
  walk(){return [this,...this.children.flatMap(e=>e.walk())];}
  get(name){return this.walk().find(e=>e.textContent===name||e.attrs['aria-label']===name);}
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));

test('Flow and Console edit the same local insert and recall its rack without calling a paired host',async()=>{
  const {box,send,render,messages}=local(1000);
  const element=new Element('audio'), panel=new Element('div'), editor=new Element('details');
  const values=new Map(), calls=[];
  let allow=true;
  let now=0;
  box.performance={now:()=>now};
  const window={addEventListener(){},MarianaProfiles:{key:s=>'listener:'+s},
    MarianaSpeech:{async setRack(audio,data,_url,enabled){
      assert.equal(audio,element);
      if (!allow) return false;
      calls.push([data,enabled]);
      send(data);
      return true;
    }}};
  Object.assign(box,{window,document:{currentScript:{src:'https://localhost/effect-studio.js'},createElement:t=>new Element(t)},
    localStorage:{getItem:key=>values.get(key),setItem:(key,v)=>values.set(key,v)},
    MarianaFxCatalogue:{groups:{Factory:{dry:{},left:{balance:-100}}},controls:{balance:[-100,100,0],mix:[0,100,100]}},
    setTimeout,clearTimeout});
  vm.runInContext(src('studio-desk.js'),box);
  vm.runInContext(src('effect-studio.js'),box);
  const studio=window.MarianaEffects.mount(id=>({'fx-pulse':editor,'fx-pulse-panel':panel})[id],element,()=>null);
  const cmd=line=>studio.command(line.split(' '));
  const click=async label=>{panel.get(label).onclick();await tick();};
  await cmd('pulse open'); editor.events.toggle(); await tick();
  assert.equal(panel.get('Pulse bank').children.length,16);
  assert.equal(panel.get('Service inspector'),undefined);
  assert.equal(panel.get('Envelope editor'),undefined);
  assert.equal(panel.get('Mixxx'),undefined);
  assert.equal(panel.walk().filter(e=>e.tag==='button' && /^(time|volume) \d+ /.test(e.attrs['aria-label'])).length,72);
  await click('Tap tempo');
  assert.ok(panel.get('Tap again').disabled);
  now=400;
  await click('Tap tempo');
  await click('Set 150 BPM');
  assert.match(await cmd('pulse status'),/150 BPM/);
  panel.get('Pulse bank').value='4';await click('Load bank');
  await click('time 31 1/2 Speed');
  assert.equal(calls.length,0);
  allow=false;
  await assert.rejects(cmd('pulse on'),/playing dry/);
  assert.match(await cmd('pulse status'),/Pulse off/);
  allow=true;
  await click('Enable');
  assert.equal(calls.at(-1)[0].pulse.timeSlot,30);
  await cmd('pulse sync now');
  await cmd('pulse steps volume 3 80 20 70');
  await cmd('preset left');
  render(fill(220,.5));
  element.events['mariana-fx-meter']({detail:messages.at(-1).meters});
  assert.match(await cmd('pulse meters'),/Pulse T31 \/ V3/);
  assert.ok(panel.get('Pulse cycle position').value>0);
  element.events.pause();
  assert.equal(panel.get('Pulse cycle position').value,0);
  assert.match(await cmd('pulse curve volume 3'),/80% · hold/);
  await cmd('save stage');
  const key='listener:mariana.fx.stage', saved=JSON.parse(values.get(key));
  assert.equal(saved.pulse.bank.volume[2].name,'Custom volume 3');
  await cmd('off');
  assert.equal(calls.at(-1)[1],false);
  element.events['mariana-fx-meter']({detail:messages.at(-1).meters});
  assert.equal(await cmd('pulse meters'),'No active Pulse signal.');
  await cmd('load stage');
  const [rack,enabled]=calls.at(-1);
  assert.equal(enabled,true);
  assert.equal(rack.layers[0].rack.balance,-100);
  assert.equal(rack.pulse.volumeSlot,2);
  assert.equal(panel.get('volume 3 Custom volume 3').attrs['aria-pressed'],'true');
  const count=calls.length;
  saved.pulse.bank.time.length=0;
  values.set(key,JSON.stringify(saved));
  await assert.rejects(cmd('load stage'));
  assert.equal(calls.length,count);
  values.set(key,JSON.stringify({version:1,layers:saved.layers}));
  await cmd('load stage');
  assert.equal(calls.at(-1)[0].pulse,undefined);
  await cmd('pulse close');
  assert.equal(editor.open,false);
});

test('local playback routing preserves one worklet connection and forwards pause, seek and reset',async()=>{
  class AudioNode {
    connections=[];gain={value:1};
    connect(target){this.connections.push(target);}
    disconnect(){this.connections=[];}
  }
  const calls=[], nodes=[];
  const audio=new EventTarget();
  audio.currentTime=6; audio.paused=false;
  class Worklet extends AudioNode {
    parameters=new Map([['maxReduction',{value:0}]]);
    constructor(context,name) {
      super(); this.name=name; nodes.push(this);
      this.port={postMessage:m=>calls.push([name,m])};
    }
  }
  const window={AudioWorkletNode:Worklet,AudioContext:class {
    audioWorklet={async addModule(){}};
    state='running';
    destination=new AudioNode();
    async resume(){}
    createMediaElementSource(){return new AudioNode();}
    createGain(){return new AudioNode();}
  }};
  vm.runInNewContext(src('speech-dsp.js'),{AudioWorkletNode:Worklet,window,URL,
    document:{currentScript:{src:'https://localhost/speech-dsp.js'}}});
  const set=enabled=>window.MarianaSpeech.setRack(audio,{layers:[],pulse:{}},'effects.js',enabled);
  assert.ok(await set(true));
  assert.ok(await set(true));
  assert.equal(nodes.length,2);
  assert.equal(nodes[1].connections.length,1);
  assert.equal(calls.at(-1)[1].position,6);
  audio.dispatchEvent(new Event('pause'));
  assert.equal(calls.at(-1)[1].pulseTransport.paused,true);
  audio.currentTime=12;
  audio.dispatchEvent(new Event('seeking'));
  assert.ok(calls.some(([name,m])=>name==='mariana-effects' && m==='reset'));
  audio.dispatchEvent(new Event('seeked'));
  assert.equal(calls.at(-1)[1].pulseTransport.position,12);
  assert.ok(await set(false));
  assert.equal(nodes[1].connections.length,0);
  assert.equal(calls.at(-1)[1].layers.length,0);
});

test('portable copy and swap preserve pad selection and restore one or both edited lanes',()=>{
  const {pulse,edit}=local();
  edit('steps volume 1 0 50 75 100');
  edit('steps time 1 0 1 3 0');
  edit('pair 4 7');
  const before=pulse.snapshot();
  for(const op of ['copy','swap'])for(const scope of ['time','volume','both']){
    edit(op+' '+scope+' 1 36');
    const after=pulse.snapshot();
    assert.deepEqual(after.knobs,before.knobs);
    assert.equal(after.enabled,before.enabled);
    for(const lane of ['time','volume']){
      if(scope===lane||scope==='both'){
        assert.deepEqual(after.bank[lane][35],before.bank[lane][0]);
        assert.deepEqual(after.bank[lane][0],before.bank[lane][op==='copy'?0:35]);
      }else assert.deepEqual(after.bank[lane],before.bank[lane]);
    }
    edit('copy both 2 2');
    for(const bad of ['copy both 0 1','swap time 2 37','copy both 1','swap all 1 2','copy volume 001 2'])
      assert.throws(()=>edit(bad));
    edit('undo-bank');
    assert.deepEqual(pulse.snapshot().bank,before.bank);
  }
});
