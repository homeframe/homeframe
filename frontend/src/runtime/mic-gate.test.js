import { describe, expect, it } from 'vitest';

import {
  CONFIRM_MS, createMicGate, DUPLEX_TAIL_MS, HALF_TAIL_MS, SUSTAIN_CHUNKS, talkOverMode, TRIPS_TO_HALF,
} from './mic-gate.js';

const chunk = (level) => new Int16Array(1024).fill(level);

/** A gate on a clock that moves 64 ms a chunk, as the microphone's does. */
function gated(options) {
  let t = 0;
  const gate = createMicGate({ ...options, clock: () => t });
  const hear = (level, sounding) => { const out = gate.hear(chunk(level), sounding); t += 64; return out; };
  return { gate, hear, wait: (ms) => { t += ms; } };
}

describe('the screen\'s choice', () => {
  it('auto talks over the answer only with echo cancellation', () => {
    expect(talkOverMode('auto', true)).toBe('duplex');
    expect(talkOverMode('auto', false)).toBe('half');
    expect(talkOverMode('on', false)).toBe('duplex');
    expect(talkOverMode('off', true)).toBe('half');
  });
});

describe('without echo cancellation (half)', () => {
  it('sends nothing while the answer sounds, however loud, nor in the tail after', () => {
    const { hear, wait } = gated({ echoCancelled: false });
    for (let i = 0; i < 20; i += 1) {
      const out = hear(20000, true);
      expect(out.send).toEqual([]);
      expect(out.barge).toBe(false);
    }
    // The answer just finished on the speaker: its echo and the app's delay.
    expect(hear(9000, false).send).toEqual([]);
    wait(HALF_TAIL_MS);
    const after = hear(9000, false);
    expect(after.send).toHaveLength(1);
    expect(after.speech).toBe(true);
  });

  it('sends everything while nothing plays', () => {
    const { hear } = gated({ echoCancelled: false });
    expect(hear(0, false).send).toHaveLength(1);
    expect(hear(0, false).speech).toBe(false);
  });
});

describe('with echo cancellation (duplex)', () => {
  it('the answer\'s echo never goes up and never talks over it', () => {
    const { hear } = gated({ echoCancelled: true });
    for (let i = 0; i < 40; i += 1) {
      const out = hear(3000, true);
      expect(out.send).toEqual([]);
      expect(out.barge).toBe(false);
    }
  });

  it('a short loud sound over the answer is not talking over it', () => {
    const { hear } = gated({ echoCancelled: true });
    for (let i = 0; i < 6; i += 1) hear(2000, true);
    for (let i = 0; i < SUSTAIN_CHUNKS - 1; i += 1) expect(hear(15000, true).barge).toBe(false);
    expect(hear(2000, true).barge).toBe(false);
  });

  it('talking over it stops the answer, then sends the held sound once the person is still heard', () => {
    const { hear, wait } = gated({ echoCancelled: true });
    for (let i = 0; i < 6; i += 1) hear(2000, true);
    let out;
    for (let i = 0; i < SUSTAIN_CHUNKS; i += 1) out = hear(15000, true);
    expect(out.barge).toBe(true);
    expect(out.send).toEqual([]);
    // The speaker is quiet now; the person goes on.
    wait(200);
    const confirmed = hear(9000, false);
    expect(confirmed.speech).toBe(true);
    expect(confirmed.send.length).toBeGreaterThanOrEqual(SUSTAIN_CHUNKS + 1);
    // And from then on, as it is.
    expect(hear(9000, false).send).toHaveLength(1);
  });

  it('a talk-over that goes quiet with the speaker was the echo: dropped, and auto stops listening over answers', () => {
    const { gate, hear, wait } = gated({ echoCancelled: true });
    for (let trip = 0; trip < TRIPS_TO_HALF; trip += 1) {
      for (let i = 0; i < 6; i += 1) hear(2000, true);
      for (let i = 0; i < SUSTAIN_CHUNKS; i += 1) hear(15000, true);
      wait(CONFIRM_MS);
      const out = hear(300, false);
      expect(out.tripped).toBe(true);
      expect(out.send).toEqual([]);
    }
    expect(gate.mode).toBe('half');
    for (let i = 0; i < 10; i += 1) expect(hear(20000, true).barge).toBe(false);
  });

  it('on stays on after false starts', () => {
    const { gate, hear, wait } = gated({ choice: 'on', echoCancelled: false });
    for (let trip = 0; trip < TRIPS_TO_HALF + 1; trip += 1) {
      for (let i = 0; i < 6; i += 1) hear(2000, true);
      for (let i = 0; i < SUSTAIN_CHUNKS; i += 1) hear(15000, true);
      wait(CONFIRM_MS);
      hear(300, false);
    }
    expect(gate.mode).toBe('duplex');
  });

  it('a shorter tail after the answer', () => {
    const { hear, wait } = gated({ echoCancelled: true });
    hear(3000, true);
    expect(hear(3000, false).send).toEqual([]);
    wait(DUPLEX_TAIL_MS);
    expect(hear(3000, false).send).toHaveLength(1);
  });
});
