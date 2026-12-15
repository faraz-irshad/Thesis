import { expect, test } from '@playwright/test';
import { resolve } from 'node:path';

const melodyPath = resolve(process.cwd(), '../data/demo/melody_70e1704b.mid');

async function generateDemo(page) {
  await page.goto('/');
  await page.locator('input[aria-label="Upload melody MIDI file"]').setInputFiles(melodyPath);
  await page.getByRole('button', { name: 'Generate piano accompaniment' }).click();
  await expect(page.getByRole('heading', { name: 'Made around your melody' })).toBeVisible({ timeout: 15_000 });
}

// @req US-01,US-02,US-09,US-21
test('Checks that a demo upload creates music and offers music and audio downloads.', async ({ page }) => {
  await generateDemo(page);

  const midiDownload = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Download MIDI' }).click();
  expect((await midiDownload).suggestedFilename()).toMatch(/^[a-f0-9]+-baroque\.mid$/);
  const wavDownload = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Download WAV' }).click();
  expect((await wavDownload).suggestedFilename()).toMatch(/^[a-f0-9]+-baroque\.wav$/);
});

// @req US-04
test('Checks that unsupported uploads are rejected with a clear message.', async ({ page }) => {
  await page.goto('/');
  await page.locator('input[aria-label="Upload melody MIDI file"]').setInputFiles({
    name: 'notes.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('not midi'),
  });
  await page.getByRole('button', { name: 'Generate piano accompaniment' }).click();

  await expect(page.getByRole('heading', { name: 'Invalid MIDI file' })).toBeVisible();
  await expect(page.getByText('Choose a MIDI file ending in .mid or .midi.')).toBeVisible();
});

// @req US-03
test('Checks that a disconnected service warns the user and disables music creation.', async ({ page }) => {
  await page.route('**/api/health', (route) => route.abort());
  await page.goto('/');
  await expect(page.getByText('Local generation service is disconnected')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Generate piano accompaniment' })).toBeDisabled();
});

// @req US-12
test('Checks that closing the app shows that the session has ended.', async ({ page }) => {
  await generateDemo(page);
  await page.getByRole('button', { name: 'Close app' }).click();

  await expect(page.getByRole('heading', { name: 'Session ended' })).toBeVisible();
});