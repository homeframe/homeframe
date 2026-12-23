import { afterEach, describe, expect, it, vi } from 'vitest';
import sample from './fixtures/turned-and-drawn.ass?raw';
import { READY_MS, canRenderAss, embeddedFonts, startAssRenderer } from './ass-render.js';

/** The bytes the sample's [Fonts] section carries (written for this test). */
const FONT = Uint8Array.from([0, 1, 0, 0, ...new TextEncoder().encode('Not a real font: the bytes a test can check, long enough to wrap a line or two.')]);

/** A browser that can run the renderer; each test takes away what it needs to. */
function scope(overrides = {}) {
  return {
    WebAssembly: { instantiate: () => {} },
    Worker: function Worker() {},
    OffscreenCanvas: function OffscreenCanvas() {},
    HTMLCanvasElement: { prototype: { transferControlToOffscreen() {} } },
    HTMLVideoElement: { prototype: { requestVideoFrameCallback() {} } },
    navigator: { deviceMemory: 4 },
    location: { href: 'http://screen.test/dashboards/kitchen' },
    ...overrides,
  };
}

/** JASSUB's stand-in: what it was made with, and whether it is ready. */
function fakeJassub({ ready = Promise.resolve() } = {}) {
  const made = [];
  class Jassub {
    constructor(options) {
      this.options = options;
      this.ready = ready;
      this.destroy = vi.fn(() => Promise.resolve());
      made.push(this);
    }
  }
  return { Jassub, made, load: () => Promise.resolve(Jassub) };
}

function answers(map) {
  return vi.fn((url) => {
    const found = map[url];
    if (found === undefined) return Promise.resolve({ ok: false, text: () => Promise.resolve(''), json: () => Promise.resolve({}) });
    return Promise.resolve({
      ok: true,
      text: () => Promise.resolve(typeof found === 'string' ? found : JSON.stringify(found)),
      json: () => Promise.resolve(found),
    });
  });
}

const SCRIPT = 'http://screen.test/api/media/here/tick/subtitles/12.ass';
const FONTS = 'http://screen.test/api/media/here/tick/fonts';

afterEach(() => {
  vi.useRealTimers();
});

describe('the fonts a script carries itself', () => {
  it('decodes the [Fonts] section byte for byte', () => {
    const fonts = embeddedFonts(sample);
    expect(fonts.map((font) => font.name)).toEqual(['TypesetSans_0.ttf']);
    expect([...fonts[0].bytes]).toEqual([...FONT]);
  });

  it('finds none in a script without the section, or in no script', () => {
    expect(embeddedFonts(sample.replace(/\[Fonts\][\s\S]*?(?=\[Events\])/, ''))).toEqual([]);
    expect(embeddedFonts('')).toEqual([]);
    expect(embeddedFonts(undefined)).toEqual([]);
  });
});

describe('whether this browser can run the renderer', () => {
  it('can with WebAssembly, workers, OffscreenCanvas and frame callbacks', () => {
    expect(canRenderAss(scope())).toBe(true);
    // A browser that does not say how much memory it has.
    expect(canRenderAss(scope({ navigator: {} }))).toBe(true);
  });

  it('cannot without any of them, or on a screen with very little memory', () => {
    expect(canRenderAss(scope({ WebAssembly: undefined }))).toBe(false);
    expect(canRenderAss(scope({ Worker: undefined }))).toBe(false);
    expect(canRenderAss(scope({ OffscreenCanvas: undefined }))).toBe(false);
    expect(canRenderAss(scope({ HTMLCanvasElement: { prototype: {} } }))).toBe(false);
    // Its polyfill is not shipped: an old iPad keeps the cues.
    expect(canRenderAss(scope({ HTMLVideoElement: { prototype: {} } }))).toBe(false);
    expect(canRenderAss(scope({ navigator: { deviceMemory: 0.5 } }))).toBe(false);
  });

  it('cannot in this test browser (no worker), so the cues stay', () => {
    expect(canRenderAss()).toBe(false);
  });
});

