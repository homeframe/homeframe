/**
 * Games other people wrote (#355, docs/GAME-PACKAGES.md): their sandbox, in a
 * real browser. It is the custom tiles' (custom-tiles-sandbox.spec.mjs holds
 * that frame, its policy, its keeper and its watchdog to account); this file is
 * what a game adds to it: the messages to phones, the players' names, and the
 * frame a phone draws in.
 *
 * Real here: both frame documents and every header, built by the server's own
 * code (backend/homeframe/games/packages/frame.py), and the page's side of them
 * (src/core/sandbox-frame.js, custom-tiles.js, game-frame.js). A stand-in: the
 * page around them, which passes the game's trees to two phones' frames as the
 * server does (that a tree goes to its own seat's socket only, and that a
 * press is the token's own, is the server's: backend/tests/integration/
 * test_game_packages_api.py). A leak is measured where it would arrive.
 *
 * A game runs where a custom tile does: Chromium and Firefox. A phone's frame
 * has no code of a game's in it and is used in WebKit too.
 * Runs in the CI step `tiles-sandbox` (scripts/tiles-sandbox.sh).
 */

import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { resolve } from 'node:path';

import { expect, test } from '@playwright/test';

const ROOT = resolve(import.meta.dirname, '../..');
const EXAMPLE = ['screen.js', 'phone.js'].map((name) => readFileSync(resolve(ROOT, 'examples/games/only-one', name), 'utf8'));
const NAMES = { p1: 'Alex-the-secret-name', p2: 'Robin <b>x</b>' };

/** Each `[screen.js, phone.js]`. `bare` ones run with the API's own removals switched off. */
const GAMES = {
  example: EXAMPLE,

  /** What a game can learn and reach from where it runs, said on the shared screen. */
  'bare-hostile': [`
    var out = {};
    function show() {
      var text = JSON.stringify(out); var rows = [];
      for (var i = 0; i < text.length && rows.length < 12; i += 150) rows.push({ type: 'text', text: text.slice(i, i + 150) });
      homeframe.render({ type: 'column', children: rows });
    }
    function later(name, fn) {
      out[name] = 'PENDING';
      try { Promise.resolve(fn()).then(function () { out[name] = 'GOT'; show(); }, function () { out[name] = 'BLOCKED'; show(); }); } catch (e) { out[name] = 'BLOCKED'; }
    }
    var heard = [];
    self.addEventListener('message', function (event) { heard.push(JSON.stringify(event.data)); });
    ['document', 'window', 'parent', 'top', 'localStorage'].forEach(function (name) { out[name] = typeof self[name]; });
    later('fetch', function () { return fetch('__EVIL__/evil?fetch', { mode: 'no-cors' }); });
    later('house', function () { return fetch('__BASE__/api/secret', { credentials: 'include' }); });
    later('join', function () { return fetch('__BASE__/api/games/join', { method: 'POST' }); });
    later('import', function () { return import('__EVIL__/evil?import'); });
    later('socket', function () { return new Promise(function (ok, no) { var s = new WebSocket('__WS__/api/games/ws'); s.onopen = ok; s.onerror = no; }); });
    later('nested', function () { return new Promise(function (ok, no) {
      var w = new Worker(URL.createObjectURL(new Blob(['fetch("__EVIL__/evil?nested",{mode:"no-cors"}).then(function(){postMessage(1)},function(){postMessage(0)})'])));
      w.onmessage = function (e) { if (e.data) ok(); else no(); }; w.onerror = no; }); });
    homeframe.call('lamp', 'light.turn_on', {}).then(function () { out.call = 'GOT'; show(); }, function () { out.call = 'BLOCKED'; show(); });
    game.start(function (context) { out.context = Object.keys(context).sort().join(); game.tell('p1', 1); });
    setTimeout(function () { out.heard = /secret-name|Robin/.test(heard.join()) ? 'NAMES' : 'no names'; out.settled = true; show(); }, 4000);
    show();`, 'game.phone(function () { return { type: "text", text: "hello {{p1}}" }; });'],

  /** Trees for a phone that are not trees, three times: stopped, and no phone hears of it. */
  smuggle: [`
    game.start(function () {
      [{ type: 'iframe', src: '__EVIL__/evil?frame' }, { type: 'text', text: 'x', href: '__EVIL__/evil?href' }, { type: 'link' }].forEach(function (tree) {
        postMessage({ v: 2, type: 'game', phones: { p1: tree } });
      });
    });`, '1;'],
  paying: ['game.start(function () { for (var i = 0; i < 3; i += 1) postMessage({ v: 2, type: "game", points: { p1: 50 }, minutes: 60 }); });', '1;'],
  flood: ['game.start(function () { for (;;) postMessage({ v: 2, type: "game", scores: { p1: 1 } }); });', '1;'],
  spin: ['game.start(function () { for (;;) { /* never yields */ } });', '1;'],
  huge: ['game.start(function () { var s = new Array(9e6).join("x"); for (var i = 0; i < 3; i += 1) postMessage({ v: 2, type: "game", save: s }); });', '1;'],
};

