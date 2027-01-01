// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setFeaturesOff } from '../core/features.js';
import { _resetLayers } from '../core/layer.js';
import { _resetSurfaceManager } from '../core/surface-manager.js';
import { closeAllDetails } from '../detail/screen.js';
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

  it('unavailable says a dash, and no status entity keeps the old words', () => {
    const tile = { kind: 'open', path: 'link:pollen', icon: 'fan', label: 'Pollen', status_entity: 'sensor.example_pollen' };
    expect(tileValue(tile, { 'sensor.example_pollen': { state: 'unavailable' } })).toMatchObject({ value: '—', compact: true });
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
    expect(linkFraming).toHaveBeenCalledWith('home', 'pollen', window.location.origin);
    expect(document.querySelector('iframe.hd-link__frame').getAttribute('src')).toBe(LINKS[1].url);
    root._face?.destroy?.();
    root._destroy?.();
    root.remove();
  });
});
