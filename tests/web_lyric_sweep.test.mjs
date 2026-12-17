import assert from 'node:assert/strict';
import test from 'node:test';
import '../web/player/listening-lyrics.js';

const {parse, progress} = globalThis.MarianaListeningLyrics;
test('portable lyrics respect offset, pause, seek and explicit end markers', () => {
  const rows = parse('[offset:+100]\n[00:01]एक <00:01.5>दो<00:02>\n[00:02]Only <00:03>line timing');
  assert.equal(rows[0].text, 'एक दो');
  const word = rows[0].words[1];
  assert.equal(progress(word, 1850, 'Sweep'), 50);
  assert.equal(progress(word, 1850, 'Word'), 100);
  assert.equal(progress(word, 1600, 'Sweep'), 0);
  assert.equal(progress(word, 2100, 'Sweep'), 100);
  assert.equal(progress(word, 500, 'Line'), 100);
  assert.equal(rows[1].words.length, 0);
  assert.equal(rows[1].text, 'Only line timing');
});
test('portable lyrics reject invalid timings and never invent missing words', () => {
  const row = {text:'keep this line',start_ms:0,end_ms:2000,words:[{text:'different',start_ms:0,end_ms:1800}]};
  assert.deepEqual(parse(JSON.stringify({lines:[row]}),true)[0].words, []);
  assert.throws(() => parse('not an lrc'));
  assert.throws(() => parse(JSON.stringify({lines:[{...row,start_ms:-5}]}),true));
  assert.throws(() => parse('[00:01]long'.repeat(85000)));
});
