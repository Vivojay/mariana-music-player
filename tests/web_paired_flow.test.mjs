import assert from 'node:assert/strict';
import test from 'node:test';
import '../web/player/companion-flow.js';
const {positionAt} = globalThis.MarianaPairedFlow;

test('interpolates playing clocks and stops extrapolating after missed updates', () => {
  const playing = {state:'playing',position_seconds:25,duration_seconds:40,playback_rate:1.5};
  assert.equal(positionAt(playing,.5),25.75);
  assert.equal(positionAt(playing,300),27.025);
  assert.equal(positionAt({...playing,state:'paused'},.5),25);
  assert.equal(positionAt({...playing,state:'seeking'},.5),25);
  assert.equal(positionAt({...playing,duration_seconds:25.3},.5),25.3);
  assert.equal(positionAt({...playing,region:{active:true,end_seconds:25.4}},.5),25.4);
});

test('the paired transport selects the visible pause glyph during playback and crossfades', async () => {
  const {readFile} = await import('node:fs/promises');
  const css = await readFile(new URL('../web/player/companion.css', import.meta.url), 'utf8');
  const elements = new Map();
  function byId(id) {
    if (!elements.has(id)) elements.set(id, {
      dataset:{}, options:[{value:'1'}], addEventListener(){}, setAttribute(){},
    });
    return elements.get(id);
  }
  const original = globalThis.document;
  try {
    globalThis.document = {activeElement:null};
    const flow = globalThis.MarianaPairedFlow.mount({byId});
    const button = byId('native-play-pause');
    for (const state of ['playing','crossfading','paused']) {
      flow.update({state});
      assert.equal(button.dataset.glyph, state === 'paused' ? 'play' : 'pause');
      assert.equal(button.textContent, state === 'paused' ? 'Play' : 'Pause');
      if (state !== 'paused') assert.ok(css.includes(`#native-play-pause[data-glyph=${button.dataset.glyph}]::before`));
    }
  } finally {
    if (original === undefined) delete globalThis.document;
    else globalThis.document = original;
  }
});

test('window-relative picture clock respects pauses, caps latency and follows seeks', () => {
  const {pictureClock} = globalThis.MarianaPairedFlow;
  const data = {playing:true, offset:20, end:30, position:24, rate:2};
  assert.deepEqual(pictureClock(data, 0, 1.5), {seconds:4.3, seek:true, rate:2});
  assert.deepEqual(pictureClock({...data, playing:false}, 4.08, 1), {seconds:4, seek:true, rate:2});
  assert.deepEqual(pictureClock({...data, position:8}, 0, 0), {seconds:0, seek:false, rate:2});
  assert.equal(pictureClock({...data, position:29.99}, 8, 1).seconds, 10);
  assert.equal(pictureClock({...data, rate:NaN}, 4, 0).rate, 1);
});

test('small drift trims speed without repeated picture seeks', () => {
  const {pictureClock} = globalThis.MarianaPairedFlow;
  const data = {playing:true, offset:5, position:7, rate:1};
  assert.deepEqual(pictureClock(data, 2.1, 0), {seconds:2, seek:false, rate:.97});
  assert.deepEqual(pictureClock(data, 1.9, 0), {seconds:2, seek:false, rate:1.03});
  assert.deepEqual(pictureClock(data, 2.02, 0), {seconds:2, seek:false, rate:1});
});

test('all relative assets in the shared Flow home stylesheet ship with the app', async () => {
  const {readFile, stat} = await import('node:fs/promises');
  const sheet = new URL('../desktop/editorialHome.css', import.meta.url);
  const css = await readFile(sheet, 'utf8');
  const assets = [...css.matchAll(/url\(\s*(['"]?)([^'")]+)\1\s*\)/gi)]
    .map(match => match[2].trim()).filter(path => !/^(?:[a-z]+:|#|\/\/)/i.test(path));
  assert.ok(assets.includes('./home-cover.webp'));
  for (const path of assets) {
    const asset = await stat(new URL(path, sheet));
    assert.ok(asset.isFile() && asset.size > 0, path);
  }
});

test('a missing editorial bundle cannot interrupt native session startup', async () => {
  await import('../web/player/companion-home.js');
  assert.equal(globalThis.MarianaPairedHome.mount({root:{}}), null);
});
