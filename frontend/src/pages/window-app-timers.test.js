// @vitest-environment jsdom
// The house's timers in app mode (#400): on the home tab while any runs, in the
// Timers sheet with Home Assistant's, and told to the app around the page.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { resetCook, setCook } from '../core/cook.js';
import * as house from '../core/house-timers.js';
import { _resetNative } from '../core/native.js';
import { _resetSurfaceManager } from '../core/surface-manager.js';
import { installApp } from './window-app.js';
import { timersSheet } from './window-timers.js';

const layout = {
  version: 1,
  tabs: [{ id: 'home', kind: 'home', title: '', sections: ['status'] }, { id: 'rooms', kind: 'rooms', title: '', sections: ['rooms'] }],
  favorites: [],
  first: { home: 'home', away: 'home' },
};
const now = () => Date.now() / 1000;
const pasta = (more = {}) => ({ id: 'a1b2', label: '10 min', recipe: '', seconds: 600, state: 'running', ends_at: now() + 300, remaining: 300, ...more });
const oven = { id: 'timer.oven', label: 'Oven', recipe: '', seconds: 600, state: 'paused', ends_at: null, remaining: 90, add: false, pause: true, stop: true };

function mount(given = {}) {
  const root = document.createElement('div');
  document.body.append(root);
  const w = { config: { tiles: [] }, root, live: { api: {}, states: {} }, showNote() {}, openHouse() {}, openPath: vi.fn() };
  installApp(w, document, { layout, ...given });
  const names = () => [...root.querySelectorAll('.hd-app__group:not([hidden]) .hd-app__row-name')].map((n) => n.textContent);
  return { w, root, names };
}

describe('timers in app mode (#400)', () => {
  beforeEach(() => { _resetNative(); _resetSurfaceManager(); resetCook(); house.resetHouseTimers(); document.body.replaceChildren(); });
  afterEach(() => { delete globalThis.HomeframeApp; document.body.replaceChildren(); });

  it('opens with them on the home tab, follows the pushes, and shows nothing when there is none', () => {
    const { w, root, names } = mount({ timers: { timers: [pasta(), oven], now: now() } });
    expect(names()).toEqual(['10 min', 'Oven']);
    const subs = [...root.querySelectorAll('.hd-app__row-sub')].map((n) => n.textContent);
    expect(subs[0]).toMatch(/^(5:00|4:59)$/);
    expect(subs[1]).toBe('1:30');
    root.querySelector('.hd-app__row-main').click();
    expect(w.openPath).toHaveBeenCalledWith('timers');
    // Stopped on a wall: the push has the kitchen's only, so the oven's stays.
    setCook({ timers: [], now: now() + 1 });
    expect(names()).toEqual(['Oven']);
    house.takeHouseTimers({ timers: [], now: now() + 2 });
    expect(names()).toEqual([]);
    w.releasePhone();
  });

  it('a board drawn again keeps the page an app, though the new one is not in it yet', () => {
    const first = mount();
    const root = document.createElement('div');
    const again = { config: { tiles: [] }, root, live: { api: {}, states: {} }, showNote() {}, openHouse() {} };
    installApp(again, document, { layout });
    first.w.releasePhone();
    first.root.remove();
    expect(document.documentElement.classList.contains('hd-app')).toBe(true);
    document.body.append(root);
    again.releasePhone();
    expect(document.documentElement.classList.contains('hd-app')).toBe(false);
  });

  it('tells the app around it of a change, and of nothing else', async () => {
    const sent = [];
    globalThis.HomeframeApp = { capabilities: ['timers'], postMessage: (text) => sent.push(JSON.parse(text).cmd) };
    const { w } = mount({ timers: { timers: [], now: now() } });
    const told = async () => { await new Promise((r) => { setTimeout(r, 0); }); return sent.filter((cmd) => cmd === 'timers').length; };
    expect(await told()).toBe(0);
    const running = pasta();
    setCook({ timers: [running], now: now() + 1 });
    expect(await told()).toBe(1);
    setCook({ timers: [{ ...running, remaining: 299 }], now: now() + 2 });
    expect(await told()).toBe(1);
    w.releasePhone();
  });

  it('the sheet has both kinds, each with what may be pressed, and says what it cannot know', async () => {
    house.takeHouseTimers({ timers: [pasta({ add: true, pause: true, stop: true }), oven], now: now() });
    const api = { appTimers: vi.fn(async () => ({ timers: [oven], now: now() + 1 })), appTimer: vi.fn(async () => ({ timers: [], now: now() + 2 })) };
    const built = timersSheet(api, { house, note: 'only when it checks in' });
    document.body.replaceChildren(...built.sections);
    built.start();
    expect(document.querySelectorAll('[data-timer]')).toHaveLength(2);
    expect(document.querySelector('[data-timer="timer.oven"] [data-add]')).toBeNull();
    expect(document.querySelector('[data-timer="a1b2"] [data-add]')).not.toBeNull();
    expect(document.querySelector('.hd-timers__note').textContent).toContain('checks in');
    await new Promise((r) => { setTimeout(r, 0); });
    expect(document.querySelectorAll('[data-timer]')).toHaveLength(1);
    document.querySelector('[aria-label="Carry on with Oven"]').click();
    expect(api.appTimer).toHaveBeenCalledWith('timer.oven', 'resume');
    await new Promise((r) => { setTimeout(r, 0); });
    expect(document.querySelectorAll('[data-timer]')).toHaveLength(0);
    built.destroy();
  });
});
