/**
 * Games (#355): the words, the screen pass and the game socket, for the
 * shared screen (./screen.js) and the phone (./phone.js).
 *
 * The socket (`/api/games/ws`, backend api/games.py) says who it is in its
 * first frame, never in its address: a screen pass or a player token. It comes
 * back by itself after a drop, sooner when the page is shown again (a phone
 * that slept), with the same token, so the player is where they were. A close
 * that means the game is gone (4410) or the token is not one (4401) is final.
 */

import { registerCatalog, registerCatalogLoaders } from '../../core/i18n.js';
import { wsUrl } from '../../core/base.js';
import words from '../../i18n/en/games.json';

registerCatalog('en', words);
registerCatalogLoaders(import.meta.glob(['../../i18n/*/games.json', '!../../i18n/en/**'], { import: 'default' }));

/** Waits between tries after a drop: quick at first, then every ten seconds. */
export const RETRY_MS = [500, 1000, 2000, 5000, 10000];
/** Closes that end it: the game is over, or the token was refused. */
const FINAL = new Set([4401, 4403, 4404, 4410]);

/** Called as plain functions: a browser refuses its own timers as another object's methods. */
const TIMERS = { set: (fn, ms) => setTimeout(fn, ms), clear: (id) => clearTimeout(id) };

/**
 * @param {object} options `hello` (the first frame), `onMessage(msg)`,
 *   `onStatus('open' | 'lost' | 'ended')`, and for tests `WebSocketImpl`,
 *   `win` and `timers` ({ set, clear })
 */
export function gameSocket({ hello, onMessage, onStatus = () => {}, WebSocketImpl = globalThis.WebSocket, win = globalThis.window, timers = TIMERS }) {
  let socket = null;
  let tries = 0;
  let timer = null;
  let done = false;
  const queue = [];

  const open = () => {
    if (done || socket) return;
    timers.clear(timer);
    timer = null;
    const ws = new WebSocketImpl(wsUrl('/api/games/ws', win));
    socket = ws;
    ws.onopen = () => {
      tries = 0;
      ws.send(JSON.stringify({ type: 'hello', ...hello }));
      while (queue.length) ws.send(queue.shift());
      onStatus('open');
    };
    ws.onmessage = (event) => {
      let msg = null;
      try { msg = JSON.parse(event.data); } catch { return; }
      if (msg?.type === 'ended') {
        done = true;
        onStatus('ended');
      }
      onMessage(msg);
    };
    ws.onclose = (event) => {
      if (socket === ws) socket = null;
      if (done) return;
      if (FINAL.has(event?.code)) {
        done = true;
        onStatus('ended');
        return;
      }
      onStatus('lost');
      const wait = RETRY_MS[Math.min(tries, RETRY_MS.length - 1)];
      tries += 1;
      timer = timers.set(open, wait);
    };
  };

  // A phone shown again (it slept, or its browser was in the background): at once.
  const shown = () => { if (win?.document?.visibilityState !== 'hidden' && !socket && !done) open(); };
  win?.document?.addEventListener?.('visibilitychange', shown);
  open();

  return {
    send(msg) {
      const text = JSON.stringify(msg);
      if (socket && socket.readyState === 1) socket.send(text);
      else if (!done) queue.splice(0, queue.length, text); // only the last one waits
    },
    close() {
      done = true;
      timers.clear(timer);
      win?.document?.removeEventListener?.('visibilitychange', shown);
      try { socket?.close(); } catch { /* already gone */ }
      socket = null;
    },
    get open() { return Boolean(socket && socket.readyState === 1); },
  };
}

/** The address a phone opens to join: this server, the game's secret. */
export function joinUrl(origin, secret) {
  return `${String(origin).replace(/\/+$/, '')}/play?j=${encodeURIComponent(secret)}`;
}

/** What a person types the code into: the server's address without its scheme. */
export function shortAddress(origin) {
  return `${String(origin).replace(/^https?:\/\//, '').replace(/\/+$/, '')}/play`;
}
