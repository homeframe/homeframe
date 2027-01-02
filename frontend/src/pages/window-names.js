/**
 * Tile names on a room's own board (issue 331): the room is already the
 * board, so its tiles say "TV", "Speaker" and "Lights", the way the room
 * sheets name their rows (window-room-sheets.js). A first-time user saw three
 * tiles in the demo's living room read "Living Room …" at 1280 x 800 and
 * "Livin…" at 800 x 600: the names were cut to the one part every tile shared.
 *
 * Which room a board is for comes from Home Assistant's areas (the hello's
 * `areas`, entity id to area name): the area most of the board's tiles are in.
 * A board of many rooms (the house board) has no such area, and keeps every
 * name whole. A name is shortened only when what is left is a name of its
 * own: never to nothing ("Living Room" alone), and never to a name another
 * tile on the board already has.
 */

import { t } from '../core/i18n.js';

/**
 * The names Homeframe itself gives a new board's tiles (backend
 * core/window_plan.py, core/starter.py, api/window.py), in English as the board
 * stores them: said in the screen's language (#332: a German screen read
 * "Heat" and "On TV now"). A name a person typed is theirs, in any language.
 */
const OWN_NAMES = {
  lights: 'lights', blinds: 'blinds', heat: 'heat', tv: 'tv', speaker: 'speaker', 'on tv now': 'liveTv',
  garage: 'garage', fan: 'fan', vacuum: 'vacuum', timer: 'timer',
  // A first board without Home Assistant (core/starter.py standalone_tiles).
  'shopping list': 'shopping', messages: 'messages', weather: 'weather', calendar: 'calendar', photos: 'photos',
};

/** `name` in the screen's language where it is one Homeframe gave, else as it is. */
export function ownName(name) {
  const id = typeof name === 'string' ? OWN_NAMES[name.trim().toLocaleLowerCase('en-US')] : undefined;
  return id ? t(`window.tileName.${id}`) : name;
}

/** What may stand between the room's name and the rest: "Living Room - TV", "Kitchen: lights". */
const JOIN = /^[\s\-\u2013\u2014:\u00b7,]+/;

/** The entity ids a tile stands for. */
function idsOf(tile) {
  return [tile?.entity, ...(Array.isArray(tile?.entities) ? tile.entities : [])].filter((id) => typeof id === 'string' && id);
}

/**
 * The room a board's tiles belong to: the area of more than half of the tiles
 * that are in one area, or null. A tile whose devices are in several areas, or
 * in none Home Assistant knows, says nothing either way.
 */
export function boardRoom(tiles, areaOf) {
  const counts = new Map();
  let placed = 0;
  for (const tile of tiles ?? []) {
    const areas = new Set(idsOf(tile).map((id) => areaOf(id)).filter(Boolean));
    if (areas.size !== 1) continue;
    placed += 1;
    const [area] = areas;
    counts.set(area, (counts.get(area) ?? 0) + 1);
  }
  let best = null;
  let most = 0;
  for (const [area, count] of counts) {
    if (count > most) {
      best = area;
      most = count;
    }
  }
  return best && most * 2 > placed ? best : null;
}

/**
 * `label` without `room` in front: "Living Room TV" is "TV", "Living Room
 * lights" is "Lights". Whole words only ("Kitchenette" is not the Kitchen's),
 * and the whole label where nothing would be left.
 */
export function withoutRoom(label, room) {
  if (typeof label !== 'string' || !label || !room) return label;
  if (label.slice(0, room.length).toLocaleLowerCase() !== room.toLocaleLowerCase()) return label;
  const rest = label.slice(room.length);
  if (!JOIN.test(rest)) return label;
  const bare = rest.replace(JOIN, '').trim();
  return bare ? bare.charAt(0).toLocaleUpperCase() + bare.slice(1) : label;
}

/**
 * Each tile's name on the board, in the tiles' order: without the board's room
 * where that leaves a name no other tile has, else the tile's own label.
 * `areaOf(entityId)` is the entity's area name, or null.
 */
export function tileNames(tiles, areaOf) {
  const list = tiles ?? [];
  const whole = list.map((tile) => tile?.label ?? '');
  const room = boardRoom(list, areaOf);
  if (!room) return whole.map(ownName);
  const short = whole.map((label) => withoutRoom(label, room));
  const key = (text) => text.toLocaleLowerCase();
  const said = new Map();
  for (const name of short) said.set(key(name), (said.get(key(name)) ?? 0) + 1);
  // "Living Room Lamp" beside a "Lamp" of its own: both keep what tells them apart.
  return short.map((name, index) => ownName(name !== whole[index] && said.get(key(name)) > 1 ? whole[index] : name));
}
