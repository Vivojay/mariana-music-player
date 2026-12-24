// Run from the repository root. Approval goes over a private stdin pipe, never HTTP.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {existsSync} from 'node:fs';
import {createRequire} from 'node:module';
import {resolve} from 'node:path';
import {createInterface} from 'node:readline';
import {setTimeout as delay} from 'node:timers/promises';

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
    const full = await connect('Phone','all');
    const guest = await connect('Guest','view');
    const ask = {command:'lyrics current',occurrence:'first'};
    await post(guest.token,'command',ask,403);
    await post(full.token,'command',ask,202);
    assert.deepEqual(await step('next'),['lyrics current','first',null]);
    const {lyrics} = await post(full.token,'state',{lyrics:true});
    assert.equal(lyrics.active.text,'First line');
    assert.equal((await post(guest.token,'state',{lyrics:true})).lyrics,undefined);
    await delay(100);
    await post(full.token,'command',{...ask,command:'lyrics pick 2',lyricsTicket:lyrics.ticket},202);
    assert.deepEqual(await step('next'),['lyrics pick 2','first',19]);
    assert.equal((await post(full.token,'state',{lyrics:true})).lyrics.active.text,'Alternate line');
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
    assert.equal(await guest.isVisible('#listening-lyrics'),false);
    assert.equal(await guest.isDisabled('#native-play-pause'),true);
    console.log('PASS  Pending approval and separate full and view-only sessions');
    async function request(selector, expected) {
      const [accepted] = await Promise.all([
        phone.waitForResponse(r => r.url() === origin+'/api/command'), phone.click(selector),
      ]);
      assert.equal(accepted.status(),202);
      assert.deepEqual(await step('next'),expected);
    }
    await request('#listening-lyrics',['lyrics current','first',null]);
    await phone.getByText('First line',{exact:true}).waitFor();
    await request('.listening-lyrics button:has-text("Second version")',['lyrics pick 2','first',19]);
    await phone.getByText('Alternate line',{exact:true}).waitFor();
    await phone.click('.listening-lyrics header button');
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
