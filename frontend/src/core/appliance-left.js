/**
 * How long a running washer, dryer or dishwasher has left (#307): the clock's
 * and the resting faces' "Dryer 14 min", from the same appliance tiles the
 * done tile reads (core/device-tiles.js `appliancePhase`).
 *
 * Code on demand (pages/window-extras.js): the window face loads it once its
 * board has an appliance (pages/window-glance.js); the start-up bundle does not.
 */

import { appliancePhase, keptMemory } from './device-tiles.js';
import { isolate } from './format.js';
import { t } from './i18n.js';
import './ondemand-words.js';

/** The machine's own attributes that say minutes left, then the ones that say when it ends. */
const LEFT_ATTRS = ['remaining_time', 'time_remaining', 'remain_time', 'remaining', 'remaining_minutes'];
const END_ATTRS = ['end_time', 'finish_time', 'completion_time', 'finish', 'end'];
const TO_MINUTES = { s: 1 / 60, sec: 1 / 60, min: 1, m: 1, h: 60, hr: 60, d: 1440 };

/** "1:05:00" or "00:14" (hours and minutes, seconds optional) in minutes, else null. */
function clockMinutes(text) {
  const m = /^(\d{1,3}):([0-5]\d)(?::([0-5]\d))?$/.exec(String(text ?? '').trim());
  if (!m) return null;
  return Number(m[1]) * 60 + Number(m[2]) + (m[3] ? Number(m[3]) / 60 : 0);
}

/** Minutes until `iso` from `now`, or null when it says no time. */
function untilMinutes(iso, now) {
  if (typeof iso !== 'string' || !/\d{4}-\d{2}-\d{2}T/.test(iso)) return null;
  const at = Date.parse(iso);
  return Number.isFinite(at) ? (at - now) / 60_000 : null;
}

/** A reading of minutes left as a state says it: a timestamp, a duration with its unit, or "1:05:00". */
function stateMinutes(state, now) {
  const raw = state?.state;
  if (raw === undefined || raw === null || raw === 'unavailable' || raw === 'unknown' || raw === '') return null;
  const attrs = state.attributes ?? {};
  if (attrs.device_class === 'timestamp') return untilMinutes(raw, now);
  const until = untilMinutes(raw, now);
  if (until !== null) return until;
  const n = Number(raw);
  const said = Number.isFinite(n) ? n * (TO_MINUTES[attrs.unit_of_measurement ?? 'min'] ?? 1) : clockMinutes(raw);
  if (said === null) return null;
  // A duration counts down between its updates: what it said, less the time since.
  const since = Date.parse(state.last_updated ?? state.last_changed ?? '');
  return since !== null && now > since ? said - (now - since) / 60_000 : said;
}

/**
 * How many minutes a running washer, dryer or dishwasher has left, from the
 * same tile the done tile is (`appliancePhase`): the sensor the board paired
 * with it (`ends_entity`: the machine's finish time or its time left), else
 * what the machine's own state says (`remaining_time`, `end_time`...). Whole
 * minutes, at least one; null while it is not running or nothing says.
 *
 * @param {{ entity?: string, ends_entity?: string, threshold?: number }} tile
 * @param {Record<string, object>} states
 * @returns {number | null}
 */
export function applianceLeft(tile, states, memory = {}, now = Date.now()) {
  const own = states?.[tile?.entity];
  if (appliancePhase(tile, own, memory, now).phase !== 'running') return null;
  let left = tile?.ends_entity ? stateMinutes(states?.[tile.ends_entity], now) : null;
  const attrs = own?.attributes ?? {};
  for (const key of LEFT_ATTRS) {
    if (left !== null) break;
    if (attrs[key] === undefined || attrs[key] === null) continue;
    const n = Number(attrs[key]);
    left = Number.isFinite(n) ? n : clockMinutes(attrs[key]);
  }
  for (const key of END_ATTRS) {
    if (left !== null) break;
    left = untilMinutes(attrs[key], now);
  }
  if (left === null || !Number.isFinite(left) || left <= 0) return null;
  return Math.max(1, Math.ceil(left - 1e-9));
}

/** "14 min", "1 h 5 min". */
export function leftText(minutes) {
  if (minutes < 60) return t('tiles.appliance.minutes', { minutes });
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? t('tiles.appliance.hoursMinutes', { hours, minutes: rest }) : t('tiles.appliance.hours', { hours });
}

/**
 * The clock's and the resting face's lines for the board's running machines
 * (#307): "Dryer 14 min", soonest first. `memoryOf(tile)` is the tile's kept
 * memory (a plug's power has no past of its own).
 *
 * @param {object[]} tiles the board's tiles (any kind; only appliances count)
 * @returns {{ entity: string, minutes: number, text: string }[]}
 */
export function applianceCountdowns(tiles, states, memoryOf = () => ({}), now = Date.now()) {
  const out = [];
  const seen = new Set();
  for (const tile of tiles ?? []) {
    if (tile?.kind !== 'appliance' || !tile.entity || seen.has(tile.entity)) continue;
    seen.add(tile.entity);
    const minutes = applianceLeft(tile, states, memoryOf(tile) ?? {}, now);
    if (minutes === null) continue;
    const name = String(tile.label ?? '').trim() || String(states?.[tile.entity]?.attributes?.friendly_name ?? '');
    out.push({ entity: tile.entity, minutes, text: t('tiles.appliance.left', { name: isolate(name), left: leftText(minutes) }) });
  }
  return out.sort((a, b) => a.minutes - b.minutes);
}

/** The window face's lines (pages/window-glance.js): its board's machines and
 *  its phone's, each with the memory its tile keeps. */
export function windowCountdowns(w, config, states) {
  const machines = [...(config.tiles ?? []), ...(config.handheld?.tiles ?? [])];
  const built = [...(w.roomTiles ?? []), ...(w.handTiles ?? [])];
  const out = applianceCountdowns(machines, states,
    (tile) => built.find((x) => x.tile?.entity === tile.entity)?.memory ?? keptMemory(tile.entity));
  // Painted again on the minute while one counts (pages/window.js).
  w.countingDown = out.length > 0;
  return out;
}
