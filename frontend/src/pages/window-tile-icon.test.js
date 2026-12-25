// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ICONS } from '../core/icons.js';
import { _resetSurfaceManager } from '../core/surface-manager.js';
import { TILE_ICONS } from './window-tile-icon.js';

/* Press and hold a tile, then Change icon (#307): this screen's icon by
 * default, the board's for every screen with "On every screen". */

beforeEach(() => _resetSurfaceManager());

const TILES = [
  { kind: 'light', label: 'Lights', entities: ['light.k'] },
  { kind: 'fan', label: 'Fan', entity: 'fan.f' },
];
const STATES = { 'light.k': { state: 'on', attributes: { brightness: 200 } }, 'fan.f': { state: 'off', attributes: {} } };
const mounted = [];
async function mount({ icons = null, panelId = 'kitchen', mayChange = true, face = null } = {}) {
  const { default: widget } = await import('./window.js');
  const dashboard = { id: 'kitchen', ...(icons ? { tile_icons: icons } : {}) };
  const root = widget.render({ states: STATES, config: { tiles: TILES, ...(face ? { face } : {}) }, dashboard, panelId, mayChange: () => mayChange, api: {}, callService: () => {} });
  document.body.append(root);
  mounted.push(root);
  return root;
}
afterEach(() => {
  for (const root of mounted.splice(0)) {
    root._face?.destroy();
    root.remove();
  }
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const tile = (root, i) => root.querySelectorAll('.hd-win__tiles > .hd-win__tile')[i];
const drawn = (node) => node.querySelector('.hd-win__tile-label svg path')?.getAttribute('d');
const top = (root) => root.querySelector('.hd-win__overlay:not(.is-closing):not(.is-under)');
const saved = (fetch) => fetch.mock.calls.filter(([url]) => String(url).includes('/tile-icon'));
const hold = (node) => {
  node.dispatchEvent(new Event('pointerdown', { bubbles: true }));
  vi.advanceTimersByTime(650);
  node.dispatchEvent(new Event('pointerup', { bubbles: true }));
};

describe('a tile’s icon', () => {
  it('every icon offered is one the screen can draw', () => {
    expect(TILE_ICONS.filter((name) => !ICONS[name])).toEqual([]);
  });

  it('wears the icon changed on a screen, by its key', async () => {
    const root = await mount({ icons: { light: 'fire' } });
    expect(drawn(tile(root, 0))).toBe(ICONS.fire.d);
    expect(drawn(tile(root, 1))).toBe(ICONS.fan.d);
  });

  it('press and hold opens Change icon; a pick saves it for this screen and draws it', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const fetch = vi.fn(async () => ({ ok: true, json: async () => ({ icons: { 'fan:fan.f': 'snowflake' } }) }));
    vi.stubGlobal('fetch', fetch);
    const root = await mount();
    hold(tile(root, 1));
    // The lift's click is not a press: the fan's own sheet does not open.
    tile(root, 1).click();
    await vi.waitFor(() => expect(top(root)?.textContent).toContain('Change icon'));
    expect(top(root).textContent).not.toContain('Speed');
    [...top(root).querySelectorAll('.hd-win__row-open')].find((b) => b.textContent.includes('Change icon')).click();
    await vi.waitFor(() => expect(top(root)?.querySelector('[aria-label="Cold"]')).not.toBeNull());
    expect(top(root).textContent).toContain('On every screen');
    top(root).querySelector('[aria-label="Cold"]').click();
    await vi.waitFor(() => expect(drawn(tile(root, 1))).toBe(ICONS.snowflake.d));
    const [url, init] = saved(fetch)[0];
    expect(String(url)).toContain('/api/panels/kitchen/tile-icon');
    expect(JSON.parse(init.body)).toEqual({ board: 'kitchen', key: 'fan:fan.f', icon: 'snowflake', everywhere: false });
  });

  it('"On every screen" asks for the board’s', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const fetch = vi.fn(async () => ({ ok: true, json: async () => ({ icons: { light: 'sleep' } }) }));
    vi.stubGlobal('fetch', fetch);
    const root = await mount();
    hold(tile(root, 0));
    await vi.waitFor(() => expect(top(root)?.textContent).toContain('Change icon'));
    top(root).querySelector('.hd-win__row-open').click();
    await vi.waitFor(() => expect(top(root)?.querySelector('.hd-win__switch')).not.toBeNull());
    top(root).querySelector('.hd-win__switch').click();
    top(root).querySelector('[aria-label="Sleep"]').click();
    await vi.waitFor(() => expect(saved(fetch)).toHaveLength(1));
    expect(JSON.parse(saved(fetch)[0][1].body).everywhere).toBe(true);
  });

  it('is not offered where the screen may not change its settings, or on no screen of its own', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    for (const opts of [{ mayChange: false }, { panelId: null }]) {
      const root = await mount(opts);
      hold(tile(root, 1));
      await Promise.resolve();
      expect(top(root)).toBeNull();
    }
  });

  it('a tap is still a tap, and a finger that moves is a swipe, not a hold', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const root = await mount();
    const fan = tile(root, 1);
    fan.dispatchEvent(Object.assign(new Event('pointerdown'), { clientX: 10, clientY: 10 }));
    fan.dispatchEvent(Object.assign(new Event('pointermove'), { clientX: 60, clientY: 10 }));
    vi.advanceTimersByTime(700);
    await Promise.resolve();
    expect(top(root)).toBeNull();
    fan.click();
    // The fan's own sheet.
    expect(top(root)?.textContent).toContain('On');
    expect(top(root)?.textContent).not.toContain('Change icon');
  });

  it('the phone face’s Quick tiles wear it too, and a hold there changes it (#313)', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const fetch = vi.fn(async () => ({ ok: true, json: async () => ({ icons: { 'fan:fan.f': 'snowflake' } }) }));
    vi.stubGlobal('fetch', fetch);
    const root = await mount({ icons: { 'fan:fan.f': 'fire' }, face: 'phone' });
    // The phone's sheets open over the page, not inside the face.
    const sheet = () => document.querySelector('.hd-win__overlay:not(.is-closing):not(.is-under)');
    const fan = [...root.querySelectorAll('.hd-ph__tile')].find((node) => node.textContent.includes('Fan'));
    expect(drawn(fan)).toBe(ICONS.fire.d);
    hold(fan);
    await vi.waitFor(() => expect(sheet()?.textContent).toContain('Change icon'));
    sheet().querySelector('.hd-win__row-open').click();
    await vi.waitFor(() => expect(sheet()?.querySelector('[aria-label="Cold"]')).not.toBeNull());
    sheet().querySelector('[aria-label="Cold"]').click();
    await vi.waitFor(() => expect(drawn(fan)).toBe(ICONS.snowflake.d));
    expect(JSON.parse(saved(fetch)[0][1].body).key).toBe('fan:fan.f');
  });
});
