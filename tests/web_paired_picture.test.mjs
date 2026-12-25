import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {runInNewContext} from 'node:vm';

const sources = ['companion-flow.js', 'companion.js', 'video-filters.js'].map(file =>
  readFileSync(new URL('../web/player/' + file, import.meta.url), 'utf8'));
const flush = () => new Promise(resolve => setImmediate(resolve));

function controller(clock = performance, options = {}) {
  const elements = new Map(), freed = [], displayed = [], transfers = [];
  const requests = [], metadata = {};
  const watch = options.watch;
  const session = {mode:'session', shareOutput:true};
  const state = {session, picture:true, pictureRevision:1, playback:{}};
  const events = {};
  let poll;
  function element(id) {
    if (id === 'native-invitation') return null;
    if (!elements.has(id)) elements.set(id, {
      value:'', dataset:{}, querySelectorAll:() => [], querySelector:() => ({}),
      closest:()=>({}), after() {}, addEventListener() {}, replaceChildren(...children) { this.children = children; }, focus() {},
      style:{}, setAttribute(key, value) { this[key] = value; },
    });
    return elements.get(id);
  }
  const video = element('controller-picture');
  Object.assign(video, {
    addEventListener(key,fn) { events['movie-'+key]=fn; },
    paused:true, currentTime:0, pause() { this.paused = true; },
    play() { this.paused = false; displayed.push(this.src); },
    hasAttribute(key) { return key in this; }, removeAttribute(key) { delete this[key]; }, load() {},
  });
  async function fetch(route, options) {
    const reply = data => ({ok:true, json:() => data});
    if (route === '/api/pair') {
      state.pair = {key:options.headers.Authorization, body:JSON.parse(options.body)};
      return reply({token:'paired', controls:!!watch, reloadTicket:'t'.repeat(43), catalog:[], library:true, session,...(browser.location.search.includes('public=1')?{rights:['library'],device:1}:{})});
    }
    if (route === '/api/close') { state.closed = true; return reply({closed:true}); }
    if (route === '/api/recall') return reply({lines:[]});
    if (route === '/api/state') {
      state.polls = (state.polls || 0) + 1;
      if (state.deny) return {ok:false,json:()=>({error:'Revoked'})};
      if (state.badLink) return {ok:state.badLink === 200,status:state.badLink,
        json:()=>{throw new SyntaxError('No matching domain or malformed relay data');}};
      if (state.offline) throw new TypeError('Network error');
      return reply({...state});
    }
    if (route === '/api/revoke') return reply({session:{mode:'review'}});
    if (route === '/api/command') {
      const {command} = JSON.parse(options.body);
      const id = String(requests.push(command));
      state.job = {id, command, state:'done', output:'ok'};
      return reply({id});
    }
    assert.equal(route, '/api/video-window');
    if (state.windowError) return {ok:false,status:state.windowError,json:()=>({error:'Unavailable'})};
    if (state.gone) return {ok:false,status:410,json:()=>({error:'Expired'})};
    const {ticket} = JSON.parse(options.body);
    if (!ticket) state.qualityRequest = JSON.parse(options.body);
    if (!ticket) return reply({state:'ready', playing:true, ticket:String(state.pictureRevision),
      caption:'caption ' + state.pictureRevision, offset:0, position:5, end:30, rate:1, ...metadata});
    return {ok:true, blob:() => new Promise(resolve => transfers.push({
      signal:options.signal, deliver:() => resolve({type:'video/mp4', ticket}),
    }))};
  }
  const browser = {
    AbortController, URLSearchParams, performance:clock, fetch,
    Option:class { constructor(label, value) { this.label = label; this.value = value; } },
    history:{replaceState() {}}, location:{hash:'#pair=local', pathname:'/', search:'?view=flow'},
    document:{body:element('body'), getElementById:element, addEventListener(key,fn) {events[key]=fn;},
      querySelectorAll:query => query === '[data-picture-action]' ? [element('advance')] : [],
      createElementNS(_uri, tag) { return {tag, setAttribute(k,v) { this[k] = v; }, append() {}}; },
    },
    URL:{createObjectURL:blob => 'blob:' + blob.ticket, revokeObjectURL:url => freed.push(url)},
    MarianaCommandInput:{mount:() => ({forget() {}, restore() {}, dismiss() {}, remember() {}})},
    MarianaLibraryView:{mount:() => ({clear() {}})}, addEventListener(name,fn) { events[name]=fn; },
    setTimeout:fn => {poll = fn;}, clearTimeout() {}, clearInterval() {},
  };
  element('picture-transform').ownerDocument = browser.document;
  element('advance').dataset.pictureAction = 'avsync shift +100';
  if (options.storage) browser.sessionStorage = options.storage;
  if (options.noInvite) browser.location.hash = '';
  if (options.resuming) browser.location.search='?view=flow&public=1&resume=1';
  browser.window = browser;
  runInNewContext(sources[2], browser);
  runInNewContext(sources[0], browser);
  if (watch) {
    element('watch-bar').tagName='DIV';
    element('picture-output').classList={toggle:(_,on)=>{watch.floating=on;}};
    element('watch-speed').options=[{value:'1'}];
    browser.document.documentElement=element('html');
    browser.document.pictureInPictureEnabled=true;
    video.requestPictureInPicture=async()=>{browser.document.pictureInPictureElement=video;};
    browser.document.exitPictureInPicture=async()=>{browser.document.pictureInPictureElement=null;};
  }
  browser.MarianaPairedFlow.mount = () => watch ? {
    setEnabled(){},setBusy(){},update(){},transport:cmd=>watch.push(cmd),watchAction:(...args)=>watch.push(args)
  } : null;
  runInNewContext(sources[1], browser);
  return {browser, events, timer:()=>poll, state, element, video, freed, displayed, transfers, requests, metadata, poll:() => poll()};
}

