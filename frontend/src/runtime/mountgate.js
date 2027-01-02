/**
 * The mount gate (runtime/index.js): whole-board remounts wait for the finger
 * to lift, so a state batch mid-tap cannot pull the button out from under it.
 */

/* How long a board remount may wait on a finger that never lifts. A pointerup
 * can genuinely fail to arrive — a palm sliding off the edge of the glass, a
 * pointercancel the browser eats — and a mount deferred forever is a board
 * that stopped following state. */
const MOUNT_GATE_SAFETY_MS = 2000;

/**
 * Defer whole-board remounts while a finger is on the glass.
 *
 * A remount runs `replaceChildren` on the surface, and any state batch could
 * trigger one — a phase tick redraws the page, a republish lands. Mid-gesture that detaches
 * the very element being pressed, so the tap dies between pointerdown and
 * click: buttons that "didn't stick" with nothing in any log. The gate holds
 * such mounts while a pointer is down and releases them a frame after it
 * lifts, when the gesture's click has already been delivered.
 *
 * One deferred mount per reason, latest wins: each one reads live state when
 * it finally runs, so an older queued copy of the same remount has nothing to
 * add.
 */
export function createMountGate(doc = document, { busy = () => false, busyForWords = busy, maxBusyMs = 10 * 60 * 1000, recheckMs = 15_000, onFree = null } = {}) {
  let held = false;
  let safety = null;
  let busyTimer = null;
  let busySince = null;
  const pending = new Map();

  /* A remount also waits while somebody is in the middle of a task (a page, a
   * sheet, a detail screen open: the surface arbiter's busy()). A reconnect or a
   * publish rebuilt the window face under them and closed what they had open,
   * three levels into the menu or halfway through a search. It runs when they
   * close it (`onFree` tells the gate), or after `maxBusyMs` whatever happens:
   * a board must not stop following its publishes for good. */
  const inTask = () => {
    let now = false;
    try {
      now = Boolean(busy());
    } catch {
      now = false;
    }
    if (!now) {
      busySince = null;
      return false;
    }
    busySince ??= Date.now();
    return Date.now() - busySince < maxBusyMs;
  };

  /* New words (the screen's language arriving, or changed) wait for less: not
   * for a card the house raised, which the redrawn board raises again. A
   * screen that reloaded with a message up drew both in English, and waited
   * for somebody to close the message before it said another word (#332). */
  const holds = (words) => inTask() && !(words && !busyForWords());

  const flush = () => {
    if (safety !== null) {
      clearTimeout(safety);
      safety = null;
    }
    if (busyTimer !== null) {
      clearTimeout(busyTimer);
      busyTimer = null;
    }
    const waiting = [...pending.values()];
    pending.clear();
    for (const { fn } of waiting) fn();
  };

  /** Run what waits, unless a finger or a task still holds it. */
  const tryFlush = () => {
    if (held || !pending.size) return;
    // What need not wait goes first, by itself; the rest stays queued.
    for (const [reason, { fn, words }] of [...pending]) {
      if (!words || holds(true) || !inTask()) continue;
      pending.delete(reason);
      fn();
    }
    if (!pending.size) return;
    if (inTask()) {
      if (busyTimer === null) {
        // Looked at again every `recheckMs` as well: busy() can end by itself
        // (the task went untouched for long enough, core/activity.js) without
        // anything closing, and nothing would tell the gate.
        const left = Math.max(0, maxBusyMs - (Date.now() - (busySince ?? Date.now()))) + 1;
        busyTimer = setTimeout(() => {
          busyTimer = null;
          tryFlush();
        }, Math.min(left, recheckMs));
        busyTimer?.unref?.();
      }
      return;
    }
    flush();
  };

  const release = () => {
    if (!held) return;
    held = false;
    if (!pending.size) return;
    // One frame after the finger lifts: the click is dispatched in the same
    // task as the pointerup, and a mount inside that window would detach the
    // element the click is addressed to.
    if (typeof requestAnimationFrame === 'function') requestAnimationFrame(tryFlush);
    else setTimeout(tryFlush, 0);
  };

  doc.addEventListener('pointerdown', () => { held = true; }, { capture: true });
  doc.addEventListener('pointerup', release, { capture: true });
  doc.addEventListener('pointercancel', release, { capture: true });
  onFree?.(() => tryFlush());

  return {
    /** `words`: this remount draws the page's words again (see `holds`). */
    run(reason, fn, { words = false } = {}) {
      if (!held && !holds(words)) {
        fn();
        return;
      }
      pending.set(reason, { fn, words });
      if (!held) {
        tryFlush();
        return;
      }
      if (safety === null) {
        safety = setTimeout(() => {
          safety = null;
          held = false;
          tryFlush();
        }, MOUNT_GATE_SAFETY_MS);
        safety?.unref?.();
      }
    },
  };
}
