/**
 * A web page on the board itself (#398): a custom link (#339,
 * core/custom-links.js) the household chose to show as a tile among the
 * room's tiles, or as a page of the board of its own beside its named pages
 * (a Home Assistant dashboard, Grafana, a weather radar, the school's lunch
 * menu). Its own chunk with its own styles: only a board with such a link
 * fetches it (pages/window-tiles.js, pages/window-pages.js).
 *
 * The frame is the menu's frame (pages/window-link.js): the same sandbox and
 * no referrer, and an `allow` list that gives the page none of the screen's
 * devices (camera, microphone, location, sound that starts by itself). The
 * address is an admin's, saved with the board and checked by the server and
 * again here (http or https only); a screen never chooses one.
 *
 * A site that refuses to be shown in another page (X-Frame-Options, CSP
 * frame-ancestors) is said so plainly, as the menu says it: the server reads
 * the page's headers first (backend api/custom_links.py). The board editor
 * already said it when the link was kept, and offered the menu instead.
 * Homeframe never goes around a refusal.
 *
 * A frame is a whole site running on the screen, so it runs only while it is
 * seen: on the page of tiles or the named page on the glass, with the screen
 * awake and the page in front. Off the glass, resting or hidden, the frame is
 * taken away and the calm card stays; back on the glass the page loads again.
 * Until it has loaded the card says so, and the page fades in over it when it
 * has; a refresh loads the page again behind the one shown and swaps them only
 * once it is in, so nothing blinks. A page that never says it loaded gets an
 * honest "not answering", and is tried again at the next refresh or wake.
 */

import { el, NAME, setText } from '../core/dom.js';
import { linkHref } from '../core/custom-links.js';
import { t as tr } from '../core/i18n.js';
import { lazySheet } from '../core/lazy.js';
import { isResting, onRest, onWake } from '../core/rest.js';
import { LINK_SANDBOX } from './window-link.js';
import sheetUrl from './window-web.css?url';

/** None of the screen's own devices for a page from another site. */
export const WEB_ALLOW = "camera 'none'; microphone 'none'; geolocation 'none'; display-capture 'none'; payment 'none'; usb 'none'; autoplay 'none'; fullscreen 'none'";
/** How long a page has to say it loaded before the card says it is not answering. */
export const WEB_LOAD_MS = 30_000;
/** How long the page shown stays under a refreshed one fading in (window-web.css's .25 s). */
export const WEB_SWAP_MS = 400;
/** How long the server has to say whether the page may be framed before the frame is tried anyway. */
export const WEB_FRAMING_MS = 5000;

