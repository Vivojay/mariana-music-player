import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import test from 'node:test';

const src = name => readFileSync(new URL('../web/player/'+name, import.meta.url),'utf8');
function render(config, data, blockSize = 128) {
  let Processor;
  vm.runInNewContext(src('effect-worklet.js'),{AudioWorkletProcessor:class {constructor(){this.port={messages:[],postMessage(message){this.messages.push(message);}};}},
    registerProcessor:(_,p)=>{Processor=p;},sampleRate:48000});
  const p=new Processor();p.port.onmessage({data:config});
  const result=new Float32Array(data.length);
  for(let i=0;i<data.length;i+=blockSize) {
    const block=data.subarray(i,i+blockSize), out=[new Float32Array(block.length),new Float32Array(block.length)];
    p.process([[block,block]],[out]);result.set(out[0],i);
  }
  return {result,p};
}
const tone = hz => Float32Array.from({length:48000},(_,i)=>.25*Math.sin(i*2*Math.PI*hz/48000));

test('real worklet impulse taps, tape stop and bounded stereo output',()=>{
  const signal=new Float32Array(40000);signal[0]=1;
  const {result}=render({delay:100},signal);
  assert.equal(result[0],1);assert.equal(result[10800],.5);
  assert.ok(Math.abs(result[21600]-.28)<.0001);
  assert.equal(render({tapestop:25},tone(221)).result.at(-1),0);
  const vocoder=render({vocoder:95},tone(221)).result;
  assert.ok(vocoder.every(Number.isFinite) && vocoder.some(x=>Math.abs(x)>.03));
});
test('bitcrush holds quantized samples across worklet block boundaries',()=>{
  const data=tone(331).subarray(0,200);
  const {result}=render({bitcrush:100},data,17);
  assert.deepEqual(result,render({bitcrush:100},data).result);
  assert.ok(result.every(x=>x*8===Math.floor(x*8)));
  assert.ok(result.subarray(16,32).every(x=>x===result[16]));
});
test('voice pitch correction and octave shift affect audio',()=>{
  const {result}=render({pitch:12},tone(220));
  let crossings=0;
  for(let i=24000;i<48000;i++) if(result[i-1]<0 && result[i]>=0) crossings++;
  assert.ok(Math.abs(crossings*2-440)<8);
  const {p}=render({tune:100},tone(451));
  assert.ok(Math.abs(p.stages[0].stage.correction-12*Math.log2(440/451))<.045);
});
test('rack commands reach local player, restore a profile-scoped save and report unavailable mic',async()=>{
  let calls=[],stored={};
  const window={addEventListener(){},MarianaSpeech:{async setRack(audio,config){calls.push(config);return true;}},
    MarianaProfiles:{key:s=>'named:'+s}};
  vm.runInNewContext(src('effect-studio.js'),{window,URL,navigator:{},document:{currentScript:{src:'https://localhost/effect-studio.js'}},
    localStorage:{getItem:k=>stored[k],setItem:(k,v)=>stored[k]=v},
    MarianaFxCatalogue:{groups:{Factory:{dry:{},choir:{chorus:62,room:33}}},
      controls:{chorus:[0,100,0],room:[0,100,0],mix:[0,100,100]}}});
  const studio=window.MarianaEffects.mount(()=>null,{addEventListener(){}},()=>null);
  await studio.command(['preset','choir']);
  await studio.command(['add','choir']);
  await studio.command(['set','mix','40','2']);
  await studio.command(['move','2','1']);
  await studio.command(['bypass','2']);
  await studio.command(['save','room1']);
  await studio.command(['off']);await studio.command(['load','room1']);
  const restored=calls.at(-1).layers;
  assert.equal(restored[0].rack.mix,40);
  assert.equal(restored[0].rack.chorus,62);
  assert.equal(restored[1].bypass,true);
  stored['named:mariana.fx.old']='{"chorus":15}';
  await studio.command(['load','old']);
  assert.equal(calls.at(-1).layers[0].rack.chorus,15);
  assert.ok(Object.hasOwn(stored,'named:mariana.fx.room1'));
  await assert.rejects(studio.command(['set','room','NaN']));
  await assert.rejects(studio.command(['mic','on']),/localhost or HTTPS/);
});


