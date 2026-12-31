/**
 * How the screens' on-demand code is cut into files (vite.config.js).
 *
 * Every part a screen loads on demand (src/core/lazy.js `lazyPart`) is fetched
 * ahead in idle time a few seconds after the first paint, one after another.
 * Left to Rollup, that was a chunk per part plus a chunk per shared helper:
 * about 50 scripts fetched in a chain behind every board's first paint, each
 * a round trip, and through a reverse proxy with a sign-in check each one a
 * second request as well (measured on the kitchen board, December 2026: 52
 * scripts and 18 sheets on a cold load, the last of them 4 s after the first
 * paint on the house Wi-Fi, 7 s on a remote link).
 *
 * So the parts are grouped: a handful of files, each a set of parts that are
 * reached together, each still under the on-demand cap
 * (scripts/check-bundle-budget.mjs, 40 KB gzipped). A part keeps its own
 * `lazyPart` and its own stylesheet; only the file it arrives in changes.
 *
 * Grouped are the part's own module and the modules only it reaches. Nothing
 * the start-up bundle imports is ever moved (it stays in the start-up file),
 * and what no group names (the wall player's subtitle renderer, the QR code,
 * the gestures' recognizer, the clock faces) keeps a file of its own, loaded
 * only when it is used, as before.
 *
 * A language's words for the parts (src/i18n/<tag>/*.json, all but
 * screens.json, which the first paint needs) are one file per language too:
 * about 25 small files, fetched one by one as a screen first said a part's
 * sentence, are one fetch of 25-30 KB gzipped.
 *
 * `first` is the one group the window face waits for before it is shown (the
 * Now Playing card, src/pages/window-reveal.js): the shell names it as a module
 * preload (vite.config.js `preloadFirst`), so it arrives with the start-up
 * bundle instead of after the board has drawn.
 */

