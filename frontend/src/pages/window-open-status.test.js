// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setFeaturesOff } from '../core/features.js';
import { _resetLayers } from '../core/layer.js';
import { _resetSurfaceManager } from '../core/surface-manager.js';
import { closeAllDetails, isDetailOpen } from '../detail/screen.js';
import { pinClock } from '../../test-clock.js';
import { tileValue } from './window-tiles.js';

/* An open link tile with `status_entity`: a compact live icon value in place
 * of "Open", and a tap still opens the board's custom link. */

const LINKS = [
  { id: 'weather', label: 'Weather', url: 'https://weather.example/', icon: 'weather' },
  { id: 'pollen', label: 'Pollen', url: 'https://pollen.example/', icon: 'fan' },
];

beforeEach(() => {
  _resetSurfaceManager();
  _resetLayers();
  pinClock('2026-12-22T14:00:00');
  document.body.replaceChildren();
});

afterEach(() => {
  closeAllDetails();
  setFeaturesOff(null);
  vi.useRealTimers();
  document.body.replaceChildren();
});

describe('what an open link tile with a status entity says', () => {
  it('a weather entity: its condition icon and temperature, compact', () => {
    const tile = { kind: 'open', path: 'link:weather', icon: 'weather', label: 'Weather', status_entity: 'weather.example_home' };
    const states = { 'weather.example_home': { state: 'cloudy', attributes: { temperature: 4.4 } } };
    expect(tileValue(tile, states)).toEqual({ value: '4°', weather: 'cloudy', compact: true });
  });

  it('a level sensor: its level with the tile icon, the long aside dropped', () => {
    const tile = { kind: 'open', path: 'link:pollen', icon: 'fan', label: 'Pollen', status_entity: 'sensor.example_pollen' };
    expect(tileValue(tile, { 'sensor.example_pollen': { state: 'Low (grass, mugwort)' } })).toEqual({ value: 'Low', unit: undefined, compact: true, icon: 'fan' });
  });

  it('a missing reading shows the normal text, and the live value returns when data comes back', () => {
    const tile = { kind: 'open', path: 'link:pollen', icon: 'fan', label: 'Pollen', status_entity: 'sensor.example_pollen' };
    const gone = { 'sensor.example_pollen': { state: 'unavailable' } };
    expect(tileValue(tile, gone)).toMatchObject({ value: 'Open', compact: true, icon: 'fan' });
    // The tile's own configured value is its normal text when it has one.
    const configured = { ...tile, value: 'Open pollen' };
    expect(tileValue(configured, gone)).toMatchObject({ value: 'Open pollen', compact: true, icon: 'fan' });
    expect(tileValue({ ...tile, status_entity: 'sensor.example_pollen' }, { 'sensor.example_pollen': { state: 'unknown' } })).toMatchObject({ value: 'Open' });
    // Live data returns: the mini forecast is back.
    expect(tileValue(tile, { 'sensor.example_pollen': { state: 'Low (grass, mugwort)' } })).toEqual({ value: 'Low', unit: undefined, compact: true, icon: 'fan' });
    expect(tileValue({ kind: 'open', path: 'shopping', label: 'Shopping list' }, {})).toEqual({ value: 'Open' });
  });
});

