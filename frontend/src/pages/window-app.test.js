import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';

import { runtimeCssFiles } from '../../tools/runtime-css.mjs';

import { firstTab, moved, pinnable } from './window-app.js';
import en from '../i18n/en/app.json';

const layout = {
  version: 1,
  tabs: [{ id: 'home', kind: 'home' }, { id: 'cameras', kind: 'cameras' }, { id: 'music', kind: 'music' }],
  first: { home: 'home', away: 'cameras' },
};

describe('app mode (pages/window-app.js)', () => {
  it('opens on the tab the person chose for home and for away', () => {
    expect(firstTab(layout, 'home')).toBe('home');
    expect(firstTab(layout, 'away')).toBe('cameras');
    expect(firstTab({ ...layout, first: { away: 'gone' } }, 'away')).toBe('home');
    expect(firstTab({ tabs: [] })).toBeNull();
  });

  it('moves a row and keeps the rest in order', () => {
    expect(moved(['a', 'b', 'c'], 0, 2)).toEqual(['b', 'c', 'a']);
    expect(moved(['a', 'b', 'c'], 2, -4)).toEqual(['c', 'a', 'b']);
    expect(moved(['a', 'b'], 5, 0)).toEqual(['a', 'b']);
  });

  it('offers what a person may pin, never a lock, and a kid no climate or scripts', () => {
    const rooms = [{ lights: ['light.a'], covers: ['cover.b'], scenes: [{ entity: 'scene.c' }], media: [{ entity: 'media_player.d' }] }];
    const config = { tiles: [{ entity: 'lock.front' }, { entity: 'script.e' }], climate: ['climate.f'] };
    expect(pinnable(config, rooms, {}).sort()).toEqual(['climate.f', 'cover.b', 'light.a', 'media_player.d', 'scene.c', 'script.e']);
    expect(pinnable(config, rooms, {}, true).sort()).toEqual(['cover.b', 'light.a', 'media_player.d', 'scene.c']);
    expect(pinnable(config, rooms, { 'light.a': {} })).toEqual(['light.a']);
  });

  it('names every tab, section and starting layout the server knows', () => {
    for (const kind of ['home', 'rooms', 'music', 'cameras', 'security', 'inbox', 'custom']) expect(en[`app.tab.${kind}`]).toBeTruthy();
    for (const id of ['home', 'away', 'quick', 'cameras', 'kid']) {
      expect(en[`app.template.${id}`]).toBeTruthy();
      expect(en[`app.template.${id}.about`]).toBeTruthy();
    }
  });

  it('keeps every control a finger high and every typed field 16 px or more (runtime/css/pages/app.css)', () => {
    const css = readFileSync(runtimeCssFiles().find((file) => file.endsWith('/pages/app.css')), 'utf8');
    expect(css).toMatch(/:root\.hd-app :is\(input, select, textarea\) \{ font-size: max\(16px, 1em\); \}/);
    expect(css).toContain('@media (prefers-reduced-motion: reduce)');
    expect(css).toContain('@media (orientation: landscape) and (max-height: 560px)');
    for (const rule of ['.hd-app__tab {', '.hd-app__action {', '.hd-app__chip {', '.hd-app__btn {']) {
      const body = css.slice(css.indexOf(rule), css.indexOf('}', css.indexOf(rule)));
      expect(body, rule).toMatch(/min-height: var\(--hd-touch-min|min-height: (4[4-9]|[5-9]\d)px|flex: 1 1 0/);
    }
  });
});
