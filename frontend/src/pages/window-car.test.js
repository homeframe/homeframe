// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';

import { carPart, remoteStartLine } from './window-car.js';

/* The car's remote start (#307): a second tap, then the server's PIN. */

afterEach(() => vi.useRealTimers());

const chipOf = (line) => line.querySelector('.hd-win__chip');

describe('remote start', () => {
  it('takes a second tap, then presses the car’s button', async () => {
    const callService = vi.fn(async () => ({}));
    // Never pressed, a button says `unknown`; it can still be pressed.
    const live = { states: { 'button.rover_remote_start': { state: 'unknown' } }, callService };
    const { line, paint } = remoteStartLine(live, 'button.rover_remote_start');
    paint(live.states);
    expect(line.textContent).toContain('Remote start');
    chipOf(line).click();
    expect(callService).not.toHaveBeenCalled();
    expect(chipOf(line).textContent).toBe('Tap again');
    chipOf(line).click();
    expect(callService).toHaveBeenCalledWith('button', 'press', { target: { entity_id: 'button.rover_remote_start' } });
  });

  it('a first tap alone runs out and starts nothing', () => {
    vi.useFakeTimers();
    const callService = vi.fn();
    const live = { states: { 'button.r': { state: '2026-12-22T10:00:00Z' } }, callService };
    const { line } = remoteStartLine(live, 'button.r');
    chipOf(line).click();
    vi.advanceTimersByTime(4100);
    chipOf(line).click();
    expect(callService).not.toHaveBeenCalled();
    expect(chipOf(line).textContent).toBe('Tap again');
  });

  it('a switch that is on says Running, and stops', () => {
    const callService = vi.fn(async () => ({}));
    const live = { states: { 'switch.rover_remote_start': { state: 'on' } }, callService };
    const { line, paint } = remoteStartLine(live, 'switch.rover_remote_start');
    paint(live.states);
    expect(line.textContent).toContain('Running');
    expect(chipOf(line).textContent).toBe('Stop');
    chipOf(line).click();
    chipOf(line).click();
    expect(callService).toHaveBeenCalledWith('switch', 'turn_off', { target: { entity_id: 'switch.rover_remote_start' } });
  });

  it('says a refusal (no PIN, a wrong one) rather than nothing', async () => {
    const said = vi.fn();
    const live = { states: { 'button.r': { state: 'unknown' } }, callService: vi.fn(async () => { throw Object.assign(new Error('This action requires a PIN'), { code: 'pin_required' }); }) };
    const { line } = remoteStartLine(live, 'button.r', said);
    chipOf(line).click();
    chipOf(line).click();
    await vi.waitFor(() => expect(said).toHaveBeenCalledWith('This action requires a PIN'));
  });

  it('an unavailable car cannot be started', () => {
    const live = { states: { 'button.r': { state: 'unavailable' } }, callService: vi.fn() };
    const { line, paint } = remoteStartLine(live, 'button.r');
    paint(live.states);
    expect(chipOf(line).disabled).toBe(true);
  });

  it('sits in the car’s part after its readings, only where the car has one', () => {
    const live = { states: { 'sensor.b': { state: '78', attributes: {} }, 'button.r': { state: 'unknown' } }, callService: vi.fn() };
    const part = carPart({ live }, { name: 'Rover', battery: 'sensor.b', remote_start: 'button.r' });
    expect([...part.node.querySelectorAll('.hd-win__row')].map((r) => r.textContent)).toEqual(['Battery78%', 'Remote startStart']);
    const plain = carPart({ live }, { name: 'Rover', battery: 'sensor.b' });
    expect(plain.node.textContent).not.toContain('Remote start');
  });
});
