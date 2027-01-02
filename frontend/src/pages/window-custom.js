/**
 * A custom tile on the window (#42, docs/CUSTOM-TILES.md): the card, the
 * sandboxed frame inside it, and the plain card that takes its place where
 * the tile does not run or was stopped.
 *
 * The frame is the boundary: `sandbox="allow-scripts"` and nothing more, so
 * the tile's document has an opaque origin (no cookies, no storage, no way
 * into this page), and the document it loads carries a policy with no network
 * at all (backend/homeframe/tiles/frame.py). Nothing the tile wrote is ever
 * put into this page: the board draws the card and its label, the tile draws
 * inside its own frame, and the two talk through core/custom-tiles.js, which
 * checks every message.
 */

import { canSandbox, crashGuard, createBridge, tilesOffHere } from '../core/custom-tiles.js';
import { el, NAME } from '../core/dom.js';
import { t as tr } from '../core/i18n.js';
import { sandboxFrame } from '../core/sandbox-frame.js';
import { postJson } from '../runtime/api.js';
import { glyph } from './window-common.js';

const SIZED = new Set(['s', 'l']);
/** One report per tile and reason for each page load: a screen says it once. */
const reported = new Set();

function storageOf() {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}

/** The board's colors, for the tile to draw in: read off the card, never chosen by the tile. */
function themeOf(node, label) {
  try {
    const style = getComputedStyle(node);
    return {
      text: style.color,
      muted: getComputedStyle(label).color,
      accent: style.getPropertyValue('--hd-win-warm').trim() || style.color,
    };
  } catch {
    return {};
  }
}

/**
 * One custom tile, shaped like the row's other tiles (pages/window-tiles.js)
 * so the arrangement's order, size and rules apply to it as to any tile.
 *
 * @param {object} tile  `{ kind: 'custom', custom, label, placement, size? }`
 * @param {object} w     the face's shared state (pages/window.js)
 */
export function customTile(tile, w) {
  const placement = tile.placement ?? {};
  const label = el('div', {
    class: 'hd-win__tile-label',
    children: [glyph('tune'), el('span', { text: tile.label ?? '', attrs: { ...NAME } })],
  });
  const body = el('div', { class: 'hd-win__custom-body' });
  const node = el('div', {
    class: ['hd-win__tile', 'hd-win__tile--custom', SIZED.has(tile.size) ? `hd-win__tile--size-${tile.size}` : null],
    attrs: { 'data-custom-tile': String(tile.custom ?? '') },
    children: [label, body],
  });
  const guard = crashGuard({ tile: placement.tile, hash: placement.hash }, storageOf());
  let box = null; // the sandboxed frame (core/sandbox-frame.js)

  function report(reason) {
    const key = `${placement.tile}:${placement.hash}:${reason}`;
    if (reported.has(key)) return;
    reported.add(key);
    postJson('/api/custom-tiles/report', {
      tile: placement.tile, hash: placement.hash, board: w.live?.dashboard?.id ?? 'unknown', reason,
    }).catch(() => { /* the card already says so; the admin hears next time */ });
  }

  /** The plain card: the board's own words, never the tile's. */
  function fallback(words) {
    guard.left();
    globalThis.removeEventListener?.('pagehide', onLeave);
    box?.close();
    box = null;
    node.classList.add('is-fallback');
    body.replaceChildren(el('span', { class: 'hd-win__custom-note', text: words }));
  }

  function stopped(reason) {
    // A tile that stopped answering may do it again: off this screen for a while.
    if (reason === 'unresponsive' || reason === 'load') guard.keepOff();
    guard.proven();
    report(reason);
    fallback(tr('window.custom.stopped'));
  }

  function onLeave() {
    // The page is leaving by itself: not a freeze, not a crash (core/custom-tiles.js `crashGuard`).
    guard.proven();
    guard.left();
  }

  function connect(port) {
    const bridge = createBridge({
      placement,
      port,
      callService: (...args) => w.tileCall(...args),
      onStop: stopped,
      onProven: () => guard.proven(),
      attached: () => node.isConnected && !document.hidden,
      context: () => ({
        size: tile.size ?? 'm',
        locale: document.documentElement.lang || 'en',
        theme: themeOf(node, label),
      }),
    });
    bridge.states(w.live?.states ?? {});
    return bridge;
  }

  function start() {
    if (!placement.runs) {
      fallback(tr(placement.why === 'missing' ? 'window.custom.missing'
        : placement.why === 'revoked' ? 'window.custom.revoked' : 'window.custom.notHere'));
      return;
    }
    if (!canSandbox() || document.documentElement.dataset.tier === 'low') {
      fallback(tr('window.custom.notHere'));
      return;
    }
    // Not in WebKit nor Android's WebView (core/custom-tiles.js `tilesOffHere`): no frame,
    // so nothing of the tile is fetched.
    if (tilesOffHere()) {
      fallback(tr('window.custom.notInBrowser'));
      return;
    }
    const verdict = guard.verdict();
    if (verdict) {
      if (verdict === 'crash') report('crash');
      fallback(tr('window.custom.stopped'));
      return;
    }
    guard.loading();
    guard.running();
    globalThis.addEventListener('pagehide', onLeave);
    box = sandboxFrame({
      src: `/api/custom-tiles/frame/${encodeURIComponent(placement.tile)}/${encodeURIComponent(placement.hash)}`,
      title: tile.label ?? '',
      className: 'hd-win__custom-frame',
      connect,
      onStop: stopped,
    });
    body.replaceChildren(box.frame);
  }

  start();
  return {
    tile,
    node,
    label,
    custom: {
      paint: (states) => box?.bridge?.states(states),
      destroy() {
        // Leaving with the board is not a failure: no report, no keeping off.
        guard.proven();
        globalThis.removeEventListener?.('pagehide', onLeave);
        box?.close();
        box = null;
      },
    },
  };
}
