/**
 * The words a timer card says: its header line, its countdown, and the
 * durations on its face. At start with the card (timer.js); the sheet that
 * sets one loads on demand (timer-sheet.js, #327).
 */

import { formatState, formatTime } from '../../core/format.js';

/** The three on the card's face. The other six are one hold away. */
export const QUICK_TIMERS = [5, 10, 20];

/** The header line: what it is doing, and when it lands. */
export function timerValueText(state) {
  const status = state?.state;
  if (status === 'active') {
    const finishes = state.attributes?.finishes_at;
    const at = finishes ? new Date(finishes) : null;
    if (at && !Number.isNaN(at.getTime())) {
      const time = formatTime(at);
      return `running · ends ${time.toLowerCase()}`;
    }
    return 'running';
  }
  if (status === 'paused') return 'paused';
  return 'ready';
}

export function remainingText(state) {
  if (!state || state.state === 'idle') return '—';
  const finishes = state.attributes?.finishes_at;
  if (!finishes) {
    /* A paused timer has no `finishes_at` — there is no future moment it ends
     * at — but it does carry `remaining`, and that is the only thing anybody
     * wants from it. Falling through to `formatState` printed the word
     * "Paused" where the countdown had been, so pausing a three-minute timer
     * lost the answer to "how long is left" at exactly the moment you asked.
     *
     * Caught driving the real kitchen timer, not in a test: the face read
     * "Paused" and I had written the pause myself an hour earlier.
     *
     * HA sends `remaining` as HH:MM:SS. Trimming a leading zero hour keeps it
     * the same shape as the running countdown beside it. */
    const remaining = String(state.attributes?.remaining ?? '');
    if (/^\d{1,2}:\d{2}:\d{2}$/.test(remaining)) {
      return remaining.replace(/^0+:0?/, '').replace(/^:/, '') || remaining;
    }
    return formatState(state);
  }

  const remaining = Math.max(0, (new Date(finishes).getTime() - Date.now()) / 1000);
  if (Number.isNaN(remaining)) return formatState(state);

  const hours = Math.floor(remaining / 3600);
  const minutes = Math.floor((remaining % 3600) / 60);
  const seconds = Math.floor(remaining % 60);
  return hours > 0
    ? `${hours}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
    : `${minutes}:${String(seconds).padStart(2, '0')}`;
}
