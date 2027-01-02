/**
 * A game somebody else wrote (#355, docs/GAME-PACKAGES.md): what its sandboxed
 * frame may say to the page around it, on the shared screen that runs it and on
 * a phone that only draws. The frame, the port, the watchdog and the budget are
 * the custom tiles' (core/sandbox-frame.js, core/custom-tiles.js); these are the
 * `extra` messages on top.
 *
 * Every message is taken for hostile: a copy is made of the known parts, each
 * of its own kind, and nothing else goes on. The server holds the same message
 * to the same rules (backend games/packages/rules.py), and a phone's frame
 * checks a tree once more before it draws it (tiles/assets/tree.js).
 *
 * Plain functions, no DOM: tested in game-frame.test.js.
 */

import { canSandbox, tilesOffHere } from './custom-tiles.js';

export const LIMITS = { seats: 8, score: 1_000_000, bytes: 100_000, value: 1_000_000_000 };
/** Messages from a frame in ten seconds: a game's are counted in its frame already (tiles/assets/keeper.js). */
export const MOST = { run: 200, draw: 1000 };

const SEAT = /^p[1-9][0-9]?$/;
const CONTROL = /^[a-z][a-z0-9_-]{0,31}$/;
const isObject = (value) => Boolean(value) && typeof value === 'object' && !Array.isArray(value);
const BAD = { ok: false };

/** Whether this page may run somebody else's game: where a custom tile may (core/custom-tiles.js). */
export function runsGames(win = globalThis) {
  return canSandbox(win) && !tilesOffHere(win) && win.document?.documentElement?.dataset?.tier !== 'low';
}

/** `{ seat: value }` with only seats in it and at most a table of them; null when it is not. */
function bySeat(raw, fits) {
  if (!isObject(raw)) return null;
  const rows = Object.entries(raw);
  if (rows.length > LIMITS.seats || !rows.every(([seat, value]) => SEAT.test(seat) && fits(value))) return null;
  return Object.fromEntries(rows);
}

/** From the frame that runs a game: null for a message that is not a game's, else `{ ok, message }`. */
export function checkGame(raw) {
  if (!isObject(raw) || raw.type !== 'game') return null;
  const message = {};
  if (raw.phones !== undefined) {
    message.phones = bySeat(raw.phones, (tree) => tree === null || isObject(tree));
    if (!message.phones) return BAD;
  }
  if (raw.scores !== undefined) {
    message.scores = bySeat(raw.scores, (n) => Number.isInteger(n) && Math.abs(n) <= LIMITS.score);
    if (!message.scores) return BAD;
  }
  if (raw.save !== undefined) message.save = raw.save;
  if (raw.over !== undefined) {
    if (raw.over !== true) return BAD;
    message.over = true;
  }
  try {
    if (JSON.stringify(message).length > LIMITS.bytes) return BAD;
  } catch {
    return BAD;
  }
  return { ok: true, message };
}

/** From a phone's frame: a control was pressed. */
export function checkPress(raw) {
  if (!isObject(raw) || raw.type !== 'event') return null;
  if (typeof raw.id !== 'string' || !CONTROL.test(raw.id)) return BAD;
  const message = { id: raw.id };
  if (raw.value !== undefined) {
    const number = typeof raw.value === 'number' && Number.isFinite(raw.value) && Math.abs(raw.value) <= LIMITS.value;
    if (!number && typeof raw.value !== 'boolean') return BAD;
    message.value = raw.value;
  }
  return { ok: true, message };
}

/** The seats as the game is told them: a number each, and whether the phone is there. Nothing of who it is. */
export function seatsOf(view, players) {
  const seats = isObject(view?.seats) ? view.seats : {};
  return (Array.isArray(players) ? players : [])
    .filter((p) => SEAT.test(seats[p.id] ?? ''))
    .map((p) => ({ id: seats[p.id], here: Boolean(p.here) }));
}

/** Who sits where, for the frame's own page to write in (never for the game). */
export function namesOf(view, players) {
  const seats = isObject(view?.seats) ? view.seats : {};
  const names = {};
  for (const p of Array.isArray(players) ? players : []) {
    if (SEAT.test(seats[p.id] ?? '')) names[seats[p.id]] = String(p.name ?? '');
  }
  return names;
}