test('a new controller open cancels a delayed MP4 and releases the previous picture', async () => {
  const {state, element, video, freed, displayed, transfers, poll} = controller();
  await element('pair').onclick();
  await flush();
  assert.equal(transfers.length, 1);
  state.pictureRevision++;
  await poll();
  await flush();
  assert.equal(transfers[0].signal.aborted, true);
  transfers[0].deliver();
  transfers[1].deliver();
  await flush();
  assert.deepEqual(displayed, ['blob:2']);
  assert.equal(video.muted, true);
  assert.equal(element('picture-caption').textContent, 'caption 2');
  state.pictureRevision++;
  await poll();
  await flush();
  assert.deepEqual(freed, ['blob:2']);
  assert.equal(video.src, undefined);
  await element('native-revoke').onclick();
  assert.equal(transfers[2].signal.aborted, true);
  transfers[2].deliver();
  await flush();
  assert.deepEqual(displayed, ['blob:2']);
  assert.equal(element('picture-caption').textContent, '');
  assert.equal(element('picture-output').hidden, true);
});

test('end of the playback occurrence drops the blob while the session remains paired', async () => {
  const {state, element, video, freed, transfers, poll} = controller();
  await element('pair').onclick();
  await flush();
  transfers[0].deliver();
  await flush();
  assert.equal(video.paused, false);
  state.picture = false;
  await poll();
  assert.equal(video.paused, true);
  assert.deepEqual(freed, ['blob:1']);
  assert.equal(element('native-controls').hidden, false);
});

test('a seek during transfer rejects stale bytes and uses the post-download pause position', async () => {
  const {element, metadata, video, transfers, displayed, poll} = controller();
  await element('pair').onclick();
  await flush();
  Object.assign(metadata, {ticket:'second', offset:30, end:60, position:44, caption:'Next window'});
  transfers[0].deliver();
  await flush();
  assert.deepEqual(displayed, []);
  assert.equal(video.src, undefined);
  assert.equal(element('picture-caption').textContent, '');
  await poll();
  await flush();
  Object.assign(metadata, {playing:false, position:46.125, caption:'Still'});
  transfers[1].deliver();
  await flush();
  assert.equal(video.src, 'blob:second');
  assert.equal(video.currentTime, 16.125);
  assert.equal(video.paused, true);
  assert.equal(element('picture-caption').textContent, 'Still');
  metadata.position = 39;
  metadata.caption = 'Earlier';
  await poll();
  await flush();
  assert.equal(video.currentTime, 9);
  assert.equal(element('picture-caption').textContent, 'Earlier');
  assert.equal(transfers.length, 2);
});

