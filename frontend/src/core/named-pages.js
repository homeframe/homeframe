/**
 * Named pages of a board's tiles (#305): Home, Cameras, Kids, Sports, each
 * with its own tiles, and a rail down the side or a row of tabs along the foot
 * to move between them. Off by default: a board without them (or with fewer
 * than two) is one page of tiles, drawn exactly as before.
 *
 * The pages are `dashboard.named_pages` (backend/homeframe/models/dashboard.py
 * `NamedPages`), kept beside the generated tiles like the arrangement, so
 * regenerating the room's tiles keeps them. A page names its tiles by key
 * (core/arrange.js `tileKeys`); the first page, Home, also holds every tile no
 * page names, so a tile new to the room shows on Home until somebody moves it.
 *
 * Plain functions, no DOM: the screens (pages/window-tiles.js) and the board
 * editor (admin/components/BoardNamedPages.tsx) both use them. The rail and
 * the tabs themselves are pages/window-page-nav.js, loaded only by a board that
 * has named pages.
 */

import { tileKeys } from './arrange.js';

/** How many named pages a board may have (the server's MAX_NAMED_PAGES). */
export const MAX_NAMED_PAGES = 6;
/** The longest name a page may have (the server's NamedPage.name). */
export const PAGE_NAME_MAX = 24;
/** The pictures a page can wear on its tab (the server's NamedPageIcon). */
export const PAGE_ICONS = ['home', 'camera', 'kids', 'sports', 'music', 'lights', 'climate', 'star', 'food', 'bed'];
/** How a screen moves between them: a rail down the side, or tabs along the foot. */
export const PAGE_NAVS = ['tabs', 'rail'];

/**
 * The board's named pages as a screen draws them, or null when it has none
 * (fewer than two pages is none: a single page is the board as it always was).
 *
 * @param {object | null | undefined} named `dashboard.named_pages`
 * @returns {{ nav: 'rail' | 'tabs', pages: { id: string, name: string, icon: string | null, tiles: string[] }[] } | null}
 */
export function namedPagesOf(named) {
  const list = Array.isArray(named?.pages) ? named.pages : [];
  const pages = list
    .filter((page) => page && typeof page === 'object' && typeof page.name === 'string' && page.name.trim())
    .slice(0, MAX_NAMED_PAGES)
    .map((page, index) => ({
      id: typeof page.id === 'string' && page.id ? page.id : `page-${index + 1}`,
      name: page.name.trim(),
      icon: PAGE_ICONS.includes(page.icon) ? page.icon : null,
      tiles: (Array.isArray(page.tiles) ? page.tiles : []).filter((key) => typeof key === 'string'),
    }));
  if (pages.length < 2) return null;
  return { nav: named.nav === 'rail' ? 'rail' : 'tabs', pages };
}

/**
 * The board's tiles (arranged: each may carry its `key`) sorted onto the named
 * pages: a page holds the tiles it names, in the board's order; the first page
 * also holds every tile no page names. A tile two pages name is on both.
 *
 * @param {object[]} tiles
 * @param {{ pages: { tiles: string[] }[] }} named from `namedPagesOf`
 * @returns {object[][]} one list per page
 */
export function sortOntoPages(tiles = [], named = null) {
  const list = Array.isArray(tiles) ? tiles : [];
  if (!named?.pages?.length) return [list];
  const generated = tileKeys(list);
  const keyOf = (tile, index) => (typeof tile?.key === 'string' ? tile.key : generated[index]);
  const claimed = new Set(named.pages.flatMap((page) => page.tiles));
  return named.pages.map((page, at) => {
    const own = new Set(page.tiles);
    return list.filter((tile, index) => {
      const key = keyOf(tile, index);
      return own.has(key) || (at === 0 && !claimed.has(key));
    });
  });
}

/** A page id not taken yet, from its name: `cameras`, `kids-2`. */
export function pageId(name, taken = []) {
  const base = String(name ?? '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 24) || 'page';
  const used = new Set(taken);
  if (!used.has(base)) return base;
  for (let n = 2; ; n += 1) if (!used.has(`${base}-${n}`)) return `${base}-${n}`;
}
