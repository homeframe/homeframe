// @vitest-environment node
/**
 * Hand gestures on a wall (#241): the tablet's recorded hands
 * (tv-app/tablet/src/test/resources/gestures, what the recognizer gives for
 * each frame at 4 a second) played through the page's tracker give what the
 * tablet's does, so a hand does the same in front of either screen.
 */
import { readFileSync, readdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { coreShare, createGestureTracker, nextRate, ofCategory, palmOf } from './gesture-tracker.js';

const RECORDINGS = resolve(import.meta.dirname, '../../../tv-app/tablet/src/test/resources/gestures');

function recording(name) {
  return JSON.parse(readFileSync(resolve(RECORDINGS, `${name}.json`), 'utf8'));
}

function play(frames, options) {
  const tracker = createGestureTracker(options);
  return frames.map((f) => tracker.frame(f)).filter(Boolean);
}

describe('the tracker, on the tablet\'s recordings', () => {
  const names = readdirSync(RECORDINGS).filter((f) => f.endsWith('.json')).map((f) => f.replace(/\.json$/, ''));

  it('has all of them to play', () => {
    expect(names).toEqual(expect.arrayContaining([
      'open_palm_held', 'palm_then_fist', 'passing_hand', 'swipe_their_left', 'swipe_their_right',
      'thumb_up_twice', 'unsure',
    ]));
  });

  for (const name of names) {
    it(`gives what the recording expects: ${name}`, () => {
      const r = recording(name);
      expect(play(r.frames), r.about).toEqual(r.expect);
    });
  }

  it('swaps the swipes on a mirrored picture', () => {
    expect(play(recording('swipe_their_right').frames, { mirrored: true })).toEqual(['swipe_left']);
  });

  it('starts afresh after a pause in the frames', () => {
    const frames = recording('open_palm_held').frames;
    const tracker = createGestureTracker();
    expect(frames.slice(0, 2).map((f) => tracker.frame(f)).filter(Boolean)).toEqual(['open_palm']);
    // The same palm, but the camera paused for three seconds: a new pose, told again.
    const later = frames.slice(2, 4).map((f) => ({ ...f, at: f.at + 3000 }));
    expect(later.map((f) => tracker.frame(f)).filter(Boolean)).toEqual(['open_palm']);
  });

  it('starts afresh after a reset (the camera closed and opened again)', () => {
    const frames = recording('open_palm_held').frames;
    const tracker = createGestureTracker();
    expect(frames.slice(0, 3).map((f) => tracker.frame(f)).filter(Boolean)).toEqual(['open_palm']);
    tracker.reset();
    const later = frames.slice(3, 5).map((f) => ({ ...f, at: f.at + 2000 }));
    expect(later.map((f) => tracker.frame(f)).filter(Boolean)).toEqual(['open_palm']);
  });
});

describe('the recognizer\'s words', () => {
  it('maps MediaPipe\'s categories to the server\'s names', () => {
    expect(ofCategory('Open_Palm')).toBe('open_palm');
    expect(ofCategory('ILoveYou')).toBe('i_love_you');
    expect(ofCategory('Thumb_Down')).toBe('thumb_down');
    expect(ofCategory('None')).toBeNull();
    expect(ofCategory(null)).toBeNull();
    expect(ofCategory('toString')).toBeNull();
  });

  it('has no palm without all 21 landmarks', () => {
    expect(palmOf(Array(5).fill([0.5, 0.5]))).toBeNull();
    expect(palmOf(null)).toBeNull();
    expect(palmOf(Array(21).fill([0.25, 0.75]))).toEqual([0.25, 0.75]);
  });
});

describe('what a look costs', () => {
  const ms = (n, v) => Array(n).fill(v);

  it('is the share of one core at this rate', () => {
    expect(coreShare(50, 4)).toBeCloseTo(0.2);
  });

  it('keeps the rate while the share is fine, and waits out the warm-up', () => {
    expect(nextRate(ms(25, 60), 4)).toBe(4);              // 24% of a core
    expect(nextRate(ms(10, 500), 4)).toBe(4);             // too few looks yet
  });

  it('halves the rate, then says too slow only past half a core at the slowest', () => {
    expect(nextRate(ms(25, 120), 4)).toBe(2);             // 48% at 4: try 2
    expect(nextRate(ms(25, 400), 4)).toBe(2);             // measured again at 2
    expect(nextRate(ms(25, 120), 2)).toBe(2);             // 24%
    expect(nextRate(ms(25, 200), 2)).toBe(2);             // 40%: over the aim, under the stop
    expect(nextRate(ms(25, 260), 2)).toBeNull();          // 52%: too slow
  });

  it('goes by the recent looks, not the first slow ones', () => {
    expect(nextRate([...ms(10, 900), ...ms(20, 40)], 4)).toBe(4);
  });
});
