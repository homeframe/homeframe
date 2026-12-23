/**
 * How every build that can hold the wall player bundles its ASS renderer
 * (JASSUB, #240, src/pages/wall-watch/ass-render.js): the runtime's
 * (vite.config.js), the demo site's and the UI crawl's.
 *
 * - Two of JASSUB's helpers are not shipped (`JASSUB_ALIAS`): a GPL-3.0
 *   polyfill for `requestVideoFrameCallback`, which every browser that runs
 *   the renderer has of its own, and Google font lookups a screen never
 *   makes. Each stub says why (src/pages/wall-watch/jassub-stubs/).
 * - Its worker is a module worker (JASSUB starts it so), named like the
 *   rest of the build's files (`jassubWorker`).
 */

import { resolve } from 'node:path';

const STUBS = resolve(import.meta.dirname, '../src/pages/wall-watch/jassub-stubs');

export const JASSUB_ALIAS = {
  'rvfc-polyfill': resolve(STUBS, 'no-rvfc-polyfill.js'),
  'lfa-ponyfill': resolve(STUBS, 'no-remote-fonts.js'),
};

export function jassubWorker(names = {}) {
  return { format: 'es', rollupOptions: { output: names } };
}
