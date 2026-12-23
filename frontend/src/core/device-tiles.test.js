import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

import { DONE_FOR_MS, MEMORY_KEY, SETTLE_MS, appliancePhase, keepMemory, keptMemory, kindsFor, lockNeedsLook, powerText, watts } from './device-tiles.js';

/* The server's cases (backend/tests/unit/test_device_tiles.py reads the same file). */
const CASES = JSON.parse(readFileSync(resolve(import.meta.dirname, '../../../backend/tests/fixtures/device_tile_cases.json'), 'utf8'));

describe('which tile a device makes', () => {
  it.each(CASES.kinds)('a $domain ($device_class, $unit) is $kinds', (c) => {
    expect(kindsFor({ domain: c.domain, device_class: c.device_class, unit: c.unit })).toEqual(c.kinds);
  });
});

describe('power now', () => {
  it('reads watts in any unit and says them short', () => {
    expect(watts({ state: '1.25', attributes: { unit_of_measurement: 'kW' } })).toBe(1250);
    expect(watts({ state: 'unavailable', attributes: {} })).toBeNull();
    expect(powerText(640.4)).toEqual({ value: '640', unit: ' W' });
    expect(powerText(1250)).toEqual({ value: '1.3', unit: ' kW' });
    expect(powerText(null)).toBeNull();
  });
});

describe('an appliance finishing', () => {
  const now = Date.parse('2026-12-22T18:00:00Z');
  const ago = (ms) => new Date(now - ms).toISOString();
  it('a running sensor is running, and done for a while after it goes off', () => {
    const tile = { entity: 'binary_sensor.washer_running' };
    expect(appliancePhase(tile, { state: 'on', last_changed: ago(60_000) }, {}, now).phase).toBe('running');
    expect(appliancePhase(tile, { state: 'off', last_changed: ago(60_000) }, {}, now).phase).toBe('done');
    expect(appliancePhase(tile, { state: 'off', last_changed: ago(DONE_FOR_MS + 1) }, {}, now).phase).toBe('idle');
  });
  it('a tap puts "Done" away until it finishes again', () => {
    const tile = { entity: 'binary_sensor.washer_running' };
    const memory = { seen: now - 1000 };
    expect(appliancePhase(tile, { state: 'off', last_changed: ago(60_000) }, memory, now).phase).toBe('idle');
    expect(appliancePhase(tile, { state: 'off', last_changed: ago(10) }, memory, now).phase).toBe('done');
  });
  it('a machine that says words', () => {
    const tile = { entity: 'sensor.dishwasher_status' };
    expect(appliancePhase(tile, { state: 'Main wash', last_changed: ago(1) }, {}, now).phase).toBe('running');
    expect(appliancePhase(tile, { state: 'Finished', last_changed: ago(1) }, {}, now).phase).toBe('done');
    expect(appliancePhase(tile, { state: 'Ready', last_changed: ago(1) }, {}, now).phase).toBe('idle');
    expect(appliancePhase(tile, { state: 'unavailable' }, {}, now).phase).toBe('unknown');
  });
  it('a plug: done once the power has stayed low after it ran, not at the first pause', () => {
    const tile = { entity: 'sensor.washer_power' };
    const plug = (w) => ({ state: String(w), attributes: { unit_of_measurement: 'W', device_class: 'power' } });
    const memory = {};
    expect(appliancePhase(tile, plug(2), memory, now).phase).toBe('idle');
    expect(appliancePhase(tile, plug(450), memory, now).phase).toBe('running');
    expect(appliancePhase(tile, plug(1), memory, now + 1000).phase).toBe('running');
    const done = appliancePhase(tile, plug(1), memory, now + 1000 + SETTLE_MS);
    expect(done.phase).toBe('done');
    expect(done.since).toBe(now + 1000);
    // Somebody tapped it: quiet again.
    memory.seen = now + 2000 + SETTLE_MS;
    expect(appliancePhase(tile, plug(1), memory, now + 3000 + SETTLE_MS).phase).toBe('idle');
    // A custom threshold: a dishwasher that idles at 8 W.
    expect(appliancePhase({ ...tile, threshold: 10 }, plug(8), {}, now).phase).toBe('idle');
  });
});

describe("an appliance's memory survives a reload", () => {
  const store = () => {
    const map = new Map();
    return { getItem: (k) => map.get(k) ?? null, setItem: (k, v) => map.set(k, String(v)), map };
  };
  const tile = { kind: 'appliance', entity: 'sensor.washer_power' };
  const plug = (value) => ({ state: String(value), attributes: { device_class: 'power', unit_of_measurement: 'W' } });
  const now = Date.parse('2026-12-20T10:00:00Z');

  it('a plug that finished still says Done after a reload, and a tap stays tapped', () => {
    const storage = store();
    const memory = keptMemory(tile.entity, storage, now);
    appliancePhase(tile, plug(450), memory, now);
    appliancePhase(tile, plug(1), memory, now + 1000);
    expect(appliancePhase(tile, plug(1), memory, now + 1000 + SETTLE_MS).phase).toBe('done');
    expect(keepMemory(tile.entity, memory, storage)).toBe(true);
    expect(keepMemory(tile.entity, memory, storage)).toBe(false);
    // The page reloads: a fresh screen reads what it kept.
    const after = keptMemory(tile.entity, storage, now + 2000 + SETTLE_MS);
    expect(appliancePhase(tile, plug(1), after, now + 2000 + SETTLE_MS).phase).toBe('done');
    // Somebody taps it, the page reloads again: still quiet.
    keepMemory(tile.entity, { ...after, seen: now + 3000 + SETTLE_MS }, storage);
    const tapped = keptMemory(tile.entity, storage, now + 4000 + SETTLE_MS);
    expect(appliancePhase({ kind: 'appliance', entity: 'binary_sensor.washer' }, { state: 'off', last_changed: new Date(now + 2500 + SETTLE_MS).toISOString() }, tapped, now + 4000 + SETTLE_MS).phase).toBe('idle');
  });

  it('drops what has run out, and anything that is not a time', () => {
    const storage = store();
    storage.setItem(MEMORY_KEY + tile.entity, JSON.stringify({ doneAt: now - DONE_FOR_MS - 1, seen: 'x', ran: now - 10, extra: 1 }));
    expect(keptMemory(tile.entity, storage, now)).toEqual({ ran: now - 10, low: null, doneAt: null, seen: null });
    storage.setItem(MEMORY_KEY + tile.entity, '{not json');
    expect(keptMemory(tile.entity, storage, now)).toEqual({});
    expect(keptMemory(tile.entity, null, now)).toEqual({});
    expect(keepMemory(tile.entity, {}, null)).toBe(false);
  });
});

describe('quiet until it matters', () => {
  it('a lock wants a look only open, unlocked or stuck', () => {
    expect(['locked', 'unlocked', 'jammed', 'locking'].map(lockNeedsLook)).toEqual([false, true, true, false]);
  });
});