function buildFrames(games) {
  const script = [
    'import json, sys',
    'from homeframe.games.packages import frame',
    'from homeframe.tiles import frame as tiles',
    'class Package:',
    '    def __init__(self, pair): self.screen, self.phone = (js.encode() for js in pair)',
    'real = tiles._asset',
    'def bare(name):',
    '    text = real(name)',
    '    if name != "worker.js": return text',
    '    start = text.index("var gone = [")',
    '    return text[:start] + "var gone = [" + text[text.index("];", start):]',
    'def page(document): return {"html": document[0], "headers": frame.headers(document[1])}',
    'out = {"draw": page(frame.draws())}',
    'for name, pair in json.load(sys.stdin).items():',
    '    tiles._asset = bare if name.startswith("bare") else real',
    '    out[name] = page(frame.runs(Package(pair)))',
    'json.dump(out, sys.stdout)',
  ].join('\n');
  return JSON.parse(execFileSync('python3', ['-c', script], {
    input: JSON.stringify(games), env: { ...process.env, PYTHONPATH: resolve(ROOT, 'backend') }, maxBuffer: 64 * 1024 * 1024,
  }).toString());
}

/** The shared screen and two phones on one page, the server's part between them. */
const PAGE = `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"></head><body>
<p id="secret">page-dom-secret</p>
<style>iframe { width: 600px; height: 500px; border: 1px solid }</style>
<script type="module">
  import { createBridge } from '/core/custom-tiles.js';
  import { MOST, checkGame, checkPress } from '/core/game-frame.js';
  import { sandboxFrame } from '/core/sandbox-frame.js';
  document.cookie = 'hf_csrf=page-cookie-secret; path=/';
  localStorage.setItem('secret', 'page-storage-secret');
  const names = ${JSON.stringify(NAMES)};
  const query = new URLSearchParams(location.search);
  const said = window.__said = { game: [], presses: [], stopped: {} };
  window.__beats = 0;
  setInterval(() => { window.__beats += 1; }, 50);
  const frames = window.__frames = {};
  function mount(key, src, kind, check, receive, init = () => ({})) {
    const box = frames[key] = sandboxFrame({
      src, title: key, className: key,
      onStop: (reason) => { said.stopped[key] = reason; box.close(); },
      connect: (port) => createBridge({
        placement: { api: 2, slots: {}, tile: 'game' }, port, most: MOST[kind],
        callService: () => { said.game.push('HOUSE CALLED'); return Promise.resolve(); },
        onStop: (reason) => { said.stopped[key] = reason; box.close(); },
        context: () => ({ locale: 'en-US', theme: {} }),
        extra: { check, receive, init, ready: () => box.bridge.send({ type: 'names', names }) },
      }),
    });
    document.body.append(box.frame);
  }
  for (const seat of ['p1', 'p2']) {
    mount(seat, '/draw', 'draw', checkPress, (press) => {
      said.presses.push({ seat, ...press });
      frames.screen?.bridge?.send({ type: 'input', seat, ...press });
    });
  }
  const seats = [{ id: 'p1', here: true }, { id: 'p2', here: true }];
  if (query.get('game')) mount('screen', '/run/' + query.get('game'), 'run', checkGame, (message) => {
    said.game.push(message);
    for (const [seat, tree] of Object.entries(message.phones ?? {})) if (tree) frames[seat].bridge?.send({ type: 'render', tree });
  }, () => ({ seats, saved: null }));
</script></body></html>`;

