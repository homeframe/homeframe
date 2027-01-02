import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { leadMs } from '../core/photo-pace.js';
import { noteServerTime, serverNow } from '../core/server-clock.js';
import { Beat } from './frame-beat.js';

const beatOf = (fields) => Object.assign(new Beat(), fields);

describe('when a Frame changes its photo (#412)', () => {
  // The beat goes by the monotonic clock, which the suite's fake timers leave real.
  beforeEach(() => vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date', 'performance'] }));
  afterEach(() => vi.useRealTimers());

  it('does not add the time a photo took to load to the pace', () => {
    const beat = beatOf({});
    expect(beat.wait(10_000)).toBeCloseTo(10_000, 3);
    // The change came on the beat and its photo took 0.7 s to be up.
    vi.advanceTimersByTime(10_700);
    expect(beat.wait(10_000)).toBeCloseTo(9_300, 3);
  });

  it('waits the offset once, and keeps it from then on', () => {
    const beat = beatOf({ offset: 4 });
    expect(beat.wait(10_000)).toBeCloseTo(14_000, 3);
    vi.advanceTimersByTime(14_000);
    expect(beat.wait(10_000)).toBeCloseTo(10_000, 3);
    // A press on Next 7 s in: 3 s would be a glimpse, so the one after.
    vi.advanceTimersByTime(7_000);
    expect(beat.wait(10_000)).toBeCloseTo(13_000, 3);
    beat.restart();
    expect(beat.wait(10_000)).toBeCloseTo(14_000, 3);
  });

  it('an offset past the pace only says where in it to stand', () => {
    expect(leadMs(45, 30_000)).toBe(15_000);
    expect(leadMs(30, 30_000)).toBe(0);
    expect(leadMs(600, 5_000)).toBe(0);
    for (const none of [0, -3, null, undefined, 'x']) expect(leadMs(none, 30_000)).toBe(0);
    expect(leadMs(10, 0)).toBe(0);
  });

  it('stands at its share of the interval by the server\'s clock, whenever it loaded', () => {
    noteServerTime(1_000_000_000);
    const due = [0, 1, 2, 3].map((place) => {
      vi.advanceTimersByTime(1_700); // each Frame loads at its own moment
      const beat = beatOf({ turn: { place, of: 4 }, offset: 9 });
      const wait = beat.wait(20_000);
      expect(wait).toBeGreaterThanOrEqual(10_000);
      expect(wait).toBeLessThan(30_000);
      return Math.round(serverNow() + wait) % 20_000;
    });
    expect(due).toEqual([0, 5_000, 10_000, 15_000]);
  });

  it('does not move when this device\'s own clock is set', () => {
    noteServerTime(1_000_000_000);
    const beat = beatOf({ turn: { place: 1, of: 2 } });
    const was = beat.wait(20_000);
    vi.setSystemTime(Date.now() + 3_600_123);
    expect(beat.wait(20_000)).toBeCloseTo(was, 3);
  });
});
