/**
 * Tiles for any device: which tile a Home Assistant entity makes, and what
 * the "appliance finished" tile says.
 *
 * A household picks a device from a list (Rooms → a room → Tiles & scenes,
 * admin/components/RoomWindow.tsx) and gets the tile its kind of thing wants:
 * a number with its unit for a sensor, a switch for a switch, a lock, the
 * power a plug reads now, a washer that says "Done" when it finishes, a
 * vacuum, an alarm keypad. `kindsFor` says which tile kinds an entity can be,
 * the sensible one first; the admin offers the others to change it. The
 * server checks a pick against the same rule (backend/homeframe/core/
 * device_tiles.py); both are tested against one set of cases
 * (backend/tests/fixtures/device_tile_cases.json).
 *
 * Plain functions, no DOM: the screens (pages/window-tiles.js) and the admin
 * both use them.
 */

/** The tile kinds this file adds to a board, beside the room's own (lights, blinds, ...). */
export const DEVICE_KINDS = ['sensor', 'switch', 'lock', 'appliance', 'power', 'vacuum', 'alarm'];

const POWER_UNITS = new Set(['W', 'kW', 'MW']);
/** A binary sensor that says a machine is running (a washer's vibration, a plug's power). */
const RUNNING_CLASSES = new Set(['running', 'power', 'plug', 'vibration', 'moving']);
/** Read-only things whose state is worth a tile, shown as a sensor. */
const STATE_DOMAINS = new Set([
  'input_number', 'input_select', 'input_text', 'input_datetime', 'number', 'select', 'counter', 'update',
]);
/** The domains a household picks a device tile from (Tiles & scenes → Add a device). */
export const DEVICE_DOMAINS = [
  'sensor', 'binary_sensor', 'switch', 'input_boolean', 'lock', 'vacuum', 'alarm_control_panel', ...STATE_DOMAINS,
];
/** The room's own kinds, for a device of that domain picked from the list. */
const ROOM_KINDS = {
  light: 'light', cover: 'cover', fan: 'fan', climate: 'climate', media_player: 'media', timer: 'timer', scene: 'scene',
};

/** Whether this sensor measures power (W, kW). */
export function isPower({ device_class: deviceClass = null, unit = null } = {}) {
  return deviceClass === 'power' || POWER_UNITS.has(unit ?? '');
}

/**
 * The tile kinds an entity can be, the sensible one first; empty when it makes
 * no tile (a button, an event). `unit` is its unit of measurement.
 *
 * @param {{ domain: string, device_class?: string | null, unit?: string | null }} entity
 * @returns {string[]}
 */
export function kindsFor({ domain, device_class: deviceClass = null, unit = null } = {}) {
  if (domain === 'sensor') {
    if (isPower({ device_class: deviceClass, unit })) return ['power', 'appliance', 'sensor'];
    // A word for a state (a washer's "Finished", an enum): it may be a machine.
    if (deviceClass === 'enum' || !unit) return ['sensor', 'appliance'];
    return ['sensor'];
  }
  if (domain === 'binary_sensor') return RUNNING_CLASSES.has(deviceClass ?? '') ? ['appliance', 'sensor'] : ['sensor'];
  if (domain === 'switch' || domain === 'input_boolean') return ['switch'];
  if (domain === 'lock') return ['lock'];
  if (domain === 'vacuum') return ['vacuum'];
  if (domain === 'alarm_control_panel') return ['alarm'];
  if (ROOM_KINDS[domain]) return [ROOM_KINDS[domain]];
  if (STATE_DOMAINS.has(domain)) return ['sensor'];
  return [];
}

/* --- a power reading ------------------------------------------------------- */

/** A power sensor's state in watts, or null when it says no number. */
export function watts(state) {
  const raw = state?.state;
  const n = Number(raw);
  if (raw === '' || raw === null || raw === undefined || !Number.isFinite(n)) return null;
  const unit = state?.attributes?.unit_of_measurement;
  if (unit === 'kW') return n * 1000;
  if (unit === 'MW') return n * 1_000_000;
  return n;
}

/** "640 W", "1.2 kW": `{ value, unit }`, or null with no number. */
export function powerText(w) {
  if (w === null || !Number.isFinite(w)) return null;
  if (Math.abs(w) >= 1000) return { value: String(Math.round(w / 100) / 10), unit: ' kW' };
  return { value: String(Math.round(w)), unit: ' W' };
}

/* --- an appliance finishing ---------------------------------------------- */

/** Below this a plug's reading is a machine at rest (standby lights, a clock). */
export const IDLE_WATTS = 5;
/** A power reading must stay low this long before the machine counts as done: a washer pauses to soak. */
export const SETTLE_MS = 3 * 60_000;
/** How long "Done" stays on the tile unless somebody taps it. */
export const DONE_FOR_MS = 3 * 3600_000;

const RUN_WORDS = new Set([
  'on', 'run', 'running', 'active', 'in_progress', 'inprogress', 'busy', 'wash', 'washing', 'rinse', 'rinsing',
  'spin', 'spinning', 'dry', 'drying', 'cooling', 'heating', 'cleaning', 'main_wash', 'pre_wash',
]);
const DONE_WORDS = new Set(['finished', 'finish', 'complete', 'completed', 'done', 'end', 'ended', 'cycle_complete', 'cycle_finished']);
const norm = (text) => String(text ?? '').toLowerCase().replace(/[\s-]+/g, '_');
export const ms = (iso) => {
  const t = Date.parse(iso ?? '');
  return Number.isFinite(t) ? t : null;
};

