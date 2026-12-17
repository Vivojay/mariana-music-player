/* Accessible completion selector shared by the portable console and paired native session. */
(() => {
  'use strict';
  const limit=100;
  const privateInput=/(?:^|\s)(?:--?)?(?:password|passphrase|token|secret|api[_-]?key|key|pin|cookie[s]?|authorization|bearer|login|pair|invite|credential[s]?)(?:\s|[=:]|$)|:\/\/|[?&]\w+=/i;
  const usable=line=>typeof line==='string' && line.length<=4096 && line.trim() &&
    !/[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]/.test(line) && !privateInput.test(line);
  const literalForms=new Set((globalThis.MarianaPortableGrammar || []).flatMap(row=>[row.path,...(row.aliases || [])])
    .filter(name=>typeof name==='string' && !/[<>]/.test(name)).map(name=>name.toLowerCase()));
  // Only fixed command forms and bounded numeric arguments survive a reload.
  function safe(line, searches=false) {
    if (!usable(line) || line.length>512 || /^recall(?: |$)/i.test(line)) return false;
    if (literalForms.has(line.toLowerCase())) return true;
    if (/^(?:help|h|\?|p|play|pause|stop|restart|\.\.|\.?next|\.?prev|now\*?|progress|mute|unmute|m|queue|all|ls|clear|console|flow|shuffle|loop|random|rand|history|recent|recents|chapters|lyrics|lyr|volume|speed|favorites|favourites|library|playlists|full|open|status|repeat|sleep)$/i.test(line)) return true;
    if (/^(?:play|queue (?:add|jump|move|remove)|seek|skip|volume|vol|speed|chapter|sleep|rate|history|ls) [+-]?\d{1,8}(?:\.\d{1,3}|(?::\d{2}){1,2})?[smhx%]?(?: \d{1,8})?(?: --(?:audio|video|auto))?$/i.test(line)) return true;
    if (/^(?:play current(?: --(?:audio|video|auto))?|(?:lyrics|lyr|karaoke|queue|sleep|video|dj|tone|theme|speed|tools|loop|shuffle|accounts|library|station|fx|eq|speech|captions|clip|chapters|media|autoplay) (?:help|list|status|on|off|open|close|demo|setup|hide|refresh|show|current|clear|stop|start|next|prev))$/i.test(line)) return true;
    return searches && line.length<=256 && /^(?:f|find|rfind|lfind|\/ys|artist search|lyrics search) [\p{L}\p{M}\p{N} '’",()-]+$/iu.test(line);
  }
  function mount({input,list,status,suggest,historyButton,historyKey}) {
    list.classList.add('command-suggestions'); list.setAttribute('role','listbox');
    input.setAttribute('role','combobox'); input.setAttribute('aria-autocomplete','list');
    input.setAttribute('aria-controls',list.id); input.setAttribute('aria-expanded','false');
    let rows=[], selected=-1, generation=0, wanted=false, cycling=null, composing=false, focused=false;
    let entries=[], offset=0, draft=null, historySearch=false, snapshot=[];
    let saved=[], mode='on', persistent=Boolean(historyKey), revision=0;
    function resetCursor() { offset=0; draft=null; snapshot=[]; }
    const recent=()=>[...new Set([...entries].reverse().concat([...saved].reverse()))].slice(0,limit).reverse();
    function load() {
      if (!historyKey) return;
      try {
        const raw=localStorage.getItem(historyKey);
        if (raw && raw.length>100000) throw Error();
        const data=JSON.parse(raw || '{}');
        if (!data || typeof data!=='object' || Array.isArray(data)) throw Error();
        if (data.mode!==undefined && !['on','off','searches'].includes(data.mode)) throw Error();
        mode=data.mode || 'on';
        if (data.revision!==undefined && !Number.isSafeInteger(data.revision)) throw Error();
        if ((data.revision || 0)!==revision) {
          revision=data.revision || 0; entries=[]; resetCursor(); dismiss();
        }
        saved=mode!=='off' && Array.isArray(data.lines) ?
          data.lines.slice(-limit).filter(line=>safe(line,mode==='searches')) : [];
        persistent=true;
      } catch { persistent=false; saved=[]; }
    }
    function write() {
      if (!historyKey) return;
      try {
        localStorage.setItem(historyKey,JSON.stringify({mode,lines:saved,revision}));
        persistent=true;
      } catch { persistent=false; }
    }
    function manage(action) {
      load();
      if (['clear','off','on','searches'].includes(action)) {
        if (action!=='clear') mode=action;
        if (action==='clear' || action==='off') {
          forget(); revision=Math.max(Date.now(),revision+1);
        } else saved=saved.filter(line=>safe(line,mode==='searches'));
        write();
      } else if (action!=='status') return 'Use recall status, on, searches, off or clear.';
      if (!persistent) return 'Browser storage unavailable. Using session recall. Changes could not be saved.';
      if (action==='clear') return 'Command history cleared.';
      if (mode==='off') return 'Command history is session only. Use recall on to save commands.';
      return 'Remembering commands'+(mode==='searches'?' and music searches':'')+' in this browser ('+saved.length+'/'+limit+'). Use recall clear or recall off.';
    }
    function remember(line) {
      resetCursor(); dismiss();
      if (!usable(line) || /^recall(?: |$)/i.test(line)) return;
      load();
      entries=entries.filter(item=>item!==line);
      entries.push(line);
      if (entries.length>limit) entries.shift();
      if (historyKey && persistent && mode!=='off' && safe(line,mode==='searches')) {
        saved=saved.filter(item=>item!==line).concat(line).slice(-limit);
        write();
      }
    }
    function restore(lines) {
      // A paired tab receives only its dedicated approved history from Mariana.
      if (!historyKey && Array.isArray(lines)) saved=lines.slice(-limit).filter(usable);
    }
    function forget() { saved=[]; entries=[]; resetCursor(); dismiss(); }
    function recall(delta) {
      if (offset && input.value!==snapshot[snapshot.length-offset]) resetCursor();
      if (!offset) {
        if (delta<0) return false;
        load(); snapshot=recent();
        if (!snapshot.length) return false;
        draft={value:input.value,start:input.selectionStart,end:input.selectionEnd};
      }
      offset=Math.max(0,Math.min(snapshot.length,offset+delta));
      dismiss();
      input.value=offset ? snapshot[snapshot.length-offset] : draft.value;
      const end=input.value.length;
      input.setSelectionRange?.(offset ? end : draft.start ?? end,offset ? end : draft.end ?? end);
      if (!offset) resetCursor();
      return true;
    }
    load();
    if (historyKey) globalThis.addEventListener?.('storage',event=>{
      if (event.key===historyKey || event.key===null) load();
    });
    function historyMatches() {
      generation++;
      const words=input.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
      const matches=recent().reverse().filter(line=>words.every(w=>line.toLowerCase().includes(w)))
        .slice(0,40).map(line=>({start:0,end:input.value.length,value:line,label:line}));
      draw(matches); wanted=true;
      status.textContent=matches.length ? 'Command history: '+matches.length+'. Enter edits the selection.' : 'No matching command history.';
      if (matches.length) highlight(0);
      else {
        const message=document.createElement('li');
        message.setAttribute('role','presentation');
        message.textContent=recent().length ? 'No matching commands.' : 'Commands you run in this tab will appear here.';
        list.append(message); list.hidden=false; input.setAttribute('aria-expanded','true');
      }
    }
    function openHistory() { load(); resetCursor(); cycling=null; historySearch=true; input.focus(); historyMatches(); }
    historyButton?.addEventListener('click',openHistory);
    function hide() {
      rows=[]; selected=-1; list.hidden=true;
      if (list.replaceChildren) list.replaceChildren(); else list.textContent='';
      input.setAttribute('aria-expanded','false'); input.removeAttribute('aria-activedescendant'); status.textContent='';
    }
    function dismiss() { generation++; wanted=false; cycling=null; historySearch=false; hide(); }
    function highlight(index) {
      selected=index;
      Array.from(list.children).forEach((option,i)=>option.setAttribute('aria-selected',String(i===index)));
      const option=list.children[index];
      if (option) { input.setAttribute('aria-activedescendant',option.id); option.scrollIntoView?.({block:'nearest'}); }
      else input.removeAttribute('aria-activedescendant');
    }
    function draw(matches) {
      hide(); rows=matches;
      if (!rows.length) return;
      for (const [index,pick] of rows.entries()) {
        const option=document.createElement('li'); option.id=list.id+'-option-'+index;
        option.setAttribute('role','option'); option.setAttribute('aria-selected','false'); option.dataset.index=String(index);
        const name=document.createElement('strong'); name.textContent=pick.label || pick.value; option.append(name);
        if (pick.description) { const info=document.createElement('span'); info.textContent=pick.description; option.append(info); }
        list.append(option);
      }
      list.hidden=false; input.setAttribute('aria-expanded','true');
      status.textContent=(rows[0].correction ? 'Possible corrections: ' : 'Suggestions: ') + rows.length + '.';
    }
    async function query(correctionsOnly=false) {
      const version=++generation, line=input.value, cursor=input.selectionStart ?? line.length;
      let matches;
      try { matches=await suggest({line,cursor,correctionsOnly}); } catch { matches=[]; }
      if (version!==generation || input.value!==line) return {stale:true,matches:[]};
      const valid=Array.isArray(matches) ? matches.filter(p=>p && typeof p.value==='string' && p.value.length &&
        Number.isInteger(p.start) && Number.isInteger(p.end) && p.start>=0 && p.end>=p.start && p.end<=line.length) : [];
      return {stale:false,matches:valid.slice(0,40)};
    }
    async function refresh(force=false) {
      if (composing || (!force && !input.value.trim())) { dismiss(); return []; }
      const result=await query(false);
      if (!result.stale && !composing) { wanted=result.matches.length>0; draw(result.matches); }
      return result.matches;
    }
    async function review() {
      if (!input.value.trim()) { dismiss(); return false; }
      const result=await query(true);
      if (result.stale) return true;
      cycling=null;
      if (!result.matches.length) { dismiss(); return false; }
      wanted=true; draw(result.matches); input.focus(); return true;
    }
    function accept(index,base,keep=false) {
      const pick=rows[index]; if (!pick) return false;
      const tail=base.slice(pick.end);
      const add=pick.appendSpace && !/^\s/.test(tail) ? ' ' : '';
      input.value=base.slice(0,pick.start)+pick.value+add+tail;
      const next=pick.start+pick.value.length+add.length+(!add && pick.appendSpace && /^\s/.test(tail) ? 1 : 0);
      input.focus(); input.setSelectionRange?.(next,next);
      if (keep) highlight(index); else dismiss();
      return true;
    }
    const move=(index,dir,count)=>(index+dir+count)%count;
    async function keydown(event) {
      if (composing || event.isComposing || event.keyCode===229) return;
      if (event.key==='Escape') { if (wanted || rows.length) { event.preventDefault(); event.stopPropagation(); dismiss(); } return; }
      if (event.ctrlKey && !event.altKey && !event.metaKey && event.key.toLowerCase()==='r') {
        event.preventDefault(); openHistory(); return;
      }
      if (event.altKey && !event.ctrlKey && !event.metaKey && ['ArrowUp','ArrowDown'].includes(event.key)) {
        if (recall(event.key==='ArrowUp'?1:-1)) event.preventDefault();
        return;
      }
      if (event.key===' ' && event.ctrlKey) { event.preventDefault(); cycling=null; historySearch=false; await refresh(true); return; }
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key==='Tab') {
        if (!rows.length) return;
        event.preventDefault();
        const dir=event.shiftKey ? -1 : 1;
        if (!cycling) cycling={base:input.value,index:selected>=0 ? selected : dir===1 ? 0 : rows.length-1};
        else cycling.index=move(cycling.index,dir,rows.length);
        accept(cycling.index,cycling.base,true); return;
      }
      if (event.key==='ArrowDown' || event.key==='ArrowUp') {
        if (event.shiftKey) return;
        if (!historySearch && (!rows.length || (selected<0 && !cycling && !rows[0].correction)) && recall(event.key==='ArrowUp'?1:-1)) { event.preventDefault(); return; }
        if (!rows.length && (historySearch || !input.value.trim())) return;
        event.preventDefault();
        if (!rows.length) await refresh(true);
        if (!rows.length) return;
        const dir=event.key==='ArrowDown' ? 1 : -1;
        highlight(selected<0 ? (dir===1?0:rows.length-1) : move(selected,dir,rows.length)); return;
      }
      if (event.key==='Enter' && historySearch && !rows.length) { event.preventDefault(); return; }
      if (event.key==='Enter' && selected>=0 && !cycling) {
        event.preventDefault(); accept(selected,input.value); return;
      }
      if (event.key==='Enter' && cycling) { dismiss(); return; }
      if (['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) {
        cycling=null; setTimeout(()=>{ if (focused && !historySearch) void refresh(); },0);
      }
    }
    input.addEventListener('input',()=>{
      cycling=null; resetCursor();
      if (!composing) { if (historySearch) historyMatches(); else void refresh(); }
    });
    input.addEventListener('keydown',keydown);
    input.addEventListener('focus',()=>{focused=true;});
    input.addEventListener('blur',()=>{focused=false; dismiss();});
    input.addEventListener('click',()=>{cycling=null; if (input.value.trim() && !historySearch) void refresh();});
    input.addEventListener('compositionstart',()=>{composing=true; dismiss();});
    input.addEventListener('compositionend',()=>{composing=false; void refresh();});
    list.addEventListener('pointerdown',event=>{ if (event.target.closest('[role=option]')) event.preventDefault(); });
    list.addEventListener('click',event=>{
      const option=event.target.closest('[role=option]'); if (option) accept(Number(option.dataset.index),cycling?.base ?? input.value);
    });
    return {dismiss,refresh,review,remember,forget,restore,manage};
  }
  globalThis.MarianaCommandInput={mount};
})();
