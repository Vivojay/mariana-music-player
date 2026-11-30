import { readFileSync } from 'node:fs';
import { expect, test } from '@playwright/test';

test('an imported recording plays from a named route after reload and Flow highlights the selected edge', async ({page}) => {
  await page.goto('/');
  await page.locator('#files').setInputFiles({name:'practice.wav',mimeType:'audio/wav',
    buffer:readFileSync('res/karaoke/practice-duet.wav')});
  await expect(page.locator('#local-library-rows')).toContainText('practice.wav');
  async function run(line: string) {
    await page.locator('#cmd').fill(line);
    await page.locator('#command button[type=submit], #command button:not([type])').first().click();
  }
  await run('forward bind practice 1');
  await expect(page.locator('#transcript')).toContainText('Media forwarding graph saved.');
  await run('forward add show practice');
  await expect.poll(async () => (await page.locator('#transcript').textContent())?.match(/Media forwarding graph saved\./g)?.length).toBe(2);
  await page.reload();
  await run('play @show');
  await expect(page.locator('#transcript')).toContainText('@show -> @practice [library:');
  await expect(page.locator('#title')).toHaveText('practice.wav');
  await expect(page.locator('#play')).toHaveText('Pause');
  await page.locator('nav [data-mode=flow]').click();
  await page.locator('#workspace-navigation [data-area=library]').click();
  await page.locator('#forward-panel summary').click();
  await page.locator('#forward-start').fill('show');
  await page.locator('#forward-view button').click();
  await expect(page.locator('#forward-graph')).toContainText('* @show -> @practice');
  await expect(page.locator('#forward-diagram [data-from="show"][data-to="practice"]')).toHaveAttribute('data-selected', 'true');
  await page.locator('#forward-start').fill('unknown');
  await page.locator('#forward-view button').click();
  await expect(page.locator('#forward-diagram svg')).toHaveCount(0);
  await expect(page.locator('#forward-graph')).toContainText('No bound terminal');
  await page.locator('nav [data-mode=console]').click();
  await run('forward viewgraph show --visual');
  await expect(page.locator('#forward-diagram [data-node="practice"]')).toBeVisible();
  await expect(page.locator('#forward-start')).toHaveValue('show');
});
