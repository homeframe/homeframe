// @vitest-environment jsdom
// Home or away in app mode (#400): the tab the app opens on, and who is home
// in a house without Home Assistant.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { _resetNative } from '../core/native.js';
import { _resetSurfaceManager } from '../core/surface-manager.js';
import { installApp } from './window-app.js';

const layout = {
  version: 1,
  tabs: [
    { id: 'mine', kind: 'custom', title: 'Mine', sections: ['status'] },
    { id: 'out', kind: 'custom', title: 'Out', sections: ['favorites'] },
  ],
  favorites: [],
  first: { home: 'mine', away: 'out' },
};

function mount(given = {}, api = {}) {
  const root = document.createElement('div');
  document.body.append(root);
  const w = { config: { tiles: [] }, root, live: { api, states: {} }, showNote() {}, openHouse() {} };
  installApp(w, document, { layout, ...given });
  return { w, root, front: () => root.querySelector('.hd-app__tab.is-current')?.dataset.tab };
}

const say = (where) => {
  globalThis.__homeframeWhere = where;
  globalThis.dispatchEvent(new Event('homeframe:where'));
};
const see = (state) => {
  Object.defineProperty(document, 'visibilityState', { configurable: true, value: state });
  document.dispatchEvent(new Event('visibilitychange'));
};

describe('home or away in app mode (#400)', () => {
  beforeEach(() => { _resetNative(); _resetSurfaceManager(); document.body.replaceChildren(); });
  afterEach(() => {
    delete globalThis.__homeframeWhere;
    delete document.visibilityState;
    vi.useRealTimers();
    document.body.replaceChildren();
  });

  it('opens on the tab for where the server, or first the phone itself, says they are', () => {
    expect(mount().front()).toBe('mine');
    expect(mount({ where: 'away' }).front()).toBe('out');
    globalThis.__homeframeWhere = 'home';
    expect(mount({ where: 'away' }).front()).toBe('mine');
  });

  it('a phone that says it changed moves the app once, and never from under a finger', () => {
    const { w, root, front } = mount({ where: 'home' });
    say('away');
    expect(front()).toBe('out');
    root.querySelector('[data-tab="mine"]').click();
    say('home');
    say('away');
    expect(front()).toBe('mine');
    // Put away and opened again: it may open on the right one.
    see('hidden');
    see('visible');
    say('home');
    say('away');
    expect(front()).toBe('out');
    w.releasePhone();
    say('home');
    expect(front()).toBe('out');
  });

  it('names who is home by their own phones', () => {
    const { w, root } = mount({ house: [{ name: 'Alex', where: 'away' }, { name: 'Sam', where: 'home' }] });
    w.paintPhone({});
    const line = root.querySelector('.hd-app__who').textContent;
    expect(line).toMatch(/Sam/);
    expect(line).toMatch(/Alex/);
    expect(line.indexOf('Sam')).toBeLessThan(line.indexOf('Alex'));
  });

  it('follows its own person live, and does not guess that nobody is home', () => {
    const { w, root } = mount({ layout: { ...layout, first: { home: 'mine', away: 'mine' } }, where: 'home', unsure: true, house: [{ name: 'Sam', where: 'home', me: true }] });
    w.paintPhone({});
    const line = () => root.querySelector('.hd-app__who').textContent;
    expect(line()).toMatch(/Sam is home/);
    // The phone knew before the page was there: its word is newer than the page's.
    globalThis.__homeframeWhere = 'home';
    const late = mount({ where: 'away', house: [{ name: 'Sam', where: 'away', me: true }] });
    late.w.paintPhone({});
    expect(late.root.querySelector('.hd-app__who').textContent).toMatch(/Sam is home/);
    late.w.releasePhone();
    say('away');
    expect(line()).toMatch(/Sam.* is out/);
    expect(line()).not.toMatch(/Nobody/);
  });

  it('asks again after a while away, and not at every glance', async () => {
    vi.useFakeTimers();
    const appLayout = vi.fn(async () => ({ layout, where: 'away', house: [] }));
    const { front } = mount({ where: 'home' }, { appLayout });
    see('hidden');
    vi.advanceTimersByTime(60_000);
    see('visible');
    expect(appLayout).not.toHaveBeenCalled();
    see('hidden');
    vi.advanceTimersByTime(6 * 60_000);
    see('visible');
    await vi.advanceTimersByTimeAsync(0);
    expect(appLayout).toHaveBeenCalledTimes(1);
    expect(front()).toBe('out');
  });
});
