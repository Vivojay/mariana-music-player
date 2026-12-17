import {readFileSync} from 'node:fs'
import {test} from 'node:test'
import assert from 'node:assert/strict'
import vm from 'node:vm'
const script = readFileSync(new URL('../web/player/player.js',import.meta.url),'utf8')
const start=script.indexOf('// Keep platform transport clocks')
function mount() {
  assert.ok(start>0)
  const events={},actions=[],sent=[],clocks=[]
  const subscribe=(name,callback)=>{events[name]=callback}
  const strip={addEventListener:subscribe,setPointerCapture(){}}
  const opt={checked:false,parentElement:{hidden:true},addEventListener:subscribe}
  const window={MarianaNativeShell:'ios',webkit:{messageHandlers:{marianaPlayback:{postMessage:p=>sent.push(p)}}},addEventListener:subscribe}
  const document={body:{dataset:{}},querySelector:()=>({})}
  const navigator={mediaSession:{setPositionState:p=>clocks.push(p)}}
  const el=id=>id==='island-choice'?opt:id==='dock-title'?strip:{click:()=>actions.push(id)}
  const audio={currentTime:4,duration:25,paused:false,playbackRate:1}
  vm.runInNewContext(script.slice(start),{window,document,el,navigator,current:{title:'Fixture',by:'Artist'},audio,
    mediaEvent:subscribe,performance,innerWidth:400})
  return {events,actions,sent,clocks,opt,audio}
}
test('swipes move once and leave system edges, taps and vertical scrolling alone',()=>{
  const {events,actions}=mount()
  for (const [start,end,y] of [[210,100,0],[180,285,0],[200,179,0],[172,246,200],[10,145,0]]) {
    const p={pointerType:'touch',pointerId:4,isPrimary:true}
    events.pointerdown({...p,clientX:start,clientY:0})
    events.pointerup({...p,clientX:end,clientY:y})
  }
  assert.deepEqual(actions,['next','previous'])
})
test('only opted-in activity shares title and artist, deduplicates updates and ends on opt-out',()=>{
  const {events,sent,clocks,opt,audio}=mount()
  events.play()
  assert.equal(sent[0].state,'stop')
  assert.equal(clocks[0].position,4)
  opt.checked=true
  events.change()
  events.play()
  assert.equal(sent.length,2)
  assert.equal(sent[1].title,'Fixture')
  audio.paused=true
  events.pause()
  assert.equal(sent.at(-1).state,'paused')
  opt.checked=false
  events.change()
  assert.equal(sent.at(-1).state,'stop')
  assert.equal(sent.at(-1).title,undefined)
})