test('a deferred play promise cannot prevent paused seeks or hide a newer frame on rejection', async () => {
  const {element, metadata, video, transfers, poll} = controller();
  let rejectPlayback;
  video.play = () => new Promise((_resolve, reject) => {rejectPlayback = reject;});
  await element('pair').onclick();
  await flush();
  transfers[0].deliver();
  await flush();
  assert.equal(typeof rejectPlayback, 'function');
  Object.assign(metadata, {playing:false, position:13, caption:'After seek'});
  await poll();
  await flush();
  assert.equal(video.currentTime, 13);
  rejectPlayback(Error('Superseded'));
  await flush();
  assert.equal(video.hidden, false);
  assert.equal(element('picture-caption').textContent, 'After seek');
});

test('caption choices bind the presentation and track list, with no changes to the MP4 ticket', async () => {
  const {element, metadata, state, video, transfers, requests, poll} = controller();
  const settings = metadata.controls = {
    tracks:[{number:1, label:'1. Provider · hin', selected:false}],
    audioOffsetMs:250, captionOffsetMs:100, captionRevision:5, captionAvailable:true, captionEnabled:true,
    filter:{preset:'threshold', threshold:75, spec:{kind:'threshold'}, choices:{off:'Original', threshold:'Threshold'}},
  };
  await element('pair').onclick();
  await flush();
  transfers[0].deliver();
  await flush();
  const tracks = element('picture-track');
  assert.equal(tracks.children[1].value, '1 @1.5');
  assert.equal(element('picture-caption-delay').textContent, '100 ms');
  assert.equal(element('picture-video-delay').textContent, '-250 ms');
  assert.equal(element('picture-threshold-value').textContent, '75%');
  assert.equal(video.style.filter, 'url(#picture-transform)');
  assert.equal(element('picture-transform').children[1].tag, 'feComponentTransfer');
  const firstMenu = tracks.children;
  await poll();
  await flush();
  assert.equal(tracks.children, firstMenu);
  tracks.value = '1 @1.5';
  await tracks.onchange();
  assert.deepEqual(requests, ['captions select 1 @1.5']);
  settings.captionRevision++;
  settings.tracks[0].selected = true;
  await poll();
  await flush();
  assert.equal(tracks.value, '1 @1.6');
  assert.equal(element('picture-cc').checked, true);
  await element('advance').onclick();
  await poll();
  await flush();
  element('picture-threshold').value = '42';
  await element('picture-threshold').onchange();
  await poll();
  await flush();
  element('picture-filter').value = 'off';
  await element('picture-filter').onchange();
  settings.filter = {...settings.filter, preset:'off', spec:{kind:'identity'}};
  await poll();
  await flush();
  assert.equal(video.style.filter, '');
  assert.equal(element('picture-threshold-row').hidden, true);
  assert.deepEqual(requests.slice(1), ['avsync shift +100', 'video filter threshold 42', 'video filter off']);
  assert.equal(transfers.length, 1);
  settings.captionLoading = true;
  await poll();
  await flush();
  assert.equal(tracks.disabled, true);
  settings.captionLoading = false;
  settings.captionError = true;
  settings.captionEnabled = false;
  await poll();
  await flush();
  assert.equal(element('picture-enable').hidden, false);
  assert.match(element('picture-track-info').textContent, /could not load/i);
  await element('picture-enable').onclick();
  assert.equal(requests.at(-1), 'captions on');
  state.picture = false;
  await poll();
  assert.equal(element('picture-options').hidden, true);
  assert.deepEqual(tracks.children, []);
});

test('late audio-only discovery releases the old MP4 and the visible caption', async () => {
  const {element, video, transfers, metadata, freed, poll} = controller();
  await element('pair').onclick();
  await flush();
  transfers[0].deliver();
  await flush();
  assert.equal(video.paused, false);
  metadata.state = 'off';
  await poll();
  await flush();
  assert.equal(video.paused, true);
  assert.equal(video.src, undefined);
  assert.deepEqual(freed, ['blob:1']);
  assert.equal(element('picture-caption').textContent, '');
  assert.equal(element('picture-output').hidden, true);
});

test('picture framing is local, survives ordinary polls and resets when the presentation changes',async()=>{
  const {state,element,video,transfers,requests,poll}=controller();
  await element('pair').onclick();
  await flush();
  transfers[0].deliver();
  await flush();
  const zoom=element('picture-zoom'), x=element('picture-x'), y=element('picture-y');
  zoom.value='350';x.value='101';y.value='25';zoom.oninput();
  assert.equal(video.style.transform,'scale(3)');
  assert.equal(video.style.transformOrigin,'100% 25%');
  assert.equal(x.disabled,false);
  await poll();await flush();
  assert.equal(element('picture-zoom-value').textContent,'300%');
  assert.equal(element('picture-caption').style.transform,undefined);
  element('picture-center').onclick();
  assert.equal(video.style.transform,'');
  assert.equal(x.disabled,true);
  zoom.value='150';zoom.oninput();
  state.pictureRevision++;
  await poll();await flush();
  assert.equal(zoom.value,'100');
  assert.equal(video.style.transformOrigin,'');
  assert.deepEqual(requests,[]);
});

