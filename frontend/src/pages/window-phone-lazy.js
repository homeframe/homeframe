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
 * with it; a phone's page asks for it earlier still, beside the bundle and
 * before the board is drawn (`primePhone`, #327). Until it lands
 * the window is a phone in every other way (`w.phone`: no clock, no wall tiles,
 * no day refreshes) and draws nothing: its root is hidden and `aria-busy`,
 * then the face is built and painted with the latest states.
 */

import { lazyPart, lazySheet } from '../core/lazy.js';
import phoneSheet from './window-phone.css?url';
import appSheet from './window-app.css?url';

/** The face's stylesheet (window-phone.css), linked once. */
export const phoneStyles = () => lazySheet(phoneSheet);

/* Its stylesheet with it, in before the face is built, and asked for beside
 * the code rather than after it: a phone's first boot waits for both, hidden,
 * and one round trip after the other made that wait longer (#327). */
export const phonePart = lazyPart('phone face', () => Promise.all([import('./window-phone.js'), phoneStyles()])
  .then(([module]) => module));

/** App mode's stylesheet (window-app.css), linked once, after the phone page's it restyles. */
export const appStyles = () => phoneStyles().then(() => lazySheet(appSheet));

/* App mode (window-app.js, docs/APP-MODE.md): someone's own app, as an app.
 * Its code, its words and its sheet come in together, beside the phone face's. */
export const appPart = lazyPart('app face', () => Promise.all([
  import('./window-app.js'), import('./window-app-words.js').then((m) => m.appWords()), appStyles(),
]).then(([module]) => module));

/**
 * Whether this phone is someone's own app, and their layout (backend
 * api/app_layout.py): the server answers for a person's personal app and a
 * signed-in person, never for a room's screen (a display stays a display).
 * A preview pins it (`?app=1&layout=<template>`, `?app=0`). Kept for the
 * page's life, so a remount (a republish, home to away) draws the same face
 * at once.
 */
let appAnswer;
/** The ask in flight: a boot's early one (primePhone) and the mount's are one request. */
let asking = null;
export function appLayoutFor(w, search = globalThis.location?.search ?? '') {
  if (appAnswer !== undefined) return Promise.resolve(appAnswer);
  if (asking) return asking;
  const params = new URLSearchParams(search);
  const pin = params.get('app');
  const api = w.live?.api;
  let asked;
  if (pin === '0') asked = Promise.resolve(null);
  else if (pin === '1' && params.get('layout')) asked = appPart.load().then((m) => m.templateLayout(params.get('layout'))).then((got) => (got ? { ...got, preview: params.has('preview') } : null));
  else asked = Promise.resolve(api?.appLayout?.()).then((got) => got ?? null);
  asking = asked.catch(() => null).then((got) => {
    appAnswer = got?.layout ? got : null;
    asking = null;
    return appAnswer;
  });
  return asking;
}
/**
 * A phone's boot, started before its board is drawn (#327): the page says
 * this is a phone's board and hands over the app layout the server would
 * answer (`app`, api/runtime.py `phone_boot`; absent when it could not), so
 * the face's code is asked for at once, beside the socket's hello, and not
 * after the board was mounted and the layout asked for, one round trip after
 * another, hidden all the while. A preview's pin (`?app=`) still wins.
 */
export function primePhone({ app, api } = {}, search = globalThis.location?.search ?? '') {
  const pinned = new URLSearchParams(search).has('app');
  if (!pinned && app !== undefined && appAnswer === undefined) appAnswer = app?.layout ? app : null;
  // Which face, once known: the phone page's code alone is drawn as the phone page
  // (installPhone), so it is not asked for ahead of an answer that may say app.
  const face = (got) => (got ? appPart : phonePart).load().catch(() => {});
  if (appAnswer !== undefined) face(appAnswer);
  else appLayoutFor({ live: { api } }, search).then(face);
}
/** Tests: ask again. */
export function _resetAppAnswer() { appAnswer = undefined; asking = null; }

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
  // A remount, the face's code already here: the same face, drawn at once. (A boot
  // has neither the code nor the answer, so it asks for both below; a phone page
  // whose code came before any answer is a phone page.)
  if (appAnswer ? appPart.loaded : phonePart.loaded) {
    if (appAnswer) appPart.loaded.installApp(w, doc, appAnswer);
    else phonePart.loaded.installPhone(w, doc);
    return;
  }
  // A boot: the face waits for its code (and whether it is an app), out of sight, then draws.
  const { root } = w;
  let gone = false;
  root.style.visibility = 'hidden';
  root.setAttribute('aria-busy', 'true');
  Object.assign(w, { paintPhone: noop, releasePhone: () => { gone = true; } });
  // The phone page's code is asked for beside the answer: the app's face draws on it too.
  const draw = () => {
    const page = phonePart.load();
    page.catch(() => {});
    return appLayoutFor(w).then((app) => (app
      ? appPart.load().then((module) => [module, app])
      : page.then((module) => [module, null])));
  };
  const show = () => draw().then(([module, app]) => {
    if (gone) return;
    if (app) module.installApp(w, doc, app);
    else module.installPhone(w, doc);
    root.style.removeProperty('visibility');
    root.removeAttribute('aria-busy');
    w.paintQuiet?.(w.live.states);
    w.paintPhone(w.live.states);
  }, (error) => {
    // A failed fetch is forgotten (core/lazy.js): ask again in a moment.
    console.error('homeframe: the phone face could not be loaded', error);
    if (!gone) setTimeout(show, RETRY_MS);
  });
  show();
}
