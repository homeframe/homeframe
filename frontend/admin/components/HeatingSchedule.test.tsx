/**
 * The heating schedule's house settings (#398): the thermostats with a
 * schedule, each one's switch, a draft until Save, and a thermostat added
 * here sent with no plan so the server gives it the plain one.
 */

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

vi.mock('../api', () => {
  class MockApiError extends Error {}
  return {
    ApiError: MockApiError,
    api: {
      searchEntities: vi.fn(async () => ({ total: 0, entities: [] })),
      listAreas: vi.fn(async () => ({ areas: [] })),
      listDomains: vi.fn(async () => ({ domains: [] })),
    },
  };
});
vi.mock('../api/heating', () => ({
  heatingApi: { heatingSettings: vi.fn(), saveHeatingSettings: vi.fn() },
}));

import { heatingApi } from '../api/heating';
import { bodyOf, HeatingSchedule } from './HeatingSchedule';

const mocked = heatingApi as unknown as Record<string, ReturnType<typeof vi.fn>>;

const DAYS = { weekdays: [{ at: '06:30', temp: 68 }], weekend: [{ at: '08:00', temp: 68 }] };
const SETTINGS = {
  unit: 'F' as const,
  schedules: [{ entity_id: 'climate.hallway', on: true, by_day: false, days: DAYS }],
  lock: 'anyone' as const,
  hide_from_kids: true,
  away: 'keep' as const,
  away_temp: 60,
  away_entity: '',
  feature_on: true,
  step: 1,
  min: 45,
  max: 90,
  names: { 'climate.hallway': 'Hallway' },
  status: { 'climate.hallway': { now: { temp: 68, why: 'schedule' }, held: true } },
};

afterEach(() => {
  for (const fn of Object.values(mocked)) fn.mockReset();
});

describe('HeatingSchedule', () => {
  it('lists each thermostat with what it is set to now, and saves a switch and the lock', async () => {
    mocked.heatingSettings?.mockResolvedValue(SETTINGS);
    mocked.saveHeatingSettings?.mockImplementation(async (body) => ({ ...SETTINGS, ...body }));
    render(<HeatingSchedule />);
    expect(await screen.findByText('Hallway')).toBeTruthy();
    expect(screen.getByText('68°, held by hand')).toBeTruthy();
    const save = screen.getByRole('button', { name: 'Save' }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.click(screen.getByRole('switch', { name: 'Schedule on for Hallway' }));
    fireEvent.click(screen.getByRole('button', { name: "Only with a grown-up's PIN" }));
    expect(save.disabled).toBe(false);
    fireEvent.click(save);
    await waitFor(() => expect(mocked.saveHeatingSettings).toHaveBeenCalled());
    const body = mocked.saveHeatingSettings?.mock.calls[0]?.[0];
    expect(body.lock).toBe('pin');
    expect(body.schedules).toEqual([{ entity_id: 'climate.hallway', on: false, by_day: false, days: DAYS }]);
    expect(await screen.findByText('Saved')).toBeTruthy();
  });

  it('says the feature is off, and asks the away temperature only when it is used', async () => {
    mocked.heatingSettings?.mockResolvedValue({ ...SETTINGS, feature_on: false, schedules: [] });
    render(<HeatingSchedule />);
    expect(await screen.findByText(/off under Features/)).toBeTruthy();
    expect(screen.getByText('No thermostat has a schedule yet.')).toBeTruthy();
    // The empty state's way forward is the picker (the admin crawl's empty-state check).
    const empty = screen.getByText('No thermostat has a schedule yet.').closest('[data-empty-state]') as HTMLElement;
    expect(empty.querySelector('button.hda-picker__trigger')).toBeTruthy();
    expect(screen.queryByLabelText('Away temperature (°F)')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Set the away temperature' }));
    expect(screen.getByLabelText('Away temperature (°F)')).toBeTruthy();
  });

  it('sends a newly added thermostat with no plan', () => {
    const added = { ...SETTINGS, schedules: [{ entity_id: 'climate.upstairs', on: true, by_day: false, days: {} }] };
    expect(bodyOf(added).schedules).toEqual([{ entity_id: 'climate.upstairs', on: true }]);
  });
});
