import { describe, expect, it } from 'vitest';

import { applianceCountdowns, applianceLeft, leftText, windowCountdowns } from './appliance-left.js';

/* How long a running washer or dryer has left (#307): the clock's and the
 * resting face's "Dryer 14 min", from the tile that says Done. */

const now = Date.parse('2026-12-22T18:00:00Z');
const at = (ms) => new Date(now + ms).toISOString();
const running = (extra = {}) => ({ state: 'running', last_changed: at(-600_000), attributes: { device_class: 'enum', ...extra } });

describe('how long it has left', () => {
  const tile = { kind: 'appliance', entity: 'sensor.dryer_status', ends_entity: 'sensor.dryer_ends', label: 'Dryer' };

  it('counts down to the finish time its device says', () => {
    const states = {
      'sensor.dryer_status': running(),
      'sensor.dryer_ends': { state: at(14 * 60_000 - 5_000), attributes: { device_class: 'timestamp' } },
    };
    expect(applianceLeft(tile, states, {}, now)).toBe(14);
  });

  it('counts a time left down from when it was said', () => {
    const states = {
      'sensor.dryer_status': running(),
      'sensor.dryer_ends': { state: '20', last_updated: at(-6 * 60_000), attributes: { device_class: 'duration', unit_of_measurement: 'min' } },
    };
    expect(applianceLeft(tile, states, {}, now)).toBe(14);
    states['sensor.dryer_ends'] = { state: '1:05:00', last_updated: at(0), attributes: {} };
    expect(applianceLeft(tile, states, {}, now)).toBe(65);
  });

  it('reads the machine’s own attributes when no sensor is paired', () => {
    const bare = { kind: 'appliance', entity: 'sensor.washer', label: 'Washer' };
    expect(applianceLeft(bare, { 'sensor.washer': running({ remaining_time: 9 }) }, {}, now)).toBe(9);
    expect(applianceLeft(bare, { 'sensor.washer': running({ end_time: at(30 * 60_000) }) }, {}, now)).toBe(30);
  });

  it('says nothing while it is not running, or when nothing says, or once the time is past', () => {
    const states = {
      'sensor.dryer_status': { state: 'finished', last_changed: at(-1000), attributes: { device_class: 'enum' } },
      'sensor.dryer_ends': { state: at(14 * 60_000), attributes: { device_class: 'timestamp' } },
    };
    expect(applianceLeft(tile, states, {}, now)).toBeNull();
    expect(applianceLeft({ ...tile, ends_entity: undefined }, { 'sensor.dryer_status': running() }, {}, now)).toBeNull();
    states['sensor.dryer_status'] = running();
    states['sensor.dryer_ends'] = { state: at(-60_000), attributes: { device_class: 'timestamp' } };
    expect(applianceLeft(tile, states, {}, now)).toBeNull();
  });

  it('says it short', () => {
    expect(leftText(14)).toBe('14 min');
    expect(leftText(60)).toBe('1 h');
    expect(leftText(65)).toBe('1 h 5 min');
  });

  it('lists the board’s running machines, soonest first, each once', () => {
    const tiles = [
      { kind: 'light', entity: 'light.k' },
      { kind: 'appliance', entity: 'sensor.washer', label: 'Washer' },
      { kind: 'appliance', entity: 'sensor.dryer', label: 'Dryer' },
      { kind: 'appliance', entity: 'sensor.dryer', label: 'Dryer' },
    ];
    const states = {
      'sensor.washer': running({ remaining_time: 40 }),
      'sensor.dryer': running({ remaining_time: 14 }),
    };
    expect(applianceCountdowns(tiles, states, () => ({}), now).map((c) => c.text)).toEqual(['Dryer 14 min', 'Washer 40 min']);
  });

  it('a face counting down is painted again on the minute, and stops when none runs', () => {
    const w = {};
    const config = { tiles: [{ kind: 'appliance', entity: 'sensor.dryer', label: 'Dryer' }] };
    const live = { 'sensor.dryer': { state: 'running', last_changed: new Date().toISOString(), attributes: { remaining_time: 14 } } };
    expect(windowCountdowns(w, config, live).map((c) => c.text)).toEqual(['Dryer 14 min']);
    expect(w.countingDown).toBe(true);
    windowCountdowns(w, config, { 'sensor.dryer': { state: 'off', attributes: {} } });
    expect(w.countingDown).toBe(false);
  });
});
