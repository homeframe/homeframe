/**
 * "More info": the detail screen for an entity, by what it is (issue 75).
 *
 * A light, a speaker and a group of lights or blinds each have a screen of
 * their own (light.js, media.js, group.js); everything else goes to the generic
 * screen (detail/entity.js, with its domain controls and history graph). None
 * of them is anything a first paint draws, so each is a part loaded on demand
 * (core/lazy.js): the light, speaker and group screens together (screens.js,
 * #327), the generic one alone. Both are fetched ahead in idle time after the
 * first paint; by the time a hand reaches for one, it opens as it always did,
 * at once. A tap or hold in the first moments of a boot waits for the chunk,
 * the card it came from marked busy, and only the last ask made while it
 * loaded opens.
 */

import { domainOf } from '../core/format.js';
import { busyUntil, lazyPart } from '../core/lazy.js';

export const entityDetail = lazyPart('entity detail', () => import('./entity.js')
  // Its stylesheet with it (entity.css): in before the first screen is drawn.
  .then(async (module) => { await module.styles(); return module; }));

/** The light, speaker and group screens (#327): one chunk, as boards reach them alike. */
export const detailScreens = lazyPart('detail screens', () => import('./screens.js'));

/** The ask made while a chunk loads: the last one wins, whichever screen it was for. */
let waiting = null;

/**
 * `open(module)` now when `part` is in (its answer returned), else once it
 * lands, if no later ask came first; `origin` is marked busy meanwhile.
 */
function openWhenIn(part, open, origin) {
  if (part.loaded) return open(part.loaded);
  const ask = { part, open };
  waiting = ask;
  const loading = part.load().then((module) => {
    if (waiting !== ask) return;
    waiting = null;
    open(module);
  }, (error) => {
    if (waiting === ask) waiting = null;
    console.error('homeframe: the detail screen could not be loaded', error);
  });
  busyUntil(origin, loading);
  return null;
}

/** The light's screen (light.js): its brightness ring, colors and effects. */
export function openLightDetail(entityId, ctx, options = {}) {
  return openWhenIn(detailScreens, (m) => m.openLightDetail(entityId, ctx, options), options.origin);
}

/** A speaker's screen (media.js): what plays, and in which rooms. */
export function openMediaDetail(entityId, ctx, options = {}) {
  return openWhenIn(detailScreens, (m) => m.openMediaDetail(entityId, ctx, options), options.origin);
}

/** A group's screen (group.js): its lights or blinds together and one by one. */
export function openGroupDetail(group, ctx) {
  return openWhenIn(detailScreens, (m) => m.openGroupDetail(group, ctx), group?.origin);
}

/**
 * Open the detail screen for `entityId` (same signature as `openEntityDetail`).
 * Returns the screen when it opened now, null when it waits for its code.
 */
export function openMoreInfo(entityId, ctx, options = {}) {
  if (!entityId) return null;
  const domain = domainOf(entityId);
  if (domain === 'light') return openLightDetail(entityId, ctx, options);
  if (domain === 'media_player') return openMediaDetail(entityId, ctx, options);
  return openWhenIn(entityDetail, (m) => m.openEntityDetail(entityId, ctx, options), options.origin);
}
