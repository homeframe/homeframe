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
 *   biometric   {action: status} -> {kept, label}                 whether the app keeps this person's PIN
 *               {action: unlock, reason} -> {secret}              that PIN, after Face ID or Touch ID
 *               {action: offer, secret, mark}                     a PIN just typed and right: the app asks to keep it
 *               {action: forget}
 *   quickButton {state: hidden|shown}                            the app's own floating + over the board
 *   timers      {}                                               a timer of the house started, changed or went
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
  state = { host, app, seq: 0, waiting: new Map(), caps: null, hello: null, helloId: null, mode: null };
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
    if (!wait) {
      // A busy phone's hello, past its wait: what it can do is still true.
      if (reply?.ok && reply.id === state.helloId && Array.isArray(reply.result?.capabilities)) learn(state, reply.result);
      return;
    }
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
  if (!s.hello) {
    s.helloId = s.seq + 1;
    s.hello = send(s, 'hello', {}, HELLO_MS).then((reply) => learn(s, reply.ok ? reply.result : null));
  }
  return s.hello;
}

/** What `hello` answered, kept; nothing answered is an app from before version 2. */
function learn(s, said) {
  s.caps = new Set((Array.isArray(said?.capabilities) ? said.capabilities : []).map(String));
  s.mode = said?.mode ?? null;
  return s.caps;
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

/* A person's own PIN behind their Face ID or Touch ID (#400). The app asks for
 * the face or finger and hands over the PIN they once typed; the server checks
 * that PIN as it checks a typed one, so nothing here ever says "it was fine".
 * The app keeps it only after asking them, and only the PIN the server said is
 * their own (`own_pin`, a mark of it: gone or changed, the app lets go of it). */

/** The PIN the app handed over and not yet answered by the server. */
let unlocked = null;

/** `{label}` ("Use Face ID", in the phone's language) when the app keeps this person's PIN, else null. */
export async function keptPin(host = globalThis) {
  const answer = await ask('biometric', { action: 'status' }, host);
  return answer.ok && answer.result?.kept === true ? { label: String(answer.result.label ?? '') } : null;
}

/** The kept PIN, after the phone said it is them; null otherwise (canceled, or the PIN is gone). */
export async function unlockPin(reason, host = globalThis) {
  const answer = await ask('biometric', { action: 'unlock', reason: String(reason ?? '').slice(0, 200) }, host);
  unlocked = answer.ok && typeof answer.result?.secret === 'string' ? answer.result.secret : null;
  return unlocked;
}

/**
 * What the server made of a PIN: `ownPin` its mark when it was right and this
 * person's own, `code` the refusal. A typed one that is theirs is offered a
 * place in the app (the app asks them, once); a kept one that was wrong is let go.
 */
export async function pinAnswered(pin, { ownPin = null, code = null } = {}, host = globalThis) {
  const wasKept = unlocked !== null && pin === unlocked;
  unlocked = null;
  if (wasKept && code === 'pin_wrong') await ask('biometric', { action: 'forget' }, host);
  else if (!wasKept && ownPin) await ask('biometric', { action: 'offer', secret: String(pin), mark: String(ownPin) }, host);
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

/**
 * A timer of the house started, changed or went (#400): the app reads them again
 * with its own key and sets the phone's countdowns by them. Never awaited.
 */
export function timersChanged(host = globalThis) {
  ask('timers', {}, host).catch(() => {});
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

/**
 * Home or away as the app around the page knows it (#400): only an app whose
 * person turned it on says so, as `window.__homeframeWhere` and a
 * `homeframe:where` event at each page and each change. Null: it says nothing.
 */
export function appWhere(host = globalThis) {
  const said = host?.__homeframeWhere;
  return said === 'home' || said === 'away' ? said : null;
}

/** Hear it change; returns the way to stop. */
export function onAppWhere(listener, host = globalThis) {
  const hear = () => { const where = appWhere(host); if (where) listener(where); };
  host?.addEventListener?.('homeframe:where', hear);
  return () => host?.removeEventListener?.('homeframe:where', hear);
}
