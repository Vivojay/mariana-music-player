import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const runtime = readFileSync(new URL('../web/strudel-runtime/runtime.js', import.meta.url), 'utf8');
const worklets = readFileSync(new URL('../web/strudel-runtime/worklets.js', import.meta.url), 'utf8');
const origin = 'http://127.0.0.1:8767';
const nonce = 'a'.repeat(32);

function frame(withEngine = true) {
  const replies = [];
  const editor = {
    prebaked:Promise.resolve(),
    repl:{scheduler:{cps:0.5, started:false}, evaluate:async () => ({})},
    evaluate:async () => { editor.repl.scheduler.started = true; },
    stop:async () => { editor.repl.scheduler.started = false; },
    clear() {},
  };
  const elements = {
    status:{}, play:{hidden:true},
    editor:{childElementCount:0, appendChild() { this.childElementCount++; }},
  };
  const parent = {postMessage(data, target) { assert.equal(target, origin); replies.push(data); }};
  let receive;
  const window = {parent, addEventListener(type, listener) { if (type === 'message') receive = listener; }};
  class FrameURL extends URL {}
  class Anchor { click() {} }
  const document = {
    getElementById:key => elements[key],
    createElement:() => ({setAttribute() {}, editor}),
  };
  const renderPatternAudio = async (pattern, cps, start, end, rate, polyphony, multi, filename) => {
    assert.ok(pattern);
    assert.deepEqual([cps, start, end, rate, polyphony, multi, filename], [0.5, 0, 1, 48000, 128, false, 'mariana-pattern']);
    FrameURL.createObjectURL(new Blob([new Uint8Array(64)], {type:'audio/wav'}));
  };
  vm.runInNewContext(runtime, {window, document, customElements:{get:() => withEngine}, location:{href:origin+'/#'+nonce},
    URL:FrameURL, HTMLAnchorElement:Anchor, Blob, performance, TextEncoder, renderPatternAudio});
  const send = (action, props={}) => receive({source:parent, origin, data:{nonce, action, code:'note("a4")', seconds:2}, ...props});
  return {replies, send, elements, editor};
}

test('iframe reports a missing upstream script to its parent immediately', async () => {
  const f = frame(false);
  await f.send('render');
  assert.deepEqual(f.replies.map(x => x.type), ['ready', 'error']);
  assert.match(f.replies[1].message, /failed to load/);
});

test('iframe uses the initialized editor render function and returns its WAV', async () => {
  const f = frame();
  await f.send('render', {origin:'https://elsewhere.example'});
  assert.equal(f.replies.length, 1);
  await f.send('render');
  assert.deepEqual(f.replies.map(x => x.type), ['ready', 'rendered']);
  assert.equal(f.replies[1].buffer.byteLength, 64);
});

test('live controls start and stop the editor scheduler', async () => {
  const f = frame();
  await f.send('live');
  assert.equal(f.replies.at(-1).type, 'live-ready');
  assert.equal(f.elements.play.hidden, false);
  await f.elements.play.onclick();
  assert.equal(f.editor.repl.scheduler.started, true);
  await f.elements.play.onclick();
  assert.equal(f.editor.repl.scheduler.started, false);
});

test('bundled worklets keep a stable blob URL and preserve other requests', async () => {
  class Worklet {
    async addModule(url, options) { return {url, options, receiver:this}; }
  }
  const blobs = [];
  const urlAPI = {createObjectURL(blob) { blobs.push(blob); return 'blob:test-'+blobs.length; }};
  vm.runInNewContext(worklets, {AudioWorklet:Worklet, URL:urlAPI, atob, Blob, Uint8Array});
  const instance = new Worklet();
  const data = 'data:text/javascript;base64,'+Buffer.from('registerProcessor').toString('base64');
  const options = {credentials:'omit'};
  const first = await instance.addModule(data, options);
  assert.equal(first.receiver, instance);
  assert.equal(first.options, options);
  assert.equal((await instance.addModule(data)).url, first.url);
  assert.equal((await instance.addModule('./local-worklet.js')).url, './local-worklet.js');
  assert.equal(blobs.length, 1);
  assert.equal(await blobs[0].text(), 'registerProcessor');
});
