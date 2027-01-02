/**
 * The server's clock, as this page last measured it.
 *
 * The screens' own clocks differ (a Pi without NTP can be minutes out), so
 * something several screens do together, like a room's Frames taking turns
 * (#412), goes by the server's. Each pong on the page's socket carries it
 * (core/connection.js); nothing is asked for here. Kept against the monotonic
 * clock, so this device's own clock being set does not move it.
 */

/** Milliseconds that only go forward, whatever the clock is set to. */
export const mono = () => globalThis.performance?.now?.() ?? Date.now();

/** Server time (epoch ms) at `mono()` zero; null until a pong has come. */
let zero = null;

/** The server said it was `epochMs`, `agoMs` ago. */
export function noteServerTime(epochMs, agoMs = 0) {
  zero = epochMs + agoMs - mono();
}

/** The server's time in epoch ms; this device's own until it is known. */
export const serverNow = () => (zero === null ? Date.now() : zero + mono());
