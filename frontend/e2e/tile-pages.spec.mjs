/**
 * A second page of tiles, in a real browser (pages/window-pages.js): the crawl
 * harness's kitchen with tiles for any device past its row (`?devices=1`,
 * src/harness/crawl-harness.js), served by Vite. No server and no Home
 * Assistant: a press is recorded (window.__crawlCalls), never sent.
 *
 * A swipe with a finger (Chromium's touch events, as a wall's touchscreen
 * sends them) and with a mouse turns to page two; the dots follow; a swipe's
 * closing tap presses nothing; Page Up comes back; the first page is the
 * calm one. Run on its own: `npx playwright test e2e/tile-pages.spec.mjs`.
 */

import { spawn } from 'node:child_process';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { expect, test } from '@playwright/test';

const here = dirname(fileURLToPath(import.meta.url));
const PORT = 5000 + Math.floor(Math.random() * 900);
const BASE = `http://127.0.0.1:${PORT}`;
let vite;

test.beforeAll(async () => {
  vite = spawn('npx', ['vite', '--config', 'vite.crawl.config.mjs', '--host', '127.0.0.1', '--port', String(PORT), '--strictPort'], {
    cwd: join(here, '..'), stdio: 'ignore',
  });
  const until = Date.now() + 60_000;
  for (;;) {
    try {
      if ((await fetch(`${BASE}/crawl/index.html`)).ok) break;
    } catch {
      /* not up yet */
    }
    if (Date.now() > until) throw new Error('vite did not start');
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
});

test.afterAll(() => vite?.kill());

test.use({ viewport: { width: 1280, height: 800 }, hasTouch: true });

const labels = (page) => page.$$eval('.hd-win__tiles > .hd-win__tile', (nodes) => nodes.map((n) => n.querySelector('.hd-win__tile-label span')?.textContent ?? ''));
const current = (page) => page.$$eval('.hd-win__page-dot', (dots) => dots.findIndex((d) => d.classList.contains('is-current')));

async function touchSwipe(page, from, to) {
  const cdp = await page.context().newCDPSession(page);
  const point = (x, y) => [{ x, y, id: 1, radiusX: 4, radiusY: 4, force: 1 }];
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: point(from.x, from.y) });
  for (let i = 1; i <= 8; i += 1) {
    const x = from.x + ((to.x - from.x) * i) / 8;
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: point(x, from.y) });
  }
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
}

test('swipes to page two and back', async ({ page }) => {
  await page.goto(`${BASE}/crawl/index.html?board=kitchen&devices=1`);
  await page.waitForSelector('.hd-win__pages');
  const first = await labels(page);
  expect(first).toHaveLength(6);
  expect(await current(page)).toBe(0);
  expect(await page.locator('.hd-win__page-dot').count()).toBeGreaterThanOrEqual(2);

  const row = await page.locator('.hd-win__tiles').boundingBox();
  const y = row.y + row.height / 2;
  await touchSwipe(page, { x: row.x + row.width * 0.8, y }, { x: row.x + row.width * 0.2, y });
  await expect.poll(() => current(page)).toBe(1);
  const second = await labels(page);
  expect(second.some((label) => first.includes(label))).toBe(false);
  await expect(page.locator('.hd-win__pages')).toContainText('Page 2 of');
  // The swipe's closing tap pressed nothing.
  expect(await page.evaluate(() => globalThis.__crawlCalls.length)).toBe(0);

  // A mouse drag the other way, then the keys.
  await page.mouse.move(row.x + row.width * 0.2, y);
  await page.mouse.down();
  await page.mouse.move(row.x + row.width * 0.8, y, { steps: 8 });
  await page.mouse.up();
  await expect.poll(() => current(page)).toBe(0);
  expect(await labels(page)).toEqual(first);
  await page.keyboard.press('PageDown');
  await expect.poll(() => current(page)).toBe(1);
  await page.keyboard.press('PageUp');
  await expect.poll(() => current(page)).toBe(0);
  expect(await page.evaluate(() => globalThis.__crawlCalls.length)).toBe(0);
});

test('quiet until it matters: the washer that finished and the open door ask for a look', async ({ page }) => {
  await page.goto(`${BASE}/crawl/index.html?board=kitchen&devices=1`);
  await page.waitForSelector('.hd-win__pages');
  const dots = await page.locator('.hd-win__page-dot').count();
  const looks = new Set();
  const seen = new Set();
  for (let n = 0; n < dots; n += 1) {
    for (const label of await labels(page)) seen.add(label);
    const here = await page.$$eval('.hd-win__tile.is-attention', (nodes) => nodes.map((x) => x.querySelector('.hd-win__tile-label span')?.textContent));
    for (const label of here) looks.add(label);
    await page.keyboard.press('PageDown');
  }
  for (const label of ['Inside', 'Coffee maker', 'Back door', 'Dryer', 'Washer', 'Vacuum', 'Alarm']) expect(seen.has(label)).toBe(true);
  expect(looks.has('Washer')).toBe(true);
  expect(looks.has('Back door')).toBe(true);
  for (const calm of ['Inside', 'Coffee maker', 'Dryer', 'Vacuum', 'Alarm']) expect(looks.has(calm)).toBe(false);
});
