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
  box.children.at(-1).children[0].onclick();
  assert.deepEqual(submitted.at(-1),['lyrics pick 1','first',18]);
  panel.update(null,{occurrence:'second'});
  assert.deepEqual(submitted.at(-1),['lyrics current','second',undefined]);
  panel.allow(false);
  panel.update(null,{occurrence:'third'});
  assert.equal(submitted.length,3);
  assert.equal(panel.opened(),false);
  assert.equal(trigger.hidden,true);
});
