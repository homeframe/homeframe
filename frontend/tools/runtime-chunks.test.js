/**
 * The screens' on-demand files (tools/runtime-chunks.js): a part goes in its
 * group with the helpers only it reaches, nothing the start-up bundle imports
 * moves, and a language's part words are one file.
 */
import { describe, expect, it } from 'vitest';
import { join, resolve } from 'node:path';
import { GROUPS, groupSheets, partsManifest, preloadFirst, runtimeChunks } from './runtime-chunks.js';

// Wherever the tree is checked out: the image builds it in /build (deploy/Dockerfile).
const SRC = resolve(import.meta.dirname, '../src');
const at = (path) => join(SRC, ...path.split('/'));

/** A module graph Rollup's manualChunks would see: id -> { imports, dynamic, entry }. */
function graph(modules) {
  const info = new Map();
  for (const [id, spec] of Object.entries(modules)) {
    info.set(id, { id, isEntry: Boolean(spec.entry), importedIds: spec.imports ?? [], dynamicallyImportedIds: spec.dynamic ?? [], importers: [] });
  }
  for (const [id, spec] of Object.entries(modules)) {
    for (const dep of spec.imports ?? []) info.get(dep).importers.push(id);
  }
  return { getModuleInfo: (id) => info.get(id) ?? null, getModuleIds: () => info.keys() };
}

describe('runtimeChunks', () => {
  const entry = resolve(SRC, '../runtime/index.html');
  const main = resolve(SRC, '../runtime/main.js');
  const modules = {
    [entry]: { entry: true, imports: [main] },
    [main]: { imports: [at('core/dom.js'), at('pages/window-open.js')] },
    [at('core/dom.js')]: {},
    [at('pages/window-open.js')]: { imports: [at('core/dom.js')], dynamic: [at('pages/window-sheets.js')] },
    [at('pages/window-sheets.js')]: { imports: [at('core/dom.js'), at('pages/window-sheets-words.js'), at('core/shared-later.js')] },
    [at('pages/window-sheets-words.js')]: {},
    [at('pages/music-loaded.js')]: { imports: [at('core/shared-later.js')] },
    [at('core/shared-later.js')]: {},
    [at('pages/wall-watch/player.js')]: {},
    [at('i18n/de/sheets.json')]: {},
    [at('i18n/de/screens.json')]: {},
    [at('i18n/en/sheets.json')]: {},
  };
  const api = graph(modules);
  const chunk = runtimeChunks({ src: SRC });

  it('keeps what start-up imports in the start-up file', () => {
    expect(chunk(main, api)).toBe('runtime');
    expect(chunk(at('core/dom.js'), api)).toBe('runtime');
    expect(chunk(at('pages/window-open.js'), api)).toBe('runtime');
    expect(chunk(entry, api)).toBeUndefined();
  });

  it('puts a part and the helpers only it reaches in its group', () => {
    expect(GROUPS.sheets).toContain('pages/window-sheets.js');
    expect(chunk(at('pages/window-sheets.js'), api)).toBe('sheets');
    expect(chunk(at('pages/window-sheets-words.js'), api)).toBe('sheets');
  });

  it('leaves a helper two groups share, and what no group names, to Rollup', () => {
    expect(chunk(at('core/shared-later.js'), api)).toBeUndefined();
    expect(chunk(at('pages/wall-watch/player.js'), api)).toBeUndefined();
  });

  it("makes one file of a language's part words, never its screens.json or English", () => {
    expect(chunk(at('i18n/de/sheets.json'), api)).toBe('words-de');
    expect(chunk(at('i18n/de/screens.json'), api)).toBeUndefined();
    expect(chunk(at('i18n/en/sheets.json'), api)).toBeUndefined();
  });

  it('names every group file once', () => {
    const files = Object.values(GROUPS).flat();
    expect(new Set(files).size).toBe(files.length);
  });
});

describe('preloadFirst', () => {
  const html = '<head><script type="module" crossorigin src="./assets/runtime-main.js"></script>\n</head>';
  const run = (bundle) => preloadFirst().transformIndexHtml.handler(html, { bundle });

  it('names the first group, what it imports and its sheet in the shell', () => {
    const out = run({
      'assets/runtime-main.js': { type: 'chunk', name: 'runtime', fileName: 'assets/runtime-main.js', imports: [], code: '' },
      'assets/runtime-first.js': {
        type: 'chunk', name: 'first', fileName: 'assets/runtime-first.js',
        imports: ['assets/runtime-main.js', 'assets/runtime-shared.js'],
        code: 'const u=""+new URL("runtime-card.css",import.meta.url).href',
      },
    });
    expect(out).toContain('<link rel="modulepreload" crossorigin href="./assets/runtime-first.js">');
    expect(out).toContain('<link rel="modulepreload" crossorigin href="./assets/runtime-shared.js">');
    expect(out).toContain('<link rel="preload" as="style" href="./assets/runtime-card.css">');
    // The start-up bundle is already named: not preloaded again.
    expect(out.match(/runtime-main\.js/g)).toHaveLength(1);
  });

  it('leaves the shell alone without a first group', () => {
    expect(run({})).toBe(html);
  });
});

