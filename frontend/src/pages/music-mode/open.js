/**
 * Music mode's ways in, as start-up holds them: a press that builds the screen
 * ahead (./intent.js musicModePress) and the click that opens it (./screen.js
 * openMusicMode).
 *
 * Their code (the screen's prepare, commit and cancel, and the press's
 * timing) is only ever reached by somebody choosing music mode, so it loads on
 * demand (NFR-2, #327), fetched ahead after the first paint like the screen
 * itself (./screen.js `musicModeScreen`, registered when this part lands). In
 * memory, both are the same synchronous calls they always were. Before it is
 * in (a press in the first moments of a boot): an open waits for it, the
 * pressed control `aria-busy`, and the last ask wins; a press only asks for the
 * code early, and nothing is built ahead for it.
 */

import { busyUntil, lazyPart } from '../../core/lazy.js';

export const musicModeOpenPart = lazyPart('music mode open', () => Promise.all([import('./screen.js'), import('./intent.js')])
  .then(([screen, intent]) => ({ openMusicMode: screen.openMusicMode, musicModePress: intent.musicModePress })));

/** The open asked for before the code was in; a later ask replaces it. */
let waiting = null;

/**
 * Open music mode (./screen.js commitMusicMode): at once when the code is in,
 * else once it lands. Returns the screen, or null while there is none yet
 * (`options.onOpen` gets it when there is).
 *
 * @param {object} ctx
 * @param {object} [options] as ./screen.js commitMusicMode's
 */
export function openMusicMode(ctx, options = {}) {
  const loaded = musicModeOpenPart.loaded;
  if (loaded) {
    waiting = null;
    return loaded.openMusicMode(ctx, options);
  }
  const ask = {};
  waiting = ask;
  const loading = musicModeOpenPart.load();
  busyUntil(options?.origin, loading);
  loading.then((module) => {
    if (waiting !== ask) return;
    waiting = null;
    module.openMusicMode(ctx, options);
  }, (error) => {
    if (waiting === ask) waiting = null;
    console.error('homeframe: music mode could not be loaded', error);
  });
  return null;
}

/**
 * Wire a way in (./intent.js musicModePress). Returns a function that takes
 * the listeners off again.
 *
 * @param {HTMLElement} node
 * @param {() => [object, object] | null} request
 */
export function musicModePress(node, request) {
  if (!node?.addEventListener) return () => {};
  const loaded = musicModeOpenPart.loaded;
  if (loaded) return loaded.musicModePress(node, request);
  let off = null;
  // A finger down before the code is in asks for it now, not in idle time.
  const early = () => musicModeOpenPart.load().catch(() => {});
  node.addEventListener('pointerdown', early, { once: true });
  const stop = musicModeOpenPart.whenLoaded((module) => {
    node.removeEventListener('pointerdown', early);
    off = module.musicModePress(node, request);
  });
  return () => {
    stop();
    node.removeEventListener('pointerdown', early);
    off?.();
  };
}
