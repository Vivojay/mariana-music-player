(() => {
  'use strict';

  function findQuery(line) {
    const match = /^\s*(?:find|f)(?:\s+([\s\S]*))?$/i.exec(line);
    if (!match) return null;
    const query = (match[1] || '').trim();
    return /(?:^|\s)(?:--?\w|(?:artist|title|album):)|\s+\d+$|"/i.test(query) ? null : query.slice(0, 160);
  }

  function commandShortcut(event) {
    if (!['/', 'k', 'K'].includes(event.key) || event.defaultPrevented || event.repeat || event.isComposing) return false;
    if (event.key !== '/') return (event.ctrlKey || event.metaKey) && !event.altKey;
    return !event.ctrlKey && !event.metaKey && !event.altKey
      && !event.target?.closest?.('input, textarea, select, [contenteditable]:not([contenteditable=false]), .xterm');
  }

  function mount({input, list, status, more, load, actions, workspace}) {
    let generation = 0;
    let next = 0;
    let total = 0;
    let timer;
    let busy = false;
    let available = false;
    let query = '';

    async function fetchPage() {
      if (!available || busy || (next !== 0 && next >= total)) return;
      const current = generation, offset = next;
      busy = true;
      more.disabled = true;
      list.setAttribute('aria-busy', 'true');
      try {
        const result = await load(query, offset);
        if (current !== generation) return;
        if (!result || !Array.isArray(result.rows) || !Number.isSafeInteger(result.total) ||
            result.total < 0 || result.rows.length > Math.max(0, result.total - offset) ||
            (!result.rows.length && offset < result.total)) throw Error('Library results are unavailable.');
        if (offset > 0 && (total !== result.total || !result.rows.length)) {
          reset(input.value, true);
          return;
        }
        next += result.rows.length;
        total = result.total;
        for (const row of result.rows) {
          const item = document.createElement(list.tagName === 'UL' ? 'li' : 'div');
          const label = document.createElement('div'), title = document.createElement('strong');
          const detail = document.createElement('small'), controls = document.createElement('div');
          item.className = 'library-result';
          label.className = 'library-result-identity';
          controls.className = 'library-result-actions';
          title.textContent = row.title;
          detail.textContent = row.detail;
          detail.hidden = !row.detail;
          label.append(title, detail);
          for (const action of actions(row)) {
            const button = document.createElement('button');
            button.type = 'button';
            button.textContent = action.label;
            button.setAttribute('aria-label', action.label + ' ' + row.title);
            button.disabled = Boolean(action.disabled);
            button.onclick = () => action.run(button);
            controls.append(button);
          }
          item.append(label, controls);
          list.append(item);
        }
        status.textContent = total ? next + ' of ' + total + ' recordings' :
          query ? 'No matching recordings.' : 'No local recordings yet.';
        more.textContent = 'Show more';
        more.hidden = next >= total;
      } catch (error) {
        if (current === generation) {
          status.textContent = error.message || 'Could not load recordings.';
          more.textContent = 'Retry';
          more.hidden = false;
        }
      } finally {
        if (current === generation) {
          busy = false;
          more.disabled = false;
          list.removeAttribute('aria-busy');
        }
      }
    }

    function reset(value, immediate) {
      ++generation;
      clearTimeout(timer);
      next = 0;
      total = 0;
      busy = false;
      query = value.trim().slice(0, 160);
      if (available && workspace && list.getClientRects().length && input.form) {
        // Return from deep results to the first match without hiding the keyboard.
        const delta = list.getBoundingClientRect().top - input.form.getBoundingClientRect().bottom;
        if (delta < 0) workspace.scrollTop += delta - 8;
      }
      list.replaceChildren();
      list.scrollTop = 0;
      more.hidden = true;
      list.removeAttribute('aria-busy');
      status.textContent = available ? 'Searching library…' : '';
      if (!available) return;
      if (immediate) void fetchPage();
      else timer = setTimeout(fetchPage, 150);
    }

    const onInput = () => reset(input.value, false);
    const onScroll = () => {
      if (more.hidden || more.textContent !== 'Show more' || busy) return;
      if (workspace) {
        if (!list.getClientRects().length) return;
        const bounds = list.getBoundingClientRect(), frame = workspace.getBoundingClientRect();
        if (bounds.bottom >= frame.top && bounds.bottom < frame.bottom + 360) void fetchPage();
      } else if (list.scrollHeight - list.scrollTop - list.clientHeight < 120) void fetchPage();
    };
    const onMore = () => void fetchPage();
    input.addEventListener('input', onInput);
    (workspace || list).addEventListener('scroll', onScroll, {passive:true});
    more.addEventListener('click', onMore);

    return {
      search(value = input.value, immediate = false) {
        available = true;
        input.value = value.slice(0, 160);
        reset(input.value, immediate);
      },
      clear() {
        available = false;
        input.value = '';
        reset('', false);
      },
      destroy() {
        available = false;
        ++generation;
        clearTimeout(timer);
        input.removeEventListener('input', onInput);
        (workspace || list).removeEventListener('scroll', onScroll);
        more.removeEventListener('click', onMore);
      },
    };
  }

  globalThis.MarianaLibraryView = Object.freeze({mount, findQuery, commandShortcut});
})();

