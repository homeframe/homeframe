/**
 * The window's tiles (pages/window.js): what each one says from live state, and
 * the face's part that builds them, swaps the room's for the house's off the
 * dock, and paints them without rebuilding what has not changed.
 */

import { tileAllowed } from '../core/features.js';
import { BOARD_TILES, decide, hasTime, outsideTime, paginate, tileKeys } from '../core/arrange.js';
import { levelViz } from './window-viz.js';
import { el, NAME } from '../core/dom.js';
import { decodeWithin } from '../core/picture-bg.js';
import {
  cachedStill, heldStill, heldStillStale, heldStillTaken, holdStill, loadSnapshot, markNoPicture, markStale, paintStill, releaseStill,
} from '../core/snapshot.js';
import { brightnessToPercent, formatTime, isolate } from '../core/format.js';
import { t as tr } from '../core/i18n.js';
import { weatherIcon } from '../core/weather.js';
import { petMeal } from '../core/pets.js';
import { getPackages, porchPicture } from '../core/packages.js';
import { avatarStyle, sizedPicture } from '../core/people.js';
import { getJson, postJson } from '../runtime/api.js';
import { groupOf, playerPhase } from '../core/playing.js';
import { extras, glyph, idOf, isTvTile, snapshotFor } from './window-common.js';
import { roomName, shareable } from './window-media.js';
import { roomReadingOf, stateWords } from './window-parts.js';
import { clockText, remainingSeconds, setPointText } from './window-sheet-values.js';
import { onHaAway } from '../core/health.js';
import { awayReason, awayWords, houseGate, tileNeedsHouse } from './window-away.js';
import { customTile } from './window-custom.js';
import { tileNames } from './window-names.js';
import { energyTileValue } from './window-energy.js';
import { deviceSheetsPart } from './window-open.js';
import { installPages } from './window-pages.js';
import { namedPagesOf, sortOntoPages } from '../core/named-pages.js';
import { linksOf } from '../core/custom-links.js';
import { ALARMING_CLASSES, ALARM_LOUD, appliancePhase, keepMemory, keptMemory, lockNeedsLook, powerText, watts } from '../core/device-tiles.js';

const TILE_ICON = {
  light: 'light', cover: 'cover', media: 'music', climate: 'climate', fan: 'fan', scene: 'tune',
  camera: 'camera', page: 'list', timer: 'timer', entity: 'sensor', pets: 'food',
  sensor: 'sensor', switch: 'switch', lock: 'lock', appliance: 'autorenew', power: 'power', vacuum: 'vacuum',
  alarm: 'shieldHome', energy: 'flash', live_tv: 'mediaPlayer', wifi: 'wifi', packages: 'package',
  // A shopping or to-do list (#398), Home Assistant's or Homeframe's own.
  list: 'checkboxMarked',
  // A house without Home Assistant (core/starter.py `standalone_tiles`): a part
  // of the wall's own (the shopping list), its messages, and what is not set up.
  open: 'list', messages: 'textBox', setup: 'helpCircle',
};

/** A binary sensor's two states in words, by its class (tiles for any device). */
const BINARY_WORDS = {
  door: 'open', window: 'open', opening: 'open', garage_door: 'open',
  motion: 'motion', occupancy: 'occupied', presence: 'occupied',
  moisture: 'wet', smoke: 'detected', gas: 'detected', carbon_monoxide: 'detected',
  problem: 'problem', safety: 'problem', battery: 'battery', connectivity: 'connected',
};

/** Money in the house's currency, as the energy card says it (widgets/energy.js formatMoney). */
function moneyText(value, currency) {
  if (currency) {
    try {
      return new Intl.NumberFormat(undefined, { style: 'currency', currency }).format(value);
    } catch {
      /* an unknown currency code: the bare number */
    }
  }
  return value.toFixed(2);
}

/** A sensor's reading: a number with its unit (one decimal at most), else its state in words. */
function sensorValue(s, entityId = '') {
  if (!s || s.state === 'unavailable' || s.state === 'unknown') return { value: '—' };
  const id = String(entityId || s.entity_id || '');
  if (id.startsWith('binary_sensor.')) {
    const words = BINARY_WORDS[s.attributes?.device_class] ?? 'on';
    const on = s.state === 'on';
    return {
      value: tr(`tiles.binary.${words}.${on ? 'on' : 'off'}`),
      // Quiet until it matters: water on the floor, smoke, a fault.
      attention: on && ALARMING_CLASSES.has(s.attributes?.device_class),
    };
  }
  const n = Number(s.state);
  if (s.state !== '' && Number.isFinite(n)) {
    const unit = s.attributes?.unit_of_measurement;
    const shown = Math.abs(n) >= 100 ? Math.round(n) : Math.round(n * 10) / 10;
    return { value: String(shown), unit: unit ? (unit.startsWith('°') || unit === '%' ? unit : ` ${unit}`) : undefined };
  }
  return { value: isolate(stateWords(s)) };
}

/**
 * A scene or open link tile's live status (`status_entity`): a small icon and
 * a few words from another entity, in place of the static value. A weather
 * entity shows its condition icon and temperature; any other entity its value,
 * with the tile's own icon. Compact: the tile still opens what its own control
 * opens.
 */
function statusValue(tile, s, entityId, fallback = '—') {
  const compact = true;
  const own = tile.icon ?? TILE_ICON[tile.kind] ?? 'sensor';
  if (!s || s.state === 'unavailable' || s.state === 'unknown') return { value: fallback, compact, icon: own };
  if (String(entityId).startsWith('weather.')) {
    const temp = s.attributes?.temperature;
    const value = temp !== undefined && temp !== null && Number.isFinite(Number(temp)) ? `${Math.round(temp)}°` : '';
    return { value, weather: s.state, compact };
  }
  const said = sensorValue(s, entityId);
  // A compact line keeps the level, not the long aside ("Låg (gräs, gråbo)" -> "Låg").
  const value = String(said.value ?? '').replace(/\s*\([^)]*\)\s*$/, '');
  return { value, unit: said.unit, compact, icon: own };
}

