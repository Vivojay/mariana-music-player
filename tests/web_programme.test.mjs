import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {runInNewContext} from 'node:vm';

const source=readFileSync(new URL('../web/player/programme.js',import.meta.url),'utf8');
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function fixture(){
  const received=[], requests=[], urls=[], released=[];
  let count=0, played=0, seconds=0, forbidden=false, firstBuffer;
  class Box extends EventTarget {
    constructor(){super();this.children=[];this.classList={add(){}};}
    append(...children){this.children.push(...children);}
    setAttribute(){}
  }
  const document={getElementById(){return null;},createElement:()=>new Box()};
  const buffered={get length(){return count?1:0;},start:()=>0,end:()=>Math.max(0,(count-1)*.5)};
  const movie=Object.assign(new Box(),{
    readyState:4,buffered,removeAttribute(){},pause(){},load(){},play(){firstBuffer??=buffered.end();played++;},
  });
  Object.defineProperty(movie,'currentTime',{get:()=>seconds,set(){throw Error('Unexpected seek');}});
  Object.defineProperty(movie,'src',{set:url=>queueMicrotask(()=>urls.at(-1).dispatchEvent(new Event('sourceopen')))});
  class Source extends EventTarget {
    static isTypeSupported(){return true;}
    addSourceBuffer(type){
      assert.match(type,/avc1.4d4028, mp4a.40.2/);
      const sb=Object.assign(new EventTarget(),{buffered,
        appendBuffer(bytes){
          assert.equal(bytes.length,8);
          received.push(bytes);
          count++;
          if(played)seconds=Math.max(0,buffered.end()-1.5);
          queueMicrotask(()=>sb.dispatchEvent(new Event('updateend')));
        },
        remove(){queueMicrotask(()=>sb.dispatchEvent(new Event('updateend')));},
      });
      return sb;
    }
  }
  const scope={document,MediaSource:Source,TextDecoder,AbortController,setTimeout,clearTimeout,
    URL:{createObjectURL:ms=>{urls.push(ms);return 'blob:test';},revokeObjectURL:s=>released.push(s)}};
  runInNewContext(source,scope);
  const container=new Box();
  const app=scope.MarianaProgramme.mount({container,movie,relay:true,quality:{value:'auto'},
    begin(){},release(){},display(){},
    request:async data=>{
      requests.push(data);
      if(data.stop)return {};
      if(forbidden)throw Object.assign(Error('Access ended.'),{denied:true});
      if(data.index===601)return new Promise(()=>{});
      assert.equal(data.index,count);
      const meta={index:count,stream:'one',video:true,start:60,speed:1};
      return Buffer.concat([Buffer.from(JSON.stringify(meta)+'\n'),Buffer.from([97,118,99,67,1,77,64,40])]);
    }});
  return {app,container,urls,released,received,requests,movie,plays:()=>played,reserve:()=>firstBuffer,deny(){forbidden=true;}};
}

test('five minutes of fragmented output keep one decoder, one start and no clock seeks', async()=>{
  const {app,container,urls,released,received,requests,movie,plays,reserve}=fixture();
  app.grant(true);
  container.children[1].onclick();
  await flush();
  assert.equal(requests.length,602);
  assert.equal(reserve(),3.5);
  assert.equal(received.length,601);
  assert.equal(urls.length,1);
  assert.equal(plays(),1);
  assert.equal(movie.playbackRate,1);
  assert.equal(movie.muted,false);
  assert.equal(app.audible(),358.5);
  app.resume();
  assert.equal(plays(),1);
  movie.paused=true;
  app.resume();
  assert.equal(plays(),2);
  assert.equal(urls.length,1);
  assert.deepEqual(released,[]);
  app.grant(false);
  assert.equal(requests.at(-1).stop,true);
  assert.equal(app.active(),false);
  assert.equal(container.hidden,true);
  assert.deepEqual(released,['blob:test']);
});

test('an unapproved listener cannot start and a revoked stream does not retry',async()=>{
  const {app,container,requests,deny}=fixture();
  container.children[1].onclick();
  assert.equal(requests.length,0);
  app.grant(true);
  deny();
  container.children[1].onclick();
  await flush();
  assert.equal(app.active(),false);
  assert.equal(requests.length,2);
  assert.equal(requests[1].stop,true);
});

