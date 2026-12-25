import { afterEach, describe, expect, it, vi } from 'vitest';

import { AmbientScreen } from './ambient.js';
import { PhotoFrame } from './photoframe.js';
import { boardMachines, restCountdowns } from './rest-machines.js';

/* A running washer's or dryer's time left on the ambient and the photo
 * resting faces (#313), from the window face's own countdown. */

const now = Date.parse('2026-12-22T18:00:00Z');
const board = {
  id: 'kitchen',
  pages: [{ widgets: [{ type: 'window', config: {
    tiles: [{ kind: 'light', entity: 'light.kitchen' }, { kind: 'appliance', entity: 'sensor.dryer', label: 'Dryer' }],
    handheld: { tiles: [{ kind: 'appliance', entity: 'sensor.washer', label: 'Washer' }] },
  } }] }],
};
const running = (left) => ({ state: 'running', last_changed: new Date(now - 60_000).toISOString(), attributes: { remaining_time: left } });

describe('a machine’s time left at rest', () => {
  afterEach(() => {
    vi.useRealTimers();
    document.body.replaceChildren();
  });

  it('finds the machines wherever the board holds them, once per board', () => {
    expect(boardMachines(board).map((tile) => tile.entity)).toEqual(['sensor.dryer', 'sensor.washer']);
    expect(boardMachines(board)).toBe(boardMachines(board));
    expect(boardMachines(null)).toEqual([]);
  });

  it('says the running ones, soonest first, and nothing when none runs', () => {
    const states = { 'sensor.dryer': running(40), 'sensor.washer': running(14) };
    expect(restCountdowns(board, states, { now, memoryOf: () => ({}) })).toEqual(['Washer 14 min', 'Dryer 40 min']);
    expect(restCountdowns(board, { 'sensor.dryer': { state: 'off', attributes: {} } }, { now, memoryOf: () => ({}) })).toEqual([]);
    expect(restCountdowns({ id: 'empty' }, states, { now })).toEqual([]);
  });

  it('sits under the weather on the ambient face and counts down on its minute', () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(now);
    let states = { 'sensor.dryer': running(14) };
    const screen = new AmbientScreen({ getStates: () => states, config: () => ({}), getDashboard: () => board });
    const root = screen.render();
    document.body.append(root);
    expect(root.querySelector('.hd-ambient__machines').textContent).toBe('Dryer 14 min');
    states = {};
    screen.paint();
    expect(root.querySelector('.hd-ambient__machines').children).toHaveLength(0);
    screen.destroy();
  });

  it('is one line under the photo face’s clock', () => {
    vi.useFakeTimers();
    vi.setSystemTime(now);
    let states = { 'sensor.dryer': running(14), 'sensor.washer': running(65) };
    const frame = new PhotoFrame({ api: { getPhotoManifest: async () => [] }, getStates: () => states, getDashboard: () => board });
    const root = frame.render();
    const line = () => root.querySelector('.hd-photoframe__machines').textContent;
    expect(line()).toBe('Dryer 14 min · Washer 1 h 5 min');
    states = {};
    frame._paintClock();
    expect(line()).toBe('');
    frame.destroy();
  });
});
