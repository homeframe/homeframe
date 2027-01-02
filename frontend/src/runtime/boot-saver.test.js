import { describe, expect, it } from 'vitest';

import { isZoomed, takeJustPaired } from './boot-saver.js';

describe('a wall left pinched bigger', () => {
  it('is zoomed past its own size, not at it or without a visual viewport', () => {
    expect(isZoomed({ scale: 1 })).toBe(false);
    expect(isZoomed({ scale: 1.01 })).toBe(false);
    expect(isZoomed({ scale: 1.6 })).toBe(true);
    expect(isZoomed(undefined)).toBe(false);
  });
});

describe('a screen that was just paired', () => {
  it('counts as touched once, and not again after a reload', () => {
    const kept = new Map([['homeframe.justPaired', '1']]);
    const storage = { getItem: (key) => kept.get(key) ?? null, removeItem: (key) => kept.delete(key) };
    expect(takeJustPaired(storage)).toBe(true);
    expect(takeJustPaired(storage)).toBe(false);
    expect(takeJustPaired({ getItem() { throw new Error('no storage'); } })).toBe(false);
  });
});
