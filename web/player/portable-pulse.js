// Local-only Pulse state. A change commits after the player accepts its new worklet plan.
(() => {
  'use strict';
  const {banks,layouts,sections,knobs}=globalThis.MarianaPulseLibrary;
  const lanes=['time','volume'];
  const both=f=>Object.fromEntries(lanes.map(l=>[l,f(l)]));
  const slug=s=>s.toLowerCase().replaceAll('×','x').replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');
  const presets=both(l=>sections[l].map(group=>({name:group.name,
    slots:group.slots.map(slot=>({...slot,id:slug(slot.name)}))})));
  const pool=both(l=>sections[l].flatMap(group=>group.slots));
  const factory=both(l=>banks.map((_,i)=>{
    const start=(i-layouts.length)*36;
    return layouts[i]?.[l] ?? pool[l].slice(start,start+36);
  }));
  const keys=object=>Object.keys(object).sort().join(' ');
  const exact=(value,fields)=>value && typeof value==='object' && !Array.isArray(value) && keys(value)===fields;
  const same=(a,b)=>a===b || JSON.stringify(a)===JSON.stringify(b);
  function check(condition,reason='Invalid Pulse setting. Try fx pulse help.') {
    if (!condition) throw Error(reason);
  }
  function index(text,count=36) {
    const i=Number(text);
    check(/^\d+$/.test(text) && i>=1 && i<=count,'Choose a number from 1 to '+count+'.');
    return i-1;
  }
  function bounded(n,lo,hi) {
    check(Number.isFinite(n) && n>=lo && n<=hi,'Choose a value from '+lo+' to '+hi+'.');
  }
  function number(text) {
    check(typeof text==='string' && text.trim() && Number.isFinite(Number(text)));
    return Number(text);
  }
  function validateKnobs(k) {
    check(exact(k,keys(knobs)));
    for (const [name,lo,hi] of [['bpm',40,240],['phase',-4,4],['attack',0,500],['release',0,1000],
      ['timeMix',0,1],['volumeMix',0,1],['tension',-1,1]]) bounded(k[name],lo,hi);
    for (const flag of ['hq','declick','compensate','dc']) check(typeof k[flag]==='boolean');
    check([1,2,4,8].includes(k.beats) && ['now','beat','bar'].includes(k.sync));
    for (const l of lanes) {
      const slot=k[l+'Slot'];
      check(Number.isInteger(slot) && slot>=0 && slot<36);
    }
  }
  function validatePoints(points,lane) {
    check(Array.isArray(points) && points.length>=2 && points.length<=129);
    let last=-1;
    for (const point of points) {
      check(Array.isArray(point) && point.length===3);
      const [x,y,mode]=point;
      bounded(x,0,1);
      bounded(y,0,lane==='time'?8:1);
      check(x-last>=.0001 && ['line','smooth','hold','in','out'].includes(mode),
        'Keep the points in order, at least 0.01% apart, with a supported curve shape.');
      last=x;
    }
    check(points[0][0]===0 && last===1,'Keep both endpoints at 0% and 100%.');
  }
  function restore(value) {
    check(exact(value,'bank enabled knobs version') && value.version===1 && typeof value.enabled==='boolean',
      'Invalid saved Pulse settings.');
    validateKnobs(value.knobs);
    check(exact(value.bank,'time volume'));
    for (const l of lanes) {
      const slots=value.bank[l];
      check(Array.isArray(slots) && slots.length===36);
      for (const slot of slots) {
        check(exact(slot,'name points') && typeof slot.name==='string' && slot.name.length<=40 &&
          !/[\x00-\x1f\x7f-\x9f]/.test(slot.name));
        validatePoints(slot.points,l);
      }
    }
    return value;
  }
  function edited(op,lane,original,args) {
    const points=original.slice(), scale=lane==='time'?1:100;
    const [a,b,c,d]=args;
    if (op==='steps' && args.length>=2 && args.length<=16) {
      const steps=args.map((s,i)=>[i/args.length,number(s)/scale,'hold']);
      return [...steps,[1,steps.at(-1)[1],'hold']];
    }
    if (op==='point' && args.length===4) {
      const point=[number(b)/100,number(c)/scale,d];
      if (a==='add') {
        points.push(point);
        points.sort((left,right)=>left[0]-right[0]);
      } else points[index(a,points.length)]=point;
      return points;
    }
    if (op==='remove' && args.length===1) {
      const i=index(a,points.length);
      check(i>0 && i<points.length-1,'Only interior points can be removed.');
      points.splice(i,1);
      return points;
    }
    check(op==='transform' && args.length===1);
    if (a==='flatten') return [0,1].map(x=>[x,Number(lane==='volume'),'line']);
    if (a==='invert') {
      const top=lane==='time'?Math.max(...points.map(p=>p[1])):1;
      return points.map(([x,y,mode])=>[x,top-y,mode]);
    }
    check(a==='repeat' && (points.at(-2)[2]==='hold' || points[0][1]===points.at(-1)[1]),
      'To double the pattern, match the endpoints or hold the final segment.');
    return [...[0,1].flatMap(n=>points.slice(0,-1).map(([x,y,mode])=>[(x+n)/2,y,mode])),points.at(-1)];
  }
  const help=[
    'fx pulse on | off | toggle | status | meters | open | close | align',
    'fx pulse copy|swap time|volume|both SOURCE_PAD TARGET_PAD',
    'fx pulse banks | bank 1–15 [time|volume] | combine TIME_BANK VOLUME_BANK | undo-bank | randomize [LANE] | hybridize [LANE]',
    'fx pulse pads [LANE] | presets [LANE] [FILTER] | find LANE FILTER | assign LANE PAD PRESET',
    'fx pulse time PAD | volume PAD | pair TIME_PAD VOLUME_PAD · pads 1–36',
    'fx pulse curve LANE PAD | point LANE PAD INDEX|add POSITION VALUE line|hold|smooth|in|out',
    'fx pulse steps LANE PAD VALUE VALUE ... | remove LANE PAD INDEX | transform LANE PAD invert|repeat|flatten',
    'Position and volume use 0–100%, time uses 0–8 beats.',
    'fx pulse bpm 40–240 | beats 1|2|4|8 | sync now|beat|bar | mix LANE 0–100',
    'fx pulse set phase -4–4 | attack 0–500 | release 0–1000 | tension -100–100',
    'fx pulse set declick|dc|hq|compensate on|off · fx save/load NAME'
  ].join('\n');
  // Match the native 8,192-cell interpolation grid. Compile away from the audio
  // thread and retain just the last eight curves to bound memory while browsing.
  const compiled=new Map();
  function table(points) {
    if (compiled.has(points)) return compiled.get(points);
    const size=8192, data=new Float64Array(size*2);
    for (let i=1;i<points.length;i++) {
      const [x,y,shape]=points[i-1], [end,value]=points[i];
      for (let j=Math.ceil(x*size);j<Math.ceil(end*size);j++) {
        let t=(j/size-x)/(end-x);
        if (shape==='smooth') t=t*t*(3-2*t);
        else if (shape==='in') t*=t;
        else if (shape==='out') t*=2-t;
        else if (shape==='hold') t=0;
        data[j]=y+(value-y)*t;
      }
      if (shape==='hold') data[size+Math.ceil(end*size)-1]=1;
    }
    for (let j=0;j<size;j++) {
      const right=j===size-1?points.at(-1)[1]:data[j+1];
      data[size+j]=data[size+j]?0:right-data[j];
    }
    if (compiled.size===8) compiled.delete(compiled.keys().next().value);
    compiled.set(points,data);
    return data;
  }
  function create() {
    let current={version:1,enabled:false,knobs:{...knobs},bank:both(l=>pool[l].slice(0,36))};
    let undo=null, revision=0;
    const stamp=()=>'v-'+revision.toString(16).padStart(16,'0');
    const active=(state,l)=>state.bank[l][state.knobs[l+'Slot']];
    function view(name) {
      if (name==='presets') return {...presets,factory:{names:banks,layouts}};
      check(name==='pulse');
      const {enabled,bank,knobs:k}=current;
      return {enabled,banks,knobs:k,pads:both(l=>bank[l].map(s=>s.name)),
        padCurves:both(l=>bank[l].map(s=>s.points)),padVersions:both(stamp),
        curves:both(l=>active(current,l).points),
        matches:both(l=>factory[l].flatMap((pads,i)=>same(pads,bank[l])?[i+1]:[]))};
    }
    function status() {
      const k=current.knobs;
      return ['Pulse '+(current.enabled?'on':'off'),k.bpm+' BPM',k.beats+' beats','Sync '+k.sync,
        ...lanes.map(l=>l+' '+(k[l+'Slot']+1)+' '+active(current,l).name+' '+Math.round(k[l+'Mix']*100)+'%'),
        'Phase '+k.phase,'Attack '+k.attack+' ms','Release '+k.release+' ms','Tension '+Math.round(100*k.tension)+'%',
        ...['hq','dc','declick','compensate'].map(flag=>flag+' '+(k[flag]?'on':'off'))].join(' · ');
    }
    function prepare(words,position) {
      const [op='status',...args]=words.map(w=>w.toLowerCase());
      const [a,b]=args, n=args.length;
      const k={...current.knobs}, next={...current,knobs:k};
      const replace=(l,pads)=>{
        if (!same(next.bank[l],pads)) next.bank={...next.bank,[l]:pads};
      };
      const assign=(l,i,slot)=>{
        const lane=[...next.bank[l]];
        lane[i]=slot;
        replace(l,lane);
        k[l+'Slot']=i;
      };
      if (op==='help' || op==='?') return help;
      if (op==='status' && !n) return status();
      if (op==='banks' && !n) return banks.map((name,i)=>(i+1)+'. '+name).join('\n');
      if (op==='pads' && (!n || (n===1 && lanes.includes(a))))
        return (n?[a]:lanes).map(l=>l+' · '+next.bank[l].map((s,i)=>(i+1)+'. '+s.name).join(' · ')).join('\n');
      if (op==='find' && lanes.includes(a) && n>1) {
        const term=slug(args.slice(1).join(' '));
        return factory[a].flatMap((pads,i)=>pads.map((s,j)=>'bank-'+(i+1)+'-pad-'+(j+1)+' · '+banks[i]+' / '+s.name))
          .filter(row=>term && slug(row).includes(term)).join('\n') || 'No matching Pulse pads.';
      }
      if (op==='presets') {
        const selected=lanes.includes(a)?[args.shift()]:lanes, term=slug(args.join(' '));
        return selected.flatMap(l=>presets[l].flatMap(g=>{
          const list=g.slots.filter(s=>slug(g.name+' '+s.name).includes(term)).map(s=>s.id);
          return list.length?[l+' / '+g.name+' · '+list.join(', ')]:[];
        })).join('\n') || 'No matching Pulse presets.';
      }
      if (['on','off','toggle','bypass'].includes(op) && !n)
        next.enabled=op==='toggle'?!next.enabled:op==='on';
      else if (op==='align' && !n) {
        check(next.enabled && Number.isFinite(position),'Enable Pulse and play a local file before aligning.');
        k.phase=Number((((position*k.bpm/60+4)%8)-4).toFixed(5));
      } else if (op==='undo-bank' && !n) {
        check(undo,'No bank switch to undo.');
        next.bank=undo;
      } else if ((op==='copy'||op==='swap') && n===3) {
        check(a==='both'||lanes.includes(a));
        check(args.slice(1).every(p=>/^(?:0?[1-9]|[12][0-9]|3[0-6])$/.test(p)));
        const source=index(b), target=index(args[2]);
        for(const lane of a==='both'?lanes:[a]){
          const slots=[...current.bank[lane]];
          slots[target]=current.bank[lane][source];
          if(op==='swap')slots[source]=current.bank[lane][target];
          replace(lane,slots);
        }
      } else if (op==='combine' && n===2) {
        const time=index(a,banks.length), volume=index(b,banks.length);
        replace('time',factory.time[time]);
        replace('volume',factory.volume[volume]);
      } else if (op==='bank' && (n===1 || (n===2 && lanes.includes(b)))) {
        const i=index(a,banks.length);
        for (const l of b?[b]:lanes) replace(l,factory[l][i]);
      } else if (['randomize','hybridize'].includes(op) && (!n || (n===1 && lanes.includes(a)))) {
        for (const l of n?[a]:lanes) {
          const available=[...pool[l]];
          replace(l,next.bank[l].map((s,i)=>op==='hybridize' && i%2===0?s:
            available.splice(Math.floor(Math.random()*available.length),1)[0]));
        }
      } else if (op==='pair' && n===2) {
        k.timeSlot=index(a);
        k.volumeSlot=index(b);
      } else if (lanes.includes(op) && n===1) k[op+'Slot']=index(a);
      else if (op==='assign' && lanes.includes(a) && n>=3) {
        const id=slug(args.slice(2).join(' '));
        const match=/^bank-(\d+)-pad-(\d+)$/.exec(id);
        const slot=match ? factory[a][index(match[1],banks.length)][index(match[2])] :
          pool[a].find(s=>slug(s.name)===id);
        check(slot,'Unknown preset. Try fx pulse presets '+a+'.');
        assign(a,index(b),slot);
      } else if (['curve','point','remove','steps','transform'].includes(op) && lanes.includes(a) && n>=2) {
        const i=index(b), original=next.bank[a][i], values=args.slice(2);
        if (op==='curve' && !values.length) return [original.name+' · '+stamp(),
          ...original.points.map(([x,y,mode],j)=>(j+1)+'. '+x*100+'% · '+(a==='volume'?y*100+'%':y+' beats')+' · '+mode)].join('\n');
        if (values[0]?.startsWith('v-')) check(values.shift()===stamp() && k[a+'Slot']===i,
          'The active pad changed. Refresh Pulse before editing.');
        const points=edited(op,a,original.points,values);
        validatePoints(points,a);
        assign(a,i,same(points,original.points)?original:{name:'Custom '+a+' '+(i+1),points});
      } else if (['beats','bpm','sync'].includes(op) && n===1) k[op]=op==='sync'?a:number(a);
      else if (op==='mix' && lanes.includes(a) && n===2) k[a+'Mix']=number(b)/100;
      else if (op==='set' && n===2 && ['attack','release','phase','tension'].includes(a))
        k[a]=number(b)/(a==='tension'?100:1);
      else if (op==='set' && n===2 && ['declick','dc','hq','compensate'].includes(a) && ['on','off'].includes(b))
        k[a]=b==='on';
      else throw Error('Unknown Pulse command. Try fx pulse help.');
      validateKnobs(k);
      return next;
    }
    function commit(state,loaded=false) {
      if (loaded) undo=null;
      else if (state.bank!==current.bank) undo=current.bank;
      current=state;
      revision++;
    }
    const plan=(state=current)=>state.enabled?{...state.knobs,
      time:table(active(state,'time').points),volume:table(active(state,'volume').points)}:null;
    return {view,status,prepare,commit,restore,plan,snapshot:()=>current};
  }
  globalThis.MarianaPortablePulse=Object.freeze({create});
})();