/* Render the same history browser inside each Library. */
globalThis.MarianaListeningHistory = {
  mount(host, load, play, archive = false) {
    const details = document.createElement('details');
    details.className = 'listening-history';
    const summary = document.createElement('summary');
    summary.textContent = 'Listening history';
    const nav = document.createElement('div'), list = document.createElement('ol');
    const note = document.createElement('p');
    note.setAttribute('role','status');
    let offset = 0, mode = 'history', revision = 0;
    const button = (parent, text, fn) => {
      const node = document.createElement('button');
      node.type = 'button'; node.textContent = text; node.onclick = fn; parent.append(node);
      return node;
    };
    function switchMode(value) { mode = value; offset = 0; void refresh(); }
    if (archive) {
      button(nav,'Recorded plays',() => switchMode('history'));
      button(nav,'Older play log',() => switchMode('archive'));
    }
    const pages = document.createElement('div');
    const newer = button(pages,'Newer',() => { offset = Math.max(0,offset-40); void refresh(); });
    const older = button(pages,'Older',() => { offset += 40; void refresh(); });
    button(nav,'Refresh',() => {offset=0; void refresh();});
    async function refresh() {
      const version = ++revision;
      if (!details.open) return;
      list.textContent = ''; note.textContent = 'Loading listening history…';
      newer.disabled = older.disabled = true;
      try {
        const data = await load(mode, offset);
        if (version !== revision) return;
        if (!Array.isArray(data?.rows)) throw Error(data?.error || 'Could not load listening history.');
        note.textContent = data.rows.length ? (mode === 'archive' ? 'Older play log' : 'Recorded plays') +
          ' · ' + (offset+1) + '–' + (offset+data.rows.length) : 'No recordings on this page.';
        for (const row of data.rows) {
          const item = document.createElement('li'), text = document.createElement('div');
          const title = document.createElement('strong'), detail = document.createElement('small');
          title.textContent = row.title; detail.textContent = row.detail;
          text.append(title,detail); item.append(text); list.append(item);
          if (row.playable) {
            const action = button(item,'Play',async () => {
              action.disabled = true;
              try { await play(row.key); }
              catch (err) { if(version === revision) note.textContent = err.message || 'Could not play the recording.'; }
              finally { action.disabled = false; }
            });
            action.setAttribute('aria-label','Play '+row.title);
          }
        }
        newer.disabled = offset === 0; older.disabled = !data.more;
      } catch (err) { if(version === revision) {note.textContent = err.message; newer.disabled = !offset;} }
    }
    details.ontoggle = () => {offset=0; void refresh();};
    details.append(summary,nav,note,list,pages); host.append(details);
    return {refresh, destroy(){++revision; details.ontoggle=null; details.remove();}};
  },
};

