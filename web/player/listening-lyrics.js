// Native mirroring never starts a lookup. Portable playback uses the local media clock.
(() => {
  'use strict';
  const day = 86400000;
  const valid = n => Number.isSafeInteger(n) && n >= 0 && n <= day;
  function lane(words) {
    let end = 0;
    return Array.isArray(words) && words.length > 0 && words.length <= 128 && words.every(w => {
      if (!w || !valid(w.start_ms) || !valid(w.end_ms) || w.start_ms < end || w.start_ms >= w.end_ms ||
          typeof w.text !== 'string' || !w.text.length || w.text.length > 256) return false;
      end = w.end_ms;
      return true;
    });
  }
  function progress(word, position, mode) {
    if (mode === 'Line' || position >= word.end_ms) return 100;
    if (position < word.start_ms) return 0;
    return mode === 'Word' ? 100 : 100 * (position - word.start_ms) / (word.end_ms - word.start_ms);
  }
  function lrc(source) {
    const rows = [];
    const ms = m => 60000 * Number(m[1]) + Math.round(Number(m[2]) * 1000);
    const offset = Number(source.match(/^\[offset:\s*([+-]?\d{1,5})\]\s*$/im)?.[1] || 0);
    for (const s of source.split(/\r?\n/)) {
      const stamp = /^\[(\d{1,4}):([0-5]\d(?:\.\d{1,3})?)\]/;
      let rest = s.trim(), match;
      const starts = [];
      while ((match = rest.match(stamp))) {
        if (starts.length >= 20) throw Error();
        starts.push(ms(match));
        rest = rest.slice(match[0].length);
      }
      for (const start of starts) {
        const marker = /<(\d{1,4}):([0-5]\d(?:\.\d{1,3})?)>/g;
        const words = [];
        let at = start, index = 0;
        for (const tick of rest.matchAll(marker)) {
          const text = rest.slice(index, tick.index);
          if (text) words.push({text,start_ms:at + offset,end_ms:ms(tick) + offset});
          index = tick.index + tick[0].length;
          at = ms(tick);
        }
        rows.push({start_ms:Math.max(0, start + offset),text:rest.replace(marker,''),
          words:rest.slice(index).trim() || !lane(words) ? [] : words});
        if (rows.length > 3000) throw Error();
      }
    }
    return rows.sort((a,b) => a.start_ms - b.start_ms);
  }
  function parse(source, json) {
    if (typeof source !== 'string' || source.length > 786432) throw Error();
    const rows = json ? JSON.parse(source).lines : lrc(source);
    if (!Array.isArray(rows) || !rows.length || rows.length > 3000) throw Error();
    let previous = -1;
    for (const row of rows) {
      if (!row || !valid(row.start_ms) || row.start_ms < previous || typeof row.text !== 'string' ||
          row.text.length > 2000 || row.end_ms != null && (!valid(row.end_ms) || row.end_ms <= row.start_ms)) throw Error();
      previous = row.start_ms;
      if (!lane(row.words) || row.words.map(w => w.text).join('').trim() !== row.text.trim() ||
          row.words[0].start_ms < row.start_ms || row.words[row.words.length-1].end_ms > (row.end_ms ?? day)) row.words = [];
    }
    return rows;
  }
  function voiceFrames(rows) {
    // Precompute each phrase's slot once. Scrubbing then only selects an existing frame.
    const singers = new Map(), starts = new Map(), times = new Set();
    let next = day;
    const parts = new Array(rows.length);
    for (let i = rows.length-1; i >= 0; i--) {
      const row = rows[i];
      if (i+1 < rows.length && rows[i+1].start_ms !== row.start_ms) next = rows[i+1].start_ms;
      parts[i] = {row, end:row.end_ms ?? next, colored:false};
    }
    for (const part of parts) {
      const {row} = part;
      const who = row.voice ?? row.singer ?? row.agent;
      const named = Number.isSafeInteger(who) || typeof who === 'string' && who.length && who.length <= 128;
      if (named && !singers.has(who)) singers.set(who,singers.size);
      part.named = named;
      if (named) part.preferred = singers.get(who) % 16;
    }
    const palette = Array.from({length:16},(_,i) => i);
    const fallback = palette.slice(singers.size).concat(palette.slice(0,singers.size));
    let live = [];
    for (const part of parts) {
      const {row, end} = part;
      live = live.filter(v => v.end > row.start_ms);
      if (live.length >= 4) throw Error('Too many simultaneous voices');
      const used = new Set(live.map(v => v.slot));
      const preferred = part.preferred ?? fallback[0];
      part.slot = used.has(preferred) ? fallback.find(n => !used.has(n)) : preferred;
      live.push(part);
      if (live.length > 1) for (const v of live) v.colored = true;
      if (!starts.has(row.start_ms)) starts.set(row.start_ms,[]);
      starts.get(row.start_ms).push(part);
      times.add(row.start_ms);
      if (end < day) times.add(end);
    }
    live = [];
    return [...times].sort((a,b) => a-b).map(start_ms => {
      live = live.filter(v => v.end > start_ms).concat(starts.get(start_ms) || []);
      return {start_ms, text:live.map(v => v.row.text.replace(/\r?\n/g,' ')).join('\n'),
        lanes:live.every(v => v.row.words.length) ? live.map(v => v.row.words) : [],
        voices:live.filter(v => v.colored || (v.named && singers.size > 1)).map(v => v.slot)};
    });
  }
  function mount({audio, item, paired = false, request}) {
    const button = document.getElementById('listening-lyrics');
    if (!button) return;
    function add(parent, tag, text = '') {
      const el = document.createElement(tag);
      el.textContent = text;
      parent.append(el);
      return el;
    }
    const box = add(document.body,'section');
    box.className = 'listening-lyrics';
    box.hidden = true;
    box.setAttribute('aria-label','Listening lyrics');
    const bar = add(box,'header');
    add(bar,'strong',paired ? 'Live lyrics' : 'Local lyrics');
    const close = add(bar,'button','Close');
    const active = add(box,'p'), next = add(box,'p'), modes = add(box,'div');
    active.dir = next.dir = 'auto';
    const source = add(box,'small');
    const matches = paired && request ? add(box,'div') : null;
    let requested, versions, notice = '';
    function fetchLyrics(command, playback, ticket) {
      if (!request || !playback?.occurrence) return;
      requested = playback.occurrence;
      const target = requested;
      notice = '';
      void Promise.resolve(request(command,target,ticket)).catch(error => {
        if (!opened() || requested !== target) return;
        notice = error.message || 'Request failed. Try again.';
        source.textContent = notice;
      });
    }
    function showMatches(state, playback) {
      if (!matches) return;
      const key = JSON.stringify([playback?.occurrence,state?.ticket,state?.matches,notice]);
      if (key === versions) return;
      versions = key;
      matches.replaceChildren();
      if (!playback?.occurrence) return;
      for (const [index,row] of (state?.matches || []).entries()) {
        const label = [row.title,row.artist,row.wordTimed ? 'Words' : row.timed ? 'Timed' : 'Text'].filter(Boolean).join(' · ');
        const pick = add(matches,'button',label);
        pick.setAttribute('aria-pressed',String(Boolean(row.current)));
        pick.onclick = () => fetchLyrics('lyrics pick '+(index+1),playback,state.ticket);
      }
      const retry = add(matches,'button','Refresh lyrics');
      retry.onclick = () => fetchLyrics('lyrics current --refresh',playback);
    }
    let mode = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'Word' : 'Sweep';
    try {
      const saved = localStorage.getItem('mariana.lyrics.highlight');
      mode = ['Line','Word','Sweep'].find(m => m.toLowerCase() === saved) || mode;
    } catch { /* Preferences are optional. */ }
    for (const label of ['Line','Word','Sweep']) {
      const choice = add(modes,'button',label);
      choice.onclick = () => {
        mode = label;
        try { localStorage.setItem('mariana.lyrics.highlight', mode.toLowerCase()); } catch { /* Session only */ }
        paint();
      };
    }
    let frame = 0, latest = null, lastKey, nodes = [], rows = [], generation = 0, index = -2, file;
    const opened = () => !box.hidden;
    function fill(ms) {
      for (const [span,w] of nodes) {
        const value = progress(w,ms,mode).toFixed(2) + '%';
        if (span.style.getPropertyValue('--fill') !== value) span.style.setProperty('--fill',value);
        span.classList.toggle('lyric-now',mode !== 'Line' && ms >= w.start_ms && ms < w.end_ms);
      }
    }
    function paint() {
      const {text = '', following = '', lanes = [], voices = [], words, credit = ''} = latest || {};
      for (const choice of modes.children) choice.setAttribute('aria-pressed',String(choice.textContent === mode));
      modes.hidden = !words;
      const key = JSON.stringify([text,following,lanes,voices,credit,mode]);
      if (key === lastKey) return;
      lastKey = key;
      active.textContent = '';
      nodes = [];
      const timed = mode !== 'Line' && lanes.length && lanes.length <= 4 && lanes.every(lane);
      const lines = text.split('\n');
      const count = timed ? lanes.length : lines.length;
      const mapped = Array.isArray(voices) && voices.length === count && new Set(voices).size === count &&
        voices.every(n => Number.isInteger(n) && n >= 0 && n < 16);
      if (count <= 4 && (timed || mapped || (words != null && count > 1))) {
        for (let i = 0; i < count; i++) {
          const group = add(active,'span');
          group.className = 'lyric-lane';
          group.dir = 'auto';
          if (mapped || count > 1) group.dataset.lyricVoice = String(mapped ? voices[i] : i);
          if (timed) {
            for (const word of lanes[i]) nodes.push([add(group,'span',word.text),word]);
          } else group.textContent = lines[i];
        }
      } else active.textContent = text;
      next.textContent = following;
      source.textContent = credit;
      fill(latest?.position || 0);
    }
    function reset() {
      generation++;
      cancelAnimationFrame(frame);
      rows = [];
      index = -2;
      latest = null;
      requested = versions = undefined;
      notice = '';
      matches?.replaceChildren();
      if (opened()) latest = {text:paired ? 'Checking the current track…' :
        item() ? 'Choose an LRC or Mariana alignment file for this recording.' : 'Select a recording to begin.'};
      if (file) file.disabled = !item();
      paint();
    }
    function toggle(show) {
      if (show === opened()) return;
      box.hidden = !show;
      button.setAttribute('aria-expanded',String(show));
      reset();
      (show ? close : button).focus();
    }
    button.onclick = () => toggle(!opened());
    close.onclick = () => toggle(false);
    box.onkeydown = event => {
      if (event.key === 'Escape') { event.stopPropagation(); toggle(false); }
    };
    if (!paired) {
      file = add(add(box,'label','Choose timing file '),'input');
      file.type = 'file'; file.accept = '.lrc,.json';
      file.onchange = async () => {
        const selected = file.files[0];
        file.value = '';
        if (!selected || !item()) return;
        reset();
        const ticket = generation;
        try {
          if (selected.size > 786432) throw Error();
          const raw = await selected.text();
          if (ticket !== generation || !opened()) return;
          const json = /\.json$/i.test(selected.name);
          rows = voiceFrames(parse(raw,json));
          const words = rows.some(row => row.lanes.length);
          function draw() {
            if (!opened() || ticket !== generation) return;
            const ms = audio().currentTime * 1000;
            let lo = 0, hi = rows.length;
            while (lo < hi) {
              const mid = (lo + hi) >>> 1;
              if (rows[mid].start_ms <= ms) lo = mid + 1;
              else hi = mid;
            }
            const idx = lo - 1, row = rows[idx];
            const live = row && ms < (row.end_ms ?? day);
            const slot = live ? idx : idx + .5;
            if (index !== slot) {
              index = slot;
              latest = {text:live && row.text || '♪', following:rows[lo]?.text, lanes:live ? row.lanes : [],
                        voices:live ? row.voices : [],
                        words, credit:json ? 'Local alignment · estimated' : 'Local LRC'};
              paint();
            }
            latest.position = ms;
            fill(ms);
            frame = requestAnimationFrame(draw);
          }
          draw();
        } catch {
          if (ticket === generation) { latest = {text:'Cannot read this timing file. Choose a valid LRC or alignment under 768 KiB.'}; paint(); }
        }
      };
    }
    return {opened, toggle, change:reset,
      allow(ok) {
        if (!ok && opened()) toggle(false);
        button.hidden = !ok;
      },
      update(state, playback) {
        if (!opened()) return;
        if (paired && request) {
          const track = playback?.occurrence;
          if (requested !== track) {
            reset();
            if (track && !state) fetchLyrics('lyrics current',playback);
            else requested = track;
          }
          showMatches(state,playback);
          if (!state) {
            cancelAnimationFrame(frame);
            latest = {text:!track ? 'Play a track to see lyrics.' : notice || 'Waiting for lyrics…',credit:notice};
            paint();
            return;
          }
        } else if (!state) { reset(); return; }
        cancelAnimationFrame(frame);
        const base = (state.position_ms || 0) - (state.offset_ms || 0) - (state.source_offset_ms || 0);
        latest = {text:state.active?.text || state.plain || (state.state === 'timed' ? '♪' :
          state.state === 'loading' ? 'Loading lyrics…' : 'No lyrics found. Try another version or search by song title.'),
          following:state.following?.text, credit:notice || state.attribution, words:state.state === 'timed' ? state.word_timed : undefined,
          lanes:state.word_lanes || [], voices:state.voice_slots || [], position:base};
        paint();
        const start = performance.now();
        function animate() {
          const elapsed = ['playing','crossfading'].includes(playback?.state) ? performance.now() - start : 0;
          latest.position = base + Math.min(600,elapsed) * (playback?.playback_rate || 1);
          fill(latest.position);
          if (elapsed > 0 && elapsed < 600 && nodes.length) frame = requestAnimationFrame(animate);
        }
        fill(base);
        if (nodes.length) frame = requestAnimationFrame(animate);
      },
    };
  }
  globalThis.MarianaListeningLyrics = {mount,parse,progress,voiceFrames};
})();
