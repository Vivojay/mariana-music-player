import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const script = readFileSync(new URL('../web/player/forwarding.js', import.meta.url), 'utf8');
const archive = 'https://archive.org/download/example/track.mp3';
const definitions = [['music','a'], ['a','b'], ['b','record'], ['music','y'], ['music','m'], ['y','record'], ['m','record'], ['music','unbound']];
function setup() {
  const box = vm.createContext({URL});
  vm.runInContext(script, box);
  const entries = new Map(), pending = new Map(), plays = [], output = [];
  const rows = [{id:'a'.repeat(32), title:'First'}, {id:'b'.repeat(32), title:'Second'}];
  const mount = (key = 'listener', showDiagram) => box.MarianaForwarding.create({
    key, showDiagram, storage:() => ({getItem:k => entries.get(k) ?? null, setItem:(k,v) => entries.set(k,v)}),
    locks:{request(k, callback) {
      const task = Promise.resolve(pending.get(k)).catch(() => {}).then(callback);
      pending.set(k,task); return task;
    }},
    library:()=>rows, announce:value => output.push(value),
    async play(value) {
      if (value.startsWith('library:') && !rows.find(row => 'library:' + row.id === value)) throw Error('Missing file');
      plays.push(value);
    },
  });
  return {mount, entries, rows, plays, output, history:box.MarianaForwarding.history};
}

test('native graph fixture selects the fewest hops and breaks ties lexically after reload', async () => {
  const {mount,rows,plays,output} = setup(), ctl = mount();
  await Promise.all(definitions.map(edge => ctl.command(['add', ...edge])));
  await ctl.command(['bind','music',archive]);
  await ctl.command(['bind','record','1']);
  const fresh = mount(), expected = '@music -> @m -> @record [library:' + rows[0].id + ']';
  assert.equal(await fresh.command(['resolve','@Music']), expected);
  const graph = await fresh.command(['viewgraph','music']);
  for (const line of ['* @music -> @m','* @m -> @record','  @music -> @y','@unbound = (unbound)']) assert.ok(graph.split('\n').includes(line));
  assert.deepEqual(plays,[]);
  rows.reverse();
  await fresh.command(['play','music']);
  assert.deepEqual(output,[expected]); assert.deepEqual(plays,['library:' + 'a'.repeat(32)]);
  await fresh.command(['bind','unbound',archive]);
  assert.equal(await ctl.command(['resolve','music']), '@music -> @unbound ['+archive+']');
  assert.equal(await mount('other').command(['viewgraph']), 'No media forwarding rules or bindings.');
  assert.deepEqual(Array.from(mount('other').names()), []);
  assert.ok(ctl.names().includes('music'));
  assert.ok(ctl.names().every(value => /^[a-z][a-z0-9_-]*$/.test(value)));
});

test('rejected edits preserve prior storage, removing an edge exposes the remaining binding', async () => {
  const {mount,entries} = setup(), graph=mount();
  await graph.command(['bind','intro','2']); await graph.command(['add','intro','constructor']);
  await graph.command(['add','intro','constructor']); await graph.command(['bind','constructor','1']);
  const before = entries.get('listener');
  for (const args of [['add','constructor','intro'],['add','self','self'],['add','bad:name','dest']]) await assert.rejects(graph.command(args));
  assert.equal(entries.get('listener'),before);
  await graph.command(['unbind','constructor']); await assert.rejects(graph.command(['resolve','intro']),/No bound terminal/);
  await graph.command(['remove','intro','constructor']);
  assert.equal(await graph.command(['resolve','intro']), '@intro [library:' + 'b'.repeat(32)+']');
});

test('private or temporary targets stay out of storage and command history', async () => {
  const {mount,entries,rows,history} = setup(), graph=mount();
  for (const url of ['https://127.0.0.1/s.mp3','https://u:p@archive.org/download/a/b.mp3',archive+'?token=x',
    archive+'#x','https://archive.org.example/download/x/y.mp3','https://www.youtube.com/watch?v=abcdefghijk','file:///tmp/test.mp3']) {
    await assert.rejects(graph.command(['bind','bad',url]));
    assert.equal(history(['forward','bind','bad',url],'forward bind bad '+url),null);
  }
  rows[0].tabOnly = true;
  await assert.rejects(graph.command(['bind','temp','1']));
  assert.equal(entries.size,0);
  assert.equal(history(['forward','bind','a',archive],'raw'), 'forward bind a '+archive);
});

test('graphs enforce the node cap and fail explicitly when a bound local destination disappears', async () => {
  const {mount,entries,rows,plays} = setup(), graph=mount();
  await graph.command(['bind','first','1']);
  rows.length = 0;
  await assert.rejects(graph.command(['play','first']), /Missing file/);
  assert.deepEqual(plays,[]);
  const edges = Array.from({length:255}, (_,n) => ['x'+n,'x'+(n+1)]);
  entries.set('listener',JSON.stringify({bindings:[],edges}));
  await assert.rejects(graph.command(['add','x255','x256']),/256 names/);
  assert.equal(JSON.parse(entries.get('listener')).edges.length,255);
});

test('visual inspection highlights the resolved route without starting playback', async () => {
  const {mount, plays} = setup();
  const views = [];
  const ctl = mount('listener', (name, model) => views.push({name, model}));
  await ctl.command(['bind', 'end', '1']);
  await ctl.command(['add', 'show', 'end']);
  await ctl.command(['add', 'show', 'unused']);
  const text = await ctl.command(['viewgraph', 'show']);
  assert.equal(views.length, 0);
  assert.equal(await ctl.command(['viewgraph', '@Show', '--visual']), text);
  assert.equal(views[0].name, 'show');
  assert.deepEqual(Array.from(views[0].model.path), ['show', 'end']);
  assert.equal(views[0].model.edges.length, 2);
  await ctl.command(['viewgraph', '--visual']);
  assert.equal(views[1].model.path.length, 0);
  await assert.rejects(ctl.command(['viewgraph', 'unused', '--visual']), /No bound terminal/);
  assert.equal(views.length, 2);
  assert.deepEqual(plays, []);
});
