/**
 * The small readings the window's sheets share with what draws at start: a set
 * point, a countdown, a door's name, whether a cover is a door (#321). The
 * sheets themselves (window-sheets.js) load on demand; these stay in the
 * start-up bundle, where the tiles, the rooms, the glance and the phone read
 * them.
 */

import { el } from '../core/dom.js';
import { friendlyName } from '../core/format.js';
import { hasNumber } from './window-parts.js';

/** A big value and a caption: a set temperature, a countdown, a lock's state. */
export function bigValue() {
  const value = el('div', { class: 'hd-win__big-value' });
  const caption = el('div', { class: 'hd-win__big-caption' });
  return { root: el('div', { class: 'hd-win__big', children: [value, caption] }), value, caption };
}

/** "68°", or a range unit's "66–74°", or null when the unit has no set point to show. */
export function setPointText(attributes = {}) {
  if (hasNumber(attributes.temperature)) return `${Math.round(attributes.temperature)}°`;
  if (hasNumber(attributes.target_temp_low) && hasNumber(attributes.target_temp_high)) {
    return `${Math.round(attributes.target_temp_low)}–${Math.round(attributes.target_temp_high)}°`;
  }
  return null;
}

function secondsOf(hms) {
  const parts = String(hms ?? '').split(':').map(Number);
  if (parts.length !== 3 || parts.some((n) => !Number.isFinite(n))) return null;
  return parts[0] * 3600 + parts[1] * 60 + parts[2];
}

export function remainingSeconds(state, now = Date.now()) {
  const a = state?.attributes ?? {};
  if (state?.state === 'active' && a.finishes_at) {
    return Math.max(0, Math.round((Date.parse(a.finishes_at) - now) / 1000));
  }
  return secondsOf(a.remaining);
}

export function clockText(seconds) {
  if (seconds === null || seconds === undefined) return '—';
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`;
}

/** "Front Door Sensor Door" -> "Front door": a contact sensor read as the door it watches. */
export function contactName(state, id) {
  const name = friendlyName(state, {}, id).replace(/\s+sensor(\s+(door|opening|contact))?$/i, '').replace(/\s+open(\s+debounced)?$/i, '');
  return name.charAt(0) + name.slice(1).toLowerCase();
}

/* --- a garage door is a door ------------------------------------------------ */
/**
 * Is this cover a door that opens (garage, gate) rather than a blind? The same
 * rule as the server's window plan: its class, or, with no class at all, its
 * id. The house's garage door (ratgdo) reports no device_class, and a class-only
 * test let it into a blind's sheet with a one-tap Open (2026-10-28).
 */
export function isDoorCover(states, id) {
  if (!String(id).startsWith('cover.')) return false;
  const cls = states?.[id]?.attributes?.device_class;
  return cls ? cls === 'garage' || cls === 'gate' : String(id).includes('garage') || String(id).includes('gate');
}
