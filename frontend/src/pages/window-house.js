/**
 * The house menu's own pages, in the window's language: the forecast and where
 * everyone is in window-house-sheets.js, the calendar's next two weeks in
 * window-calendar.js, both code loaded on demand (`houseSheetsPart`,
 * `calendarPart`).
 *
 * They were old board tiles hosted in a wide sheet (2026-10-28): a tile's face
 * fitted to a 600-pixel box, so a fortnight of events sat in small type under
 * an empty header and the forecast filled a third of its sheet. Rows here, the
 * same rows every other sheet uses, sized by the sheet.
 */

import { lazyPart } from '../core/lazy.js';

/* The calendar sheet (window-calendar.js) is code loaded on demand too: opened
 * by a person from the house menu, and fetched ahead in idle time (core/lazy.js),
 * so the open is the same synchronous build it was. The month view, repeating
 * events, feeds, meals and shifts (#129) outgrew the start-up budget. */
export const calendarPart = lazyPart('calendar', () => import('./window-calendar.js')
  // Its stylesheet with it: in before the first build (#327).
  .then(async (module) => { await module.styles(); return module; }));

/* The weather and people sheets (window-house-sheets.js), on demand too (#321):
 * opened by a person from the house menu, fetched ahead in idle time. */
export const houseSheetsPart = lazyPart('weather and people', () => import('./window-house-sheets.js')
  // Its words with it, in this screen's language (ondemand.json).
  .then(async (module) => { await module.ready(); return module; }));

/* The event editor (window-event.js) is code loaded on demand (issue 75): it is
 * opened by a person, from a calendar sheet, and most screens never are. Fetched
 * ahead in idle time (core/lazy.js), so a tap on an event finds it in memory. */
export const eventEditor = lazyPart('event editor', () => import('./window-event.js')
  // Its words with it, in this screen's language (the calendar catalog).
  .then(async (module) => { await module.eventWords(); return module; }));

export const DAY_MS = 86400_000;

export const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
