#!/usr/bin/env node
/**
 * Runtime bundle budget — NFR-2, M1 exit gate.
 *
 * "Runtime bundle (excl. camera streams) <= a defined budget (target <= 300 KB
 * gzip); builder assets are **not** shipped to runtime."
 *
 * This runs as part of `npm run build` and exits non-zero over budget, so the
 * limit is enforced by the build rather than by remembering to look. Two
 * checks, because the requirement has two halves:
 *
 *   1. Total gzipped JS + CSS must fit the budget.
 *   2. No framework may appear in the runtime output at all. A gradual creep
 *      toward 300 KB is visible; `import React` sneaking into a shared widget
 *      module is not, and it is the specific failure §13.1 warns about.
 */

import { gzipSync } from 'node:zlib';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, resolve, extname } from 'node:path';

const OUT_DIR = resolve(import.meta.dirname, '../../backend/homeframe/web/runtime');
const ADMIN_DIR = resolve(import.meta.dirname, '../../backend/homeframe/web/admin');
// NFR-2's target is 300 KB. Held tighter, at what start-up needs plus the
// headroom it had: music mode, the kitchen's pages, the camera player, the
// generic detail screen, the calendar sheet and its event editor load on
// demand (issue 75).
// December 2026 (issue 201): start-up sat exactly on this, so the styles of
// three parts whose code already loads on demand left the start-up sheet for
// sheets of their own, linked with that code (src/core/lazy.js lazySheet):
// music mode's screen, the kitchen's Recipes and Meals pages, and the generic
// detail screen's own layout and history graph. About 6 KB of headroom then.
// Then more of what no screen needs for its first paint left start-up, code
// and styles: the music page and the media center (stand-ins until they load,
// widgets/on-demand.js), the ambient and photo resting faces, the bedside's
// Alarms and Sleep sounds sheets, the menu's Timers and Wi-Fi sheets. About
// 262 KB at start, 30 KB of headroom; the number stays where it was.
// The window's robot vacuum, alarm keypad and energy sheets (opened by a tap)
// then left too, to make room for a board's named pages (#305): sorting the
// tiles onto pages is at start, their rail and tabs load on demand.
// Then the chore chart (#309), code and styles (pages/window-chores.js, opened
// from the menu): only the server's endpoints and a chore's one line stay at
// start (window-chores-io.js). About 6.7 KB of headroom again.
// Then British spelling (core/spelling.js and its rules, fetched when a screen
// first speaks en-GB, like a catalog) and a task's details editor
// (widgets/tier2/todo-details.js; the list keeps todo-fields.js): 285.8 KB
// to 282.4 KB, about 9.6 KB of headroom (#309).
// Then what a wall never draws or only a tap opens (#321): the phone face and
// its stylesheet (pages/window-phone-lazy.js; a phone waits for it at mount),
// one thing's sheet (window-sheets.js, fetched ahead first; the camera sheet
// stays, window-camera-sheet.js, so a doorbell never waits), music mode's verbs
// on a speaker sheet, the menu's Weather and People (window-house-sheets.js)
// and the tablet's Volume sheet: 284.4 KB to 269.6 KB, about 22 KB of headroom.
// Then #327: the room sheets (window-room-sheets.js, in the sheets' chunk),
// the timer's sheet (widgets/tier2/timer-sheet.js), music mode's prepare and
// commit behind its ways in (pages/music-mode/open.js), and the styles of a
// task's details, the calendar's day, the photo sheet and the timer sheet,
// each with its code: 273.0 KB to 268.0 KB, about 24 KB of headroom.
// Then the on-screen keyboard's keys and both its sinks (core/keyboard-keys.js;
// keyboard.js keeps which one is up, closing it and the focus watch, and waits
// for the keys on a focus that beats the prefetch): 269.2 KB to 267.6 KB.
// Its styles stay at start: 0.8 KB more was not worth a cascade change.
// The features since took start-up back to 283.5 KB, mostly the English words
// of parts that load on demand (#332 put their sentences in screens.json) and
// the list motion (#373). Then (#327) those words moved to files of their own
// beside the code that says them (i18n/<tag>/chores.json, bedside.json,
// sheets.json, menu-sheets.json, media-center.json, photo.json,
// todo-details.json, device-sheets.json; music.json and intercom.json), the
// list motion's FLIP behind core/list-change.js, and the Alarms sheet's styles
// with its code (pages/alarms-sheet.css): 283.5 KB to 276.6 KB, about 15 KB of
// headroom. The number stays where it was.
// Then the Now Playing card (7.0 KB) and its sheet (1.6 KB) became start-up
// as module and style preloads (tools/runtime-chunks.js preloadFirst): every
// window face already waited for them before it was shown
// (pages/window-reveal.js), a round trip after the board drew. Fetched beside
// the bundle, a cold kitchen board showed about 350 ms sooner on the Wi-Fi and
// CPU of a Pi (December 2026): 278.2 KB to 286.7 KB, 5.3 KB of headroom.
// App mode (a person's phone as an app) then took start-up to 291.9 KB, on the line. Then
// (#327) the light, speaker and group screens (detail/screens.js, opened by a
// tap, fetched ahead in idle time; detail/more-info.js waits for them on a tap
// that beats the prefetch): 291.9 KB to 285.8 KB, and the budget 292 KB to
// 290 KB. Their styles stay at start, as the keyboard's: a cascade change.
const BUDGET_BYTES = 290 * 1024;

