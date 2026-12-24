/**
 * The clock faces' loader (#308), itself loaded on demand by screensaver.js
 * (`loadClockFace`): each face its own chunk, fetched the first time a screen
 * rests on it, with the faces' stylesheet (../clock-faces.css). And the one
 * way a face is put up: painted now, then once a minute on the boundary,
 * with every other clock on the wall (core/minute.js).
 */

import sheetUrl from '../clock-faces.css?url';
import { lazySheet } from '../../core/lazy.js';
import { everyMinute } from '../../core/minute.js';
import { settleRepaint } from '../../core/motion.js';

const FACES = {
  big: () => import('./big.js'),
  analog: () => import('./analog.js'),
  word: () => import('./word.js'),
  flip: () => import('./flip.js'),
  night: () => import('./night.js'),
};
const modules = new Map();
const pending = new Map();

/** A face's module once it is in, else null. */
export const loaded = (face) => modules.get(face) ?? null;

/** A face's module with the stylesheet; one fetch each, forgotten if it fails. */
export function load(face) {
  if (!pending.has(face)) {
    pending.set(face, Promise.all([FACES[face](), lazySheet(sheetUrl)]).then(([module]) => {
      modules.set(face, module);
      return module;
    }, (error) => {
      pending.delete(face);
      throw error;
    }));
  }
  return pending.get(face);
}

/** A face built and painted, turning on the minute: its node, and what stops it. */
export function start(module) {
  const face = module.build();
  const paint = () => {
    face.paint(new Date());
    // The minute's repaint must reach every swapchain buffer, or the last
    // digit alternates old/new on the Pi's stale-buffer class (core/motion.js).
    settleRepaint(face.turning ?? face.node);
  };
  paint();
  return { node: face.node, stop: everyMinute(paint) };
}