describe('an open tile with its own outside url', () => {
  it('shows live status, opens the page on tap, and adds no menu entry', async () => {
    const { default: widget } = await import('./window.js');
    const linkFraming = vi.fn(async () => ({ frames: true }));
    const url = 'https://example.com/café';
    const canonical = 'https://example.com/caf%C3%A9';
    const states = { 'weather.example_home': { state: 'cloudy', attributes: { temperature: 4.4 } } };
    const ctx = {
      states,
      config: {
        morning: false,
        weather: { entity: 'weather.example_home', line: false },
        tiles: [
          { kind: 'open', url, icon: 'weather', label: 'Weather', status_entity: 'weather.example_home' },
        ],
      },
      dashboard: { id: 'home' },
      callService: () => {},
      api: { linkFraming },
    };
    const root = widget.render(ctx);
    document.body.append(root);
    const value = root.querySelector('.hd-win__tile-value');
    expect(value.classList.contains('is-status')).toBe(true);
    expect(value.textContent).toBe('4°');
    expect(root.querySelector('.hd-win__tile--open').classList.contains('hd-win__tile--status')).toBe(true);
    root.querySelector('.hd-win__tile--open').click();
    for (let i = 0; i < 50 && !document.querySelector('iframe.hd-link__frame'); i += 1) await new Promise((r) => setTimeout(r, 5));
    expect(linkFraming).toHaveBeenCalledWith('home', null, window.location.origin, canonical);
    expect(document.querySelector('iframe.hd-link__frame').getAttribute('src')).toBe(canonical);
    // The tile opens the page itself, never the house menu.
    expect(document.querySelector('.hd-win__house')).toBeNull();
    // The board has no custom link, so the menu gains no link entry.
    closeAllDetails();
    root.querySelector('.hd-win__more').click();
    for (let i = 0; i < 50 && !document.querySelector('[data-entry]'); i += 1) await new Promise((r) => setTimeout(r, 5));
    expect(document.querySelector('[data-entry]')).not.toBeNull();
    expect(document.querySelector('[data-entry^="link-"]')).toBeNull();
    root._face?.destroy?.();
    root._destroy?.();
    root.remove();
  });

  it('stays on the board with a note when the address list refuses the page', async () => {
    const { default: widget } = await import('./window.js');
    const linkFraming = vi.fn(async () => ({ allowed: false }));
    const root = widget.render({
      states: {},
      config: {
        morning: false,
        tiles: [{ kind: 'open', url: 'https://weather.example/', label: 'Weather' }],
      },
      dashboard: { id: 'home' },
      callService: () => {},
      api: { linkFraming },
    });
    document.body.append(root);
    root.querySelector('.hd-win__tile--open').click();
    for (let i = 0; i < 50 && !root.querySelector('.hd-win__note'); i += 1) await new Promise((r) => setTimeout(r, 5));
    expect(linkFraming).toHaveBeenCalledWith('home', null, window.location.origin, 'https://weather.example/');
    expect(root.querySelector('.hd-win__note').textContent).toContain("This page can't be opened here");
    expect(document.querySelector('iframe.hd-link__frame')).toBeNull();
    expect(isDetailOpen()).toBe(false);
    root._face?.destroy?.();
    root._destroy?.();
    root.remove();
  });

  it('opens the viewer with a did-not-load message and Back when the page does not answer', async () => {
    const { default: widget } = await import('./window.js');
    const linkFraming = vi.fn(async () => ({ allowed: true, frames: null }));
    const root = widget.render({
      states: {},
      config: {
        morning: false,
        tiles: [{ kind: 'open', url: 'https://weather.example/', label: 'Weather' }],
      },
      dashboard: { id: 'home' },
      callService: () => {},
      api: { linkFraming },
    });
    document.body.append(root);
    // Let the surface manager's history cleanup from an earlier test land first.
    await new Promise((r) => setTimeout(r, 30));
    root.querySelector('.hd-win__tile--open').click();
    for (let i = 0; i < 300 && !document.querySelector('.hd-link__failed'); i += 1) await new Promise((r) => setTimeout(r, 5));
    expect(document.querySelector('.hd-link__failed')).not.toBeNull();
    expect(isDetailOpen()).toBe(true);
    const said = document.querySelector('.hd-link__failed');
    expect(said.textContent).toContain('This page did not load');
    expect(document.querySelector('iframe.hd-link__frame')).toBeNull();
    document.querySelector('.hd-detail__back').click();
    expect(isDetailOpen()).toBe(false);
    root._face?.destroy?.();
    root._destroy?.();
    root.remove();
  });

  it('does not open the page while custom links are off, and falls back to its path', async () => {
    const { default: widget } = await import('./window.js');
    const linkFraming = vi.fn(async () => ({ frames: true }));
    setFeaturesOff(['custom_links']);
    const root = widget.render({
      states: {},
      config: {
        morning: false,
        tiles: [
          { kind: 'open', url: 'https://weather.example/', path: 'shopping', label: 'Weather' },
        ],
      },
      dashboard: { id: 'home' },
      callService: () => {},
      api: { linkFraming },
    });
    document.body.append(root);
    root.querySelector('.hd-win__tile--open').click();
    await new Promise((r) => setTimeout(r, 30));
    expect(linkFraming).not.toHaveBeenCalled();
    expect(document.querySelector('iframe.hd-link__frame')).toBeNull();
    root._face?.destroy?.();
    root._destroy?.();
    root.remove();
  });
});

