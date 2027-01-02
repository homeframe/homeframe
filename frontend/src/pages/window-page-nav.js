/**
 * The rail or the tabs of a board with named pages (#305, core/named-pages.js):
 * Home, Cameras, Kids, each a button that shows its page's tiles. Its own chunk
 * with its own styles (NFR-2): only a board with named pages fetches it
 * (pages/window-pages.js), and the board draws Home until it lands.
 *
 * - `rail`: down the side of the glass, an icon over each name; on a wide
 *   glass the names sit beside their icons. It is on the start side of the
 *   line, so on the right in Arabic.
 * - `tabs`: a row along the foot under the tiles, short on an 800x480 glass.
 *   A phone-sized glass always draws tabs: a rail would eat its width.
 *
 * A tablist: Tab reaches each page, the arrow keys move along it (a keyboard,
 * a TV's remote in a browser), Home and End to its ends; the page follows the focus. Off the dock
 * (the house remote's own tiles) and in media mode it stands aside with the
 * dots (runtime/css: `is-handheld`, `is-media`).
 */

import { el, icon } from '../core/dom.js';
import { ICONS } from '../core/icons.js';
import { t as tr } from '../core/i18n.js';
import { glassOf } from '../core/arrange.js';
import { lazySheet } from '../core/lazy.js';
import sheetUrl from './window-page-nav.css?url';

/* The pictures the core set does not have; the rest are its own. */
const s = (d) => ({ d, stroke: true });
const OWN = {
  kids: s('M12 3.7a8.3 8.3 0 1 0 0 16.6a8.3 8.3 0 0 0 0-16.6ZM9 10h.01M15 10h.01M8.6 14a4.2 4.2 0 0 0 6.8 0'),
  sports: s('M12 3.7a8.3 8.3 0 1 0 0 16.6a8.3 8.3 0 0 0 0-16.6ZM12 8.2l3.4 2.4-1.3 4H9.9l-1.3-4ZM12 3.7v4.5M15.4 10.6l4.3-1.4M14.1 14.6l2.6 3.8M9.9 14.6l-2.6 3.8M8.6 10.6 4.3 9.2'),
  star: s('M12 3.8l2.5 5.2 5.7.8-4.1 4 1 5.6L12 16.8l-5.1 2.6 1-5.6-4.1-4 5.7-.8Z'),
};
const PICTURES = {
  home: ICONS.home,
  camera: ICONS.camera,
  music: ICONS.music,
  lights: ICONS.light,
  climate: ICONS.climate,
  food: ICONS.food,
  bed: ICONS.sleep,
  ...OWN,
};
/** The rail's and the tabs' stylesheet, linked once; settles when it applies. */
export const styles = () => lazySheet(sheetUrl);

/** A page with no icon of its own wears the first letter of its name. */
const pictureOf = (page, index) => PICTURES[page.icon] ?? (index === 0 ? ICONS.home : null);

/**
 * `w`: the face's shared state; `sections`: its named pages, each with its
 * tiles; `go(n)`: show page `n`. Returns `{ paint(n), stop() }`.
 */
export function installPageNav(w, { sections, nav = 'tabs', go }) {
  const { root } = w;
  // A phone-sized glass always has tabs (#305): a rail eats its width.
  const style = nav === 'rail' && glassOf() !== 'phone' ? 'rail' : 'tabs';
  const buttons = sections.map((section, index) => {
    const picture = pictureOf(section, index);
    const mark = picture
      ? icon(picture, { size: 24, class: 'hd-win__nav-icon' })
      : el('span', { class: 'hd-win__nav-icon hd-win__nav-letter', text: Array.from(section.name ?? '?')[0] ?? '?', attrs: { 'aria-hidden': 'true' } });
    const button = el('button', {
      class: 'hd-win__nav-tab',
      // Every page in the Tab order, as the screens' other tabs are: a remote's Tab reaches each.
      attrs: { type: 'button', role: 'tab', 'aria-selected': index === 0 ? 'true' : 'false' },
      children: [mark, el('span', { class: 'hd-win__nav-name', text: section.name ?? '' })],
    });
    button.addEventListener('click', () => go(index));
    return button;
  });
  const bar = el('nav', {
    class: `hd-win__nav hd-win__nav--${style}`,
    attrs: { 'aria-label': tr('tiles.namedPages.label') },
    children: [el('div', { class: 'hd-win__nav-list', attrs: { role: 'tablist', 'aria-orientation': style === 'rail' ? 'vertical' : 'horizontal' }, children: buttons })],
  });
  /* Along the list: the arrows of its own direction (start to end in the
   * reading direction for tabs), Home and End. The page follows the focus. */
  bar.addEventListener('keydown', (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const at = buttons.indexOf(event.target.closest?.('.hd-win__nav-tab'));
    if (at < 0) return;
    const rtl = getComputedStyle(bar).direction === 'rtl';
    const along = style === 'rail'
      ? { ArrowDown: 1, ArrowUp: -1 }
      : { ArrowRight: rtl ? -1 : 1, ArrowLeft: rtl ? 1 : -1 };
    let to = null;
    if (event.key in along) to = Math.max(0, Math.min(buttons.length - 1, at + along[event.key]));
    else if (event.key === 'Home') to = 0;
    else if (event.key === 'End') to = buttons.length - 1;
    if (to === null) return;
    event.preventDefault();
    event.stopPropagation();
    buttons[to].focus();
    go(to);
  });
  root.classList.add(style === 'rail' ? 'has-page-rail' : 'has-page-tabs');
  root.append(bar);

  function paint(current) {
    buttons.forEach((button, index) => {
      const on = index === current;
      button.setAttribute('aria-selected', on ? 'true' : 'false');
      button.classList.toggle('is-current', on);
    });
  }
  paint(w.section ?? 0);
  return {
    style,
    node: bar,
    paint,
    stop() {
      bar.remove();
      root.classList.remove('has-page-rail', 'has-page-tabs');
    },
  };
}