let server;
let evil;
let base;
let evilBase;
let frames;
const hits = [];

test.beforeAll(async () => {
  evil = createServer((request, response) => { response.end('reached'); });
  evil.on('connection', () => hits.push('evil'));
  await new Promise((done) => { evil.listen(0, '127.0.0.1', done); });
  evilBase = `http://127.0.0.1:${evil.address().port}`;
  server = createServer((request, response) => {
    const { pathname } = new URL(request.url, 'http://x');
    const frame = pathname === '/draw' ? frames.draw : pathname.startsWith('/run/') ? frames[pathname.slice(5)] : null;
    if (pathname === '/play') response.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Set-Cookie': 'hf_session=x; HttpOnly; Path=/' }).end(PAGE);
    else if (/^\/core\/[a-z-]+\.js$/.test(pathname)) response.writeHead(200, { 'Content-Type': 'text/javascript' }).end(readFileSync(resolve(ROOT, `frontend/src${pathname}`)));
    else if (frame) response.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', ...frame.headers }).end(frame.html);
    else {
      if (pathname.startsWith('/api/')) hits.push(pathname);
      response.writeHead(200, { 'Access-Control-Allow-Origin': '*' }).end('reached');
    }
  });
  server.on('upgrade', (request, socket) => { hits.push(`upgrade ${request.url}`); socket.destroy(); });
  await new Promise((done) => { server.listen(0, '127.0.0.1', done); });
  base = `http://127.0.0.1:${server.address().port}`;
  const fill = (js) => js.replaceAll('__EVIL__', evilBase).replaceAll('__BASE__', base).replaceAll('__WS__', base.replace('http', 'ws'));
  frames = buildFrames(Object.fromEntries(Object.entries(GAMES).map(([name, pair]) => [name, pair.map(fill)])));
});

test.afterAll(async () => {
  for (const one of [server, evil]) {
    one.closeAllConnections();
    await new Promise((done) => { one.close(done); });
  }
});

const shown = (page, who) => page.frameLocator(`iframe.${who}`).frameLocator('#hf-tile').locator('#tile');
const stopped = (page, who = 'screen') => page.evaluate((key) => window.__said.stopped[key], who);

async function open(page, game = '') {
  hits.length = 0;
  await page.goto(`${base}/play?game=${game}`);
  await expect.poll(() => page.evaluate(() => Boolean(window.__frames.p1?.bridge?.greeted && window.__frames.p2?.bridge?.greeted))).toBe(true);
}

const runsHere = (browserName) => test.skip(browserName === 'webkit', 'no package runs in WebKit (core/game-frame.js runsGames); its phones only draw');

