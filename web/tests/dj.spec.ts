import { expect, test, type Locator } from '@playwright/test';

function tone(name:string, side:number, hz:number, pulse?:{bpm:number,offset:number}) {
  const rate=16000, size=rate*12*4, buffer=Buffer.alloc(44+size);
  buffer.write('RIFF'); buffer.writeUInt32LE(size+36,4); buffer.write('WAVEfmt ',8);
  buffer.writeUInt32LE(16,16); buffer.writeUInt16LE(1,20); buffer.writeUInt16LE(2,22);
  buffer.writeUInt32LE(rate,24); buffer.writeUInt32LE(rate*4,28); buffer.writeUInt16LE(4,32);
  buffer.writeUInt16LE(16,34); buffer.write('data',36); buffer.writeUInt32LE(size,40);
  for(let i=0;i<size/4;i++) {
    const t=i/rate, beat=pulse ? (t-pulse.offset) % (60/pulse.bpm) : 0;
    const gain=pulse ? (t<pulse.offset ? 0 : Math.exp(-100*beat)) : 1;
    buffer.writeInt16LE(Math.round(gain*12000*Math.sin(i*2*Math.PI*hz/rate)),44+i*4+side*2);
  }
  return {name,mimeType:'audio/wav',buffer};
}

test('Flow starts a differently paced deck in sync and Console can correct its reference grid', async ({page}) => {
  await page.goto('/?view=flow');
  await page.getByRole('button',{name:'Studio',exact:true}).click();
  await page.locator('#dj-open').click();
  const [a,b]=await page.locator('.dj-deck').all();
  await a.locator('input[type=file]').setInputFiles(tone('left-120.wav',0,400,{bpm:120,offset:.18}));
  await b.locator('input[type=file]').setInputFiles(tone('right-100.wav',1,400,{bpm:100,offset:.21}));
  // Use the same half-BPM accuracy as the engine's PCM fixtures. The two
  // decks must still align to the actual measured grid and the recorded beats.
  async function measuredBpm(deck: Locator, target: number) {
    await expect(deck.locator('[data-ui=tempo]')).toHaveText(/^\d+\.\d BPM · estimated$/);
    const bpm = Number(await deck.locator('[data-ui=bpm]').inputValue());
    expect(Math.abs(bpm - target)).toBeLessThanOrEqual(0.5);
    await expect(deck.locator('[data-ui=tempo]')).toHaveText(`${bpm.toFixed(1)} BPM · estimated`);
    return bpm;
  }
  const reference = await measuredBpm(a, 120);
  const follower = await measuredBpm(b, 100);
  const ratio = reference / follower;
  await a.locator('[data-ui=play]').click();
  await b.getByRole('button',{name:'Start in sync with A'}).click();
  await expect(b.locator('[data-ui=play]')).toHaveText('Pause');
  await expect(b.locator('[data-ui=rate-value]')).toHaveText(`${ratio.toFixed(2)}×`);
  await expect(b.locator('[data-ui=tempo]')).toHaveText(`${(follower * ratio).toFixed(1)} BPM · estimated`);
  await expect(page.locator('#dj-cross')).toHaveValue('0');
  await page.locator('nav [data-mode=console]').click();
  await page.locator('#cmd').fill('dj grid B 100 0.21'); await page.locator('#command').getByRole('button', { name: 'Run', exact: true }).click();
  await expect(b.locator('[data-ui=tempo]')).toHaveText(`${(100 * ratio).toFixed(1)} BPM · manual`);
  await page.locator('#cmd').fill('dj sync B'); await page.locator('#command').getByRole('button', { name: 'Run', exact: true }).click();
  await page.locator('#cmd').fill('dj crossfade 50'); await page.locator('#command').getByRole('button', { name: 'Run', exact: true }).click();
  await page.locator('#cmd').fill('dj record start'); await page.locator('#command').getByRole('button', { name: 'Run', exact: true }).click();
  await expect(page.locator('#dj-record-time')).toContainText('0:02');
  await page.locator('#cmd').fill('dj record stop'); await page.locator('#command').getByRole('button', { name: 'Run', exact: true }).click();
  await expect(page.locator('#dj-save')).toHaveAttribute('href',/^blob:/);
  const deltas = await page.locator('#dj-save').evaluate(async (anchor:HTMLAnchorElement) => {
    const pcm = new DataView(await (await fetch(anchor.href)).arrayBuffer());
    const sampleRate = pcm.getUint32(24,true), frames = pcm.getUint32(40,true)/4;
    const onsets = (channel:number) => {
      const times:number[] = [];
      let last = -sampleRate;
      for (let i=0;i<frames;i++) {
        if (i-last > sampleRate*.25 && Math.abs(pcm.getInt16(44+i*4+channel*2,true))>850) {
          times.push(i/sampleRate); last=i;
        }
      }
      return times;
    };
    const left = onsets(0), right = onsets(1);
    return left.slice(1,-1).map(t => Math.min(...right.map(other => Math.abs(t-other))));
  });
  expect(deltas.length).toBeGreaterThanOrEqual(2);
  for (const delta of deltas) expect(delta).toBeLessThan(.025);
});