// The admin's whole JS and CSS, gzipped: loaded at once by a browser on a
// laptop, so there is no start-up split, but it is held anyway so a heavy
// dependency or an unbounded catalog cannot arrive unseen (issue 192). Set a
// little above its size when the budget was added (586 KB gzipped, December
// 2026); raise it in the change that needs more, with the reason.
// The pages a person goes to for one errand (one screen's page, one TV's, a
// theme's editor and others: admin/lib/lazyPage.tsx) are chunks fetched after
// the admin shows, each under the on-demand cap below: about 470 KB at once.
// Then 597.3 KB (99.5%) at once, mostly its English words: those are parts too
// now, but for the groups every first paint says (admin/lib/adminEnglishWords.ts
// CORE), each fetched when a page first says it, as German's are: 466.4 KB
// (77.7%, #332). The number stays where it was.
// 600 KB to 680 KB (December 2026): English's admin words are one file again
// (tools/admin-words.js), preloaded beside the main bundle, 164 KB gzipped,
// so the admin's at-once total is 646 KB. Split a file per feature they were
// fetched anyway within seconds of every visit (about 150 requests, ~900 KB
// over the wire with each request's overhead), and a page opened before its
// file was hidden until it came. Measured on a throttled link: a cold load
// from 186 requests (164 scripts) to 25 (3 scripts), finished in 1.5 s, not 4.5.
// 680 KB to 600 KB (December 2026): the pages most visits never open (a
// settings tab for one job, Add a screen, the first-run guide, the design
// gallery's own pages, a household tool) are chunks fetched on intent, and the
// QR library comes with the first code drawn: 554.2 KB at once, measured
// (the main bundle 331 KB to 239 KB gzipped). Room for a few features, not a library.
const ADMIN_BUDGET_BYTES = 600 * 1024;
// What the admin's first load must not carry (each a sentence only that code
// says): a library only some pages use, fetched when one of them draws it.
const ADMIN_NOT_AT_ONCE = [
  ['the QR code library (admin/lib/qr.ts)', 'too big to be stored in a QR Code'],
];
// What the admin's index.html may name as a modulepreload: the shared vendor
// chunks (React; the UI kit) and English's words, all needed by every first page. A page's chunk
// preloaded there would be fetched by every visit again.
const ADMIN_PRELOADS = [/^admin-assets\/admin-vendor(-ui)?-[\w-]+\.js$/, /^admin-assets\/admin-words-en-[\w-]+\.js$/];
// One chunk the admin fetches later: a page (lib/lazyPage.tsx) or a part of a
// language's catalog.
// 150 KB to 180 KB (#332, December 2026): the connection forms' words took
// German's admin.json to 150.9 KB. Then each language's admin words were split
// a file per feature as English's (i18n/<tag>/admin/<group>.json), each fetched
// the first time a page says one of its sentences: the
// largest part is 10.1 KB (Arabic's solo.json), and the largest chunk the
// screen page's code at 29.8 KB. Down to 40 KB, the screens' own cap.
const ADMIN_ON_DEMAND_CAP_BYTES = 40 * 1024;
// Another language's admin words (admin-words-<tag>-*.js, tools/admin-words.js):
// one file, fetched only by an admin in that language. Arabic's, the largest,
// is 229.7 KB gzipped (December 2026); a little room for the words to grow.
const ADMIN_WORDS_CAP_BYTES = 260 * 1024;

