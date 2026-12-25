import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'

const source=readFileSync(new URL('../web/player/studio-desk.js',import.meta.url),'utf8')

class Element {
  children=[]; dataset={}; attrs={}
  constructor(tag){this.tag=tag}
  append(e){this.children.push(e);e.parent=this}
  replaceChildren(){this.children=[]}
  setAttribute(k,v){this.attrs[k]=v}
  remove(){this.parent.children=this.parent.children.filter(n=>n!==this)}
  walk(){return [this,...this.children.flatMap(e=>e.walk())]}
  get(name){return this.walk().find(e=>e.textContent===name||e.attrs['aria-label']===name)}
}
const next=()=>new Promise(resolve=>setImmediate(resolve))
test('host and paired controls use the configured commands, and dispose on revocation',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const presets=JSON.parse(readFileSync(new URL('../mariana/pulse_presets.json',import.meta.url)))
  const views={
    voice:{action:null,model:"idle",recording:false},
    fx:{layers:[{name:'dry',values:{mix:10}}],choices:{},controls:{mix:[0,100,0]},units:{},groups:{First:['test-preset']}},
    pulse:{banks:presets.banks,pads:{time:presets.layouts[3].time.map(s=>s.name)},knobs:presets.knobs},
    xp:{seconds:3600,xp:60,collaborationPlays:2,collaborationSeconds:3600,artists:[{name:'<svg>',seconds:1800,xp:30,identified:true}]},
    decks:{setup:'idle',decks:[{deck:1,playing:true}]},
  }
  for(const paired of [true,false]){
    const root=new Element('section'), sent=[]
    const done=box.MarianaStudioDesk(root,async kind=>views[kind],cmd=>sent.push(cmd),paired)
    const click=async title=>{root.get(title).onclick();await next()}
    await next()
    await click('Add layer')
    const slider=root.get('mix').tag==='input'?root.get('mix'):root.walk().find(e=>e.type==='range')
    slider.value='75';slider.onchange();await next()
    await click('Pulse')
    root.get('Pulse bank').value='3'
    await click('Load bank')
    root.get('Time source bank').value='4'
    root.get('Volume source bank').value='15'
    await click('Apply both banks')
    await click('31  1/2 Speed')
    await click('Mixxx')
    await click('play')
    await click('Listening XP')
    assert.ok(root.get('<svg>'))
    assert.ok(root.get('2 plays · 1.00 h'))
    assert.equal(root.get('Seconds toward the next XP').value,0)
    assert.equal(root.walk().some(e=>e.textContent?.includes('streams leaders')),!paired)
    assert.equal(root.walk().some(e=>e.tag==='svg'),false)
    assert.deepEqual(sent,['fx add test-preset','fx set mix 75 1','fx pulse bank 3','fx pulse combine 4 15','fx pulse time 31','dj mixxx play A'])
    if(paired)assert.equal(root.get('Voice & sign-in'),undefined)
    else {
      await click('Voice & sign-in');await click('Phrases')
      assert.equal(sent.at(-1),'speech actions')
    }
    done()
    assert.equal(root.children.length,0)
  }
})

test('bank navigation, dual grids, pad assignment and wavetable playback stay in the reviewed command flow',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const banks=JSON.parse(readFileSync(new URL('../mariana/pulse_presets.json',import.meta.url)))
  const views={
    fx:{layers:[{name:'dry',values:{}}],choices:{},controls:{},units:{},groups:{First:['dry']}},
    pulse:{banks:banks.banks,matches:{time:[4],volume:[4]},knobs:banks.knobs,
      pads:Object.fromEntries(['time','volume'].map(l=>[l,banks.layouts[3][l].map(s=>s.name)]))},
    presets:{time:[{name:'Start',slots:[{id:'straight',name:'Straight'}]}],
      volume:[{name:'Levels',slots:[{id:'full',name:'Full'}]}]},
    tables:{families:{reed:['reed-velvet','reed-amber']},frames:8,partials:32,frameSize:2048},
  }
  for (const paired of [true,false]){
    const root=new Element('section'), sent=[]
    const done=box.MarianaStudioDesk(root,async kind=>views[kind],cmd=>sent.push(cmd),paired)
    const click=async title=>{root.get(title).onclick();await next()}
    await next()
    await click('Pulse')
    assert.equal(root.get('Pulse bank').value,'4')
    assert.equal(root.walk().filter(e=>e.className==='msd-pads').length,2)
    await click('Previous bank')
    await click('Next bank')
    for(const [lane,button] of [['time','Copy pad'],['both','Swap pads']]){
      const side=root.get('Edit lanes')
      side.value=lane;side.onchange()
      root.get('Source pad').value='1'
      root.get('Destination pad').value='1'
      await click(button)
      root.get('Destination pad').value='36'
      await click(button)
    }
    await click('Assign volume pad')
    const pad=root.get('Target pad')
    pad.value='36';pad.onchange()
    await click('Replace pad')
    await click('Wavetables')
    await click('reed amber')
    const pitch=root.get('Preview frequency')
    pitch.value='330';pitch.oninput()
    await click('Play on host')
    assert.deepEqual(sent,['fx pulse bank 3','fx pulse bank 5','fx pulse copy time 1 36','fx pulse swap both 1 36','fx pulse assign volume 36 full','soundbank play reed-amber 330'])
    done()
  }
})

test('one-shot voice previews bind the host confirmation to its displayed revision',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const state={recording:false,model:'idle',action:null,phrases:{'play next song':'.next','show queue':'queue list'}}
  const root=new Element('section'), sent=[]
  const close=box.MarianaStudioDesk(root,async key=>key==='voice'?state:{
    layers:[{name:'dry',values:{}}],choices:{},controls:{},units:{},groups:{One:['dry']}
  },cmd=>sent.push(cmd),false)
  const click=async title=>{root.get(title).onclick();await next()}
  try {
    await next()
    await click('Voice & sign-in')
    assert.equal(root.get('Confirm').disabled,true)
    const picker=root.get('Example voice phrase')
    picker.value='show queue';picker.onchange()
    assert.ok(root.get('Say “Mariana, show queue” to preview queue list'))
    assert.deepEqual(sent,[])
    await click('Listen with Vosk')
    Object.assign(state,{recording:true,model:'running'})
    await click('Refresh')
    assert.equal(root.get('Listen with Canary').disabled,true)
    assert.equal(root.get('Stop').disabled,false)
    await click('Stop')
    Object.assign(state,{recording:false,model:'finished',action:'queue list',previewId:31})
    await click('Refresh')
    assert.equal(root.get('Confirm').disabled,false)
    await click('Confirm')
    assert.deepEqual(sent,['speech listen vosk','speech stop','speech confirm 31'])
  } finally { close() }
})

test('Mixxx exposes only available controls and sends absolute mixer values on both surfaces', async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  for(const paired of [true,false]){
    const root=new Element('section'), sent=[]
    const views={
      fx:{layers:[{name:'dry',values:{}}],choices:{},controls:{},units:{},groups:{First:['dry']}},
      decks:{setup:'idle',decks:[{deck:4,track_loaded:true,mute:false,pfl:true,quantize:false,
        keylock:true,slip:null,gain:1,rate:1,pitch:-1,eq:[1,1,1]}]}
    }
    const done=box.MarianaStudioDesk(root,async kind=>views[kind],cmd=>sent.push(cmd),paired)
    const click=async title=>{root.get(title).onclick();await next()}
    try {
      await next()
      await click('Mixxx')
      assert.equal(root.get('Headphones on deck D').attrs['aria-pressed'],'true')
      assert.equal(root.get('Mute on deck D').attrs['aria-pressed'],'false')
      assert.equal(root.get('Slip on deck D'),undefined)
      await click('Headphones on deck D')
      await click('Mute on deck D')
      for(const [name,value] of [['Pitch','-2.25'],['Rate','1.2'],['Gain','1.5'],['EQ mid','0.75'],['EQ high','5']]){
        const input=root.get(name+' for deck D')
        input.value=value;input.oninput();input.onchange()
        await next()
      }
      assert.deepEqual(sent,['dj mixxx deck D pfl off','dj mixxx deck D mute on','dj mixxx deck D pitch -2.25',
        'dj mixxx deck D rate 1.2','dj mixxx deck D gain 1.5','dj mixxx deck D eq mid 0.75'])
      if(paired) assert.equal(root.get('External Mixxx'),undefined)
      else {
        await click('External Mixxx')
        assert.equal(sent.at(-1),'dj mixxx external background')
      }
    } finally {done()}
  }
})