test('Console and Flow record the same stereo master across a live crossfade', async ({page}) => {
  await page.goto('/');
  const cmd=async (line:string) => { await page.locator('#cmd').fill(line); await page.locator('#command').getByRole('button', { name: 'Run', exact: true }).click(); };
  await cmd('dj');
  const [a,b]=await page.locator('.dj-deck').all();
  await a.locator('input[type=file]').setInputFiles(tone('left.wav',0,300));
  await expect(a.locator('h3')).toHaveText('left.wav');
  await b.locator('input[type=file]').setInputFiles(tone('right.wav',1,600));
  await expect(b.locator('h3')).toHaveText('right.wav');
  await cmd('dj crossfade 0');
  await cmd('dj play A'); await expect(a.locator('[data-ui=play]')).toHaveText('Pause');
  await cmd('dj play B'); await expect(b.locator('[data-ui=play]')).toHaveText('Pause');
  await page.locator('nav [data-mode=flow]').click();
  await page.getByRole('button',{name:'Studio',exact:true}).click();
  await page.locator('#dj-record').click();
  await expect(page.locator('#dj-record-time')).toContainText('0:01');
  await page.locator('#dj-cross').focus(); await page.locator('#dj-cross').press('End');
  await expect(page.locator('#dj-record-time')).toContainText('0:03');
  await page.locator('#dj-record').click();
  await expect(page.locator('#dj-save')).toBeVisible();
  const [firstL,firstR,lastL,lastR] = await page.locator('#dj-save').evaluate(async (el:HTMLAnchorElement) => {
    const v = new DataView(await (await fetch(el.href)).arrayBuffer());
    const rate=v.getUint32(24,true), frames=v.getUint32(40,true)/4;
    const rms=(frame:number,ch:number) => {
      let sum=0; for(let i=0;i<rate/5;i++) sum+=v.getInt16(44+4*(i+frame)+ch*2,true)**2; return Math.sqrt(sum/(rate/5));
    };
    return [rms(rate/4,0),rms(rate/4,1),rms(frames-rate/2,0),rms(frames-rate/2,1)];
  });
  expect(firstL).toBeGreaterThan(1000); expect(firstR).toBeLessThan(firstL/50);
  expect(lastR).toBeGreaterThan(1000); expect(lastL).toBeLessThan(lastR/50);
});

test('Flow loads library tracks onto aligned scopes and recalls visual hot cues', async ({page}) => {
  await page.goto('/?view=flow');
  await page.locator('#files').setInputFiles([tone('Left fixture.wav',0,300),tone('Right fixture.wav',1,600)]);
  await page.getByRole('button',{name:'Studio',exact:true}).click();
  await page.locator('#dj-open').click();
  const first = page.locator('#dj-crate-list li').filter({hasText:'Left fixture'});
  await first.getByRole('button',{name:/into deck A/}).click();
  const second = page.locator('#dj-crate-list li').filter({hasText:'Right fixture'});
  await second.getByRole('button',{name:/into deck B/}).click();
  const a = page.locator('.dj-deck[data-deck=A]');
  await expect(a.locator('h3')).toHaveText('Left fixture.wav');
  await expect(page.locator('.dj-deck[data-deck=B] h3')).toHaveText('Right fixture.wav');
  const scopes = page.locator('#dj-waveforms canvas');
  await expect(scopes).toHaveCount(2);
  await expect.poll(() => scopes.evaluateAll(canvases => canvases.map(node => {
    const canvas = node as HTMLCanvasElement;
    return canvas.getContext('2d')!.getImageData(0,0,canvas.width,canvas.height).data.some((channel,index) =>
      index % 4 === 0 && (channel === 169 || channel === 239));
  }))).toEqual([true,true]);
  const overview = a.locator('canvas');
  const size = await overview.boundingBox();
  if (!size) throw new Error('The deck overview is missing');
  await overview.click({position:{x:size.width/2,y:size.height/2}});
  await a.getByRole('button',{name:'Set cue 1'}).click();
  await expect(a.getByRole('button',{name:/Jump to cue 1/})).toHaveAttribute('data-cued','true');
  await overview.click({position:{x:6,y:size.height/2}});
  await a.getByRole('button',{name:/Jump to cue 1/}).click();
  await expect.poll(async () => Math.abs(Number(await a.locator('[data-ui=seek]').inputValue()) - 6)).toBeLessThan(0.08);
  await a.getByRole('button',{name:'Clear cue 1'}).click();
  await expect(a.getByRole('button',{name:'Set cue 1'})).toBeEnabled();
});