test('audio-only recheck during a segment transfer releases the previous picture immediately',async()=>{
  const {element,video,transfers,poll,metadata,freed,displayed}=controller();
  await element('pair').onclick();
  await flush();
  transfers[0].deliver();
  await flush();
  metadata.ticket='replacement';
  await poll();
  await flush();
  assert.equal(transfers.length,2);
  metadata.state='off';
  transfers[1].deliver();
  await flush();
  assert.deepEqual(freed,['blob:1']);
  assert.deepEqual(displayed,['blob:1']);
  assert.equal(video.src,undefined);
  assert.equal(element('picture-output').hidden,true);
  assert.equal(element('picture-caption').textContent,'');
});

test('a stalled transfer cannot block later windows or clear the replacement poll',async()=>{
  let now=20;
  const {element,transfers,displayed,poll,video}=controller({now:()=>now});
  await element('pair').onclick();
  await flush();
  now+=29999;
  await poll();await flush();
  assert.equal(transfers.length,1);
  now+=2;
  await poll();await flush();
  assert.ok(transfers[0].signal.aborted);
  assert.equal(transfers.length,2);
  transfers[0].deliver();await flush();
  await poll();await flush();
  assert.equal(transfers.length,2);
  assert.deepEqual(displayed,[]);
  transfers[1].deliver();await flush();
  assert.equal(video.muted,true);
  assert.deepEqual(displayed,['blob:1']);
});

test('a temporary connection loss drops video immediately and only a fresh host allocation can restore it',async()=>{
  const {state,element,transfers,freed,displayed,poll,video,requests}=controller();
  await element('pair').onclick();await flush();
  transfers[0].deliver();await flush();
  state.offline=true;
  await poll();
  assert.equal(video.hidden,true);
  assert.deepEqual(freed,['blob:1']);
  assert.equal(element('picture-caption').textContent,'');
  assert.equal(element('picture-status').textContent,'Reconnecting video to host…');
  state.offline=false;
  state.pictureRevision=4;
  await poll();await flush();
  transfers[1].deliver();await flush();
  assert.deepEqual(displayed,['blob:1','blob:4']);
  assert.deepEqual(requests,[]);
  state.offline=true;
  await poll();
  state.offline=false;state.picture=false;
  await poll();await flush();
  assert.equal(element('picture-output').hidden,true);
  assert.deepEqual(freed,['blob:1','blob:4']);
  assert.equal(transfers.length,2);
});

test('host rejection ends pairing immediately and state network retries are bounded',async()=>{
  for(const denied of [false,true]){
    const {state,element,transfers,poll,requests}=controller();
    await element('pair').onclick();await flush();
    state.offline=true;
    await poll();
    assert.equal(transfers[0].signal.aborted,true);
    state.deny=denied;
    await poll();
    if(!denied){
      for(let i=0;i<4;i++){
        assert.equal(element('native-controls').hidden,false);
        await poll();
      }
      assert.equal(state.polls,7);
    }
    assert.equal(element('native-controls').hidden,true);
    assert.match(element('native-message').textContent,/Connection ended/);
    assert.deepEqual(requests,[]);
    assert.equal(transfers.length,1);
  }
});

test('online and the video timer compete for one authenticated state read and never replay a command',async()=>{
  const {events,timer,state,element,transfers,poll,requests}=controller();
  await element('pair').onclick();await flush();
  transfers[0].deliver();await flush();
  state.offline=true;await poll();
  const late=timer(), before=state.polls;
  state.offline=false;state.pictureRevision=9;
  await Promise.all([events.online(),events.online(),late()]);await flush();
  assert.equal(state.polls,before+1);
  assert.equal(transfers.length,2);
  assert.deepEqual(requests,[]);
});

