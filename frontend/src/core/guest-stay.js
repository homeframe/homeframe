/**
 * Guest staying over (#410, backend guest_stay/service.py): the rooms this
 * screen shows the "Guest staying" switch for, each `{ id, name, on, until }`.
 * A room's screen is told of its own room, a phone of every room that offers
 * it. From hello (`guest_stay`) and pushed as a `guest_stay` directive when a
 * stay starts, moves or ends. Empty with the feature off. The switch itself
 * is code loaded on demand (pages/window-guest-stay.js).
 */

const listeners = new Set();
let rooms = [];

export function setGuestStay(next) {
  rooms = Array.isArray(next) ? next.filter((room) => room && room.id) : [];
  for (const listener of [...listeners]) {
    try { listener(rooms); } catch (error) { console.error('homeframe: guest stay listener threw', error); }
  }
}

export const getGuestStay = () => rooms;

/** Called on every change. Returns an unsubscribe. */
export function onGuestStay(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