test('each device chooses its own holiday, vacation dates and off switch',async()=>{
  const calendar=readFileSync(new URL('../web/player/region.js',import.meta.url),'utf8');
  class Node {
    constructor(){this.children=[];this.dataset={};}
    append(child){this.children.push(child);}
    setAttribute(){}
  }
  const view=async (prefs,day,offline)=>{
    const root=new Node(), html=new Node(), calls=[];
    const scope={
      document:{getElementById:()=>root,documentElement:html,createElement:()=>new Node(),addEventListener(){}},
      localStorage:{getItem:()=>JSON.stringify(prefs)},navigator:{language:'en-US'},
      setInterval(){},MarianaCalendar:offline,
      Date:class extends Date {constructor(){super(day+'T12:00:00');}},
      fetch:async url=>{
        calls.push(url);
        return {ok:true,json:async()=>({theme:'spring',names:['Easter'],verse:['Daybreak','A poet'],origin:'network',region:'US',calendar:true})};
      },
    };
    runInNewContext(calendar,scope);await flush();
    const verse=root.children[2];
    return {theme:html.dataset.occasion,label:root.children[0].textContent,calls,hidden:verse.hidden,
      line:verse.children[0].textContent,credit:verse.children[1].textContent};
  };
  const auto=await view({},'2026-04-05');
  assert.match(auto.calls[0],/auto=1/);
  assert.equal(auto.label,'Easter');
  assert.equal(auto.line,'“Daybreak”');
  assert.equal(auto.credit,' — A poet');
  assert.equal(auto.hidden,false);
  const away=await view({region:'IN-MH',from:'2026-07-04',to:'2026-07-05'},'2026-07-04');
  assert.match(away.calls[0],/auto=0&region=IN-MH/);
  assert.equal(away.theme,'vacation');
  assert.match(away.line,/long way home/);
  assert.equal(away.credit,'');
  const offline={US:{'2026-07-04':['festival',['Independence Day']]}};
  assert.equal((await view({region:'JP'},'2026-07-04',offline)).theme,'');
  assert.equal((await view({region:'US'},'2026-07-04',offline)).label,'Independence Day');
  assert.equal((await view({region:'JP'},'2026-12-25',offline)).theme,'winter');
  assert.equal((await view({region:'JP'},'2026-01-01',offline)).theme,'lights');
  const disabled=await view({on:false},'2026-12-25');
  assert.deepEqual(disabled.calls,[]);
  assert.equal(disabled.hidden,true);
  const local={'':{'2026-12-25':['winter',['Christmas'],['A tune','Wordsworth']]}};
  const christmas=await view({region:'JP'},'2026-12-25',local);
  assert.equal(christmas.credit,' — Wordsworth');
  assert.equal(christmas.line,'“A tune”');
  assert.equal((await view({},'2026-12-26',local)).hidden,true);
});

test('buffer measurement stops at a gap and ignores played ranges',()=>{
  const context={};
  runInNewContext(source,context);
  const spans={length:3,start:i=>[1,8,20][i],end:i=>[4,12,30][i]};
  assert.equal(context.MarianaProgramme.runway(spans,3),1);
  assert.equal(context.MarianaProgramme.runway(spans,8),4);
  assert.equal(context.MarianaProgramme.runway(spans,17),0);
});