test('convolution keeps its arrival time and feedback reverb outlasts early reflections',()=>{
  const signal=new Float32Array(48000);
  signal[0]=.6;
  const impulse=render({convolve:100},signal).result;
  assert.ok(Math.abs(impulse[192]-.162)<1e-5);
  const room=render({reverb:100,reverb_decay:4},signal);
  assert.ok(room.result.subarray(24000).some(x=>Math.abs(x)>.0001));
  assert.ok(room.p.port.messages.some(message=>message.meters.some(([,input])=>input>.59)));
});

function bin(data,hz) {
  let real=0, imag=0;
  for (let i=data.length/2;i<data.length;i++) {
    const phase=2*Math.PI*i*hz/48000;
    real+=data[i]*Math.cos(phase);
    imag+=data[i]*Math.sin(phase);
  }
  return Math.hypot(real,imag);
}

test('formant-only worklet moves spectral peaks without detuning the harmonics',()=>{
  const harmonics=Array.from({length:26},(_,i)=>110*(i+1));
  const data=Float32Array.from({length:24000},(_,i)=>harmonics.reduce((sum,hz,j)=>{
    const weight=.004+.06*Math.exp(-.5*((hz-700)/120)**2)+.04*Math.exp(-.5*((hz-1650)/165)**2);
    return sum+weight*Math.sin(i*2*Math.PI*hz/48000+j);
  },0));
  const raised=render({formant:3},data).result;
  const lowered=render({formant:-3},data).result;
  assert.ok(bin(raised,880)/bin(raised,660)>2*bin(data,880)/bin(data,660));
  assert.ok(bin(lowered,550)/bin(lowered,770)>2*bin(data,550)/bin(data,770));
  assert.ok(bin(raised,660)>10*bin(raised,640));
  assert.ok(raised.every(Number.isFinite));
});

test('scale tuning locks one voice to an allowed note and reports the correction',()=>{
  const {p,result}=render({tune:100,tune_key:0,tune_notes:[0,2,4,5,7,9,11],retune_ms:12},tone(466.1638));
  const stage=p.stages[0].stage;
  assert.equal(stage.tuning[1],69);
  assert.ok(Math.abs(stage.correction+1)<.03);
  assert.ok(bin(result,440)>12*bin(result,466));
  assert.ok(p.port.messages.some(message=>message.meters.some(([,a,b,voice])=>voice?.[0]?.[1]===69)));
});