test('Mixxx shows setup decisions privately and offers bridge controls after a working probe',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  for(const paired of [true,false]){
    const root=new Element('section'), sent=[]
    const views={
      fx:{layers:[{name:'dry',values:{}}],choices:{},controls:{},units:{},groups:{First:['dry']}},
      decks:{setup:'waiting',decks:[]},
    }
    const done=box.MarianaStudioDesk(root,async kind=>views[kind],cmd=>sent.push(cmd),paired)
    const click=async title=>{root.get(title).onclick();await next()}
    try {
      await next()
      await click('Mixxx')
      assert.equal(root.get('Connect'),undefined)
      assert.ok(root.get('Setup · waiting'))
      views.decks={setup:'finished',probing:true,decks:[]}
      await click('Refresh')
      assert.equal(root.get('Connect'),undefined)
      views.decks={setup:'finished',decks:[],midi:{age:4,crossfader:31,
        decks:[{playing:true,volume:38},{playing:false,volume:92}]}}
      await click('Refresh')
      assert.equal(root.get('Last MIDI volume for deck B').value,92)
      assert.equal(root.get('play'),undefined)
      assert.equal(Boolean(root.get('Read MIDI')),!paired)
      assert.ok(root.walk().some(e=>e.textContent?.includes('MIDI feedback from 4 s ago')))
      views.decks={setup:'finished',decks:[{deck:3,track_loaded:true,duration:200,playposition:0.7,loop_enabled:true}]}
      await click('Refresh')
      assert.equal(Boolean(root.get('External Mixxx')),!paired)
      await click('Sync')
      await click('4 beats')
      await click('Loop off')
      const slider=root.get('Seek deck C in seconds')
      assert.equal(slider.value,'140')
      slider.value='149';slider.onchange();await next()
      assert.deepEqual(sent,['dj mixxx deck C sync','dj mixxx deck C loop 4','dj mixxx deck C loop off','dj mixxx deck C seek 149'])
    } finally {done()}
  }
})

test('host-only render forms quote spaced paths, clear stale approvals and require a digest',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout,URL})
  vm.runInContext(source,box)
  for(const paired of [true,false]){
    const root=new Element('section'),sent=[]
    const done=box.MarianaStudioDesk(root,async()=>({groups:{First:['dry']},controls:{},layers:[{name:'dry'}]}),cmd=>sent.push(cmd),paired)
    const click=async title=>{root.get(title).onclick();await next()}
    const fill=(title,value)=>{const field=root.walk().find(item=>item.attrs['aria-label']===title);field.value=value;field.oninput()}
    await next()
    if(paired){assert.equal(root.get('Plug-ins & render'),undefined);done();continue}
    await click('Plug-ins & render')
    fill('Plug-in name or path','hall-verb')
    fill('Source audio','D:\\source files\\song.wav')
    fill('New WAV file','D:\\new mix.wav')
    await click('Review command')
    assert.equal(sent.length,0)
    fill('New WAV file','file"\rother.wav')
    assert.equal(root.get('Confirm render'),undefined)
    await click('Review command')
    assert.equal(root.get('Confirm render'),undefined)
    fill('New WAV file','D:\\new mix.wav')
    await click('Review command')
    await click('Confirm render')
    assert.deepEqual(sent,['fx plugin "hall-verb" "D:\\source files\\song.wav" "D:\\new mix.wav"'])
    const mode=root.get('Offline task')
    mode.value='install';mode.onchange()
    fill('Package name','hall-verb')
    fill('Vendor ZIP','https://vendor.test/mix.zip')
    fill('SHA-256','a'.repeat(63))
    await click('Review command')
    assert.equal(root.get('Confirm install'),undefined)
    fill('SHA-256','a'.repeat(64))
    await click('Review command')
    await click('Confirm install')
    assert.equal(sent[1],'fx plugin install hall-verb "https://vendor.test/mix.zip" '+'a'.repeat(64))
    done()
  }
})

test('paired curve search displays other families without changing a pad until replacement',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const points=[[0,0,'line'],[1,1,'line']]
  const presets={time:[{name:'Start',slots:[{id:'straight',name:'Straight',points}]},
                      {name:'Speed',slots:[{id:'reverse',name:'Reverse',points}]}]}
  const root=new Element('section'),sent=[]
  const done=box.MarianaStudioDesk(root,async kind=>kind==='presets'?presets:
    {groups:{First:['dry']},controls:{balance:[-100,100,0],mix:[0,100,100]},choices:{},units:{},layers:[{name:'dry',values:{}}]},cmd=>sent.push(cmd),true)
  await next()
  const filter=root.get('Find a control')
  filter.value='bal';filter.oninput()
  assert.ok(root.get('1 / 2 controls'))
  root.get('Pad library').onclick();await next()
  const search=root.get('Search all families')
  search.value='speed';search.oninput()
  assert.ok(root.get('Reverse · Delay, 0 to 1 beats'))
  assert.equal(sent.length,0)
  root.get('Replace pad').onclick();await next()
  assert.deepEqual(sent,['fx pulse assign time 1 reverse'])
  search.value='none';search.oninput()
  root.get('Replace pad').onclick();await next()
  assert.equal(sent.length,1)
  done()
})

test('factory finder assigns one bank pad and linked triggers dispatch one command',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout,confirm:()=>true})
  vm.runInContext(source,box)
  const data=JSON.parse(readFileSync(new URL('../mariana/pulse_presets.json',import.meta.url)))
  const presets={time:[{name:'First',slots:[{name:'Straight',id:'straight'}]}],factory:{names:data.banks,layouts:data.layouts}}
  const pulse={banks:data.banks,knobs:data.knobs,pads:{time:data.layouts[3].time.map(s=>s.name)}}
  const views={fx:{groups:{First:['dry']},controls:{},layers:[{name:'dry'}]},pulse,presets}
  const root=new Element('section'),sent=[]
  const done=box.MarianaStudioDesk(root,async kind=>views[kind],cmd=>sent.push(cmd),true)
  const click=async title=>{root.get(title).onclick();await next()}
  await next()
  await click('Pad library')
  const browse=root.get('Browse by')
  browse.value='banks';browse.onchange()
  const search=root.get('Search all banks')
  search.value='bank 4 pad 31';search.oninput()
  await click('Replace pad')
  await click('Pulse')
  await click('Link pad numbers')
  await click('31  1/2 Speed')
  await click('Hybridize')
  assert.deepEqual(sent,['fx pulse assign time 1 bank-4-pad-31','fx pulse pair 31 31','fx pulse hybridize'])
  done()
})

test('both Studio desks stage and validate Pulse curves, using the selected pad version on apply',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const presets=JSON.parse(readFileSync(new URL('../mariana/pulse_presets.json',import.meta.url)))
  const views={
    fx:{layers:[{name:'dry',values:{}}],choices:{},controls:{},units:{},groups:{First:['test-preset']}},
    pulse:{banks:presets.banks,pads:{volume:presets.layouts[3].volume.map(s=>s.name)},
      knobs:{...presets.knobs,volumeSlot:0},matches:{time:[4],volume:[4]},
      curves:{volume:[[0,1,'line'],[1,1,'line']]},padVersions:{volume:'v-1234567890abcdef'}},
  }
  for(const paired of [true,false]){
    const root=new Element('section'), sent=[]
    const done=box.MarianaStudioDesk(root,async kind=>views[kind],cmd=>sent.push(cmd),paired)
    const click=async title=>{root.get(title).onclick();await next()}
    const choose=(title,value)=>{const field=root.get(title);field.value=value;field.onchange()}
    const type=(title,value)=>{const field=root.walk().find(e=>e.attrs['aria-label']===title);field.value=value;field.oninput()}
    await next()
    await click('Pulse')
    choose('volume point','add')
    type('Cycle position (%)','0')
    assert.equal(root.get('Apply volume edit').disabled,true)
    type('Cycle position (%)','45')
    type('Volume percent','20')
    choose('Outgoing segment','smooth')
    assert.equal(sent.length,0)
    assert.equal(root.get('Apply volume edit').disabled,false)
    await click('Apply volume edit')
    assert.equal(sent.at(-1),'fx pulse point volume 1 v-1234567890abcdef add 45 20 smooth')
    await click('Refresh')
    choose('Edit volume mode','steps')
    choose('volume steps','4')
    type('Step 2','101')
    assert.equal(root.get('Apply volume edit').disabled,true)
    type('Step 2','22.5')
    await click('Apply volume edit')
    assert.equal(sent.at(-1),'fx pulse steps volume 1 v-1234567890abcdef 100 22.5 100 0')
    await click('Refresh')
    choose('Edit volume mode','transform')
    await click('Invert')
    await click('Discard draft')
    assert.equal(sent.length,2)
    await click('Double cycle')
    await click('Apply volume edit')
    assert.equal(sent.at(-1),'fx pulse transform volume 1 v-1234567890abcdef repeat')
    const original=views.pulse
    views.pulse={...original,knobs:{...original.knobs,timeSlot:5},pads:{time:presets.layouts[3].time.map(s=>s.name)},
      curves:{time:[[0,.25,'hold'],[.5,1.5,'hold'],[1,1.5,'hold']]},padVersions:{time:'v-abcdef1234567890'}}
    await click('Refresh')
    choose('Edit time mode','steps')
    assert.equal(root.get('time steps').value,'2')
    assert.equal(root.walk().find(e=>e.attrs['aria-label']==='Step 2').value,'1.5')
    assert.equal(root.get('Apply time edit').disabled,true)
    type('Step 2','8.5')
    assert.equal(root.get('Apply time edit').disabled,true)
    type('Step 2','0.75')
    await click('Apply time edit')
    assert.equal(sent.at(-1),'fx pulse steps time 6 v-abcdef1234567890 0.25 0.75')
    const stale=root.get('Apply time edit')
    done()
    stale.onclick()
    assert.equal(sent.length,4)
    views.pulse=original
  }
})

