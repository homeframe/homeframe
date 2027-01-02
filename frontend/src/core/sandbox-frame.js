/**
 * The page's side of a sandboxed frame (backend/homeframe/tiles/frame.py): the
 * frame itself, the one window it is heard from, and the port it talks down.
 * A custom tile's card (pages/window-custom.js) and a game somebody else wrote
 * (pages/games/packaged.js) both stand on this; what is said down the port is
 * the bridge's (core/custom-tiles.js `createBridge`).
 *
 * The frame is the boundary: `sandbox="allow-scripts"` and nothing more, so its
 * document has an opaque origin, and the document it loads carries a policy
 * with no network at all.
 */

import { BUDGET, messageFrom } from './custom-tiles.js';
import { withBase } from './base.js';
import { el } from './dom.js';

/**
 * @param {object} o
 * @param {string} o.src  the server path of the frame's document
 * @param {string} [o.title]  the frame's name, for a screen reader
 * @param {string} [o.className]
 * @param {(port: MessagePort) => { receive: Function, stop: Function, close: Function }} o.connect
 *   makes the bridge, once the frame has booted (again when it loaded again)
 * @param {(reason: string) => void} o.onStop  the frame broke a rule before there was a bridge to say so
 */
export function sandboxFrame({ src, title = '', className = '', connect, onStop }) {
  let channel = null;
  let bridge = null;
  let bootTimer = null;
  let closed = false;

  const frame = el('iframe', {
    class: className,
    attrs: {
      // Scripts and nothing else: no same-origin, forms, popups or top navigation.
      sandbox: 'allow-scripts',
      referrerpolicy: 'no-referrer',
      title,
      src: withBase(src),
    },
  });

  const stop = (reason) => {
    if (bridge) bridge.stop(reason);
    else onStop(reason);
  };

  function letGo() {
    bridge?.close();
    try {
      channel?.port1.close();
    } catch { /* already closed */ }
  }

  function onMessage(event) {
    // Only this frame is listened to, and only its relay's two words.
    const from = messageFrom(event.source, frame.contentWindow);
    if (from === 'inside') {
      // The code inside (or a frame it made) posting to this page's window: it
      // talks down its port and nowhere else. Stopped at the first, so it
      // cannot fill this thread with messages its budget never counts.
      stop('protocol');
      return;
    }
    if (from !== 'relay') return;
    const data = event.data;
    if (!data || typeof data !== 'object' || data.hf !== 'frame' || data.v !== 1) return;
    if (data.type === 'violation') stop('navigation');
    else if (data.type === 'boot') {
      // Again when the frame loaded again (it was taken out and put back,
      // which reloads a frame): the old port is let go, without a verdict.
      letGo();
      channel = new MessageChannel();
      bridge = connect(channel.port1);
      clearTimeout(bootTimer);
      channel.port1.onmessage = (message) => bridge?.receive(message.data);
      frame.contentWindow.postMessage({ hf: 'board', v: 1, type: 'port' }, '*', [channel.port2]);
    }
  }

  globalThis.addEventListener('message', onMessage);
  // The relay must say it booted within the load budget of the frame being on
  // the glass (a frame loads only once it is); then the bridge's own clock runs.
  let wasOn = false;
  const arm = () => {
    bootTimer = setTimeout(() => {
      if (channel) return;
      if (frame.isConnected && wasOn) onStop('load');
      else {
        wasOn = frame.isConnected;
        arm();
      }
    }, BUDGET.loadMs);
  };
  arm();

  return {
    frame,
    get bridge() {
      return bridge;
    },
    /** Gone, without a verdict: the frame, its port and everything it was heard by. */
    close() {
      if (closed) return;
      closed = true;
      clearTimeout(bootTimer);
      globalThis.removeEventListener('message', onMessage);
      letGo();
      frame.remove();
      bridge = null;
      channel = null;
    },
  };
}