// Substrings that must never appear in the runtime bundle. If one does, a
// builder-only dependency has leaked across the §13.1 boundary.
const FORBIDDEN = [
  { needle: 'react-dom', label: 'React DOM' },
  { needle: 'React.createElement', label: 'React' },
  { needle: 'jsxRuntime', label: 'React JSX runtime' },
  { needle: 'gridstack', label: 'Gridstack (builder-only)' },
  { needle: 'flowbite-react', label: 'Flowbite React (builder-only)' },
  // The ASS renderer's helpers that are stubbed out (tools/jassub-build.js, #240):
  // a GPL-3.0 polyfill, and Google font lookups a screen never makes.
  { needle: '_rvfcpolyfillmap', label: 'rvfc-polyfill (GPL-3.0, stubbed for JASSUB)' },
  { needle: 'fonts.google.com/metadata', label: 'lfa-ponyfill (remote font lookups, stubbed for JASSUB)' },
];

function walk(dir) {
  let files = [];
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) files = files.concat(walk(full));
    else files.push(full);
  }
  return files;
}

function kb(bytes) {
  return `${(bytes / 1024).toFixed(1)} KB`;
}

let files;
try {
  files = walk(OUT_DIR);
} catch {
  console.error(`Bundle budget: no build output at ${OUT_DIR}. Run the build first.`);
  process.exit(1);
}

// Source maps ship for debugging but are not parsed by the browser on load,
// so they are excluded from the budget the panel actually pays.
// MediaPipe's recognizer for a wall's hand gestures (#241,
// scripts/mediapipe-files.mjs): a vendored runtime copied as it is, fetched
// by a screen only while its gestures are on, never at start-up (checked
// below: index.html must not name it). Not ours to split, so not capped
// as one of our chunks.
const VENDOR = join(OUT_DIR, 'assets/vendor') + '/';
const vendored = files.filter((f) => f.startsWith(VENDOR));
const code = files.filter((f) => ['.js', '.css'].includes(extname(f)) && !f.startsWith(VENDOR));