test('local artist filtering and proximity sort do not transmit a listening history', async()=>{
  const root=new Element('section'), sent=[]
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const scores={seconds:181,xp:3,artists:[
    {name:'Zen',seconds:122,xp:2,identified:true},
    {name:'Aria',seconds:59,xp:0,identified:false}
  ]}
  const desk=box.MarianaStudioDesk(root,async kind=>kind==='xp'?scores:
    {layers:[],choices:{},controls:{},groups:{First:['dry']}},cmd=>sent.push(cmd),true)
  await next()
  root.get('Listening XP').onclick();await next()
  const mode=root.get('Artist scores'), query=root.get('Find a local artist')
  for(const order of ['near','name']){
    mode.value=order;mode.onchange()
    assert.equal(root.walk().find(e=>e.className==='msd-stat').children[0].textContent,'Aria · local')
  }
  mode.value='mbid';mode.onchange()
  assert.ok(root.get('Zen'))
  assert.equal(root.get('Aria · local'),undefined)
  query.value='aria';query.oninput()
  assert.ok(root.get('0 of 2 top local artists'))
  mode.value='all';mode.onchange()
  assert.ok(root.get('Aria · local'))
  assert.equal(scores.artists[0].name,'Zen')
  assert.deepEqual(sent,[])
  desk()
})

test('local Whisper, consent-bound YouTube access and canonical recording checks stay on the host',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const state={recording:false,model:'idle',guidedSignin:true,canTranscribe:true}
  const root=new Element('section'), sent=[]
  const close=box.MarianaStudioDesk(root,async key=>key==='voice'?state:{
    layers:[{name:'dry',values:{}}],choices:{},controls:{},units:{},groups:{One:['dry']}
  },cmd=>sent.push(cmd),false)
  const click=async title=>{root.get(title).onclick();await next()}
  try {
    await next()
    await click('Voice & sign-in')
    await click('Listen with Whisper')
    await click('Run Whisper')
    assert.equal(root.get('Forget browser').disabled,true)
    assert.equal(root.get('Edge').disabled,true)
    await click('Edge')
    assert.deepEqual(sent,['speech listen whisper','speech whisper'])
    const consent=root.get('Allow use of selected browser')
    consent.checked=true;consent.onchange()
    assert.equal(root.get('Firefox').disabled,false)
    await click('Firefox')
    assert.equal(consent.checked,false)
    assert.equal(root.get('Firefox').disabled,true)
    assert.equal(sent.at(-1),'youtube auth signin firefox')
    const input=root.get('YouTube recording to test')
    for(const value of ['https://other.example/watch?v=abcdefghijk','http://youtu.be/abcdefghijk',
      'https://www.youtube.com/watch?v=abcdefghijk&v=abcdefghijk','abcdefghijk; stop']){
      input.value=value;input.oninput()
      await click('Test access')
      assert.equal(sent.length,3)
    }
    input.value='https://youtu.be/abcdefghijk';input.oninput()
    await click('Test access')
    assert.equal(sent.at(-1),'youtube auth test https://www.youtube.com/watch?v=abcdefghijk')
    Object.assign(state,{guidedSignin:false,youtubeConfigured:true})
    await click('Refresh')
    assert.equal(root.get('Edge'),undefined)
    assert.equal(root.get('Forget browser').disabled,false)
    await click('Forget browser')
    assert.equal(sent.at(-1),'youtube auth clear')
  } finally { close() }
})

test('precision edits, multiband charts, changed controls and independent Pulse pairs',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const banks=JSON.parse(readFileSync(new URL('../mariana/pulse_presets.json',import.meta.url)))
  const views={
    fx:{groups:{Test:['glue-bus']},layers:[{name:'glue-bus',values:{multiband:72}}],
      units:{low_trim:'dB'},choices:{band_monitor:['all','low','mid','high']},
      controls:{mix:[0,100,100],band_monitor:[0,3,0],low_trim:[-24,12,0],multiband:[0,100,0]}},
    pulse:{banks:banks.banks,knobs:banks.knobs,
      padCurves:Object.fromEntries(['time','volume'].map(l=>[l,banks.layouts[3][l].map(s=>s.points)])),
      pads:Object.fromEntries(['time','volume'].map(l=>[l,banks.layouts[3][l].map(s=>s.name)]))},
  }
  for(const paired of [true,false]){
    const root=new Element('section'), sent=[]
    const done=box.MarianaStudioDesk(root,async kind=>views[kind],cmd=>sent.push(cmd),paired)
    await next()
    const picker=root.get('Processor')
    picker.value='Multiband';picker.onchange()
    assert.ok(root.get('3 / 4 controls'))
    assert.equal(root.walk().filter(e=>e.tag==='canvas').length,3)
    const value=root.get('low trim exact value')
    for(const invalid of ['','13','NaN']){value.value=invalid;value.onchange()}
    assert.deepEqual(sent,[])
    value.value='-1.25';value.onchange();await next()
    root.get('Solo mid').onclick();await next()
    picker.value='changed';picker.onchange()
    assert.ok(root.get('1 / 4 controls'))
    root.get('Pulse').onclick();await next()
    assert.equal(root.walk().filter(e=>e.tag==='canvas'&&e.width===176).length,72)
    const filter=root.get('Find a loaded pad')
    filter.value='time 31';filter.oninput()
    assert.equal(root.walk().filter(e=>e.dataset.dim==='no').length,1)
    root.get('Pair time pad').value='3'
    root.get('Pair volume pad').value='7'
    root.get('Trigger pair').onclick();await next()
    assert.deepEqual(sent,['fx set low-trim -1.25 1','fx set band-monitor 2 1','fx pulse pair 3 7'])
    done()
  }
})

test('paired meter snapshots and simultaneous key and scale changes use the selected layer',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const fx={
    groups:{Voice:['dry']},layers:[{name:'dry',values:{}},{name:'choir',values:{}}],
    meters:{2:{input:.25,output:.36}},units:{},choices:{tune_key:['C','C#'],tune_scale:['chromatic','major']},
    controls:{tune:[0,100,0],tune_key:[0,1,0],tune_scale:[0,1,0]},
  }
  const root=new Element('section'),sent=[]
  const done=box.MarianaStudioDesk(root,async()=>fx,cmd=>sent.push(cmd),true)
  await next()
  root.get('2 · choir').onclick()
  assert.equal(root.get('output peak').value,.36)
  fx.meters[2].output=.91
  root.get('Refresh meters').onclick();await next()
  assert.equal(root.get('output peak').value,.91)
  const picker=root.get('Processor')
  picker.value='Voice';picker.onchange()
  root.get('Apply tune key').value='1'
  root.get('Apply tune scale').value='1'
  root.get('Apply tuning').onclick();await next()
  assert.deepEqual(sent,['fx tune 1 1 2'])
  done()
})

