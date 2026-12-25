'use strict';
const el = id => document.getElementById(id);
const browserTerminal = globalThis.MarianaTerminalTranscript?.mount(el('transcript'), el('cmd'));
const dryAudio = el('audio');
const localAudio = new Audio();
const localPicture = el('local-picture');
if (localPicture && el('local-pip')) {
  localPicture.autoPictureInPicture = true;
  el('local-pip').onclick = async () => {
    try {
      if (document.pictureInPictureElement === localPicture) return await document.exitPictureInPicture();
      if (localPicture.requestPictureInPicture && document.pictureInPictureEnabled) return await localPicture.requestPictureInPicture();
      if (localPicture.webkitSetPresentationMode) {
        localPicture.webkitSetPresentationMode(localPicture.webkitPresentationMode==='picture-in-picture'?'inline':'picture-in-picture');
        return;
      }
    } catch { /* Native PiP may be disabled by browser policy. */ }
    localPicture.classList.toggle('phone-mini');
  };
  localPicture.addEventListener('click',()=>localPicture.classList.remove('phone-mini'));
}
if (document.documentElement?.dataset && !globalThis.MarianaRegion) {
  const day = new Date(), month = day.getMonth()+1, date = day.getDate();
  document.documentElement.dataset.occasion = month===12 && date===25 ? 'winter'
    : (month===1 && date===1 || month===12 && date===31) ? 'lights' : '';
}
localAudio.preload = 'metadata';
localAudio.addEventListener('mariana-speech-bypass', () => {
  if (audio === localAudio) el('voice-note').textContent = 'Voice processing stopped. Playing the original audio.';
});
let audio = dryAudio;
// Keep independent activity sources so one ending cannot release another's duck.
(() => {
  const inputs = new Set();
  const outputs = [dryAudio, localAudio, localPicture].filter(Boolean);
  const base = new Map();
  let level = 1, animation;
  window.MarianaInputActivity = (key, active) => {
    const before = inputs.size > 0;
    if (active) inputs.add(key); else inputs.delete(key);
    if (before === (inputs.size > 0)) return;
    if (!base.size) for (const item of outputs) base.set(item,item.volume);
    const start = performance.now(), from = level, to = inputs.size ? .25 : 1;
    const length = to < from ? 140 : 480;
    cancelAnimationFrame(animation);
    if (window.MarianaNativeShell === 'ios') void window.MarianaSpeech?.duck?.(localAudio,to,length);
    const tick = time => {
      const fraction = Math.max(0,Math.min(1,(time-start)/length));
      level = from + (to-from)*fraction;
      for (const item of outputs) {
        if (item === localAudio && window.MarianaNativeShell === 'ios') continue;
        if (Number.isFinite(base.get(item))) item.volume = Math.min(1,base.get(item)*level);
      }
      if (fraction < 1) animation = requestAnimationFrame(tick);
      else if (to === 1) base.clear();
    };
    animation = requestAnimationFrame(tick);
  };
})();
let toneRequest = 0;
function mediaEvent(event, handler) {
  for (const player of [dryAudio, localAudio, localPicture].filter(Boolean)) player.addEventListener(event, () => {
    if (player === audio) handler();
  });
}
async function voiceMode() {
  const item = current;
  if (!item || item.url || audio !== localAudio || !window.MarianaSpeech) return;
  const mode = item.voiceMode || 'off';
  const applied = await window.MarianaSpeech.setLevel(localAudio, mode);
  if (current === item && (item.voiceMode || 'off') === mode)
    el('voice-note').textContent = applied ? 'Softening applies to this local file.' : 'This browser plays this file without voice processing.';
}
const prefsKey = window.MarianaProfiles?.key('mariana.web-player.1') ?? 'mariana.web-player.1';
let saved = {};
try { saved = JSON.parse(localStorage.getItem(prefsKey) || '{}') || {}; } catch {}
const picture = localPicture && window.MarianaVideo?.mount(el, saved.pictureFilter, effect => {
  saved.pictureFilter = effect;
  persist();
});
const queue = Array.isArray(saved.queue) ? saved.queue : [];
const library = window.MarianaWorkspace.makeLibrary(saved, queue);
let current = null;
const lyricView = globalThis.MarianaListeningLyrics?.mount({audio:() => audio, item:() => current});
const recordingCanvas = window.MarianaRecordingCanvas?.mount(el, storedFile, () => !audio.paused && !audio.ended);
const effectStudio = window.MarianaEffects.mount(el, localAudio, () => current);
const micStudio = globalThis.MarianaMic?.mount(el);
const showTranscript = window.MarianaTranscripts.mount(el, seek, () => current);
let objectURL = '';
let generation = 0;
let sleepTimer;
let statusTimer;
let lastSavedSecond = -1;
let feedBusy = false;
const memoryFiles = new Map();
const karaoke = window.MarianaKaraoke.mount({
  el, active:() => current, media:() => audio, seek, store:storedFile,
  getFile:item => memoryFiles.get(item.id) || storedFile('get', item.id),
  async replaceMix(item, blob) {
    if (current !== item || audio !== localAudio || !blob) throw Error('The selected local recording changed.');
    const position = audio.currentTime || 0, playing = !audio.paused, rate = audio.playbackRate;
    const previous = objectURL;
    objectURL = URL.createObjectURL(blob); audio.pause();
    item.pos = position; audio.src = objectURL; audio.playbackRate = rate;
    if (previous) URL.revokeObjectURL(previous);
    if (playing) await play();
  },
  async playDemo(key, file) {
    const before = generation;
    const stored = await storedFile('put', key, file);
    if (before !== generation) throw Error('A newer selection took precedence.');
    if (!stored) memoryFiles.set(key, file);
    let sample = queue.find(item => item.id === key);
    if (!sample) {
      sample = {id:key, title:'Practice duet', by:'Mariana · Alto and Tenor', marks:[], pos:0};
      queue.push(sample);
    }
    sample.pos = 0;
    if (sample === current && Number.isFinite(audio.duration)) seek(0);
    await select(sample, true);
  },
});
function status(message) {
  const feedback = el('status');
  feedback.textContent = message;
  clearTimeout(statusTimer);
  if (message) statusTimer = setTimeout(() => { feedback.textContent = ''; }, 9000);
}
function persist() {
  saved.queue = queue.filter(item => !item.tabOnly);
  saved.library = library.rows.filter(item => !item.tabOnly);
  try { localStorage.setItem(prefsKey, JSON.stringify(saved)); }
  catch { status('Browser storage is unavailable. This session will still play.'); }
}
function time(seconds) {
  if (!Number.isFinite(seconds)) return '—';
  const s = Math.max(0, Math.floor(seconds));
  return s >= 3600 ? [Math.floor(s / 3600), String(Math.floor(s / 60) % 60).padStart(2, '0'), String(s % 60).padStart(2, '0')].join(':') :
    Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
}
function id() { return globalThis.crypto?.randomUUID?.() || (Date.now().toString(36) + Math.random().toString(36).slice(2)); }
const fileDB = new Promise(resolve => {
  try {
    const request = indexedDB.open(window.MarianaProfiles?.key('mariana-web-audio') ?? 'mariana-web-audio', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('files');
    request.onsuccess = () => resolve(request.result);
    request.onerror = request.onblocked = () => resolve(null);
  } catch { resolve(null); }
});
async function storedFile(action, key, value) {
  const db = await fileDB;
  if (!db) return null;
  return new Promise(resolve => {
    const tx = db.transaction('files', action === 'get' ? 'readonly' : 'readwrite');
    const store = tx.objectStore('files');
    const op = action === 'put' ? store.put(value, key) : store[action](key);
    tx.oncomplete = () => resolve(action === 'get' ? op.result : true);
    tx.onerror = tx.onabort = () => resolve(null);
  });
}
function button(label, handler, name) {
  const b = document.createElement('button');
  b.type = 'button'; b.textContent = label; b.addEventListener('click', handler);
  if (name) b.setAttribute('aria-label', name);
  return b;
}
const workspace = window.MarianaWorkspace.mount({
  list: library.view,
  play: item => useLibraryItem(item, true),
  queue: item => useLibraryItem(item, false),
  remove: forgetLibraryItem,
});
el('native-navigation').onclick = () => {
  workspace.open('settings');
  el('native-link-title').parentElement.open = true;
};
function advisoryTitle(item) {
  return item && window.MarianaFeedLabels.labeledTitle(item);
}
function drawQueue() {
  el('queue').replaceChildren();
  el('empty').hidden = queue.length > 0;
  el('dock-title').textContent = advisoryTitle(current) || 'Nothing playing';
  for (const [i, item] of queue.entries()) {
    const li = document.createElement('li');
    const pick = button((i + 1) + '. ' + advisoryTitle(item), () => select(item, true));
    pick.className = 'item'; pick.title = item.title; pick.setAttribute('aria-current', String(current === item));
    li.append(pick, button('Remove', () => remove(item), 'Remove ' + item.title)); el('queue').append(li);
  }
}
function drawMarks() {
  el('marks').replaceChildren();
  for (const pos of current?.marks || []) {
    const li = document.createElement('li');
    li.append(button('Go to ' + time(pos), () => seek(pos)), button('Remove', () => {
      current.marks = current.marks.filter(x => x !== pos); persist(); drawMarks();
    }, 'Remove bookmark at ' + time(pos)));
    el('marks').append(li);
  }
}
const clipStudio = globalThis.MarianaClips.mount(el, () => ({item:current, duration:audio.readyState >= 1 ? audio.duration : NaN, position:audio.currentTime}),
  item => memoryFiles.get(item.id) || storedFile('get', item.id), () => { audio.pause(); djStudio?.pause(); strudelStudio?.stopPreview(); });
const djStudio = globalThis.MarianaDJ?.mount(el, () => {
  const item = current;
  if (!item || item.url) throw Error('Select a local file or generated tone in the queue first.');
  return memoryFiles.get(item.id) || storedFile('get', item.id);
}, () => { audio.pause(); clipStudio.stopPreview(); strudelStudio?.stopPreview(); }, {
  listLocal: () => library.rows.slice(),
  getLocal: key => memoryFiles.get(key) || storedFile('get', key),
  focusStudio: () => {
    if (document.body.dataset.mode === 'flow' && document.body.dataset.commandOpen === 'true') showCommands(false);
  },
});
const strudelStudio = globalThis.MarianaStrudel.mount(el, async file => {
  const key = id();
  const stored = await storedFile('put', key, file);
  if (!stored) memoryFiles.set(key, file);
  await append([{id:key,title:file.name,by:'Strudel pattern'}]);
  return stored ? 'Pattern added to the queue.' : 'Pattern added for this session. Device storage is unavailable.';
}, () => { audio.pause(); clipStudio.stopPreview(); djStudio?.pause(); }, frame => {
  const {mode, workspace, commandOpen} = document.body.dataset;
  if (mode !== 'flow' || workspace !== 'studio' || !frame?.isConnected) return;
  if (commandOpen === 'true') showCommands(false);
  frame.scrollIntoView({block:'center'});
  frame.focus({preventScroll:true});
});
function updateTime() {
  clipStudio.sync();
  const d = audio.duration;
  if (el('seek').dataset.preview === String(generation)) { karaoke.tick(); return; }
  el('elapsed').textContent = time(audio.currentTime); el('duration').textContent = time(d);
  el('seek').disabled = !Number.isFinite(d) || d <= 0;
  el('seek').value = d > 0 ? 100 * audio.currentTime / d : 0;
  karaoke.tick();
}
function seek(value) {
  if (!Number.isFinite(audio.duration)) return status('Seeking requires a finite recording.');
  audio.currentTime = Math.min(audio.duration, Math.max(0, value)); updateTime();
}
async function play() {
  if (!current) { if (queue.length) return select(queue[0], true); return status('Add an audio file or URL first.'); }
  if (!audio.getAttribute('src')) return select(current, true);
  try { const started = audio.play(); void voiceMode().catch(() => status('Voice processing unavailable in this browser.')); await started; } catch (err) { if (err.name !== 'AbortError') status('Playback could not start. Check the file, codec or URL, then press Play.'); }
}
function rememberPosition() {
  if (current && audio.readyState >= 1) { current.pos = audio.ended ? 0 : audio.currentTime; persist(); }
}
async function select(item, autoplay, pictureMode='auto') {
  engagement.reset();
  const seq = ++generation; rememberPosition(); current = null; audio.pause();
  audio.removeAttribute('src'); audio.load();
  engagement.update();
  if (objectURL) URL.revokeObjectURL(objectURL);
  objectURL = ''; lastSavedSecond = -1; current = item; showTranscript(item);
  void recordingCanvas?.select(item);
  audio = item && !item.url ? localAudio : dryAudio;
  picture?.show(false);
  lyricView?.change();
  void karaoke.change(item);
  el('voice').disabled = !item || Boolean(item.url);
  el('voice').value = item?.voiceMode || 'off';
  el('voice-note').textContent = item?.url ? 'Online streams use the original audio.' : 'Available for local files.';
  saved.selected = item?.id || ''; persist();
  el('title').textContent = advisoryTitle(item) || 'Choose something to play'; el('kind').textContent = item?.by || 'Music, podcasts & audiobooks';
  el('play').disabled = !item; el('play').textContent = 'Play'; el('play').dataset.glyph = 'play'; updateTime(); drawQueue(); drawMarks();
  if ('mediaSession' in navigator && typeof MediaMetadata !== 'undefined') navigator.mediaSession.metadata = item ? new MediaMetadata({title:item.title, artist:item.by}) : null;
  if (!item) return;
  let src = item.url;
  if (src) {
    try { src = checkURL(src); }
    catch { return status('This saved media URL is invalid. Remove it and add it again.'); }
  }
  if (!src) {
    const file = memoryFiles.get(item.id) || await storedFile('get', item.id);
    if (seq !== generation) return;
    if (!file) return status('The saved file is unavailable. Remove it and add it again.');
    if (item.video === undefined && window.MarianaVideo?.isVideo(file)) {
      item.video = true; item.by = 'Local video'; el('kind').textContent = item.by; persist();
    }
    objectURL = URL.createObjectURL(file); src = objectURL;
  }
  if ((item.video || pictureMode === 'video') && localPicture && picture) {
    audio = localPicture;
    picture.show(pictureMode !== 'audio');
    el('voice').disabled = true;
    el('voice-note').textContent = 'The picture player uses the original audio track.';
  }
  audio.src = src; audio.playbackRate = Number(el('rate').value);
  if (autoplay) await play();
}
function move(step) {
  const index = current ? queue.indexOf(current) + step : 0;
  if (index >= 0 && index < queue.length) return select(queue[index], true);
  status(step > 0 ? 'End of queue.' : 'Start of queue.');
}
async function remove(item) {
  const i = queue.indexOf(item);
  if (i < 0) return;
  const playing = !audio.paused; queue.splice(i, 1);
  if (current === item) await select(queue[i] || queue[i - 1] || null, playing);
  if (!library.rows.some(row => row.id === item.id)) {
    memoryFiles.delete(item.id);
    if (!item.url) await storedFile('delete', item.id);
    await karaoke.forget(item.id);
    await recordingCanvas?.forget(item.id);
  }
  persist(); drawQueue();
}
for (const event of ['playing', 'waiting', 'pause', 'ended', 'error']) {
  mediaEvent(event, () => { if (event === 'waiting' || event === 'error') recordingCanvas?.suspend(); else recordingCanvas?.sync(); });
}
mediaEvent('loadedmetadata', () => {
  if (audio === localPicture && audio.videoWidth === 0) {
    picture?.show(false);
    status('This file has an audio track only.');
  }
  if (current?.pos > 0 && Number.isFinite(audio.duration)) seek(Math.min(current.pos, Math.max(0, audio.duration - 0.15)));
  updateTime();
});
mediaEvent('timeupdate', () => {
  updateTime(); const second = Math.floor(audio.currentTime / 5);
  if (!audio.paused && second !== lastSavedSecond) { lastSavedSecond = second; rememberPosition(); }
});
const historyKey = prefsKey + '.listening-history';
function browserPlays() {
  try { const rows = JSON.parse(localStorage.getItem(historyKey) || '[]'); return Array.isArray(rows) ? rows : []; }
  catch { return []; }
}
let recordedGeneration = -1;
let sessionPlays = [];
/* The browser-only player owns its own profile. Retain the existing history policy. */
const engagement = (() => {
  let row, position, mark, rate, savedAt, active = false;
  const scratch = new Map();
  const peakKey = () => prefsKey + '.seek-peaks.' + current.id;
  function peaks() {
    if (!current) return {};
    if (scratch.has(current.id)) return scratch.get(current.id);
    if (!current.tabOnly) {
      try { return JSON.parse(localStorage.getItem(peakKey())) || {}; } catch { /* No saved bins. */ }
    }
    return {};
  }
  function sample(flush = false) {
    const now = performance.now();
    if (row && active && current?.id === row.item.id && !audio.seeking) {
      const delta = Math.min((now-mark)/1000, (audio.currentTime-position)/rate);
      if (Number.isFinite(delta) && delta > 0) row.seconds += delta;
    }
    mark = now; position = audio.currentTime; rate = audio.playbackRate || 1;
    if (!row || (!flush && now-savedAt < 4000)) return;
    savedAt = now;
    if (sessionPlays.includes(row)) return;
    const history = browserPlays();
    const stored = history.find(item => item.key === row.key);
    if (!stored) return;
    stored.seconds = row.seconds;
    try { localStorage.setItem(historyKey,JSON.stringify(history)); }
    catch { if (current) status('Browser storage is full. Listening time may be incomplete.'); }
  }
  function page({media_id,offset}) {
    sample(true);
    const entries = allBrowserPlays().filter(r=>r.item.id===media_id && Number.isFinite(r.seconds));
    const bin_seconds = Math.max(1, (audio.duration || 0)/120);
    const values = Object.entries(peaks()).filter(([i,n])=>Number.isInteger(+i)&&+i>=0&&+i<120&&Number.isFinite(n)&&n>0);
    const max = Math.log1p(Math.max(1,...values.map(([,n])=>n)));
    return {count:entries.length,seconds:entries.reduce((sum,r)=>sum+r.seconds,0),capture:Boolean(saved.trackPeaks),
      plays:entries.slice(offset,offset+20).map(r=>({started:r.at/1000,seconds:r.seconds})),
      bin_seconds,bins:values.map(([i,n])=>({start_seconds:+i*bin_seconds,end_seconds:(+i+1)*bin_seconds,
        seek_destinations:n,intensity:Math.log1p(n)/max}))};
  }
  const tools = globalThis.MarianaListeningTools?.(el('seek'),time,page,{portable:true,prefix:prefsKey,
    art:{
      load:async key => globalThis.MarianaArt.localCover(memoryFiles.get(key) || await storedFile('get',key)),
      transport:kind => el(kind === 'toggle' ? 'play' : kind).click(),
      seek:sec => deliberate(sec,true),
    },
  });
  tools?.share(true);
  function update() {
    const duration = audio.duration, seekable = Number.isFinite(duration) && duration > 0;
    el('browser-replay').disabled = !current || !seekable;
    let chapters = Array.isArray(current?.chapters) ? current.chapters : [];
    for (const track of Array.from(audio.textTracks || [])) {
      if (track.kind !== 'chapters') continue;
      if (track.mode === 'disabled') track.mode = 'hidden';
      if (track.cues?.length) { chapters = Array.from(track.cues); break; }
    }
    const chapter_markers = chapters.map((m,i)=>({start_time:m.start_time ?? m.startTime ?? m.start,
      end_time:m.end_time ?? m.endTime ?? m.end ?? chapters[i+1]?.start_time ?? chapters[i+1]?.start ?? duration,
      title:m.title || m.text || 'Chapter '+(i+1)}));
    tools?.update({media_id:current?.id,occurrence:generation,chapter_markers,
      key:current && !current.url ? current.id : null,temporary:current?.tabOnly,title:current?.title,artist:current?.by,
      state:audio.paused ? 'paused':'playing',position_seconds:audio.currentTime,
      queue_position:queue.indexOf(current)+1,queue_count:queue.length,
      seekable,duration_seconds:seekable ? duration : null});
  }
  function stop() { sample(true); active = false; }
  function resume() { active = false; sample(); active = !!row && !audio.paused && !audio.seeking; }
  for (const event of ['pause','waiting','ended','error','seeking','emptied']) mediaEvent(event,stop);
  mediaEvent('playing',resume);
  mediaEvent('seeked',()=>{ if (audio.readyState >= 3) resume(); });
  mediaEvent('timeupdate',()=>sample());
  mediaEvent('ratechange',()=>sample());
  for (const event of ['timeupdate','pause','play']) mediaEvent(event,update);
  mediaEvent('durationchange',update);
  mediaEvent('loadedmetadata',update);
  window.addEventListener('pagehide',stop);
  window.addEventListener('pageshow',()=>{ if (!audio.paused) resume(); });
  function deliberate(value, snap=false) {
    if (!current || !Number.isFinite(audio.duration) || !(audio.duration>0)) return seek(value);
    const t = Math.max(0, Math.min(audio.duration,snap ? tools?.snap(value) ?? value : value));
    stop();
    seek(t);
    if (!saved.trackPeaks) return;
    const data = peaks();
    const index = Math.max(0,Math.ceil(audio.duration / Math.max(1,audio.duration/120))-1);
    const i = Math.min(index,Math.floor(t / Math.max(1,audio.duration/120)));
    data[i] = (Number(data[i])||0)+1;
    if (current.tabOnly) scratch.set(current.id,data);
    else { try { localStorage.setItem(peakKey(),JSON.stringify(data)); } catch { scratch.set(current.id,data); } }
    void tools?.refresh();
  }
  return {
    update, deliberate,
    reset(){ stop(); row = null; },
    start(entry){ row=entry; savedAt=performance.now(); resume(); update(); void tools?.refresh(); },
    report(){ sample(true); return allBrowserPlays().filter(r=>r.item.id===current?.id&&Number.isFinite(r.seconds)); },
    hotspots(arg){
      if (arg==='enable'||arg==='disable') { saved.trackPeaks=arg==='enable'; persist(); void tools?.refresh(); }
      return saved.trackPeaks ? 'Seek tracking enabled.' : 'Seek tracking off. Run hotspots enable to record peaks.';
    },
  };
})();

function allBrowserPlays() { return [...sessionPlays, ...browserPlays()].sort((a,b) => b.at-a.at); }
async function replayBrowserEntry(key) {
  const row = allBrowserPlays().find(entry => entry.key === key);
  if (!row) throw Error('This listening history entry is unavailable.');
  let item = queue.find(entry => entry.id === row.item.id);
  if (!item) {
    item = {...row.item, pos:0, marks:[]};
    if (item.url) checkURL(item.url);
    else if (!(memoryFiles.get(item.id) || await storedFile('get',item.id)))
      throw Error('Import the local file again to play it.');
    queue.push(item); persist(); drawQueue();
  }
  await select(item,true);
}
const historyView = globalThis.MarianaListeningHistory?.mount(el('browser-listening-history'),(_, offset) => {
  const rows = allBrowserPlays();
  return {more:rows.length > offset+40, rows:rows.slice(offset,offset+40).map(row => ({
    key:row.key,title:row.item.title,detail:[row.item.by,new Date(row.at).toLocaleString(),Number.isFinite(row.seconds) ? time(row.seconds)+" listened" : null].filter(Boolean).join(' · '),playable:true,
  }))};
}, replayBrowserEntry);
mediaEvent('playing', () => {
  if (!current || recordedGeneration === generation) return;
  recordedGeneration = generation;
  const {id:mediaId,title,by,url,video,spoken,tabOnly} = current;
  const row = {key:id(), at:Date.now(), seconds:0, item:{id:mediaId,title,by,url,video,spoken,tabOnly}};
  if (tabOnly) sessionPlays.unshift(row);
  else {
    try {localStorage.setItem(historyKey,JSON.stringify([row,...browserPlays()].slice(0,2000)));}
    catch {sessionPlays.unshift(row);}
  }
  engagement.start(row);
  historyView?.refresh();
});
mediaEvent('play', () => { djStudio?.pause(); clipStudio.stopPreview(); strudelStudio.stopPreview(); el('play').textContent = 'Pause'; el('play').dataset.glyph = 'pause'; if ('mediaSession' in navigator) navigator.mediaSession.playbackState = 'playing'; });
mediaEvent('pause', () => { el('play').textContent = 'Play'; el('play').dataset.glyph = 'play'; if ('mediaSession' in navigator) navigator.mediaSession.playbackState = 'paused'; rememberPosition(); });
mediaEvent('ended', () => { recordedGeneration = -1; rememberPosition(); move(1); });
mediaEvent('error', () => {
  if (!audio.getAttribute('src')) return;
  if (audio === localPicture) {
    const message = current?.url
      ? 'The browser could not read this video URL or decode its format.'
      : 'The browser could not decode this local video. An MP4 with H.264 video or WebM with VP9 video may play on this device.';
    status(message);
    el('local-picture-notice').textContent = message;
  } else status('This source could not be played. Check the media URL and browser codec support.');
});
window.addEventListener('pagehide', rememberPosition);
function checkURL(value) {
  const u = new URL(value);
  if (!['https:','http:'].includes(u.protocol) || u.username || u.password) throw Error('Use an HTTP(S) media URL without embedded credentials.');
  return u.href;
}
async function append(items) {
  const urls = new Set(queue.map(x => x.url).filter(Boolean)); let count = 0;
  for (const item of items) {
    if (item.url && urls.has(item.url)) {
      // A previously queued direct link can gain transcript metadata from its feed.
      const existing = queue.find(row => row.url === item.url);
      if (existing && item.transcripts?.length && JSON.stringify(item.transcripts) !== JSON.stringify(existing.transcripts)) {
        existing.transcripts = item.transcripts;
        if (existing === current) showTranscript(existing);
      }
      if (existing && item.publisherAdvisory !== undefined) {
        existing.publisherAdvisory = item.publisherAdvisory;
        if (existing === current) el('title').textContent = advisoryTitle(existing);
      }
      continue;
    }
    if (item.url) urls.add(item.url);
    queue.push({...item, id:item.id || id(), marks:[], pos:0}); count++;
  }
  persist(); drawQueue(); if (!current && queue.length) await select(queue[0], false);
  return count;
}
function linkTitle(url) { const u = new URL(url); try { return decodeURIComponent(u.pathname.split('/').pop()) || u.hostname; } catch { return u.hostname; } }
async function addLink(url, feed) {
  url = checkURL(url);
  if (!feed) {
    const title = linkTitle(url), video = window.MarianaVideo?.isVideo({name:title});
    const count = await append([{url, title, by:new URL(url).hostname, video}]);
    return count ? 'Added to queue.' : 'Already in queue.';
  }
  if (feedBusy) return 'A feed is already loading.';
  feedBusy = true;
  const abort = new AbortController(), timer = setTimeout(() => abort.abort(), 15000);
  try {
    const r = await fetch(url, {signal:abort.signal, credentials:'omit', referrerPolicy:'no-referrer'});
    if (!r.ok) throw Error('Feed returned HTTP ' + r.status);
    const doc = new DOMParser().parseFromString(await r.text(), 'application/xml');
    if (doc.querySelector('parsererror')) throw Error('This URL did not return a valid feed.');
    const by = doc.querySelector('channel > title, feed > title')?.textContent || new URL(url).hostname;
    const items = [];
    for (const node of doc.querySelectorAll('item, entry')) {
      const en = node.querySelector('enclosure[url], link[rel="enclosure"][href]');
      if (!en) continue;
      try {
        const href = checkURL(new URL(en.getAttribute('url') || en.getAttribute('href'), r.url || url).href);
        items.push({url:href,title:node.querySelector('title')?.textContent || linkTitle(href),by,
          spoken:true, publisherAdvisory:window.MarianaFeedLabels.fromEpisode(node),
          transcripts:window.MarianaTranscripts.fromEpisode(node, r.url || url)});
      } catch {}
      if (items.length >= 100) break;
    }
    if (!items.length) return 'No playable enclosures in this feed.';
    return 'Added ' + await append(items) + ' episode(s).';
  } catch (err) {
    if (err instanceof TypeError) throw Error('Feed unavailable. Its host must allow browser RSS access. A direct episode audio URL may still play.');
    throw err;
  } finally { clearTimeout(timer); feedBusy = false; }
}
async function useLibraryItem(item, playNow) {
  if (!library.rows.includes(item)) return;
  if (!(memoryFiles.get(item.id) || await storedFile('get', item.id))) {
    status('This file is no longer stored. Import it again to play it.');
    return;
  }
  if (!library.rows.includes(item)) return;
  let queued = queue.find(entry => entry.id === item.id);
  if (!queued) {
    queued = {...item, marks:[], pos:0};
    queue.push(queued);
    persist(); drawQueue();
  }
  if (playNow) await select(queued, true);
  else status('In your queue: ' + item.title);
}

const forwarding = globalThis.MarianaForwarding.create({
  key:window.MarianaProfiles?.key('mariana.forwarding.v1') ?? 'mariana.forwarding.v1',
  storage:()=>localStorage, locks:navigator.locks, library:()=>library.rows, announce:transcript,
  showDiagram(start, model) {
    mode('flow');
    workspace.open('library');
    el('forward-start').value = start || '';
    el('forward-panel').open = true;
    renderForwardGraph(model);
    el('forward-diagram').focus();
  },
  async play(target) {
    if (target.startsWith('library:')) {
      const item = library.rows.find(row => row.id === target.slice(8));
      if (!item) throw Error('The forwarding destination is missing from this library.');
      await useLibraryItem(item, true);
      return;
    }
    const item = {url:target, title:linkTitle(target), by:new URL(target).hostname};
    await append([item]);
    await select(queue.find(row => row.url === target), true);
  },
});
function renderForwardGraph(model) {
  globalThis.MarianaForwardGraph.render(el('forward-diagram'), model);
  el('forward-graph').textContent = model.text;
}
function drawForwardGraph() {
  try {
    renderForwardGraph(forwarding.diagram(el('forward-start').value.trim()));
  } catch (error) {
    el('forward-diagram').replaceChildren();
    el('forward-graph').textContent = error.message;
  }
}
el('forward-view').onsubmit = event => { event.preventDefault(); void drawForwardGraph(); };
el('forward-panel').ontoggle = () => { if (el('forward-panel').open) void drawForwardGraph(); };
window.addEventListener('storage', event => {
  if (el('forward-panel').open && (event.key === null || event.key === forwarding.key)) void drawForwardGraph();
});

async function forgetLibraryItem(item) {
  const index = library.rows.indexOf(item);
  if (index < 0) return;
  library.rows.splice(index, 1);
  if (!queue.some(entry => entry.id === item.id)) {
    memoryFiles.delete(item.id);
    await storedFile('delete', item.id);
    await recordingCanvas?.forget(item.id);
  }
  persist(); workspace.render(); djStudio?.refreshLibrary?.(); status('Removed from library: ' + item.title);
}

function mediaFile(file) {
  return /^(audio|video)\//.test(file.type) ||
    /\.(aac|aiff?|ape|avi|flac|m4[abv]|mkv|mov|mp[234]|ogg|opus|wav|webm|wma)$/i.test(file.name);
}

async function importFiles(files) {
  const playable = files.filter(mediaFile).map(file => ({file}));
  for (const pack of files.filter(file => /\.zip$/i.test(file.name))) {
    for (const sample of await window.MarianaSoundbank.readSamplePack(pack)) {
      playable.push({file:sample.file, sample});
    }
  }
  if (!playable.length) { status('No supported media files or studio packs were selected.'); return; }
  let temporary = 0;
  let imported = 0;
  const existing = new Set(library.rows.map(item => item.id));
  for (const {file, sample} of playable) {
    const key = sample ? 'studio-' + sample.id : id();
    if (existing.has(key)) continue;
    const video = !sample && Boolean(window.MarianaVideo?.isVideo(file));
    const stored = await storedFile('put', key, file);
    if (!stored) { memoryFiles.set(key, file); temporary++; }
    const by = sample ? [sample.kind, ...sample.tags].join(' · ') : video ? 'Local video' : 'Local audio';
    library.rows.push({id:key, title:sample?.name || file.name, by, video, tabOnly:!stored});
    existing.add(key);
    imported++;
  }
  persist(); workspace.render(); djStudio?.refreshLibrary?.();
  status(imported ? 'Imported ' + imported + (imported === 1 ? ' file' : ' files') +
    (temporary ? '. ' + temporary + ' available for this tab only.' : '.') : 'These samples are already in your library.');
}
for (const input of [el('files'), el('library-folder')]) input.onchange = async () => {
  const files = [...input.files];
  input.value = '';
  try { await importFiles(files); } catch (error) { status(error.message || 'Could not import these files.'); }
};
el('add-url').onsubmit = async event => { event.preventDefault();
  try { status(await addLink(el('url').value.trim(), el('source-kind').value === 'feed')); el('url').value = ''; }
  catch (err) { status(err.message); }
};
el('seek').oninput = () => {
  if (Number.isFinite(audio.duration)) {
    el('seek').dataset.preview = String(generation);
    el('elapsed').textContent = time(audio.duration * Number(el('seek').value) / 100);
  }
};
el('seek').onchange = () => {
  const slider = el('seek'), token = slider.dataset.preview;
  delete slider.dataset.preview;
  if (token === String(generation) && Number.isFinite(audio.duration))
    engagement.deliberate(audio.duration * Number(slider.value) / 100,true);
};
el('seek').addEventListener('pointercancel', () => { delete el('seek').dataset.preview; updateTime(); });
el('browser-replay').onclick = () => { if (current && Number.isFinite(audio.duration)) { seek(0); void play(); } };
el('rew').onclick = () => engagement.deliberate(audio.currentTime - 15);
el('fwd').onclick = () => engagement.deliberate(audio.currentTime + 30);
el('play').onclick = () => audio.paused ? play() : audio.pause();
el('previous').onclick = () => move(-1);
el('next').onclick = () => move(1);
el('rate').value = saved.rate || '1';
if (!el('rate').value) el('rate').value = '1';
el('voice').onchange = async () => {
  if (!current || current.url) return;
  current.voiceMode = el('voice').value; persist();
  try { await voiceMode(); } catch { status('This browser plays this file without voice processing.'); }
};
el('rate').onchange = () => { audio.playbackRate = Number(el('rate').value); saved.rate = el('rate').value; persist(); };
el('sleep').onchange = () => {
  clearTimeout(sleepTimer); const minutes = Number(el('sleep').value);
  if (minutes) sleepTimer = setTimeout(() => { audio.pause(); el('sleep').value = '0'; status('Sleep timer ended.'); }, minutes * 60000);
  status(minutes ? 'Playback will pause in ' + minutes + ' minutes.' : 'Sleep timer off.');
};
el('bookmark').onclick = () => {
  if (!current || audio.readyState < 1) return status('Load a recording to add a bookmark.');
  const pos = Math.floor(audio.currentTime);
  current.marks = [...new Set([...(current.marks || []), pos])].sort((a,b) => a-b);
  persist(); drawMarks(); status('Bookmarked ' + time(pos));
};
if ('mediaSession' in navigator) {
  const actions = {play, pause:() => audio.pause(), nexttrack:() => move(1), previoustrack:() => move(-1),
    seekto:e => seek(e.seekTime), seekbackward:e => seek(audio.currentTime - (e.seekOffset || 15)), seekforward:e => seek(audio.currentTime + (e.seekOffset || 30))};
  for (const [action, handler] of Object.entries(actions)) { try { navigator.mediaSession.setActionHandler(action,handler); } catch {} }
}
function mode(value, remember = true) {
  document.body.dataset.mode = value;
  document.body.dataset.commandOpen = 'false';
  el('flow-command').setAttribute('aria-expanded','false');
  for (const btn of document.querySelectorAll('.top nav button[data-mode]')) btn.setAttribute('aria-pressed', String(btn.dataset.mode === value));
  if (remember) { saved.viewMode = value; persist(); }
}
for (const btn of document.querySelectorAll('.top nav button[data-mode]')) btn.onclick = () => mode(btn.dataset.mode);
function themeCommand(args) {
  const key = saved.theme;
  const op = args[0]?.toLowerCase();
  if (!args.length || op === 'current' || op === 'status') return key;
  if (op === 'list' || op === 'ls') return Object.keys(window.MARIANA_THEMES).join(', ');
  if (args.length === 1 && Object.hasOwn(window.MARIANA_THEMES, op)) {
    applyTheme(op);
    return saved.theme;
  }
  if (op === 'reset' && args.length === 1) {
    if (saved.overrides) delete saved.overrides[key];
    applyTheme(key);
    return 'Preset colors restored';
  }
  const preset = window.MARIANA_THEMES[key];
  const entries = ['chrome','terminal'].flatMap(group => Object.entries(preset[group] || {}).map(([name, color]) => ({
    token: group + '.' + name, field: group === 'chrome' ? name : group + '.' + name, color,
  })));
  if (op === 'colors') return entries.map(({token, field, color}) =>
    token + ' ' + (saved.overrides?.[key]?.[field] || color)).join('\n');
  const entry = entries.find(row => row.token.toLowerCase() === args[1]?.toLowerCase());
  if (op !== 'color' || args.length !== 3 || !entry || !/^#[0-9a-f]{6}([0-9a-f]{2})?$/i.test(args[2]))
    throw Error('Use theme colors, theme color TOKEN #RRGGBB, theme reset or theme NAME.');
  saved.overrides = saved.overrides || {};
  saved.overrides[key] = saved.overrides[key] || {};
  saved.overrides[key][entry.field] = args[2];
  applyTheme(key);
  return entry.token + ' ' + args[2];
}
function applyTheme(key) {
  const preset = window.MARIANA_THEMES[key]; if (!preset) return false;
  document.body.dataset.preset = key;
  const terminal = {...preset.terminal};
  for (const name of Object.keys(terminal)) {
    terminal[name] = saved.overrides?.[key]?.['terminal.' + name] || terminal[name];
  }
  globalThis.MarianaTerminalTranscript?.setPalette?.(terminal);
  saved.theme = key; el('theme').value = key; el('colors').replaceChildren();
  for (const [name, defaultColor] of Object.entries(preset.chrome)) {
    const label = document.createElement('label'), input = document.createElement('input');
    const color = saved.overrides?.[key]?.[name] || defaultColor;
    document.documentElement.style.setProperty('--'+name,color);
    label.textContent = name; input.type = 'color';
    if (/^#[a-f0-9]{6}(?:[a-f0-9]{2})?$/i.test(color)) input.value = color.slice(0,7);
    input.oninput = () => {
      saved.overrides = saved.overrides || {}; saved.overrides[key] = saved.overrides[key] || {}; saved.overrides[key][name] = input.value;
      document.documentElement.style.setProperty('--'+name,input.value); persist();
    };
    label.append(input); el('colors').append(label);
  }
  persist(); return true;
}
for (const [key,t] of Object.entries(window.MARIANA_THEMES)) el('theme').add(new Option(t.name,key));
el('theme').onchange = () => applyTheme(el('theme').value);
el('reset').onclick = () => { if (saved.overrides) delete saved.overrides[saved.theme]; applyTheme(saved.theme); };
function transcript(line) {
  const out = el('transcript');
  out.textContent = (out.textContent + '\n' + line).slice(-9000);
  out.scrollTop = out.scrollHeight;
  browserTerminal?.write(line);
}
async function command(text) {
  const [cmd='', ...args] = globalThis.MarianaCommandMatch.parse(text,globalThis.MarianaPortableGrammar), arg=args.join(' ');
  const area = ({accounts:'settings', profile:'settings', theme:'settings', fx:'studio', dj:'studio',
    karaoke:'studio', lyrics:'studio', clip:'studio', speech:'studio', strudel:'studio', voice:'rooms', jam:'rooms',
    wall:'rooms', sources:'home', podbean:'discover', librivox:'discover', lv:'discover', libri:'discover', home:'home',
    files:'library', library:'library', queue:'library', native:'settings'})[cmd.toLowerCase()];
  if (area && document.body.dataset.mode === 'flow') {
    const target = args[0]?.toLowerCase() === 'setup' && cmd.toLowerCase() === 'accounts' ?
      ({karaoke:'studio',podcasts:'discover',audiobooks:'discover'})[args[1]?.toLowerCase()] : '';
    workspace.open(target || area);
  }
  switch (cmd.toLowerCase()) {
    case 'recall': return commandInput.manage(arg.toLowerCase() || 'status');
    case 'find': case 'f':
      if (document.body.dataset.mode !== 'flow') mode('flow', false);
      workspace.search(arg, true);
      el('library-query').focus();
      return '';
    case 'video': return picture?.command(args, audio === localPicture && (audio.readyState === 0 || audio.videoWidth > 0))
      ?? 'Picture controls are unavailable.';
    case 'strudel': return strudelStudio.command(args);
    case 'karaoke': return karaoke.command(arg);
    case 'lyrics': if (args[0]?.toLowerCase() === 'voices') return karaoke.voices(); if (lyricView && (!arg || arg === 'hide')) { lyricView.toggle(!arg); return arg ? 'Lyrics closed.' : 'Choose local lyrics for this track.'; } return 'Use lyrics voices for singer-labelled lyrics.';
    case 'streams': {
      const entries = engagement.report();
      return entries.length ? time(entries.reduce((sum,r)=>sum+r.seconds,0)) + ' total · ' + entries.length + ' timed streams\n' +
        entries.map(r => new Date(r.at).toLocaleString() + ' · ' + time(r.seconds)).join('\n') : 'No timed streams for this recording.';
    }
    case 'hotspots': return engagement.hotspots(args[0]);
    case '..': if (!current || !Number.isFinite(audio.duration)) return 'Load a finite recording first.'; seek(0); await play(); break;
    case 'history': case 'recent': case 'recents': {
      const rows = allBrowserPlays();
      if (args[0] === 'play') {
        const row = rows[Number(args[1])-1];
        if (!row) return 'Choose a number shown in listening history.';
        await replayBrowserEntry(row.key); return 'Playback requested.';
      }
      return rows.slice(0,Math.max(1,Number(args[0]) || 20)).map((r,i) =>
        (i+1)+'. '+r.item.title+' · '+new Date(r.at).toLocaleString()).join('\n') || 'No saved plays yet.';
    }
    case 'help': return '↑ ↓ recall · recall status · karaoke help · podbean help · librivox help · add URL · feed URL · native · files · library · forward help · queue · play [#|@name] · pause · stop · next · previous · seek SECONDS · speed RATE · bookmark · fx help · dj help · speech help · clip help · sources [query] · accounts · voice · jam help · wall · strudel help · tone help · theme [NAME] · flow · console';
    case 'librivox': case 'lv': case 'libri': return window.MarianaLibrivox.command(args);
    case 'podbean': return window.MarianaPodbean.command(args);
    case 'jam': return window.MarianaJams.command(args);
    case 'profile': return window.MarianaProfiles.run(args);
    case 'accounts': return window.MarianaAccounts.command(args);
    case 'sources': return window.MarianaDirectory.consoleSearch(arg);
    case 'home': if (args[0]?.toLowerCase() === 'sources') return window.MarianaDirectory.consoleSearch(args.slice(1).join(' '));
      return 'Use home sources [query] to search the culture directory.';
    case 'wall': {
      const heading = el('wall-title'); heading.focus(); heading.scrollIntoView({block:'start'});
      return 'Music wall opened. Add a post, browse a profile or exchange a wall.';
    }
    case 'soundbank':
    case 'tone': {
      const bank = cmd.toLowerCase() === 'soundbank';
      if (bank && (!args.length || args[0] === 'help')) return 'soundbank list [family] · soundbank play <table> [Hz] · soundbank export <table> · Use Import files to open a Mariana studio pack.';
      if (bank && args[0] === 'list' && args.length <= 2) return window.MarianaSoundbank.list(args[1]);
      if (bank && args[0] === 'export' && args.length === 2) {
        const url = URL.createObjectURL(window.MarianaSoundbank.table(args[1]));
        const link = document.createElement('a');
        link.href = url; link.download = args[1] + '.wav'; link.click();
        setTimeout(() => URL.revokeObjectURL(url), 30000);
        return 'Exported ' + link.download;
      }
      if (bank && (args[0] !== 'play' || args.length < 2 || args.length > 3)) throw Error('Enter soundbank help for usage.');
      if (!arg || args[0] === 'help') return window.MarianaTone.help + '\n' + window.MarianaToneProcedures.help;
      const request = ++toneRequest, before = generation;
      let rendered;
      if (bank) {
        const hz = Number(args[2] ?? 220), name = args[1];
        const file = new File([window.MarianaSoundbank.render(name, hz)], name + '.wav', {type:'audio/wav'});
        rendered = {file, title:name + ' · ' + hz + ' Hz'};
      } else if (window.MarianaToneProcedures.families.includes(args[0].toLowerCase())) {
        const plan = await window.MarianaToneProcedures.plan(args);
        if (typeof plan === 'string') return plan;
        rendered = await window.MarianaToneProcedures.render(plan, () => request === toneRequest && before === generation);
      } else {
        rendered = await window.MarianaTone.render(args);
      }
      const {file,title} = rendered;
      if (request !== toneRequest || before !== generation) return 'A newer selection took precedence.';
      const key = id();
      const stored = await storedFile('put', key, file);
      if (request !== toneRequest || before !== generation) {
        if (stored) await storedFile('delete', key);
        return 'A newer selection took precedence.';
      }
      if (!stored) memoryFiles.set(key, file);
      const item = {id:key,title,by:'Tone generator',marks:[],pos:0};
      queue.push(item); persist(); await select(item,true);
      return stored ? title : title + ' (this session only)';
    }
    case 'fx': return effectStudio.command(args);
    case 'dj': return djStudio.command(args);
    case 'speech': return micStudio?.command(args) || 'Microphone studio unavailable.';
    case 'clip': return clipStudio.command(args);
    case 'voice': window.MarianaVoice.open(); return 'Choose or create a meeting link in Voice room.';
    case 'files': el('files').click(); return 'Select media files to import.';
    case 'native':
      workspace.open('settings');
      el('native-link-title').parentElement.open = true;
      el('native-invitation-url').focus();
      return 'Run web session at the Mariana prompt and paste its invitation here.';
    case 'library': {
      const action = args[0]?.toLowerCase();
      if (!action) { el('library-query').focus(); return 'Local library opened.'; }
      if (action === 'list' || action === 'search') {
        const query = args.slice(1).join(' ');
        el('library-query').value = query;
        el('library-kind').value = 'all';
        workspace.render();
        return library.view(query).slice(0,40).map(({item,number}) => number + '. ' + item.title).join('\n') ||
          'No matching local media.';
      }
      const index = /^\d+$/.test(args[1] || '') ? Number(args[1]) : 0;
      const item = library.rows[index-1];
      if (['play','queue'].includes(action) && args.length === 2 && item) {
        await useLibraryItem(item, action === 'play'); break;
      }
      return 'Use library, library list, library search TEXT, library play NUMBER, or library queue NUMBER.';
    }
    case 'add': case 'feed': return addLink(arg, cmd.toLowerCase()==='feed');
    case 'forward': {
      const result = await forwarding.command(args);
      if (el('forward-panel').open && args[0]?.toLowerCase() !== 'viewgraph') drawForwardGraph();
      return result;
    }
    case 'queue': return queue.map((x,i)=>(i+1)+'. '+x.title).join('\n') || 'Queue empty.';
    case 'play': {
      if (args.length === 1 && args[0].startsWith('@')) return forwarding.command(['play', args[0]]);
      const flags = args.filter(token => /^--(?:video|audio|auto)$/.test(token));
      const requested = args.filter(token => !flags.includes(token));
      if (flags.length > 1 || requested.length > 1) throw Error('Use play [queue number|current] [--audio|--video|--auto].');
      const mode = flags[0]?.slice(2) || 'auto';
      if (!requested.length && !flags.length) { await play(); break; }
      if (!requested.length || requested[0].toLowerCase() === 'current') {
        if (!current) return 'Choose a queue item first.';
        if (!flags.length) { await play(); break; }
        return picture?.command([mode === 'audio' ? 'close' : 'open'], audio === localPicture && (audio.readyState === 0 || audio.videoWidth > 0))
          ?? 'Picture controls are unavailable.';
      }
      const item = queue[Number(requested[0]) - 1];
      if (!item) return 'Use play with a queue number.';
      await select(item, true, mode);
      break;
    }
    case 'pause': audio.pause(); break;
    case 'stop': audio.pause(); engagement.reset(); recordedGeneration = -1; if (Number.isFinite(audio.duration)) seek(0); rememberPosition(); break;
    case 'next': await move(1); break;
    case 'previous': await move(-1); break;
    case 'seek': if (!arg || !Number.isFinite(Number(arg))) return 'Use seek SECONDS.'; engagement.deliberate(Number(arg)); break;
    case 'speed': if (![...el('rate').options].some(o => o.value===arg)) return 'Choose an available playback speed.'; el('rate').value=arg; el('rate').onchange(); break;
    case 'bookmark': el('bookmark').click(); break;
    case 'theme': return themeCommand(args);
    case 'console': case 'flow': mode(cmd.toLowerCase()); break;
    default: return 'Unknown browser command. Type help, or run web session in native Mariana to use its full command catalog.';
  }
}
const commandInput = globalThis.MarianaCommandInput.mount({
  historyKey:prefsKey+'.command-history', input:el('cmd'), list:el('cmd-suggestions'), status:el('cmd-announcement'), historyButton:el('cmd-history'),
  suggest:({line,cursor,correctionsOnly}) => globalThis.MarianaCommandMatch.suggest(line,cursor,globalThis.MarianaPortableGrammar,{
    correctionsOnly, dynamic:(tokens,prefix) => globalThis.MarianaPortableValues.suggest(tokens,prefix,{queue,current,el,themes:window.MARIANA_THEMES,library:library.rows,routeNames:forwarding.names})
  })
});
function showCommands(open) {
  document.body.dataset.commandOpen=String(open); el('flow-command').setAttribute('aria-expanded',String(open));
  if (open) { el('cmd').focus(); el('cmd').scrollIntoView?.({block:'nearest'}); }
  else { commandInput.dismiss(); el('flow-command').focus(); }
}
el('flow-command').onclick = () => showCommands(document.body.dataset.commandOpen!=='true');
el('cmd').addEventListener('input', event => {
  const draft = event.currentTarget.value;
  const query = globalThis.MarianaLibraryView.findQuery(draft);
  if (query === null || !/\s/.test(draft.trimStart())) return;
  if (document.body.dataset.mode !== 'flow') {
    mode('flow', false);
    showCommands(true);
  }
  workspace.search(query);
});
document.addEventListener('keydown',event => {
  if (globalThis.MarianaLibraryView.commandShortcut(event)) {
    event.preventDefault();
    if (document.body.dataset.mode==='flow') showCommands(true); else el('cmd').focus();
  } else if (event.key==='Escape' && document.body.dataset.mode==='flow' && document.body.dataset.commandOpen==='true') showCommands(false);
});
el('command').onsubmit = async event => {
  event.preventDefault();
  const input=el('cmd'), original=input.value, text=original.trim();
  const find = globalThis.MarianaLibraryView.findQuery(text);
  if (find !== null) {
    commandInput.dismiss();
    commandInput.remember(text);
    input.value = '';
    if (document.body.dataset.mode !== 'flow') mode('flow', false);
    workspace.search(find, true);
    el('library-query').focus();
    return;
  }
  if (!text || await commandInput.review() || input.value!==original) return;
  let tokens;
  try { tokens = globalThis.MarianaCommandMatch.parse(text); }
  catch (error) { transcript(error.message); input.focus(); return; }
  const remembered = globalThis.MarianaForwarding.history(tokens, text);
  if (remembered) commandInput.remember(remembered);
  input.value=''; transcript('› '+(remembered || 'forward bind'));
  try { const result=await command(text); if (result) transcript(result); } catch(error) { transcript(error.message); }
};
applyTheme(window.MARIANA_THEMES[saved.theme] ? saved.theme : Object.keys(window.MARIANA_THEMES)[0]);
const launchView = new URLSearchParams(location.search).get('view');
mode(launchView === 'console' || (!launchView && saved.viewMode === 'console') ? 'console' : 'flow', false);
if (launchView === 'voice') { workspace.open('rooms'); window.MarianaVoice.open(); }
el('clip-open').addEventListener('click', () => workspace.open('studio'), {capture:true});
select(queue.find(item => item.id === saved.selected) || queue[0] || null, false);
if ('serviceWorker' in navigator && /^https?:$/.test(location.protocol) && location.hostname !== 'app.mariana.invalid')
  navigator.serviceWorker.register('./sw.js').catch(() => status('Offline launch unavailable in this browser.'));

window.MarianaJamTransport = {
  state: () => current && {title:current.title, seconds:audio.currentTime, paused:audio.paused},
  async apply(cue) {
    const selected = current;
    if (!selected || selected.title !== cue.title) throw Error('Load the matching track first: ' + cue.title);
    if (!Number.isFinite(audio.duration) || cue.seconds > audio.duration)
      throw Error('The loaded track cannot seek to this position.');
    if (cue.action === 'pause') audio.pause();
    seek(cue.seconds);
    if (cue.action === 'play' && current === selected && audio.paused) await audio.play();
  },
};

// Keep platform transport clocks current while preserving the player's single seek path.
(() => {
  const dock = document.querySelector('.player-feature .player-dock');
  const strip = el('dock-title');
  if (!dock || !strip) return;
  const ios = window.MarianaNativeShell === 'ios' || /iPhone|iPad|iPod/.test(navigator.userAgent);
  document.body.dataset.handset = ios ? 'ios' : /Android/.test(navigator.userAgent) ? 'android' : 'web';
  const activity = window.webkit?.messageHandlers?.marianaPlayback;
  const opt = el('island-choice');
  let lastClock = -1;
  let lastActivity = '';
  function sync() {
    const duration = audio.duration, position = audio.currentTime;
    if (navigator.mediaSession?.setPositionState) {
      try {
        if (current && Number.isFinite(duration) && duration>0 && Number.isFinite(position))
          navigator.mediaSession.setPositionState({duration,position:Math.max(0,Math.min(position,duration)),playbackRate:audio.playbackRate});
        else navigator.mediaSession.setPositionState();
      } catch { /* Some embedded transports expose a partial media session. */ }
    }
    if (!activity || !opt) return;
    const next = current && opt.checked && !audio.ended && !audio.error
      ? {state:audio.paused?'paused':'playing',title:String(current.title || 'Mariana').slice(0,120),
         artist:String(current.by || '').slice(0,80)} : {state:'stop'};
    const key=JSON.stringify(next);
    if (key !== lastActivity) { activity.postMessage(next); lastActivity=key; }
  }
  if (opt && activity) {
    opt.parentElement.hidden=false;
    opt.addEventListener('change',sync);
  }
  for (const type of ['loadedmetadata','ratechange','play','pause','seeked','ended','emptied','error'])
    mediaEvent(type,sync);
  mediaEvent('timeupdate',()=>{
    const second=Math.floor(audio.currentTime / 5);
    if (second!==lastClock) { lastClock=second; sync(); }
  });
  window.addEventListener('pagehide',()=>{if(activity) activity.postMessage({state:'stop'});lastActivity='';});
  window.addEventListener('pageshow',sync);
  if (window.ResizeObserver) new ResizeObserver(()=>{
    document.documentElement.style.setProperty('--phone-dock',dock.offsetHeight+'px');
  }).observe(dock);
  let down;
  strip.addEventListener('pointerdown',e=>{
    if (e.pointerType!=='touch' || !e.isPrimary || e.clientX < 28 || e.clientX>innerWidth-28) return;
    down={x:e.clientX,y:e.clientY,at:performance.now(),id:e.pointerId};
    strip.setPointerCapture(e.pointerId);
  });
  strip.addEventListener('pointercancel',()=>{down=null;});
  strip.addEventListener('pointerup',e=>{
    const start=down; down=null;
    if (!start || e.pointerId!==start.id || performance.now()-start.at>900) return;
    const dx=e.clientX-start.x, dy=e.clientY-start.y;
    if (Math.abs(dx)<60 || Math.abs(dx)<Math.abs(dy)*2) return;
    el(dx<0?'next':'previous').click();
  });
  strip.title='Swipe left for next or right for previous';
})();
