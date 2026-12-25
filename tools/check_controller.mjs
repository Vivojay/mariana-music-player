// Run from the repository root. Approval goes over a private stdin pipe, never HTTP.
import assert from 'node:assert/strict';
import {spawn,spawnSync} from 'node:child_process';
import {existsSync} from 'node:fs';
import {createRequire} from 'node:module';
import {resolve} from 'node:path';
import {createInterface} from 'node:readline';
import {setTimeout as delay} from 'node:timers/promises';

async function checkMux(page) {
  const supported=await page.evaluate(()=>window.MediaSource?.isTypeSupported('video/mp4; codecs="avc1.4d4028, mp4a.40.2"'));
  if(!supported){console.log('SKIP  This browser lacks H.264/AAC MediaSource');return;}
  const generated=spawnSync(process.env.MARIANA_TEST_PYTHON || 'python',['-B','-c',`
import base64,io,json,shutil,subprocess,tempfile
from pathlib import Path
from mariana.programme import encoder_args,fragments
tool=shutil.which('ffmpeg')
if not tool: raise SystemExit(77)
with tempfile.TemporaryDirectory() as tmp:
    source=Path(tmp)/'fixture.mp4'
    subprocess.run([tool,'-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24:duration=7','-c:v','mpeg4','-threads','2',str(source)],check=True)
    data=subprocess.check_output(encoder_args(tool,source,0,1,360),input=bytes(48000*8*5))
    print(json.dumps([base64.b64encode(packet).decode() for packet in fragments(io.BytesIO(data))]))
`],{encoding:'utf8',maxBuffer:4*1024*1024,timeout:30000});
  if(generated.status===77){console.log('SKIP  Browser decoder fixture requires FFmpeg');return;}
  assert.equal(generated.status,0,generated.stderr);
  await page.evaluate(chunks=>{
    const host=document.createElement('div'), box=document.createElement('section'), movie=document.createElement('video');
    host.id='mux-fixture';
    Object.assign(host.style,{position:'fixed',inset:'0',background:'#131313',zIndex:2147483647});
    movie.width=250;movie.playsInline=true;
    host.append(box,movie);document.body.append(host);
    const result={resets:0,seeks:0,loads:0};
    movie.addEventListener('seeking',()=>result.seeks++);
    movie.addEventListener('loadstart',()=>result.loads++);
    const app=window.MarianaProgramme.mount({container:box,movie,relay:true,quality:{value:'360'},
      begin(){},release(){result.resets++;},display(){},
      async request({index,stop,batch}){
        if(stop)return {};
        if(index>=chunks.length)return {phase:'waiting'};
        const next=Math.min(chunks.length,index+batch);
        const header=JSON.stringify({stream:'test',index,next,video:true,speed:1,start:0})+'\n';
        return Uint8Array.from(header+chunks.slice(index,next).map(x=>atob(x)).join(''),s=>s.charCodeAt(0)).buffer;
      }});
    app.grant(true);
    window.muxFixture={app,result,host,movie};
  },JSON.parse(generated.stdout));
  try{
    await page.click('#mux-fixture button');
    await page.waitForFunction(()=>{
      const {movie,host}=window.muxFixture;
      return movie.currentTime>1.3 || movie.error || host.querySelector('button').textContent==='Tap to play';
    },null,{timeout:15000});
    if(await page.locator('#mux-fixture button').textContent()==='Tap to play')await page.click('#mux-fixture button');
    await page.waitForFunction(()=>window.muxFixture.movie.currentTime>1.3,null,{timeout:10000});
    const counts=await page.evaluate(()=>{
      const {result,movie}=window.muxFixture;
      return {...result,width:movie.videoWidth,muted:movie.muted};
    });
    assert.deepEqual(counts,{loads:1,seeks:0,resets:0,width:320,muted:false});
    console.log('PASS  Combined H.264 and AAC in one browser decoder with no corrective seeks');
  }finally{
    await page.evaluate(()=>{const f=window.muxFixture;f.app.grant(false);f.host.remove();delete window.muxFixture;});
  }
}

