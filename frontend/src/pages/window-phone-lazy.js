/**
 * The phone face, loaded on demand (#321).
 *
 * A wall never draws it, so its code (./window-phone.js and the mini player,
 * ./window-phone-player.js) is a chunk of its own, out of the start-up bundle
 * (NFR-2, core/lazy.js). What stays here is the one question every window asks
 * at mount, "is this a phone?", and the install that waits for the chunk when
 * the answer is yes and the chunk is not in yet.
 *
 * On a phone the face is mounted at boot, so the chunk is fetched then (and
 * kept: a remount is the synchronous install it always was), its stylesheet
 * with it. Until it lands
 * the window is a phone in every other way (`w.phone`: no clock, no wall tiles,
 * no day refreshes) and draws nothing: its root is hidden and `aria-busy`,
 * then the face is built and painted with the latest states.
 */

import { lazyPart } from '../core/lazy.js';

export const phonePart = lazyPart('phone face', () => import('./window-phone.js')
  // Its stylesheet with it (window-phone.css): in before the face is built.
  .then(async (module) => { await module.styles(); return module; }));

/** Is this window on a phone: the board's `phone` key, else the device class the canvas carries. */
export function isPhoneFace(config = {}, doc = globalThis.document) {
  if (config.phone === false) return false;
  if (config.face === 'phone') return true;
  if (config.face === 'bedside') return false;
  return doc?.querySelector?.('.hd-canvas')?.dataset?.held === 'phone';
}

const noop = () => {};
/** A phone whose face failed to load asks for it again this soon. */
const RETRY_MS = 5000;

/** The phone part of a window face: `w` is the face's shared state (pages/window.js). */
export function installPhone(w, doc = globalThis.document) {
  w.phone = isPhoneFace(w.config, doc);
  if (!w.phone) {
    Object.assign(w, { paintPhone: noop, releasePhone: noop });
    return;
  }
  if (phonePart.loaded) {
    phonePart.loaded.installPhone(w, doc);
    return;
  }
  // A boot: the face waits for its code, out of sight, then draws.
  const { root } = w;
  let gone = false;
  root.style.visibility = 'hidden';
  root.setAttribute('aria-busy', 'true');
  Object.assign(w, { paintPhone: noop, releasePhone: () => { gone = true; } });
  const draw = () => phonePart.load().then((module) => {
    if (gone) return;
    module.installPhone(w, doc);
    root.style.removeProperty('visibility');
    root.removeAttribute('aria-busy');
    w.paintQuiet?.(w.live.states);
    w.paintPhone(w.live.states);
  }, (error) => {
    // A failed fetch is forgotten (core/lazy.js): ask again in a moment.
    console.error('homeframe: the phone face could not be loaded', error);
    if (!gone) setTimeout(draw, RETRY_MS);
  });
  draw();
}
