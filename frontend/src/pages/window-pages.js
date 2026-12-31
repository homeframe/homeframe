/**
 * A second page of tiles (pages/window-tiles.js): a board with more tiles than
 * its row holds draws them a page at a time. A swipe across the row (touch),
 * or the arrow keys and Page Up / Page Down (a keyboard, a TV's remote), go
 * to the next page and back; small dots under the row say which page this is.
 *
 * The first page is the calm one: it is where the board starts, and where it
 * goes back to when the panel rests or nobody has touched it for a minute.
 * A board whose tiles fit one row has no dots and no gestures: it is drawn
 * exactly as before.
 */

import { el, setText } from '../core/dom.js';
import { t as tr } from '../core/i18n.js';
import { onRest } from '../core/rest.js';

/** How far a finger has to travel across the row, mostly sideways, to turn the page. */
export const SWIPE_PX = 48;
/** How long a page past the first stays without a touch before the board goes back to the first. */
export const PAGE_RETURN_MS = 60_000;
/** How long a named page past Home (#305) stays without a touch, on a screen that never rests,
 *  before the board goes back to Home. A screen that rests goes back as it rests. */
export const NAMED_RETURN_MS = 5 * 60_000;

/** The rail or the tabs (#305), fetched only by a board with named pages (NFR-2). */
const loadNav = () => import('./window-page-nav.js');

const rtl = (node) => (node.ownerDocument?.documentElement?.dir ?? node.ownerDocument?.dir) === 'rtl'
  || globalThis.getComputedStyle?.(node)?.direction === 'rtl';

