// All actions travel through Mariana's normal command review and playback checks.
(() => {
  'use strict'
  // One monochrome set for the watch panel, floating controls and rack editor.
  const marks = {
    previous:'M5 5v14M19 5 8 12l11 7Z',next:'M19 5v14M5 5l11 7-11 7Z',
    play:'M6 4l13 8-13 8Z',pause:'M6 4h4v16H6zM14 4h4v16h-4z',
    replay:'M3 11a9 9 0 1 1 2 7M3 5v6h6M10 9l5 3-5 3Z',
    back:'M4 10a8.5 8.5 0 1 0 2-4M4 3v7h6',ahead:'M20 10a8.5 8.5 0 1 1-2-4M20 3v7h-6',
    sound:'M3 9h4l5-4v14l-5-4H3ZM16 8q4 4 0 8m3-11q6 7 0 14',
    muted:'M3 9h4l5-4v14l-5-4H3ZM16 9l6 6m0-6-6 6',
    screen:'M3 9V4h6m6 0h6v5m0 6v5h-6m-6 0H3v-5',
    shrink:'M9 4v5H3m18 0h-6V4M3 15h6v5m6 0v-5h6',
    mini:'M4 3h16q2 0 2 2v4M2 6v12q0 2 2 2h5M7 7l5 5m-5 0h5V7M15 13h7v7h-7Z',
    restore:'M9 4H4v5m0-5 8 8M15 5h5v5m-9 6v4h10v-7h-6M3 14v6h4',
    pip:'M8 19H4a2 2 0 0 1-2-2V6q0-2 2-2h16q2 0 2 2v3M11 12h11v8H11Z',
    video:'M4 4h16q2 0 2 2v12q0 2-2 2H4q-2 0-2-2V6q0-2 2-2ZM10 8l6 4-6 4Z',
    close:'M6 6l12 12M6 18 18 6',
    heart:'M12 21 4 13C-2 6 7 0 12 7c5-7 14-1 8 6Z',
    lyrics:'M4 5h16M4 10h12M4 15h7m-7 5h6m10-10v8a3 2.5 0 1 1-2-2.4L20 16',
    similar:'M3 10v4m4-8v12m4-15v12m4-8v3m5-3v2M21 21l-3-3m1-3a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
    cc:'M4 4h16a2 2 0 0 1 2 2v12q0 2-2 2H4q-2 0-2-2V6q0-2 2-2ZM10 10a3 3 0 1 0 0 4m9-4a3 3 0 1 0 0 4',
    listen:'M3 13v-2a9 9 0 0 1 18 0v2M3 12h4v8H5q-2 0-2-2ZM21 12h-4v8h2q2 0 2-2Z',
    stop:'M5 5h14v14H5Z',reset:'M4 11a8.5 8.5 0 1 1 2 7M4 5v6h6',
    undo:'M10 4 3 11l7 7M4 11h9q8 0 8 9',
    add:'M12 4v16M4 12h16', earlier:'M14 6l-6 6 6 6M4 5v14',later:'M10 6l6 6-6 6m10-1V5',
    up:'M5 12l7-7 7 7M12 5v15',down:'M5 12l7 7 7-7M12 4v15',
    copy:'M8 8h13v13H8ZM4 16H3V3h13v1',
    delete:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
    edit:'M4 16 17 3l4 4L8 20l-5 1ZM14 6l4 4',
    swap:'M3 8h17l-4-4M21 16H4l4 4',
    save:'M4 3h12l5 5v13H3V3ZM8 3v6h8V3M7 21v-8h10v8',
    load:'M4 16v5h16v-5M12 3v13l-5-5m5 5 5-5',
    power:'M12 3v9M7 6a8 8 0 1 0 10 0',
    shuffle:'M3 6h3c5 0 7 12 12 12h3l-3-3m3 3-3 3M3 18h3q2 0 4-3m4-6q2-3 4-3h3l-3-3m3 3-3 3',
  }
  function glyph(button,key,label,caption=false) {
    if(!button || !marks[key])return
    const doc=button.ownerDocument, ns='http://www.w3.org/2000/svg'
    if(!doc?.createElementNS){button.textContent=label;return}
    if(button.dataset.mark===key && button.getAttribute('aria-label')===label &&
       button.firstElementChild?.localName==='svg')return
    const svg=doc.createElementNS(ns,'svg'), path=doc.createElementNS(ns,'path')
    for(const [k,v] of Object.entries({viewBox:'0 0 24 24',width:22,height:22,'aria-hidden':'true',focusable:'false',
        fill:['play','pause','previous','next','stop'].includes(key)?'currentColor':'none',
        stroke:'currentColor','stroke-width':1.85,'stroke-linecap':'round','stroke-linejoin':'round'}))svg.setAttribute(k,v)
    path.setAttribute('d',marks[key]);svg.append(path)
    if(key==='back'||key==='ahead'){
      const word=doc.createElementNS(ns,'text')
      for(const [k,v] of Object.entries({x:12,y:16,'text-anchor':'middle','font-size':9,'font-weight':700,
          'font-family':'system-ui',fill:'currentColor',stroke:'none'}))word.setAttribute(k,v)
      word.textContent='10';svg.append(word)
    }
    button.dataset.mark=key
    button.dataset.iconOnly=String(!caption)
    button.setAttribute('aria-label',label)
    button.title=label
    button.replaceChildren(svg)
    if(caption)button.append(doc.createTextNode(label))
  }
  globalThis.MarianaGlyph=glyph
  const editMarks=new Map(Object.entries({
    'Load rack':'load','Update rack':'save','Delete rack':'delete','Save as new':'add',
    'Rename':'edit','Make a copy':'copy','Restore':'undo','Undo edit':'undo','FX off':'power',
    'Bypass layer':'power','Enable layer':'power','Duplicate':'copy','Move up':'up','Move down':'down',
    'Remove':'delete','Add layer':'add','Replace layer':'swap','Replace rack':'swap','Apply name':'edit',
  }))
  function node(parent, tag, text, className) {
    const e = document.createElement(tag)
    if (text != null) e.textContent = text
    if (className) e.className = className
    parent.append(e)
    return e
  }
  function button(parent, label, fn, selected) {
    const b = node(parent,'button',label)
    b.type = 'button'
    if (selected != null) b.setAttribute('aria-pressed',String(selected))
    if(editMarks.has(label))glyph(b,editMarks.get(label),label,
      ['Add layer','Replace layer','Replace rack','Update rack','Load rack','Save as new','FX off','Apply name'].includes(label))
    b.onclick = fn
    return b
  }
  function select(parent, title, items, value, change) {
    const s = node(parent,'select')
    s.setAttribute('aria-label',title)
    for (const [key,label] of items) node(s,'option',label).value = String(key)
    s.value = String(value)
    s.onchange = () => change(s.value)
    return s
  }
  const row = parent => node(parent,'div',null,'msd-row')
  const id = value => /^[a-zA-Z0-9_-]{1,48}$/.test(value)
  const label = text => text.replaceAll('_',' ').replaceAll('-',' ')
  // Draw the same piecewise envelope as the native processor. Time is a delay in beats.
  function curve(parent, lane, points, title, compact=false, scale=1) {
    if (!points?.length) return
    const canvas=node(parent,'canvas',null,'msd-curve')
    canvas.width=compact?176:704;canvas.height=compact?38:152
    if(compact) canvas.setAttribute('aria-hidden','true')
    canvas.dataset.lane=lane
    canvas.setAttribute('role','img')
    const time=lane==='time'
    const maximum=time ? Math.max(scale,...points.map(p=>p[1])) : 1
    canvas.setAttribute('aria-label',title+' · '+(time?'Delay, 0 to '+maximum+' beats':'Volume, 0 to 100 percent'))
    const ctx=canvas.getContext?.('2d')
    if (!ctx) return
    if (compact) ctx.scale(.25,.25)
    const x=p=>4+696*p[0], y=p=>time ? 6+140*p[1]/maximum : 146-140*p[1]
    ctx.strokeStyle='#314350';ctx.lineWidth=1;ctx.beginPath()
    for(let i=1;i<16;i++) {ctx.moveTo(4+i*43.5,0);ctx.lineTo(4+i*43.5,152)}
    for(let i=1;i<4;i++) {ctx.moveTo(0,6+i*35);ctx.lineTo(704,6+i*35)}
    ctx.stroke();ctx.beginPath();ctx.moveTo(x(points[0]),y(points[0]))
    for(let i=1;i<points.length;i++){
      const p=points[i-1],q=points[i],dx=x(q)-x(p)
      if(p[2]==='smooth')ctx.bezierCurveTo(x(p)+dx/3,y(p),x(q)-dx/3,y(q),x(q),y(q))
      else if(p[2]==='in'||p[2]==='out')ctx.quadraticCurveTo(x(p)+dx/2,y(p[2]==='in'?p:q),x(q),y(q))
      else {
        if(p[2]==='hold')ctx.lineTo(x(q),y(p))
        ctx.lineTo(x(q),y(q))
      }
    }
    ctx.strokeStyle=time?'#86e6cd':'#ffc488';ctx.lineWidth=compact?6:3;ctx.stroke()
  }
  function rackLibrary(host, catalog, state, send, edit=true) {
    const valid=value=>/^[a-z0-9][a-z0-9-]{0,39}$/.test(value)
    const saved=(catalog.saved || []).filter(entry=>valid(entry.name))
    const removed=(catalog.removed || []).filter(valid)
    const details=node(host,'details',null,'msd-racks')
    details.open=!!state.open
    details.ontoggle=()=>{state.open=details.open}
    node(details,'summary','Saved racks · '+saved.length)
    const content=node(details,'div')
    const draw=()=>{
      content.replaceChildren()
      const review=node(content,'div',null,'msd-decision')
      review.setAttribute('role','status')
      const note=message=>{review.replaceChildren();node(review,'p',message)}
      const confirm=(message,title,command,next)=>{
        note(message)
        const bar=row(review)
        button(bar,title,()=>{review.replaceChildren();if(next!=null)state.selected=next;send(command)})
        button(bar,'Cancel',()=>review.replaceChildren())
      }
      const chosen=saved.find(entry=>entry.name===state.selected) || saved[0]
      if(chosen){
        state.selected=chosen.name
        const name=chosen.name
        select(row(content),'Saved rack',saved.map(entry=>[entry.name,entry.name]),name,value=>{
          state.selected=value;state.draft='';draw()
        })
        node(content,'p',chosen.layers.join(' → ')+(chosen.pulse?' · Pulse':''),'msd-chain')
        const actions=row(content)
        button(actions,'Load rack',()=>send('fx load '+name))
        if(edit) {
          button(actions,'Update rack',()=>confirm('Replace “'+name+'” with the active rack?','Confirm update','fx update '+name))
          button(actions,'Delete rack',()=>confirm('Move “'+name+'” to Deleted racks? Your active layers stay in place.',
            'Confirm delete','fx delete '+name+' confirm','')).className='msd-danger'
        }
      }else node(content,'p','No saved racks yet.')
      if(!edit){node(content,'small','Saving and organizing racks requires Organize permission.');return}
      const fields=row(content)
      const input=node(fields,'input')
      input.type='text';input.placeholder='New rack name';input.maxLength=40;input.value=state.draft||''
      input.autocomplete='off';input.setAttribute('aria-label','New rack name')
      input.oninput=()=>{state.draft=input.value;review.replaceChildren()}
      const write=operation=>{
        const name=input.value.trim().toLowerCase().replace(/\s+/g,'-')
        if(!valid(name))return note('Use 1–40 letters, digits or hyphens, starting with a letter or digit.')
        if(saved.some(s=>s.name===name))return note('Name in use. Select that rack and choose Update rack.')
        const command='fx '+operation+' '+(operation==='create'?'':chosen.name+' ')+name
        state.draft='';state.selected=name
        send(command)
      }
      button(fields,'Save as new',()=>write('create'))
      if(chosen){
        button(fields,'Rename',()=>write('rename'))
        button(fields,'Make a copy',()=>write('copy'))
      }
      if(removed.length){
        const bin=node(content,'details')
        node(bin,'summary','Deleted racks · '+removed.length)
        const actions=row(bin)
        const menu=select(actions,'Deleted rack',removed.map(name=>[name,name]),removed[0],()=>{})
        button(actions,'Restore',()=>{
          if(saved.some(s=>s.name===menu.value))return note('Rename the active saved copy first to free this name.')
          state.selected=menu.value
          send('fx restore '+menu.value)
        })
      }
    }
    draw()
  }
  globalThis.MarianaRackLibrary=rackLibrary
  globalThis.MarianaStudioDesk = function (host, read, send, paired, serviceRead=null, portable=null) {
    let active = 'fx', selected = 0, group, preset, scope = '', lane = 'time'
    let epoch = 0, timer, alive = true, pending = false
    const libraryState={}
    let padNumber = 1, presetFamily = 0, presetId = '', tableGroup = '', table = '', pitch = 220
    if (portable) {
      active='pulse'
      portable.refresh=()=>load(true)
    }
    const surface = node(host,'div',null,'msd')
    const top = row(surface)
    node(top,'strong','MARIANA  /  STUDIO','msd-brand')
    button(top,'Refresh',()=>load())
    const tabs = row(surface)
    const status = node(surface,'div','','msd-note')
    status.setAttribute('role','status')
    const panel = node(surface,'div',null,'msd-body')
    const panels = portable ? {pulse:'Pulse',presets:'Pad library'} : {fx:'Effects',pulse:'Pulse',presets:'Pad library',tables:'Wavetables',decks:'Mixxx',xp:'Listening XP'}
    if (paired && !portable && typeof serviceRead==='function') panels.services='Service inspector'
    if (!paired) panels.files='Plug-ins & render'
    if (!paired) panels.voice = 'Voice & sign-in'
    for (const [key,title] of Object.entries(panels)) {
      button(tabs,title,()=>{active=key;load()},active===key).dataset.page = key
    }
    async function run(command) {
      const accessTest=!paired && /^youtube auth test https:\/\/www\.youtube\.com\/watch\?v=[A-Za-z0-9_-]{11}$/.test(command)
      if (pending || !alive || !(accessTest || /^[a-zA-Z0-9_. #+-]{1,160}$/.test(command))) return
      pending = true
      status.textContent = 'Requesting ' + command
      const page = active
      try {
        const response=await send(command)
        if (alive && page === active) {
          if (portable) {
            status.textContent=response
            return
          }
          status.textContent = command + ' · Check the console for the result.'
          clearTimeout(timer)
          timer = setTimeout(()=>load(true),paired ? 1050 : 430)
        }
      } catch (error) {status.textContent=portable?error.message:'Command pending or unavailable. Check the console.'}
      finally {
        pending=false
        const next=midiQueue
        midiQueue=''
        if(next&&alive&&active==='pulse'&&midiInput&&!document.hidden&&!surface.closest?.('[hidden]'))void run(next)
      }
    }
    function action(parent,title,command) {
      return button(parent,title,()=>run(command))
    }
    function files() {
      if (paired) return
      const modes={plugin:'Render with a plug-in',tempo:'Change tempo',install:'Install a plug-in'}
      const form=node(panel,'section',null,'msd-files')
      const draw=mode=>{
        form.replaceChildren()
        const field=(title,hint)=>{
          const box=node(form,'label',title)
          const input=node(box,'input')
          input.type='text';input.placeholder=hint;input.maxLength=512
          input.autocomplete='off';input.spellcheck=false
          input.setAttribute('aria-label',title)
          input.oninput=()=>{review.replaceChildren()}
          return input
        }
        select(form,'Offline task',Object.entries(modes),mode,draw)
        const install=mode==='install',tempo=mode==='tempo'
        node(form,'p',install?'Use a trusted vendor ZIP and independently verified SHA-256. Installation adds the package to this profile.':
          tempo?'The native FFmpeg renderer preserves pitch. Choose a new WAV file.':
          'Only run trusted native code. Plug-ins run at default settings in a separate process and require Pedalboard.')
        const effect=tempo ? field('Tempo multiplier','0.5 to 2') : install ?
          field('Package name','e.g. hall-verb') : field('Plug-in name or path','Installed name, .vst3 or macOS .component')
        const source=install ? field('Vendor ZIP','Local ZIP path or public HTTPS URL') : field('Source audio','Path to an existing file')
        const target=install ? field('SHA-256','64 hexadecimal characters') : field('New WAV file','Full path including .wav')
        const controls=row(form)
        action(controls,'List installed','fx plugins')
        button(controls,'Review command',()=>{
          review.replaceChildren()
          const [key,src,dst]=[effect,source,target].map(input=>input.value.trim())
          const problem=text=>node(review,'p',text)
          const safe=text=>text && text.length<=512 && !/["\p{C}\p{Zl}\p{Zp}]|\\$|^[\\/]{2}/u.test(text)
          if(![key,src,dst].every(safe))return problem('Fill each field using one line, with no quotes, network shares or control characters.')
          const pkg=/^[a-z0-9][a-z0-9-]{0,39}$/.test(key)
          let command
          if (install) {
            if(!pkg)return problem('Use a lowercase name with letters, digits and hyphens, up to 40 characters.')
            if(!/^[a-f0-9]{64}$/i.test(dst))return problem('Check the 64-character SHA-256 digest.')
            if(src.includes('://')){
              try {
                const url=new URL(src)
                if(url.protocol!=='https:'||url.username||url.password||url.search||url.hash||/\s/.test(src))throw Error()
              } catch {return problem('Use a public HTTPS URL without login details, query or fragment. You can also use a local ZIP.')}
            } else if(!/\.zip$/i.test(src))return problem('Choose a ZIP archive.')
            command='fx plugin install '+key+' "'+src+'" '+dst
          } else {
            if(!/\.wav$/i.test(dst)||src===dst||src.includes('://')||dst.includes('://'))return problem('Choose a local input and a different WAV destination.')
            if(tempo && (!/^\d*\.?\d+$/.test(key)||Number(key)<.5||Number(key)>2))return problem('Choose a tempo from 0.5 to 2.')
            if(!tempo && (!pkg&&!/\.(vst3|component)$/i.test(key)||key==='install'||key.includes('://')))return problem('Choose an installed name or a local VST3 or AU path.')
            command='fx '+mode+' "'+key+'" "'+src+'" "'+dst+'"'
          }
          node(review,'code',command)
          node(review,'p','Confirm with an idle Mariana prompt. File paths appear in the host console.')
          const confirm=button(review,install?'Confirm install':'Confirm render',async()=>{
            if(paired||!alive||active!=='files'||pending||confirm.disabled)return
            pending=true;confirm.disabled=true
            try {
              await send(command)
              status.textContent='Request sent. Check the host console for completion.'
            } catch {status.textContent='Check the console before retrying.'}
            finally {pending=false}
          })
        })
        const review=node(form,'div',null,'msd-review')
        review.setAttribute('aria-live','polite')
      }
      draw('plugin')
    }
    let factoryMode=false
    let controlSearch='', section='quick', linked=false
    function processor(key) {
      if (/^(multiband$|band_|low_|mid_|high_)/.test(key)) return 'Multiband'
      if (/^(pitch|formant|deess|vocoder|robot|tune|retune|preserve)/.test(key)) return 'Voice'
      if (/^(chorus|delay|tremolo|room|reverb|convolve)/.test(key)) return 'Space & motion'
      if (/^(drive|bitcrush|tapestop|noise|wobble|loss)/.test(key)) return 'Color'
      return 'Stereo & output'
    }
    function response(parent,values) {
      const summary = node(parent,'div',null,'msd-transfer')
      const bands=['low','mid','high']
      const hz=[values.low_split,values.high_split]
      const ranges=['Below '+hz[0]+' Hz',hz.join(' – ')+' Hz','Above '+hz[1]+' Hz']
      for (const [i,band] of bands.entries()) {
        const card=node(summary,'div')
        const threshold=values[band+'_threshold'], trim=values[band+'_trim']
        const ratio=values[band+'_ratio'], knee=values.band_knee
        const title=node(card,'div',label(band),'msd-name')
        node(title,'output',ranges[i])
        const canvas=node(card,'canvas',null,'msd-curve')
        canvas.width=300;canvas.height=144
        canvas.setAttribute('role','img')
        canvas.setAttribute('aria-label',band+' transfer · '+threshold+' dB threshold · '+ratio+' to 1 · '+trim+' dB trim')
        const ctx=canvas.getContext?.('2d')
        if(!ctx)continue
        const x=db=>6+4*(db+60), y=db=>138-1.8*(db+60)
        ctx.strokeStyle='#344859';ctx.beginPath()
        for(let tick=-60;tick<=12;tick+=12) {
          ctx.moveTo(x(tick),6);ctx.lineTo(x(tick),138)
          ctx.moveTo(6,y(tick));ctx.lineTo(294,y(tick))
        }
        ctx.moveTo(6,y(-60));ctx.lineTo(294,y(12));ctx.stroke()
        ctx.beginPath();ctx.strokeStyle='#ffc488'
        ctx.moveTo(x(threshold),6);ctx.lineTo(x(threshold),138);ctx.stroke()
        ctx.beginPath();ctx.strokeStyle='#86e6cd';ctx.lineWidth=3
        for(let db=-60;db<=12;db+=.5){
          const level=db-threshold
          const over=Math.abs(level)<knee/2 ? (level+knee/2)**2/(2*knee) : Math.max(0,level)
          const gain=db+trim-(1-1/ratio)*over
          if(db===-60)ctx.moveTo(x(db),y(gain))
          else ctx.lineTo(x(db),y(gain))
        }
        ctx.stroke()
      }
    }
    function fx(data) {
      const presets=node(panel,'section',null,'msd-bank')
      const activeRack=node(panel,'section',null,'msd-stack')
      const limit=data.racks?.limit||4, full=data.layers.length>=limit
      const change=(command,target)=>{
        if(pending||!alive)return
        selected=target
        return run(command)
      }
      node(presets,'h3','Choose a sound','msd-heading')
      const bar = row(presets)
      group = data.groups[group] ? group : Object.keys(data.groups)[0]
      if (!data.groups[group].includes(preset)) preset = data.groups[group][0]
      select(bar,'Preset family',Object.keys(data.groups).map(k=>[k,k]),group,k=>{group=k;panel.replaceChildren();fx(data)})
      select(bar,'Effect preset',data.groups[group].map(n=>[n,label(n)]),preset,n=>{preset=n})
      const compose=row(presets)
      button(compose,'Add layer',()=>!full&&id(preset)&&change('fx add '+preset,data.layers.length)).disabled=full
      button(compose,'Replace layer',()=>id(preset)&&run('fx replace '+index+' '+preset))
      const replace=button(compose,'Replace rack',()=>{
        if(data.layers.length===1)return change('fx preset '+preset,0)
        confirm.replaceChildren()
        node(confirm,'span','Replace all '+data.layers.length+' layers?')
        button(confirm,'Replace all',()=>id(preset)&&change('fx preset '+preset,0))
        button(confirm,'Cancel',()=>confirm.replaceChildren())
      })
      replace.title='Use this preset alone'
      const confirm=row(presets)
      const heading=row(activeRack)
      node(heading,'strong','Active layers · '+data.layers.length+' / '+limit)
      button(heading,'Undo edit',()=>run('fx undo')).disabled=!data.racks?.undo
      action(heading,'FX off','fx off')
      const stack=row(activeRack)
      stack.className+=' msd-layers'
      selected=Math.max(0,Math.min(selected,data.layers.length-1))
      data.layers.forEach((l,i)=>button(stack,(i+1)+' · '+label(l.name)+(l.bypass?' · bypassed':''),()=>{
        selected=i;panel.replaceChildren();fx(data)
      },selected===i))
      const layer=data.layers[selected], index=selected+1
      const ops=row(activeRack)
      action(ops,layer.bypass?'Enable layer':'Bypass layer','fx bypass '+index)
      button(ops,'Duplicate',()=>!full&&change('fx duplicate '+index,index)).disabled=full
      if(selected>0)button(ops,'Move up',()=>change('fx move '+index+' '+(index-1),index-2))
      if(index<data.layers.length)button(ops,'Move down',()=>change('fx move '+index+' '+(index+1),index))
      button(ops,'Remove',()=>change('fx remove '+index,Math.min(index-1,data.layers.length-2))).className='msd-danger'
      const editName=node(activeRack,'details')
      node(editName,'summary','Rename layer')
      const labelBar=row(editName), field=node(labelBar,'input')
      field.type='text';field.value=layer.name;field.maxLength=40;field.setAttribute('aria-label','Layer name')
      button(labelBar,'Apply name',()=>{
        const name=field.value.trim().toLowerCase().replace(/\s+/g,'-')
        if(/^[a-z0-9][a-z0-9-]{0,39}$/.test(name))run('fx label '+index+' '+name)
        else status.textContent='Choose a layer name with letters, numbers or hyphens.'
      })
      rackLibrary(panel,data.racks||{},libraryState,run,data.canManageRacks!==false)
      const reading=data.meters?.[index]
      if (reading) {
        const meter=row(panel)
        node(meter,'span','Last output block')
        for(const key of ['input','output']){
          const value=node(meter,'meter')
          value.min=0;value.max=1;value.value=Math.min(1,reading[key])
          value.setAttribute('aria-label',key+' peak')
          node(meter,'output',key+' '+reading[key].toFixed(2))
        }
        button(meter,'Refresh meters',()=>load(true))
      }
      node(panel,'h3','Fine tuning','msd-heading')
      const filters=row(panel)
      const sections=[...new Set(Object.keys(data.controls).map(processor))]
      if (!sections.includes(section) && section!=='changed' && section!=='quick') section=''
      const picker=select(filters,'Processor',[['quick','Quick + edited'],['','All processors'],['changed','Edited values'],
        ...sections.map(name=>[name,name])],section,v=>{section=v;filter()})
      const search=node(filters,'input')
      search.type='text';search.placeholder='Find a control';search.value=controlSearch
      search.setAttribute('aria-label','Find a control')
      const count=node(filters,'output')
      const tuning=node(panel,'section')
      if(data.choices?.tune_key && data.choices.tune_scale){
        const bar=row(tuning)
        const inputs=['tune_key','tune_scale'].map(key=>select(bar,'Apply '+label(key),
          data.choices[key].map((name,i)=>[i,name]),layer.values[key]??0,()=>{}))
        button(bar,'Apply tuning',()=>{
          const [key,scale]=inputs.map(s=>Number(s.value))
          if(data.choices.tune_key[key] && data.choices.tune_scale[scale])run('fx tune '+key+' '+scale+' '+index)
        })
        node(tuning,'p','Apply the key and scale together. This enables tuning at full strength if currently off.')
      }
      const visual=node(panel,'section')
      if (data.controls.multiband) {
        const values=Object.fromEntries(Object.entries(data.controls).map(([key,spec])=>[key,layer.values[key]??spec[2]]))
        node(visual,'strong',values.multiband ? 'Multiband · '+values.multiband+'% wet' : 'Multiband · bypassed')
        node(visual,'p','Wet response from −60 to +12 dB. Amber marks the threshold. Set Multiband above zero to listen.')
        response(visual,values)
        if(reading?.reduction)node(visual,'p','Gain reduction · '+reading.reduction.map((n,i)=>
          ['Low','Mid','High'][i]+' '+n.toFixed(1)+' dB').join(' · '))
        const solo=row(visual)
        for(const [i,name] of data.choices.band_monitor.entries())
          button(solo,i?'Solo '+name:'Full spectrum',()=>run('fx set band-monitor '+i+' '+index),values.band_monitor===i)
      }
      const grid = node(panel,'div',null,'msd-grid')
      const filter=()=>{
        controlSearch=search.value
        const query=label(controlSearch.trim().toLowerCase())
        let visible=0
        for(const cell of grid.children){
          const match=section==='quick' ? query || cell.dataset.changed==='yes' || cell.dataset.quick==='yes'
            : section==='changed' ? cell.dataset.changed==='yes' : !section || cell.dataset.section===section
          cell.hidden=!match || !cell.dataset.key.includes(query)
          if(!cell.hidden)visible++
        }
        count.textContent=visible+' / '+grid.children.length+' controls'
        visual.hidden=section!=='Multiband'
        tuning.hidden=section!=='Voice'
      }
      search.oninput=filter
      button(filters,'Show all',()=>{search.value='';section=picker.value='';filter()})
      for (const [key,[min,max,initial]] of Object.entries(data.controls)) {
        if (!id(key)) continue
        const cell=node(grid,'div',null,'msd-cell')
        cell.dataset.key=label(key)
        cell.dataset.quick=['gain','width','bass','reverb','delay','chorus'].includes(key)?'yes':'no'
        const title=node(cell,'div',label(key),'msd-name')
        const value=Number(layer.values[key]??initial)
        cell.dataset.section=processor(key)
        cell.dataset.changed=value===initial?'no':'yes'
        const change=v=>{
          if(String(v).trim() && Number.isFinite(+v)&&+v>=min&&+v<=max)
            run('fx set '+key.replaceAll('_','-')+' '+Number(v)+' '+index)
          else status.textContent='Choose '+label(key)+' between '+min+' and '+max+'.'
        }
        if(data.choices[key]) {
          select(cell,label(key),data.choices[key].map((n,i)=>[i,n]),value,change)
        } else {
          const precise=node(title,'input')
          precise.type='number';precise.min=min;precise.max=max;precise.step='any';precise.value=value
          precise.setAttribute('aria-label',label(key)+' exact value')
          precise.onchange=()=>change(precise.value)
          node(title,'output',data.units[key]||'%')
          const slider=node(cell,'input')
          slider.type='range'; slider.min=String(min);slider.max=String(max)
          slider.step=String(key==='pan_rate' || max-min <= 10 ? .01 : max-min <= 48 ? .1 : 1);slider.value=String(value)
          slider.setAttribute('aria-label',label(key))
          slider.oninput=()=>{precise.value=slider.value}
          slider.onchange=()=>change(slider.value)
          slider.ondblclick=()=>change(initial)
        }
      }
      filter()
      const files=row(panel)
      action(files,'Meters','fx meters')
      if(!paired){
        action(files,'List plugins','fx plugins')
        action(files,'Start mic monitor','fx mic on')
        action(files,'Stop mic','fx mic off')
      }
    }
    function editCurve(block,data,l,choice) {
      const points=data.curves?.[l], stamp=data.padVersions?.[l]
      if (!points || !/^v-[a-f0-9]{16}$/.test(stamp)) return
      const time=l==='time', limit=time?8:100, scale=time?1:100
      const unit=time?'Delay in beats':'Volume percent'
      const box=node(block,'details',null,'msd-edit')
      node(box,'summary','Edit '+l+' curve · Pad '+(choice+1))
      const tools=row(box)
      const command=(op,params)=>'fx pulse '+op+' '+l+' '+(choice+1)+' '+stamp+' '+params
      const draft=node(box,'div'), graph=node(box,'div'), hint=node(box,'div',null,'msd-note')
      hint.setAttribute('role','status')
      let staged=''
      const foot=row(box)
      const apply=button(foot,'Apply '+l+' edit',()=>{
        if (!staged || !alive || pending || active!=='pulse') return
        run(staged)
        apply.disabled=true
        hint.textContent=portable?'Applying the selected curve…':'Check the console for confirmation. Refresh before the next edit.'
      })
      const mode=select(tools,'Edit '+l+' mode',[
        ['point','Curve points'],['steps','Step pattern'],['transform','Transform']
      ],'point',draw)
      button(foot,'Discard draft',()=>{draw(mode.value);box.open=false})
      action(foot,'Undo bank edit','fx pulse undo-bank')
      const rounded=n=>Number(n.toFixed(5))
      function field(parent,title,value,max,update) {
        const cell=node(parent,'label',title)
        const input=node(cell,'input')
        input.setAttribute('aria-label',title)
        input.type='number';input.min='0';input.max=String(max);input.step='any'
        input.value=String(rounded(value));input.oninput=update
        return input
      }
      function value(input,max) {
        const n=Number(input.value)
        return input.value.trim() && Number.isFinite(n) && n>=0 && n<=max ? rounded(n) : NaN
      }
      function show(proposed,op,params,error='Check the position and value bounds.') {
        graph.replaceChildren();staged='';apply.disabled=true
        if (!proposed || proposed.length>129 || proposed.some(([x,y],i)=>
          !Number.isFinite(x) || !Number.isFinite(y) || y<0 || y*scale>limit ||
          (i>0 && x-proposed[i-1][0]<.0001)) ||
          proposed[0][0]!==0 || proposed.at(-1)[0]!==1) {
          hint.textContent=error
          return
        }
        if (proposed.length===points.length && proposed.every(([x,y,m],i)=>
          x===points[i][0] && y===points[i][1] && m===points[i][2])) {
          hint.textContent='No changes yet.'
          return
        }
        curve(graph,l,proposed,'Draft '+l+' envelope')
        staged=command(op,params)
        if (staged.length>160) {hint.textContent='Use fewer decimal places.';staged='';return}
        hint.textContent=portable?'Apply replaces this pad. Save the rack to keep the change.':
          'Preview only. Apply replaces this pad and saves the bank.'
        apply.disabled=false
      }
      function draw(kind) {
        draft.replaceChildren();graph.replaceChildren();apply.disabled=true;staged=''
        if (kind==='point') {
          node(draft,'p',unit+' · 0 to '+limit+'. Position is a percentage of the cycle.')
          const fields=node(draft,'div')
          const picker=select(fields,l+' point',[
            ...points.map(([x,y],i)=>[i+1,(i+1)+' · '+rounded(x*100)+'% → '+rounded(y*scale)]),
            ['add','Add a point']
          ],1,edit)
          const settings=node(fields,'div',null,'msd-edit-fields')
          function edit(key) {
            settings.replaceChildren()
            const i=Number(key)-1, add=key==='add'
            const [x,y,shape]=add?[.5,time?0:1,'line']:points[i]
            const position=field(settings,'Cycle position (%)',x*100,100,preview)
            position.disabled=!add && (i===0 || i===points.length-1)
            const level=field(settings,unit,y*scale,limit,preview)
            const shapePicker=select(settings,'Outgoing segment',[
              ['line','Linear'],['hold','Hold'],['smooth','Smooth'],['in','Ease in'],['out','Ease out']
            ],shape,preview)
            shapePicker.disabled=!add && i===points.length-1
            function preview() {
              const at=value(position,100), v=value(level,limit)
              const updated=points.slice()
              const item=[at/100,v/scale,shapePicker.value]
              if (add) {updated.push(item);updated.sort((a,b)=>a[0]-b[0])}
              else updated[i]=item
              show(updated,'point',[key,at,v,shapePicker.value].join(' '),'Keep points ordered, at least 0.01% apart, and within range.')
            }
            if (!add && i>0 && i<points.length-1)
              button(settings,'Preview removal',()=>show(points.filter((_,j)=>j!==i),'remove',key))
            if (add) preview()
            else {
              graph.replaceChildren();staged='';apply.disabled=true
              hint.textContent='Change a field to preview this point.'
            }
          }
          edit(picker.value)
        } else if (kind==='steps') {
          const bar=row(draft)
          const length=points.length-1
          const uniform=length>=2 && length<=16 &&
            points.slice(0,-1).every(([x,,mode],i)=>mode==='hold' && Math.abs(x-i/length)<1e-8)
          const count=select(bar,l+' steps',Array.from({length:15},(_,i)=>[i+2,(i+2)+' steps']),
            uniform?length:8,()=>resize(false))
          node(draft,'p',unit+' · 0 to '+limit+'. Each step holds for an equal share of the cycle.')
          const grid=node(draft,'div',null,'msd-steps')
          let cells=[]
          function preview() {
            const values=cells.map(cell=>value(cell,limit))
            const next=values.map((v,i)=>[i/values.length,v/scale,'hold'])
            next.push([1,values.at(-1)/scale,'hold'])
            show(next,'steps',values.join(' '))
          }
          function fill(alternate) {
            cells.forEach((cell,i)=>{cell.value=String(alternate && i%2 ? (time ? 0.5 : 0) : (time?0:100))})
            preview()
          }
          function resize(restore) {
            grid.replaceChildren()
            cells=Array.from({length:Number(count.value)},(_,i)=>
              field(grid,'Step '+(i+1),restore ? points[i][1]*scale : 0,limit,preview))
            if (!restore) fill(true)
            else {
              graph.replaceChildren();staged='';apply.disabled=true
              hint.textContent='Loaded this pad’s step values. Change a step to preview.'
            }
          }
          button(bar,'Alternate',()=>fill(true))
          button(bar,'Reset steps',()=>fill(false))
          resize(uniform)
        } else {
          const bar=row(draft)
          for(const [op,title] of [['invert','Invert'],['repeat','Double cycle'],['flatten','Neutral']]){
            button(bar,title,()=>{
              const top=time?Math.max(...points.map(p=>p[1])):1
              if(op==='repeat' && points.at(-2)[2]!=='hold' && points[0][1]!==points.at(-1)[1]){
                show(null,op,op,'Match the start and end values before doubling this curve.')
                return
              }
              const proposed=op==='invert'?points.map(([x,y,m])=>[x,top-y,m]):
                op==='repeat'?[...[0,1].flatMap(i=>points.slice(0,-1).map(([x,y,m])=>[(i+x)/2,y,m])),points.at(-1)]:
                [[0,time?0:1,'line'],[1,time?0:1,'line']]
              show(proposed,'transform',op,'Curve too dense. Simplify it before doubling.')
            })
          }
          hint.textContent='Select a transform to preview it.'
        }
      }
      draw('point')
    }
    // Input only. Device names and MIDI events stay in this browser.
    let midiAccess=null, midiInput=null, midiEpoch=0, midiOpen=false, midiBusy=false
    let midiChannel=0, midiBase=36, midiLane='pair', midiHold=false, midiLast='', midiOutput
    let midiQueue='', midiRest=null, midiCurrent=null
    const held=new Map()
    function midiNotice(text) {
      midiLast=text
      if(midiOutput)midiOutput.textContent=text
    }
    function midiStop() {
      midiEpoch++
      midiBusy=false
      if(midiInput)midiInput.removeEventListener('midimessage',midiNote)
      if(midiAccess)midiAccess.removeEventListener('statechange',midiState)
      midiAccess=midiInput=midiRest=null
      midiQueue=''
      held.clear()
      midiNotice('Disconnected')
    }
    function midiState() {
      if(!midiAccess)return
      if(midiInput && (midiInput.state==='disconnected'||!midiAccess.inputs.has(midiInput.id)))midiStop()
      if(active==='pulse' && alive)load(true)
    }
    function midiTrigger(pair) {
      if(!pair?.every(n=>Number.isInteger(n)&&n>=1&&n<=36))return
      midiCurrent=pair
      const command=midiLane==='pair'?'fx pulse pair '+pair.join(' '):
        'fx pulse '+midiLane+' '+pair[midiLane==='time'?0:1]
      midiNotice(command)
      // Coalesce fast bursts. Retain the final note-off even during a slow send.
      if(pending)midiQueue=command
      else void run(command)
    }
    function midiNote(event) {
      if(!alive||active!=='pulse'||!midiInput||event.currentTarget!==midiInput||
          document.hidden||surface.closest?.('[hidden]')||event.data?.length!==3)return
      const [op,note,velocity]=event.data, kind=op&240, ch=1+(op&15), key=ch*128+note
      const n=note-midiBase+1
      if((kind!==144&&kind!==128)||(midiChannel&&midiChannel!==ch)||n<1||n>36||!midiCurrent)return
      if(kind===144 && velocity>0) {
        if(midiHold){
          if(!held.size)midiRest=midiCurrent
          held.delete(key)
          held.set(key,n)
        }
        midiTrigger([n,n])
      } else if(midiHold && held.delete(key)){
        const last=Array.from(held.values()).at(-1)
        midiTrigger(last?[last,last]:midiRest)
        if(!held.size)midiRest=null
      }
    }
    function midiPanel(data) {
      if(!globalThis.navigator?.requestMIDIAccess || !data.pads.time || !data.pads.volume)return
      if(!held.size&&!midiQueue&&!pending)midiCurrent=[data.knobs.timeSlot+1,data.knobs.volumeSlot+1]
      const box=node(panel,'details',null,'msd-edit')
      box.open=midiOpen
      box.ontoggle=()=>{midiOpen=box.open}
      node(box,'summary',midiInput?'MIDI pads · connected':'MIDI pads')
      node(box,'p','Input only. Select one device. Hold returns to the previous pad on release. Leaving Pulse disconnects the input and keeps the last sound.')
      const bar=row(box)
      const connect=button(bar,midiAccess?'Disconnect MIDI':'Connect MIDI',async()=>{
        if(!alive||active!=='pulse'||midiBusy)return
        if(midiAccess){midiStop();return load(true)}
        const stamp=++midiEpoch
        midiBusy=connect.disabled=true
        try {
          const access=await globalThis.navigator.requestMIDIAccess({sysex:false})
          if(!alive||stamp!==midiEpoch||active!=='pulse')return
          midiAccess=access
          access.addEventListener('statechange',midiState)
          midiNotice('Select an input')
        } catch {
          if(stamp===midiEpoch)midiNotice('MIDI unavailable. Check browser permissions.')
        } finally {
          if(stamp===midiEpoch){midiBusy=false;load(true)}
        }
      })
      connect.disabled=midiBusy
      midiOutput=node(box,'output',midiLast)
      midiOutput.setAttribute('aria-live','polite')
      if(!midiAccess)return
      const devices=Array.from(midiAccess.inputs.values()).filter(port=>port.state!=='disconnected')
      const reset=()=>{held.clear();midiQueue='';midiRest=null}
      select(bar,'MIDI input',[['',devices.length?'Choose input':'Waiting for input'],...devices.map((port,i)=>[port.id,port.name||'Input '+(i+1)])],
        midiInput?.id||'',id=>{
          if(!alive||active!=='pulse'||!midiAccess)return
          reset()
          midiInput?.removeEventListener('midimessage',midiNote)
          midiInput=devices.find(port=>port.id===id)||null
          midiInput?.addEventListener('midimessage',midiNote)
          midiNotice(midiInput?'Listening for notes':'Select an input')
          load(true)
        })
      select(bar,'MIDI channel',Array.from({length:17},(_,i)=>[i,i?'Channel '+i:'Any channel']),midiChannel,x=>{reset();midiChannel=Number(x)})
      select(bar,'First MIDI note',Array.from({length:93},(_,i)=>[i,'Notes '+i+'–'+(i+35)]),midiBase,x=>{reset();midiBase=Number(x)})
      select(bar,'MIDI lane',[['pair','Both lanes'],['time','Time only'],['volume','Volume only']],midiLane,x=>{reset();midiLane=x})
      select(bar,'MIDI trigger',[['latch','Latch'],['hold','Hold']],midiHold?'hold':'latch',x=>{reset();midiHold=x==='hold'})
    }
    function pulse(data) {
      const bar=row(panel)
      const matches=data.matches||{time:[],volume:[]}
      const activeBanks=scope ? matches[scope] : matches.time.filter(n=>matches.volume.includes(n))
      const current=activeBanks.length===1 ? activeBanks[0] : ''
      const choose=number=>{
        if (Number.isInteger(number) && number>=1 && number<=data.banks.length)
          run(('fx pulse bank '+number+' '+scope).trim())
      }
      select(bar,'Lane scope',[['','Both lanes'],['time','Time only'],['volume','Volume only']],scope,v=>{
        scope=v;panel.replaceChildren();pulse(data)
      })
      const previous=button(bar,'‹',()=>choose((Number(chooser.value||1)+data.banks.length-2)%data.banks.length+1))
      previous.setAttribute('aria-label','Previous bank')
      const chooser=select(bar,'Pulse bank',[['',activeBanks.length?'Shared layout':'Custom or mixed'],...data.banks.map((n,i)=>[i+1,(i+1)+' · '+n])],current,()=>{})
      const following=button(bar,'›',()=>choose(Number(chooser.value)%data.banks.length+1))
      following.setAttribute('aria-label','Next bank')
      button(bar,'Preview bank',()=>{
        const n=Number(chooser.value)
        if(!Number.isInteger(n)||n<1||n>data.banks.length)return
        lane=scope||'time';presetFamily=n-1;presetId='';factoryMode=true
        active='presets';load()
      })
      button(bar,'Load bank',()=>choose(Number(chooser.value)))
      action(bar,'Undo switch','fx pulse undo-bank')
      action(bar,data.enabled?'Bypass':'Enable','fx pulse '+(data.enabled?'off':'on'))
      if(!paired)action(bar,'Envelope editor','fx pulse open')
      const blend=node(panel,'details',null,'msd-edit')
      node(blend,'summary','Combine banks')
      const sources=row(blend)
      const options=data.banks.map((name,i)=>[i+1,(i+1)+' · '+name])
      const source=(lane,title)=>{
        const label=node(sources,'label',title+' ')
        return select(label,title+' source bank',options,matches[lane][0]||1,previewBlend)
      }
      const time=source('time','Time'),volume=source('volume','Volume')
      const draft=node(blend,'p')
      draft.setAttribute('role','status')
      function previewBlend(){
        const name=control=>options.find(([n])=>String(n)===control.value)?.[1]
        const a=name(time), b=name(volume)
        draft.textContent=a&&b?'Preview · Time '+a+' / Volume '+b:'Choose two factory banks.'
      }
      button(sources,'Swap source banks',()=>{
        const previous=time.value
        time.value=volume.value
        volume.value=previous
        previewBlend()
      })
      previewBlend()
      button(sources,'Apply both banks',()=>{
        const numbers=[Number(time.value),Number(volume.value)]
        if(numbers.every(n=>Number.isInteger(n)&&n>=1&&n<=options.length))
          run('fx pulse combine '+numbers.join(' '))
      })
      const tools=row(panel)
      const toggle=button(tools,'Link pad numbers',()=>{
        linked=!linked;toggle.setAttribute('aria-pressed',String(linked))
      },linked)
      toggle.title='Trigger matching Time and Volume pads with one click'
      for(const [op,caption] of [['randomize','Randomize'],['hybridize','Hybridize']]){
        const command=('fx pulse '+op+' '+scope).trim()
        const title=op==='randomize'?'Replace all pads':'Replace even-numbered pads'
        const lanes=scope ? scope+' lane' : 'both lanes'
        const b=button(tools,caption,()=>{
          if(globalThis.confirm(title+' in '+lanes+'? Undo switch restores the previous pads.'))run(command)
        })
        b.title=title+' in '+lanes
      }
      action(tools,'Pulse meters','fx pulse meters')
      if(data.pads.time && data.pads.volume){
        const arrange=node(panel,'details',null,'msd-edit')
        node(arrange,'summary','Copy or swap pads')
        const controls=row(arrange)
        const side=select(controls,'Edit lanes',[['time','Time'],['volume','Volume'],['both','Both lanes']],'both',redraw)
        const picksRow=row(arrange)
        node(arrange,'p','The selected pad numbers stay in place. Undo switch restores both lanes.')
        function redraw(){
          picksRow.replaceChildren()
          const lane=side.value
          if(!['time','volume','both'].includes(lane))return
          const choices=Array.from({length:36},(_,i)=>[i+1,(i+1)+' · '+(lane==='both'?
            data.pads.time[i]+' / '+data.pads.volume[i]:data.pads[lane][i])])
          const first=data.knobs[lane==='volume'?'volumeSlot':'timeSlot']+1
          const from=select(picksRow,'Source pad',choices,first,()=>{})
          const to=select(picksRow,'Destination pad',choices,first%36+1,()=>{})
          for(const op of ['copy','swap'])button(picksRow,op==='copy'?'Copy pad':'Swap pads',()=>{
            const x=Number(from.value),y=Number(to.value)
            if(x!==y && [x,y].every(v=>Number.isInteger(v)&&v>=1&&v<=36))
              run('fx pulse '+op+' '+lane+' '+x+' '+y)
          })
        }
        redraw()
        const pairs=node(panel,'details',null,'msd-edit')
        node(pairs,'summary','Trigger different pads together')
        const fields=row(pairs)
        const picks=['time','volume'].map(l=>select(fields,'Pair '+l+' pad',
          data.pads[l].map((name,i)=>[i+1,label(l)+' '+(i+1)+' · '+name]),data.knobs[l+'Slot']+1,()=>{}))
        button(fields,'Trigger pair',()=>{
          const pad=picks.map(s=>Number(s.value))
          if(pad.every(n=>Number.isInteger(n)&&n>=1&&n<=36))run('fx pulse pair '+pad.join(' '))
        })
      }
      midiPanel(data)
      const summary=node(panel,'div',null,'msd-banks')
      for(const l of ['time','volume']){
        const match=matches[l].map(n=>data.banks[n-1]).join(' / ')||'Custom'
        const tile=node(summary,'div')
        tile.dataset.lane=l
        node(tile,'span',l==='time'?'Time bank':'Volume bank')
        node(tile,'strong',match)
      }
      const filter=row(panel)
      const search=node(filter,'input')
      search.placeholder='Find a loaded pad';search.type='text'
      search.setAttribute('aria-label',search.placeholder)
      const found=node(filter,'output')
      const loaded=[]
      search.oninput=()=>{
        const term=label(search.value.trim().toLowerCase())
        let count=0
        for(const [pad,key] of loaded){
          const match=key.includes(term)
          pad.dataset.dim=match?'no':'yes'
          if(match)count++
        }
        found.textContent=term ? count+' matching pads' : ''
      }
      const transport=row(panel)
      select(transport,'Pattern length',[1,2,4,8].map(n=>[n,n+' beats']),data.knobs.beats,n=>run('fx pulse beats '+n))
      select(transport,'Trigger sync',['now','beat','bar'].map(n=>[n,'Sync · '+n]),data.knobs.sync,n=>run('fx pulse sync '+n))
      action(transport,'Align','fx pulse align')
      // Keep tapping local. One explicit command changes tempo on the engine.
      const taps=[]
      const tap=button(transport,'Tap tempo',()=>{
        const now=performance.now(), delta=now-taps.at(-1)
        if (delta>1500 || delta<250) taps.length=0
        taps.push(now)
        if (taps.length>9) taps.shift()
        const count=taps.length
        useTempo.disabled=count<2
        const bpm=count<2 ? 0 : Math.round(60000*(count-1)/(now-taps[0]))
        useTempo.textContent=bpm?'Set '+bpm+' BPM':'Tap again'
        useTempo.onclick=()=>{if (bpm>=40 && bpm<=240) run('fx pulse bpm '+bpm)}
      })
      tap.title='Tap two to nine beats, then apply the average tempo'
      const useTempo=button(transport,'Set tempo',()=>{})
      useTempo.disabled=true
      if (portable) {
        const live=node(panel,'div',null,'msd-pulse-live')
        const text=node(live,'span',data.enabled?'Waiting for local audio':'Pulse bypassed')
        const phase=node(live,'progress')
        phase.setAttribute('aria-label','Pulse cycle position')
        phase.max=1;phase.value=0
        portable.meter=reading=>{
          if (!alive || active!=='pulse' || !data.enabled) return
          phase.value=reading?.phase ?? 0
          text.textContent=reading?'Time '+reading.time+' · '+reading.delay.toFixed(2)+' beats   /   Volume '+
            reading.volume+' · '+Math.round(reading.level*100)+'%'+(reading.pending?' · Queued switch':''):'Waiting for local audio'
        }
      }
      const grid=node(panel,'div',null,'msd-grid')
      const k=data.knobs
      for(const [title,value,min,max,cmd] of [
        ['Tempo',k.bpm,40,240,'bpm'],['Time mix',100*k.timeMix,0,100,'mix time'],
        ['Volume mix',100*k.volumeMix,0,100,'mix volume'],['Attack',k.attack,0,500,'set attack'],
        ['Release',k.release,0,1000,'set release'],['Phase · beats',k.phase,-4,4,'set phase'],['Tension',k.tension*100,-100,100,'set tension']
      ]) {
        const cell=node(grid,'div',null,'msd-cell')
        const name=node(cell,'div',title,'msd-name')
        const phase=cmd==='set phase'
        const initial=phase ? Number(value.toFixed(4)) : Math.round(value)
        const valueText=node(name,'output',String(initial))
        const input=node(cell,'input')
        input.type='range';input.min=min;input.max=max;input.step=phase?'0.0625':'1';input.value=initial
        input.setAttribute('aria-label',title)
        input.oninput=()=>{valueText.textContent=input.value}
        input.onchange=()=>run('fx pulse '+cmd+' '+input.value)
      }
      const flags=row(panel)
      for (const [key,title] of [['declick','Declick'],['dc','DC filter'],['hq','High quality'],['compensate','Compensate']]){
        button(flags,title,()=>run('fx pulse set '+key+(k[key]?' off':' on')),Boolean(k[key]))
      }
      const lanes=node(panel,'div',null,'msd-lanes')
      for (const l of ['time','volume']) {
        if(!data.pads[l]) continue
        const block=node(lanes,'section')
        const choice=data.knobs[l+'Slot']
        const header=row(block)
        node(header,'strong',(l==='time'?'Time':'Volume')+' · '+(choice+1)+' · '+data.pads[l][choice])
        button(header,'Assign '+l+' pad',()=>{
          lane=l;padNumber=choice+1;presetFamily=0;presetId='';active='presets';load()
        })
        curve(block,l,data.curves?.[l],data.pads[l][choice])
        editCurve(block,data,l,choice)
        const pads=node(block,'div',null,'msd-pads')
        pads.dataset.lane=l
        data.pads[l].forEach((name,i)=>{
          const item=button(pads,String(i+1).padStart(2,'0')+'  '+name,()=>{
            run(linked?'fx pulse pair '+(i+1)+' '+(i+1):'fx pulse '+l+' '+(i+1))
          },i===choice)
          item.setAttribute('aria-label',l+' '+(i+1)+' '+name)
          if(name==='Slot '+(i+1)) item.dataset.empty='yes'
          loaded.push([item,label((l+' '+(i+1)+' '+name).toLowerCase())])
          curve(item,l,data.padCurves?.[l]?.[i],name,true)
        })
      }
    }
    const pinned={time:null,volume:null}
    function presets(data) {
      const bar=row(panel)
      const rerender=()=>{panel.replaceChildren();presets(data)}
      select(bar,'Target lane',[['time','Time'],['volume','Volume']],lane,v=>{
        lane=v;presetFamily=0;presetId='';rerender()
      })
      select(bar,'Target pad',Array.from({length:36},(_,i)=>[i+1,'Pad '+(i+1)]),padNumber,n=>{padNumber=Number(n)})
      let groups=data[lane]
      if(data.factory){
        const {names,layouts}=data.factory
        select(bar,'Browse by',[['families','Preset families'],['banks','Factory banks']],factoryMode?'banks':'families',v=>{
          factoryMode=v==='banks';presetFamily=0;presetId='';rerender()
        })
        if(factoryMode){
          const pool=groups.flatMap(g=>g.slots)
          groups=names.map((name,i)=>{
            const start=(i-layouts.length)*36
            const slots=layouts[i]?.[lane]||pool.slice(start,start+36)
            return {name:(i+1)+' · '+name,slots:slots.map((slot,j)=>({
              id:'bank-'+(i+1)+'-pad-'+(j+1),name:(j+1)+' · '+slot.name,points:slot.points
            }))}
          })
        }
      }
      if(!groups[presetFamily])presetFamily=0
      function browse(index){
        if(!Number.isInteger(index)||!groups[index])return
        // Audition the same position across banks, even after a global search.
        const current=groups.find(g=>g.slots.some(s=>s.id===presetId))
        const position=current?.slots.findIndex(s=>s.id===presetId)??0
        presetFamily=index
        presetId=groups[index].slots[position]?.id||''
        rerender()
      }
      const family=factoryMode?'bank':'family'
      function step(delta){
        const current=groups.findIndex(g=>g.slots.some(s=>s.id===presetId))
        browse(((current<0?presetFamily:current)+delta+groups.length)%groups.length)
      }
      button(bar,'Previous '+family,()=>step(-1))
      select(bar,factoryMode?'Factory bank':'Pulse family',groups.map((g,i)=>[i,g.name]),presetFamily,n=>browse(Number(n)))
      button(bar,'Next '+family,()=>step(1))
      node(bar,'span',(presetFamily+1)+' of '+groups.length).setAttribute('aria-live','polite')
      const slots=groups[presetFamily].slots
      if(!slots.some(s=>s.id===presetId))presetId=slots[0].id
      const search=node(bar,'input')
      search.type='text';search.value='';search.placeholder=factoryMode?'Search all banks':'Search all families'
      search.setAttribute('aria-label',search.placeholder)
      const preview=node(panel,'div',null,'msd-preview')
      const grid=node(panel,'div',null,'msd-pads')
      grid.dataset.lane=lane
      const show=item=>{
        presetId=item?.id||''
        preview.replaceChildren()
        if(!item){node(preview,'p','No matching curves in this lane.');return}
        node(preview,'strong',item.name)
        const reference=pinned[lane]
        const both=reference && reference.id!==item.id && reference.points?.length && item.points?.length
        const scale=both ? Math.max(1,...reference.points.map(p=>p[1]),...item.points.map(p=>p[1])) : 1
        curve(preview,lane,item.points,item.name,false,scale)
        const compare=row(preview)
        button(compare,reference?'Replace reference':'Pin reference',()=>{
          const from=groups.find(group=>group.slots.some(slot=>slot.id===item.id))
          const title=from && !item.name.startsWith(from.name+' / ')?from.name+' / '+item.name:item.name
          pinned[lane]={id:item.id,name:title,points:item.points}
          show(item)
        })
        if(reference){
          node(compare,'span','Reference · '+reference.name)
          button(compare,'Clear reference',()=>{pinned[lane]=null;show(item)})
          if(both){
            curve(preview,lane,reference.points,'Reference · '+reference.name,false,scale)
            const same=JSON.stringify(reference.points)===JSON.stringify(item.points)
            node(preview,'p',same?'Identical curve points':item.points.length+' points selected · '+
              reference.points.length+' points pinned · Same scale')
          }
        }
        for(const pad of grid.children)pad.setAttribute('aria-pressed',String(pad.dataset.id===presetId))
      }
      const draw=()=>{
        const query=label(search.value.toLowerCase().trim())
        const list=query ? groups.flatMap(g=>g.slots.filter(item=>
          label((g.name+' '+item.name+' '+item.id).toLowerCase()).includes(query))
          .map(item=>factoryMode ? {...item,name:g.name+' / '+item.name} : item)) : slots
        grid.replaceChildren()
        for(const item of list){
          const pad=button(grid,item.name,()=>show(item),false)
          pad.dataset.id=item.id
          if(list.length<=36)curve(pad,lane,item.points,item.name,true)
        }
        show(list.find(i=>i.id===presetId)||list[0])
      }
      search.oninput=draw
      draw()
      node(panel,'p','Replacing a pad selects its curve. Save the rack first to keep your previous edits.')
      const foot=row(panel)
      button(foot,'Replace pad',()=>{
        if (id(presetId) && Number.isInteger(padNumber) && padNumber>=1 && padNumber<=36)
          run('fx pulse assign '+lane+' '+padNumber+' '+presetId)
      })
      button(foot,'Back to Pulse',()=>{active='pulse';load()})
    }
    function tables(data) {
      const bar=row(panel)
      const keys=Object.keys(data.families)
      if (!keys.includes(tableGroup)) tableGroup=keys[0]
      select(bar,'Instrument family',keys.map(g=>[g,label(g)]),tableGroup,v=>{
        tableGroup=v;panel.replaceChildren();tables(data)
      })
      const choices=data.families[tableGroup]
      if(!choices.includes(table)) table=choices[0]
      const pitchText=node(bar,'output',pitch+' Hz')
      const tuning=node(bar,'input')
      tuning.type='range';tuning.min='20';tuning.max='4000';tuning.value=String(pitch)
      tuning.setAttribute('aria-label','Preview frequency')
      tuning.oninput=()=>{pitch=Number(tuning.value);pitchText.textContent=pitch+' Hz'}
      node(panel,'p',data.frames+' frames · '+data.frameSize+' samples per frame · '+data.partials+' harmonics')
      const grid=node(panel,'div',null,'msd-pads')
      for (const name of choices)button(grid,label(name),()=>{table=name;panel.replaceChildren();tables(data)},name===table)
      node(panel,'p','A two-second preview replaces current playback on the host.')
      button(panel,'Play on host',()=>{
        if(id(table)&&Number.isInteger(pitch)&&pitch>=20&&pitch<=4000)run('soundbank play '+table+' '+pitch)
      })
    }
    function deckMixer(mixer, decks) {
      const master=node(panel,'section',null,'msd-deck')
      master.setAttribute('aria-label','Mixxx master and effects')
      node(master,'strong','Master')
      if(Number.isFinite(mixer.main_meter) && mixer.main_meter>=0 && mixer.main_meter<=1){
        const peak=node(master,'meter')
        peak.min=0;peak.max=1;peak.high=.9;peak.optimum=.65;peak.value=mixer.main_meter
        peak.setAttribute('aria-label','Last master level')
        node(master,'span',Math.round(peak.value*100)+'%')
      }
      if(mixer.main_clipping===true)node(master,'strong','Clipping').setAttribute('role','alert')
      if(['starting','stopped','active'].includes(mixer.recording))node(master,'span','Recording · '+mixer.recording)
      function dial(parent,title,value,max,cmd){
        if(!Number.isFinite(value)||value<0||value>max)return
        const field=node(parent,'label',title+' ')
        const display=node(field,'output')
        const slider=node(field,'input')
        const percent=max===100
        slider.type='range';slider.min='0';slider.max=String(max);slider.step=percent?'1':'0.01'
        slider.value=value.toFixed(percent?0:2)
        slider.setAttribute('aria-label',title)
        slider.oninput=()=>{display.textContent=slider.value+(percent?'%':'×')}
        slider.oninput()
        slider.onchange=()=>{
          const chosen=Number(slider.value)
          if(Number.isFinite(chosen)&&chosen>=0&&chosen<=max)run(cmd+' '+chosen)
        }
      }
      const controls=node(master,'div',null,'msd-deck-mix')
      for(const [key,title] of [['main_gain','Master gain'],['headphone_gain','Headphone gain']]){
        dial(controls,title,mixer[key],5,'dj mixxx mixer '+key.replace('_','-'))
      }
      for(const [key,title] of [['crossfader','Crossfader'],['headphone_mix','Headphone mix']]){
        const v=mixer[key]
        if(Number.isFinite(v))dial(controls,title,(v+1)*50,100,'dj mixxx mixer '+key.replace('_','-'))
      }
      if(!Array.isArray(mixer.effects))return
      const rack=node(panel,'div',null,'msd-grid')
      for(const unit of mixer.effects.slice(0,4)){
        const slot=unit.unit
        if(!Number.isInteger(slot)||slot<1||slot>4)continue
        const card=node(rack,'div',null,'msd-cell')
        node(card,'strong','FX '+slot)
        const fields=node(card,'div',null,'msd-deck-mix')
        if(Number.isFinite(unit.mix))dial(fields,'FX '+slot+' wet',unit.mix*100,100,'dj mixxx fx mix '+slot)
        const routes=row(card)
        for(const {deck} of decks){
          const enabled=unit.routes?.[deck]
          const letter='ABCD'[deck-1]
          if(typeof enabled!=='boolean'||!letter)continue
          const send='dj mixxx fx route '+slot+' '+letter+(enabled?' off':' on')
          button(routes,letter,()=>run(send),enabled).setAttribute('aria-label','Route deck '+letter+' to FX '+slot)
        }
      }
    }
    let deckDelay=2000, deckErrors=0
    function decks(data) {
      const bar=row(panel)
      const version=epoch
      const refresh=()=>{if(alive && active==='decks' && version===epoch)return load(true)}
      const cadence=node(panel,'p')
      function explainCadence(){
        cadence.textContent=deckDelay?'Deck status refreshes every '+deckDelay/1000+' s while visible.':
          'Automatic updates paused. Select '+(paired?'Job status':'Read deck status')+' to check progress.'
      }
      explainCadence()
      select(bar,'Mixxx status updates',[[2000,'Every 2 s'],[5000,'Every 5 s'],[10000,'Every 10 s'],[0,'Manual only']],deckDelay,value=>{
        if(!alive || version!==epoch || !['0','2000','5000','10000'].includes(value))return
        deckDelay=Number(value)
        clearTimeout(timer)
        explainCadence()
        if(deckDelay)refresh()
      })
      const live=['control','feedback'].includes(data.phase)
      node(bar,'strong',(live?'Bridge · ':'Setup · ')+data.setup)
      if(data.setup==='failed')node(panel,'p','The last Mixxx operation failed. Check dj mixxx jobs on the host before trying again.')
      if(data.setup==='cancelled')node(panel,'p','Setup stopped. Check the installed components before restarting.')
      if(paired)button(bar,'Job status',refresh)
      else {
        button(bar,'Read deck status',refresh)
        action(bar,'Job status','dj mixxx jobs')
      }
      if(!paired && ['running','waiting'].includes(data.setup) && !data.stopping && !live){
        action(bar,'Cancel setup','dj mixxx cancel')
      }
      if (data.setup==='waiting') {
        if(Number.isSafeInteger(data.seconds)&&data.seconds>=0)
          node(panel,'p','Waiting for host approval · '+data.seconds+' s elapsed').setAttribute('role','status')
        node(panel,'p','The host must review a setup question. At the host terminal use dj mixxx continue or dj mixxx cancel.')
        return
      }
      if (data.setup==='running') {
        const phases={discovery:'Looking for standalone Mixxx',install:'Installing standalone Mixxx',
          connect:'Connecting to Mariana Decks',stage:'Preparing the Decks build',launch:'Starting Mixxx',
          midi:'Configuring the MIDI bridge',control:'Waiting for the bridge reply',feedback:'Reading MIDI feedback'}
        const step=Object.hasOwn(phases,data.phase)?phases[data.phase]:'Setup is running on the host'
        const age=Number.isSafeInteger(data.seconds)&&data.seconds>=0?' · '+data.seconds+' s':''
        node(panel,'p',step+age).setAttribute('role','status')
        node(panel,'p',data.stopping?'Cancellation requested. Waiting for the current step to finish.':
          data.phase==='control'?'Check the result before retrying. No further deck edits are queued.':
          'Other Studio controls remain available.')
        return
      }
      if (data.probing) {
        node(panel,'p','Waiting for the local Decks bridge.')
        return
      }
      // Keep a submitted setup action latched until we have fresh bridge state.
      const setupButtons=[]
      const queueSetup=command=>{
        if(!alive||version!==epoch||pending||setupButtons.some(b=>b.disabled))return
        for(const b of setupButtons)b.disabled=true
        return run(command)
      }
      setupButtons.push(button(bar,'Connect',()=>queueSetup('dj mixxx setup')))
      if (!paired)setupButtons.push(button(bar,'External Mixxx',()=>queueSetup('dj mixxx external background')))
      if (!data.decks.length) {
        if (!paired) {
          action(bar,'Read MIDI','dj mixxx midi status')
          if(/^Win/i.test(globalThis.navigator?.userAgentData?.platform||globalThis.navigator?.platform||'')){
            action(bar,'Set up MIDI','dj mixxx midi setup background')
          }
        }
        if (data.midi) {
          node(panel,'p','Standalone Mixxx · MIDI feedback from '+data.midi.age+' s ago · Crossfader '+data.midi.crossfader+'%')
          data.midi.decks.forEach((d,index)=>{
            const card=node(panel,'div',null,'msd-deck')
            const letter='AB'[index]
            node(card,'strong',letter+'  /  '+(d.playing?'Playing':'Paused'))
            node(card,'span','Volume '+d.volume+'%')
            const meter=node(card,'meter')
            meter.max=100;meter.value=d.volume
            meter.setAttribute('aria-label','Last MIDI volume for deck '+letter)
          })
          node(panel,'p','Read-only snapshot. The host can refresh it with dj mixxx midi status.')
        } else node(panel,'p','Connect Mariana Decks or use dj mixxx midi status on the host to share standalone levels for 30 seconds.')
      }
      if(data.decks.length) {
        action(bar,'Left','dj mixxx crossfader 0')
        action(bar,'Center','dj mixxx crossfader 50')
        action(bar,'Right','dj mixxx crossfader 100')
        if(data.mixer)deckMixer(data.mixer,data.decks)
      }
      for(const d of data.decks){
        const card=node(panel,'div',null,'msd-deck')
        const letter='ABCD'[d.deck-1]
        node(card,'strong',letter+'  /  '+(d.playing?'Playing':d.track_loaded?'Paused':'Empty'))
        node(card,'span',d.bpm?d.bpm.toFixed(1)+' BPM':'— BPM')
        const gain=node(card,'input');gain.type='range';gain.min='0';gain.max='100'
        gain.setAttribute('aria-label','Set volume for deck '+letter)
        gain.disabled=!Number.isFinite(d.volume)
        if(!gain.disabled)gain.value=String(Math.round(d.volume*100))
        gain.onchange=()=>run('dj mixxx volume '+letter+' '+gain.value)
        const meter=node(card,'progress');meter.max=1;meter.value=d.playposition||0
        meter.setAttribute('aria-label','Deck '+letter+' position')
        for (const op of ['play','pause','cue'])action(card,op,'dj mixxx '+op+' '+letter)
        if(d.track_loaded) {
          const command='dj mixxx deck '+letter+' '
          action(card,'Sync',command+'sync')
          for(const slot of d.cueSlots||[]){
            if(!Number.isInteger(slot)||slot<1||slot>8)continue
            action(card,'Cue '+slot,command+'hotcue goto '+slot).setAttribute('aria-label','Go to hotcue '+slot+' on deck '+letter)
          }
          for(const beats of [1,4,8]) action(card,beats===1?'1 beat':beats+' beats',command+'loop '+beats)
          action(card,'Loop off',command+'loop off').disabled=!d.loop_enabled
          if(Number.isFinite(d.duration)&&d.duration>0&&Number.isFinite(d.playposition)){
            const seek=node(card,'input')
            seek.type='range';seek.min='0';seek.max=String(Math.floor(d.duration));seek.step='1'
            seek.value=String(Math.floor(d.duration*d.playposition))
            seek.setAttribute('aria-label','Seek deck '+letter+' in seconds')
            seek.onchange=()=>run(command+'seek '+seek.value)
          }
          const switches=[['mute','Mute'],['pfl','Headphones'],['keylock','Key lock'],['quantize','Quantize'],['slip','Slip']]
          for(const [key,title] of switches){
            if(typeof d[key]!=='boolean')continue
            const toggle=button(card,title,()=>run(command+key+(d[key]?' off':' on')),d[key])
            toggle.setAttribute('aria-label',title+' on deck '+letter)
          }
          const controls=[['gain','Gain',d.gain,0,4],['rate','Rate',d.rate,0.5,2],['pitch','Pitch',d.pitch,-3,3]]
          for(const [index,band] of ['low','mid','high'].entries()){
            controls.push(['eq '+band,'EQ '+band,d.eq?.[index],0,4])
          }
          let mixer
          for(const [key,title,value,min,max] of controls){
            if(!Number.isFinite(value)||value<min||value>max)continue
            mixer ||= node(card,'div',null,'msd-deck-mix')
            const field=node(mixer,'label',title+' ')
            const amount=node(field,'output',value.toFixed(2))
            const slider=node(field,'input')
            slider.type='range';slider.min=String(min);slider.max=String(max);slider.step='0.01'
            slider.value=value.toFixed(2)
            slider.setAttribute('aria-label',title+' for deck '+letter)
            slider.oninput=()=>{amount.textContent=Number(slider.value).toFixed(2)}
            slider.onchange=()=>{
              const target=Number(slider.value)
              if(Number.isFinite(target)&&target>=min&&target<=max)run(command+key+' '+target)
            }
          }
        }
      }
    }
    let windowKey = 'all', artistFilter = '', artistOrder = 'all'
    function xp(summaryData) {
      if (!summaryData.periods?.[windowKey]) windowKey='all'
      if (summaryData.periods) {
        select(row(panel),'Listening period',[['all','Lifetime'],['1d','Last 24 hours'],['7d','Last 7 days'],['30d','Last 30 days']],windowKey,key=>{
          windowKey=key
          panel.replaceChildren()
          xp(summaryData)
        })
      }
      const data=windowKey==='all'?summaryData:summaryData.periods[windowKey]
      if(windowKey!=='all')node(panel,'p','Includes complete listening time for plays started in this period.')

      const hours=s=>(s/3600).toFixed(2)+' h'
      node(panel,'h2',data.xp.toLocaleString()+' XP · '+hours(data.seconds))
      node(panel,'p','This profile earns 1 XP per complete minute. Every credited artist gets the same listening time.')
      const progress=node(panel,'progress')
      progress.max=60
      progress.value=data.seconds%60
      progress.setAttribute('aria-label','Seconds toward the next XP')
      node(panel,'p',String(60-progress.value)+' s until your next XP · Scores on this screen are local.')
      if(Number.isSafeInteger(data.plays) && data.plays>0 &&
          Number.isSafeInteger(data.identifiedPlays) && Number.isSafeInteger(data.identifiedSeconds)){
        const credit=node(panel,'div',null,'msd-stat')
        node(credit,'span','Plays with identified artists')
        node(credit,'strong',data.identifiedPlays+' of '+data.plays+' · '+hours(data.identifiedSeconds))
        if(data.identifiedSeconds>=0 && data.identifiedSeconds<=data.seconds &&
            data.identifiedPlays>=0 && data.identifiedPlays<=data.plays){
          const unmatched=data.plays-data.identifiedPlays
          const unmatchedTime=Number.isSafeInteger(data.unidentifiedSeconds) && data.unidentifiedSeconds>=0 &&
            data.unidentifiedSeconds<=data.seconds ? data.unidentifiedSeconds : data.seconds-data.identifiedSeconds
          const gap=node(panel,'div',null,'msd-stat')
          node(gap,'span','Plays without an identified artist')
          node(gap,'strong',unmatched+' of '+data.plays+' · '+hours(unmatchedTime))
          if(unmatched)node(panel,'p','This time counts toward your listener XP. Shared artist credit needs an artist ID.')
        }
        node(panel,'p','Each play counts once here, even on collaborations. Only identified artists qualify for shared artist XP.')
      }
      if(Number.isSafeInteger(data.collaborationPlays) && data.collaborationPlays>0 &&
          Number.isSafeInteger(data.collaborationSeconds) && data.collaborationSeconds>=0){
        const shared=node(panel,'div',null,'msd-stat')
        node(shared,'span','Collaborations with identified artists')
        node(shared,'strong',data.collaborationPlays+(data.collaborationPlays===1?' play · ':' plays · ')+hours(data.collaborationSeconds))
        node(panel,'p','Included once in your listening time. Each distinct artist receives the full duration.')
      }
      if(data.partial) node(panel,'p','Some playback counters were lost this session. Review listening history before syncing.')
      if (!paired) {
        node(panel,'p','In a standalone host terminal, use streams leaders for shared artist rankings or streams shared-xp for combined profile XP.')
        if(windowKey==='all' && data.plays>0 && !data.partial) {
          action(row(panel),'Preview play sync locally','streams preview-plays')
          node(panel,'p','The preview sends nothing. Sharing requires a separate confirmation in the host terminal.')
        }
      }
      if(Number.isSafeInteger(data.artistCount) && data.artistCount>data.artists.length &&
          Number.isSafeInteger(data.identifiedArtistCount) && data.identifiedArtistCount>=0 &&
          data.identifiedArtistCount<=data.artistCount){
        node(panel,'p','Showing the top '+data.artists.length+' of '+data.artistCount+' artists. '+
          data.identifiedArtistCount+' identified across all plays. Search applies to the displayed list.')
      }
      if (!data.artists.length)node(panel,'p','Play a track with artist metadata to see artist totals here.')
      if (!data.artists.length) return
      const controls=row(panel)
      const query=node(controls,'input')
      query.type='search';query.placeholder='Find an artist'
      query.setAttribute('aria-label','Find a local artist')
      query.value=artistFilter
      const mode=select(controls,'Artist scores',[
        ['all','Most played'],['plays','Most plays'],['average','Longest average play'],['together','Collaborations'],['name','Name A–Z'],['mbid','Identified only'],['local','Local only'],['near','Closest to next XP']
      ],artistOrder,render)
      const summary=node(panel,'p')
      summary.setAttribute('aria-live','polite')
      const list=node(panel,'div')
      function render(){
        artistFilter=query.value||''
        artistOrder=mode.value
        const text=artistFilter.trim().toLocaleLowerCase()
        const filtered=data.artists.filter(a=>(artistOrder!=='mbid'||a.identified) &&
          (artistOrder!=='local'||!a.identified) && (artistOrder!=='together'||a.collaborationPlays>0) &&
          a.name.toLocaleLowerCase().includes(text))
        const average=a=>Number.isSafeInteger(a.plays)&&a.plays>0? a.seconds/a.plays : -1
        if(mode.value==='average')filtered.sort((a,b)=>average(b)-average(a))
        if(mode.value==='plays')filtered.sort((a,b)=>(b.plays||0)-(a.plays||0))
        if(mode.value==='together')filtered.sort((a,b)=>(b.collaborationPlays||0)-(a.collaborationPlays||0))
        if(mode.value==='name')filtered.sort((a,b)=>a.name.localeCompare(b.name))
        if(mode.value==='near')filtered.sort((a,b)=>b.seconds%60-a.seconds%60)
        summary.textContent=filtered.length+' of '+data.artists.length+' top local artists'
        list.replaceChildren()
        for(const a of filtered){
          const line=node(list,'div',null,'msd-stat')
          node(line,'span',a.name+(a.identified?'':' · local'))
          node(line,'strong',hours(a.seconds)+' · '+a.xp+' XP · '+(60-a.seconds%60)+' s to next')
          if(Number.isSafeInteger(a.plays) && a.plays>0){
            const shared=Number.isSafeInteger(a.collaborationPlays)&&a.collaborationPlays>0?
              ' · '+a.collaborationPlays+' with other artists':''
            node(line,'small',a.plays+(a.plays===1?' play':' plays')+shared)
            if(mode.value==='average')node(line,'small',average(a).toFixed(1)+' s per play')
          }
        }
      }
      query.oninput=render
      render()
    }
    let testRecording = ''
    let phrase = 'play next song', phraseFilter = '', phraseGroup = 'all', temporaryVoice = false
    function voice(data) {
      const activeTake=data.recording?'Recording on host':'Microphone idle'
      const summary=node(panel,'div',null,'msd-stat')
      const busy=data.model==='running'
      const unavailable=busy || data.recording
      node(summary,'span',activeTake+' · Recognizer '+data.model)
      const left=Number.isInteger(data.reviewSeconds)?' · '+data.reviewSeconds+'s left':''
      node(summary,'strong',data.action?'Review · '+data.action+left:'No action waiting')
      summary.setAttribute('role','status')
      if(data.action?.startsWith('fx preset '))node(panel,'p','Confirming replaces the current effects rack.')
      if(data.action && data.timing)node(panel,'p',data.timing)
      node(panel,'h3','Voice control')
      node(panel,'p','Choose one local engine. Speak after the microphone starts. Capture ends after seven seconds or when you press Stop. By default, audio and captions stay in the host speech folder.')
      if(data.engines){
        const setup=node(panel,'details')
        node(setup,'summary','Local model configuration')
        for(const name of ['Vosk','Whisper','Canary']) {
          const item=node(setup,'div',null,'msd-stat')
          node(item,'strong',name)
          node(item,'span',data.engines[name]||'Check configuration on the host.')
        }
        node(setup,'p','These checks do not load model weights or test the microphone.')
        action(setup,'Check in console','speech models')
      }
      const privacy=node(panel,'label'), temporary=node(privacy,'input')
      temporary.type='checkbox';temporary.checked=temporaryVoice;temporary.disabled=unavailable
      temporary.setAttribute('aria-label','Temporary voice requests')
      temporary.onchange=()=>{temporaryVoice=temporary.checked}
      node(privacy,'span','Temporary voice requests · Vosk keeps audio in memory. Whisper and Canary use a temporary file. Keep my previous recording.')
      const listen=row(panel)
      for(const engine of ['Vosk','Whisper','Canary']) {
        button(listen,'Listen with '+engine,()=>run('speech listen '+engine.toLowerCase()+(temporaryVoice?' --temporary':''))).disabled=unavailable
      }
      action(listen,'Stop','speech stop').disabled=!data.recording
      if(data.model==='failed')node(panel,'p','Check Review for details. All three engines need local models.')
      const b=row(panel)
      action(b,'Review','speech review')
      const version=Number.isSafeInteger(data.previewId) && data.previewId>0
      action(b,'Confirm','speech confirm '+data.previewId).disabled=!data.action || !version || unavailable
      action(b,'Cancel','speech cancel')
      node(panel,'p','Confirm the displayed command within 30 seconds. Cancel discards the preview and stops a short voice take. A longer manual recording requires Stop.')
      const examples=row(panel), phrases=Object.entries(data.phrases||{})
      if(phrases.length) {
        const groups=[['all','All phrases'],['bank','Bank combinations'],['pulse','Other Pulse controls'],
          ['effects','Effect recipes'],['replace','Replace effects rack'],['xp','Listening XP'],['picture','Video and captions'],
          ['capture','Clips and mic ducking'],['other','Other commands']]
        select(examples,'Voice action group',groups,phraseGroup,value=>{
          if(groups.some(([key])=>key===value)){phraseGroup=value;options()}
        })
        const category=command=>command.startsWith('fx pulse combine ')?'bank':
          command.startsWith('fx pulse ')?'pulse':command.startsWith('fx add ')?'effects':
          command.startsWith('fx preset ')?'replace':command.startsWith('streams ')?'xp':
          /^(video|captions|avsync) /.test(command)?'picture':/^(clip|duck) /.test(command)?'capture':'other'
        const filter=node(examples,'input')
        filter.type='search';filter.placeholder='Search phrases or commands'
        filter.setAttribute('aria-label','Filter voice actions')
        filter.value=phraseFilter
        const picker=select(examples,'Example voice phrase',[],phrase,key=>show(key))
        const rehearse=button(examples,'Preview without mic',()=>{
          if(!unavailable && !rehearse.disabled && Object.hasOwn(data.phrases,phrase))run('speech preview '+phrase)
        })
        const count=node(examples,'span')
        const say=node(panel,'p')
        say.setAttribute('role','status')
        function show(key) {
          const valid=!!key && Object.hasOwn(data.phrases,key)
          rehearse.disabled=unavailable||!valid
          if(!valid){say.textContent='No matching voice action. Try another phrase.';return}
          phrase=key
          say.textContent='Say “Mariana, '+key+'” to preview '+data.phrases[key]+
            (category(data.phrases[key])==='replace'?' · Replaces the current effects rack on confirmation.':'')
        }
        function options(){
          phraseFilter=filter.value
          const term=phraseFilter.trim().toLowerCase()
          const matches=phrases.filter(([key,command])=>(phraseGroup==='all'||category(command)===phraseGroup) &&
            (key.includes(term)||command.includes(term)))
          count.textContent=matches.length+' of '+phrases.length+' voice actions'
          picker.replaceChildren()
          for(const [key] of matches)node(picker,'option',key).value=key
          picker.disabled=!matches.length
          picker.value=matches.some(([key])=>key===phrase)?phrase:(matches[0]?.[0]||'')
          show(picker.value)
        }
        filter.oninput=options
        options()
      }
      action(examples,'Phrases','speech actions')
      const manual=node(panel,'details')
      node(manual,'summary','Manual takes and recognition')
      node(manual,'p','Stop within 30 seconds for voice actions. Longer takes can still be exported.')
      const a=row(manual)
      action(a,'Start Vosk','speech start').disabled=unavailable
      action(a,'Record for Whisper or Canary','speech record').disabled=unavailable
      action(a,'Use Vosk result','speech suggest').disabled=unavailable || !data.canSuggest
      action(a,'Run Whisper','speech whisper').disabled=unavailable || !data.canTranscribe
      action(a,'Run Canary','speech canary').disabled=unavailable || !data.canTranscribe
      const versionAtRender=epoch
      node(panel,'h3','YouTube access')
      node(panel,'p',data.youtubeConfigured?'A browser profile is selected. Test access after closing the browser.':'Anonymous playback. You can test a recording before choosing a browser.')
      const c=row(panel)
      action(c,'Status','youtube auth status')
      button(c,'Forget browser',()=>{
        if(!alive||versionAtRender!==epoch||pending||!data.youtubeConfigured)return
        testRecording=''
        return run('youtube auth clear')
      }).disabled=!data.youtubeConfigured
      if(data.guidedSignin) {
        const consent=node(panel,'label')
        const allow=node(consent,'input')
        allow.type='checkbox'
        allow.setAttribute('aria-label','Allow use of selected browser')
        node(consent,'span','Open a visible browser and remember my chosen profile for YouTube requests. The extractor can read its cookies. Forget browser removes the preference.')
        const controls=row(panel)
        const choices=(data.guidedEdge===false?['Firefox']:['Firefox','Edge']).map(name=>{
          const choice=button(controls,name,()=>{
            if(!alive||versionAtRender!==epoch||pending||!allow.checked)return
            allow.checked=false
            toggle()
            run('youtube auth signin '+name.toLowerCase())
          })
          choice.disabled=true
          return choice
        })
        const toggle=()=>{for(const choice of choices)choice.disabled=!allow.checked}
        allow.onchange=toggle
      } else {
        node(panel,'p','For manual setup, sign in in your browser and select the profile with youtube auth set in the native terminal.')
      }
      const check=row(panel)
      const video=node(check,'input')
      video.type='text';video.autocomplete='off';video.maxLength=96
      video.placeholder='Video ID or HTTPS watch link'
      video.setAttribute('aria-label','YouTube recording to test')
      // Retain only a validated ID in this mounted desk for a user-initiated
      // retry after sign-in. Never store a pasted URL or retry automatically.
      video.value=testRecording
      const test=button(check,'Test access',()=>{
        if(!alive||pending||versionAtRender!==epoch)return
        const match=/^(?:https:\/\/(?:(?:www\.|music\.)?youtube\.com\/watch\?v=|youtu\.be\/))?([A-Za-z0-9_-]{11})$/.exec(video.value.trim())
        if(!match){note.textContent='Use an 11-character video ID or a clean YouTube watch link without extra parameters.';return}
        testRecording=match[1]
        note.textContent='Check the console for the access test result.'
        run('youtube auth test https://www.youtube.com/watch?v='+match[1])
      })
      test.disabled=!testRecording
      video.oninput=()=>{
        if(!alive||versionAtRender!==epoch)return
        testRecording=''
        test.disabled=!video.value.trim();note.textContent=''
      }
      button(check,'Clear recording',()=>{
        if(!alive||versionAtRender!==epoch)return
        video.value=''
        video.oninput()
      })
      const note=node(panel,'p',testRecording?'Select Test access again when ready. Clear recording to forget the ID.':
        'The test resolves one recording without starting playback.')
      note.setAttribute('role','status')
    }
    function browseFactory(parent,key,payload) {
      const pads=key==='pulse-pads'
      const entries=pads?payload.banks:payload.controls
      if(!Array.isArray(entries)||!entries.length)return
      const controls=row(parent)
      const bank=pads?select(controls,'Factory bank',entries.map(b=>[b.number,b.number+' · '+b.name]),
        entries[0].number,render):null
      const lane=pads?select(controls,'Factory lane',[['time','Time'],['volume','Volume']],'time',render):null
      const search=node(controls,'input')
      search.type='search'
      search.placeholder=pads?'Find a factory pad':'Find an effect control'
      search.setAttribute('aria-label',search.placeholder)
      search.oninput=render
      const count=node(parent,'p')
      count.setAttribute('role','status')
      const list=node(parent,'div',null,'msd-grid')
      function render(){
        const term=(search.value||'').trim().toLowerCase()
        const selected=pads?entries.find(b=>String(b.number)===bank.value):null
        const items=pads?(selected?.[lane.value]||[]).slice(0,36).map((name,i)=>[String(i+1),name]):
          entries.map(c=>[label(c.id),c.choices.length?
            c.choices.join(' / ')+' · Default '+c.choices[c.default]:
            c.minimum+'–'+c.maximum+' '+c.unit+' · Default '+c.default])
        list.replaceChildren()
        let shown=0
        for(const [name,value] of items){
          if(!(name+' '+value).toLowerCase().includes(term))continue
          const cell=node(list,'div',null,'msd-cell')
          node(cell,'div',name,'msd-name')
          node(cell,'strong',value)
          shown++
        }
        count.textContent=shown+' of '+items.length+(pads?' factory pads':' effect controls')
      }
      render()
    }
    function inspectCurves(parent,payload,key){
      const lane=key==='pulse-time-curves'?'time':'volume'
      if(payload.lane!==lane||!Array.isArray(payload.banks)||!payload.banks.length)return
      const controls=row(parent)
      const bank=select(node(controls,'label','Bank '),'Envelope bank',
        payload.banks.map(b=>[b.number,b.number+' · '+b.name]),payload.banks[0].number,render)
      const query=node(controls,'input')
      query.type='search';query.placeholder='Find a pad in this bank'
      query.setAttribute('aria-label',query.placeholder)
      query.oninput=render
      const info=node(parent,'p')
      info.setAttribute('role','status')
      const grid=node(parent,'div',null,'msd-pads')
      grid.dataset.lane=lane
      const detail=node(parent,'div')
      let selected=1
      function render(){
        const data=payload.banks.find(b=>String(b.number)===bank.value)
        const term=(query.value||'').trim().toLowerCase()
        const pads=(data?.pads||[]).slice(0,36).map((pad,i)=>({...pad,n:i+1}))
          .filter(p=>(p.n+' '+p.name).toLowerCase().includes(term))
        info.textContent=pads.length+' of 36 factory '+lane+' pads · Preview only'
        grid.replaceChildren()
        detail.replaceChildren()
        if(!pads.length)return
        const current=pads.find(p=>p.n===selected)||pads[0]
        const buttons=[]
        function inspect(p){
          selected=p.n
          for(const [n,b] of buttons)b.setAttribute('aria-pressed',String(n===selected))
          detail.replaceChildren()
          const title='Pad '+p.n+' · '+p.name
          node(detail,'strong',title)
          curve(detail,lane,p.points,title)
          const points=node(detail,'details')
          node(points,'summary',p.points.length+' curve points')
          const list=node(points,'ol')
          for(const [x,y,shape] of p.points){
            const value=lane==='time'?y+(y===1?' beat':' beats'):Number((100*y).toFixed(4))+'%'
            node(list,'li',Number((100*x).toFixed(4))+'% · '+value+' · '+shape)
          }
        }
        for(const p of pads){
          const b=button(grid,p.n+' · '+p.name,()=>inspect(p),p.n===current.n)
          b.setAttribute('aria-label','Inspect '+lane+' pad '+p.n)
          curve(b,lane,p.points,p.name,true)
          buttons.push([p.n,b])
        }
        inspect(current)
      }
      render()
    }
    function services(data) {
      if (!paired || !serviceRead || !Array.isArray(data.paths)) return
      const prefix='/api/studio/v1/'
      const ids=data.paths.filter(path=>typeof path==='string' && /^\/api\/studio\/v1\/[a-z][a-z-]{0,31}$/.test(path))
        .map(path=>path.slice(prefix.length))
      node(panel,'h3','Read a host service')
      node(panel,'p',ids.length+' approved services · Read only · '+data.requestsPerSecond+' requests per second')
      if (!ids.length) return
      const version=epoch, controls=row(panel)
      const initial=ids.includes('transport')?'transport':ids[0]
      let pendingRead=0
      const choices=select(controls,'Service endpoint',ids.map(key=>[key,label(key)]),initial,show)
      const endpoint=node(panel,'code','','msd-endpoint')
      const response=node(panel,'section',null,'msd-reply')
      response.setAttribute('aria-live','polite')
      function show(key) {
        pendingRead++
        submit.disabled=!ids.includes(key)
        response.replaceChildren()
        endpoint.textContent=ids.includes(key)?'POST '+prefix+key+'   {}':''
      }
      const submit=button(controls,'Read snapshot',async()=>{
        const key=choices.value
        if(!alive||epoch!==version||!ids.includes(key)||submit.disabled)return
        const request=++pendingRead
        submit.disabled=true
        response.replaceChildren()
        node(response,'p','Reading…')
        const current=()=>alive && epoch===version && request===pendingRead && key===choices.value
        try {
          const payload=await serviceRead(key)
          if(!current())return
          if(payload?.version!==1)throw Error('Unavailable')
          response.replaceChildren()
          const grid=node(response,'div',null,'msd-grid')
          for(const [field,value] of Object.entries(payload)) {
            if(field==='version') continue
            const cell=node(grid,'div',null,'msd-cell')
            node(cell,'div',label(field.replace(/([a-z])([A-Z])/g,'$1 $2')).toLowerCase(),'msd-name')
            const text=value==null?'Unavailable':Array.isArray(value)?value.length+' entries':
              typeof value==='object'?Object.keys(value).length+' fields':String(value)
            node(cell,'strong',text)
          }
          if(key==='clip-formats')node(response,'p','Clip formats · '+payload.formats.join(' · '))
          if(key==='discovery-options')node(response,'p','Release types · '+payload.releaseTypes.join(' · '))
          if(key==='listening-summary'){
            const duration=payload.seconds==null?'Unknown duration':Math.floor(payload.seconds/60)+' min'
            node(response,'p',duration+' · '+(payload.xp??'Unknown')+' XP'+(payload.partial===true?' · Partial history':''))
          }
          if(key==='listening-periods'){
            for(const window of payload.windows)node(response,'p',[
              window.days===1?'Last 24 hours':'Last '+window.days+' days',
              (window.xp??'Unknown')+' XP',(window.plays??'Unknown')+' plays',
              ...(window.partial===true?['Partial history']:[])
            ].join(' · '))
          }
          if(key==='mixxx-routing'){
            const flag=(name,value)=>name+' '+(value==null?'unknown':value?'on':'off')
            if(payload.probing)node(response,'p','Waiting for Mixxx')
            for(const deck of payload.decks)node(response,'p',[
              'Deck '+deck.deck,flag('Playback',deck.playing),flag('Cue',deck.headphones),flag('Mute',deck.muted)
            ].join(' · '))
          }
          if(key==='mixxx-controls'){
            node(response,'p','Deck actions · '+payload.taps.join(' · '))
            node(response,'p','Switches · '+payload.switches.join(' · '))
            for(const item of payload.ranges)node(response,'p',item.id+' · '+item.minimum+' to '+(item.maximum??'track end'))
          }
          if(key==='speech-engines'){
            node(response,'p','Supported on host · '+payload.engines.join(' · '))
            node(response,'p',payload.listenSeconds+' s capture · '+payload.confirmSeconds+' s confirmation')
          }
          if(key==='equalizer-bands')node(response,'p','EQ centers in Hz · '+payload.frequenciesHz.join(' · '))
          if(key==='replaygain')node(response,'p','ReplayGain modes · '+payload.modes.join(' · '))
          if(key==='pulse-time-curves'||key==='pulse-volume-curves')inspectCurves(response,payload,key)
          if(key==='pulse-pads'||key==='effect-controls')browseFactory(response,key,payload)
          if(key==='schema' && payload.responses){
            const routes=ids.filter(name=>Object.hasOwn(payload.responses,prefix+name))
            const details=document.createElement('section')
            function contract(name){
              details.replaceChildren()
              if(!routes.includes(name))return
              const spec=payload.responses[prefix+name]
              node(details,'code','POST '+prefix+name+'   {}','msd-endpoint')
              const fields=node(details,'div',null,'msd-grid')
              for(const [field,rule] of Object.entries(spec.properties||{})){
                const cell=node(fields,'div',null,'msd-cell')
                node(cell,'div',field,'msd-name')
                const type=rule.type==='array'?'array of '+(rule.items?.type||'values'):
                  Array.isArray(rule.type)?rule.type.join(' or '):rule.type
                const allowed=rule.enum?.map(value=>JSON.stringify(value)).join(' / ')
                node(cell,'strong',allowed||type||(Object.hasOwn(rule,'const')?'Fixed '+JSON.stringify(rule.const):'See JSON'))
              }
            }
            if(routes.length){
              select(node(response,'label','Inspect response schema '),'Inspect response schema',routes.map(n=>[n,label(n)]),routes[0],contract)
              response.append(details)
              contract(routes[0])
            }
          }
          if(key==='podcast-aliases' && Array.isArray(payload.aliases)){
            const input=node(response,'input')
            input.type='search'
            input.setAttribute('aria-label','Find a built-in podcast')
            const count=node(response,'p')
            const matches=node(response,'div',null,'msd-grid')
            input.oninput=()=>{
              const term=input.value.trim().toLowerCase().replaceAll(' ','_')
              const names=payload.aliases.filter(name=>name.toLowerCase().includes(term))
              count.textContent=names.length+' of '+payload.aliases.length+' built-in podcasts'
              matches.replaceChildren()
              for(const name of names)node(matches,'code',name,'msd-cell')
            }
            input.value=''
            input.oninput()
          }
          if(key==='effect-settings' && payload.recipes?.length){
            const recipes=payload.recipes
            const filter=node(response,'input')
            filter.type='search'
            filter.setAttribute('aria-label','Find a recipe or parameter')
            const menu=row(response)
            const comparison=node(response,'label','Compare against recipe ')
            const settings=node(response,'div',null,'msd-grid')
            function renderMenu(term){
              menu.replaceChildren()
              settings.replaceChildren()
              const choices=recipes.flatMap((r,i)=>{
                const title=r.group+' / '+r.name
                const text=title+' '+r.parameters.map(p=>label(p.id)).join(' ')
                return text.toLowerCase().includes(term)?[[i,title]]:[]
              })
              compare.disabled=!choices.length
              if(!choices.length){node(menu,'p','No matching recipes.');return}
              select(menu,'Recipe parameters',choices,choices[0][0],renderRecipe)
              renderRecipe(choices[0][0])
            }
            let activeRecipe=0
            const compare=select(comparison,'Compare against recipe',[
              ['','No comparison'],...recipes.map((recipe,i)=>[i,recipe.group+' / '+recipe.name])
            ],'',()=>renderRecipe(activeRecipe))
            function renderRecipe(index){
              settings.replaceChildren()
              activeRecipe=Number(index)
              const values=recipes[activeRecipe]?.parameters
              const reference=compare.value===''?null:recipes[Number(compare.value)]?.parameters
              if(values && reference){
                node(settings,'p','Reference → selected recipe')
                const a=new Map(values.map(p=>[p.id,p.value])), b=new Map(reference.map(p=>[p.id,p.value]))
                for(const key of new Set([...a.keys(),...b.keys()])){
                  if(a.get(key)===b.get(key))continue
                  const cell=node(settings,'div',null,'msd-cell')
                  node(cell,'div',label(key),'msd-name')
                  node(cell,'strong',String(b.get(key)??'Default')+' → '+String(a.get(key)??'Default'))
                }
                if(settings.children.length===1)node(settings,'p','No parameter differences.')
                return
              }
              if(!values?.length)node(settings,'p','This recipe uses the default controls.')
              else for(const parameter of values){
                const cell=node(settings,'div',null,'msd-cell')
                node(cell,'div',label(parameter.id),'msd-name')
                node(cell,'strong',String(parameter.value))
              }
            }
            filter.oninput=()=>renderMenu(filter.value.trim().toLowerCase().replaceAll('_',' '))
            renderMenu('')
          }
          const details=node(response,'details')
          node(details,'summary','JSON response')
          // Large factory envelopes are already graphed. Format JSON only on demand.
          let formatted=false
          details.ontoggle=()=>{
            if(!details.open || formatted || !current())return
            formatted=true
            node(details,'pre',JSON.stringify(payload,null,2))
          }
        }catch{
          if(current()){
            response.replaceChildren()
            node(response,'p','Service unavailable. Check host access, wait one second and refresh.')
          }
        }finally{if(current())submit.disabled=false}
      })
      show(initial)
    }
    async function load(quiet=false) {
      if(!alive)return
      if(active!=='pulse'&&(midiAccess||midiBusy))midiStop()
      if(active!=='decks'||!quiet)deckErrors=0
      clearTimeout(timer)
      const version=++epoch
      for(const b of tabs.children)b.setAttribute('aria-pressed',String(b.dataset.page===active))
      if(!quiet){panel.replaceChildren();status.textContent=portable?'Loading Pulse…':'Reading host state…'}
      try {
        const data=active==='services' ? await serviceRead('services') : active==='files'&&!paired ? {} : await read(active)
        if(version!==epoch||!alive)return
        const scroll=panel.scrollTop
        panel.replaceChildren()
        if(!quiet) status.textContent=portable?'Local file output · Enable Pulse to hear the selected pads':paired?'Paired session · Host approvals apply':'Host controls · Changes use the current player'
        ;({fx,pulse,presets,tables,decks,xp,voice,files,services})[active](data)
        if(quiet)panel.scrollTop=scroll
        if(active==='decks'){
          if(deckErrors)status.textContent='Mixxx status reconnected.'
          deckErrors=0
          // A slow reply is retained for only 2.5 s. Collect that pending read
          // before it expires, then resume the selected cadence. Never replay an action.
          if(deckDelay)watch(data.probing ? 1000 : deckDelay)
        }else if(active==='voice' && (data.model==='running'||data.action))watch(2000)
      }catch{
        if(!alive||version!==epoch)return
        if(active==='decks'){
          // A quiet read must not leave active controls bound to an obsolete deck.
          panel.replaceChildren()
          node(panel,'p','Deck controls paused until a fresh Mixxx status arrives.').setAttribute('role','status')
          button(row(panel),'Read deck status',()=>{if(alive && version===epoch)load()})
        }
        if(active==='decks'&&deckDelay&&deckErrors<3){
          const delay=Math.max(deckDelay,2000*2**deckErrors++)
          status.textContent='Mixxx status unavailable. Retrying in '+delay/1000+' s.'
          watch(delay)
        }else status.textContent=portable?'Pulse unavailable. Refresh and retry.':'Studio unavailable. Check host approval and refresh.'
      }
      function watch(delay) {
        const refresh=()=>{
          if(!alive||epoch!==version)return
          const focus=document.activeElement
          const editing=panel.contains?.(focus)&&(active!=='decks'||focus?.matches?.('input, select, textarea, [contenteditable]'))
          if(pending || document.hidden || surface.closest?.('[hidden]') || editing) {
            timer=setTimeout(refresh,delay)
            return
          }
          load(true)
        }
        timer=setTimeout(refresh,delay)
      }
    }
    load()
    const dispose=()=>{alive=false;midiStop();epoch++;clearTimeout(timer);surface.remove()}
    dispose.servicesChanged=()=>{if(alive && active==='services')load()}
    return dispose
  }
})()