/** How long a speaker tile that was playing waits before it says the music stopped. */
const MEDIA_GAP_MS = 12_000;

/** How long a tile's "only show when..." must say no before the tile goes (#121).
 *  Showing is at once; going waits, so a motion sensor blinking off between
 *  two movements does not make the row jump. A closed time window is at once. */
export const HIDE_HOLD_MS = 60_000;

const SIZED = new Set(['s', 'l']);

/** How long after the tile marks a pet fed a second tap takes it back (#136). */
export const PET_UNDO_MS = 10_000;
/** The pets' photos a Pets fed tile shows in place of its icon. */
const PET_FACES = 3;

/** How often a board with the energy tile reads today's use again (statistics gain a row an hour). */
const ENERGY_REFRESH_MS = 5 * 60_000;
/** Energy on the screens' power now (#347) is read this often; today's use every few of them. */
const ENERGY_NOW_MS = 60_000;
const ENERGY_SUMMARY_EVERY = ENERGY_REFRESH_MS / ENERGY_NOW_MS;

/** How often a board with the Pets fed tile reads the feedings again. */
const PETS_REFRESH_MS = 3 * 60_000;
/** A feeding inside this long of the last one is asked for twice (the server's rule too). */
const FED_RECENTLY_MS = 2 * 3600_000;

