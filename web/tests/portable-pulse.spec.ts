import { expect, test } from '@playwright/test';

test('portable Pulse controls the local worklet from Flow and Console', async ({ page }) => {
  await page.goto('/?view=console');
  const run = async (text: string) => {
    await page.locator('#cmd').fill(text);
    await page.locator('#command').getByRole('button', { name: 'Run', exact: true }).click();
  };
  await run('tone sine 440 --seconds 50');
  await expect(page.locator('#duration')).toHaveText('0:50');
  if (await page.locator('#play').innerText() === 'Play') await page.locator('#play').click();
  await expect(page.locator('#play')).toHaveText('Pause');
  await page.locator('nav [data-mode=flow]').click();
  await page.locator('#workspace-navigation [data-area=studio]').click();
  await page.locator('#fx-pulse > summary').click();
  const panel = page.locator('#fx-pulse-panel');
  await expect(panel.locator('.msd-pads button')).toHaveCount(72);
  await panel.getByLabel('Pulse bank', { exact: true }).selectOption('4');
  await panel.getByRole('button', {name:'Load bank', exact:true}).click();
  await panel.getByRole('button', {name:'time 31 1/2 Speed', exact:true}).click();
  await panel.getByRole('button', {name:'Enable', exact:true}).click();
  await expect(page.locator('#fx-level')).toContainText('Pulse T31 / V1');
  await page.locator('nav [data-mode=console]').click();
  await run('fx pulse steps volume 3 100 0 50 0');
  await expect(page.locator('#fx-level')).toContainText('Pulse T31 / V3');
  await run('fx save gates');
  await expect(page.locator('#fx-note')).toContainText('Saved gates');
  await run('fx off');
  await expect(page.locator('#fx-level')).toContainText('No active local signal');
  await run('fx load gates');
  await expect(page.locator('#fx-level')).toContainText('Pulse T31 / V3');
  await page.locator('nav [data-mode=flow]').click();
  await page.locator('#workspace-navigation [data-area=studio]').click();
  await expect(panel.getByRole('button', {name:'volume 3 Custom volume 3', exact:true})).toHaveAttribute('aria-pressed','true');
  await panel.getByRole('button', {name:'Bypass', exact:true}).click();
  await expect(page.locator('#fx-level')).toContainText('No active local signal');
});

test('compare two factory envelopes without changing playback pads', async ({page}) => {
  await page.goto('/?view=flow');
  await page.locator('#workspace-navigation [data-area=studio]').click();
  await page.locator('#fx-pulse > summary').click();
  const desk = page.locator('#fx-pulse-panel');
  const liveBank = desk.getByLabel('Pulse bank', {exact:true});
  const original = await liveBank.inputValue();
  await liveBank.selectOption('4');
  await desk.getByRole('button', {name:'Preview bank',exact:true}).click();
  const library = desk.getByLabel('Factory bank', {exact:true});
  await expect(library).toHaveValue('3');
  await desk.getByRole('button', {name:'Pin reference',exact:true}).click();
  await library.selectOption('14');
  await expect(desk.locator('.msd-preview canvas')).toHaveCount(2);
  await expect(desk.locator('.msd-pads button')).toHaveCount(36);
  await desk.getByRole('button', {name:'Pulse',exact:true}).click();
  await expect(liveBank).toHaveValue(original);
});
