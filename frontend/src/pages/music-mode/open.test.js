import { describe, expect, it, vi } from 'vitest';

// The code behind the ways in, stood in for: what is asked of it, and when.
const opened = vi.fn(() => ({ screen: true }));
const wired = vi.fn(() => vi.fn());
vi.mock('./screen.js', () => ({ openMusicMode: (...args) => opened(...args) }));
vi.mock('./intent.js', () => ({ musicModePress: (...args) => wired(...args) }));

const { musicModeOpenPart, musicModePress, openMusicMode } = await import('./open.js');

describe('music mode\'s ways in, before and after their code is in (#327)', () => {
  it('wires a press once the code lands, without fetching it at start', async () => {
    const node = document.createElement('button');
    const request = () => null;
    musicModePress(node, request);
    expect(musicModeOpenPart.loaded).toBeNull();
    expect(wired).not.toHaveBeenCalled();

    // An open before the code: the control busy, and the last ask is the one opened.
    const origin = document.createElement('button');
    expect(openMusicMode({ api: 1 }, { origin })).toBeNull();
    expect(origin.getAttribute('aria-busy')).toBe('true');
    openMusicMode({ api: 2 }, {});
    await musicModeOpenPart.load();
    await Promise.resolve();
    expect(wired).toHaveBeenCalledWith(node, request);
    expect(opened).toHaveBeenCalledTimes(1);
    expect(opened).toHaveBeenCalledWith({ api: 2 }, {});
    expect(origin.hasAttribute('aria-busy')).toBe(false);

    // In memory: the same synchronous calls.
    expect(openMusicMode({ api: 3 }, {})).toEqual({ screen: true });
    const other = document.createElement('div');
    musicModePress(other, request);
    expect(wired).toHaveBeenLastCalledWith(other, request);
  });
});
