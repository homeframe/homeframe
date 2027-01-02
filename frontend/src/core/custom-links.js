/**
 * A board's custom links (#339): `dashboard.links` (backend
 * models/dashboard.py `CustomLink`), each a page the house menu opens full
 * screen (pages/window-link.js). The server has already left off what this
 * screen may not show (the feature off; on a Kid or Guest screen, the links
 * not ticked for it), and refused any address that is not http or https; the
 * screen checks the address again before it puts it in a frame, so nothing
 * but a web page is ever opened from a board.
 */

/** The pictures a link may wear, as the board editor offers them (core/icons.js names). */
export const LINK_ICONS = [
  'link', 'home', 'chart', 'list', 'calendar', 'checkboxMarked', 'tune', 'food',
  'music', 'camera', 'car', 'leaf',
];
/** How many links a board may hold (the server's MAX_CUSTOM_LINKS). */
export const MAX_LINKS = 12;
/** The longest name a link may have (the server's). */
export const LINK_LABEL_MAX = 32;
/** The longest address (the server's LINK_URL_MAX). */
export const LINK_URL_MAX = 2048;
/** Where a link shows besides the menu (#398, the server's LinkShow): a tile, or a page of the board. */
export const LINK_SHOWS = ['menu', 'tile', 'page'];
/** How often a tile or a page loads its site again, in minutes; 0 never (the server's LinkRefresh). */
export const LINK_REFRESHES = [0, 5, 15, 30, 60, 360, 1440];
/** How many links a board may show as a tile or a page (the server's MAX_FRAMED_LINKS). */
export const MAX_FRAMED = 3;
/** Query keys that carry a secret; an address with one is refused (the server's `_SECRET_KEYS`). */
const SECRET_KEYS = new Set(['access_token', 'api_password', 'password', 'auth', 'authsig']);

/**
 * Why `raw` is not an address a link may hold, as a key of the words
 * (`admin.customLinks.bad.<why>`), or null when it is one.
 * @param {string} raw
 * @returns {null | 'empty' | 'long' | 'spaces' | 'scheme' | 'host' | 'login' | 'secret'}
 */
export function linkUrlProblem(raw) {
  const value = String(raw ?? '').trim();
  if (!value) return 'empty';
  if (value.length > LINK_URL_MAX) return 'long';
  // eslint-disable-next-line no-control-regex
  if (/[\s\u0000-\u001f\u007f]/.test(value)) return 'spaces';
  if (!/^https?:\/\//i.test(value)) return 'scheme';
  // A site right after the slashes (`http:///x` is no address of a site).
  if (!/^https?:\/\/[^/?#]/i.test(value)) return 'host';
  let url;
  try {
    url = new URL(value);
  } catch {
    return 'host';
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return 'scheme';
  if (!url.hostname) return 'host';
  if (url.username || url.password) return 'login';
  const keys = [...url.searchParams.keys(), ...new URLSearchParams(url.hash.replace(/^#/, '')).keys()];
  if (keys.some((key) => SECRET_KEYS.has(key.toLowerCase()))) return 'secret';
  return null;
}

/** The address a frame may open, or null: http or https only, never javascript:, data: or file:. */
export function linkHref(raw) {
  if (linkUrlProblem(raw)) return null;
  return new URL(String(raw).trim()).href;
}

/**
 * The board's links as the menu draws them: each with an id, a name and an
 * address a frame may open, the picture one of LINK_ICONS (else `link`).
 * @param {object | null | undefined} dashboard
 * `show` says where else it is (`menu`: only there), `refresh` how often a
 * tile or a page loads it again, in minutes.
 * @returns {{ id: string, label: string, url: string, icon: string, show: string, refresh: number }[]}
 */
export function linksOf(dashboard) {
  const links = Array.isArray(dashboard?.links) ? dashboard.links : [];
  const seen = new Set();
  const out = [];
  for (const link of links) {
    if (!link || typeof link !== 'object') continue;
    const id = typeof link.id === 'string' ? link.id : '';
    const label = typeof link.label === 'string' ? link.label.trim() : '';
    const url = linkHref(link.url);
    if (!id || !label || !url || seen.has(id)) continue;
    seen.add(id);
    out.push({
      id, label, url,
      icon: LINK_ICONS.includes(link.icon) ? link.icon : 'link',
      show: LINK_SHOWS.includes(link.show) ? link.show : 'menu',
      refresh: LINK_REFRESHES.includes(link.refresh) ? link.refresh : 0,
    });
    if (out.length >= MAX_LINKS) break;
  }
  return out;
}

/**
 * The board's tiles with its links shown as a tile (#398) after them, each
 * `{ kind: 'web', link, label, web }` (keyed by its link, core/arrange.js),
 * so the arrangement's order, size and rules apply to it as to any tile.
 */
export function withLinkTiles(config = {}, dashboard = null) {
  const tiles = linksOf(dashboard).filter((link) => link.show === 'tile')
    .map((link) => ({ kind: 'web', link: link.id, label: link.label, web: link }));
  return tiles.length ? { ...config, tiles: [...(config.tiles ?? []), ...tiles] } : config;
}
