/**
 * Every timer of the house, for app mode (#400, backend panels/timers.py): the
 * kitchen's (core/cook.js) and Home Assistant's on the boards' Timer tiles, as
 * far as the person may see them.
 *
 * The server's list comes with the app's layout at boot and is read again as
 * the Timers sheet opens; between the two the `cook` push keeps the kitchen's
 * current, with nothing asked. The app around the page is told of each change,
 * so the phone's own countdowns follow at once (core/native.js).
 */

import { getCook, onCook, setServerClock } from './cook.js';

/** Home Assistant's are named by their entity; the kitchen's ids are hex. */
const isHa = (timer) => String(timer?.id ?? '').startsWith('timer.');

const listeners = new Set();
let timers = [];
let stamp = 0;

const same = (list) => JSON.stringify(list.map((x) => [x.id, x.state, x.ends_at, x.state === 'paused' ? x.remaining : 0, x.label]));

function put(next) {
  const changed = same(next) !== same(timers);
  timers = next;
  if (!changed) return;
  for (const listener of [...listeners]) listener(timers);
}

/**
 * Take the server's `{timers, now}`; one older than what is held is dropped.
 * `fresh` false: it came inside the page, so its `now` is from before the page
 * was loaded and says nothing about this phone's clock.
 */
export function takeHouseTimers(body, { fresh = true } = {}) {
  const now = Number(body?.now) || 0;
  if (!Array.isArray(body?.timers) || now < stamp) return;
  stamp = now;
  if (now && fresh) setServerClock(now);
  put(body.timers);
}

export const getHouseTimers = () => timers;

/** Called with the timers on each change (not each second). Returns an unsubscribe. */
export function onHouseTimers(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Follow the kitchen's pushes while app mode is up. Returns the way to stop. */
export function followCook() {
  return onCook((cook) => {
    if (cook.now && cook.now < stamp) return;
    stamp = Math.max(stamp, cook.now);
    put([...(getCook().timers ?? []), ...timers.filter(isHa)]);
  });
}

/** For the tests. */
export function resetHouseTimers() {
  timers = [];
  stamp = 0;
  listeners.clear();
}
