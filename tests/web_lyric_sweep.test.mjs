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

test('overlap colors follow singer labels even if the singers change order', () => {
  const frames = globalThis.MarianaListeningLyrics.voiceFrames(parse(JSON.stringify({lines:[
    {text:'A',start_ms:10,end_ms:40,voice:'a'}, {text:'B',start_ms:20,end_ms:60,voice:'b'},
    {text:'B',start_ms:80,end_ms:100,voice:'b'}, {text:'A',start_ms:80,end_ms:100,voice:'a'},
  ]}),true));
  assert.deepEqual(frames.map(f => f.voices), [[0],[0,1],[1],[],[1,0],[]]);
  assert.equal(frames[4].text,'B\nA');
});

test('simultaneous LRC rows have separate lanes, a single voice retains its theme', () => {
  const frames = globalThis.MarianaListeningLyrics.voiceFrames(parse('[00:01]One<00:02>\n[00:01]Two<00:02>\n[00:03]Single'));
  assert.deepEqual(frames[0].voices,[0,1]);
  assert.equal(frames[0].lanes.length,2);
  assert.deepEqual(frames[1].voices,[]);
  assert.throws(() => globalThis.MarianaListeningLyrics.voiceFrames(parse('[00:01]Same\n'.repeat(5))));
});

test('unlabelled backing phrases leave the singer colors available', () => {
  const frames = globalThis.MarianaListeningLyrics.voiceFrames(parse(JSON.stringify({lines:[
    {text:'Backing',start_ms:0,end_ms:50}, {text:'A',start_ms:10,end_ms:20,singer:'a'},
    {text:'B',start_ms:30,end_ms:40,singer:'b'},
  ]}),true));
  assert.deepEqual(frames.map(f => f.voices), [[2],[2,0],[2],[2,1],[2],[]]);
});
