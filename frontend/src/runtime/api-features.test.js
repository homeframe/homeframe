/**
 * A feature the house switched off is not asked about (runtime/api.js): every
 * window board read the countdowns, trash day, the air and energy on boot and
 * again on their timers, with all four off (the house, December 2026).
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { setFeaturesOff } from '../core/features.js';
import { createApi } from './api.js';

const realFetch = globalThis.fetch;

afterEach(() => {
  setFeaturesOff(null);
  globalThis.fetch = realFetch;
});

function stubFetch() {
  const asked = [];
  globalThis.fetch = vi.fn(async (url) => {
    asked.push(new URL(String(url)).pathname);
    return new Response(JSON.stringify({ countdowns: [{ title: 'x' }], trash: { when: 'today' }, air: [{ kind: 'uv' }], on: true }), {
      status: 200, headers: { 'content-type': 'application/json' },
    });
  });
  return asked;
}

describe('features that are off', () => {
  it('are answered empty without a request', async () => {
    setFeaturesOff(['countdowns', 'trash_day', 'air_quality', 'energy_screens']);
    const asked = stubFetch();
    const api = createApi();
    expect(await api.countdowns()).toEqual([]);
    expect(await api.trashDay()).toBeNull();
    expect(await api.air()).toEqual([]);
    expect(await api.airReadings()).toBeNull();
    expect(await api.energyNow()).toEqual({ on: false });
    expect(asked).toEqual([]);
  });

  it('are asked about when on', async () => {
    setFeaturesOff([]);
    const asked = stubFetch();
    const api = createApi();
    expect(await api.countdowns()).toEqual([{ title: 'x' }]);
    expect(await api.trashDay()).toEqual({ when: 'today' });
    expect(await api.air()).toEqual([{ kind: 'uv' }]);
    expect(await api.airReadings()).toMatchObject({ on: true });
    expect((await api.energyNow())?.on).toBe(true);
    expect(asked).toEqual(['/api/standalone/countdowns/next', '/api/standalone/trash/next', '/api/air/now', '/api/air/readings', '/api/energy/now']);
  });
});