/** What a tile says, from live state. */
export function tileValue(tile, states, ctx = {}) {
  const frigate = ctx.frigate ?? null;
  const ids = tile.entities ?? (tile.entity ? [tile.entity] : []);
  const list = ids.map((id) => states?.[id]).filter(Boolean);
  switch (tile.kind) {
    case 'light': {
      const on = list.filter((s) => s.state === 'on');
      if (!list.length) return { value: '—' };
      if (!on.length) return { value: tr('window.state.off') };
      const levels = on.map((s) => brightnessToPercent(s.attributes?.brightness)).filter((v) => v > 0);
      const level = levels.length ? Math.round(levels.reduce((a, b) => a + b, 0) / levels.length) : 100;
      return { value: `${level}`, unit: '%', on: true, bar: level };
    }
    case 'cover': {
      // Open by where it is, not by which way it is going: a blind being trimmed
      // reports opening, open, closing within a second, and counting the word
      // made the kitchen's "6 open" read 5, 4, 5, 6 every few minutes (recorded
      // 2026-10-28). Without a position, anything but closed counts.
      const open = list.filter((s) => {
        const at = Number(s.attributes?.current_position);
        return Number.isFinite(at) ? at > 0 : s.state !== 'closed' && s.state !== 'unavailable' && s.state !== 'unknown';
      });
      return { value: open.length ? tr('window.tile.open', { count: open.length }) : tr('window.state.closed') };
    }
    case 'media': {
      const s = list[0];
      if (!s) return { value: '—' };
      // The house's one definition of playing (core/playing.js): buffering counts.
      const phase = playerPhase(s);
      // A soundbar on the TV input reports "playing TV Audio" with the TV off as
      // much as on: say what it is, unlit, rather than music playing.
      // (Speakers only: a TV tile playing an app is its title.)
      const speaker = (ctx.speakers ?? []).includes(tile.entity);
      if (phase === 'playing' && speaker && !shareable(s)) return { value: tr('window.tile.tvSound') };
      if (phase === 'playing') return { value: isolate(s.attributes?.media_title) || tr('window.state.playing'), on: true };
      // Joined to a group led elsewhere: the leader has the title.
      // Only a speaker is "playing elsewhere": a TV tile is about its TV.
      // Music elsewhere is music that could come here: another room's TV sound
      // made the kitchen say "Living room playing" with the TV off.
      const others = !speaker ? [] : (ctx.speakers ?? []).filter((id) => id !== tile.entity && playerPhase(states?.[id]) === 'playing' && shareable(states?.[id]));
      const leader = others.find((id) => groupOf(states[id], id).includes(tile.entity));
      if (leader) return { value: isolate(states[leader].attributes?.media_title) || tr('window.state.playing'), on: true };
      const shown = others.find((id) => shareable(states[id])) ?? others[0];
      if (shown && phase !== 'paused') return { value: isolate(roomName(states[shown], shown)), unit: ` ${tr('window.tile.playing')}` };
      return { value: { paused: tr('window.state.paused'), idle: tr('window.tile.ready'), off: tr('window.state.off') }[phase] ?? '—' };
    }
    case 'climate': {
      const s = list[0];
      // A room sensor after the thermostat (`entities: [climate, sensor]`): what it is in
      // *this* room. The bedside's "Heat 70°" was the set point of a thermostat a floor
      // away; beside it now, "67° here" from the bedroom's own sensor (2026-11-02).
      const here = roomReadingOf(list.slice(1));
      const unit = here === null ? undefined : ` · ${tr('window.tile.here', { temp: here })}`;
      // "Off", the set point ("68°", a range "66–74°"), else the mode in words, never "heat_cool".
      if (!s || s.state === 'off') return { value: s ? tr('window.state.off') : '—', unit };
      return { value: setPointText(s.attributes) ?? stateWords(s), unit };
    }
    case 'fan': {
      const s = list[0];
      if (!s || s.state !== 'on') return { value: tr('window.state.off') };
      const pct = s.attributes?.percentage;
      const step = s.attributes?.percentage_step;
      return { value: pct && step ? tr('window.tile.speed', { step: Math.round(pct / step) }) : tr('window.state.on'), on: true };
    }
    case 'timer': {
      const s = list[0];
      if (!s || s.state === 'idle') return { value: tr('window.tile.start') };
      // Counted from when it finishes, as the timer's sheet does: Home
      // Assistant's `remaining` is the duration it started with and does not
      // move, so the kitchen's tile said 01:00 for the whole minute while its
      // sheet counted down (2026-11-27). The tile repaints every second while
      // one runs (installTiles).
      const secs = remainingSeconds(s, ctx.now ?? Date.now());
      const remaining = secs === null ? '' : clockText(secs);
      return { value: s.state === 'paused' ? tr('window.tile.paused', { time: remaining }) : remaining || tr('tiles.appliance.running'), on: true, ticking: s.state === 'active' };
    }
    case 'camera':
      // Refreshed every fifteen seconds (ctx.snapTick): a fixed URL is a
      // picture the browser keeps — the front door showed 9 AM at 9 PM.
      return { value: tr('window.tile.live'), image: frigate && tile.camera ? snapshotFor(frigate, tile.camera, ctx.snapTick) : null };
    case 'packages': {
      // Packages (#348, backend deliveries/): one at the door lights the tile
      // (a tap opens its camera, window-open.js) with its picture (#372:
      // Frigate's of the package, else the camera's latest, new each tick),
      // else today's count, else what was delivered; "—" until the first read.
      // A screen that may not see the cameras is sent neither (the server's
      // `without_camera`).
      const view = ctx.packages ?? getPackages();
      if (!view?.on) return { value: '—' };
      if (view.porch) return { value: tr('packages.tile.porch'), on: true, attention: true, image: porchPicture(view.porch, ctx.snapTick) };
      const today = Number(view.today);
      const delivered = Number(view.delivered_count) || 0;
      if (Number.isFinite(today) && today > delivered) return { value: tr('packages.tile.coming', { count: today - delivered }), on: true };
      if (delivered > 0) return { value: tr('packages.tile.delivered', { count: delivered }) };
      const onTheWay = Number(view.on_the_way);
      if (Number.isFinite(onTheWay) && onTheWay > 0) return { value: tr('packages.tile.onTheWay', { count: onTheWay }) };
      return { value: tr('packages.tile.none') };
    }
    case 'pets': {
      // Pets fed (#157): the house's pets and today's feedings (chores/), as
      // the face last read them (`ctx.pets`); null until the first read.
      const pets = ctx.pets;
      if (!Array.isArray(pets)) return { value: '—' };
      if (!pets.length) return { value: tr('pets.tile.none') };
      const now = new Date(ctx.now ?? Date.now());
      const meals = pets.map((pet) => petMeal(pet, now));
      // Their photos (#136), from People, in place of the bowl; none without one.
      const faces = pets.filter((pet) => pet.photo_url).slice(0, PET_FACES)
        .map((pet) => ({ url: pet.photo_url, crop: pet.crop ?? null }));
      const withFaces = (value) => (faces.length ? { ...value, faces } : value);
      if (pets.length > 1) {
        const fed = meals.filter((meal) => meal.fed).length;
        return withFaces({ value: tr('pets.tile.count', { fed, count: pets.length }), on: fed === pets.length });
      }
      const [meal] = meals;
      if (meal.fed) {
        const by = meal.last.by_name ? ` · ${isolate(meal.last.by_name)}` : undefined;
        return withFaces({ value: tr('pets.tile.fed', { time: formatTime(new Date(meal.last.at)) }), unit: by, on: true });
      }
      if (meal.waiting && meal.next) {
        const [h, m] = meal.next.split(':').map(Number);
        return withFaces({ value: tr('pets.tile.next', { time: formatTime(new Date(2000, 0, 1, h, m)) }) });
      }
      return withFaces({ value: tr('pets.tile.notFed') });
    }
    case 'sensor':
      return sensorValue(list[0], ids[0]);
    case 'switch': {
      const s = list[0];
      if (!s) return { value: '—' };
      return { value: stateWords(s), on: s.state === 'on' };
    }
    case 'lock': {
      const s = list[0];
      if (!s) return { value: '—' };
      // Quiet while locked; a door left unlocked, open or stuck is worth a look.
      return { value: stateWords(s), attention: lockNeedsLook(s.state) };
    }
    case 'power': {
      const said = powerText(watts(list[0]));
      return said ? { ...said, on: watts(list[0]) > 0 } : { value: '—' };
    }
    case 'appliance': {
      const { phase, since } = appliancePhase(tile, list[0], ctx.memory ?? {}, ctx.now ?? Date.now());
      if (phase === 'unknown') return { value: '—' };
      if (phase === 'running') return { value: tr('tiles.appliance.running'), on: true };
      if (phase === 'done') {
        // The one moment this tile asks for a look: it finished.
        return { value: tr('tiles.appliance.done'), unit: since ? ` · ${formatTime(new Date(since))}` : undefined, attention: true, done: true };
      }
      return { value: tr('tiles.appliance.idle') };
    }
    case 'vacuum': {
      const s = list[0];
      if (!s) return { value: '—' };
      return { value: stateWords(s), on: s.state === 'cleaning' || s.state === 'returning', attention: s.state === 'error' };
    }
    case 'alarm': {
      const s = list[0];
      if (!s) return { value: '—' };
      return { value: stateWords(s), on: String(s.state).startsWith('armed'), attention: ALARM_LOUD.has(s.state) };
    }
    case 'energy': {
      // Energy on the screens (#347), when it is on: the house's power now.
      const now = energyTileValue(ctx.energyNow);
      if (now) return now;
      // Today's use (Home Assistant's energy dashboard), as the face last read it.
      const summary = ctx.energy;
      if (summary === undefined || summary === null) return { value: '—' };
      if (!summary.configured) return { value: tr('tiles.energy.none') };
      const used = Number(summary.consumption?.today);
      if (summary.consumption?.today === null || !Number.isFinite(used)) return { value: '—' };
      // The same figure as the energy card (widgets/energy.js): kWh, and the cost only where it is known.
      const cost = Number(summary.cost?.today);
      const money = summary.cost && Number.isFinite(cost) ? moneyText(cost, summary.cost.currency) : null;
      return { value: String(used >= 100 ? Math.round(used) : Math.round(used * 10) / 10), unit: ` ${summary.consumption.unit ?? 'kWh'}${money ? ` · ${money}` : ''}` };
    }
    case 'wifi':
      // The guests' Wi-Fi (#351): a tap opens its card with the code.
      return { value: tr('wifi.tile') };
    case 'live_tv':
      // Tunarr's channels (#310), as the face last read them (window-live-tv.js).
      return ctx.liveTv?.tile ?? { value: '—' };
    case 'scene':
      if (tile.status_entity) return statusValue(tile, states?.[tile.status_entity], tile.status_entity);
      return { value: tile.value ?? tr('window.tile.set') };
    case 'list': {
      // What is still to do on it: the list's state, as Home Assistant counts it
      // ("unavailable" is no number). At none, a list nobody ever used and one
      // all ticked off read the same there, so the words are true of both (#332).
      const open = Number(list[0]?.state ?? NaN);
      return { value: Number.isFinite(open) ? (open ? tr('window.tile.open', { count: open }) : tr('window.tile.listEmpty')) : '—' };
    }
    case 'page':
      return { value: tile.value ?? tr('window.tile.openPage') };
    case 'open': {
      const fallback = tile.value ?? tr('window.tile.openPage');
      if (tile.status_entity) return statusValue(tile, states?.[tile.status_entity], tile.status_entity, fallback);
      return { value: fallback };
    }
    case 'messages': {
      // How many messages wait for this screen (window-messages.js).
      const count = Number(ctx.messages) || 0;
      return { value: count ? String(count) : tr('window.tile.messagesNone') };
    }
    case 'setup':
      // Something the house has not set up yet: its tap says where.
      return { value: tr('window.tile.notSetUp') };
    default: {
      return { value: stateWords(list[0]) };
    }
  }
}