test('paired inspector reads explicit approved snapshots and clears stale responses',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const root=new Element('section'),reads=[]
  const fx={layers:[],choices:{},controls:{},units:{},groups:{}}
  let paths=['/api/studio/v1/transport','/api/studio/v1/services','/api/studio/v1/broadcast',
    '/api/studio/v1/../../admin','https://elsewhere.invalid/api/studio/v1/broadcast']
  let finish
  const read=async key=>{
    reads.push(key)
    if(key==='services')return {version:1,paths,requestsPerSecond:12}
    if(key==='transport')return {version:1,state:'playing',rate:1,extra:'<svg>',durationSeconds:null}
    return new Promise(resolve=>{finish=resolve})
  }
  const close=box.MarianaStudioDesk(root,async()=>fx,()=>assert.fail('unexpected command'),true,read)
  try {
    await next()
    root.get('Service inspector').onclick();await next()
    assert.deepEqual(reads,['services'])
    const picker=root.get('Service endpoint')
    assert.deepEqual(picker.children.map(item=>item.value),['transport','services','broadcast'])
    await root.get('Read snapshot').onclick()
    assert.ok(root.get('playing') && root.get('<svg>') && root.get('Unavailable'))
    assert.equal(root.walk().some(el=>el.tag==='svg'),false)
    picker.value='unknown';picker.onchange()
    await root.get('Read snapshot').onclick()
    assert.equal(root.get('playing'),undefined)
    assert.deepEqual(reads,['services','transport'])
    picker.value='broadcast';picker.onchange()
    const pending=root.get('Read snapshot').onclick()
    paths=['/api/studio/v1/services']
    close.servicesChanged()
    finish({version:1,state:'live'});await pending;await next()
    assert.equal(root.get('live'),undefined)
    assert.equal(root.get('Service endpoint').children.length,1)
    assert.deepEqual(reads,['services','transport','broadcast','services'])
  }finally{close()}
  assert.equal(root.children.length,0)
})

test('voice commands can be filtered and rehearsed locally without starting a microphone',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const root=new Element('section'), sent=[]
  const data={recording:false,model:'idle',action:null,engines:{Vosk:'Unavailable',Whisper:'Model found',Canary:'Test when recording'},
    phrases:{'play next song':'.next','first chapter':'chapters first','go to chapter two':'chapters goto 2'}}
  const close=box.MarianaStudioDesk(root,async key=>key==='voice'?data:{
    layers:[{name:'dry',values:{}}],choices:{},controls:{},units:{},groups:{One:['dry']}
  },cmd=>sent.push(cmd),false)
  const click=async title=>{root.get(title).onclick();await next()}
  try{
    await next()
    await click('Voice & sign-in')
    assert.ok(root.get('Local model configuration'))
    assert.ok(root.get('Model found'))
    const filter=root.get('Filter voice actions'), pick=root.get('Example voice phrase')
    filter.value='Not found';filter.oninput()
    assert.equal(pick.disabled,true)
    assert.equal(root.get('Preview without mic').disabled,true)
    await click('Preview without mic')
    assert.deepEqual(sent,[])
    filter.value='GOTO 2';filter.oninput()
    assert.equal(pick.value,'go to chapter two')
    assert.equal(root.get('Preview without mic').disabled,false)
    await click('Preview without mic')
    await click('Check in console')
    assert.deepEqual(sent,['speech preview go to chapter two','speech models'])
    const temporary=root.get('Temporary voice requests')
    temporary.checked=true;temporary.onchange()
    await click('Listen with Canary')
    assert.equal(sent.at(-1),'speech listen canary --temporary')
    data.model='running'
    await click('Refresh')
    assert.equal(root.get('Filter voice actions').value,'GOTO 2')
    assert.equal(root.get('Temporary voice requests').checked,true)
    assert.equal(root.get('Temporary voice requests').disabled,true)
    Object.assign(data,{action:'pause',model:'finished',timing:'Canary · 4.0s audio · 5210 ms total · 1210 ms after capture'})
    await click('Refresh')
    assert.ok(root.get(data.timing))
    assert.equal(root.get('Preview without mic').disabled,false)
    assert.equal(root.get('Confirm').disabled,true)
  }finally{close()}
})

test('Mixxx master, cue jump and FX routing follow the one approved deck snapshot on both surfaces',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  for(const paired of [true,false]){
    const root=new Element('div'),sent=[]
    const views={
      fx:{layers:[],controls:{},groups:{}},
      decks:{setup:'finished',decks:[
        {deck:1,track_loaded:true,cueSlots:[2,5,11,'1']},{deck:3,track_loaded:false}
      ],mixer:{main_gain:1.25,headphone_gain:.65,headphone_mix:-.1,crossfader:.7,
        main_meter:.42,main_clipping:true,recording:'active',
        effects:[{unit:1,mix:.35,routes:{1:true,2:false,3:false}},
          {unit:2,mix:2,routes:{1:null}},{unit:5,mix:.25}]}}
    }
    const done=box.MarianaStudioDesk(root,async kind=>views[kind],cmd=>sent.push(cmd),paired)
    const click=async title=>{root.get(title).onclick();await next()}
    const slide=async(title,value)=>{
      const input=root.get(title)
      input.value=String(value);input.oninput();input.onchange();await next()
    }
    try{
      await next()
      await click('Mixxx')
      assert.equal(root.get('Last master level').value,.42)
      assert.equal(root.get('Clipping').attrs.role,'alert')
      assert.ok(root.get('Recording · active'))
      assert.equal(root.get('Crossfader').value,'85')
      assert.equal(root.get('Headphone mix').value,'45')
      assert.equal(root.get('Headphone gain').value,'0.65')
      assert.equal(root.get('FX 1 wet').value,'35')
      assert.equal(root.get('Route deck A to FX 1').attrs['aria-pressed'],'true')
      assert.equal(root.get('Route deck C to FX 1').attrs['aria-pressed'],'false')
      for(const absent of ['Cue 11','Cue 1','Route deck B to FX 1','Route deck A to FX 2','FX 2 wet','FX 5 wet']){
        assert.equal(root.get(absent),undefined)
      }
      await slide('Master gain',6)
      await slide('Headphone gain','invalid')
      assert.deepEqual(sent,[])
      await slide('Crossfader',40)
      await slide('Master gain',1.4)
      await slide('Headphone gain',.72)
      await slide('Headphone mix',80)
      await slide('FX 1 wet',60)
      await click('Route deck A to FX 1')
      await click('Route deck C to FX 1')
      await click('Go to hotcue 5 on deck A')
      assert.deepEqual(sent,['dj mixxx mixer crossfader 40','dj mixxx mixer main-gain 1.4',
        'dj mixxx mixer headphone-gain 0.72','dj mixxx mixer headphone-mix 80','dj mixxx fx mix 1 60',
        'dj mixxx fx route 1 A off','dj mixxx fx route 1 C on','dj mixxx deck A hotcue goto 5'])
    }finally{done()}
  }
})

test('Mixxx progress hides unrecognized text, keeps host actions local and blocks duplicate controls',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  for(const paired of [true,false]){
    const root=new Element('div'),sent=[]
    const views={fx:{layers:[],controls:{},groups:{}},
      decks:{setup:'running',phase:'install',seconds:68,stopping:false,decks:[]}}
    const done=box.MarianaStudioDesk(root,async kind=>views[kind],cmd=>sent.push(cmd),paired)
    const click=async title=>{root.get(title).onclick();await next()}
    try{
      await next()
      await click('Mixxx')
      assert.ok(root.get('Installing standalone Mixxx · 68 s'))
      assert.equal(Boolean(root.get('Cancel setup')),!paired)
      if(!paired)await click('Cancel setup')
      views.decks.stopping=true
      await click('Refresh')
      assert.ok(root.get('Cancellation requested. Waiting for the current step to finish.'))
      assert.equal(root.get('Cancel setup'),undefined)
      views.decks={setup:'running',phase:'control',seconds:2,decks:[{deck:1,playing:true}]}
      await click('Refresh')
      assert.ok(root.get('Waiting for the bridge reply · 2 s'))
      assert.equal(root.get('Cancel setup'),undefined)
      assert.equal(root.get('play'),undefined)
      views.decks.phase='private path'
      await click('Refresh')
      assert.equal(root.walk().some(e=>e.textContent?.includes('private path')),false)
      assert.deepEqual(sent,paired?[]:['dj mixxx cancel'])
    }finally{done()}
  }
})

test('XP distinguishes credited plays and keeps sync preview local to the host',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  for(const paired of [true,false]){
    const root=new Element('section'), sent=[]
    const scores={seconds:4500,xp:75,plays:3,identifiedPlays:2,identifiedSeconds:3600,artists:[]}
    const dispose=box.MarianaStudioDesk(root,async kind=>kind==='xp'?scores:
      {layers:[],choices:{},controls:{},groups:{First:['dry']}},cmd=>sent.push(cmd),paired)
    await next()
    root.get('Listening XP').onclick();await next()
    assert.ok(root.get('2 of 3 · 1.00 h'))
    assert.ok(root.get('1 of 3 · 0.25 h'))
    assert.ok(root.get('Plays without an identified artist'))
    const preview=root.get('Preview play sync locally')
    assert.equal(Boolean(preview),!paired)
    if(preview){preview.onclick();await next()}
    assert.deepEqual(sent,paired?[]:['streams preview-plays'])
    scores.partial=true
    root.get('Refresh').onclick();await next()
    assert.equal(root.get('Preview play sync locally'),undefined)
    assert.ok(root.walk().some(e=>e.textContent?.includes('lost this session')))
    dispose()
  }
})