/**
 * Where a washer, dryer or dishwasher is: `running`, `done` (it finished, and
 * nobody has tapped the tile since) or `idle`; `unknown` when Home Assistant
 * cannot say.
 *
 * Three ways a machine says it: a binary sensor (on while it runs: "done" for
 * a while after it goes off), a sensor that says words ("Running",
 * "Finished"), or a plug's power (above `threshold` W while it runs; "done"
 * once it has been low for `SETTLE_MS` after running). A power reading has no
 * past in Home Assistant's state, so `memory` (one object per tile, kept by
 * the screen) remembers that it ran; the screen keeps it in its own storage
 * (`keptMemory`, `keepMemory`), so a reload neither forgets "Done" nor brings
 * back one somebody tapped away.
 *
 * @param {{ entity?: string, threshold?: number }} tile
 * @param {object | undefined} state
 * @param {{ ran?: number | null, low?: number | null, doneAt?: number | null, seen?: number | null }} memory
 * @param {number} [now]
 * @returns {{ phase: 'running' | 'done' | 'idle' | 'unknown', since: number | null }}
 */
export function appliancePhase(tile, state, memory = {}, now = Date.now()) {
  const raw = state?.state;
  if (raw === undefined || raw === null || raw === 'unavailable' || raw === 'unknown') return { phase: 'unknown', since: null };
  const seen = memory.seen ?? null;
  const fresh = (at) => at !== null && now - at < DONE_FOR_MS && (seen === null || at > seen);
  const domain = String(tile?.entity ?? '').split('.')[0];
  const changed = ms(state.last_changed);
  if (domain === 'binary_sensor') {
    if (raw === 'on') return { phase: 'running', since: changed };
    return fresh(changed) ? { phase: 'done', since: changed } : { phase: 'idle', since: changed };
  }
  const w = isPower({ device_class: state.attributes?.device_class, unit: state.attributes?.unit_of_measurement }) ? watts(state) : null;
  if (w !== null) {
    const threshold = Number.isFinite(Number(tile?.threshold)) ? Number(tile.threshold) : IDLE_WATTS;
    if (w > threshold) {
      memory.ran = now;
      memory.low = null;
      memory.doneAt = null;
      return { phase: 'running', since: null };
    }
    if (memory.ran) {
      memory.low ??= now;
      if (now - memory.low < SETTLE_MS) return { phase: 'running', since: null };
      memory.doneAt ??= memory.low;
      memory.ran = null;
    }
    return fresh(memory.doneAt ?? null) ? { phase: 'done', since: memory.doneAt } : { phase: 'idle', since: null };
  }
  const word = norm(raw);
  if (DONE_WORDS.has(word)) return fresh(changed) ? { phase: 'done', since: changed } : { phase: 'idle', since: changed };
  if (RUN_WORDS.has(word)) return { phase: 'running', since: changed };
  return { phase: 'idle', since: changed };
}

/** Where a screen keeps an appliance tile's memory, by its entity. */
export const MEMORY_KEY = 'hd.appliance.';
const MEMORY_FIELDS = ['ran', 'low', 'doneAt', 'seen'];

const storageOf = (storage) => {
  if (storage !== undefined) return storage;
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
};

/** Just the times `appliancePhase` keeps: numbers or null, nothing else. */
function cleanMemory(memory) {
  const out = {};
  for (const key of MEMORY_FIELDS) {
    const value = memory?.[key];
    out[key] = Number.isFinite(value) ? value : null;
  }
  return out;
}

/**
 * The memory this screen kept for an appliance tile on `entity` before a
 * reload, else a fresh one. Times older than `DONE_FOR_MS` are dropped: a
 * "Done" that has run out, or a machine that ran while the screen was off.
 */
export function keptMemory(entity, storage, now = Date.now()) {
  const store = storageOf(storage);
  if (!entity || !store) return {};
  let read = null;
  try {
    read = JSON.parse(store.getItem(MEMORY_KEY + entity) ?? 'null');
  } catch {
    read = null;
  }
  if (!read || typeof read !== 'object') return {};
  const memory = cleanMemory(read);
  for (const key of MEMORY_FIELDS) {
    if (memory[key] !== null && now - memory[key] > DONE_FOR_MS) memory[key] = null;
  }
  return memory;
}

/** Keep `memory` for `entity` across a reload; true when it changed what was kept. */
export function keepMemory(entity, memory, storage) {
  const store = storageOf(storage);
  if (!entity || !store) return false;
  const text = JSON.stringify(cleanMemory(memory));
  try {
    if (store.getItem(MEMORY_KEY + entity) === text) return false;
    store.setItem(MEMORY_KEY + entity, text);
    return true;
  } catch {
    return false; // storage full or refused: the tile still works until a reload
  }
}

/* --- quiet until it matters ---------------------------------------------- */

/** A binary sensor whose "on" is worth a look: water on the floor, smoke, a fault. */
export const ALARMING_CLASSES = new Set(['moisture', 'smoke', 'gas', 'carbon_monoxide', 'problem', 'safety', 'tamper', 'heat']);

/** The alarm states worth a look: going off, or about to. */
export const ALARM_LOUD = new Set(['triggered', 'pending']);

/** Whether a lock's state is worth a look: open, unlocked or stuck. */
export function lockNeedsLook(state) {
  return state === 'unlocked' || state === 'open' || state === 'opening' || state === 'jammed';
}