test('one fresh blob per decoder failure, no repeated commands or stale retry on the next ticket', async () => {
  const {state,element,video,transfers,poll,freed,requests,metadata}=controller();
  await element('pair').onclick(); await flush();
  transfers[0].deliver(); await flush();
  video.error={code:3};
  await poll(); await flush();
  assert.equal(transfers.length,2);
  assert.equal(video.hidden,true);
  transfers[1].deliver(); await flush();
  assert.deepEqual(freed,['blob:1']);
  for (let i=0;i<3;i++) { await poll(); await flush(); }
  assert.equal(transfers.length,2);
  assert.match(element('picture-status').textContent,/decoding failed/);
  assert.equal(video.hidden,true);
  metadata.ticket='fresh';
  await poll(); await flush();
  video.error=null;
  transfers[2].deliver(); await flush();
  assert.equal(video.src,'blob:fresh');
  assert.equal(video.hidden,false);
  assert.deepEqual(requests,[]);
  assert.equal(state.pictureRevision,1);
});

test('changing tabs retains the picture, completes pending reads and still enforces revocation',async()=>{
  const {browser,element,events,video,transfers,poll,freed,state}=controller()
  await element('pair').onclick()
  await flush()
  transfers[0].deliver()
  await flush()
  assert.equal(video.src,'blob:1')
  browser.document.hidden=true
  events.visibilitychange()
  assert.deepEqual(freed,[])
  assert.equal(video.hidden,false)
  await poll()
  await flush()
  assert.equal(transfers.length,1)
  browser.document.hidden=false
  events.visibilitychange()
  await poll()
  await flush()
  assert.equal(video.src,'blob:1')
  assert.equal(transfers.length,1)
  state.pictureRevision=2
  await poll()
  await flush()
  browser.document.hidden=true
  events.visibilitychange()
  transfers[1].deliver()
  await flush()
  assert.equal(transfers[1].signal.aborted,false)
  assert.equal(video.src,'blob:2')
  state.deny=true
  await poll()
  await flush()
  assert.equal(video.src,undefined)
  assert.deepEqual(freed,['blob:1','blob:2'])
})

test('expiry releases stale video and invalid metadata cannot poison the clock',async()=>{
  const {state,browser,element,video,transfers,poll,freed}=controller()
  await element('pair').onclick()
  await flush()
  transfers[0].deliver()
  await flush()
  state.gone=true
  await poll()
  await flush()
  assert.deepEqual(freed,['blob:1'])
  assert.equal(video.src,undefined)
  const clock=browser.MarianaPairedFlow.pictureClock
  assert.throws(()=>clock({position:3,offset:4,end:2},0,0))
  const sample=clock({position:5,offset:2,end:8,playing:true},NaN,NaN)
  assert.equal(sample.seconds,3)
  assert.equal(sample.seek,true)
  assert.equal(sample.rate,1)
})

test('audio-only sessions recover one dropped state read without submitting controls', async () => {
  const {events, timer, state, element, poll, requests, transfers} = controller();
  state.picture = false;
  await element('pair').onclick();
  state.offline = true;
  await poll();
  assert.equal(element('native-controls').inert, true);
  assert.match(element('native-message').textContent, /Reconnecting/);
  await element('advance').onclick();
  assert.match(element('native-pending').textContent, /reconnect/);
  const late = timer(), count = state.polls;
  state.offline = false;
  await Promise.all([events.online(), late()]);
  assert.equal(state.polls, count + 1);
  assert.equal(element('native-controls').inert, false);
  assert.equal(element('native-message').textContent, '');
  assert.deepEqual(requests, []);
  assert.deepEqual(transfers, []);
  state.deny = true;
  await poll();
  assert.equal(element('native-controls').hidden, true);
  assert.match(element('native-message').textContent, /Revoked/);
});

test('plain text relay outages pause controls while authentication failures end access', async () => {
  const {state,element,poll,requests}=controller();
  state.picture=false;
  await element('pair').onclick();
  for(const status of [404,200,502]){
    state.badLink=status;
    await poll();
    assert.equal(element('native-controls').inert,true);
    assert.match(element('native-message').textContent,/Reconnecting/);
  }
  state.badLink=0;
  await poll();
  assert.equal(element('native-controls').inert,false);
  state.badLink=403;
  await poll();
  assert.equal(element('native-controls').hidden,true);
  assert.doesNotMatch(element('native-message').textContent,/No matching|SyntaxError|JSON/);
  assert.deepEqual(requests,[]);
});