test('only a Windows host offers the MIDI setup command and defers its first approval',async()=>{
  for(const [platform,paired,available] of [['Win32',false,true],['Windows',true,false],['MacIntel',false,false]]){
    const box=vm.createContext({navigator:{platform},document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
    vm.runInContext(source,box)
    const root=new Element('div'),sent=[]
    const views={fx:{layers:[],controls:{},groups:{}},decks:{setup:'idle',decks:[]}}
    const done=box.MarianaStudioDesk(root,async kind=>views[kind],cmd=>sent.push(cmd),paired)
    try{
      await next()
      root.get('Mixxx').onclick();await next()
      assert.equal(Boolean(root.get('Set up MIDI')),available)
      if(available){
        root.get('Set up MIDI').onclick();await next()
        assert.deepEqual(sent,['dj mixxx midi setup background'])
      }
    }finally{done()}
  }
})

test('Pulse MIDI requires a chosen input and filters messages, chords and delayed releases',async()=>{
  for(const target of ['host','paired','portable']){
    const presets=JSON.parse(readFileSync(new URL('../mariana/pulse_presets.json',import.meta.url)))
    const data={banks:presets.banks,pads:{time:[],volume:[]},knobs:{...presets.knobs,timeSlot:1,volumeSlot:6}}
    let note,change,requests=0,finish
    const port={name:'Private device',id:'device',state:'connected',
      addEventListener(key,fn){assert.equal(key,'midimessage');note=fn},
      removeEventListener(key,fn){assert.equal(fn,note);note=null}}
    const access={inputs:new Map([[port.id,port]]),
      addEventListener(key,fn){change=fn},removeEventListener(){change=null}}
    const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout,
      navigator:{requestMIDIAccess:async opts=>{assert.equal(opts.sysex,false);requests++;return access}}})
    vm.runInContext(source,box)
    const root=new Element('section'),sent=[]
    const done=box.MarianaStudioDesk(root,async page=>page==='pulse'?data:{layers:[],groups:{},controls:{}},cmd=>{
      sent.push(cmd)
      if(sent.length===1)return new Promise(resolve=>{finish=resolve})
    },target==='paired',null,target==='portable'?{}:null)
    const choose=async (title,value)=>{const pick=root.get(title);pick.value=value;pick.onchange();await next()}
    const hit=(...data)=>note({currentTarget:port,data})
    try{
      await next()
      root.get('Pulse').onclick();await next()
      assert.equal(requests,0)
      await root.get('Connect MIDI').onclick();await next()
      assert.equal(requests,1)
      assert.equal(note,undefined)
      await choose('MIDI input','device')
      await choose('MIDI channel','2')
      await choose('MIDI trigger','hold')
      hit(144,36,63);hit(145,72,80);hit(177,42,127);hit(145,36)
      assert.deepEqual(sent,[])
      hit(145,36,80);hit(145,71,80);hit(129,36,7);hit(145,71,0)
      assert.deepEqual(sent,['fx pulse pair 1 1'])
      finish();await next()
      assert.equal(sent.at(-1),'fx pulse pair 2 7')
      await choose('MIDI lane','volume')
      await choose('First MIDI note','48')
      hit(145,53,90);await next();hit(145,55,90);await next();hit(129,55,0);await next()
      assert.deepEqual(sent.slice(-3),['fx pulse volume 6','fx pulse volume 8','fx pulse volume 6'])
      box.document.hidden=true;hit(145,49,90)
      assert.equal(sent.length,5)
      box.document.hidden=false
      const stale=note
      if(target==='host'){port.state='disconnected';change()}
      else root.get('Pad library').onclick()
      await next()
      assert.equal(note,null)
      assert.equal(change,null)
      stale({currentTarget:port,data:[145,49,90]})
      assert.equal(sent.length,5)
    } finally {done()}
  }
})

test('late MIDI permission and denied access do not arm the desk',async()=>{
  const presets=JSON.parse(readFileSync(new URL('../mariana/pulse_presets.json',import.meta.url)))
  const data={banks:presets.banks,pads:{time:[],volume:[]},knobs:presets.knobs}
  let accept
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout,
    navigator:{requestMIDIAccess:async()=>{throw Error('not allowed')}}})
  vm.runInContext(source,box)
  const root=new Element('section')
  const dispose=box.MarianaStudioDesk(root,async()=>data,assert.fail,false,null,{})
  await next()
  await root.get('Connect MIDI').onclick();await next()
  assert.ok(root.get('MIDI unavailable. Check browser permissions.'))
  box.navigator.requestMIDIAccess=()=>new Promise(resolve=>{accept=resolve})
  const wait=root.get('Connect MIDI').onclick()
  dispose()
  accept({addEventListener:assert.fail})
  await wait
  assert.equal(root.children.length,0)
})

test('Mixxx reconnects without reissuing an action and stops automatic reads after three retries',async()=>{
  for(const paired of [true,false]){
    let timer,reads=0,available=false
    const box=vm.createContext({document:{createElement:tag=>new Element(tag)},
      setTimeout:(fn,ms)=>{timer={fn,ms};return 1},clearTimeout:()=>{timer=null}})
    vm.runInContext(source,box)
    const root=new Element('section')
    const done=box.MarianaStudioDesk(root,async kind=>{
      if(kind!=='decks')return {layers:[],groups:{},controls:{}}
      reads++
      if(!available)throw Error('offline')
      return {decks:[],setup:'running',phase:'install'}
    },assert.fail,paired)
    await next();root.get('Mixxx').onclick();await next()
    for(const expected of [2000,4000,8000]){
      assert.equal(timer.ms,expected)
      timer.fn();await next()
    }
    assert.equal(reads,4)
    assert.equal(timer,null)
    root.get('Refresh').onclick();await next()
    available=true;timer.fn();await next()
    assert.ok(root.get('Mixxx status reconnected.'))
    const delay=root.get('Mixxx status updates')
    delay.value='0';delay.onchange()
    assert.equal(timer,null)
    done()
  }
})

test('local XP periods switch both scoreboards without starting a sync or requesting another snapshot',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const scores=n=>({seconds:n*3600,xp:n*60,plays:n,artists:[{identified:true,name:'Artist '+n,seconds:n*3600,xp:n*60}]})
  let reads=0
  const root=new Element('section')
  const done=box.MarianaStudioDesk(root,async kind=>{
    if(kind!=='xp')return {layers:[],groups:{},controls:{}}
    reads++
    return {...scores(10),periods:{'1d':scores(0),'7d':scores(1),'30d':scores(4)}}
  },assert.fail,false)
  await next();root.get('Listening XP').onclick();await next()
  for(const [key,n] of [['1d',0],['7d',1],['30d',4],['all',10]]){
    const select=root.get('Listening period')
    select.value=key;select.onchange()
    assert.ok(root.get('Artist '+n))
    assert.ok(root.get(n*60+' XP · '+n+'.00 h'))
    assert.equal(Boolean(root.get('Preview play sync locally')),key==='all')
  }
  assert.equal(reads,1)
  done()
})

