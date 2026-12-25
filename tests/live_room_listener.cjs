// The Python test supplies the listener script on stdin. Use a synthetic
// browser clock, real MP3 frames and a continuous decode as the reference.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { execFileSync } = require('node:child_process');

const script = fs.readFileSync(0, 'utf8');
const packet = 7680;
const part = .48;
function ffmpeg(args, input) {
  return execFileSync('ffmpeg', ['-v', 'error', ...args], {
    input, maxBuffer: 16 * 1024 * 1024, windowsHide: true, timeout: 15000
  });
}
const encoded = ffmpeg([
  '-f', 'lavfi', '-i', 'sine=frequency=331:sample_rate=48000:duration=12', '-ac', '2',
  '-c:a', 'libmp3lame', '-b:a', '128k', '-reservoir', '0', '-id3v2_version', '0',
  '-write_xing', '0', '-f', 'mp3', 'pipe:1'
]);
function decode(bytes, rate) {
  const pcm = ffmpeg(['-f', 'mp3', '-i', 'pipe:0', '-ac', '1', '-ar', String(rate), '-f', 'f32le', 'pipe:1'], bytes);
  return new Float32Array(pcm.buffer, pcm.byteOffset, pcm.byteLength / 4);
}

async function check(rate) {
  const requests = [], scheduled = [], btn = {}, status = {}, heading = {};
  let time = 0, failedOnce = false, closed = false;
  const ctx = {
    get currentTime() { return time; },
    async resume() {},
    close() { closed = true; },
    async decodeAudioData(bytes) {
      const samples = decode(Buffer.from(bytes), rate);
      return { length: samples.length, sampleRate: rate, numberOfChannels: 1, getChannelData: () => samples };
    },
    createBuffer(channels, length, sampleRate) {
      assert.equal(channels, 1);
      assert.equal(length, part * sampleRate);
      return { duration: length / sampleRate, copyToChannel(a) { this.pcm = Float32Array.from(a); } };
    },
    createBufferSource() {
      return {
        connect() {},
        start(when, offset) { assert.equal(offset,0); scheduled.push({ when, pcm: this.buffer.pcm, now: time, id: requests.at(-1) }); }
      };
    }
  };
  const page = {
    document: {
      querySelector: key => ({ button: btn, p: status, h1: heading })[key],
      body: { classList: { add() {}, remove() {} } }
    },
    window: { AudioContext: function() { return ctx; } },
    addEventListener() {},
    setTimeout(fn, ms) { time += ms / 1000; fn(); },
    AbortSignal, AbortController, performance: { now: () => time*1000 },
    async fetch(path) {
      if (path === './state') return { ok: true, json: () => ({ name: 'Test', first: 1, last: 4,
        sync:{head:2.18, target:1.8, revision:1, cut:0} }) };
      assert.ok(path.endsWith('?v=1'));
      const n = parseInt(path.slice(2), 10);
      requests.push(n);
      if (n === 11 || requests.length > 16) { btn.onclick(); return { ok: false, status: 404 }; }
      if (n === 7 && !failedOnce) {
        failedOnce = true;
        time += .25;
        return { ok: false, status: 503 };
      }
      time = Math.max(time+.006, n*part-2.18+.015) + (n===6 ? .4 : 0);
      return { ok: true, arrayBuffer: () => Uint8Array.from(encoded.subarray((n - 1) * packet, n * packet)).buffer };
    }
  };
  vm.runInNewContext(script, page);
  await new Promise(resolve => setImmediate(resolve));
  btn.onclick();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(requests, [1, 2, 3, 4, 5, 6, 7, 7, 8, 9, 10, 11]);
  assert.equal(scheduled.length, 8);
  assert.ok(closed);
  const reference = decode(encoded.subarray(0, 10 * packet), rate);
  let peakError = 0;
  for (const [i, { when, pcm, now, id }] of scheduled.entries()) {
    assert.ok(when > now);
    assert.equal(id, i + 3);
    assert.ok(Math.abs(2.18 + when - (i+1)*part - 1.8)<1e-7);
    assert.ok(Math.abs(when - scheduled[0].when - part * i) < 1e-7);
    assert.equal(pcm.length, part * rate);
    for (let j = 0; j < pcm.length; j++) {
      peakError = Math.max(peakError, Math.abs(pcm[j] - reference[(i + 1) * pcm.length + j]));
    }
  }
  assert.ok(peakError < .0001, 'MP3 join error ' + peakError + ' at ' + rate + ' Hz');
}
(async () => {
  for (const rate of [48000, 44100]) await check(rate);
})().catch(error => { console.error(error); process.exitCode = 1; });
