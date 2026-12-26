/**
 * The window's rooms (pages/window.js): what start-up reads of them (which
 * tiles are doors, a tile's entities, the house's rooms and thermostats), and
 * the room sheets' opens. The sheets themselves (window-room-sheets.js) are
 * opened by a tap only, so they come with one thing's sheet in its chunk
 * (window-open.js `sheetsPart`, fetched ahead first, NFR-2, #327).
 */

import { idsOf } from './window-common.js';
import { isDoorCover as isDoorCoverOf } from './window-sheet-values.js';

/** The room part of a window face: `w` is the face's shared state (pages/window.js). */
export function installRooms(w) {
  const { config } = w;

  /** A garage door or gate: a door (two taps to open), never one of the blinds. */
  const isDoorCover = (id) => isDoorCoverOf(w.live.states, id);
  const tileIds = (tile) => tile.entities ?? (tile.entity ? [tile.entity] : []);
  const houseClimate = () => idsOf(config.climate) ?? w.allOf('climate');
  const houseRooms = () => (Array.isArray(config.rooms) ? config.rooms : []);

  /* The sheets, made once their code is in: at once when it is, else once it
   * lands (window-open.js `withSheets`). */
  let sheets = null;
  const later = (verb) => (...args) => w.withSheets((module) => {
    sheets ??= module.roomSheets(w);
    sheets[verb](...args);
  });

  Object.assign(w, {
    isDoorCover,
    tileIds,
    houseClimate,
    houseRooms,
    /** The lights and blinds on the glass now, from a light or blind tile. */
    openSheet: later('openSheet'),
    /** Heating and cooling. */
    openClimate: later('openClimate'),
    /** One room of the house menu. */
    openRoom: later('openRoom'),
  });
}