test('factory inspector filters both lanes and effect limits locally without applying edits',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const root=new Element('section'),reads=[]
  const read=async key=>{
    reads.push(key)
    if(key==='services')return {paths:['/api/studio/v1/pulse-pads','/api/studio/v1/effect-controls','/api/studio/v1/effect-settings','/api/studio/v1/podcast-aliases'],requestsPerSecond:12}
    if(key==='podcast-aliases')return {version:1,aliases:['maintenance_phase','podnews']}
    if(key==='effect-settings')return {version:1,recipes:[{group:'Clean',name:'Dry',parameters:[]},
      {group:'Test',name:'Soft',parameters:[{id:'gain',value:-6}]}]}
    if(key==='pulse-pads')return {version:1,banks:[1,15].map(n=>({number:n,name:'Bank '+n,
      time:Array.from({length:36},(_,i)=>'Time '+n+'/'+(i+1)),volume:Array.from({length:36},(_,i)=>'Volume '+n+'/'+(i+1))}))}
    return {version:1,controls:[{id:'gain',minimum:-24,maximum:6,unit:'dB',default:0,choices:[]},
      {id:'tune_key',minimum:0,maximum:1,default:1,choices:['C','D']}]}
  }
  const done=box.MarianaStudioDesk(root,async()=>({layers:[],groups:{},controls:{}}),assert.fail,true,read)
  const change=(title,value)=>{const field=root.get(title);field.value=value;field.onchange()}
  try{
    await next();root.get('Service inspector').onclick();await next()
    await root.get('Read snapshot').onclick()
    assert.ok(root.get('Time 1/36'))
    change('Factory bank','15');change('Factory lane','volume')
    const search=root.get('Find a factory pad')
    search.value='15/36';search.oninput()
    assert.ok(root.get('1 of 36 factory pads'))
    assert.ok(root.get('Volume 15/36'))
    change('Service endpoint','effect-controls')
    assert.equal(root.get('Volume 15/36'),undefined)
    await root.get('Read snapshot').onclick()
    assert.ok(root.get('C / D · Default D'))
    const filter=root.get('Find an effect control')
    filter.value='db';filter.oninput()
    assert.ok(root.get('-24–6 dB · Default 0'))
    assert.ok(root.get('1 of 2 effect controls'))
    change('Service endpoint','effect-settings')
    await root.get('Read snapshot').onclick()
    assert.ok(root.get('This recipe uses the default controls.'))
    change('Recipe parameters','1')
    assert.ok(root.get('-6'))
    assert.equal(root.get('This recipe uses the default controls.'),undefined)
    const recipe=root.get('Find a recipe or parameter')
    recipe.value='missing';recipe.oninput()
    assert.ok(root.get('No matching recipes.'))
    assert.equal(root.get('-6'),undefined)
    recipe.value='gain';recipe.oninput()
    assert.ok(root.get('-6'))
    change('Service endpoint','podcast-aliases')
    await root.get('Read snapshot').onclick()
    const feed=root.get('Find a built-in podcast')
    feed.value='Maintenance Phase';feed.oninput()
    assert.ok(root.get('1 of 2 built-in podcasts'))
    assert.ok(root.get('maintenance_phase'))
    assert.equal(root.get('podnews'),undefined)
    assert.deepEqual(reads,['services','pulse-pads','effect-controls','effect-settings','podcast-aliases'])
  }finally{done()}
})

test('failed quiet refresh removes stale Mixxx actions and read-only retry restores them',async()=>{
  for(const paired of [false,true]){
    let timer,up=true
    const box=vm.createContext({document:{createElement:tag=>new Element(tag)},
      setTimeout:fn=>{timer=fn;return 1},clearTimeout:()=>{timer=null}})
    vm.runInContext(source,box)
    const root=new Element('section')
    const done=box.MarianaStudioDesk(root,async kind=>{
      if(kind!=='decks')return {layers:[],groups:{},controls:{}}
      if(!up)throw Error('offline')
      return {setup:'idle',decks:[{deck:1,playing:true}]}
    },assert.fail,paired)
    try{
      await next();root.get('Mixxx').onclick();await next()
      assert.ok(root.get('play'))
      up=false;timer();await next()
      assert.equal(root.get('play'),undefined)
      assert.equal(root.get('Connect'),undefined)
      up=true;root.get('Read deck status').onclick();await next()
      assert.ok(root.get('play'))
    }finally{done()}
  }
})

test('paired Mixxx job refresh only reads the deck projection',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const root=new Element('section'),sent=[]
  let reads=0
  const done=box.MarianaStudioDesk(root,async key=>key==='decks'?
    {setup:++reads===1?'running':'waiting',phase:'install',seconds:12}:
    {layers:[],groups:{},controls:{}},cmd=>sent.push(cmd),true)
  try{
    await next();root.get('Mixxx').onclick();await next()
    assert.ok(root.get('Setup · running'))
    await root.get('Job status').onclick()
    assert.ok(root.get('Setup · waiting'))
    assert.equal(root.get('Cancel setup'),undefined)
    assert.deepEqual(sent,[])
    assert.equal(reads,2)
  }finally{done()}
})

function changedDesk(paired,views,service){
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const root=new Element('section'),sent=[],reads=[]
  const end=box.MarianaStudioDesk(root,async key=>{
    reads.push(key)
    return key==='fx'?{layers:[],groups:{},controls:{}}:views[key]
  },cmd=>sent.push(cmd),paired,service)
  const get=label=>root.get(label)
  const change=(label,value)=>{const el=get(label);el.value=value;el.onchange()}
  const click=async label=>{await get(label).onclick();await next()}
  return {get,sent,reads,change,click,end}
}

test('a mixed factory bank can be swapped and reviewed before applying',async()=>{
  const banks=JSON.parse(readFileSync(new URL('../mariana/pulse_presets.json',import.meta.url)))
  const pulse={banks:banks.banks,matches:{time:[2],volume:[4]},knobs:banks.knobs,
    pads:Object.fromEntries(['time','volume'].map(l=>[l,banks.layouts[3][l].map(s=>s.name)]))}
  for(const paired of [false,true]){
    const {end,click,get,sent}=changedDesk(paired,{pulse})
    try{
      await next();await click('Pulse');await click('Swap source banks')
      assert.ok(get('Preview · Time 4 · '+banks.banks[3]+' / Volume 2 · '+banks.banks[1]))
      assert.deepEqual(sent,[])
      await click('Apply both banks')
      assert.deepEqual(sent,['fx pulse combine 4 2'])
    }finally{end()}
  }
})

test('manual Mixxx reads never reissue an install or accept an old refresh',async()=>{
  for(const paired of [false,true]){
    const decks={setup:'finished',probing:true,decks:[]}
    const {end,click,change,get,reads,sent}=changedDesk(paired,{decks})
    try{
      await next();await click('Mixxx');change('Mixxx status updates','0')
      const button=paired?'Job status':'Read deck status'
      assert.ok(get('Automatic updates paused. Select '+button+' to check progress.'))
      const stale=get(button)
      decks.probing=false
      await click(button)
      assert.equal(get('Mixxx status updates').value,'0')
      assert.ok(get('Connect'))
      stale.onclick()
      assert.deepEqual(reads,['fx','decks','decks'])
      assert.deepEqual(sent,[])
    }finally{end()}
  }
})

test('local artist filters follow the selected time window without sending names',async()=>{
  const scores=n=>({seconds:60,xp:1,artists:[
    {name:'Artist '+n,seconds:60,xp:1,identified:false},{name:'Credited',seconds:60,xp:1,identified:true}]})
  const {end,click,change,get,reads,sent}=changedDesk(true,{xp:{...scores(1),periods:{'7d':scores(2)}}})
  try{
    await next();await click('Listening XP');change('Artist scores','local')
    assert.ok(get('Artist 1 · local'))
    assert.equal(get('Credited'),undefined)
    const field=get('Find a local artist')
    field.value='art';field.oninput()
    change('Listening period','7d')
    assert.equal(get('Find a local artist').value,'art')
    assert.equal(get('Artist scores').value,'local')
    assert.ok(get('Artist 2 · local'))
    assert.deepEqual(sent,[])
    assert.deepEqual(reads,['fx','xp'])
  }finally{end()}
})

test('voice groups only select existing phrases and never listen or confirm',async()=>{
  const voice={recording:false,model:'idle',action:null,phrases:{
    'time and volume':'fx pulse combine 2 3','load bank':'fx pulse bank 1',
    'weekly points':'streams xp 7d','pause':'pause','open video':'video open'}}
  const {end,click,change,get,sent}=changedDesk(false,{voice})
  try{
    await next();await click('Voice & sign-in')
    for(const [id,key] of [['pulse','load bank'],['xp','weekly points'],['picture','open video'],
      ['other','pause'],['bank','time and volume']]){
      change('Voice action group',id)
      assert.equal(get('Example voice phrase').value,key)
      assert.ok(get('1 of 5 voice actions'))
    }
    assert.deepEqual(sent,[])
    await click('Preview without mic')
    assert.deepEqual(sent,['speech preview time and volume'])
  }finally{end()}
})

test('schema and recipe comparisons stay inside one authorized snapshot as reads finish out of order',async()=>{
  const reads=[],pending={}
  const prefix='/api/studio/v1/'
  const read=key=>{
    reads.push(key)
    if(key==='services')return {version:1,requestsPerSecond:12,paths:['transport','schema','effect-settings'].map(s=>prefix+s)}
    return new Promise(resolve=>{pending[key]=resolve})
  }
  const {end,click,change,get,sent}=changedDesk(true,{},read)
  try{
    await next();await click('Service inspector')
    const old=get('Read snapshot').onclick()
    change('Service endpoint','schema')
    const current=get('Read snapshot').onclick()
    pending.transport({version:1,state:'playing'})
    await old
    assert.equal(get('Read snapshot').disabled,true)
    pending.schema({version:1,responses:{
      [prefix+'transport']:{properties:{state:{enum:['stopped','playing']},time:{type:['number','null']}}},
      [prefix+'denied']:{properties:{redacted:{type:'string'}}}}})
    await current
    assert.equal(get('Inspect response schema').children.length,1)
    assert.ok(get('number or null'))
    assert.equal(get('playing'),undefined)
    change('Service endpoint','effect-settings')
    const later=get('Read snapshot').onclick()
    pending['effect-settings']({version:1,recipes:[
      {group:'Main',name:'Dry',parameters:[{id:'volume',value:0},{id:'balance',value:1}]},
      {group:'Main',name:'Warm',parameters:[{id:'volume',value:-3},{id:'bass',value:2}]}]})
    await later
    change('Compare against recipe','1')
    for(const difference of ['-3 → 0','Default → 1','2 → Default'])assert.ok(get(difference))
    change('Recipe parameters','1');assert.ok(get('No parameter differences.'))
    assert.deepEqual(reads,['services','transport','schema','effect-settings'])
    assert.deepEqual(sent,[])
  }finally{end()}
})

