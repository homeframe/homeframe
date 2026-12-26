/**
 * What of the microphone reaches the realtime provider while the screen is
 * speaking (#241, #328): the provider must never hear its own answer.
 *
 * A screen's speaker is loud and its microphone is close, so the answer is
 * in what the microphone hears. Sent up, the provider's own voice detection
 * takes it for somebody talking: the answer is cut, a new one starts, and
 * the screen talks to itself. So nothing heard while the answer sounds, or
 * for a short tail after (the room's echo, the speaker's and the app's
 * delays), goes up as it is. What happens to it depends on the mode:
 *
 * - `duplex` (echo cancellation works: a wall's browser microphone, a
 *   microphone array with its own, the Android app's echo-canceled
 *   capture): the microphone stays open on the screen and the person can
 *   talk over the answer. Talking over it is decided here (barge-in.js):
 *   clearly louder than the answer's own echo, for about a third of a
 *   second (`SUSTAIN_CHUNKS`). Then the answer stops, and the held chunks
 *   wait a moment (`CONFIRM_MS`): if the person is still heard once the
 *   speaker went quiet, the held sound and what followed go up as the new
 *   turn. If it went quiet with the speaker, it was the echo: dropped, and
 *   counted (`trips`).
 * - `half` (no echo cancellation, or chosen): nothing heard while the answer
 *   sounds counts, and the tail is longer. A tap on the pill still stops it.
 *
 * The screen's choice (`auto`, `on`, `off`, the admin's Talk over answers)
 * picks the mode; `auto` is `duplex` with echo cancellation, else `half`,
 * and goes to `half` for the rest of the conversation after `TRIPS_TO_HALF`
 * false starts.
 */

import { createBargeIn, LOUD, peak } from './barge-in.js';

/** After the answer, still its echo (and a tablet's microphone's delay): no echo cancellation. */
export const HALF_TAIL_MS = 500;
/** The same with echo cancellation. */
export const DUPLEX_TAIL_MS = 250;
/** 64 ms chunks over the answer's echo, in a row, that are somebody talking over it (~320 ms). */
export const SUSTAIN_CHUNKS = 5;
/** Held while the answer sounds, for a turn that talks over it: about half a second. */
export const HELD_CHUNKS = 8;
/** After talking over the answer, chunks this soon may still be its echo (a tablet's delay). */
export const CONFIRM_SKIP_MS = 200;
/** By then the person is heard over the quiet speaker, or it was the echo. */
export const CONFIRM_MS = 700;
/** False starts in one conversation before `auto` stops listening over the answer. */
export const TRIPS_TO_HALF = 2;

export function talkOverMode(choice, echoCancelled) {
  if (choice === 'on') return 'duplex';
  if (choice === 'off') return 'half';
  return echoCancelled ? 'duplex' : 'half';
}

/**
 * `hear(chunk, sounding)` for every microphone chunk, `sounding` while the
 * answer is still coming out of the speaker. Returns `{ send, barge,
 * speech, tripped }`: the chunks to send up now (maybe none), whether the
 * person just talked over the answer (stop it), whether what was sent is
 * somebody talking, and whether a talk-over turned out to be the echo.
 */
export function createMicGate({ choice = 'auto', echoCancelled = false, clock = Date.now, loud = LOUD } = {}) {
  const auto = choice !== 'on' && choice !== 'off';
  let mode = talkOverMode(choice, echoCancelled);
  const barge = createBargeIn({ chunks: SUSTAIN_CHUNKS });
  let held = [];
  let was = false;
  let quietAt = null;
  let confirming = null;
  let trips = 0;
  const none = () => ({ send: [], barge: false, speech: false, tripped: false });

  return {
    get mode() { return mode; },
    get trips() { return trips; },
    hear(chunk, sounding) {
      const t = clock();
      if (confirming) {
        confirming.chunks.push(chunk);
        const since = t - confirming.at;
        if (since >= CONFIRM_SKIP_MS && peak(chunk) >= loud) {
          const send = confirming.chunks;
          confirming = null;
          return { ...none(), send, speech: true };
        }
        if (since < CONFIRM_MS) return none();
        confirming = null;
        trips += 1;
        if (auto && trips >= TRIPS_TO_HALF) mode = 'half';
        return { ...none(), tripped: true };
      }
      if (sounding) was = true;
      else if (was) { was = false; quietAt = t; }
      const tail = mode === 'half' ? HALF_TAIL_MS : DUPLEX_TAIL_MS;
      const echo = sounding || (quietAt !== null && t - quietAt < tail);
      const heard = barge.hear(chunk, echo);
      if (!echo) {
        held = [];
        return { ...none(), send: [chunk], speech: heard !== '' };
      }
      if (mode === 'half') return none();
      held.push(chunk);
      if (held.length > HELD_CHUNKS) held.shift();
      if (heard !== 'barge-in') return none();
      confirming = { at: t, chunks: held };
      held = [];
      barge.reset();
      was = false;
      quietAt = null;
      return { ...none(), barge: true };
    },
  };
}
