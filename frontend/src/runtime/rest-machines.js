/**
 * A running washer's or dryer's time left on the ambient and the photo resting
 * faces (#313): "Dryer 14 min", the window face's own countdown
 * (core/appliance-left.js) for the machines on the screen's board. Part of the
 * resting faces' chunk (./rest-faces.js), not the start-up bundle; the faces
 * repaint it on their minute.
 */

import { applianceCountdowns } from '../core/appliance-left.js';
import { keptMemory } from '../core/device-tiles.js';

/** Boards walked once each: the machine tiles they hold, anywhere in them. */
const walked = new WeakMap();

/**
 * Every appliance tile a board holds, wherever it sits (a window's tiles, its
 * phone's, a page's widget): the faces rest over any board.
 *
 * @param {object | null | undefined} board the dashboard as the screen has it
 * @returns {object[]}
 */
export function boardMachines(board) {
  if (!board || typeof board !== 'object') return [];
  const kept = walked.get(board);
  if (kept) return kept;
  const out = [];
  const seen = new Set();
  const visit = (node, depth) => {
    if (!node || typeof node !== 'object' || depth > 12 || seen.has(node)) return;
    seen.add(node);
    if (Array.isArray(node)) {
      for (const item of node) visit(item, depth + 1);
      return;
    }
    if (node.kind === 'appliance' && typeof node.entity === 'string') out.push(node);
    for (const value of Object.values(node)) visit(value, depth + 1);
  };
  visit(board, 0);
  walked.set(board, out);
  return out;
}

/**
 * The lines a resting face shows: one per running machine, soonest first, at
 * most `max`. Empty when none runs or the board has none.
 *
 * @returns {string[]}
 */
export function restCountdowns(board, states, { max = 2, now = Date.now(), memoryOf = (tile) => keptMemory(tile.entity) } = {}) {
  const machines = boardMachines(board);
  if (!machines.length) return [];
  return applianceCountdowns(machines, states ?? {}, memoryOf, now).slice(0, max).map((said) => said.text);
}
