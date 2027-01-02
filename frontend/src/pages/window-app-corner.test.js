// @vitest-environment jsdom
// The bottom corner in app mode (#411): the Homeframe app's own floating +
// sits there, over the tab bar's last tab. A newer app is told to hide it and
// the bar offers quick add instead; an older app keeps it and the page leaves
// the corner to it; a browser has no + and nothing changes.
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { runtimeCssFiles } from '../../tools/runtime-css.mjs';
import { _resetNative, cornerOwner } from '../core/native.js';
import { _resetSurfaceManager } from '../core/surface-manager.js';
import { installApp } from './window-app.js';

const repo = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');

const layout = {
  version: 1,
  tabs: [
    { id: 'mine', kind: 'custom', title: 'Mine', sections: ['favorites'] },
    { id: 'inbox', kind: 'inbox', title: '', sections: ['favorites'] },
  ],
  favorites: [],
  first: { home: 'mine', away: 'mine' },
};

/** A pretend iPhone app around the page: its capabilities on the object, every ask answered. */
function iphoneApp(caps) {
  const sent = [];
  globalThis.HomeframeApp = {
    version: 2,
    mode: 'app',
    capabilities: caps,
    openSettings() {},
    postMessage(raw) {
      const msg = JSON.parse(raw);
      sent.push(msg);
      queueMicrotask(() => globalThis.__homeframeNative?.({ id: msg.id, ok: true }));
    },
  };
  return sent;
}

function mount() {
  const root = document.createElement('div');
  root.className = 'hd-win';
  document.body.append(root);
  const w = { config: { tiles: [] }, root, live: { api: {}, states: {} }, showNote() {}, openHouse() {} };
  installApp(w, document, { layout });
  return { w, root };
}

const settle = async () => { for (let i = 0; i < 6; i += 1) await Promise.resolve(); };
const quick = (root) => root.querySelector('.hd-app__bar [data-quick-add]');

describe('the bottom corner in app mode (#411)', () => {
  beforeEach(() => {
    _resetNative();
    _resetSurfaceManager();
    document.body.replaceChildren();
  });
  afterEach(() => {
    delete globalThis.HomeframeApp;
    delete globalThis.__homeframeNative;
    _resetNative();
    document.body.replaceChildren();
  });

  it('says who holds the corner from what the app can do', () => {
    expect(cornerOwner(new Set(['haptic', 'quickButton', 'quickAdd']), true)).toBe('page');
    expect(cornerOwner(new Set(['haptic', 'share']), true)).toBe('app');
    expect(cornerOwner(new Set(['quickButton']), true)).toBe('app');
    expect(cornerOwner(new Set(), true)).toBe('app');
    expect(cornerOwner(new Set(), false)).toBe('none');
  });

  it('a newer app hides its + and the bar offers quick add; leaving app mode shows it again', async () => {
    const sent = iphoneApp(['haptic', 'share', 'photo', 'quickButton', 'quickAdd']);
    const { w, root } = mount();
    await settle();
    expect(sent.filter((m) => m.cmd === 'quickButton').map((m) => m.args)).toEqual([{ state: 'hidden' }]);
    expect(root.classList.contains('leaves-corner')).toBe(false);
    expect(quick(root).hidden).toBe(false);
    expect(quick(root).getAttribute('aria-label')).toBeTruthy();
    quick(root).click();
    await settle();
    expect(sent.some((m) => m.cmd === 'quickAdd')).toBe(true);
    w.releasePhone();
    await settle();
    expect(sent.filter((m) => m.cmd === 'quickButton').map((m) => m.args)).toEqual([{ state: 'hidden' }, { state: 'shown' }]);
  });

  it('an older app keeps its +: the page leaves the corner to it and asks nothing new', async () => {
    const sent = iphoneApp(['haptic', 'share', 'photo']);
    const { root } = mount();
    await settle();
    expect(root.classList.contains('leaves-corner')).toBe(true);
    expect(root.classList.contains('has-tabs')).toBe(true);
    expect(quick(root).hidden).toBe(true);
    expect(sent.some((m) => m.cmd === 'quickButton' || m.cmd === 'quickAdd')).toBe(false);
  });

  it('a version 1 app (openSettings only) keeps its + too, and the page leaves the corner', async () => {
    globalThis.HomeframeApp = { openSettings() {} };
    const { root } = mount();
    await settle();
    expect(root.classList.contains('leaves-corner')).toBe(true);
    expect(quick(root).hidden).toBe(true);
  });

  it('a browser has no + : no reserved corner, no quick add in the bar', async () => {
    const { root } = mount();
    await settle();
    expect(root.classList.contains('leaves-corner')).toBe(false);
    expect(quick(root).hidden).toBe(true);
  });

  it('the corner the page leaves holds the apps\' + as they draw it (56 points, 16 from the edges)', () => {
    const css = readFileSync(runtimeCssFiles().find((file) => file.endsWith('/pages/app.css')), 'utf8');
    const corner = Number(css.match(/--hd-app-corner: (\d+)px;/)?.[1]);
    const ios = readFileSync(resolve(repo, 'ios-app/Homeframe/Personal/QuickAddView.swift'), 'utf8');
    const android = readFileSync(resolve(repo, 'tv-app/tablet/src/main/java/app/homeframe/tablet/Personal.kt'), 'utf8');
    const iosSize = Number(ios.match(/\.frame\(width: (\d+), height: \1\)/)?.[1]);
    const iosEdge = Number(ios.match(/alignment: \.bottomTrailing\)\s*\.padding\((\d+)\)/)?.[1]);
    const droid = android.match(/addView\(plus, FrameLayout\.LayoutParams\(dp\((\d+)\), dp\(\1\)[^\n]*\n\s*marginEnd = dp\((\d+)\); bottomMargin = dp\(\2\)/);
    expect(iosSize).toBeGreaterThan(0);
    expect(droid).not.toBeNull();
    expect(corner).toBeGreaterThanOrEqual(iosSize + iosEdge);
    expect(corner).toBeGreaterThanOrEqual(Number(droid[1]) + Number(droid[2]));
    // The tab bar and the mini player keep out of it; a screen with no tabs ends above it.
    const rule = (selector) => {
      const at = css.indexOf(`${selector} {`);
      expect(at, selector).toBeGreaterThan(-1);
      return css.slice(at, css.indexOf('}', at));
    };
    expect(rule('.hd-win--app.leaves-corner .hd-app__tabs')).toMatch(/padding-inline-end: calc\(var\(--hd-app-corner\)/);
    expect(rule('.hd-win--app.leaves-corner .hd-ph-mini.hd-app__mini')).toContain('var(--hd-app-corner)');
    expect(rule('.hd-win--app.leaves-corner:not(.has-tabs) .hd-app__views')).toContain('var(--hd-app-corner)');
  });
});