/**
 * The pets' round photos in a tile's label, in place of its icon (#136): drawn
 * again only when the photos change; none puts the icon back. A photo that
 * fails to load is left out.
 */
export function paintTileFaces(label, faces) {
  const list = Array.isArray(faces) ? faces : [];
  const key = list.map((face) => face.url).join('|');
  if ((label.dataset.faces ?? '') === key) return;
  label.dataset.faces = key;
  label.querySelector('.hd-win__tile-faces')?.remove();
  label.classList.toggle('has-faces', Boolean(list.length));
  if (!list.length) return;
  const row = el('span', {
    class: 'hd-win__tile-faces',
    attrs: { 'aria-hidden': 'true' },
    children: list.map((face) => el('span', {
      class: 'hd-win__tile-face',
      children: [el('img', {
        // At the size a tile's label draws it, not as uploaded.
        attrs: { alt: '', decoding: 'async', ...sizedPicture(face.url, 48, face) },
        style: avatarStyle(face),
        on: { error: (event) => event.target.parentElement?.remove() },
      })],
    })),
  });
  label.prepend(row);
}

/** One tile: its icon and label, its value, its bar (a phone's Quick grid builds them too).
 *  A tile that needs Home Assistant carries its reason line and its gate
 *  (window-away.js): the caller paints `gate` with the tile, and `say` is where
 *  a press on a grayed tile says why. */
/** The icon a tile wears: its own, else its kind's. */
export const usualIcon = (tile) => tile.icon ?? (isTvTile(tile) ? 'mediaPlayer' : TILE_ICON[tile.kind] ?? TILE_ICON.entity);

export function tileButton(tile, onClick, extraClass = null, say = null, onHold = null) {
  const iconName = usualIcon(tile);
  // Press and hold (#307): the tile's own menu (window-tile-icon.js), and the
  // click the lift makes is not a press. A finger that moves is a swipe.
  let hold = 0;
  let at;
  let held;
  const letGo = () => { clearTimeout(hold); hold = 0; };
  const grab = () => { letGo(); held = true; onHold(); };
  const holding = onHold ? {
    pointerdown: (e) => { held = false; letGo(); at = [e.clientX, e.clientY]; hold = setTimeout(grab, 600); },
    pointermove: (e) => { if (hold && Math.hypot(e.clientX - at[0], e.clientY - at[1]) > 12) letGo(); },
    pointerup: letGo,
    pointercancel: letGo,
    contextmenu: (e) => { e.preventDefault(); if (!held) grab(); },
  } : {};
  const name = el('span', { text: tile.label ?? '', attrs: { ...NAME } });
  const label = el('div', { class: 'hd-win__tile-label', children: [glyph(iconName), name] });
  const value = el('div', { class: 'hd-win__tile-value' });
  const bar = el('div', { class: 'hd-win__tile-bar' });
  const why = awayReason();
  let gate = null;
  const node = el('button', {
    class: ['hd-win__tile', `hd-win__tile--${tile.kind}`, extraClass],
    attrs: { type: 'button', 'data-control': '' },
    children: [label, value, why, bar, levelViz()],
    on: {
      ...holding,
      click: (event) => {
        if (held) { held = false; return; }
        // Grayed: the press is answered with the reason, and goes nowhere.
        if (gate.blocked()) say?.(awayWords());
        else onClick(event);
      },
    },
  });
  // A small tile has room for two words; the sentence is its description.
  gate = houseGate(node, { reason: why, needs: tileNeedsHouse(tile), own: true, short: tile.size === 's' });
  return { tile, node, value, bar, label, name, gate };
}

/** Said once on a screen, at its first tap on a light tile: the tap switches
 *  the lights, and their brightness is a press and hold away (#391: people
 *  never found it). Kept in the browser, so each screen says it once. */
const LIGHT_HOLD_SAID = 'hf-light-hold-said';
export function sayLightHoldOnce(w) {
  try {
    const store = globalThis.localStorage;
    if (!store || store.getItem(LIGHT_HOLD_SAID)) return false;
    store.setItem(LIGHT_HOLD_SAID, '1');
  } catch {
    return false;
  }
  w.showNote?.(tr('window.note.lightHold'), 'info');
  return true;
}