describe('open link tiles with a live status on the window', () => {
  it('shows the compact icon values with no "Open", and a tap opens the link', async () => {
    const { default: widget } = await import('./window.js');
    const linkFraming = vi.fn(async () => ({ frames: true }));
    const states = {
      'weather.example_home': { state: 'cloudy', attributes: { temperature: 4.4 } },
      'sensor.example_pollen': { state: 'Low (grass, mugwort)' },
    };
    const ctx = {
      states,
      config: {
        morning: false,
        weather: { entity: 'weather.example_home', line: false },
        tiles: [
          { kind: 'open', path: 'link:weather', icon: 'weather', label: 'Weather', status_entity: 'weather.example_home' },
          { kind: 'open', path: 'link:pollen', icon: 'fan', label: 'Pollen', status_entity: 'sensor.example_pollen' },
        ],
      },
      dashboard: { id: 'home', links: LINKS },
      callService: () => {},
      api: { linkFraming },
    };
    const root = widget.render(ctx);
    document.body.append(root);
    const values = [...root.querySelectorAll('.hd-win__tile-value')];
    expect(values[0].classList.contains('is-status')).toBe(true);
    expect(values[0].textContent).toBe('4°');
    expect(values[0].querySelector('.hd-wx--cloudy')).not.toBeNull();
    expect(values[1].classList.contains('is-status')).toBe(true);
    expect(values[1].textContent).toBe('Low');
    expect(values[1].querySelector('.hd-win__tile-status svg')).not.toBeNull();
    expect(root.textContent).not.toContain('Open');
    const tiles = [...root.querySelectorAll('.hd-win__tile--open')];
    expect(tiles[0].classList.contains('hd-win__tile--status')).toBe(true);
    expect(tiles[1].classList.contains('hd-win__tile--status')).toBe(true);
    tiles[1].click();
    for (let i = 0; i < 50 && !document.querySelector('iframe.hd-link__frame'); i += 1) await new Promise((r) => setTimeout(r, 5));
    expect(linkFraming).toHaveBeenCalledWith('home', 'pollen', window.location.origin, undefined, true);
    expect(document.querySelector('iframe.hd-link__frame').getAttribute('src')).toBe(LINKS[1].url);
    root._face?.destroy?.();
    root._destroy?.();
    root.remove();
  });

  it('gates a tile that opens a board link by the address list, with a note and no viewer', async () => {
    const { default: widget } = await import('./window.js');
    const linkFraming = vi.fn(async () => ({ allowed: false }));
    const root = widget.render({
      states: {},
      config: {
        morning: false,
        tiles: [{ kind: 'open', path: 'link:pollen', label: 'Pollen' }],
      },
      dashboard: { id: 'home', links: LINKS },
      callService: () => {},
      api: { linkFraming },
    });
    document.body.append(root);
    root.querySelector('.hd-win__tile--open').click();
    for (let i = 0; i < 50 && !root.querySelector('.hd-win__note'); i += 1) await new Promise((r) => setTimeout(r, 5));
    expect(linkFraming).toHaveBeenCalledWith('home', 'pollen', window.location.origin, undefined, true);
    expect(root.querySelector('.hd-win__note').textContent).toContain("This page can't be opened here");
    expect(document.querySelector('iframe.hd-link__frame')).toBeNull();
    expect(isDetailOpen()).toBe(false);
    root._face?.destroy?.();
    root._destroy?.();
    root.remove();
  });
});
