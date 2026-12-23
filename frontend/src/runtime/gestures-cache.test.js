// @vitest-environment node
/**
 * MediaPipe's recognizer (#241, about 22 MB) in the service worker (backend
 * pages/sw.js): its own cache, named for the pinned package and the model's
 * hash, kept across deploys and dropped when that key changes; the hashed
 * bundle stays in the assets cache. And the build's key for it
 * (scripts/mediapipe-files.mjs `mediapipeKey`).
 */
import { mkdtempSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

import { mediapipeKey } from '../../scripts/mediapipe-files.mjs';

const SOURCE = readFileSync(resolve(import.meta.dirname, '../../../backend/homeframe/pages/sw.js'), 'utf8');

function worker({ build = 'b1', key = '1.5.0-aaa', stores = new Map() } = {}) {
  const fetched = [];
  const open = async (name) => {
    if (!stores.has(name)) stores.set(name, new Map());
    const store = stores.get(name);
    return {
      match: async (req) => store.get(typeof req === 'string' ? req : req.url)?.clone(),
      put: async (req, res) => { store.set(typeof req === 'string' ? req : req.url, res); },
      addAll: async () => {},
    };
  };
  const caches = {
    open, keys: async () => [...stores.keys()], delete: async (name) => stores.delete(name),
  };
  const listeners = {};
  const self = {
    location: { origin: 'https://h' },
    addEventListener: (type, fn) => { listeners[type] = fn; },
    skipWaiting: async () => {}, clients: { claim: async () => {} },
  };
  const fetchImpl = async (req) => { fetched.push({ url: req.url, cache: req.cache }); return new Response('bytes'); };
  const source = SOURCE.replace("'__BUILD__'", `'${build}'`).replace("'__MEDIAPIPE__'", `'${key}'`);
  // eslint-disable-next-line no-new-func
  new Function('self', 'caches', 'fetch', source)(self, caches, fetchImpl);
  const get = async (path) => {
    let answer;
    listeners.fetch({ request: new Request(`https://h${path}`), respondWith: (p) => { answer = p; }, waitUntil: () => {} });
    return answer;
  };
  const activate = async () => {
    let done;
    listeners.activate({ waitUntil: (p) => { done = p; } });
    await done;
  };
  return { get, activate, stores, fetched };
}

const WASM = '/assets/vendor/mediapipe/wasm/vision_wasm_internal.wasm';

describe("the service worker's cache for the hand gestures recognizer", () => {
  it('keeps it in its own cache, past the browser cache, and the bundle in the assets cache', async () => {
    const w = worker();
    await w.get(WASM);
    await w.get('/assets/runtime-abc.js');
    expect([...w.stores.get('hd-mediapipe-1.5.0-aaa').keys()]).toEqual([`https://h${WASM}`]);
    expect([...w.stores.get('hd-assets').keys()]).toEqual(['https://h/assets/runtime-abc.js']);
    expect(w.fetched[0].cache).toBe('no-cache');
    // Asked again: from the cache, not the network.
    await w.get(WASM);
    expect(w.fetched).toHaveLength(2);
  });

  it('a deploy with the same recognizer downloads nothing again', async () => {
    const first = worker({ build: 'b1' });
    await first.get(WASM);
    const next = worker({ build: 'b2', stores: first.stores });
    await next.activate();
    await next.get(WASM);
    expect(next.fetched).toEqual([]);
  });

  it('a new recognizer gets a new cache, and the old one is dropped', async () => {
    const first = worker({ key: '1.5.0-aaa' });
    await first.get(WASM);
    await first.get('/assets/runtime-abc.js');
    const next = worker({ build: 'b2', key: '1.6.0-bbb', stores: first.stores });
    await next.activate();
    expect(next.stores.has('hd-mediapipe-1.5.0-aaa')).toBe(false);
    expect(next.stores.has('hd-assets')).toBe(true);
    await next.get(WASM);
    expect(next.fetched).toHaveLength(1);
    expect(next.stores.get('hd-mediapipe-1.6.0-bbb').size).toBe(1);
  });
});

describe("the build's key for it", () => {
  it('is the package version and the start of the model hash, and changes with either', () => {
    const dir = mkdtempSync(join(tmpdir(), 'mp-'));
    mkdirSync(join(dir, 'pkg'));
    writeFileSync(join(dir, 'pkg/package.json'), JSON.stringify({ version: '1.5.0' }));
    writeFileSync(join(dir, 'model.task'), 'one');
    const key = mediapipeKey(join(dir, 'pkg'), join(dir, 'model.task'));
    expect(key).toMatch(/^1\.5\.0-[0-9a-f]{12}$/);
    writeFileSync(join(dir, 'model.task'), 'two');
    expect(mediapipeKey(join(dir, 'pkg'), join(dir, 'model.task'))).not.toBe(key);
  });
});