test('same-tab reload exchanges a handoff once without storing the access token or submitting work', async () => {
  const cache = new Map();
  const storage = {getItem:key=>cache.get(key), removeItem:key=>cache.delete(key), setItem:(k,v)=>cache.set(k,v)};
  const clock = {now:()=>100, getEntriesByType:()=>[{type:'reload'}]};
  const first = controller(clock,{storage});
  await first.element('pair').onclick();
  assert.equal(cache.size,0);
  first.events.pagehide({persisted:true});
  assert.equal(cache.size,0);
  first.events.pagehide({persisted:false});
  assert.equal(first.state.closed,undefined);
  assert.equal(cache.size,1);
  const saved = [...cache.entries()][0];
  assert.equal(saved[1].includes('paired'),false);
  const next = controller(clock,{storage,noInvite:true});
  await flush();
  assert.deepEqual(next.state.pair,{key:'Bearer '+'t'.repeat(43), body:{reload:true}});
  assert.equal(next.element('native-controls').hidden,false);
  assert.deepEqual(next.requests,[]);
  assert.equal(cache.size,0);
  await next.element('disconnect').onclick();
  next.events.pagehide({persisted:false});
  assert.equal(next.state.closed,true);
  assert.equal(cache.size,0);
  cache.set(...saved);
  const fresh = controller({...clock,getEntriesByType:()=>[{type:'navigate'}]},{storage,noInvite:true});
  assert.equal(fresh.state.pair,undefined);
  assert.equal(cache.size,0);
  cache.set(...saved);
  const invitation = controller(clock,{storage});
  assert.equal(invitation.state.pair,undefined);
  assert.equal(cache.size,0);
});

test('a storage failure on exit cannot silently retain a live tab', async () => {
  const broken = controller(performance,{storage:{getItem(){throw Error();},setItem(){throw Error();}}});
  await broken.element('pair').onclick();
  broken.events.pagehide({persisted:false});
  assert.equal(broken.state.closed,true);
});

test('an approved public page retries reads across a long outage and still respects revocation',async()=>{
  const {state,element,poll,requests}=controller(performance,{resuming:true});
  state.picture=false;
  await flush();
  assert.equal(element('native-controls').hidden,false);
  state.offline=true;
  for(let n=0;n<12;n++)await poll();
  assert.equal(element('native-controls').inert,true);
  assert.match(element('native-message').textContent,/Retrying/);
  state.offline=false;
  await poll();
  assert.equal(element('native-controls').inert,false);
  state.deny=true;
  await poll();
  assert.equal(element('native-controls').hidden,true);
  assert.deepEqual(requests,[]);
});

test('a long video preloads exactly one successor, then swaps only on an authenticated promotion',async()=>{
  const {element,metadata,transfers,video,freed,poll,state,requests}=controller({now:()=>0});
  metadata.nextTicket='2';
  await element('pair').onclick();await flush();
  transfers[0].deliver();await flush();
  for(let i=2;i<=65;i++){
    assert.equal(transfers.length,i);
    assert.equal(video.src,'blob:'+(i-1));
    assert.equal(video.hidden,false);
    transfers[i-1].deliver();await flush();
    await poll();await flush();
    assert.equal(video.src,'blob:'+(i-1));
    assert.equal(transfers.length,i);
    Object.assign(metadata,{ticket:String(i),nextTicket:String(i+1),offset:i*6,position:i*6+1.6,end:i*6+8});
    await poll();await flush();
    assert.equal(video.src,'blob:'+i);
    assert.ok(Math.abs(video.currentTime-1.6)<.01);
    assert.equal(freed.length,i-1);
  }
  state.deny=true;
  await poll();await flush();
  assert.equal(transfers.at(-1).signal.aborted,true);
  transfers.at(-1).deliver();await flush();
  assert.equal(video.src,undefined);
  assert.equal(freed.length,65);
  assert.deepEqual(requests,[]);
});

test('promotion during a slow transfer keeps one fetch alive, while seeking discards a queued future blob',async()=>{
  const {element,metadata,transfers,video,poll}=controller();
  metadata.nextTicket='b';
  await element('pair').onclick();await flush();
  transfers[0].deliver();await flush();
  Object.assign(metadata,{ticket:'b',nextTicket:'c'});
  for(let i=0;i<4;i++){await poll();await flush();}
  assert.equal(transfers.length,2);
  assert.equal(transfers[1].signal.aborted,false);
  assert.equal(video.hidden,true);
  transfers[1].deliver();await flush();
  await poll();await flush();
  assert.equal(video.src,'blob:b');
  assert.equal(transfers.length,3);
  transfers[2].deliver();await flush();
  Object.assign(metadata,{ticket:'after-seek',nextTicket:null});
  await poll();await flush();
  assert.equal(transfers[2].signal.aborted,true);
  assert.equal(video.hidden,true);
  transfers[3].deliver();await flush();
  assert.equal(video.src,'blob:after-seek');
});

