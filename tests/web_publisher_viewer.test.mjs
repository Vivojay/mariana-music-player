import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const source = name => readFileSync(new URL('../web/player/' + name, import.meta.url), 'utf8');

test('publisher reader accepts HTTPS publisher URLs and rejects local or credential-bearing routes', () => {
  const context = {URL};
  vm.runInNewContext(source('publisher-viewer.js'), context);
  const {publicUrl} = context.MarianaPublisherViewer;
  assert.equal(publicUrl('https://pitchfork.com/news/example/').hostname, 'pitchfork.com');
  for (const url of [
    '/relative', 'http://pitchfork.com', 'javascript:alert(1)', 'file:///C:/Windows', 'https://127.0.0.1/',
    'https://[::1]/', 'https://audio.local/', 'https://a.test', 'https://a.internal', 'https://localhost',
    'https://account@pitchfork.com', 'https://pitchfork.com:444/', 'https://pitchfork.com\\@example.net',
  ]) assert.equal(publicUrl(url), null, url);
});

test('browser terminal preserves SGR but cannot execute title or cursor sequences from command output', () => {
  const context = {};
  vm.runInNewContext(source('terminal-transcript.js'), context);
  const {terminalText} = context.MarianaTerminalTranscript;
  assert.equal(terminalText('\x1b[32mOK\x1b[0m\nRead this'), '\x1b[32mOK\x1b[0m\r\nRead this');
  const cleaned = terminalText('Start\x1b[2J\x1b[18;1H\x1b]0;title\x07\nEnd');
  assert.equal(cleaned.includes('\x1b'), false);
  assert.equal(cleaned.includes('\x07'), false);
  assert.ok(cleaned.endsWith('\r\nEnd'));
});

test('offline Home promotes publishers into the same lead section without adding native data', () => {
  const context = {};
  vm.runInNewContext(source('editorial-flow.js'), context);
  const model = context.MarianaEditorialFlow.bundled([
    {id:'pitchfork',group:'culture-links',title:'Pitchfork',source:'Pitchfork',url:'https://pitchfork.com/'},
    {id:'sxsw-schedule',group:'culture-links',title:'Showcases',source:'SXSW',url:'https://schedule.sxsw.com/artists'},
    {id:'quietus',group:'press-links',title:'The Quietus',source:'The Quietus',url:'https://thequietus.com/'},
  ]);
  assert.equal(model.sections.length, 2);
  assert.equal(model.sections[0].key, 'publisher-editions');
  assert.equal(model.sections[0].items[1].id, 'destination:sxsw-schedule');
  assert.equal(model.sections[1].key, 'press-links');
});