test('vocal settings use the right layer and retain readable choices through saves',async()=>{
  const calls=[],stored={};
  const window={addEventListener(){},MarianaSpeech:{async setRack(audio,config){calls.push(config);return true;}}};
  vm.runInNewContext(src('effect-studio.js'),{window,URL,navigator:{},document:{currentScript:{src:'https://localhost/effect-studio.js'}},
    localStorage:{getItem:k=>stored[k],setItem:(k,v)=>stored[k]=v},
    MarianaFxCatalogue:{
      groups:{Factory:{dry:{},'natural-tune':{tune:70}}},
      controls:{tune:[0,100,0],formant:[-12,12,0],tune_key:[0,11,0],tune_scale:[0,1,0],preserve_formants:[0,1,0]},
      choices:{tune_key:['C','C#','D','D#','E','F','F#','G','G#','A','A#','B'],
        tune_scale:['chromatic','minor'],preserve_formants:['off','on']},
      aliases:{tune_key:{bb:10}},scales:[null,[0,2,3,5,7,8,10]],units:{formant:'st'}
    }});
  const studio=window.MarianaEffects.mount(()=>null,{addEventListener(){}},()=>null);
  await studio.command(['add','natural-tune']);
  const status=await studio.command(['tune','B♭','minor','2']);
  assert.match(status,/tune 70.*tune-key A#.*tune-scale minor/);
  assert.deepEqual([...calls.at(-1).layers[1].rack.tune_notes],[0,2,3,5,7,8,10]);
  await studio.command(['set','formant','-3','2']);
  await studio.command(['set','preserve-formants','on','2']);
  await assert.rejects(studio.command(['set','tune-key','2.5','2']),/Invalid tune-key/);
  await studio.command(['save','vocal']);
  await studio.command(['off']);
  assert.match(await studio.command(['load','vocal']),/formant -3.*preserve-formants on/);
  assert.equal(calls.at(-1).layers[1].rack.tune_key,10);
  assert.ok(!('tune_notes' in JSON.parse(stored['mariana.fx.vocal']).layers[1].rack));
  assert.match(await studio.command(['controls']),/formant: -12–12 st/);
});

test('stereo controls and soft knee transfer work across processing boundaries',()=>{
  const signal=new Float32Array(18000).fill(.75)
  assert.ok(render({center_cancel:100},signal).result.every(x=>x===0))
  assert.ok(render({balance:100},signal).result.every(x=>x===0))
  const rack={auto_pan:100,pan_rate:1}
  const pan=render(rack,signal).result
  assert.deepEqual(pan,render(rack,signal,73).result)
  assert.equal(pan[0],.75)
  assert.ok(Math.abs(pan[12000])<1e-7)
  const samples=Float32Array.of(-.75,-.125,0,.125,.75)
  const clipped=render({soft_clip:50},samples).result
  assert.equal(clipped[0],-clipped[4])
  assert.equal(clipped[1],samples[1])
  assert.ok(Math.abs(clipped[4]-(.5+.5*Math.tanh(.5)))<1e-6)
})

test('multiband crossover, solo reconstruction and native compressor reference samples',()=>{
  const data=Float32Array.from({length:8192},(_,i)=>
    .5*Math.sin(2*Math.PI*i*110/48000)+.2*Math.cos(2*Math.PI*i*5300/48000))
  const flat={multiband:100,low_ratio:1,mid_ratio:1,high_ratio:1}
  const bypass=render({low_split:225,high_trim:3,band_monitor:1},data)
  assert.equal(bypass.p.stages.length,0)
  assert.deepEqual(bypass.result,data)
  assert.deepEqual(render(flat,data).result,data)
  const parts=[1,2,3].map(band_monitor=>render({...flat,band_monitor},data).result)
  assert.ok(data.every((value,i)=>Math.abs(parts.reduce((sum,p)=>sum+p[i],0)-value)<1e-7))
  const rack={multiband:77,low_threshold:-27,mid_trim:1.75,high_ratio:4,low_split:180,high_split:4700}
  const {result,p}=render(rack,data)
  assert.deepEqual(result,render(rack,data,113).result)
  // Native EffectProcessor at 48 kHz for this exact two-tone stereo fixture.
  const reference=[.21499376,.18079038,.29144919,.58237588,.51352501,.23190904,-.14409587,-.07013325,-.48318681]
  for(const [n,i] of [0,1,48,127,128,513,2047,4098,8191].entries())
    assert.ok(Math.abs(result[i]-reference[n])<1e-6)
  const reductions=p.port.messages.at(-1).meters[0][4]
  assert.equal(reductions.length,3)
  assert.ok(reductions[0]>0)
  p.port.onmessage({data:'reset'})
  assert.ok(p.stages[0].stage.multiband.reduction.every(x=>x===0))
})

test('portable rack lifecycle preserves the saved copy and restores deleted layers',async()=>{
  const stored=new Map(),calls=[]
  const window={addEventListener(){},MarianaSpeech:{async setRack(audio,config){calls.push(config);return true}},
    MarianaProfiles:{key:s=>'phone:'+s}}
  vm.runInNewContext(src('effect-studio.js'),{window,URL,navigator:{},document:{currentScript:{src:'https://localhost/effect-studio.js'}},
    localStorage:{getItem:k=>stored.get(k),setItem:(k,v)=>stored.set(k,v),removeItem:k=>stored.delete(k),
      get length(){return stored.size},key:i=>Array.from(stored.keys())[i]},
    MarianaFxCatalogue:{groups:{Factory:{dry:{},choir:{chorus:62}}},controls:{chorus:[0,100,0]}}})
  const studio=window.MarianaEffects.mount(()=>null,{addEventListener(){}},()=>null)
  const run=line=>studio.command(line.split(' '))
  for(const line of ['preset choir','duplicate 1','label 2 harmony','replace 1 dry','undo','create bus','copy bus spare',
    'rename spare backup','remove 1','update bus'])await run(line)
  assert.match(await run('racks'),/backup · choir \/ harmony/)
  assert.match(await run('inspect bus'),/1. harmony/)
  await assert.rejects(run('copy bus backup'))
  await assert.rejects(run('delete backup'))
  await run('delete backup confirm')
  assert.match(await run('racks'),/Deleted · backup/)
  await run('restore backup')
  await run('load backup')
  assert.equal(calls.at(-1).layers.length,2)
  assert.equal(calls.at(-1).layers[1].name,'harmony')
  assert.ok([...stored.keys()].every(k=>k.startsWith('phone:mariana.fx.')))
})
