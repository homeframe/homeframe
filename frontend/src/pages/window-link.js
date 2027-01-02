/**
 * A custom link, opened (#339, core/custom-links.js): the page full screen in
 * a frame, on the panel's one depth surface (detail/screen.js), so it has the
 * Back pill and the corner close every detail screen has, Escape and a
 * tablet's Back close it, and an alert or a camera popup still comes in front.
 * Its own chunk with its own styles: only a press on a link fetches it.
 *
 * A page can refuse to be shown inside another site's page
 * (X-Frame-Options, CSP frame-ancestors). The browser then draws an error in
 * the frame that this page cannot read, so the server reads the page's
 * headers first (backend api/custom_links.py, core/framing.py) and a refused
 * page gets a plain message with its address instead. A page an open tile
 * opens is also gated by the server's address list: when it is not allowed,
 * the viewer does not open and the board gets a short note. When an allowed
 * tile page does not answer, the viewer says it did not load. A menu link
 * whose framing cannot be told keeps the accepted behavior and shows the frame.
 *
 * The frame's sandbox (LINK_SANDBOX) lets a Home Assistant app work as it
 * does in a browser tab: its scripts, its own origin (its sign-in, its
 * storage, an add-on's ingress cookie), its forms and its confirm dialogs.
 * It may not navigate the screen away (no allow-top-navigation), open
 * windows a wall could never close (no allow-popups), start downloads, lock
 * the pointer or take the screen's camera or microphone (no `allow`). No
 * referrer is sent, and nothing of Homeframe's (no token, no session) is
 * ever put in the address: the page signs in the way it does anywhere.
 *
 * A link is something used with the hands (a score, a checklist), and the
 * screen cannot see taps inside another site's page: it asks to stay awake
 * (`data-hd-awake`, core/activity.js) as a recipe being cooked from does, so
 * the quiet spell and rest leave it open for a while after the last touch.
 */

import { el, setText } from '../core/dom.js';
import { isolate } from '../core/format.js';
import { t } from '../core/i18n.js';
import { lazySheet } from '../core/lazy.js';
import { ondemandWords } from '../core/ondemand-words.js';
import { linkHref } from '../core/custom-links.js';
import { openDetail } from '../detail/screen.js';
import sheetUrl from './window-link.css?url';

/** What the frame may do: what a Home Assistant app needs, nothing more (above). */
export const LINK_SANDBOX = 'allow-scripts allow-same-origin allow-forms allow-modals allow-storage-access-by-user-activation';
/** How long the screen waits for the server's answer before it shows the frame anyway. */
export const FRAMING_WAIT_MS = 5000;

/** The server's answer: whether the page is allowed (`allowed`, tile pages only)
 * and whether it permits framing (true, false or null), null when it does not
 * come in time. */
async function framingOf(api, boardId, link, fromTile = false) {
  if (!api?.linkFraming || !boardId) return { allowed: true, frames: null };
  let timer = null;
  try {
    const origin = globalThis.location?.origin ?? null;
    // A board link is named by its id (with `tile` when an open tile opened it);
    // an open tile's own page has none and is named by its canonical address.
    const asked = link.id
      ? fromTile
        ? api.linkFraming(boardId, link.id, origin, undefined, true)
        : api.linkFraming(boardId, link.id, origin)
      : api.linkFraming(boardId, null, origin, link.url);
    const answer = await Promise.race([
      asked,
      new Promise((resolve) => { timer = setTimeout(() => resolve(null), FRAMING_WAIT_MS); }),
    ]);
    return {
      allowed: answer?.allowed !== false,
      frames: typeof answer?.frames === 'boolean' ? answer.frames : null,
    };
  } catch (error) {
    // An explicit 404 means the feature is off or the page is not on the board:
    // do not show the frame unchecked.
    return { allowed: true, frames: error?.status === 404 ? false : null };
  } finally {
    clearTimeout(timer);
  }
}

