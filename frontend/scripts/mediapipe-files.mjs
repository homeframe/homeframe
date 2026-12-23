/**
 * MediaPipe's Gesture Recognizer for a wall screen's hand gestures (#241,
 * src/runtime/gestures.js), served by this server beside the runtime: never
 * a CDN (a screen looks for hands with no internet, and its pictures never
 * leave it), and never in the bundle (the page fetches it only when gestures
 * are on: scripts/check-bundle-budget.mjs leaves `assets/vendor/` out).
 *
 * Copied as they are into `assets/vendor/mediapipe/` after the build:
 *
 *   - from the npm package (@mediapipe/tasks-vision, Apache-2.0): its ES
 *     module, the WebAssembly runtime and its loader, LICENSE and NOTICE;
 *   - the model, `gesture_recognizer.task` (Apache-2.0, Google's), the
 *     same file the tablet app ships (tv-app/tablet/src/main/assets).
 *
 * And `version.json`, `{key}`: the package's version and the model's hash,
 * the name of the service worker's cache for these files (backend
 * api/service_worker.py), so a deploy that changes neither downloads nothing.
 *
 * A file missing is an error: a build without it would serve a screen that
 * turns gestures on and then sees nothing.
 */

import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const HERE = resolve(import.meta.dirname, '..');
export const VENDOR_DIR = 'assets/vendor/mediapipe';
const PACKAGE = join(HERE, 'node_modules/@mediapipe/tasks-vision');
const MODEL = resolve(HERE, '../tv-app/tablet/src/main/assets/gesture_recognizer.task');

/** [from, to] pairs, `to` relative to the vendor folder. */
export function mediapipeSources(pkg = PACKAGE, model = MODEL) {
  return [
    [join(pkg, 'vision_bundle.mjs'), 'vision_bundle.mjs'],
    [join(pkg, 'wasm/vision_wasm_internal.js'), 'wasm/vision_wasm_internal.js'],
    [join(pkg, 'wasm/vision_wasm_internal.wasm'), 'wasm/vision_wasm_internal.wasm'],
    [join(pkg, 'LICENSE'), 'LICENSE'],
    [join(pkg, 'NOTICE'), 'NOTICE'],
    [model, 'gesture_recognizer.task'],
  ];
}

/** The cache key: `<package version>-<first 12 of the model's sha256>`. */
export function mediapipeKey(pkg = PACKAGE, model = MODEL) {
  const version = JSON.parse(readFileSync(join(pkg, 'package.json'), 'utf8')).version;
  const hash = createHash('sha256').update(readFileSync(model)).digest('hex').slice(0, 12);
  return `${version}-${hash}`;
}

export function mediapipeFiles() {
  let outDir = null;
  return {
    name: 'homeframe-mediapipe-files',
    apply: 'build',
    configResolved(config) {
      outDir = config.build.outDir;
    },
    writeBundle() {
      const to = join(outDir, VENDOR_DIR);
      for (const [from, name] of mediapipeSources()) {
        if (!existsSync(from)) throw new Error(`Hand gestures: ${from} is missing (npm ci, and the tablet's model)`);
        mkdirSync(join(to, name, '..'), { recursive: true });
        copyFileSync(from, join(to, name));
      }
      writeFileSync(join(to, 'version.json'), JSON.stringify({ key: mediapipeKey() }) + '\n');
    },
  };
}
