/**
 * "Send a photo" in a phone's house menu (pages/window-menu.js). The sheet
 * itself (window-photo.js: the upload, "From the library", #122) is code
 * loaded on demand (core/lazy.js, issue 75): only a person signed in on a
 * phone ever opens it, never a wall. Fetched ahead in idle time, so a tap
 * finds it in memory.
 *
 * Inside someone's own app (iPhone or Android) the app has a sheet of its own (#400: the
 * camera, the photo picker), opened through the bridge instead.
 */

import { busyUntil, lazyPart } from '../core/lazy.js';
import { capabilities, knownCapabilities, openSendPhoto as openInApp } from '../core/native.js';

export const photoSheetPart = lazyPart('photo sheet', () => import('./window-photo.js')
  // Its stylesheet with it: in before the first build (#327).
  .then(async (module) => { await module.styles(); return module; }));

/** The send-a-photo part of a window face: `w` is the face's shared state (pages/window.js). */
export function installPhoto(w) {
  // The Android app says what it can do only when asked: known by the time the menu is drawn.
  void capabilities();
  const inApp = () => knownCapabilities().has('sendPhoto');
  /** Only for a person on their own phone: a wall does not send photos. */
  const canSendPhoto = () => inApp() || (!w.live.panelId && typeof w.live.api?.sendPhoto === 'function');
  const openSendPhoto = (back = null, pressed = null) => {
    if (inApp()) {
      openInApp();
      return;
    }
    const open = ({ photoSheet }) => w.openBuilt(photoSheet(w.live.api), { back });
    if (photoSheetPart.loaded) {
      open(photoSheetPart.loaded);
      return;
    }
    const loading = photoSheetPart.load().then(open, () => {});
    busyUntil(pressed, loading);
  };
  Object.assign(w, { canSendPhoto, openSendPhoto });
}