/** The page in its frame. */
export function linkFrame(link) {
  return el('iframe', {
    class: 'hd-link__frame',
    attrs: {
      src: link.url,
      title: t('link.frame', { name: link.label }),
      sandbox: LINK_SANDBOX,
      referrerpolicy: 'no-referrer',
      // In the Tab order between Back and Close: a keyboard or a remote reaches the page.
      tabindex: '0',
    },
  });
}

/** A page that refuses to be shown here: why, and its address to open elsewhere. */
export function linkRefused(link) {
  return el('div', {
    class: 'hd-link__refused',
    attrs: { role: 'status' },
    children: [
      el('h3', { class: 'hd-link__title', text: t('link.refused.title') }),
      el('p', { class: 'hd-link__why', text: t('link.refused.why') }),
      el('p', { class: 'hd-link__label', text: t('link.address') }),
      el('p', { class: 'hd-link__address', text: link.url, attrs: { dir: 'ltr' } }),
      // The product's name isolated: on an Arabic page it is a left-to-right name in a right-to-left sentence.
      el('p', { class: 'hd-link__help', text: t('link.refused.help', { app: isolate(t('link.haName')) }) }),
    ],
  });
}

/** An allowed page that did not answer: plain words, its address, and Back in the header. */
export function linkFailed(link) {
  return el('div', {
    class: 'hd-link__failed',
    attrs: { role: 'status' },
    children: [
      el('h3', { class: 'hd-link__title', text: t('link.failed.title') }),
      el('p', { class: 'hd-link__why', text: t('link.failed.why') }),
      el('p', { class: 'hd-link__label', text: t('link.address') }),
      el('p', { class: 'hd-link__address', text: link.url, attrs: { dir: 'ltr' } }),
    ],
  });
}

/**
 * Open `link` ({ id, label, url } from core/custom-links.js linksOf) over
 * the board `w` draws. Resolves to the screen once its body is in. An open
 * tile's page (`{ label, url }` with no link id, or `fromTile`) is checked
 * against the address list before any viewer opens; `title` names the tile
 * when a tile opens a board link. `null` means it did not open.
 */
export async function openLink(w, link, { origin = null, fromTile = false, title = null } = {}) {
  const url = linkHref(link?.url);
  if (!url) return null;
  const shown = { ...link, url, ...(title ? { label: title } : {}) };
  // An open tile's own page has no board link id; a menu link always has one.
  const tilePage = fromTile || !link.id;
  await Promise.all([lazySheet(sheetUrl), ondemandWords()]);
  if (tilePage) {
    const { allowed, frames } = await framingOf(w?.live?.api, w?.live?.dashboard?.id, shown, true);
    if (!allowed) {
      w?.showNote?.(t('link.notAllowed'), 'info');
      return null;
    }
    const body = el('div', {
      class: 'hd-link',
      attrs: { 'data-hd-awake': '' },
      children: [
        frames === false ? linkRefused(shown) : frames === null ? linkFailed(shown) : linkFrame(shown),
      ],
    });
    const screen = openDetail({ title: shown.label, body, origin });
    screen.root.classList.add('hd-detail--link');
    return screen;
  }
  const wait = el('p', { class: 'hd-link__wait', attrs: { role: 'status' } });
  setText(wait, t('link.opening'));
  const body = el('div', { class: 'hd-link', attrs: { 'data-hd-awake': '' }, children: [wait] });
  let closed = false;
  const screen = openDetail({ title: shown.label, body, origin, onClose: () => { closed = true; } });
  screen.root.classList.add('hd-detail--link');
  const { frames } = await framingOf(w?.live?.api, w?.live?.dashboard?.id, shown, false);
  // Closed while the server was asked: nothing more to draw.
  if (closed) return screen;
  body.replaceChildren(frames === false ? linkRefused(shown) : linkFrame(shown));
  return screen;
}