test('paired envelope browser draws one bank at a time and never changes the rack',async()=>{
  const reads=[]
  const read=async key=>{
    reads.push(key)
    if(key==='services')return {version:1,requestsPerSecond:12,
      paths:['time','volume'].map(lane=>'/api/studio/v1/pulse-'+lane+'-curves')}
    const lane=key.split('-')[1]
    return {version:1,lane,banks:Array.from({length:15},(_,i)=>({number:i+1,name:'Group '+(i+1),
      pads:Array.from({length:36},(_,j)=>({name:'Sound '+(i+1)+'/'+(j+1),points:[[0,0,'line'],[1,1,'hold']]}))}))}
  }
  const {end,click,change,get,sent}=changedDesk(true,{},read)
  try{
    await next();await click('Service inspector')
    for(const lane of ['time','volume']){
      change('Service endpoint','pulse-'+lane+'-curves')
      await click('Read snapshot')
      assert.ok(get('36 of 36 factory '+lane+' pads · Preview only'))
      change('Envelope bank','15')
      await click('Inspect '+lane+' pad 36')
      assert.ok(get('Pad 36 · Sound 15/36'))
      assert.ok(get(lane==='time'?'100% · 1 beat · hold':'100% · 100% · hold'))
      const query=get('Find a pad in this bank')
      query.value='15/12';query.oninput()
      assert.ok(get('Pad 12 · Sound 15/12'))
      query.value='missing';query.oninput()
      assert.equal(get('Pad 12 · Sound 15/12'),undefined)
      const json=get('JSON response').parent
      assert.equal(json.children.length,1)
      json.open=true;json.ontoggle();json.ontoggle()
      assert.equal(json.children.length,2)
    }
    assert.deepEqual(reads,['services','pulse-time-curves','pulse-volume-curves'])
    assert.deepEqual(sent,[])
  }finally{end()}
})

test('XP discloses the leaderboard limit without exposing the rest of the profile', async()=>{
  const xp={artistCount:70,identifiedArtistCount:57,seconds:3000,xp:50,
    artists:Array.from({length:50},(_,i)=>({name:'Artist '+(i+1),seconds:60,xp:1,identified:true}))}
  const {end,click,get,sent}=changedDesk(true,{xp})
  try{
    await next();await click('Listening XP')
    assert.ok(get('Showing the top 50 of 70 artists. 57 identified across all plays. Search applies to the displayed list.'))
    const search=get('Find a local artist')
    search.value='Artist 66';search.oninput()
    assert.ok(get('0 of 50 top local artists'))
    assert.deepEqual(sent,[])
  }finally{end()}
})

test('preview a bank before loading and compare pads across banks at the same scale',async()=>{
  const catalog=JSON.parse(readFileSync(new URL('../mariana/pulse_presets.json',import.meta.url)))
  const pulse={banks:catalog.banks,knobs:catalog.knobs,pads:{time:catalog.layouts[0].time.map(s=>s.name)}}
  const presets={...catalog.sections,factory:{names:catalog.banks,layouts:catalog.layouts}}
  for(const paired of [true,false]){
    const {end,click,change,get,sent}=changedDesk(paired,{pulse,presets})
    try{
      await next();await click('Pulse')
      change('Pulse bank','2');await click('Preview bank')
      assert.equal(get('Factory bank').value,'1')
      await click('Pin reference')
      change('Factory bank','14')
      assert.ok(get('Replace reference'))
      const preview=get('Replace reference').parent.parent
      const scales=preview.walk().filter(e=>e.tag==='canvas').map(c=>c.attrs['aria-label'].split('Delay, ')[1])
      assert.equal(scales.length,2)
      assert.equal(scales[0],scales[1])
      change('Target lane','volume')
      assert.ok(get('Pin reference'))
      change('Target lane','time')
      await click('Clear reference')
      assert.ok(get('Pin reference'))
      assert.deepEqual(sent,[])
    }finally{end()}
  }
})

test('artist collaboration filter, grouped recipe previews and reference service displays',async()=>{
  const xp={seconds:75,xp:1,artists:[
    {name:'Solo',seconds:42,xp:0,plays:1,collaborationPlays:0,identified:true},
    {name:'Duo',seconds:33,xp:0,plays:4,collaborationPlays:3,identified:true}]}
  const voice={recording:false,model:'idle',phrases:{'pause':'pause','add effect tape echo':'fx add tape-echo'}}
  const host=changedDesk(false,{xp,voice})
  try{
    await next();await host.click('Listening XP')
    host.change('Artist scores','plays')
    assert.equal(host.get('Duo').parent.parent.children[0].children[0].textContent,'Duo')
    host.change('Artist scores','together')
    assert.equal(host.get('Solo'),undefined)
    assert.ok(host.get('4 plays · 3 with other artists'))
    await host.click('Voice & sign-in')
    host.change('Voice action group','effects')
    assert.equal(host.get('Example voice phrase').value,'add effect tape echo')
    assert.deepEqual(host.sent,[])
    await host.click('Preview without mic')
    assert.deepEqual(host.sent,['speech preview add effect tape echo'])
  }finally{host.end()}
  const services={'equalizer-bands':{frequenciesHz:[31,62,125]},replaygain:{modes:['off','album']}}
  const paired=changedDesk(true,{},async key=>key==='services'?
    {paths:Object.keys(services).map(n=>'/api/studio/v1/'+n),requestsPerSecond:12}:{version:1,...services[key]})
  try{
    await next();await paired.click('Service inspector');await paired.click('Read snapshot')
    assert.ok(paired.get('EQ centers in Hz · 31 · 62 · 125'))
    paired.change('Service endpoint','replaygain');await paired.click('Read snapshot')
    assert.ok(paired.get('ReplayGain modes · off · album'))
    assert.deepEqual(paired.sent,[])
  }finally{paired.end()}
})

test('bank stepping wraps and keeps the source slot and destination independent',async()=>{
  const catalog=JSON.parse(readFileSync(new URL('../mariana/pulse_presets.json',import.meta.url)))
  const presets={...catalog.sections,factory:{names:catalog.banks,layouts:catalog.layouts}}
  const {end,click,change,get,sent}=changedDesk(true,{presets})
  try{
    await next();await click('Pad library');change('Browse by','banks');change('Target pad','18')
    await click('31 · '+catalog.layouts[0].time[30].name)
    await click('Previous bank')
    assert.equal(get('Factory bank').value,'14')
    await click('Next bank');await click('Next bank')
    assert.deepEqual(sent,[])
    await click('Replace pad')
    assert.deepEqual(sent,['fx pulse assign time 18 bank-2-pad-31'])
  }finally{end()}
})

test('Mixxx setup submits once per snapshot and both surfaces show host waits',async()=>{
  for(const paired of [false,true]){
    const decks={setup:'idle',decks:[]}
    const {end,click,get,sent}=changedDesk(paired,{decks})
    try{
      await next();await click('Mixxx');await click('Connect')
      await click(paired?'Connect':'External Mixxx')
      assert.deepEqual(sent,['dj mixxx setup'])
      decks.setup='waiting';decks.seconds=37
      await click('Refresh')
      assert.ok(get('Waiting for host approval · 37 s elapsed'))
      assert.equal(get('Connect'),undefined)
    }finally{end()}
  }
})

test('average play sorting and replacing effects use separate explicit controls',async()=>{
  const xp={seconds:100,xp:1,artists:[{name:'A',seconds:80,plays:10,xp:1},{name:'B',seconds:20,plays:1,xp:0}]}
  const voice={model:'idle',phrases:{'replace effects with tape echo':'fx preset tape-echo'}}
  const {end,click,change,get,sent}=changedDesk(false,{xp,voice})
  try{
    await next();await click('Listening XP');change('Artist scores','average')
    assert.equal(get('20.0 s per play').parent.parent.children[0],get('20.0 s per play').parent)
    assert.ok(get('8.0 s per play'))
    await click('Voice & sign-in');change('Voice action group','replace')
    assert.deepEqual(sent,[])
    await click('Preview without mic')
    assert.deepEqual(sent,['speech preview replace effects with tape echo'])
  }finally{end()}
})

