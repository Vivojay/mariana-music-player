import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const script = readFileSync(new URL('../web/player/recording-canvas.js', import.meta.url), 'utf8');
const file = () => new Blob(['video'], {type:'video/webm'});

function events() {
  const hooks = new Map();
  return {addEventListener(key, fn) { hooks.set(key, fn); }, emit(key, payload) { return hooks.get(key)?.(payload); }};
}

function harness(rows = new Map(), options = {}) {
  const elements = new Map(), urls = new Set(), motion = events(), window = events();
  let serial = 0;
  function player(probe = false) {
    return {...events(), hidden: true, paused: true, duration: options.duration ?? 2,
      videoWidth: 32, videoHeight: 32, async play() { this.paused = false; }, pause() { this.paused = true; }, load() {},
      removeAttribute(key) { if (key === 'src') this.link = ''; },
      set src(url) { this.link = url; if (probe) queueMicrotask(() => this.onloadedmetadata?.()); }};
  }
  const document = {...events(), createElement: () => player(true)};
  window.matchMedia = () => motion;
  const element = id => {
    if (!elements.has(id)) elements.set(id, id === 'recording-canvas' ? player() : events());
    return elements.get(id);
  };
  const objectURLs = {createObjectURL() { const url = 'blob:test/' + ++serial; urls.add(url); return url; },
    revokeObjectURL(url) { assert.ok(urls.delete(url)); }};
  vm.runInNewContext(script, {window, document, Blob, URL:objectURLs, clearTimeout, setTimeout});
  async function store(action, key, blob) {
    if (action === 'get') return options.read ? options.read(key) : rows.get(key);
    if (action === 'put') rows.set(key, blob);
    else rows.delete(key);
    return true;
  }
  const api = window.MarianaRecordingCanvas.mount(element, store, () => true);
  async function choose(f) {
    const input = element('canvas-file');
    input.files = [f];
    await input.emit('change');
  }
  return {api, choose, window, urls, motion, video:element('recording-canvas'), clear:element('canvas-clear'),
    notice:element('canvas-status'), input:element('canvas-file')};
}

test('store uses the edition ID, releases URLs, pauses for reduced motion and survives reopening', async () => {
  const rows = new Map(), a = harness(rows);
  await a.api.select({id:'one', title:'Same'});
  await a.choose(file());
  assert.equal(a.video.hidden, false);
  assert.equal(a.video.muted, true);
  assert.equal(a.urls.size, 1);
  a.motion.matches = true;
  a.motion.emit('change');
  assert.equal(a.video.paused, true);
  assert.equal(a.video.hidden, true);
  await a.api.select({id:'two', title:'Same'});
  assert.equal(a.urls.size, 0);
  assert.equal(a.clear.disabled, true);
  const b = harness(rows);
  await b.api.select({id:'one', title:'Same'});
  assert.equal(b.urls.size, 1);
  const anotherListener = harness();
  await anotherListener.api.select({id:'one', title:'Same'});
  assert.equal(anotherListener.urls.size, 0);
  await b.clear.emit('click');
  assert.equal(b.urls.size, 0);
  assert.equal(rows.size, 0);
});

test('old reads and an open picker cannot attach artwork to a new selection', async () => {
  let finish;
  const h = harness(new Map(), {read: key => key.endsWith('/one') ? new Promise(done => { finish = done; }) : null});
  const stale = h.api.select({id:'one'});
  h.input.emit('click');
  await h.api.select({id:'two'});
  finish(file());
  await stale;
  await h.choose(file());
  assert.equal(h.urls.size, 0);
  assert.equal(h.clear.disabled, true);
});

test('oversize, overlong or invalid files leave storage untouched, tab-only items cannot attach', async () => {
  const rows = new Map(), h = harness(rows, {duration:13});
  await h.api.select({id:'one'});
  for (const bad of [new Blob(['x'], {type:'image/png'}), new Blob([new Uint8Array(8 * 1024 * 1024 + 1)], {type:'video/mp4'}), file()]) {
    await h.choose(bad);
    assert.equal(rows.size, 0);
    assert.equal(h.urls.size, 0);
    assert.match(h.notice.textContent, /Choose a /);
  }
  await h.api.select({id:'tmp', tabOnly:true});
  await h.choose(file());
  assert.equal(rows.size, 0);
  assert.equal(h.input.disabled, true);
});

test('pagehide and removing the last library/queue reference release canvas data', async () => {
  const rows = new Map(), h = harness(rows);
  await h.api.select({id:'one'});
  await h.choose(file());
  h.window.emit('pagehide');
  assert.equal(h.urls.size, 0);
  await h.api.forget('one');
  assert.equal(rows.size, 0);
});