// What a panel loads at start: the files index.html names (its script, styles
// and module preloads). Everything else is fetched on demand (a language's
// catalog when a screen first says it), so it has its own, smaller cap per file
// instead of counting against the start-up budget.
const indexHtml = readFileSync(join(OUT_DIR, 'index.html'), 'utf8');
const named = new Set([...indexHtml.matchAll(/(?:src|href)="\.?\/?([^"]+\.(?:js|css))"/g)].map((m) => m[1]));
const counted = code.filter((f) => named.has(f.replace(OUT_DIR + '/', '')));
// The stylesheet for a browser without color-mix() (scripts/legacy-css.mjs):
// a whole second copy, fetched in place of the modern one by an old iPad only,
// so it is neither start-up nor on demand for a modern screen. Capped alone.
const legacy = code.filter((f) => f.endsWith('.legacy.css'));
const onDemand = code.filter((f) => !counted.includes(f) && !legacy.includes(f));
const ON_DEMAND_CAP_BYTES = 40 * 1024;
const LEGACY_CSS_CAP_BYTES = 96 * 1024;

let total = 0;
const rows = [];
for (const file of counted) {
  const raw = readFileSync(file);
  const gzipped = gzipSync(raw).length;
  total += gzipped;
  rows.push({ file: file.replace(OUT_DIR + '/', ''), raw: raw.length, gzipped });
}

const failures = [];
for (const file of code.filter((f) => extname(f) === '.js')) {
  const contents = readFileSync(file, 'utf8');
  for (const { needle, label } of FORBIDDEN) {
    if (contents.includes(needle)) {
      failures.push(`${label} found in runtime bundle (${file}) — builder assets must not ship to panels`);
    }
  }
  // A regex lookbehind does not compile before Safari 16.4: the one bundle
  // then stops at load and an older iPad shows nothing (src/pages/cook-time.js).
  if (/\(\?<[=!]/.test(contents)) {
    failures.push(`A regex lookbehind (?<= or (?<! is in ${file}: Safari before 16.4 cannot load the screens with it`);
  }
}

rows.sort((a, b) => b.gzipped - a.gzipped);
console.log('\nRuntime bundle (NFR-2)');
console.log('─'.repeat(58));
for (const row of rows) {
  console.log(`  ${row.file.padEnd(34)} ${kb(row.raw).padStart(9)} → ${kb(row.gzipped).padStart(9)} gz`);
}
console.log('─'.repeat(58));
console.log(`  ${'TOTAL (gzip)'.padEnd(34)} ${''.padStart(9)}   ${kb(total).padStart(9)}`);
console.log(`  ${'BUDGET'.padEnd(34)} ${''.padStart(9)}   ${kb(BUDGET_BYTES).padStart(9)}`);
console.log(`  ${'HEADROOM'.padEnd(34)} ${''.padStart(9)}   ${kb(BUDGET_BYTES - total).padStart(9)}\n`);

for (const file of onDemand) {
  const gz = gzipSync(readFileSync(file)).length;
  console.log(`  on demand: ${file.replace(OUT_DIR + '/', '').padEnd(34)} ${kb(gz).padStart(9)} gz`);
  if (gz > ON_DEMAND_CAP_BYTES) failures.push(`On-demand chunk ${file} is ${kb(gz)} gzipped, over the ${kb(ON_DEMAND_CAP_BYTES)} cap`);
}
for (const file of legacy) {
  const gz = gzipSync(readFileSync(file)).length;
  console.log(`  old browsers: ${file.replace(OUT_DIR + '/', '').padEnd(31)} ${kb(gz).padStart(9)} gz`);
  if (gz > LEGACY_CSS_CAP_BYTES) failures.push(`Legacy stylesheet ${file} is ${kb(gz)} gzipped, over the ${kb(LEGACY_CSS_CAP_BYTES)} cap`);
  if (readFileSync(file, 'utf8').includes('color-mix(')) failures.push(`Legacy stylesheet ${file} still has a color-mix() it could not replace`);
}
if (code.some((f) => f.endsWith('.css') && !f.endsWith('.legacy.css')) && legacy.length === 0) {
  failures.push('No legacy stylesheet beside the runtime one (vite.config.js legacyStylesheet)');
}
if (/assets\/vendor\//.test(indexHtml)) failures.push('index.html names a vendored file (assets/vendor/): it must load on demand only');
for (const file of vendored) {
  console.log(`  vendored, on demand: ${file.replace(OUT_DIR + '/', '')}`);
}
if (counted.length === 0) failures.push('index.html names no script or stylesheet: the budget would count nothing');

// How many files the screens' code comes in (tools/runtime-chunks.js). Every
// part a screen loads on demand is fetched ahead a few seconds after the first
// paint, so each file is a request behind every board's boot (a second one
// through a sign-in proxy): left to Rollup it was 231 scripts, 52 of them
// fetched in a chain by the kitchen board on every cold load (December 2026).
// Grouped, 54 in all (the languages' words, and what only some screens use,
// included). A new part that is not in a group adds a file: put it in one, or
// raise this with the reason.
const RUNTIME_SCRIPTS_CAP = 64;
const scripts = code.filter((f) => extname(f) === '.js');
console.log(`  ${'SCRIPTS'.padEnd(34)} ${''.padStart(9)}   ${String(scripts.length).padStart(9)} (cap ${RUNTIME_SCRIPTS_CAP})`);
if (scripts.length > RUNTIME_SCRIPTS_CAP) {
  failures.push(`The runtime is ${scripts.length} script files, over the cap of ${RUNTIME_SCRIPTS_CAP}: group the new on-demand parts (tools/runtime-chunks.js)`);
}
// The Now Playing card the window face waits for (pages/window-reveal.js)
// arrives with the start-up bundle, not a round trip after the board drew.
if (!/<link rel="modulepreload"[^>]*href="\.\/assets\/runtime-[\w-]+\.js"/.test(indexHtml)) {
  failures.push('index.html names no module preload: the window face would wait a round trip for its Now Playing card (tools/runtime-chunks.js preloadFirst)');
}

// The faces' hashed names (tools/runtime-chunks.js fontManifest): the server
// preloads the theme's faces in the page it builds (backend api/runtime.py
// font_preloads). Without the manifest it preloads nothing and every face is
// asked for only after the first mount (Geist ~1.7 s late on the kitchen wall,
// 2026-12-30). Every vendored face must be in it, under a file that exists.
const FONTS_DIR = resolve(import.meta.dirname, '../runtime/fonts');
try {
  const manifest = JSON.parse(readFileSync(join(OUT_DIR, 'fonts.json'), 'utf8'));
  for (const name of readdirSync(FONTS_DIR).filter((f) => f.endsWith('.woff2'))) {
    const face = name.replace(/-(latin|arabic)\.woff2$/, '');
    const file = manifest[face];
    if (!file) failures.push(`fonts.json has no ${face}: the server cannot preload it (tools/runtime-chunks.js fontManifest)`);
    else if (!statSync(join(OUT_DIR, file), { throwIfNoEntry: false })) failures.push(`fonts.json names ${file} for ${face}, which the build does not have`);
  }
} catch (error) {
  failures.push(`No readable fonts.json beside index.html (${error.message}): the server preloads no face (tools/runtime-chunks.js fontManifest)`);
}

if (total > BUDGET_BYTES) {
  failures.push(`Runtime bundle is ${kb(total)} gzipped, over the ${kb(BUDGET_BYTES)} budget`);
}

// The admin's bundle (issue 192). Built by `npm run build:admin`; the budget
// needs it, so a missing build fails rather than skips (the deploy builds both).
let adminTotal = 0;
let adminFiles = [];
try {
  adminFiles = walk(ADMIN_DIR).filter((f) => ['.js', '.css'].includes(extname(f)));
} catch {
  adminFiles = [];
}
if (adminFiles.length === 0) {
  failures.push(`No admin build at ${ADMIN_DIR}: run \`npm run build:admin\` before this check`);
} else {
  console.log('Admin bundle (issue 192)');
  console.log('─'.repeat(58));
  // What the admin loads at once is what its index.html names; a chunk it
  // fetches later (a language's catalog, read only by an admin in that
  // language) has a cap of its own, so a growing translation is not charged
  // to every admin. With no index.html to read, everything counts.
  let adminNamed = null;
  try {
    const html = readFileSync(join(ADMIN_DIR, 'index.html'), 'utf8');
    adminNamed = [...html.matchAll(/(?:src|href)="[^"]*?([^"/]+\.(?:js|css))"/g)].map((m) => m[1]);
    for (const [, href] of html.matchAll(/<link rel="modulepreload"[^>]*href="\.\/([^"]+)"/g)) {
      if (!ADMIN_PRELOADS.some((allowed) => allowed.test(href))) failures.push(`The admin's index.html preloads ${href}: only what every first page needs`);
    }
  } catch { /* count everything */ }
  for (const file of adminFiles) {
    const gz = gzipSync(readFileSync(file)).length;
    const later = adminNamed?.length > 0 && !adminNamed.some((name) => file.endsWith('/' + name));
    if (later) {
      const cap = /\/admin-words-[A-Za-z0-9-]+-[^/]+\.js$/.test(file) ? ADMIN_WORDS_CAP_BYTES : ADMIN_ON_DEMAND_CAP_BYTES;
      if (gz > cap) failures.push(`Admin on-demand chunk ${file} is ${kb(gz)} gzipped, over the ${kb(cap)} cap`);
    } else {
      adminTotal += gz;
      const text = readFileSync(file, 'utf8');
      for (const [what, said] of ADMIN_NOT_AT_ONCE) {
        if (text.includes(said)) failures.push(`${what} is in the admin's first load (${file.replace(ADMIN_DIR + '/', '')}): import it where it is drawn`);
      }
    }
    console.log(`  ${(later ? 'on demand: ' : '') + file.replace(ADMIN_DIR + '/', '').padEnd(34)} ${''.padStart(9)}   ${kb(gz).padStart(9)} gz`);
  }
  console.log('─'.repeat(58));
  console.log(`  ${'TOTAL (gzip)'.padEnd(34)} ${''.padStart(9)}   ${kb(adminTotal).padStart(9)}`);
  console.log(`  ${'BUDGET'.padEnd(34)} ${''.padStart(9)}   ${kb(ADMIN_BUDGET_BYTES).padStart(9)}\n`);
  if (adminTotal > ADMIN_BUDGET_BYTES) {
    failures.push(`Admin bundle is ${kb(adminTotal)} gzipped, over the ${kb(ADMIN_BUDGET_BYTES)} budget`);
  }
}

if (failures.length) {
  console.error('BUNDLE BUDGET FAILED');
  for (const failure of failures) console.error(`  ✗ ${failure}`);
  process.exit(1);
}

console.log(`✓ Runtime bundle within budget (${((total / BUDGET_BYTES) * 100).toFixed(1)}% used)`);
console.log(`✓ Admin bundle within budget (${((adminTotal / ADMIN_BUDGET_BYTES) * 100).toFixed(1)}% used)\n`);