describe('groupSheets', () => {
  const css = (name, source) => ({ type: 'asset', fileName: `assets/${name}`, source });
  const js = (name, fileName, code) => ({ type: 'chunk', name, fileName, code });
  function run(bundle) {
    const emitted = [];
    groupSheets().generateBundle.call({ emitFile: (file) => { emitted.push(file); bundle[file.fileName] = { type: 'asset', ...file }; } }, {}, bundle);
    return emitted;
  }

  it("joins a group's own sheets into one file the group's code names", () => {
    const bundle = {
      'assets/runtime-AAAAAAAA.css': css('runtime-AAAAAAAA.css', '.a{color:red}'),
      'assets/runtime-BBBBBBBB.css': css('runtime-BBBBBBBB.css', '.b{color:blue}'),
      'assets/runtime-CCCCCCCC.css': css('runtime-CCCCCCCC.css', '.c{color:green}'),
      'assets/runtime-sheets01.js': js('sheets', 'assets/runtime-sheets01.js',
        'new URL("runtime-AAAAAAAA.css",import.meta.url);new URL("runtime-BBBBBBBB.css",import.meta.url);new URL("runtime-CCCCCCCC.css",import.meta.url)'),
      'assets/runtime-other001.js': js('other', 'assets/runtime-other001.js', 'new URL("runtime-CCCCCCCC.css",import.meta.url)'),
    };
    const before = bundle['assets/runtime-sheets01.js'].code.length;
    const [joined] = run(bundle);
    expect(joined.source).toBe('.a{color:red}\n.b{color:blue}');
    const name = joined.fileName.replace('assets/', '');
    const { code } = bundle['assets/runtime-sheets01.js'];
    expect(code.match(new RegExp(name.replace('.', '\\.'), 'g'))).toHaveLength(2);
    // As long as before, so the source map still lines up.
    expect(code.length).toBe(before);
    expect(bundle['assets/runtime-AAAAAAAA.css']).toBeUndefined();
    // Named by another file too: left as it was.
    expect(bundle['assets/runtime-CCCCCCCC.css']).toBeDefined();
    expect(code).toContain('runtime-CCCCCCCC.css');
  });

  it('leaves a group with one sheet, and files that are not groups, alone', () => {
    const bundle = {
      'assets/runtime-AAAAAAAA.css': css('runtime-AAAAAAAA.css', '.a{}'),
      'assets/runtime-BBBBBBBB.css': css('runtime-BBBBBBBB.css', '.b{}'),
      'assets/runtime-first001.js': js('first', 'assets/runtime-first001.js', '"runtime-AAAAAAAA.css"'),
      'assets/runtime-loose001.js': js('loose', 'assets/runtime-loose001.js', '"runtime-BBBBBBBB.css";"runtime-AAAAAAAB.css"'),
    };
    expect(run(bundle)).toEqual([]);
  });
});

describe('partsManifest', () => {
  const chunk = (fileName, moduleIds, imports = [], code = '', extra = {}) => ({ type: 'chunk', fileName, moduleIds, imports, code, isEntry: false, name: 'x', ...extra });
  it("names a phone's face, what it imports and its sheets, never the start-up file or the card's (#327)", () => {
    const bundle = {
      'assets/runtime-main.js': chunk('assets/runtime-main.js', [resolve(SRC, '..', 'runtime', 'main.js')], [], '', { name: 'runtime' }),
      'assets/runtime-first.js': chunk('assets/runtime-first.js', [at('pages/window-nowplaying.js')], [], '', { name: 'first' }),
      'assets/runtime-pages.js': chunk('assets/runtime-pages.js', [at('pages/window-phone.js')],
        ['assets/runtime-main.js', 'assets/runtime-sheets.js', 'assets/runtime-first.js'], 'new URL("runtime-phone001.css",import.meta.url)'),
      'assets/runtime-sheets.js': chunk('assets/runtime-sheets.js', [at('pages/window-sheets.js')], ['assets/runtime-main.js']),
      'assets/runtime-appface.js': chunk('assets/runtime-appface.js', [at('pages/window-app.js')], ['assets/runtime-pages.js', 'assets/runtime-main.js']),
      'assets/runtime-appword.js': chunk('assets/runtime-appword.js', [at('pages/window-app-words.js')]),
      'assets/runtime-phone001.css': { type: 'asset', fileName: 'assets/runtime-phone001.css' },
    };
    const emitted = [];
    partsManifest().generateBundle.call({ emitFile: (file) => emitted.push(file) }, {}, bundle);
    expect(JSON.parse(emitted[0].source)).toEqual({
      phone: ['assets/runtime-pages.js', 'assets/runtime-sheets.js', 'assets/runtime-phone001.css'],
      app: ['assets/runtime-appface.js', 'assets/runtime-appword.js'],
    });
    expect(emitted[0].fileName).toBe('parts.json');
  });
});
