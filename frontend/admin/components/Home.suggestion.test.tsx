/** Home's one suggestion at a time (review, Dec 29): Not now, Stop suggesting, See everything. */

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../api', async (importOriginal) => {
  const real = await importOriginal<typeof import('../api')>();
  return {
    ...real,
    api: {
      ...real.api,
      liveAlerts: vi.fn(async () => ({ alerts: [] })),
      getSetupProgress: vi.fn(async () => null),
      moments: vi.fn(async () => ({ settings: { doorbell: true }, doorbells: [] })),
      listPeople: vi.fn(async () => ({ people: [{}, {}] })),
    },
  };
});
vi.mock('../tvhub', async (importOriginal) => {
  const real = await importOriginal<typeof import('../tvhub')>();
  return { ...real, tvHub: { ...real.tvHub, health: vi.fn(async () => ({ checkin: null })) } };
});

import type { FeatureInfo } from '../api/features';
import type { HouseStatus, StatusScreen } from '../api';
import { HouseStatusContext } from '../lib/houseStatus';
import { _resetSuggestions } from '../lib/suggestions';
import { _setFeatures } from './features/useFeatures';
import { Home } from './Home';

const DEN: StatusScreen = {
  id: 'den', source: 'panel', kind: 'wall', name: 'Den screen', room_id: null, href: '#/screens/panel/den',
  status: { state: 'working', word: 'Working', tone: 'ok', detail: '', seen: null },
};
const status: HouseStatus = {
  screens: [DEN], counts: { total: 1, working: 1, attention: 0, setup: 0 }, ha: { configured: true, connected: true },
};
const feature = (id: string): FeatureInfo => ({
  id, name: id, tier: 'optional', maturity: 'stable', maturity_note: '', summary: '', devices: [], where: '', help: '',
  enabled: false, state: 'ready', builds_on: [], needs: [],
});

const home = () => render(
  <HouseStatusContext.Provider value={{ status, refresh: () => undefined }}>
    <Home />
  </HouseStatusContext.Provider>,
);

beforeEach(() => {
  _resetSuggestions();
  _setFeatures({ migrated: 'fresh', attention: [], dependencies: [], features: ['chores', 'kids', 'calendar', 'music'].map(feature) });
});

describe('Home, once a screen works', () => {
  it('asks what the home should do, one outcome at a time', async () => {
    home();
    await waitFor(() => expect(document.querySelectorAll('[data-suggestion]')).toHaveLength(1));
    expect(screen.getByRole('heading', { name: 'What do you want your home to do?' })).toBeTruthy();
    expect(document.querySelector('[data-suggestion]')!.getAttribute('data-suggestion')).toBe('goal:calendar');
    expect(screen.getByRole('link', { name: 'See everything' }).getAttribute('href')).toBe('#/features/goals');
  });

  it('puts one away with Not now: no other takes its place this visit, and the next one is offered next time', async () => {
    const { unmount } = home();
    fireEvent.click(await screen.findByRole('button', { name: 'Not now' }));
    expect(document.querySelector('[data-suggestion]')).toBeNull();
    unmount();
    home();
    await waitFor(() => expect(document.querySelector('[data-suggestion]')?.getAttribute('data-suggestion')).toBe('goal:door'));
  });

  it('stops suggesting for good with Stop suggesting', async () => {
    const { unmount } = home();
    fireEvent.click(await screen.findByRole('button', { name: 'Stop suggesting' }));
    expect(document.querySelector('[data-suggestion]')).toBeNull();
    expect(screen.getByText(/No more suggestions here/)).toBeTruthy();
    unmount();
    home();
    await screen.findByText('Needs attention');
    expect(document.querySelector('[data-suggestion]')).toBeNull();
  });
});
