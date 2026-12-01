import { readFileSync } from 'node:fs';
import { expect, test } from '@playwright/test';

test('the portable Mixxx handoff keeps the loaded deck when switching from Console to Flow', async ({ page }) => {
  await page.goto('/?view=console');
  const input = page.getByRole('combobox', { name: 'Player command' });
  async function submit(line: string) {
    await input.fill(line);
    await input.press('Enter');
  }

  await input.fill('dj mix');
  await expect(page.locator('#cmd-suggestions').getByRole('option').first()).toContainText('mixxx');
  await submit('dj mixxx');
  await expect(page.locator('#dj-studio')).toBeVisible();
  await expect(page.locator('#dj-status')).toContainText('To launch Mixxx, enter dj mixxx in desktop Mariana');
  await expect(page.locator('#dj-title')).toBeFocused();

  const deckA = page.locator('.dj-deck[data-deck=A]');
  await deckA.locator('input[type=file]').setInputFiles({
    name: 'on-phone.wav',
    mimeType: 'audio/wav',
    buffer: readFileSync('res/karaoke/practice-duet.wav'),
  });
  await expect(deckA.locator('h3')).toHaveText('on-phone.wav');

  await page.getByRole('button', { name: 'Flow', exact: true }).click();
  await page.locator('#flow-command').click();
  await submit('dj MIXXX');
  await expect(page.locator('body')).toHaveAttribute('data-workspace', 'studio');
  await expect(page.locator('#flow-command')).toHaveAttribute('aria-expanded', 'false');
  await expect(page.locator('#dj-status')).toBeVisible();
  await expect(page.locator('#dj-title')).toBeFocused();
  await expect(deckA.locator('h3')).toHaveText('on-phone.wav');
});
