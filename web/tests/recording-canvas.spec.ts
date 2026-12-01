import { expect, test } from '@playwright/test';

// One second of silent 32 × 32 VP8 video, generated from a solid color.
const clip = Buffer.from('GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibUKHgQJChYECGFOAZwEAAAAAAAIpEU2bdLpNu4tTq4QVSalmU6yBoU27i1OrhBZUrmtTrIHWTbuMU6uEElTDZ1OsggEjTbuMU6uEHFO7a1OsggIT7AEAAAAAAABZAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAVSalmsCrXsYMPQkBNgIxMYXZmNjEuNy4xMDNXQYxMYXZmNjEuNy4xMDNEiYhAj0AAAAAAABZUrmvIrgEAAAAAAAA/14EBc8WIPdk+rDGm4vqcgQAitZyDdW5kiIEAhoVWX1ZQOIOBASPjg4QdzWUA4JCwgSC6gSCagQJVsIRVuYEBElTDZ/tzc59jwIBnyJlFo4dFTkNPREVSRIeMTGF2ZjYxLjcuMTAzc3PWY8CLY8WIPdk+rDGm4vpnyKFFo4dFTkNPREVSRIeUTGF2YzYxLjE5LjEwMSBsaWJ2cHhnyKFFo4hEVVJBVElPTkSHkzAwOjAwOjAxLjAwMDAwMDAwMAAfQ7Z16+eBAKO9gQAAgNACAJ0BKiAAIAAARwiFhYiZhIgCAgJ1qgP4AgghHPLQ/vtol/9Js8TZ4mz5JH/7R9+0fftH3/tBIKOngQH0ANEBAAUQrAAYAB5X9AwANQcA/upl+c8PM8PMxb/wq3DEMnQAHFO7a5G7j7OBALeK94EB8YIBo/CBAw==', 'base64');
const canvasFile = { name: 'loop.webm', mimeType: 'video/webm', buffer: clip };

test('edition-bound canvas survives reload, follows playback and honors reduced motion', async ({ page }) => {
  await page.goto('/');
  await page.locator('#cmd').fill('tone sine 440 --seconds 55');
  await page.locator('#command').getByRole('button', { name: 'Run', exact: true }).click();
  await expect(page.locator('#duration')).toHaveText('0:55');
  await expect(page.locator('#play')).toHaveText('Pause');
  const canvas = page.locator('#recording-canvas');
  await page.getByText('Recording canvas', { exact: true }).click();
  await expect(page.locator('#canvas-file')).toBeEnabled();
  await page.locator('#canvas-file').setInputFiles(canvasFile);
  await expect(page.locator('#canvas-status')).toHaveText('Canvas saved for this recording.');
  await expect(canvas).toBeVisible();
  expect(await canvas.evaluate((node: HTMLVideoElement) => node.muted && node.loop && !node.paused)).toBe(true);

  await page.emulateMedia({ reducedMotion: 'reduce' });
  await expect(canvas).toBeHidden();
  expect(await canvas.evaluate((node: HTMLVideoElement) => node.paused)).toBe(true);
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await expect(canvas).toBeVisible();
  await page.locator('#play').click();
  await expect(canvas).toBeHidden();

  // An independently generated edition can have exactly the same title.
  await page.locator('#cmd').fill('tone sine 440 --seconds 55');
  await page.locator('#command').getByRole('button', { name: 'Run', exact: true }).click();
  await expect(page.locator('#queue li')).toHaveCount(2);
  await expect(canvas).not.toHaveAttribute('src', /.+/);
  await page.locator('#queue li button').first().click();
  await expect(canvas).toBeVisible();
  await page.reload();
  await page.locator('#play').click();
  await expect(canvas).toBeVisible();

  await page.getByText('Recording canvas', { exact: true }).click();
  await page.locator('#canvas-file').setInputFiles({ name: 'invalid.webm', mimeType: 'video/webm', buffer: Buffer.from('invalid') });
  await expect(page.locator('#canvas-status')).toHaveText('The browser could not read this canvas video.');
  await expect(canvas).toBeVisible();
  await page.locator('#canvas-clear').click();
  await expect(page.locator('#canvas-status')).toHaveText('Canvas cleared.');
  await expect(canvas).not.toHaveAttribute('src', /.+/);
});