/** The server's answer for a board's link (true, false or null), null when it is late or fails. */
async function framingOf(w, link) {
  const api = w?.live?.api;
  const board = w?.live?.dashboard?.id;
  if (!api?.linkFraming || !board) return null;
  let timer = null;
  try {
    const answer = await Promise.race([
      api.linkFraming(board, link.id, globalThis.location?.origin ?? null),
      new Promise((resolve) => { timer = setTimeout(() => resolve(null), WEB_FRAMING_MS); }),
    ]);
    return typeof answer?.frames === 'boolean' ? answer.frames : null;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

/** The frame for `link`, faded in only once it has loaded. */
export function webFrame(link) {
  return el('iframe', {
    class: 'hd-web__frame',
    attrs: {
      src: link.url,
      title: tr('link.frame', { name: link.label }),
      sandbox: LINK_SANDBOX,
      allow: WEB_ALLOW,
      referrerpolicy: 'no-referrer',
      loading: 'eager',
    },
  });
}

/**
 * One page in one place: `host` is the box it fills, `seen()` whether it is
 * on the glass now; `full` for a page of the board (the longer message).
 * Returns `{ sync(), destroy() }`: `sync` brings it in line with `seen()`.
 */
export function webView(w, link, host, { seen, full = false }) {
  const url = linkHref(link?.url);
  const shown = { ...link, url };
  const note = el('p', { class: 'hd-web__note', attrs: { role: 'status' } });
  setText(note, tr('link.opening'));
  host.classList.add('hd-web');
  host.replaceChildren(note);
  let frame = null;
  let next = null;
  let frames;
  let asking = null;
  let loadTimer = null;
  let gone = false;
  let stale = false;

  function say(words, refused = false) {
    host.classList.toggle('is-refused', refused);
    if (refused && full) {
      note.replaceChildren(
        el('strong', { class: 'hd-web__title', text: tr('link.refused.title') }),
        el('span', { class: 'hd-web__why', text: tr('link.refused.why') }),
        el('span', { class: 'hd-web__address', text: shown.url, attrs: { dir: 'ltr' } }),
      );
    } else setText(note, words);
    if (!note.isConnected) host.prepend(note);
  }

  function unload() {
    clearTimeout(loadTimer);
    frame?.remove();
    next?.remove();
    frame = null;
    next = null;
    host.classList.remove('is-loaded');
    if (frames !== false) say(tr('link.opening'));
  }

  /** A frame loading; `over`: the one shown stays until this one is in. */
  function load(over = false) {
    const made = webFrame(shown);
    clearTimeout(loadTimer);
    made.addEventListener('load', () => {
      if (gone || (made !== frame && made !== next)) return;
      clearTimeout(loadTimer);
      made.classList.add('is-in');
      if (made === next) {
        // The page shown goes once the new one has faded in over it.
        const old = frame;
        setTimeout(() => old?.remove(), WEB_SWAP_MS);
        frame = made;
        next = null;
      }
      host.classList.add('is-loaded');
      note.remove();
    });
    loadTimer = setTimeout(() => {
      if (gone) return;
      // A refresh that never came in: the page shown stays, and is tried again later.
      if (made === next) {
        made.remove();
        next = null;
        return;
      }
      say(tr('web.failed'));
    }, WEB_LOAD_MS);
    if (over) next = made;
    else frame = made;
    host.append(made);
  }

  function sync() {
    if (gone || !url) return;
    const on = seen() && !isResting() && !globalThis.document?.hidden;
    if (!on) {
      if (frame || next) unload();
      return;
    }
    if (frames === undefined) {
      asking ??= framingOf(w, shown).then((answer) => {
        frames = answer;
        asking = null;
        if (frames === false) say(tr('link.refused.title'), true);
        sync();
      });
      return;
    }
    if (frames === false) return;
    if (!frame) load();
    else if (stale && !next) load(true);
    stale = false;
  }

  if (!url) say(tr('web.failed'));
  const every = (link?.refresh ?? 0) * 60_000;
  const refresher = every > 0 ? setInterval(() => {
    stale = true;
    sync();
  }, every) : null;
  const onVisible = () => sync();
  globalThis.document?.addEventListener('visibilitychange', onVisible);
  const stopRest = onRest(sync);
  const stopWake = onWake(sync);
  lazySheet(sheetUrl);
  sync();
  return {
    sync,
    destroy() {
      gone = true;
      clearInterval(refresher);
      clearTimeout(loadTimer);
      globalThis.document?.removeEventListener('visibilitychange', onVisible);
      stopRest();
      stopWake();
      frame?.remove();
      next?.remove();
      frame = null;
      next = null;
    },
  };
}

/**
 * A link shown as a tile (`made`, the card pages/window-tiles.js drew: its
 * `body`): the page runs while the card is on the glass. Painted with the
 * row, so `paint` only looks again once the row is laid out.
 */
export function webTile(made, w) {
  let queued = false;
  const view = webView(w, made.tile.web, made.body, { seen: () => made.node.isConnected && !made.node.hidden });
  return {
    paint() {
      if (queued) return;
      queued = true;
      // After the row put the page's cards on the glass (paintTiles places them last).
      const later = globalThis.requestAnimationFrame ?? ((fn) => setTimeout(fn, 16));
      later(() => {
        queued = false;
        view.sync();
      });
    },
    destroy: () => view.destroy(),
  };
}

/**
 * The board's links shown as a page of their own (#398): the sections
 * pages/window-tiles.js made for them (`section.web`), each a box over the
 * board's glance and tiles, under its rail or tabs, while it is the page shown.
 */
export function installWebPages(w, sections) {
  const { root, tilesNode } = w;
  const views = [];
  const boxes = sections.map((section, index) => {
    if (!section.web) return null;
    const box = el('div', {
      class: 'hd-win__web',
      attrs: { hidden: '', role: 'region', 'aria-label': section.name ?? '', ...NAME },
    });
    tilesNode.after(box);
    views.push(webView(w, section.web, box, { seen: () => w.section === index, full: true }));
    return box;
  });
  /* The board's big clock, its tiles and their dots stand aside while a web page
   * is shown; the band's pills and menu stay. Set on the nodes themselves: a
   * theme's layout (runtime/css/themes/window.css) says how each is drawn, and
   * a page shown is none of them. */
  const aside = () => [root.querySelector(':scope > .hd-win__top .hd-win__glance'), tilesNode, root.querySelector(':scope > .hd-win__pages')];
  const paint = () => {
    const on = Boolean(sections[w.section]?.web);
    root.classList.toggle('is-web-page', on);
    for (const node of aside()) if (node) node.style.display = on ? 'none' : '';
    boxes.forEach((box, index) => { if (box) box.hidden = index !== w.section; });
    for (const view of views) view.sync();
  };
  w.paintWeb = paint;
  paint();
  w.stopWeb = () => {
    for (const view of views) view.destroy();
    for (const box of boxes) box?.remove();
    for (const node of aside()) if (node) node.style.display = '';
    root.classList.remove('is-web-page');
    w.paintWeb = null;
  };
}