async function launch() {
  const require = createRequire(import.meta.url);
  const {chromium} = require('playwright');
  const candidates = [process.env.MARIANA_TEST_BROWSER, chromium.executablePath(),
    ...[process.env['ProgramFiles(x86)'], process.env.ProgramFiles, process.env.LOCALAPPDATA]
      .filter(Boolean).flatMap(dir => [resolve(dir, 'Microsoft/Edge/Application/msedge.exe'),
        resolve(dir, 'Google/Chrome/Application/chrome.exe')]), '/usr/bin/chromium'];
  const executablePath = candidates.find(file => file && existsSync(file));
  if (!executablePath) throw Error('No local Chromium, Edge or Chrome installation found.');
  return chromium.launch({executablePath, headless:true});
}
const browser = process.argv.includes('--http') ? null : await launch();
const host = spawn(process.env.MARIANA_TEST_PYTHON || 'python', ['-B', '-u', 'tests/controller_fixture.py'],
  {stdio:['pipe', 'pipe', 'inherit']});
const input = createInterface({input:host.stdout})[Symbol.asyncIterator]();
async function step(command) {
  if (command) host.stdin.write(command+'\n');
  const reply = await input.next();
  assert.ok(!reply.done, 'Controller fixture ended early');
  return JSON.parse(reply.value);
}
const errors = [];
try {
  const invite = await step();
  const origin = new URL(invite).origin;
  assert.equal(new URL(invite).hostname, '127.0.0.1');
  async function exerciseHTTP() {
    const invitation = new URL(invite).hash.slice(6);
    async function post(token, route, data = {}, status = 200) {
      const response = await fetch(origin+'/api/'+route,{method:'POST',redirect:'error',
        headers:{'Content-Type':'application/json',Origin:origin,Authorization:'Bearer '+token},
        body:JSON.stringify(data),signal:AbortSignal.timeout(5000)});
      assert.equal(response.status,status,route+' returned '+response.status);
      return response.json();
    }
    async function connect(name, access) {
      const pending = await post(invitation,'pair',{name});
      assert.equal(pending.token,undefined);
      assert.deepEqual(await post(pending.ticket,'pair',{waiting:true}),{pending:true});
      await step('web approve '+pending.code+' '+access);
      return post(pending.ticket,'pair',{waiting:true});
    }
    let full = await connect('Phone','all --timing phone');
    const guest = await connect('Guest','view');
    const ask = {command:'lyrics current',occurrence:'first'};
    await post(guest.token,'command',ask,403);
    await post(full.token,'command',ask,202);
    assert.deepEqual(await step('next'),['lyrics current','first',null]);
    const {lyrics} = await post(full.token,'state',{lyrics:true});
    assert.equal(lyrics.active.text,'First line');
    const followed = await post(full.token,'state',{lyrics:true,followListener:true});
    assert.equal(followed.lyrics.active.text,'Delayed cue');
    assert.equal(followed.playback.listener_target.delay,1.8);
    assert.equal((await post(guest.token,'state',{lyrics:true,followListener:true})).lyrics,undefined);
    assert.equal(await step('next'),null);
    assert.equal((await post(guest.token,'state',{lyrics:true})).lyrics,undefined);
    await delay(100);
    await post(full.token,'command',{...ask,command:'lyrics pick 2',lyricsTicket:lyrics.ticket},202);
    assert.deepEqual(await step('next'),['lyrics pick 2','first',19]);
    assert.equal((await post(full.token,'state',{lyrics:true})).lyrics.active.text,'Alternate line');
    const old = full;
    full = await post(old.reloadTicket,'pair',{reload:true});
    assert.equal(full.device,old.device);
    assert.deepEqual(full.rights,old.rights);
    await post(old.reloadTicket,'pair',{reload:true},410);
    await post(old.token,'state',{},410);
    assert.equal(await step('next'),null);
    for (const action of ['download-art','download-audio']) {
      const payload = {action,occurrence:'first'};
      await post(guest.token,'control',payload,403);
      await delay(110);
      await post(full.token,'control',payload,202);
      assert.match((await step('next'))[0],/Download current/);
    }
    const art = await fetch(origin+'/api/current-image',{method:'POST',redirect:'error',
      headers:{'Content-Type':'application/json',Origin:origin,Authorization:'Bearer '+full.token},
      body:JSON.stringify({key:'test-cover'}),signal:AbortSignal.timeout(5000)});
    assert.equal(art.status,200);
    assert.equal(art.headers.get('content-type'),'image/png');
    assert.ok((await art.arrayBuffer()).byteLength>0);
    await post(guest.token,'current-image',{key:'test-cover'},403);
    await delay(110);
    await post(full.token,'command',{...ask,command:'lyrics offset -100'},202);
    assert.deepEqual(await step('next'),['lyrics offset -100','first',null]);
    assert.equal((await post(full.token,'state',{lyrics:true})).lyrics.offset_ms,-100);
    await delay(110);
    const automatic = await post(full.token,'state',{lyrics:true,timing:{
      occurrence:'first',autoRoom:'r'.repeat(22),autoLag:5800,follow:true,
    }});
    assert.equal(automatic.deviceTiming.source,'browser');
    assert.equal(automatic.deviceTiming.lagMs,5800);
    assert.equal(automatic.playback.listener_target.timingRoom,'r'.repeat(22));
    assert.equal(automatic.lyrics.offset_ms,-100);
    assert.equal(automatic.session.expirySeconds,null);
    const timing={occurrence:'first',code:'11223344',follow:true};
    const linked=await post(full.token,'state',{lyrics:true,timing});
    assert.equal(linked.deviceTiming.source,'measured');
    assert.equal(linked.deviceTiming.lagMs,5800);
    assert.equal(linked.lyrics.active.text,'Delayed cue');
    const settings={baseMs:3900,trimMs:-400,occurrence:'first'};
    await post(guest.token,'lyric-timing',settings,403);
    await post(full.token,'lyric-timing',settings);
    const saved=await post(full.token,'state',{lyrics:true,timing});
    assert.equal(saved.deviceTiming.lagMs,3900);
    assert.equal(saved.deviceTiming.trimMs,-400);
    assert.equal(saved.lyrics.offset_ms,-100);
    assert.equal(await step('next'),null);
    console.log('PASS  Linked device timing, per-song adjustment and guest isolation');
    console.log('PASS  Single-use reload, scoped downloads, cover bytes and lyric timing');
    await step('web permissions 1 view');
    const {renew} = await post(full.token,'state');
    const view = await post(renew,'pair',{waiting:true});
    await post(full.token,'state',{},410);
    await post(view.token,'command',ask,403);
    await step('web revoke 1');
    await post(view.token,'state',{},410);
    assert.equal((await post(guest.token,'state')).playback.title,'Test recording');
    assert.equal(await step('next'),null);
    console.log('PASS  HTTP approval, direct lyrics, selection, access renewal and revocation');
  }
  if (browser) {
    async function pair(name, width, rights) {
      const phone = width < 600;
      const context = await browser.newContext({viewport:{width,height:844}, isMobile:phone, hasTouch:phone,
        serviceWorkers:'block', reducedMotion:'reduce'});
      await context.route('**/*', route => new URL(route.request().url()).origin === origin
        ? route.continue() : route.abort());
      const page = await context.newPage();
      page.on('pageerror', error => errors.push(error.message));
      page.setDefaultTimeout(12000);
      await page.goto(invite);
      await page.fill('#public-device',name);
      await page.click('#pair');
      await page.waitForSelector('#public-code');
      const code = await page.textContent('#public-code');
      assert.match(code,/^[0-9]{6}$/);
      assert.equal(await page.isVisible('#native-controls'),false);
      assert.equal(await step('web approve '+code+' '+rights),true);
      await page.waitForFunction(() => document.querySelector('#native-title').textContent === 'Test recording');
      assert.equal(new URL(page.url()).hash,'');
      return page;
    }
    const phone = await pair('Phone',390,'all');
    const guest = await pair('Guest',1280,'view');
    await checkMux(phone);
    // Measure the real layout synchronously without attaching any recording.
    for (const width of [320,390,1280]) {
      await phone.setViewportSize({width,height:844});
      const layout = await phone.evaluate(() => {
        const panel=document.getElementById('picture-output');
        const options=document.getElementById('picture-options');
        const before=[panel.hidden,options.hidden,options.open,document.body.dataset.mode];
        try {
          panel.hidden=options.hidden=false;
          options.open=true;
          return ['flow','console'].every(mode=>{
            document.body.dataset.mode=mode;
            const caption=document.getElementById('picture-caption'), bar=document.getElementById('watch-bar');
            const top=bar.getBoundingClientRect().top, saved=[caption.hidden,caption.textContent];
            caption.textContent='A caption long enough to wrap on a phone. '.repeat(4);
            caption.hidden=false;
            const stable=Math.abs(top-bar.getBoundingClientRect().top)<.5;
            [caption.hidden,caption.textContent]=saved;
            if(!stable)return false;
            for (const id of ['watch-prev','watch-back','watch-play','watch-ahead','watch-next','watch-mute',
                              'watch-dock','watch-pip','picture-close']) {
              const button=document.getElementById(id), icon=button.querySelector('svg');
              if(!button.getAttribute('aria-label') || !button.title || !icon ||
                 icon.getBoundingClientRect().width<16 || button.getBoundingClientRect().height<42)return false;
            }
            const rect=panel.getBoundingClientRect();
            return rect.width>0 && rect.right<=innerWidth+1 && rect.left>=-1 &&
              ['watch-play','watch-seek','watch-pip','picture-source','picture-track','picture-quality'].every(id=>{
                const b=document.getElementById(id).getBoundingClientRect();
                return b.width>0 && b.left>=rect.left-1 && b.right<=rect.right+1;
              });
          });
        } finally {
          [panel.hidden,options.hidden,options.open,document.body.dataset.mode]=before;
        }
      });
      assert.ok(layout,'Video controls must fit Flow and Console at '+width+' px');
    }
    await phone.setViewportSize({width:390,height:844});
    console.log('PASS  Phone and wide video controls in Flow and Console');
    assert.equal(await guest.isVisible('#listening-lyrics'),false);
    assert.equal(await guest.isDisabled('#native-play-pause'),true);
    assert.equal(await guest.isVisible('#native-cover-request'),false);
    assert.equal(await guest.isVisible('#native-audio-request'),false);
    console.log('PASS  Pending approval and separate full and view-only sessions');
    async function request(selector, expected) {
      const [accepted] = await Promise.all([
        phone.waitForResponse(r => r.url() === origin+'/api/command'), phone.click(selector),
      ]);
      assert.equal(accepted.status(),202);
      assert.deepEqual(await step('next'),expected);
    }
    await request('#listening-lyrics',['lyrics current','first',null]);
    await phone.getByText('Delayed cue',{exact:true}).waitFor();
    await phone.locator('#native-listener-clock').filter({hasText:'Tune-in'}).waitFor();
    assert.equal(await phone.isVisible('.lyric-follow'),false);
    // A second tab on this origin supplies only an ephemeral output-delay sample.
    await phone.evaluate(() => {
      window.clockChannel = new BroadcastChannel('mariana.delay.'+'r'.repeat(22));
      window.clockTick = setInterval(() => window.clockChannel.postMessage({
        sender:'test-tab',at:Date.now(),ms:5800,
      }),300);
    });
    await phone.locator('.lyric-adjust > summary').filter({hasText:'this browser'}).waitFor();
    await phone.click('.lyric-adjust > summary');
    await phone.locator('.lyric-timing output').filter({hasText:'5800 ms · this browser'}).waitFor();
    await phone.evaluate(() => {clearInterval(window.clockTick);window.clockChannel.close();});
    assert.equal(await step('next'),null);
    await phone.click('.lyric-follow');
    await phone.getByText('First line',{exact:true}).waitFor();
    await phone.click('.lyric-follow');
    await phone.getByText('Delayed cue',{exact:true}).waitFor();
    await phone.click('.lyric-timing summary');
    await phone.fill('[aria-label="Tune-in timing code"]','11223344');
    await phone.getByRole('button',{name:'Link',exact:true}).click();
    await phone.locator('.lyric-timing output').filter({hasText:'5800 ms · linked estimate'}).waitFor();
    await phone.fill('[aria-label="Device delay in milliseconds"]','2400');
    await phone.getByRole('button',{name:'Set delay',exact:true}).click();
    await phone.locator('.lyric-timing output').filter({hasText:'2400 ms · manual'}).waitFor();
    await phone.click('.lyric-timing summary');
    await phone.click('.lyric-follow');
    await phone.getByText('First line',{exact:true}).waitFor();
    assert.equal(await step('next'),null);
    await phone.click('.lyric-versions > summary');
    await request('.listening-lyrics button:has-text("Second version")',['lyrics pick 2','first',19]);
    await phone.getByText('Alternate line',{exact:true}).waitFor();
    for (const [label,ms] of [['Earlier','-100'],['Reset','0'],['Later','+100']]) {
      await phone.click('.lyric-timing button:has-text("'+label+'")');
      await phone.locator('.lyric-timing output').filter({hasText:'This song on this device '+ms+' ms'}).waitFor();
      assert.equal(await step('next'),null);
    }
    await phone.click('.listening-lyrics header button');
    for (const kind of ['cover','audio']) {
      phone.once('dialog', dialog => dialog.accept());
      const [response] = await Promise.all([
        phone.waitForResponse(r => r.url() === origin+'/api/control'),phone.click('#native-'+kind+'-request'),
      ]);
      assert.equal(response.status(),202);
      assert.match((await step('next'))[0],/Download current/);
      await phone.waitForFunction(() => !document.querySelector('#native-play-pause').disabled);
    }
    await phone.waitForFunction(() => document.querySelector('#native-artwork img')?.naturalWidth > 0);
    assert.match(await phone.getAttribute('#native-cover-save','href'),/^blob:/);
    assert.match(await phone.getAttribute('#native-cover-save','download'),/\.png$/);
    await phone.click('#native-artwork');
    await phone.click('.art-stage .art-close');
    await phone.reload();
    await phone.locator('#native-approval').filter({hasText:'Device 1'}).waitFor();
    await phone.waitForFunction(() => document.querySelector('#native-artwork img')?.naturalWidth > 0);
    assert.equal(await step('next'),null);
    await phone.click('button[data-panel=library]');
    await phone.waitForSelector('#native-library-results .library-result');
    for (let count = 40; count <= 400; count += 40) {
      await phone.evaluate(() => {
        const el = document.querySelector('#native-workspace');
        const list = document.querySelector('#native-library-results');
        el.scrollTop += list.getBoundingClientRect().bottom - el.getBoundingClientRect().bottom;
      });
      await phone.waitForFunction(n => document.querySelector('#native-library-results').childElementCount > n,count);
    }
    for (const width of [390,320,768,1280]) {
      await phone.setViewportSize({width,height:844});
      await phone.waitForFunction(() => {
        const box = id => document.getElementById(id).getBoundingClientRect();
        const list = document.getElementById('native-library-results');
        const input = box('native-library-query');
        const scroll = document.getElementById('native-workspace');
        const nav = box('native-flow-nav');
        const top = innerWidth <= 832 ? nav.bottom : box('native-workspace').top;
        return input.top >= top - 1 && input.bottom < box('native-transport').top &&
          getComputedStyle(list).overflowY === 'visible' && scroll.scrollWidth <= scroll.clientWidth+1;
      });
    }
    await phone.setViewportSize({width:390,height:844});
    await phone.fill('#native-library-query','Recording 407');
    await phone.locator('#native-library-count').filter({hasText:'1 of 1 recordings'}).waitFor();
    await phone.click('#native-library-top');
    await phone.waitForFunction(() => document.querySelector('#native-workspace').scrollTop < 5);
    console.log('PASS  Reload, synthetic artwork and audio requests, timing and 400+ library rows');

    await phone.click('button[data-mode=console]');
    await phone.waitForSelector('#native-console');
    await phone.click('button[data-mode=flow]');
    await phone.waitForSelector('#native-flow-nav');
    console.log('PASS  Mobile lyrics lookup and version selection, Console and Flow');
    await phone.route('**/api/state',route => route.abort('failed'),{times:1});
    await phone.waitForFunction(() => document.querySelector('#native-controls').inert);
    await phone.waitForFunction(() => !document.querySelector('#native-controls').inert);
    assert.equal(await phone.isVisible('#native-controls'),true);
    assert.equal(await step('next'),null);
    await step('web permissions 1 view');
    await phone.locator('#native-approval').filter({hasText:'View only'}).waitFor({state:'attached'});
    assert.equal(await phone.isVisible('#listening-lyrics'),false);
    assert.equal(await phone.isDisabled('#native-play-pause'),true);
    await step('web revoke 1');
    await phone.waitForSelector('#native-controls',{state:'hidden'});
    assert.equal(await guest.isVisible('#native-controls'),true);
    assert.deepEqual(errors,[]);
    console.log('PASS  Interrupted read, permission change and targeted disconnect');
  } else await exerciseHTTP();
} finally {
  host.stdin.end();
  await browser?.close();
}