/** `w`: the face's shared state (pages/window.js), with `w.pages` and `w.sections` from installTiles. */
export function installPages(w) {
  const { root, tilesNode } = w;
  w.page = 0;
  w.section ??= 0;
  const sections = w.sections ?? [{ pages: w.pages }];
  const count = () => w.pages.length;
  const named = sections.length > 1;
  w.justSwiped = () => false;
  w.goSection = () => {};
  if (count() < 2 && !named) {
    w.goPage = () => {};
    w.stopPages = () => {};
    return;
  }
  const doc = root.ownerDocument;
  // Said to a screen reader as the page changes; the dots are for the eye.
  const said = el('span', { class: 'hd-win__pages-said', attrs: { 'aria-live': 'polite' } });
  const dotsNode = el('span', { class: 'hd-win__page-dots', attrs: { 'aria-hidden': 'true' } });
  const indicator = el('div', { class: 'hd-win__pages', children: [dotsNode, said] });
  root.insertBefore(indicator, tilesNode.nextSibling);
  let dots = [];
  /** The dots for the section shown: none while it is one page. */
  function makeDots() {
    dots = count() < 2 ? [] : Array.from({ length: count() }, () => el('span', { class: 'hd-win__page-dot' }));
    dotsNode.replaceChildren(...dots);
    tilesNode.classList.toggle('has-pages', count() > 1);
  }

  let back = null;
  const settle = () => {
    clearTimeout(back);
    back = w.section !== 0 ? setTimeout(() => goSection(0), NAMED_RETURN_MS)
      : w.page === 0 ? null : setTimeout(() => goPage(0), PAGE_RETURN_MS);
  };
  function paintDots() {
    dots.forEach((dot, index) => dot.classList.toggle('is-current', index === w.page));
    if (count() > 1) setText(said, tr('tiles.pages.label', { page: w.page + 1, count: count() }));
  }
  /** To page `n` (0 is the first); `focus`: 'first' or 'last' tile of it, for a key. */
  function goPage(n, { focus = null } = {}) {
    const next = Math.max(0, Math.min(count() - 1, n));
    if (next !== w.page) {
      w.page = next;
      paintDots();
      w.paintTiles(w.live.states);
    }
    settle();
    if (focus) {
      const shown = w.pageTiles().filter((t) => !t.node.hidden);
      (focus === 'last' ? shown.at(-1) : shown[0])?.node.focus?.();
    }
  }
  /** To named page `n` (#305; 0 is Home), at its first row. */
  function goSection(n) {
    const next = Math.max(0, Math.min(sections.length - 1, n));
    if (next !== w.section) {
      w.section = next;
      w.pages = sections[next].pages;
      w.page = 0;
      makeDots();
      paintDots();
      w.paintTiles(w.live.states);
      if (named) setText(said, sections[next].name ?? '');
      w.pageNav?.paint?.(next);
      w.paintWeb?.();
    } else if (w.page !== 0) goPage(0);
    settle();
  }
  makeDots();
  paintDots();

  /* The rail or the tabs, fetched for a board with named pages only. A phone's
   * face draws the board's tiles its own way, and has none. Until it lands the
   * board shows Home, as it will when it is there. */
  let gone = false;
  if (named) {
    loadNav().then(async ({ installPageNav, styles }) => {
      await styles();
      if (gone || w.phone) return;
      w.pageNav = installPageNav(w, { sections, nav: w.named?.nav, go: goSection });
    }, () => {});
  }

  // A link shown as a page of the board (#398): its own part, for such a board only.
  if (sections.some((section) => section.web)) {
    import('./window-web.js').then((part) => { if (!gone) part.installWebPages(w, sections); }, () => {});
  }

  /* A swipe: sideways more than down, far enough. The tap a swipe ends with
   * is not a press on the tile under the finger. */
  let start = null;
  let swipedAt = 0;
  const listening = new AbortController();
  const { signal } = listening;
  tilesNode.addEventListener('pointerdown', (event) => {
    if (event.isPrimary === false) return;
    start = { x: event.clientX, y: event.clientY, id: event.pointerId };
  }, { passive: true, signal });
  tilesNode.addEventListener('pointerup', (event) => {
    const from = start;
    start = null;
    // Off the dock the house remote's own tiles are on the glass, one page of them.
    if (!from || from.id !== event.pointerId || w.tiles === w.handTiles || w.phone || count() < 2) return;
    const dx = event.clientX - from.x;
    const dy = event.clientY - from.y;
    if (Math.abs(dx) < SWIPE_PX || Math.abs(dx) < 1.5 * Math.abs(dy)) return;
    swipedAt = Date.now();
    // Toward the start of the line is back: left in English, right in Arabic.
    const forward = rtl(tilesNode) ? dx > 0 : dx < 0;
    goPage(w.page + (forward ? 1 : -1));
  }, { passive: true, signal });
  tilesNode.addEventListener('pointercancel', () => { start = null; }, { passive: true, signal });
  tilesNode.addEventListener('click', (event) => {
    if (Date.now() - swipedAt < 400) {
      event.stopPropagation();
      event.preventDefault();
    }
  }, { capture: true, signal });

  /* Keys: Page Down and Page Up turn the page; the arrows move along the row
   * and on to the next page past its last tile. Only on the board itself
   * (nothing open over it, no field being typed in). */
  doc?.addEventListener('keydown', (event) => {
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return;
    if (w.phone || w.nav?.isOpen?.() || w.card || w.tiles === w.handTiles) return;
    const active = doc.activeElement;
    const onRow = Boolean(active && tilesNode.contains(active));
    if (!onRow && active && active !== doc.body && active !== root) return;
    const flip = rtl(tilesNode);
    const key = event.key;
    let by = 0;
    if (key === 'PageDown') by = 1;
    else if (key === 'PageUp') by = -1;
    else if (key === 'ArrowRight' || key === 'ArrowLeft') {
      by = (key === 'ArrowRight') !== flip ? 1 : -1;
      if (onRow) {
        // Along the row first: the page turns only past its end.
        const shown = w.pageTiles().filter((t) => !t.node.hidden).map((t) => t.node);
        const at = shown.indexOf(active.closest('.hd-win__tile') ?? active);
        const to = at + by;
        if (at >= 0 && to >= 0 && to < shown.length) {
          event.preventDefault();
          shown[to].focus();
          settle();
          return;
        }
      }
    } else return;
    const target = w.page + by;
    if (target < 0 || target >= count()) return;
    event.preventDefault();
    goPage(target, { focus: onRow ? (by > 0 ? 'first' : 'last') : null });
  }, { signal });
  // Any touch or key on the board puts off going back to the first page.
  root.addEventListener('pointerdown', settle, { passive: true, signal });
  root.addEventListener('keydown', settle, { signal });

  // At rest, back to the first page, and to Home (#305): the board's idle time.
  const stopRest = onRest(() => goSection(0));
  w.goPage = goPage;
  w.goSection = goSection;
  w.justSwiped = () => Date.now() - swipedAt < 400;
  w.stopPages = () => {
    gone = true;
    listening.abort();
    stopRest();
    clearTimeout(back);
    w.pageNav?.stop?.();
    w.stopWeb?.();
  };
}