globalThis.MarianaListeningTools = function listeningTools(seek, clock, request, options = {}) {
    const scrubber = seek.parentElement;
    if (!scrubber || !request) return null;
    function node(tag, cls, text) {
      const el = document.createElement(tag);
      el.className = cls;
      if (text !== undefined) el.textContent = text;
      return el;
    }
    function button(label, fn) {
      const el = node('button', '', label);
      el.type = 'button';
      el.onclick = fn;
      return el;
    }
    const wrap = node('div','paired-track');
    const hint = node('span','paired-preview');
    hint.setAttribute('role','tooltip');
    const vector = tag => document.createElementNS('http://www.w3.org/2000/svg',tag);
    const chart = vector('svg'), envelope = vector('path'), bars = vector('path');
    chart.setAttribute('viewBox','0 0 1000 30');
    chart.setAttribute('preserveAspectRatio','none');
    chart.setAttribute('aria-label','Deliberate seeks');
    chart.append(envelope,bars);
    seek.before(wrap);
    const red = node('div','chapter-red');
    red.setAttribute('aria-hidden','true');
    wrap.append(chart,seek,red,hint);
    const strip = node('div','paired-inspect');
    const chapters = node('details','paired-chapters'), mode = document.createElement('select');
    mode.setAttribute('aria-label','Chapter snapping');
    for (const [key, label] of [['off','Off'],['all','All'],['selected','Selected']]) mode.add(new Option(label,key));
    const list = node('div','paired-list');
    chapters.append(node('summary','','Chapters'), document.createTextNode('Snap within 6 px '), mode, list);
    const streams = node('details','paired-streams'), summary = node('summary','','Streams'), rows = node('div','paired-list');
    streams.append(summary,rows);
    const cover = options.art?.trigger || button('', () => {});
    if (!options.art?.trigger) cover.className = 'art-trigger';
    cover.hidden = true;
    cover.title = 'Open artwork';
    cover.setAttribute('aria-label','Open artwork');
    const art = options.art && globalThis.MarianaArt?.create({...options.art,trigger:cover});
    const notice = node('small','');
    notice.setAttribute('role','status');
    if (!options.art?.trigger) strip.append(cover);
    strip.append(chapters,streams,notice);
    const anchor = options.portable ? document.querySelector('.player-feature .stage') : scrubber;
    (anchor || scrubber).after(strip);
    let state = {}, key, identity, markers = [], starts = [], sequence = 0, offset = 0, timer, shared = false;
    function plot(hotspots) {
      if (!hotspots?.bins?.length || !(state.duration_seconds > 0)) {
        chart.style.display = 'none'; return;
      }
      const duration = state.duration_seconds;
      const steps = hotspots.bins.filter(b => b.seek_destinations > 0 && b.start_seconds < duration)
        .map(b => ({start:1000*b.start_seconds/duration, end:Math.min(1000,1000*b.end_seconds/duration), y:30-28*b.intensity}));
      if (!steps.length) { chart.style.display = 'none'; return; }
      chart.style.display = '';
      envelope.setAttribute('d',curve(steps,hotspots,duration));
      bars.setAttribute('d',steps.map(s => 'M'+((s.start+s.end)/2)+',30V'+s.y).join(' '));
    }
    function curve(steps,hotspots,duration) {
      // Join neighbouring centres with horizontal tangents. Empty stretches return
      // to zero within a little over one bin, preserving isolated peaks and gaps.
      const radius = Math.min(42, hotspots.bin_seconds / duration * 1350)
      const nodes = steps.map(s => ({ x: (s.start + s.end) / 2, y: s.y }))
      let path = 'M0,30'
      let x = 0, y = 30
      for (let i = 0; i < nodes.length; i++) {
        const point = nodes[i]
        const next = nodes[i + 1]
        if (y === 30) {
          x = Math.max(x, point.x - radius)
          path += ` L${x},30`
        }
        const mid = (x + point.x) / 2
        path += ` C${mid},${y} ${mid},${point.y} ${point.x},${point.y}`
        x = point.x
        y = point.y
        if (!next || next.x - x > 1.25 * radius) {
          const end = Math.min(1000, x + radius, next ? (x + next.x) / 2 : 1000)
          const bend = (x + end) / 2
          path += ` C${bend},${y} ${bend},30 ${end},30`
          x = end
          y = 30
        }
      }
      return `${path} L1000,30 Z`
    }
    async function refresh(page = 0) {
      clearTimeout(timer);
      const id = ++sequence;
      if (!shared || !state.media_id) return;
      offset = page;
      try {
        const data = await request({media_id:state.media_id,offset});
        if (id !== sequence) return;
        plot(data);
        summary.textContent = 'Streams · ' + data.count + ' timed · ' + clock(Math.round(data.seconds));
        const content = [node('small','', data.capture ? 'Only deliberate seeks create peaks.' : 'Run hotspots enable to record seek peaks.')];
        for (const [i,row] of data.plays.entries()) {
          const line = node('div','paired-stream');
          line.append(node('span','','#'+(data.count-offset-i)+'  '+new Date(row.started*1000).toLocaleString()),
            node('strong','',clock(Math.round(row.seconds))));
          content.push(line);
        }
        if (data.partial) content.push(node('small','','Some listening time could not be counted.'));
        if (offset) content.push(button('Newer', () => refresh(offset-20)));
        if (offset+20 < data.count) content.push(button('Older', () => refresh(offset+20)));
        const scroll = rows.scrollTop;
        rows.textContent = ''; rows.append(...content);
        rows.scrollTop = scroll;
      } catch (error) {
        if (id === sequence) rows.textContent = error.message;
      }
      if (id === sequence && streams.open && offset === 0) timer = setTimeout(() => refresh(),4000);
    }
    streams.ontoggle = () => { if (streams.open) void refresh(); else clearTimeout(timer); };
    function save() {
      try { localStorage.setItem(key,JSON.stringify({mode:mode.value,starts})); } catch { /* Session only. */ }
      paintChecks();
    }
    function paintChecks() {
      for (const [i,input] of [...list.querySelectorAll('input')].entries()) {
        input.checked = mode.value === 'all' || (mode.value === 'selected' && starts.includes(markers[i].start_time));
      }
    }
    mode.onchange = save;
    const localLikes = new Map();
    const likeKey = () => (options.prefix || '')+'.chapter-hearts.'+state.media_id;
    function favorites() {
      if (!options.portable || !state.media_id) return;
      const id = likeKey();
      if (!localLikes.has(id)) {
        let values = [];
        try { values = JSON.parse(localStorage.getItem(id)) || []; } catch {}
        localLikes.set(id,new Set(Array.isArray(values)?values.filter(Number.isFinite):[]));
      }
      return localLikes.get(id);
    }
    function decorate() {
      const saved = favorites();
      if (saved) for (const m of markers) m.liked = saved.has(Math.round(m.start_time*1000));
      globalThis.MarianaArt?.renderLikes(red,markers,state.duration_seconds);
      for (const [i,btn] of [...list.querySelectorAll('.chapter-heart')].entries()) {
        const ch = markers[i];
        btn.setAttribute('aria-pressed',String(!!ch.liked));
        btn.setAttribute('aria-label',(ch.liked?'Unlike ':'Like ')+ch.title);
        btn.querySelector('path').setAttribute('fill',ch.liked?'currentColor':'none');
      }
      art?.update({...state,chapter_markers:markers});
    }
    async function heart(i,btn) {
      const item = markers[i];
      if (!item || btn.disabled) return;
      const saved = favorites();
      if (saved) {
        const ms = Math.round(item.start_time*1000);
        if (saved.has(ms)) saved.delete(ms); else saved.add(ms);
        if (!state.temporary) {
          try { localStorage.setItem(likeKey(),JSON.stringify([...saved])); }
          catch { notice.textContent = 'Chapter likes saved in this tab only.'; }
        } else notice.textContent = 'Chapter likes saved in this tab only.';
        decorate();
      } else if (options.like) {
        btn.disabled = true;
        try { await options.like(item.start_time,!item.liked,state.occurrence); }
        finally { btn.disabled = false; }
      }
    }
    function update(next) {
      const changed = next.media_id !== state.media_id || next.occurrence !== state.occurrence || next.duration_seconds !== state.duration_seconds;
      state = next;
      streams.hidden = !shared || !next.media_id;
      if (changed) {
        ++sequence; clearTimeout(timer); hint.hidden = true; plot(null);
        rows.textContent = ''; summary.textContent = 'Streams';
        void refresh();
      }
      const chaptersNow = Array.isArray(state.chapter_markers) && state.seekable && !state.live
        ? state.chapter_markers.filter(m => m.start_time >= 0 && m.end_time > m.start_time && m.end_time <= state.duration_seconds) : [];
      const signature = JSON.stringify([state.media_id,chaptersNow.map(m => [m.start_time,m.end_time,m.title])]);
      if (signature === identity) {
        markers = chaptersNow;
        decorate();
        return;
      }
      notice.textContent = '';
      identity = signature;
      key = (options.prefix || '')+'mariana.seek.choices.' + state.media_id;
      markers = chaptersNow;
      chapters.hidden = !markers.length;
      hint.hidden = true;
      let saved;
      try { saved = JSON.parse(localStorage.getItem(key)); } catch { /* Defaults below. */ }
      mode.value = ['all','selected'].includes(saved?.mode) ? saved.mode : 'off';
      starts = Array.isArray(saved?.starts) ? saved.starts : [];
      list.textContent = '';
      for (const ch of markers) {
        const label = node('label','');
        const check = node('input','');
        check.type = 'checkbox';
        check.onchange = () => {
          starts = markers.filter((_,i) => list.children[i].querySelector("input").checked).map(m => m.start_time);
          mode.value = 'selected';
          save();
        };
        label.append(check, document.createTextNode(clock(ch.start_time)+' · '+ch.title));
        const row = node('div','chapter-choice'), idx = list.children.length;
        const btn = button('', () => void heart(idx,btn));
        btn.className = 'chapter-heart';
        const svg = vector('svg'), path = vector('path');
        svg.setAttribute('viewBox','0 0 24 24'); svg.setAttribute('width','18'); svg.setAttribute('height','18');
        svg.setAttribute('aria-hidden','true');
        path.setAttribute('d','M12 21 3.6 13C-3 5.8 6.4-.6 12 6.4 17.6-.6 27 5.8 20.4 13Z');
        path.setAttribute('stroke','currentColor'); path.setAttribute('stroke-width','1.9');
        svg.append(path); btn.append(svg); row.append(label,btn); list.append(row);
      }
      decorate();
      paintChecks();
    }
    function snap(seconds) {
      const w = seek.getBoundingClientRect().width;
      const low = state.region?.active ? state.region.start_seconds ?? 0 : 0;
      const high = state.region?.active ? state.region.end_seconds ?? state.duration_seconds : state.duration_seconds;
      const bounded = Math.max(low,Math.min(high,seconds));
      if (!w || mode.value === 'off' || !markers.length) return bounded;
      const points = mode.value === 'all' ? markers.flatMap(m => [m.start_time,m.end_time])
        : markers.map(m=>m.start_time).filter(t=>starts.includes(t));
      const nearest = points.filter(t=>t >= low && t <= high).sort((a,b)=>Math.abs(a-seconds)-Math.abs(b-seconds))[0];
      return Math.abs(nearest-seconds)*w/state.duration_seconds <= 6 ? nearest : bounded;
    }
    function preview(value) {
      if (!state.duration_seconds) return;
      const ch = markers.find(m=>m.start_time <= value && (value < m.end_time || value === m.end_time && value === state.duration_seconds));
      const destination = snap(value);
      hint.textContent = clock(value)+(ch ? ' · '+ch.title+(ch.liked ? ' · Liked' : '') : '')+(Math.abs(destination-value) > .01 ? ' → '+clock(destination) : '');
      hint.hidden = false;
      const width = wrap.clientWidth;
      hint.style.left = Math.max(0,Math.min(width-hint.offsetWidth,value/state.duration_seconds*width-hint.offsetWidth/2))+'px';
    }
    seek.addEventListener('pointermove',e=>{
      const rect = seek.getBoundingClientRect();
      if (rect.width) preview(Math.min(1,Math.max(0,(e.clientX-rect.left)/rect.width))*state.duration_seconds);
    });
    seek.addEventListener('input',()=>preview(options.portable ? Number(seek.value)*state.duration_seconds/100 : Number(seek.value)));
    for (const event of ['pointerleave','blur','pointercancel']) seek.addEventListener(event,()=>{hint.hidden=true;});
    return {update,snap,refresh,share(value) {
      shared = value;
      if (!value) art?.update({});
      if (!value) { ++sequence; clearTimeout(timer); rows.textContent = ''; plot(null); streams.hidden = true; }
      else void refresh();
    }};
  };