test('five simulated relay minutes with 540 ms requests and periodic 2 s stalls', async()=>{
  let time=0, position=0, bufferedEnd=0, count=0, starts=0, gaps=0, batches=0;
  class Box extends EventTarget {
    constructor(){super();this.children=[];this.classList={add(){}};}
    append(...children){this.children.push(...children);}
    setAttribute(){}
  }
  const buffered={get length(){return bufferedEnd?1:0;},start:()=>0,end:()=>bufferedEnd};
  const media=[];
  const movie=Object.assign(new Box(),{readyState:4,buffered,paused:true,
    pause(){this.paused=true;},play(){this.paused=false;starts++;},removeAttribute(){},load(){}});
  Object.defineProperty(movie,'currentTime',{get:()=>position,set(){throw Error('Clock correction');}});
  Object.defineProperty(movie,'src',{set:()=>queueMicrotask(()=>media.at(-1).dispatchEvent(new Event('sourceopen')))});
  class Source extends EventTarget {
    static isTypeSupported(){return true;}
    addSourceBuffer(){
      const queue=Object.assign(new EventTarget(),{buffered,appendBuffer(bytes){
        bufferedEnd=Number(new TextDecoder().decode(bytes.slice(8)))/2;
        queueMicrotask(()=>queue.dispatchEvent(new Event('updateend')));
      },remove(){queueMicrotask(()=>queue.dispatchEvent(new Event('updateend')));}});
      return queue;
    }
  }
  const context={document:{getElementById(){return null;},createElement:()=>new Box()},MediaSource:Source,
    TextDecoder,AbortController,setTimeout,clearTimeout,URL:{createObjectURL:m=>{media.push(m);return 'blob:video';},revokeObjectURL(){}}};
  runInNewContext(source,context);
  const container=new Box();
  const app=context.MarianaProgramme.mount({container, movie,relay:true,quality:{value:'auto'},
    begin(){},release(){},display(){},request:async({batch,index,stop})=>{
      if(stop)return {};
      if(time>=300)return new Promise(()=>{});
      // Account for encoding in real time. The host only returns already available frames.
      time=Math.max(time,index*.5);
      const next=Math.min(Math.floor(time*2)+1,index+(batch||1));
      const duration=++count%37===0?2:.54;
      if(next-index>1)batches++;
      if(!movie.paused){
        if(position+duration>bufferedEnd)gaps++;
        position=Math.min(position+duration,bufferedEnd);
      }
      time+=duration;
      const header={index,next,stream:'test',video:true,start:0,speed:1};
      return Buffer.concat([Buffer.from(JSON.stringify(header)+'\n'),Buffer.from([97,118,99,67,1,77,64,40]),Buffer.from(String(next-1))]);
    }});
  app.grant(true);container.children[1].onclick();await flush();
  assert.ok(position>290);
  assert.equal(gaps,0);
  assert.ok(batches>10);
  assert.equal(starts,1);
  assert.equal(media.length,1);
  app.grant(false);
});

test('adjacent host-speaker windows append to the same decoder and a real seek retires it',async()=>{
  const offsets=[], releases=[], sources=[];
  class Source extends EventTarget {
    constructor(){super();this.readyState='open';}
    static isTypeSupported(type){return type==='video/mp4; codecs="avc1.4d4028"';}
    addSourceBuffer(){
      const queue=Object.assign(new EventTarget(),{appendBuffer(){
        offsets.push(this.timestampOffset);
        queueMicrotask(()=>this.dispatchEvent(new Event('updateend')));
      }});
      return queue;
    }
  }
  const context={MediaSource:Source,setTimeout,clearTimeout,URL:{
    createObjectURL:m=>{sources.push(m);return 'blob:'+sources.length;},revokeObjectURL:u=>releases.push(u)}};
  runInNewContext(source,context);
  const video={currentTime:0,set src(value){queueMicrotask(()=>sources.at(-1).dispatchEvent(new Event('sourceopen')));}};
  const queue=context.MarianaProgramme.pictureQueue(video);
  const blob={arrayBuffer:async()=>new Uint8Array([97,118,99,67,1,77,64,40]).buffer};
  const {signal}=new AbortController();
  for(let i=0;i<50;i++){
    const result=await queue.feed(blob,{ticket:String(i),nextTicket:String(i+1),offset:45+i*6,end:53+i*6},signal);
    assert.equal(result.origin,45);
    assert.equal(result.continued,i>0);
  }
  assert.equal(sources.length,1);
  assert.deepEqual(offsets,Array.from({length:50},(_,i)=>i*6));
  const result=await queue.feed(blob,{ticket:'seek',offset:1300,end:1308},signal);
  assert.equal(result.continued,false);
  assert.equal(sources.length,2);
  queue.clear();
  assert.deepEqual(releases,['blob:1','blob:2']);
});