test('service inspector shows static engine limits and open-ended deck ranges',async()=>{
  const services={'speech-engines':{engines:['vosk','canary'],listenSeconds:7,confirmSeconds:30},
    'mixxx-controls':{taps:['play'],switches:['slip'],ranges:[{id:'seek',minimum:0,maximum:null}]}}
  const {end,click,change,get,sent}=changedDesk(true,{},async key=>key==='services'?
    {paths:Object.keys(services).map(n=>'/api/studio/v1/'+n),requestsPerSecond:12}:{version:1,...services[key]})
  try{
    await next();await click('Service inspector')
    change('Service endpoint','speech-engines');await click('Read snapshot')
    assert.ok(get('7 s capture · 30 s confirmation'))
    change('Service endpoint','mixxx-controls');await click('Read snapshot')
    assert.ok(get('seek · 0 to track end'))
    assert.deepEqual(sent,[])
  }finally{end()}
})

test('slow Mixxx reads finish before the bridge cache expires at every automatic cadence',async()=>{
  for(const paired of [true,false])for(const cadence of [2000,5000,10000]){
    let timer,probing=true
    const box=vm.createContext({document:{createElement:tag=>new Element(tag)},
      setTimeout:(fn,ms)=>{timer={fn,ms};return 1},clearTimeout:()=>{timer=null}})
    vm.runInContext(source,box)
    const root=new Element('section')
    const done=box.MarianaStudioDesk(root,async kind=>kind==='decks'
      ?{decks:[],setup:'idle',probing}:{layers:[],groups:{},controls:{}},assert.fail,paired)
    try{
      await next();root.get('Mixxx').onclick();await next()
      const delay=root.get('Mixxx status updates')
      delay.value=String(cadence);delay.onchange();await next()
      assert.equal(timer.ms,1000)
      probing=false;timer.fn();await next()
      assert.ok(root.get('Connect'))
      assert.equal(timer.ms,cadence)
      probing=true;timer.fn();await next()
      const manual=root.get('Mixxx status updates')
      manual.value='0';manual.onchange();await next()
      assert.equal(timer,null)
    }finally{done()}
  }
})

test('host retains just a validated ID for an explicit retry and forgets it on clear',async()=>{
  const {click,get,sent,end}=changedDesk(false,{voice:{guidedSignin:true,youtubeConfigured:true,model:'idle'}})
  try{
    await next();await click('Voice & sign-in')
    const enter=()=>{
      const field=get('YouTube recording to test')
      field.value='https://youtu.be/abcdefghijk';field.oninput()
    }
    enter()
    await click('Test access')
    const old=get('Test access')
    await click('Refresh')
    assert.equal(get('YouTube recording to test').value,'abcdefghijk')
    await old.onclick()
    assert.equal(sent.length,1)
    await click('Test access')
    assert.deepEqual(sent,Array(2).fill('youtube auth test https://www.youtube.com/watch?v=abcdefghijk'))
    await click('Clear recording')
    await click('Refresh')
    assert.equal(get('YouTube recording to test').value,'')
    assert.equal(get('Test access').disabled,true)
    enter()
    await click('Test access')
    await click('Forget browser')
    await click('Refresh')
    assert.equal(sent.at(-1),'youtube auth clear')
    assert.equal(get('YouTube recording to test').value,'')
  }finally{end()}
})


test('new read-only adapters show route states, formats, XP and catalogue choices',async()=>{
  const services={'clip-formats':{formats:['wav','flac']},'discovery-options':{pageSize:20,releaseTypes:['album','ep']},
    'listening-summary':{seconds:121,xp:2,partial:true},'mixxx-routing':{
      probing:false,decks:[{deck:1,playing:true,headphones:null,muted:false}]}}
  const {end,click,change,get,sent}=changedDesk(true,{},async key=>key==='services'?
    {paths:Object.keys(services).map(n=>'/api/studio/v1/'+n),requestsPerSecond:12}:{version:1,...services[key]})
  try{
    await next();await click('Service inspector')
    for(const [name,result] of [['clip-formats','Clip formats · wav · flac'],
      ['discovery-options','Release types · album · ep'],['listening-summary','2 min · 2 XP · Partial history'],
      ['mixxx-routing','Deck 1 · Playback on · Cue unknown · Mute off']]){
      change('Service endpoint',name);await click('Read snapshot')
      assert.ok(get(result))
    }
    assert.deepEqual(sent,[])
  }finally{end()}
})

test('Firefox-only hosts require explicit consent and hide unsupported Edge',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const root=new Element('section'), sent=[]
  const close=box.MarianaStudioDesk(root,async key=>key==='voice'?
    {recording:false,model:'idle',guidedSignin:true,guidedEdge:false}:
    {layers:[{name:'dry',values:{}}],choices:{},controls:{},units:{},groups:{One:['dry']}},
    cmd=>sent.push(cmd),false)
  try {
    await next()
    root.get('Voice & sign-in').onclick()
    await next()
    assert.equal(root.get('Edge'),undefined)
    root.get('Firefox').onclick()
    assert.deepEqual(sent,[])
    const consent=root.get('Allow use of selected browser')
    consent.checked=true
    consent.onchange()
    root.get('Firefox').onclick()
    assert.deepEqual(sent,['youtube auth signin firefox'])
    assert.equal(consent.checked,false)
  } finally {close()}
})

test('rack management in both desks protects deletes and targets the selected layer',async()=>{
  const box=vm.createContext({document:{createElement:tag=>new Element(tag)},setTimeout,clearTimeout})
  vm.runInContext(source,box)
  const fx={groups:{Effects:['choir']},layers:[{name:'dry',values:{}},{name:'choir',values:{}}],
    controls:{},choices:{},units:{},racks:{saved:[{name:'night',layers:['room','choir']}],removed:['old'],undo:true}}
  for(const paired of [false,true]){
    const root=new Element('section'), sent=[]
    const dispose=box.MarianaStudioDesk(root,async()=>fx,cmd=>sent.push(cmd),paired)
    const click=async name=>{root.get(name).onclick();await next()}
    await next()
    await click('2 · choir')
    await click('Replace layer')
    await click('Duplicate')
    await click('Undo edit')
    assert.deepEqual(sent,['fx replace 2 choir','fx duplicate 2','fx undo'])
    assert.ok(root.get('room → choir'))
    await click('Delete rack')
    assert.equal(sent.length,3)
    await click('Cancel')
    await click('Delete rack')
    await click('Confirm delete')
    assert.equal(sent.at(-1),'fx delete night confirm')
    await click('Update rack')
    await click('Confirm update')
    assert.equal(sent.at(-1),'fx update night')
    await click('Restore')
    assert.equal(sent.at(-1),'fx restore old')
    const input=root.get('New rack name')
    input.value='Train Ride'
    await click('Save as new')
    await click('Rename')
    await click('Make a copy')
    assert.deepEqual(sent.slice(-3),['fx create train-ride','fx rename night train-ride','fx copy night train-ride'])
    dispose()
  }
  const root=new Element('section')
  const dispose=box.MarianaStudioDesk(root,async()=>({...fx,canManageRacks:false}),()=>{},true)
  await next()
  assert.ok(root.get('Load rack'))
  assert.equal(root.get('Delete rack'),undefined)
  assert.equal(root.get('Save as new'),undefined)
  dispose()
})

test('playback and rack icons expose labels and change shape without rebuilding on each poll',()=>{
  const box=vm.createContext({})
  vm.runInContext(source,box)
  const doc={createElementNS:(_,name)=>({...new Element(name),localName:name,
    append:Element.prototype.append,setAttribute:Element.prototype.setAttribute})}
  const target=new Element('button')
  target.ownerDocument=doc
  target.getAttribute=k=>target.attrs[k]
  target.replaceChildren=svg=>{target.firstElementChild=svg}
  for(const [key,label] of [['play','Play'],['pause','Pause'],['screen','Full screen'],
      ['muted','Unmute'],['copy','Duplicate'],['delete','Delete rack'],['back','Back ten seconds']]){
    box.MarianaGlyph(target,key,label)
    const svg=target.firstElementChild
    assert.equal(svg.localName,'svg')
    assert.ok(svg.children[0].attrs.d.length>6)
    assert.equal(target.getAttribute('aria-label'),label)
    assert.equal(target.title,label)
    box.MarianaGlyph(target,key,label)
    assert.equal(target.firstElementChild,svg)
  }
})