test('a cold start that lost a full window fetches the prepared successor instead of chasing expired MP4s',async()=>{
  const {element,metadata,transfers,video,poll,displayed}=controller({now:()=>0});
  await element('pair').onclick();await flush();
  Object.assign(metadata,{ticket:'second',nextTicket:'third',position:12,end:13});
  transfers[0].deliver();await flush();
  assert.deepEqual(displayed,[]);
  assert.equal(transfers.length,2);
  transfers[1].deliver();await flush();
  await poll();await flush();
  assert.deepEqual(displayed,[]);
  Object.assign(metadata,{ticket:'third',nextTicket:null,position:13,offset:11,end:19});
  await poll();await flush();
  assert.equal(transfers.length,2);
  assert.equal(video.src,'blob:third');
  assert.equal(video.currentTime,2);
});

test('failed window reads back off, hide captions and reuse only a newly confirmed matching ticket',async()=>{
  let now=0;
  const {state,element,video,poll,transfers}=controller({now:()=>now});
  await element('pair').onclick();await flush();
  transfers[0].deliver();await flush();
  state.windowError=503;
  await poll();await flush();
  assert.equal(video.hidden,true);
  assert.equal(element('picture-caption').textContent,'');
  state.windowError=0;
  await poll();await flush();
  assert.equal(video.hidden,true);
  now=500;await poll();await flush();
  assert.equal(video.hidden,false);
  assert.equal(transfers.length,1);
  state.windowError=403;
  await poll();await flush();
  assert.equal(video.src,undefined);
});

test('viewer quality updates preserve the current picture and report decoded size',async()=>{
  const {element,state,video,events,transfers,poll} = controller();
  await element('pair').onclick();
  await flush();
  transfers[0].deliver();
  await flush();
  const src = video.src;
  const choice = element('picture-quality');
  choice.value='720';
  choice.onchange();
  await poll(); await flush();
  assert.deepEqual(state.qualityRequest,{quality:720});
  assert.equal(transfers.length,1);
  assert.equal(video.src,src);
  Object.assign(video,{videoWidth:1280,videoHeight:720});
  events['movie-loadedmetadata']();
  assert.equal(element('picture-resolution').textContent,'1280 × 720');
  choice.value='auto';
  choice.onchange();
  await poll(); await flush();
  assert.deepEqual(state.qualityRequest,{autoHeight:1080});
  assert.equal(video.src,src);
});

test('transport stays inside fullscreen, PiP survives tab switches and revocation discards the picture',async()=>{
  const watch=[];
  const {element,state,browser,video,events,transfers,poll,metadata} = controller(performance,{watch});
  state.playback={state:'playing',title:'Local',occurrence:'one',duration_seconds:400,seekable:true,occasion:'winter'};
  Object.assign(metadata,{sync:'listener',delayMs:5800});
  await element('pair').onclick();
  await flush();
  transfers[0].deliver();
  await flush();
  assert.match(element('picture-status').textContent,/5\.80/);
  assert.equal(browser.document.documentElement.dataset.occasion,'winter');
  assert.equal(element('watch-play').textContent,'Pause');
  element('watch-play').onclick();
  const seek=element('watch-seek');
  seek.value='44'; seek.oninput(); seek.onchange();
  assert.deepEqual(watch.slice(),['p',['seek',44,'one']]);
  seek.oninput();
  state.playback.occurrence='two';
  await poll(); await flush();
  seek.onchange();
  assert.equal(watch.length,2);
  await element('watch-pip').onclick();
  browser.document.hidden=true;
  events.visibilitychange();
  assert.equal(video.src,'blob:1');
  await poll(); await flush();
  assert.equal(video.src,'blob:1');
  browser.document.pictureInPictureElement=null;
  browser.document.hidden=false;
  browser.document.pictureInPictureEnabled=false;
  await element('watch-pip').onclick();
  assert.equal(watch.floating,true);
  await element('native-revoke').onclick();
  assert.equal(video.src,undefined);
  assert.equal(watch.floating,false);
});