describe('starting the renderer', () => {
  const video = document.createElement('video');

  it('draws the script with the film’s fonts and the script’s own, and asks nobody else for fonts', async () => {
    const { made, load } = fakeJassub();
    const fetchFn = answers({ [SCRIPT]: sample, [FONTS]: { fonts: [{ name: 'Sign.otf', src: '/api/media/here/tick/fonts/0' }, { name: 'bad' }] } });
    const renderer = await startAssRenderer({
      video, scriptUrl: '/api/media/here/tick/subtitles/12.ass', fontsUrl: '/api/media/here/tick/fonts',
      load, fetchFn, scope: scope(),
    });
    expect(renderer).not.toBeNull();
    expect(fetchFn).toHaveBeenCalledWith(SCRIPT, expect.objectContaining({ credentials: 'same-origin' }));
    expect(made).toHaveLength(1);
    const { options } = made[0];
    expect(options.video).toBe(video);
    expect(options.subContent).toBe(sample);
    expect(options.queryFonts).toBe(false);
    expect(options.fonts[0]).toBe('http://screen.test/api/media/here/tick/fonts/0');
    expect([...options.fonts[1]]).toEqual([...FONT]);
    expect(options.fonts).toHaveLength(2);
    renderer.destroy();
    expect(made[0].destroy).toHaveBeenCalled();
  });

  it('draws without the film’s fonts when they cannot be had', async () => {
    const { made, load } = fakeJassub();
    const fetchFn = answers({ [SCRIPT]: sample });
    expect(await startAssRenderer({ video, scriptUrl: SCRIPT, fontsUrl: FONTS, load, fetchFn, scope: scope() })).not.toBeNull();
    expect(made[0].options.fonts).toHaveLength(1);
  });

  it('does not start where the browser cannot run it: nothing is fetched or loaded', async () => {
    const load = vi.fn();
    const fetchFn = vi.fn();
    expect(await startAssRenderer({ video, scriptUrl: SCRIPT, load, fetchFn, scope: scope({ Worker: undefined }) })).toBeNull();
    expect(load).not.toHaveBeenCalled();
    expect(fetchFn).not.toHaveBeenCalled();
  });

  it('gives up on a script that cannot be had or is not ASS', async () => {
    const { made, load } = fakeJassub();
    expect(await startAssRenderer({ video, scriptUrl: SCRIPT, load, fetchFn: answers({}), scope: scope() })).toBeNull();
    expect(await startAssRenderer({ video, scriptUrl: SCRIPT, load, fetchFn: answers({ [SCRIPT]: 'WEBVTT\n' }), scope: scope() })).toBeNull();
    expect(made).toHaveLength(0);
  });

  it('gives up on a renderer that fails or is not ready in time, and puts it away', async () => {
    const failing = fakeJassub({ ready: Promise.reject(new Error('no wasm')) });
    expect(await startAssRenderer({ video, scriptUrl: SCRIPT, load: failing.load, fetchFn: answers({ [SCRIPT]: sample }), scope: scope() })).toBeNull();
    expect(failing.made[0].destroy).toHaveBeenCalled();

    vi.useFakeTimers();
    const slow = fakeJassub({ ready: new Promise(() => {}) });
    const started = startAssRenderer({ video, scriptUrl: SCRIPT, load: slow.load, fetchFn: answers({ [SCRIPT]: sample }), scope: scope() });
    await vi.advanceTimersByTimeAsync(READY_MS + 1);
    expect(await started).toBeNull();
    expect(slow.made[0].destroy).toHaveBeenCalled();
  });

  it('gives up on a loader that cannot load it (a build without it, a failed fetch)', async () => {
    const load = () => Promise.reject(new Error('chunk failed'));
    expect(await startAssRenderer({ video, scriptUrl: SCRIPT, load, fetchFn: answers({ [SCRIPT]: sample }), scope: scope() })).toBeNull();
  });

  it('is put away when nobody wants it any more by the time it is ready', async () => {
    const { made, load } = fakeJassub();
    const wanted = new AbortController();
    const started = startAssRenderer({ video, scriptUrl: SCRIPT, load, fetchFn: answers({ [SCRIPT]: sample }), scope: scope(), signal: wanted.signal });
    wanted.abort();
    expect(await started).toBeNull();
    for (const instance of made) expect(instance.destroy).toHaveBeenCalled();
  });
});
