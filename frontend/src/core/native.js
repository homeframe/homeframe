/**
 * The bridge to the Homeframe app around this page (docs/APP-MODE.md, "The
 * bridge"): what only an app can do, asked for by a web page that also works
 * without it.
 *
 * Only someone's own app has the bridge (`window.HomeframeApp`, put in the
 * server's own pages by the iPhone app's `AppBridge` and the Android app's
 * `Personal.kt`). A room's screen, a browser and an older app without a
 * capability get `false` or `null` from every call here, and the page does
 * what a web page does instead: no buzz, the browser's own photo picker, the
 * PIN typed in.
 *
 * Version 2 of the bridge: messages are JSON strings,
 * `{"v": 2, "id": 7, "cmd": "haptic", "args": {"style": "light"}}`; the app
 * answers `{"id": 7, "ok": true, "result": ...}`, through the object's
 * `onmessage` (Android's web message listener) or `window.__homeframeNative`
 * (the iPhone app, by evaluating JavaScript). Version 1 knew one plain
 * message, `openSettings` (core/app-bridge.js), and still works.
 *
 * What the app can do it says itself: the iPhone app's object carries
 * `version` and `capabilities`; the Android app's answers a `hello`.
 *
 *   haptic      {style: light|medium|success|warning|error}      a buzz on a press
 *   share       {title, text, url}                               the system's share sheet
 *   photo       {}            -> {name, type, data}              the photo picker (data: base64)
 *   biometric   {action: unlock|store|forget, key, secret?, reason}
 *               unlock -> {secret}: a secret this app kept behind Face ID or a fingerprint
 *   quickButton {state: hidden|shown}                            the app's own floating + over the board
 *   quickAdd    {}                                               the app's quick add sheet
 *   sendPhoto   {}                                               the app's Send a photo sheet
 *
 * Biometrics never stand in for a PIN (docs/PERMISSIONS.md): the app keeps
 * the PIN the person typed, behind their face or finger, and gives it back
 * to be sent as typed. The server checks it as it checks every PIN.
 */

export const BRIDGE_VERSION = 2;
/** How long a call waits for the app before it is said not to have answered. */
const ANSWER_MS = 60_000;
/** How long the Android app's hello may take before the page goes on without it. */
const HELLO_MS = 800;

let state = null;

function appObject(host) {
  try {
    const app = host?.HomeframeApp;
    return app && typeof app === 'object' && typeof app.postMessage === 'function' ? app : null;
  } catch {
    return null;
  }
}

function setup(host) {
  if (state && state.host === host) return state;
  const app = appObject(host);
  state = { host, app, seq: 0, waiting: new Map(), caps: null, hello: null, mode: null };
  if (!app) return state;
  const take = (raw) => {
    let reply = raw;
    if (typeof raw === 'string') {
      try {
        reply = JSON.parse(raw);
      } catch {
        return;
      }
    }
    const wait = state.waiting.get(reply?.id);
    if (!wait) return;
    state.waiting.delete(reply.id);
    clearTimeout(wait.timer);
    wait.resolve(reply.ok ? { ok: true, result: reply.result ?? null } : { ok: false, error: reply.error ?? 'refused' });
  };
  // The iPhone app answers through a function; the Android app through the object.
  try {
    host.__homeframeNative = take;
  } catch { /* a frozen window: answers through the object only */ }
  try {
    app.onmessage = (event) => take(event?.data);
  } catch { /* an object that takes no handler (the iPhone app's) */ }
  if (Array.isArray(app.capabilities)) {
    state.caps = new Set(app.capabilities.map(String));
    state.mode = typeof app.mode === 'string' ? app.mode : null;
  }
  return state;
}

function send(s, cmd, args, ms = ANSWER_MS) {
  return new Promise((resolve) => {
    if (!s.app) {
      resolve({ ok: false, error: 'no app' });
      return;
    }
    s.seq += 1;
    const id = s.seq;
    const timer = setTimeout(() => {
      s.waiting.delete(id);
      resolve({ ok: false, error: 'no answer' });
    }, ms);
    s.waiting.set(id, { resolve, timer });
    try {
      s.app.postMessage(JSON.stringify({ v: BRIDGE_VERSION, id, cmd, args: args ?? {} }));
    } catch {
      clearTimeout(timer);
      s.waiting.delete(id);
      resolve({ ok: false, error: 'refused' });
    }
  });
}

/**
 * What the app around this page can do: a Set of capability names, empty
 * with no app (a browser, a room's screen) or an app from before version 2.
 */
