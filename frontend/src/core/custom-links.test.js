import { describe, expect, it } from 'vitest';

import { LINK_ICONS, linkHref, linksOf, linkUrlProblem, MAX_LINKS, withLinkTiles } from './custom-links.js';
import { tileKeys } from './arrange.js';

describe('a custom link\'s address (#339)', () => {
  it('takes http and https addresses', () => {
    expect(linkUrlProblem('http://homeassistant.local:8123/dartnest')).toBeNull();
    expect(linkUrlProblem('  https://example.com/a?b=c  ')).toBeNull();
    expect(linkHref(' https://example.com/a ')).toBe('https://example.com/a');
  });

  it.each([
    ['', 'empty'],
    ['   ', 'empty'],
    ['javascript:alert(1)', 'scheme'],
    ['JavaScript:alert(1)', 'scheme'],
    ['data:text/html,<p>hi</p>', 'scheme'],
    ['file:///etc/passwd', 'scheme'],
    ['//example.com/', 'scheme'],
    ['example.com', 'scheme'],
    ['http://exa mple.com/', 'spaces'],
    ['http://example.com/\nx', 'spaces'],
    ['http://user:secret@example.com/', 'login'],
    ['http://example.com/?access_token=abc', 'secret'],
    ['http://example.com/#auth=abc', 'secret'],
    [`https://example.com/${'a'.repeat(2048)}`, 'long'],
  ])('refuses %j (%s)', (raw, why) => {
    expect(linkUrlProblem(raw)).toBe(why);
    expect(linkHref(raw)).toBeNull();
  });
});

describe('a board\'s links as the menu draws them', () => {
  it('keeps the good ones in order, each with a picture', () => {
    const links = linksOf({
      links: [
        { id: 'darts', label: ' Darts ', url: 'http://homeassistant.local:8123/dartnest' },
        { id: 'bad', label: 'Bad', url: 'javascript:alert(1)' },
        { id: 'darts', label: 'Again', url: 'https://example.com/' },
        { id: 'nameless', label: '', url: 'https://example.com/' },
        { id: 'list', label: 'Upkeep', url: 'https://example.com/upkeep', icon: 'list' },
        { id: 'odd', label: 'Odd', url: 'https://example.com/odd', icon: 'rocket' },
        null,
      ],
    });
    expect(links).toEqual([
      { id: 'darts', label: 'Darts', url: 'http://homeassistant.local:8123/dartnest', icon: 'link', show: 'menu', refresh: 0 },
      { id: 'list', label: 'Upkeep', url: 'https://example.com/upkeep', icon: 'list', show: 'menu', refresh: 0 },
      { id: 'odd', label: 'Odd', url: 'https://example.com/odd', icon: 'link', show: 'menu', refresh: 0 },
    ]);
  });

  it('is empty for a board without links, and never more than a board may hold', () => {
    expect(linksOf(null)).toEqual([]);
    expect(linksOf({})).toEqual([]);
    const many = Array.from({ length: 20 }, (_, n) => ({ id: `l${n}`, label: `L${n}`, url: 'https://example.com/' }));
    expect(linksOf({ links: many })).toHaveLength(MAX_LINKS);
  });

  it('offers only pictures the screens can draw', async () => {
    const { ICONS } = await import('./icons.js');
    for (const icon of LINK_ICONS) expect(ICONS[icon], icon).toBeTruthy();
  });
});

describe('a link on the board itself (#398)', () => {
  it('knows where it shows and how often it loads again, else only the menu and never', () => {
    const [tile, page, odd] = linksOf({
      links: [
        { id: 'radar', label: 'Radar', url: 'https://radar.example.com/', show: 'tile', refresh: 15 },
        { id: 'grafana', label: 'Grafana', url: 'http://grafana.local:3000/d/house', show: 'page' },
        { id: 'odd', label: 'Odd', url: 'https://example.com/', show: 'window', refresh: 7 },
      ],
    });
    expect([tile.show, tile.refresh]).toEqual(['tile', 15]);
    expect([page.show, page.refresh]).toEqual(['page', 0]);
    expect([odd.show, odd.refresh]).toEqual(['menu', 0]);
  });

  it('puts the links shown as a tile after the board\'s tiles, each keyed by its link', () => {
    const config = { tiles: [{ kind: 'light', entity: 'light.kitchen' }] };
    const out = withLinkTiles(config, {
      links: [
        { id: 'radar', label: 'Radar', url: 'https://radar.example.com/', show: 'tile' },
        { id: 'menu', label: 'Menu only', url: 'https://example.com/' },
        { id: 'page', label: 'A page', url: 'https://example.com/p', show: 'page' },
        { id: 'bad', label: 'Bad', url: 'javascript:alert(1)', show: 'tile' },
      ],
    });
    expect(out.tiles.map((tile) => tile.kind)).toEqual(['light', 'web']);
    expect(out.tiles[1]).toMatchObject({ kind: 'web', link: 'radar', label: 'Radar', web: { url: 'https://radar.example.com/' } });
    expect(tileKeys(out.tiles)).toEqual(['light', 'web:radar']);
    // No link shown as a tile: the very same config.
    expect(withLinkTiles(config, { links: [] })).toBe(config);
    expect(withLinkTiles(config, null)).toBe(config);
  });
});