import { createHash } from 'node:crypto';
import { readdirSync, readFileSync } from 'node:fs';
import { dirname, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

/** Group name -> the part modules in it (paths under frontend/src/). */
export const GROUPS = {
  // The card imports music mode's verbs itself (pages/window-nowplaying.js).
  first: ['pages/window-nowplaying.js', 'pages/music-mode/controller.js'],
  sheets: [
    'pages/window-sheets.js', 'pages/window-device-sheets.js', 'pages/window-house-sheets.js',
    'pages/window-photo.js', 'core/player.js', 'core/keyboard-keys.js', 'core/list-motion.js',
    'widgets/tier2/todo-details.js', 'widgets/tier2/timer-sheet.js', 'core/appliance-left.js',
    'pages/window-page-nav.js', 'core/ondemand-words.js', 'pages/window-media-group.js',
  ],
  calendar: [
    'pages/window-calendar.js', 'pages/window-event.js', 'widgets/calendar-people.js', 'detail/entity.js',
    // The light, speaker and group screens (#327): the generic one above already reaches them.
    'detail/screens.js',
  ],
  media: [
    'pages/music-loaded.js', 'widgets/media-center.js', 'widgets/media-youtube.js',
    'pages/music-mode/screen.js', 'pages/music-mode/intent.js',
  ],
  musicmode: ['pages/music-mode/view.js'],
  menu: [
    'pages/window-menu-sheets.js', 'pages/window-chores.js', 'pages/window-intercom.js',
    'pages/window-sound.js', 'pages/window-volume.js', 'pages/window-speaker-talk.js',
    'pages/window-car.js', 'pages/window-link.js',
  ],
  games: ['pages/games/sheet.js'],
  rest: [
    'runtime/rest-faces.js', 'runtime/alarm-sunrise.js', 'runtime/okwake.js', 'runtime/intercom.js',
    'pages/window-bedside-sheets.js',
  ],
  pages: ['pages/kitchen-pages.js', 'pages/window-phone.js', 'pages/window-extras.js'],
};

// The source folder, wherever the tree sits: the image build copies frontend/ to
// /build, so a path need not contain "frontend" at all.
const SRC_DIR = resolve(dirname(fileURLToPath(import.meta.url)), '..', 'src');

/** A pattern for a language's part words under the source folder `src`. */
function wordsPattern(src) {
  const escaped = src.split(/[\\/]/).map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('[\\\\/]');
  return new RegExp(`${escaped}i18n[\\\\/]([A-Za-z-]+)[\\\\/]([\\w-]+)\\.json$`);
}

/**
 * `manualChunks` for the runtime build: the groups above, and each language's
 * part words. `src` is the source folder, found from this file's own place by default (the
 * image build copies frontend/ to /build, so no path need contain "frontend").
 */
export function runtimeChunks({ src = SRC_DIR } = {}) {
  const SRC = src.endsWith(sep) ? src : src + sep;
  const WORDS = wordsPattern(SRC);
  const named = new Map();
  for (const [group, files] of Object.entries(GROUPS)) {
    for (const file of files) named.set(file.split('/').join(sep), group);
  }
  let startup = null;
  const memo = new Map();

  /** Every module the entry reaches by static imports: never moved. */
  function staticSet(getModuleInfo, getModuleIds) {
    if (startup) return startup;
    startup = new Set();
    const queue = [...getModuleIds()].filter((id) => getModuleInfo(id)?.isEntry);
    while (queue.length) {
      const id = queue.pop();
      if (startup.has(id)) continue;
      startup.add(id);
      for (const next of getModuleInfo(id)?.importedIds ?? []) queue.push(next);
    }
    return startup;
  }

  function groupOf(id, api) {
    if (memo.has(id)) return memo.get(id);
    memo.set(id, undefined); // a cycle resolves to "no group"
    let group;
    const own = id.startsWith(SRC) ? named.get(id.slice(SRC.length).split('?')[0]) : undefined;
    if (own) {
      group = own;
    } else {
      // A helper only grouped modules import (statically), all in one group.
      const importers = api.getModuleInfo(id)?.importers ?? [];
      const groups = new Set(importers.map((importer) => groupOf(importer, api)));
      if (importers.length && groups.size === 1) [group] = groups;
    }
    memo.set(id, group);
    return group;
  }

  return function manualChunks(id, api) {
    const { getModuleInfo, getModuleIds } = api;
    // Named, so Rollup never pulls a start-up module into a group as a group's
    // dependency: it is the entry's chunk all the same.
    if (staticSet(getModuleInfo, getModuleIds).has(id)) return id.endsWith('.html') ? undefined : 'runtime';
    const words = id.startsWith(SRC) ? WORDS.exec(id) : null;
    if (words) {
      const [, tag, file] = words;
      if (tag === 'en' || file === 'screens' || file === 'admin' || file === 'demo') return undefined;
      return `words-${tag}`;
    }
    return groupOf(id, api);
  };
}

/**
 * Names the `first` group in the shell as a module preload, with the files it
 * imports (the start-up bundle aside): fetched beside the start-up bundle, not
 * after the board has drawn. Counted in the start-up budget, as everything the
 * shell names is (scripts/check-bundle-budget.mjs).
 */
export function preloadFirst() {
  return {
    name: 'homeframe-preload-first',
    enforce: 'post',
    transformIndexHtml: {
      order: 'post',
      handler(html, ctx) {
        const bundle = ctx.bundle ?? {};
        const first = Object.values(bundle).find((chunk) => chunk.type === 'chunk' && chunk.name === 'first');
        if (!first) return html;
        const files = [first.fileName, ...first.imports].filter((name) => !html.includes(`/${name}"`));
        // Its stylesheets (`?url` imports, linked by core/lazy.js lazySheet
        // before the card mounts): fetched beside it too. No `crossorigin`, as
        // the link lazySheet makes, so the preload is the one it uses.
        const sheets = [...new Set(first.code.match(/runtime-[\w-]+\.css/g) ?? [])].map((name) => `assets/${name}`);
        const links = [
          ...files.map((file) => `<link rel="modulepreload" crossorigin href="./${file}">`),
          ...sheets.map((file) => `<link rel="preload" as="style" href="./${file}">`),
        ].join('\n    ');
        return html.replace('</head>', `  ${links}\n  </head>`);
      },
    },
  };
}

/**
 * A group's stylesheets, one file: each part links its own sheet as it loads
 * (src/core/lazy.js `lazySheet`, by address, once), so a group of parts was a
 * fetch per sheet, 18 on the kitchen's cold start. Put together in the order
 * the group's code names them, the first part of a group to load links the
 * group's sheet and the others find it linked. Only sheets no other file
 * names, and only where two or more are left to join. The new name is as long
 * as the ones it replaces, so the chunk's source map still lines up. Before
 * the legacy copies are made (scripts/legacy-css.mjs), so the joined sheet gets
 * one.
 */
export function groupSheets() {
  return {
    name: 'homeframe-group-sheets',
    apply: 'build',
    enforce: 'post',
    generateBundle(_options, bundle) {
      const chunks = Object.values(bundle).filter((file) => file.type === 'chunk');
      const namedBy = new Map();
      for (const chunk of chunks) {
        for (const [name] of chunk.code.matchAll(/runtime-[\w-]+\.css/g)) {
          if (!namedBy.has(name)) namedBy.set(name, new Set());
          namedBy.get(name).add(chunk.fileName);
        }
      }
      const text = (asset) => (typeof asset.source === 'string' ? asset.source : new TextDecoder().decode(asset.source));
      for (const chunk of chunks) {
        if (!Object.hasOwn(GROUPS, chunk.name)) continue;
        const sheets = [...new Set([...chunk.code.matchAll(/runtime-[\w-]+\.css/g)].map(([name]) => name))]
          .filter((name) => bundle[`assets/${name}`]?.type === 'asset' && namedBy.get(name).size === 1);
        if (sheets.length < 2) continue;
        const source = sheets.map((name) => text(bundle[`assets/${name}`])).join('\n');
        const joined = `runtime-${createHash('sha256').update(source).digest('base64url').slice(0, 8)}.css`;
        if (sheets.some((name) => name.length !== joined.length)) continue;
        this.emitFile({ type: 'asset', fileName: `assets/${joined}`, source });
        for (const name of sheets) {
          chunk.code = chunk.code.replaceAll(name, joined);
          delete bundle[`assets/${name}`];
        }
      }
    },
  };
}

/**
 * Which hashed file each bundled face became (`fonts.json` beside index.html):
 * `{"geist": "assets/runtime-….woff2", …}`, named as the themes name them
 * (backend themes/schema.py FONTS). The server reads it to preload the faces
 * of the theme a screen wears in the page it builds (api/runtime.py): a face
 * is otherwise asked for only once text set in it is laid out, after the
 * script, the hello and the first mount (Geist at ~1.7 s on the kitchen wall,
 * 2026-12-30). Matched by content, so a rename of the hashed name is followed.
 */
export function fontManifest({ dir = resolve(import.meta.dirname, '../runtime/fonts') } = {}) {
  return {
    name: 'homeframe-font-manifest',
    apply: 'build',
    generateBundle(_options, bundle) {
      const faces = new Map();
      for (const name of readdirSync(dir)) {
        const match = name.match(/^(.+)-(latin|arabic)\.woff2$/);
        if (match) faces.set(readFileSync(resolve(dir, name)).toString('base64'), match[1]);
      }
      const manifest = {};
      for (const file of Object.values(bundle)) {
        if (file.type !== 'asset' || !file.fileName.endsWith('.woff2')) continue;
        const id = faces.get(Buffer.from(file.source).toString('base64'));
        if (id) manifest[id] = file.fileName;
      }
      this.emitFile({ type: 'asset', fileName: 'fonts.json', source: `${JSON.stringify(manifest, null, 1)}\n` });
    },
  };
}

/** The faces a phone's first boot waits for (src/pages/window-phone-lazy.js): its modules, by what they start from. */
export const BOOT_PARTS = {
  phone: ['pages/window-phone.js'],
  app: ['pages/window-app.js', 'pages/window-app-words.js'],
};

/**
 * The files of a phone's face (`parts.json` beside index.html, #327):
 * `{"phone": ["assets/runtime-….js", …, "assets/runtime-….css"], "app": […]}`,
 * each part's chunks with every chunk they import (not the start-up file, nor
 * the Now Playing card's, already preloaded) and the stylesheets their code
 * links. A wall never draws a phone's face, so none of it is start-up; but a
 * phone's first boot was hidden until it came, a round trip after the board
 * (and the app's layout) had. The server names them as preloads in the page it
 * builds for a phone's board (api/runtime.py), so they arrive with the bundle.
 * After the group sheets are joined (groupSheets), so the names are final.
 */
export function partsManifest({ src = SRC_DIR } = {}) {
  return {
    name: 'homeframe-parts-manifest',
    apply: 'build',
    enforce: 'post',
    generateBundle(_options, bundle) {
      const chunks = Object.values(bundle).filter((file) => file.type === 'chunk');
      // The start-up file (the one with runtime/main.js: the HTML entry's chunk is
      // not flagged an entry) and the Now Playing card's, both named by index.html.
      const main = resolve(src, '..', 'runtime', 'main.js').split(sep).join('/');
      const skip = (chunk) => chunk.isEntry || chunk.name === 'first'
        || chunk.moduleIds.some((id) => id.split(sep).join('/') === main);
      const manifest = {};
      for (const [part, modules] of Object.entries(BOOT_PARTS)) {
        const ids = new Set(modules.map((path) => resolve(src, path).split(sep).join('/')));
        const files = new Set();
        const take = (chunk) => {
          if (!chunk || skip(chunk) || files.has(chunk.fileName)) return;
          files.add(chunk.fileName);
          for (const name of chunk.imports) take(bundle[name]);
        };
        for (const chunk of chunks) {
          if (chunk.moduleIds.some((id) => ids.has(id.split(sep).join('/')))) take(chunk);
        }
        const scripts = [...files];
        const sheets = [...new Set(scripts.flatMap((name) => bundle[name].code.match(/runtime-[\w-]+\.css/g) ?? []))]
          .map((name) => `assets/${name}`)
          .filter((name) => bundle[name]?.type === 'asset');
        manifest[part] = [...scripts, ...sheets];
      }
      // The app's face draws on the phone's: what both name is the phone's alone.
      manifest.app = manifest.app.filter((name) => !manifest.phone.includes(name));
      this.emitFile({ type: 'asset', fileName: 'parts.json', source: `${JSON.stringify(manifest, null, 1)}\n` });
    },
  };
}