export async function capabilities(host = globalThis) {
  const s = setup(host);
  if (!s.app) return new Set();
  if (s.caps) return s.caps;
  s.hello ??= send(s, 'hello', {}, HELLO_MS).then((reply) => {
    const said = reply.ok && Array.isArray(reply.result?.capabilities) ? reply.result.capabilities : [];
    s.caps = new Set(said.map(String));
    s.mode = reply.ok ? reply.result?.mode ?? null : null;
    return s.caps;
  });
  return s.hello;
}

/** The capabilities already known, without asking (empty until `capabilities()` answered). */
export function knownCapabilities(host = globalThis) {
  return setup(host).caps ?? new Set();
}

/** Ask the app for one thing; `{ok: false}` where it cannot. */
export async function ask(cmd, args = {}, host = globalThis) {
  const caps = await capabilities(host);
  if (!caps.has(cmd)) return { ok: false, error: 'unsupported' };
  return send(setup(host), cmd, args);
}

/** A buzz under the finger, where the app can; nothing anywhere else. Never awaited. */
export function haptic(style = 'light', host = globalThis) {
  const s = setup(host);
  if (!s.app || !(s.caps?.has('haptic'))) return;
  send(s, 'haptic', { style }, 2000);
}

/** The system's share sheet; false where there is none (the caller copies instead). */
export async function share({ title = '', text = '', url = '' } = {}, host = globalThis) {
  const answer = await ask('share', { title, text, url }, host);
  if (answer.ok) return true;
  const nav = host?.navigator;
  if (typeof nav?.share === 'function') {
    try {
      await nav.share({ title, text, url });
      return true;
    } catch {
      return false;
    }
  }
  return false;
}

/** A photo from the phone's own picker, as a File; null where the page's own input should be used. */
export async function pickPhoto(host = globalThis) {
  const answer = await ask('photo', {}, host);
  if (!answer.ok || typeof answer.result?.data !== 'string') return null;
  try {
    const bytes = Uint8Array.from(host.atob(answer.result.data), (c) => c.charCodeAt(0));
    return new host.File([bytes], answer.result.name || 'photo.jpg', { type: answer.result.type || 'image/jpeg' });
  } catch {
    return null;
  }
}

/** The house PIN kept behind the person's face or finger: whether there is a way to ask for it. */
export async function canUnlockPin(host = globalThis) {
  return (await capabilities(host)).has('biometric');
}

/** The kept PIN, after Face ID or a fingerprint said it is them; null otherwise. */
export async function unlockPin(reason, host = globalThis) {
  const answer = await ask('biometric', { action: 'unlock', key: 'house-pin', reason }, host);
  return answer.ok && typeof answer.result?.secret === 'string' ? answer.result.secret : null;
}

/** Keep the PIN they just typed (and the server accepted) behind their face or finger. */
export async function keepPin(pin, reason, host = globalThis) {
  return (await ask('biometric', { action: 'store', key: 'house-pin', secret: String(pin), reason }, host)).ok;
}

/**
 * The app's own + (quick add), floating in the board's bottom corner: hidden
 * while the page offers quick add itself (app mode, whose tab bar is in that
 * corner, #411). False where the app cannot hide it: an older app keeps its +
 * and the page leaves the corner to it (`appCorner`).
 */
export async function setQuickButton(shown, host = globalThis) {
  return (await ask('quickButton', { state: shown ? 'shown' : 'hidden' }, host)).ok;
}

/** The app's quick add sheet; false where the app has none to open. */
export async function openQuickAdd(host = globalThis) {
  return (await ask('quickAdd', {}, host)).ok;
}

/** The app's Send a photo sheet (the camera, the photo picker); false where the app has none. */
export async function openSendPhoto(host = globalThis) {
  return (await ask('sendPhoto', {}, host)).ok;
}

/**
 * Who holds the board's bottom corner (#411), once the app has said what it
 * can do: 'page' where the app hides its + and opens quick add when asked (the
 * page offers its own), 'app' where an app's + is there and stays (an older
 * app: the page keeps out of its way), 'none' with no app around (a browser).
 * `bridged` says whether any app object is there, a version 1 one included.
 */
export function cornerOwner(caps, bridged) {
  if (!bridged) return 'none';
  return caps.has('quickButton') && caps.has('quickAdd') ? 'page' : 'app';
}

/** Tests: forget the bridge. */
export function _resetNative() {
  state = null;
}
