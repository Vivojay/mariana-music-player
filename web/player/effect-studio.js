(() => {
  'use strict';
  const moduleURL = new URL('effect-worklet.js',document.currentScript.src).href;
  const {groups,controls,choices={},aliases={},scales=[],units={}}=globalThis.MarianaFxCatalogue;
  const presets=Object.assign(Object.create(null),...Object.values(groups));
  const maxLayers=4;
  const nonEffectKeys=new Set(['chorus_rate','chorus_depth','delay_time','delay_repeats','room_size','pan_rate',
    'convolve_size','reverb_decay','mix','retune_ms',...Object.keys(choices)]);
  const audible=layer=>!layer.bypass && layer.rack.mix!==0 && Object.entries(layer.rack)
    .some(([key,value])=>!nonEffectKeys.has(key) && !/^(low|mid|high|band)_/.test(key) && value!==controls[key][2]);
  const layerFor=name=>({name,rack:{...presets[name]},bypass:false});
  const label=key=>key.replaceAll('_','-');
  const showValue=(key,value)=>choices[key]?.[value] ?? value;
  const forAudio=layers=>({layers:layers.map(layer=>{
    const scale=layer.rack.tune && scales[layer.rack.tune_scale];
    return scale ? {...layer,rack:{...layer.rack,tune_notes:scale}} : layer;
  })});
  const storageKey = name => window.MarianaProfiles?.key('mariana.fx.'+name) ?? 'mariana.fx.'+name;
  const validName = name => /^[a-z0-9][a-z0-9-]{0,39}$/.test(name || '');
  const validValue=(key,value)=>Object.hasOwn(controls,key) && Number.isFinite(value)
    && value>=controls[key][0] && value<=controls[key][1] && (!choices[key] || Number.isInteger(value));
  function readValue(key,text) {
    const name=text.trim().toLowerCase().replaceAll('♯','#').replaceAll('♭','b').replaceAll(' ','-');
    const choice=choices[key]?.findIndex(option=>option.toLowerCase()===name);
    const alias=aliases[key];
    const value=choice>=0 ? choice : alias && Object.hasOwn(alias,name) ? alias[name] : Number(text);
    if (!text.trim() || !validValue(key,value)) throw Error('Invalid '+label(key)+'. Try fx controls.');
    return value;
  }
  const validRack=rack=>rack && !Array.isArray(rack) && typeof rack==='object'
    && Object.entries(rack).every(([key,value])=>validValue(key,value));

  function mount(el, audio, active) {
    let layers=[layerFor('dry')], mic=null, ticket=0, pending=false, enabled=false, meters=[];
    let changes=Promise.resolve();
    const history=[],libraryState={};
    const pulse=globalThis.MarianaPortablePulse?.create();
    const editor=el('fx-pulse'), desk={};
    let mounted=false;
    if (pulse && editor) {
      editor.addEventListener('toggle',()=>{
        if (!editor.open) return;
        if (mounted) { desk.refresh(); return; }
        globalThis.MarianaStudioDesk(el('fx-pulse-panel'),pulse.view,
          line=>command(line.split(' ').slice(1)),true,null,desk);
        mounted=true;
      });
    }
    const message=el('fx-note'), level=el('fx-level');
    const status=()=>layers.map((layer,index)=>{
      const settings=Object.entries(layer.rack).filter(([key,value])=>value!==controls[key][2])
        .map(([key,value])=>label(key)+' '+showValue(key,value)).join(', ');
      return (index+1)+'. '+layer.name+': '+(layer.bypass ? 'bypassed' : settings || 'dry');
    }).join(' · ')+(pulse?.snapshot().enabled?' · '+pulse.status():'')+' · microphone: '+(mic ? 'monitoring' : pending ? 'awaiting permission' : 'off')
      +(active()?.url ? ' · remote media uses the original audio' : '');
    const show=text=>{ if(message) message.textContent=text; return text; };
    const meterText=([index,input,output,voice,reduction,pulseReading])=>{
      if (pulseReading) return 'Pulse T'+pulseReading.time+' / V'+pulseReading.volume+
        (pulseReading.pending?' (next pair queued)':'')+' · '+input.toFixed(2)+' → '+output.toFixed(2)+
        ' · delay '+pulseReading.delay.toFixed(3)+' beats · volume '+Math.round(pulseReading.level*100)+'%';
      const peaks=(index+1)+': '+input.toFixed(2)+' → '+output.toFixed(2)
        +(reduction ? ' · gain reduction (low / mid / high) '+reduction.map(n=>n.toFixed(1)).join(' / ')+' dB' : '');
      if (!voice) return peaks;
      const [reading,correction]=voice;
      if (!reading) return peaks+' · waiting for a single voiced note';
      const [hz,note]=reading, key=choices.tune_key?.[((note%12)+12)%12] ?? note;
      const cents=Math.round(correction*100);
      return peaks+' · '+hz.toFixed(1)+' Hz → '+key+(Math.floor(note/12)-1)
        +' ('+(cents>0 ? '+' : '')+cents+' cents)';
    };
    const meterStatus=()=>{
      const values=[];
      if (meters.length) values.push('Output '+meters.map(meterText).join(' · '));
      if (mic?.meters?.length) values.push('Mic '+mic.meters.map(meterText).join(' · '));
      return values.join(' · ');
    };
    const showMeter=()=>{
      if (level) level.textContent=meterStatus() || 'No active local signal';
      if (editor?.open) desk.meter?.(meters.find(item=>item[0]===-1)?.[5]);
    };
    const refresh=()=>show(status());

    function stopMic() {
      ticket++; pending=false;
      if (mic) {
        window.MarianaInputActivity?.(mic.stream,false);
        mic.stream.getTracks().forEach(track=>track.stop());
        mic.context.close().catch(()=>{});
        mic=null;
        showMeter();
      }
    }
    async function startMic() {
      if (mic || pending) return;
      if (!navigator.mediaDevices?.getUserMedia) throw Error('Microphone access requires localhost or HTTPS and browser permission.');
      const Audio=window.AudioContext || window.webkitAudioContext;
      if (!Audio || !window.AudioWorkletNode) throw Error('This browser needs Web Audio worklet support for live effects.');
      const serial=++ticket;
      let stream,context;
      pending=true;
      try {
        context=new Audio(); await context.resume(); await context.audioWorklet.addModule(moduleURL);
        if (serial!==ticket) return;
        stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true}, video:false});
        if (serial!==ticket) return;
        const node=new AudioWorkletNode(context,'mariana-effects',{outputChannelCount:[2]});
        const source=context.createMediaStreamSource(stream), gain=context.createGain();
        gain.gain.value=.35;
        node.port.postMessage(forAudio(layers));
        source.connect(node); node.connect(gain); gain.connect(context.destination);
        mic={context,node,stream};
        window.MarianaInputActivity?.(stream,true);
        node.port.onmessage=({data})=>{
          if (mic?.node===node) { mic.meters=data.meters; showMeter(); }
        };
        node.onprocessorerror=()=>{stopMic();show('Microphone effect stopped.');};
        stream.getAudioTracks().forEach(track=>track.addEventListener('ended',()=>{if(mic?.stream===stream){stopMic();refresh();}}));
      } finally {
        if (serial===ticket) pending=false;
        if (!mic || mic.stream!==stream) {
          stream?.getTracks().forEach(track=>track.stop());
          await context?.close().catch(()=>{});
        }
      }
    }
    function apply(change,pulseChange,loaded=false,undo=false) {
      const result=changes.then(async ()=>{
        const next=change(layers);
        const update=pulseChange?.();
        if (typeof update==='string') return show(update);
        const plan=pulse?.plan(update);
        const wet=Boolean(plan) || next.some(audible);
        const rack=forAudio(next);
        if (plan) rack.pulse=plan;
        if ((wet || enabled) && !await window.MarianaSpeech.setRack(audio,rack,moduleURL,wet))
          throw Error('This browser could not start local-file effects. Audio is playing dry.');
        enabled=wet;
        const changeLayers=next!==layers;
        if(changeLayers){
          if(undo)history.pop();
          else{history.push(layers);if(history.length>16)history.shift();}
        }
        layers=next;
        if (update) {
          pulse.commit(update,loaded);
          if (editor?.open) desk.refresh?.();
        }
        meters=[];
        if (mic && changeLayers) {
          mic.meters=[];
          mic.node.port.postMessage(forAudio(layers));
        }
        if (changeLayers) drawLayers();
        showMeter();
        return update && !changeLayers ? show(pulse.status()+(active()?.url?' · Remote media plays dry.':'')) : refresh();
      });
      changes=result.catch(()=>{});
      return result;
    }

    function edit(previous, op, values) {
      const next=[...previous];
      const index=value=>{
        const number=Number(value);
        if (!/^\d+$/.test(value) || number<1 || number>next.length)
          throw Error('Choose layer 1–'+next.length+'.');
        return number-1;
      };
      if (['preset','add'].includes(op) && values.length===1) {
        if (!Object.hasOwn(presets,values[0])) throw Error('Unknown preset. Try fx presets.');
        const layer=layerFor(values[0]);
        if(op==='preset') return [layer];
        if (next.length>=maxLayers) throw Error('A rack supports up to '+maxLayers+' layers.');
        next.push(layer);
      } else if (op==='set' && [2,3].includes(values.length)) {
        const [param,value,target='1']=values, key=param.replaceAll('-','_'), position=index(target);
        next[position]={...next[position],rack:{...next[position].rack,[key]:readValue(key,value)}};
      } else if (op==='tune' && [2,3].includes(values.length)) {
        const [key,scale,target='1']=values, position=index(target);
        const rack=next[position].rack;
        next[position]={...next[position],rack:{...rack,tune:rack.tune || 100,
          tune_key:readValue('tune_key',key),tune_scale:readValue('tune_scale',scale)}};
      } else if(op==='duplicate'&&values.length===1){
        const pos=index(values[0]);
        if(next.length>=maxLayers)throw Error('This rack is full.');
        next.splice(pos+1,0,next[pos]);
      } else if(['replace','label'].includes(op)&&values.length===2){
        const pos=index(values[0]),name=values[1];
        if(!validName(name)||(op==='replace'&&!Object.hasOwn(presets,name)))throw Error('Invalid layer name or preset.');
        next[pos]={...next[pos],name,...(op==='replace'?{rack:{...presets[name]}}:{})};
      } else if (op==='bypass' && values.length===1) {
        const position=index(values[0]);
        next[position]={...next[position],bypass:!next[position].bypass};
      } else if (op==='remove' && values.length===1) {
        next.splice(index(values[0]),1);
      } else if (op==='move' && values.length===2) {
        const from=index(values[0]), to=index(values[1]);
        next.splice(to,0,next.splice(from,1)[0]);
      } else if (op==='off' && !values.length) return [layerFor('dry')];
      else throw Error('Use fx help.');
      return next.length ? next : [layerFor('dry')];
    }

    function readSaved(name,key=storageKey(name)) {
      const raw=localStorage.getItem(key);
      const value=JSON.parse(raw || 'null');
      const saved=value?.version===1 ? value.layers : [{name,rack:value,bypass:false}];
      if (!Array.isArray(saved) || !saved.length || saved.length>maxLayers ||
          !saved.every(layer=>layer && validName(layer.name) && validRack(layer.rack) && typeof layer.bypass==='boolean'))
        throw Error('Saved rack unavailable.');
      return {raw,value,saved};
    }
    function rackIndex(){
      const prefix=storageKey(''),saved=[],removed=new Set();
      try {
        for(let i=0;i<localStorage.length;i++){
          const key=localStorage.key(i);
          if(!key?.startsWith(prefix))continue;
          const name=key.slice(prefix.length);
          const deleted=/^deleted\.([a-z0-9][a-z0-9-]{0,39})\.\d+$/.exec(name);
          if(deleted){removed.add(deleted[1]);continue;}
          if(!validName(name))continue;
          try {
            const item=readSaved(name);
            saved.push({name,layers:item.saved.map(layer=>layer.name+(layer.bypass?' (off)':'')),pulse:!!item.value?.pulse});
          }catch{}
        }
      }catch{}
      return {saved:saved.sort((a,b)=>a.name.localeCompare(b.name)),removed:[...removed].sort()};
    }
    function drawRacks(){
      const box=el('fx-rack-library');
      if(!box || !globalThis.MarianaRackLibrary)return;
      box.replaceChildren();
      globalThis.MarianaRackLibrary(box,rackIndex(),libraryState,cmd=>run(cmd.split(' ').slice(1)));
    }
    function manage(op,rest){
      const [name,target]=rest;
      if(op==='racks'&&!rest.length){
        const index=rackIndex();
        return show(index.saved.map(r=>r.name+' · '+r.layers.join(' / ')).concat(index.removed.map(n=>'Deleted · '+n)).join('\n')||'No saved racks.');
      }
      if(!validName(name)||rest.length!==(['delete','rename','copy'].includes(op)?2:1))throw Error('Use fx help.');
      const key=storageKey(name);
      const write=(dest,raw)=>{
        if(localStorage.getItem(dest)!=null)throw Error('That rack name is in use.');
        localStorage.setItem(dest,raw);
      };
      if(['save','create','update'].includes(op)){
        const json=JSON.stringify({version:1,layers,pulse:pulse?.snapshot()});
        if(op==='create')write(key,json);
        else{
          if(op==='update')readSaved(name);
          localStorage.setItem(key,json);
        }
      }else if(op==='restore'){
        const prefix=storageKey('deleted.'+name+'.'), matches=[];
        for(let i=0;i<localStorage.length;i++){
          const from=localStorage.key(i);
          if(from?.startsWith(prefix)&&/^\d+$/.test(from.slice(prefix.length)))matches.push(from);
        }
        if(!matches.length)throw Error('No deleted rack with this name.');
        const from=matches.sort().at(-1);
        write(key,readSaved(name,from).raw);
        localStorage.removeItem(from);
      }else{
        const {raw,saved}=readSaved(name);
        if(op==='inspect')return show(saved.map((l,i)=>(i+1)+'. '+l.name+(l.bypass?' (off)':'')).join('\n'));
        if(op==='delete'&&target==='confirm')write(storageKey('deleted.'+name+'.'+Date.now()),raw);
        else if(['copy','rename'].includes(op)&&validName(target))write(storageKey(target),raw);
        else throw Error('Use fx delete NAME confirm or fx help.');
        if(op!=='copy')localStorage.removeItem(key);
      }
      drawRacks();
      return show(({save:'Saved',create:'Saved',update:'Updated',delete:'Moved to Deleted racks',restore:'Restored',
        copy:'Copied',rename:'Renamed'})[op]+' '+name+(['rename','copy'].includes(op)?' → '+target:''));
    }

    async function command(args) {
      const [op,...rest]=args;
      if (!op || ['status','meters'].includes(op)) {
        await changes;
        const readings=meterStatus();
        return refresh()+(readings ? ' · '+readings : '');
      }
      if (op==='pulse') {
        if (!pulse) throw Error('The Pulse catalogue is missing. Rebuild the web player.');
        if (rest.length===1 && ['open','close'].includes(rest[0])) {
          if (!editor) throw Error('Open Studio in Flow for the Pulse editor.');
          editor.open=rest[0]==='open';
          if (editor.open) editor.scrollIntoView?.({block:'nearest'});
          return 'Pulse editor '+(editor.open?'opened':'closed')+'.';
        }
        if (rest.length===1 && rest[0]==='meters') {
          await changes;
          const reading=meters.find(item=>item[0]===-1);
          return show(reading?meterText(reading):'No active Pulse signal.');
        }
        return apply(previous=>previous,()=>pulse.prepare(rest,audio.paused?null:audio.currentTime));
      }
      if (op==='help') return 'fx pulse help · fx presets [FILTER] · fx preset/add NAME · fx set CONTROL VALUE [LAYER] · fx tune KEY SCALE [LAYER] · fx controls · fx move FROM TO · fx bypass/remove LAYER · fx meters · fx duplicate LAYER · fx replace LAYER PRESET · fx label LAYER NAME · fx undo · fx racks · fx save/create/update/load/inspect/restore NAME · fx delete NAME confirm · fx copy/rename OLD NEW · fx mic on/off · fx off';
      if (op==='controls') return Object.entries(controls).map(([key,[lo,hi,value]])=>
        label(key)+': '+(choices[key]?.join(' / ') ?? (lo+'–'+hi+' '+(units[key] || '%')))
          +' (default '+showValue(key,value)+')').join(' · ');
      if (op==='presets') {
        const saved=[], prefix=storageKey(''), query=label(rest.join(' ').toLowerCase());
        try {
          for (let i=0;i<localStorage.length;i++) {
            const key=localStorage.key(i);
            if (key?.startsWith(prefix) && validName(key.slice(prefix.length))) saved.push(key.slice(prefix.length));
          }
        } catch {}
        return Object.entries({...groups,Saved:Object.fromEntries(saved.sort().map(name=>[name,null]))})
          .map(([group,entries])=>[group,Object.entries(entries).filter(([name,params])=>
            label([group,name,...Object.keys(params || {})].join(' ').toLowerCase()).includes(query)).map(([name])=>name)])
          .filter(([,names])=>names.length).map(([group,names])=>group+': '+names.join(', ')).join('\n') || 'No matching presets.';
      }
      if(op==='undo'&&!rest.length)return apply(()=>{
        if(!history.length)throw Error('No layer edit to undo.');
        return history.at(-1);
      },null,false,true);
      if (['off','preset','add','set','tune','bypass','remove','move','label','replace','duplicate'].includes(op))
        return apply(previous=>edit(previous,op,rest),op==='off' && pulse ? ()=>pulse.prepare(['off']) : null);
      if (op==='mic' && rest.join(' ')==='on') {await startMic(); return refresh();}
      if (op==='mic' && rest.join(' ')==='off') {stopMic(); return refresh();}
      if(['save','create','update','inspect','racks','restore','delete','copy','rename'].includes(op)){
        await changes;
        return manage(op,rest);
      }
      if(op==='load'&&rest.length===1&&validName(rest[0])){
        const {value,saved}=readSaved(rest[0]);
        // Legacy racks contain only layers. An explicit load clears Pulse enablement.
        const restored=pulse && value?.version===1 && Object.hasOwn(value,'pulse') ? pulse.restore(value.pulse) : null;
        return apply(()=>saved,pulse?()=>restored || pulse.prepare(['off']):null,true);
      }
      throw Error('Use fx help.');
    }

    const select=el('fx-preset'), list=el('fx-layers'), add=el('fx-add');
    const run=args=>command(args).catch(error=>show(error.message));
    function button(text,runAction,disabled=false,focusKey='') {
      const control=document.createElement('button');
      control.type='button'; control.textContent=text; control.onclick=runAction;
      control.disabled=disabled; control.dataset.fxFocus=focusKey;
      return control;
    }
    function drawLayers() {
      if(!list) return;
      const focusKey=document.activeElement?.dataset?.fxFocus;
      const expanded=new Set([...list.querySelectorAll('details[open]')].map(node=>node.dataset.layer));
      list.replaceChildren();
      add.disabled=layers.length>=maxLayers;
      if(el('fx-undo'))el('fx-undo').disabled=!history.length;
      layers.forEach((layer,index)=>{
        const number=index+1, row=document.createElement('li'), header=document.createElement('div');
        const title=document.createElement('strong');
        title.textContent=layer.name+(layer.bypass ? ' (bypassed)' : '');
        header.className='controls';
        const move=(text,to,disabled)=>button(text,()=>run(['move',String(number),String(to)]),disabled,number+text);
        header.append(title,button(layer.bypass ? 'Enable' : 'Bypass',()=>run(['bypass',String(number)]),false,number+'bypass'),
          move('Up',number-1,index===0),move('Down',number+1,index===layers.length-1),
          button('Replace layer',()=>run(['replace',String(number),select.value]),false,number+'replace'),
          button('Duplicate',()=>run(['duplicate',String(number)]),layers.length>=maxLayers,number+'duplicate'),
          button('Remove',()=>run(['remove',String(number)]),false,number+'remove'));
        const details=document.createElement('details'), summary=document.createElement('summary');
        details.dataset.layer=String(number); details.open=expanded.has(String(number));
        summary.textContent='Parameters'; details.append(summary);
        const fields=document.createElement('div');
        fields.className='fx-parameters';
        for (const [key,[lo,hi,defaultValue]] of Object.entries(controls)) {
          const field=document.createElement('label'), options=choices[key];
          const input=document.createElement(options ? 'select' : 'input');
          field.textContent=options ? label(key) : label(key)+' ('+(units[key] || '%')+')';
          if (options) options.forEach((option,i)=>input.add(new Option(option,String(i))));
          else { input.type='number'; input.min=lo; input.max=hi; input.step='any'; }
          input.value=layer.rack[key] ?? defaultValue;
          input.dataset.fxFocus=number+key;
          input.onchange=()=>run(['set',key,input.value,String(number)]);
          field.append(input); fields.append(field);
        }
        const name=document.createElement('input');
        name.type='text';name.maxLength=40;name.value=layer.name;
        name.setAttribute('aria-label','Layer '+number+' name');
        details.append(name,button('Rename layer',()=>run(['label',String(number),name.value.trim().toLowerCase().replace(/\s+/g,'-')])));
        details.append(fields); row.append(header,details); list.append(row);
      });
      if(focusKey) [...list.querySelectorAll('[data-fx-focus]')].find(node=>node.dataset.fxFocus===focusKey)?.focus();
    }
    if(select) {
      for(const [group,entries] of Object.entries(groups)) {
        const options=document.createElement('optgroup'); options.label=group;
        for (const name of Object.keys(entries)) options.append(new Option(name,name));
        select.append(options);
      }
      select.onchange=()=>{ if (!add) void run(['preset',select.value]); };
      if (add) {
        add.onclick=()=>void run(['add',select.value]);
        el('fx-replace').onclick=()=>void run(['preset',select.value]);
        const name=el('fx-rack-name');
        el('fx-save').onclick=()=>void run(['save',name.value.trim()]);
        el('fx-load').onclick=()=>void run(['load',name.value.trim()]);
        if(el('fx-undo'))el('fx-undo').onclick=()=>void run(['undo']);
        if(el('fx-rack-library')&&globalThis.MarianaRackLibrary){
          if(el('fx-basic-racks'))el('fx-basic-racks').hidden=true;
          drawRacks();
        }
        drawLayers();
      }
      el('fx-mic').onclick=()=>void run(['mic',mic || pending ? 'off':'on']);
    }
    audio.addEventListener('mariana-fx-meter',event=>{
      if (!enabled || audio.paused || audio.seeking) return;
      const reports=event.detail || [];
      meters=pulse?.snapshot().enabled ? reports : reports.filter(item=>item[0]!==-1);
      showMeter();
    });
    for(const event of ['pause','ended','loadstart','waiting','seeking']) audio.addEventListener(event,()=>{meters=[];showMeter();});
    window.addEventListener('pagehide',stopMic);
    audio.addEventListener('mariana-fx-bypass',()=>{
      enabled=false;
      if (pulse) {
        pulse.commit(pulse.prepare(['off']));
        desk.refresh?.();
      }
      meters=[]; showMeter(); show('Local effects stopped. The file continues playing dry.');
    });
    return {command};
  }
  window.MarianaEffects = Object.freeze({mount});
})();
