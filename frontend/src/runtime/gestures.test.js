// @vitest-environment node
/**
 * Hand gestures on a wall (#241, gestures.js): the camera is open exactly
 * while the agent says look and the page is shown; each look's recognizer
 * answer goes through the tracker and only a gesture's name is posted; a
 * look that costs too much halves the rate, then stops and tells the server.
 * The recognizer is faked with the tablet's recorded hands.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it, vi } from 'vitest';

import { HEARD_PATH, TOO_SLOW_PATH, createGestures, frameOf, servedFps } from './gestures.js';

const RECORDINGS = resolve(import.meta.dirname, '../../../tv-app/tablet/src/test/resources/gestures');
const recording = (name) => JSON.parse(readFileSync(resolve(RECORDINGS, `${name}.json`), 'utf8'));
const flush = async () => { for (let i = 0; i < 5; i += 1) await new Promise((r) => setTimeout(r, 0)); };

/** A recorded frame as MediaPipe's GestureRecognizerResult. */
function asResult(f) {
  return {
    gestures: f.category ? [[{ categoryName: f.category, score: f.score }]] : [],
    landmarks: f.landmarks ? [f.landmarks.map(([x, y]) => ({ x, y, z: 0 }))] : [],
  };
}

function world({ cost = 20, frames = [] } = {}) {
  const timers = [];
  const listeners = {};
  const tracks = [];
  let clock = 0;
  let next = 0;
  const document = {
    visibilityState: 'visible',
    createElement: (tag) => (tag === 'video'
      ? { readyState: 2, play: vi.fn(async () => {}), srcObject: null }
      : {}),
    addEventListener: (name, fn) => { listeners[name] = fn; },
    removeEventListener: (name) => { delete listeners[name]; },
  };
  const getUserMedia = vi.fn(async () => {
    const track = { stop: vi.fn() };
    tracks.push(track);
    return { getTracks: () => [track] };
  });
  const win = {
    document,
    navigator: { mediaDevices: { getUserMedia } },
    setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; },
    clearTimeout: (id) => { if (timers[id - 1]) timers[id - 1].fn = null; },
  };
  const seen = [];
  const recognizer = {
    recognizeForVideo: vi.fn((_video, at) => {
      seen.push(at);
      clock += cost;
      const f = frames[next];
      next += 1;
      return asResult(f ?? { category: null, score: 0, landmarks: null });
    }),
    close: vi.fn(),
  };
  const load = vi.fn(async () => recognizer);
  const post = vi.fn(async () => ({}));
  /** Run the next look: the clock moves to the frame's time. */
  const tick = () => {
    let timer = timers.shift();
    while (timer && !timer.fn) timer = timers.shift();
    if (!timer) return false;
    const f = frames[next];
    clock = f ? f.at : clock + timer.ms;
    timer.fn();
    return true;
  };
  return {
    win, getUserMedia, tracks, recognizer, load, post, tick, timers, listeners, document, seen,
    now: () => clock,
  };
}

describe('hand gestures on a wall', () => {
  it('looks only while the agent says so, and posts only the gesture', async () => {
    const w = world({ frames: recording('open_palm_held').frames });
    const g = createGestures({ win: w.win, post: w.post, load: w.load, now: w.now });
    g.wanted({ look: false, fps: 4 });
    await flush();
    expect(w.load).not.toHaveBeenCalled();
    expect(w.getUserMedia).not.toHaveBeenCalled();
    g.wanted({ look: true, fps: 4 });
    await flush();
    expect(w.getUserMedia).toHaveBeenCalledTimes(1);
    // Small pictures, no sound.
    expect(w.getUserMedia.mock.calls[0][0]).toMatchObject({ audio: false, video: { width: { ideal: 320 } } });
    expect(g.state()).toBe('looking');
    expect(w.timers[0].ms).toBe(250);
    for (let i = 0; i < recording('open_palm_held').frames.length; i += 1) w.tick();
    expect(w.post).toHaveBeenCalledTimes(1);
    expect(w.post).toHaveBeenCalledWith(HEARD_PATH, { gesture: 'open_palm' });
    // Told to let go (a call, the house camera, the screen asleep): the camera closes at once.
    g.wanted({ look: false, fps: 4 });
    expect(w.tracks[0].stop).toHaveBeenCalled();
    expect(w.timers.every((t) => !t.fn)).toBe(true);
    // Back: opened again, the recognizer kept.
    g.wanted({ look: true, fps: 4 });
    await flush();
    expect(w.getUserMedia).toHaveBeenCalledTimes(2);
    expect(w.load).toHaveBeenCalledTimes(1);
    g.stop();
    expect(w.tracks[1].stop).toHaveBeenCalled();
    expect(w.recognizer.close).toHaveBeenCalled();
  });

  it('closes the camera while the page is hidden', async () => {
    const w = world();
    const g = createGestures({ win: w.win, post: w.post, load: w.load, now: w.now });
    g.wanted({ look: true });
    await flush();
    w.document.visibilityState = 'hidden';
    w.listeners.visibilitychange();
    expect(w.tracks[0].stop).toHaveBeenCalled();
    w.document.visibilityState = 'visible';
    w.listeners.visibilitychange();
    await flush();
    expect(w.getUserMedia).toHaveBeenCalledTimes(2);
    g.stop();
  });

  it('halves the rate when a look costs too much, then stops and tells the server', async () => {
    const w = world({ cost: 120 });
    const g = createGestures({ win: w.win, post: w.post, load: w.load, now: w.now });
    g.wanted({ look: true, fps: 4 });
    await flush();
    for (let i = 0; i < 25; i += 1) w.tick();
    expect(g.fps).toBe(2);
    expect(w.post).not.toHaveBeenCalled();
    // Slower still: too slow even at 2 a second (over half a core).
    const slower = world({ cost: 300 });
    const h = createGestures({ win: slower.win, post: slower.post, load: slower.load, now: slower.now });
    h.wanted({ look: true, fps: 4 });
    await flush();
    for (let i = 0; i < 60; i += 1) slower.tick();
    expect(h.state()).toBe('too_slow');
    expect(slower.post).toHaveBeenCalledWith(TOO_SLOW_PATH, { ms: 300 });
    expect(slower.tracks[0].stop).toHaveBeenCalled();
    // The agent saying look again before the server's word arrives does not start it again.
    h.wanted({ look: true, fps: 4 });
    await flush();
    expect(slower.getUserMedia).toHaveBeenCalledTimes(1);
    g.stop(); h.stop();
  });

  it('says nothing when there is no camera, and tries again when told again', async () => {
    const w = world();
    w.getUserMedia.mockRejectedValueOnce(new Error('NotFoundError'));
    const g = createGestures({ win: w.win, post: w.post, load: w.load, now: w.now });
    g.wanted({ look: true });
    await flush();
    expect(g.state()).toBe('failed');
    g.wanted({ look: false });
    g.wanted({ look: true });
    await flush();
    expect(g.state()).toBe('looking');
    g.stop();
  });

  it('reads the recognizer\'s answer and the served rate', () => {
    const [f] = recording('open_palm_held').frames;
    const frame = frameOf(asResult(f), 7);
    expect(frame).toMatchObject({ at: 7, category: 'Open_Palm', score: 0.9 });
    expect(frame.landmarks).toHaveLength(21);
    expect(frameOf({ gestures: [], landmarks: [] }, 0)).toEqual({ at: 0, category: null, score: 0, landmarks: null });
    expect(servedFps(3)).toBe(3);
    expect(servedFps(60)).toBe(4);
    expect(servedFps(Number.NaN)).toBe(4);
  });
});
