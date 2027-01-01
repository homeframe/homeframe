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
 * page gets a plain message with its address instead. When the server cannot
 * tell, the frame is shown.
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
import { linkHref } from '../core/custom-links.js';
import { openDetail } from '../detail/screen.js';
import sheetUrl from './window-link.css?url';

/** What the frame may do: what a Home Assistant app needs, nothing more (above). */
export const LINK_SANDBOX = 'allow-scripts allow-same-origin allow-forms allow-modals allow-storage-access-by-user-activation';
/** How long the screen waits for the server's answer before it shows the frame anyway. */
export const FRAMING_WAIT_MS = 5000;

/** The server's answer (true, false or null), null when it does not come in time. */
async function framingOf(api, boardId, link) {
  if (!api?.linkFraming || !boardId) return null;
  let timer = null;
  try {
    const origin = globalThis.location?.origin ?? null;
    // A board link is named by its id; an open tile's page has none and is named
    // by the address the server stored, unchanged.
    const asked = link.id
      ? api.linkFraming(boardId, link.id, origin)
      : api.linkFraming(boardId, null, origin, link.framingUrl ?? link.url);
    const answer = await Promise.race([
      asked,
      new Promise((resolve) => { timer = setTimeout(() => resolve(null), FRAMING_WAIT_MS); }),
    ]);
    return typeof answer?.frames === 'boolean' ? answer.frames : null;
  } catch {
    return null;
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

/**
 * Open `link` ({ id, label, url } from core/custom-links.js linksOf) over
 * the board `w` draws. Resolves to the screen once its body is in.
 */
export async function openLink(w, link, { origin = null } = {}) {
  const url = linkHref(link?.url);
  if (!url) return null;
  // The frame opens the canonical address; the framing check asks about the
  // address as the board stored it, so the server compares like with like.
  const shown = { ...link, url, framingUrl: link.url ?? url };
  await lazySheet(sheetUrl);
  const wait = el('p', { class: 'hd-link__wait', attrs: { role: 'status' } });
  setText(wait, t('link.opening'));
  const body = el('div', { class: 'hd-link', attrs: { 'data-hd-awake': '' }, children: [wait] });
  let closed = false;
  const screen = openDetail({ title: shown.label, body, origin, onClose: () => { closed = true; } });
  screen.root.classList.add('hd-detail--link');
  const frames = await framingOf(w?.live?.api, w?.live?.dashboard?.id, shown);
  // Closed while the server was asked: nothing more to draw.
  if (closed) return screen;
  body.replaceChildren(frames === false ? linkRefused(shown) : linkFrame(shown));
  return screen;
}