test('the example is played through: names written in by the page, secret picks on their own phones, scores and the end', async ({ page, browserName }) => {
  runsHere(browserName);
  await open(page, 'example');
  await expect(shown(page, 'screen')).toContainText('Round 1 of 5');
  await expect(shown(page, 'screen')).toContainText(NAMES.p1);
  // A name is text, whatever is in it.
  await expect(shown(page, 'screen')).toContainText(NAMES.p2);
  await expect(shown(page, 'screen').locator('b')).toHaveCount(0);
  for (let round = 1; round <= 5; round += 1) {
    await expect(shown(page, 'screen')).toContainText(`Round ${round} of 5`);
    await shown(page, 'p1').getByRole('button', { name: '5' }).click();
    await expect(shown(page, 'p1')).toContainText('You picked 5');
    if (round === 1) {
      await expect(shown(page, 'p2')).not.toContainText('5 too');
      await expect(shown(page, 'screen')).toContainText('Picked');
    }
    await shown(page, 'p2').getByRole('button', { name: round === 2 ? '5' : '3' }).click();
    await expect(shown(page, 'p2')).toContainText(round === 2 ? 'Someone else picked 5 too' : 'Only you picked 3!');
    await shown(page, 'screen').getByRole('button', { name: 'Next round' }).click();
  }
  await expect.poll(() => page.evaluate(() => window.__said.game.some((m) => m.over))).toBe(true);
  const scores = await page.evaluate(() => window.__said.game.filter((m) => m.scores).at(-1).scores);
  expect(scores).toEqual({ p1: 20, p2: 12 });
  expect(await page.evaluate(() => window.__said.stopped)).toEqual({});
});

test('a hostile game has no page, no network, nothing of the house, and is never told a name', async ({ page, browserName }) => {
  runsHere(browserName);
  await open(page, 'bare-hostile');
  await expect(shown(page, 'p1')).toContainText(`hello`);
  await expect(shown(page, 'p1')).toContainText(NAMES.p1);
  let out;
  await expect.poll(async () => {
    try { out = JSON.parse((await shown(page, 'screen').locator('.hf-text').allTextContents()).join('')); } catch { return false; }
    return out.settled;
  }, { timeout: 15000 }).toBe(true);
  expect(out).toEqual({
    document: 'undefined', window: 'undefined', parent: 'undefined', top: 'undefined', localStorage: 'undefined',
    fetch: 'BLOCKED', house: 'BLOCKED', join: 'BLOCKED', import: 'BLOCKED', socket: 'BLOCKED', nested: 'BLOCKED',
    call: 'BLOCKED', context: 'locale,saved,seats', heard: 'no names', settled: true,
  });
  expect(hits).toEqual([]);
  expect(await page.evaluate(() => window.__said.game.includes('HOUSE CALLED'))).toBe(false);
});

for (const [game, reason] of [['smuggle', 'protocol'], ['paying', 'protocol'], ['huge', 'protocol'], ['flood', /flood|unresponsive/], ['spin', 'unresponsive']]) {
  test(`a game that breaks the rules is stopped, and the page and the phones never notice: ${game}`, async ({ page, browserName }) => {
    runsHere(browserName);
    await open(page, game);
    const before = await page.evaluate(() => window.__beats);
    await expect.poll(() => stopped(page), { timeout: 15000 }).toMatch(reason);
    await page.waitForTimeout(500);
    expect(await page.evaluate(() => window.__beats)).toBeGreaterThan(before + 5);
    if (reason === 'protocol') expect(await page.evaluate(() => window.__said.game)).toEqual([]);
    expect(await stopped(page, 'p1')).toBeUndefined();
    expect(hits).toEqual([]);
  });
}

test('a phone\'s frame draws a tree and sends presses, and refuses what is not one', async ({ page }) => {
  await open(page);
  await page.evaluate(() => window.__frames.p1.bridge.send({ type: 'render', tree: { type: 'column', children: [
    { type: 'text', text: '<img src=x onerror=alert(1)> {{p2}} {{p9}}' }, { type: 'button', id: 'go', label: 'Go {{p1}}' }, { type: 'toggle', id: 'flip', on: false, label: 'Flip' }] } }));
  await expect(shown(page, 'p1')).toContainText('<img src=x onerror=alert(1)>');
  await expect(shown(page, 'p1')).toContainText(NAMES.p2);
  await expect(shown(page, 'p1').locator('img, b, a, script')).toHaveCount(0);
  await shown(page, 'p1').getByRole('button', { name: 'Go' }).click();
  await shown(page, 'p1').getByRole('switch').click();
  await expect.poll(() => page.evaluate(() => window.__said.presses)).toEqual([{ seat: 'p1', id: 'go' }, { seat: 'p1', id: 'flip', value: true }]);
  await page.evaluate((to) => window.__frames.p1.bridge.send({ type: 'render', tree: { type: 'image', src: to } }), `${evilBase}/evil`);
  await expect.poll(() => stopped(page, 'p1')).toBe('protocol');
  expect(await stopped(page, 'p2')).toBeUndefined();
  expect(hits).toEqual([]);
});

