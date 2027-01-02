// @vitest-environment jsdom
import { beforeAll, afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { _resetSurfaceManager } from '../core/surface-manager.js';
import { setResting } from '../core/rest.js';
import { pinClock } from '../../test-clock.js';
import { namedPagesOf, pageId, sortOntoPages } from '../core/named-pages.js';
import { NAMED_RETURN_MS, SWIPE_PX } from './window-pages.js';
import { phonePart } from './window-phone-lazy.js';
import { sheetsPart } from './window-open.js';

// The window's parts that load on demand (core/lazy.js), in as a screen has them
// by the time anybody taps (prefetchParts): opens here are the same tick (#321).
beforeAll(() => Promise.all([phonePart.load(), sheetsPart.load()]));

/* Named pages of a board's tiles (#305): Home, Cameras, Kids, each its own
 * tiles, with a rail or tabs to move between them; back to Home at rest. */

beforeEach(() => {
  _resetSurfaceManager();
  pinClock('2026-12-22T14:00:00');
});

describe('which tiles each named page holds', () => {
  const tiles = [
    { kind: 'light', entity: 'light.k', label: 'Lights' },
    { kind: 'camera', camera: 'front', label: 'Front' },
    { kind: 'camera', camera: 'yard', label: 'Yard' },
    { kind: 'switch', entity: 'switch.fan', label: 'Fan' },
  ];
  const named = namedPagesOf({
    nav: 'rail',
    pages: [
      { id: 'home', name: 'Home', tiles: ['camera:front'] },
      { id: 'cameras', name: 'Cameras', icon: 'camera', tiles: ['camera:front', 'camera:yard'] },
      { id: 'kids', name: 'Kids', tiles: ['switch:switch.fan'] },
    ],
  });

  it('off with fewer than two pages; the nav is tabs unless it says rail', () => {
    expect(namedPagesOf(null)).toBe(null);
    expect(namedPagesOf({ pages: [{ id: 'home', name: 'Home' }] })).toBe(null);
    expect(namedPagesOf({ pages: [{ id: 'a', name: 'A' }, { id: 'b', name: '  ' }] })).toBe(null);
    expect(namedPagesOf({ nav: 'drawer', pages: [{ id: 'a', name: 'A' }, { id: 'b', name: 'B', icon: 'rocket' }] }))
      .toEqual({ nav: 'tabs', pages: [{ id: 'a', name: 'A', icon: null, tiles: [] }, { id: 'b', name: 'B', icon: null, tiles: [] }] });
    expect(named.nav).toBe('rail');
  });

  it('a page holds what it names; Home also what no page names; a tile can be on two', () => {
    const labels = sortOntoPages(tiles, named).map((list) => list.map((t) => t.label));
    expect(labels).toEqual([['Lights', 'Front'], ['Front', 'Yard'], ['Fan']]);
  });

  it('reads the arranged keys, copies included', () => {
    const arranged = [{ ...tiles[1], key: 'camera:front' }, { ...tiles[1], key: 'camera:front#copy', copy_of: 'camera:front' }];
    const two = namedPagesOf({ pages: [{ id: 'a', name: 'A' }, { id: 'b', name: 'B', tiles: ['camera:front#copy'] }] });
    expect(sortOntoPages(arranged, two).map((l) => l.map((t) => t.key))).toEqual([['camera:front'], ['camera:front#copy']]);
  });

  it('a page id from its name, never one taken', () => {
    expect(pageId('Cameras')).toBe('cameras');
    expect(pageId('Kids’ room', ['kids-room'])).toBe('kids-room-2');
    expect(pageId('مطبخ')).toBe('page');
  });
});

const many = (n) => Array.from({ length: n }, (_, i) => ({ kind: 'switch', entity: `switch.s${i + 1}`, label: `S${i + 1}` }));
const switches = (n) => Object.fromEntries(many(n).map((t) => [t.entity, { state: 'off', attributes: {} }]));
const NAMED = {
  nav: 'tabs',
  pages: [
    { id: 'home', name: 'Home', icon: 'home', tiles: [] },
    { id: 'kids', name: 'Kids', icon: 'kids', tiles: ['switch:switch.s2', 'switch:switch.s3'] },
    { id: 'more', name: 'More', tiles: many(10).slice(3).map((t) => `switch:${t.entity}`) },
  ],
};

const mounted = [];
async function mount(tiles, named = NAMED, { arrange = null } = {}) {
  const { default: widget } = await import('./window.js');
  const root = widget.render({ states: switches(tiles.length), config: { tiles }, dashboard: { id: 'kitchen', arrange, named_pages: named }, callService: () => {} });
  document.body.append(root);
  mounted.push(root);
  // The rail or the tabs are their own chunk: in once its import settles.
  if ((named?.pages?.length ?? 0) > 1) await vi.waitFor(() => { if (!root.querySelector('.hd-win__nav')) throw new Error('no nav yet'); });
  return root;
}
afterEach(() => {
  for (const root of mounted.splice(0)) {
    root._face?.destroy();
    root.remove();
  }
  vi.useRealTimers();
  document.documentElement.dir = '';
});

const labels = (root) => [...root.querySelectorAll('.hd-win__tiles > .hd-win__tile')].map((t) => t.querySelector('.hd-win__tile-label span').textContent);
const tabs = (root) => [...root.querySelectorAll('.hd-win__nav-tab')];
const current = (root) => tabs(root).findIndex((tab) => tab.getAttribute('aria-selected') === 'true');
const pointer = (type, x, y) => Object.assign(new MouseEvent(type, { bubbles: true, clientX: x, clientY: y }), { pointerId: 1, isPrimary: true });
function swipe(node, dx) {
  node.dispatchEvent(pointer('pointerdown', 400, 300));
  node.dispatchEvent(pointer('pointerup', 400 + dx, 300));
}

describe('a board with named pages', () => {
  it('opens on Home with its own tiles, and a tab for each page', async () => {
    const root = await mount(many(10));
    expect(labels(root)).toEqual(['S1']);
    expect(tabs(root).map((tab) => tab.querySelector('.hd-win__nav-name').textContent)).toEqual(['Home', 'Kids', 'More']);
    expect(root.querySelector('.hd-win__nav').classList.contains('hd-win__nav--tabs')).toBe(true);
    expect(root.querySelector('[role="tablist"]').getAttribute('aria-orientation')).toBe('horizontal');
    expect(root.querySelector('.hd-win').classList.contains('has-page-tabs')).toBe(true);
    expect(current(root)).toBe(0);
    // A page without an icon of its own wears its first letter.
    expect(tabs(root)[2].querySelector('.hd-win__nav-letter').textContent).toBe('M');
  });

  it('a tab shows its page; a page past a row still pages by swipe', async () => {
    const root = await mount(many(10));
    tabs(root)[1].click();
    expect(labels(root)).toEqual(['S2', 'S3']);
    expect(current(root)).toBe(1);
    expect(root.querySelectorAll('.hd-win__page-dot')).toHaveLength(0);
    tabs(root)[2].click();
    expect(labels(root)).toEqual(['S4', 'S5', 'S6', 'S7', 'S8', 'S9']);
    expect(root.querySelectorAll('.hd-win__page-dot')).toHaveLength(2);
    swipe(root.querySelector('.hd-win__tiles'), -(SWIPE_PX + 10));
    expect(labels(root)).toEqual(['S10']);
    // Back to a page is its first row.
    tabs(root)[0].click();
    tabs(root)[2].click();
    expect(labels(root)[0]).toBe('S4');
  });

  it('the arrows move along the tabs and the page follows; Home and End', async () => {
    const root = await mount(many(10));
    tabs(root)[0].focus();
    tabs(root)[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    expect(current(root)).toBe(1);
    expect(document.activeElement).toBe(tabs(root)[1]);
    expect(labels(root)).toEqual(['S2', 'S3']);
    tabs(root)[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'End', bubbles: true }));
    expect(current(root)).toBe(2);
    tabs(root)[2].dispatchEvent(new KeyboardEvent('keydown', { key: 'Home', bubbles: true }));
    expect(current(root)).toBe(0);
    // Each page is in the Tab order too, as the screens' other tabs are (the crawl's keyboard walk).
    for (const tab of tabs(root)) expect(tab.tabIndex).toBe(0);
  });

  it('a rail when the board says so, its arrows up and down', async () => {
    const root = await mount(many(10), { ...NAMED, nav: 'rail' });
    expect(root.querySelector('.hd-win__nav').classList.contains('hd-win__nav--rail')).toBe(true);
    expect(root.querySelector('.hd-win').classList.contains('has-page-rail')).toBe(true);
    tabs(root)[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
    expect(current(root)).toBe(1);
  });

  it('goes back to Home at rest, and on a screen that never rests after a while', async () => {
    vi.useFakeTimers({ toFake: ['Date', 'setTimeout', 'clearTimeout'] });
    const root = await mount(many(10));
    tabs(root)[1].click();
    setResting(true);
    expect(current(root)).toBe(0);
    expect(labels(root)).toEqual(['S1']);
    setResting(false);
    tabs(root)[2].click();
    vi.advanceTimersByTime(NAMED_RETURN_MS - 1000);
    expect(current(root)).toBe(2);
    vi.advanceTimersByTime(2000);
    expect(current(root)).toBe(0);
  });

  it('works with the arrangement: hidden tiles stay hidden, its order holds on each page', async () => {
    const root = await mount(many(10), NAMED, { arrange: { order: ['switch:switch.s3', 'switch:switch.s2'], tiles: { 'switch:switch.s1': { hidden: true } } } });
    expect(labels(root)).toEqual([]);
    tabs(root)[1].click();
    expect(labels(root)).toEqual(['S3', 'S2']);
  });

  it('one named page is no named pages: the board as before', async () => {
    const root = await mount(many(3), { nav: 'rail', pages: [{ id: 'home', name: 'Home', tiles: [] }] });
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(root.querySelector('.hd-win__nav')).toBe(null);
    expect(root.querySelector('.hd-win__pages')).toBe(null);
    expect(labels(root)).toEqual(['S1', 'S2', 'S3']);
  });
});

describe('a device sheet, loaded on a tap', () => {
  it('a vacuum tile opens its sheet once its code is in', async () => {
    const { default: widget } = await import('./window.js');
    const root = widget.render({
      states: { 'vacuum.r': { entity_id: 'vacuum.r', state: 'docked', attributes: { friendly_name: 'Robot' } } },
      config: { tiles: [{ kind: 'vacuum', entity: 'vacuum.r', label: 'Robot' }] },
      dashboard: { id: 'kitchen' },
      callService: () => {},
    });
    document.body.append(root);
    mounted.push(root);
    root.querySelector('.hd-win__tile').click();
    await vi.waitFor(() => { if (!document.querySelector('.hd-win__sheet')) throw new Error('no sheet yet'); });
    expect(document.querySelector('.hd-win__sheet').textContent).toContain('Start');
  });
});

describe('named pages on the phone face (#309)', () => {
  async function phone(named = NAMED, config = {}) {
    const { default: widget } = await import('./window.js');
    const tiles = many(5);
    const root = widget.render({ states: switches(5), config: { tiles, face: 'phone', ...config }, dashboard: { id: 'phone', named_pages: named }, callService: () => {} });
    document.body.append(root);
    mounted.push(root);
    return root;
  }
  const quick = (root) => [...root.querySelectorAll('.hd-ph__grid .hd-ph__tile')].map((t) => t.querySelector('.hd-win__tile-label span').textContent);
  const chipsOf = (root) => [...root.querySelectorAll('.hd-ph__pages .hd-win__chip')];

  it('a chip for each page over Quick; Home is the tiles no other page holds', async () => {
    const root = await phone();
    expect(chipsOf(root).map((c) => [c.textContent, c.getAttribute('aria-pressed')])).toEqual([
      ['Home', 'true'], ['Kids', 'false'], ['More', 'false']]);
    expect(root.querySelector('.hd-ph__pages').getAttribute('aria-label')).toBeTruthy();
    expect(quick(root)).toEqual(['S1']);
    chipsOf(root)[1].click();
    expect(quick(root)).toEqual(['S2', 'S3']);
    expect(chipsOf(root)[1].classList.contains('is-solid')).toBe(true);
    expect(chipsOf(root)[0].classList.contains('is-solid')).toBe(false);
    chipsOf(root)[2].click();
    expect(quick(root)).toEqual(['S4', 'S5']);
  });

  it('no chips without pages, or when the phone lists its own Quick tiles', async () => {
    expect(chipsOf(await phone(null))).toEqual([]);
    expect(quick(await phone(null))).toEqual(['S1', 'S2', 'S3', 'S4', 'S5']);
    const own = await phone(NAMED, { phone: { quick: [{ kind: 'switch', entity: 'switch.s5', label: 'S5' }] } });
    expect(chipsOf(own)).toEqual([]);
    expect(quick(own)).toEqual(['S5']);
  });
});