/** The tiles part of a window face: `w` is the face's shared state (pages/window.js). */
export function installTiles(w) {
  const { config, root, tilesNode } = w;
  // Each tile's key (core/arrange.js): the arrangement's, else its place among the board's.
  const keys = tileKeys(config.tiles ?? []);
  // A size the board's arrangement gave it (#121, core/arrange.js): small and
  // large against the row's medium. A board with no sizes keeps the row as it was.
  const buildTile = (tile) => {
    // A custom tile (#42) is a card with a sandboxed frame, not a button.
    if (tile.kind === 'custom') {
      const made = customTile(tile, w);
      if (tile.when) Object.assign(made, { rule: tile.when, shown: null, noSince: null });
      return made;
    }
    /* A web page (#398, pages/window-web.js): a card under the tile's name that
     * says it is opening until its own chunk lands and the page loads in it. */
    if (tile.kind === 'web') {
      const body = el('div', { class: 'hd-win__web-body', children: [el('p', { class: 'hd-win__web-wait', text: tr('link.opening') })] });
      const node = el('div', {
        class: ['hd-win__tile', 'hd-win__tile--web', SIZED.has(tile.size) ? `hd-win__tile--size-${tile.size}` : null],
        attrs: { 'data-web-tile': tile.link },
        children: [el('div', { class: 'hd-win__tile-label', children: [glyph(tile.web.icon), el('span', { text: tile.label, attrs: { ...NAME } })] }), body],
      });
      const made = { tile, node, body, rule: tile.when ?? null, shown: null, noSince: null };
      made.custom = { paint: () => made.web?.paint(), destroy: () => { made.gone = true; made.web?.destroy(); } };
      import('./window-web.js').then((m) => { if (!made.gone) (made.web = m.webTile(made, w)).paint(); }, console.error);
      return made;
    }
    // The tap a swipe to another page ends on is not a press (window-pages.js),
    // even on a tile the page turn has already taken off the glass.
    // An icon changed on a screen (#307): this screen's, else the board's for all.
    const key = tile.key ?? keys[(config.tiles ?? []).indexOf(tile)];
    const icon = w.live?.dashboard?.tile_icons?.[key];
    const shown = icon ? { ...tile, icon } : tile;
    // Press and hold: the tile's own menu (#307); a light tile's is its lights'
    // brightness, Change icon at its foot (#332: a tap switches them).
    const icons = key && (() => extras.load().then((m) => m.openTileIcons(w, built, key, tile), console.error));
    const hold = tile.kind === 'light'
      ? () => w.openSheet({ tile, changeIcon: icons && w.live?.panelId && w.live.mayChange?.() !== false ? icons : null })
      : key && (() => extras.load().then((m) => m.openTileMenu(w, built, key, tile), console.error));
    const built = tileButton(shown, () => {
      if (w.justSwiped?.()) return;
      w.activate(tile);
      if (tile.kind === 'light') sayLightHoldOnce(w);
    }, SIZED.has(tile.size) ? `hd-win__tile--size-${tile.size}` : null,
      (text) => w.showNote?.(text, 'info'), hold);
    if (tile.when) Object.assign(built, { rule: tile.when, shown: null, noSince: null });
    return built;
  };
  // A tile whose feature the house switched off is not drawn (core/features.js).
  const allowed = (config.tiles ?? []).filter(tileAllowed);
  /* A row a page (core/arrange.js paginate): the tiles past the first row go to
   * a second page, reached by a swipe or the arrow keys (window-pages.js). A
   * board of six tiles or fewer is one page, drawn as it always was. */
  const rowPages = (list) => paginate(list.slice(0, BOARD_TILES).map((tile) => buildTile(tile)).map((t) => ({ page: t.tile.page, t })))
    .map((page) => page.map((item) => item.t));
  /* Named pages (#305, core/named-pages.js): Home, Cameras, Kids, each with its
   * own tiles and each paged a row at a time like a board. None: one section,
   * the board's tiles, as before. A phone's face draws the tiles its own way. */
  w.named = namedPagesOf(w.live?.dashboard?.named_pages);
  w.sections = w.named
    ? sortOntoPages(allowed, w.named).map((list, index) => ({ ...w.named.pages[index], pages: rowPages(list) }))
    : [{ pages: rowPages(allowed) }];
  /* Links shown as a page of the board (#398, pages/window-web.js), after its
   * named pages; a board without any gets tabs, its tiles on Home. */
  const webPages = linksOf(w.live?.dashboard).filter((link) => link.show === 'page');
  if (webPages.length) {
    if (!w.named) {
      w.named = { nav: 'tabs', pages: [] };
      Object.assign(w.sections[0], { id: 'home', name: tr('tiles.namedPages.home'), icon: 'home' });
    }
    w.sections.push(...webPages.map((link) => ({ id: `link-${link.id}`, name: link.label, icon: null, web: link, pages: [[]] })));
  }
  w.section = 0;
  w.pages = w.sections[0].pages;
  w.roomTiles = w.sections.flatMap((section) => section.pages.flat());
  w.handTiles = (config.handheld?.tiles ?? []).filter((tile) => tileAllowed(tile) && tile.kind !== 'custom').slice(0, 8).map((tile) => buildTile(tile));
  w.tiles = w.roomTiles;
  w.page = 0;
  /** The tiles on the glass now: the dock's off it, else the page shown. */
  w.pageTiles = () => (w.tiles === w.handTiles ? w.handTiles : (w.pages[w.page] ?? []));
  const sized = () => w.pageTiles().some((t) => SIZED.has(t.tile.size));
  tilesNode.classList.toggle('is-sized', sized());
  // A rule with a time window is decided again on the minute (pages/window.js).
  w.timedTiles = [...w.roomTiles, ...w.handTiles].some((t) => hasTime(t.rule));
  /* "Only show when..." (#121): decided before the first paint, from the
   * states the face mounts with, so a tile a rule hides is never drawn and
   * then taken away. Undecided (its entity missing or unavailable, as while
   * Home Assistant restarts) keeps what the tile showed; first time, it shows. */
  function applyRules(list, states, now = new Date()) {
    let wait = Infinity;
    for (const t of list) {
      if (!t.rule) continue;
      const said = decide(t.rule, states, now);
      let show = said === null ? (t.shown ?? true) : said;
      if (show || t.shown === null || outsideTime(t.rule, now)) t.noSince = null;
      else if (t.shown) {
        t.noSince ??= Date.now();
        const left = HIDE_HOLD_MS - (Date.now() - t.noSince);
        if (left > 0) {
          show = true;
          wait = Math.min(wait, left);
        }
      }
      if (t.shown !== show) {
        t.shown = show;
        t.node.hidden = !show;
      }
    }
    clearTimeout(w.ruleTimer);
    if (wait !== Infinity) w.ruleTimer = setTimeout(() => paintTiles(w.live.states), wait + 50);
  }
  /* A phone-sized glass draws the tiles two to a row and gives one left alone
   * at the end the whole row (pages/pocket.css `is-odd-out`). Counted among the
   * tiles that show: a tile a rule hides takes no place (#149), and a large
   * tile is a row of its own. */
  function markOdd(list) {
    let alone = null;
    let column = 0;
    for (const t of list) {
      if (t.node.hidden) continue;
      if (t.tile.size === 'l') {
        alone = null;
        column = 0;
      } else {
        alone = column === 0 ? t : null;
        column = 1 - column;
      }
    }
    for (const t of list) t.node.classList.toggle('is-odd-out', t === alone);
  }
  applyRules([...w.roomTiles, ...w.handTiles], w.live?.states ?? {});
  for (const section of w.sections) for (const page of section.pages) markOdd(page);
  markOdd(w.handTiles);

  /* On a room's own board its tiles say "TV" and "Lights", not "Living Room
   * TV" (window-names.js, issue 331). The rooms come with the hello, after a
   * cached first paint, and a remount for the same board keeps this face: so
   * named again whenever the areas it was named from change. */
  let namedFrom;
  function nameTiles() {
    const registry = w.live?.registry ?? null;
    if (registry === namedFrom) return;
    namedFrom = registry;
    const areaOf = (id) => registry?.[id]?.area_name ?? null;
    for (const list of [w.roomTiles, w.handTiles]) {
      const named = list.filter((t) => t.name);
      const names = tileNames(named.map((t) => t.tile), areaOf);
      named.forEach((t, index) => {
        if (t.name.textContent !== names[index]) t.name.textContent = names[index];
      });
    }
  }
  nameTiles();


  function paintHandheld(states) {
    const entity = idOf(config.handheld);
    // The tablet app's own word on its charger first (`ownPlugged`): at once,
    // and without Home Assistant. The entity is for a tablet that cannot say
    // (Fully), or a board that names another sensor.
    const own = ownPlugged();
    const unplugged = own !== undefined ? !own : Boolean(entity && states?.[entity]?.state === 'off');
    const off = Boolean(w.handTiles.length && unplugged);
    root.classList.toggle('is-handheld', off);
    w.tiles = off ? w.handTiles : w.roomTiles;
  }

  function paintTiles(states) {
    nameTiles();
    // Only the page on the glass: a camera on page two takes no pictures while nobody can see it.
    const shown = w.pageTiles();
    applyRules(shown, states);
    markOdd(shown);
    for (const t of shown) {
      // A custom tile hears of its own entities through its bridge, and draws itself.
      if (t.custom) {
        t.custom.paint(states);
        continue;
      }
      // Home Assistant away: grayed, with why (window-away.js); back by itself.
      t.gate.paint();
      // An appliance's memory (it ran, it finished, somebody tapped "Done") outlives a reload.
      const appliance = t.tile.kind === 'appliance' ? t.tile.entity : null;
      t.memory ??= appliance ? keptMemory(appliance) : {};
      const v = holdThroughGap(t, tileValue(t.tile, states, { frigate: w.live.frigate, speakers: w.speakers(), snapTick: w.snapTick, pets: w.pets, energy: w.energy, energyNow: w.energyNow, liveTv: w.liveTv, memory: t.memory, messages: w.messageEntries?.().length ?? 0 }));
      if (appliance) keepMemory(appliance, t.memory);
      // Quiet until it matters: a washer that finished, a door left unlocked, the alarm going off.
      t.node.classList.toggle('is-attention', Boolean(v.attention));
      t.done = Boolean(v.done);
      t.ticking = Boolean(v.ticking);
      const lead = v.compact ? (v.weather !== undefined ? `wx:${v.weather}` : `ic:${v.icon ?? ''}`) : '';
      if (t.last !== `${lead}|${v.value}|${v.unit ?? ''}`) {
        t.last = `${lead}|${v.value}|${v.unit ?? ''}`;
        t.value.classList.toggle('is-status', Boolean(v.compact));
        if (v.compact) {
          const iconNode = v.weather !== undefined ? weatherIcon(v.weather, { size: 16 }) : glyph(v.icon ?? 'sensor');
          const text = `${v.value}${v.unit ?? ''}`;
          t.value.replaceChildren(el('span', { class: 'hd-win__tile-status', children: [iconNode, ...(text ? [el('span', { text })] : [])] }));
        } else {
          t.value.replaceChildren(el('span', { text: v.value }), ...(v.unit ? [el('small', { text: v.unit })] : []));
        }
      }
      t.node.classList.toggle('is-on', Boolean(v.on));
      if ((t.tile.kind === 'scene' || t.tile.kind === 'open') && t.tile.status_entity) t.node.classList.toggle('hd-win__tile--status', Boolean(v.compact));
      if (t.tile.kind === 'pets') paintTileFaces(t.label, v.faces);
      // The Sports tile (#306) words itself, once its part is in (./window-sports.js).
      w.paintSports?.(t);
      const width = v.bar ? `${v.bar}%` : '0';
      if (t.bar.style.width !== width) {
        t.bar.style.width = width;
        // The same level for a theme's ring or dial (window-viz.js).
        t.node.style.setProperty('--hd-win-level', String((v.bar || 0) / 100));
        t.node.classList.toggle('has-level', Boolean(v.bar));
      }
      if (t.tile.kind === 'packages') {
        // The package's picture (#372) comes and goes with the package: gone,
        // the tile is a plain tile again.
        t.node.classList.toggle('has-picture', Boolean(v.image));
        if (!v.image && t.image) {
          t.image = null;
          t.node.style.backgroundImage = '';
          t.node.querySelectorAll(':scope > .hd-still-fade').forEach((layer) => layer.remove());
          if (t.objectUrl) {
            releaseStill(t.objectUrl);
            URL.revokeObjectURL(t.objectUrl);
            t.objectUrl = null;
          }
          markStale(t.node, null);
        }
      }
      if (v.image && t.image !== v.image) {
        // Decoded off-screen first: swapping a background to a URL still
        // loading blanks the tile until it lands — a blink every refresh.
        // Fetched, not set as a URL: the answer says when the picture was
        // taken when it is an old copy (core/snapshot.js), and the tile says so.
        t.image = v.image;
        const want = v.image;
        /* Nothing on the tile yet (a board just mounted, a page just loaded):
         * the still this panel already holds, else the service worker's last
         * one, at once; the fresh one cross-fades over it when it comes. An
         * empty tile waited ~300-500 ms for the camera (uiqa crawl, 2026-11-27). */
        if (!t.node.style.backgroundImage) {
          const held = heldStill(want);
          if (held) {
            paintStill(t.node, held, { instant: true });
            // How old it is, in the same frame as the picture (not a fetch later).
            const taken = heldStillTaken(want);
            if (Number.isFinite(taken)) t.shownAt = taken;
            markStale(t.node, heldStillStale(want));
          } else {
            cachedStill(want).then((copy) => {
              if (!copy || t.image !== want || t.node.style.backgroundImage) return;
              paintStill(t.node, copy.src);
              t.shownAt = copy.stale ?? Date.now();
              markStale(t.node, copy.stale);
            });
          }
        }
        loadSnapshot(want).then(({ src, stale }) => {
          if (t.image !== want) {
            URL.revokeObjectURL(src);
            return;
          }
          /* Decoded, not merely loaded, before it is drawn (MOT-9): `onload`
           * let the cross-fade start on a picture still being decoded. */
          const next = new Image();
          next.src = src;
          decodeWithin(next).then(() => {
            if (t.image !== want) {
              URL.revokeObjectURL(src);
              return;
            }
            const old = t.objectUrl;
            t.objectUrl = src;
            // When this picture was taken: now, or the old copy's own time.
            t.shownAt = stale ?? Date.now();
            paintStill(t.node, src);
            holdStill(want, src, { taken: t.shownAt });
            if (old) {
              releaseStill(old);
              URL.revokeObjectURL(old);
            }
            markStale(t.node, stale);
          }, () => {
            // A picture that does not decode: the one shown stays.
            URL.revokeObjectURL(src);
          });
        }, () => {
          // No picture: the last one stays, said to be old, while it is
          // recent; after that the tile says the camera is not answering
          // rather than showing an old still as live (core/snapshot.js).
          if (t.image !== want) return;
          if (markNoPicture(t.node, t.objectUrl ? t.shownAt : NaN) && t.objectUrl) {
            releaseStill(t.objectUrl);
            URL.revokeObjectURL(t.objectUrl);
            t.objectUrl = null;
            t.shownAt = null;
          }
        });
      }
    }
    // A running timer counts down on the tile: one repaint a second while any runs.
    clearTimeout(w.tileTick);
    if (shown.some((t) => t.tile.kind === 'timer' && t.ticking)) {
      w.tileTick = setTimeout(() => paintTiles(w.live.states), 1000 - (Date.now() % 1000) + 20);
    }
    // The set only changes on and off the dock and with the page; never re-insert the same nodes.
    if (w.changed('tiles', w.tiles === w.handTiles ? 'hand' : `room:${w.section}:${w.page}`)) {
      tilesNode.replaceChildren(...shown.map((t) => t.node));
      tilesNode.classList.toggle('is-sized', sized());
      // A web page off the glass now lets its site go (#398, window-web.js).
      for (const t of w.roomTiles) t.web?.paint();
    }
  }

  /* Music going quiet for a moment is not music stopping. The living room's
   * speaker drops to idle for five seconds every ten minutes on its own
   * (recorded 2026-10-28), and between tracks players do the same, so the
   * speaker tile flipped "Living room playing" -> "Ready" -> back. A tile that
   * was playing keeps saying so until the quiet has lasted MEDIA_GAP_MS. */
  function holdThroughGap(t, v) {
    if (t.tile.kind !== 'media') return v;
    const playing = Boolean(v.on) || v.unit === ' playing';
    if (playing) {
      t.playing = v;
      t.quietSince = null;
      return v;
    }
    if (!t.playing) return v;
    const now = Date.now();
    t.quietSince ??= now;
    if (now - t.quietSince >= MEDIA_GAP_MS) {
      t.playing = null;
      return v;
    }
    clearTimeout(t.gapTimer);
    t.gapTimer = setTimeout(() => paintTiles(w.live.states), MEDIA_GAP_MS - (now - t.quietSince) + 50);
    return t.playing;
  }

  /* Pets fed (#157): a board with the tile reads the pets and today's
   * feedings from the chores (the same answer the chores sheet draws), on
   * mount, every few minutes and after a tap. A board without the tile asks
   * nothing. The minute's repaint (`timedTiles`) moves it on at a meal time. */
  const petsIo = w.petsIo ?? {
    today: () => getJson('/api/chores/today'),
    fed: (petId, again) => postJson(`/api/chores/pets/${encodeURIComponent(petId)}/fed`, { again }),
    undo: (petId) => postJson(`/api/chores/pets/${encodeURIComponent(petId)}/fed`, { undo: true }),
  };
  const hasPetsTile = [...w.roomTiles, ...w.handTiles].some((t) => t.tile.kind === 'pets')
    || (Array.isArray(config.phone?.quick) && config.phone.quick.some((tile) => tile?.kind === 'pets'));
  let armedPet = null;
  let armedTimer = null;
  // The pet this tile just marked fed, and until when a tap takes it back (#136).
  let undoable = null;
  // A phone draws the board's tiles in its own Quick card (window-phone.js).
  const repaintPets = () => (w.phone ? w.paintPhone?.(w.live.states) : paintTiles(w.live.states));
  async function refreshPets() {
    if (!hasPetsTile) return;
    try {
      const view = await petsIo.today();
      w.pets = Array.isArray(view?.pets) ? view.pets : [];
    } catch {
      // What was last read stays: a feeding from this morning is still true.
      w.pets ??= null;
    }
    repaintPets();
  }
  /** A press on the tile. One pet: it is fed (a second feeding soon after
   *  the last is asked for twice, as on the chores sheet), and a tap in the
   *  few seconds after takes that back (#136). Several: the chores sheet,
   *  where each has its row. */
  async function feedPets() {
    const pets = Array.isArray(w.pets) ? w.pets : [];
    if (pets.length !== 1) {
      if (pets.length) w.openPath?.('chores');
      else void refreshPets();
      return;
    }
    const [pet] = pets;
    if (undoable && undoable.id === pet.id && Date.now() < undoable.until) {
      undoable = null;
      try {
        const view = await petsIo.undo(pet.id);
        if (Array.isArray(view?.pets)) w.pets = view.pets;
        w.showNote?.(tr('pets.tile.undone', { name: pet.name }), 'info');
      } catch (error) {
        w.showNote?.(error?.message && error.status < 500 ? error.message : tr('chores.notSaved'), 'info');
      }
      repaintPets();
      return;
    }
    undoable = null;
    const last = pet.fed?.[pet.fed.length - 1];
    const recent = last && Date.now() - new Date(last.at).getTime() < FED_RECENTLY_MS;
    if (recent && armedPet !== pet.id) {
      armedPet = pet.id;
      clearTimeout(armedTimer);
      armedTimer = setTimeout(() => { armedPet = null; }, 4000);
      w.showNote?.(tr('pets.tile.again', { name: pet.name, time: formatTime(new Date(last.at)) }), 'info');
      return;
    }
    const again = armedPet === pet.id;
    armedPet = null;
    try {
      const view = await petsIo.fed(pet.id, again);
      if (Array.isArray(view?.pets)) w.pets = view.pets;
      undoable = { id: pet.id, until: Date.now() + PET_UNDO_MS };
      w.showNote?.(tr('pets.tile.marked', { name: pet.name }), 'info');
    } catch (error) {
      w.showNote?.(error?.message && error.status < 500 ? error.message : tr('chores.notSaved'), 'info');
    }
    repaintPets();
  }
  if (hasPetsTile) {
    w.timedTiles = true;
    w.petsTimer = setInterval(refreshPets, PETS_REFRESH_MS);
    void refreshPets();
  }

  /* Today's energy (the energy tile): read from Home Assistant's energy
   * dashboard on mount and every few minutes, as the energy card reads it. A
   * board without the tile asks nothing. */
  const hasEnergyTile = w.roomTiles.some((t) => t.tile.kind === 'energy');
  const energyIo = w.energyIo ?? { summary: () => getJson('/api/ha/energy/summary'), now: () => getJson('/api/energy/now') };
  /* With Energy on the screens on (#347), the power now every minute too:
   * the server answers from what it holds, and `{on: false}` when it is off,
   * after which only the five-minute read asks again. */
  let energyLooks = 0;
  async function refreshEnergy() {
    const whole = energyLooks % ENERGY_SUMMARY_EVERY === 0;
    energyLooks += 1;
    if (whole) {
      try {
        w.energy = await energyIo.summary();
      } catch {
        // The last figure stays; with none yet, the tile says nothing ("—").
        w.energy ??= null;
      }
    }
    if (typeof energyIo.now === 'function' && (whole || w.energyNow?.on)) {
      try {
        w.energyNow = await energyIo.now();
      } catch {
        w.energyNow ??= null;
      }
    }
    paintTiles(w.live.states);
  }
  if (hasEnergyTile) {
    w.energyTimer = setInterval(refreshEnergy, ENERGY_NOW_MS);
    void refreshEnergy();
  }

  // On TV now (#310): its reads come with the device sheets (window-live-tv.js), on a board with the tile.
  if (w.roomTiles.some((t) => t.tile.kind === 'live_tv')) deviceSheetsPart.load().then((m) => m.startLive(w, paintTiles), () => {});
  /* Sports (#306): only a board with the tile, in any room, hand or the
   * phone's row, loads its part, which reads the house's teams and draws the
   * tile. The start-up bundle is full, so this is the shortest check there is. */
  if (JSON.stringify(config).includes('"kind":"sports"')) import('./window-sports.js').then((part) => part.installSports(w));

  /** A press on an appliance tile that says "Done": seen, so it is quiet again. */
  function seeAppliance(tile) {
    const t = w.roomTiles.find((x) => x.tile === tile);
    if (!t?.done) return false;
    t.memory = { ...(t.memory ?? {}), seen: Date.now() };
    paintTiles(w.live.states);
    return true;
  }

  Object.assign(w, { paintHandheld, paintTiles, feedPets, refreshPets, refreshEnergy, seeAppliance });
  installPages(w);

  // A dock change repaints now, not on the next state batch.
  const onPower = () => {
    paintHandheld(w.live.states);
    paintTiles(w.live.states);
  };
  globalThis.addEventListener?.(POWER_EVENT, onPower);
  // Home Assistant going away or coming back repaints now too: with it away
  // there is no state batch to wait for.
  const stopAway = onHaAway(() => paintTiles(w.live.states));
  w.stopPower = () => {
    stopAway();
    clearTimeout(w.tileTick);
    clearTimeout(w.ruleTimer);
    clearInterval(w.petsTimer);
    clearInterval(w.energyTimer);
    clearInterval(w.liveTimer);
    w.liveWordsStop?.();
    w.stopPages?.();
    clearTimeout(armedTimer);
    globalThis.removeEventListener?.(POWER_EVENT, onPower);
  };
}

/**
 * The Homeframe tablet app says whether it is on its charger: it sets
 * `window.__hfPlugged` and raises `homeframe-power` (KioskActivity) when the
 * page loads and on every plug change. Seconds sooner than the report that
 * reaches Home Assistant (every 30 s) and back. `undefined` anywhere else.
 */
export const POWER_EVENT = 'homeframe-power';

export function ownPlugged() {
  const v = globalThis.__hfPlugged;
  return typeof v === 'boolean' ? v : undefined;
}