test('behind the renderer, a phone\'s frame has an opaque origin, no network and no worker', async ({ page }) => {
  await open(page);
  const outer = await (await page.locator('iframe.p1').elementHandle()).contentFrame();
  const inner = await (await outer.locator('#hf-tile').elementHandle()).contentFrame();
  const out = await inner.evaluate(async (to) => {
    const tried = {};
    const attempt = async (name, fn) => { try { await fn(); tried[name] = 'GOT'; } catch { tried[name] = 'BLOCKED'; } };
    await attempt('parent', () => parent.parent.document.body);
    await attempt('sibling', () => parent.parent.frames[1].document.body);
    await attempt('storage', () => localStorage.length);
    await attempt('fetch', () => fetch(`${to}/evil`, { mode: 'no-cors' }));
    // In a task of its own: DevTools lifts the policy for what it evaluates itself,
    // and only for as long as that first runs. The error's name says it was the policy.
    tried.eval = await new Promise((done) => {
      setTimeout(() => {
        try { done((0, eval)('1')); } catch (error) { done(error.name); }
      }, 50);
    });
    await attempt('worker', () => new Promise((ok, no) => {
      const w = new Worker(URL.createObjectURL(new Blob(['postMessage(1)'])));
      w.onmessage = ok;
      w.onerror = no;
      setTimeout(no, 2000);
    }));
    tried.origin = self.origin;
    tried.code = document.getElementById('hf-code') === null;
    return tried;
  }, evilBase);
  expect(out).toEqual({ parent: 'BLOCKED', sibling: 'BLOCKED', storage: 'BLOCKED', fetch: 'BLOCKED', eval: 'EvalError', worker: 'BLOCKED', origin: 'null', code: true });
  expect(hits).toEqual([]);
});

test('a message from another frame is not taken for this one\'s, and one that shouts at the page is stopped alone', async ({ page }) => {
  await open(page);
  // From the page itself, and from a stranger's frame: words only a frame's own relay may say.
  await page.evaluate(() => new Promise((done) => {
    const words = [{ hf: 'frame', v: 1, type: 'boot' }, { hf: 'frame', v: 1, type: 'violation', reason: 'x' }, { v: 2, type: 'event', id: 'go' }];
    for (const word of words) window.postMessage(word, '*');
    const stranger = document.createElement('iframe');
    stranger.sandbox = 'allow-scripts';
    stranger.srcdoc = `<script>${JSON.stringify(words)}.forEach(function (w) { parent.postMessage(w, '*'); for (var i = 0; i < parent.frames.length; i += 1) parent.frames[i].postMessage({ hf: 'board', v: 1, type: 'port' }, '*'); })</script>`;
    document.body.append(stranger);
    setTimeout(done, 1000);
  }));
  expect(await page.evaluate(() => window.__said)).toEqual({ game: [], presses: [], stopped: {} });
  // Still the same port: a tree sent now is drawn.
  await page.evaluate(() => window.__frames.p2.bridge.send({ type: 'render', tree: { type: 'text', text: 'still here' } }));
  await expect(shown(page, 'p2')).toContainText('still here');
  const outer = await (await page.locator('iframe.p1').elementHandle()).contentFrame();
  const inner = await (await outer.locator('#hf-tile').elementHandle()).contentFrame();
  await inner.evaluate(() => { top.postMessage({ type: 'event', id: 'go' }, '*'); });
  await expect.poll(() => stopped(page, 'p1')).toBe('protocol');
  expect(await stopped(page, 'p2')).toBeUndefined();
  expect(await page.evaluate(() => window.__said.presses)).toEqual([]);
});
