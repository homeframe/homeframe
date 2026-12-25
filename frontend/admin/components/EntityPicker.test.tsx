/**
 * Groups in the entity picker open to show their members, and a member that is
 * itself a group opens in turn (backend api/ha.py `group_members`). A member
 * outside the picker's domains is shown but cannot be chosen.
 */

import { fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { EntityInfo } from '../types';

vi.mock('../api', () => ({
  api: {
    searchEntities: vi.fn(),
    listAreas: vi.fn(async () => ({ areas: [] })),
    listDomains: vi.fn(async () => ({ domains: [] })),
    listHaGroups: vi.fn(),
  },
}));

import { api } from '../api';
import { EntityListPicker, EntityPicker, _resetEntityCache } from './EntityPicker';
import { registerCatalog } from '../../src/core/i18n.js';
import adminWords from '../../src/i18n/en/admin';

registerCatalog('en', adminWords);

const mocked = api as unknown as Record<string, ReturnType<typeof vi.fn>>;

function entity(entityId: string, name: string): EntityInfo {
  return {
    entity_id: entityId, domain: entityId.split('.')[0] ?? '', name,
    area_id: null, area_name: null, device_id: null, device_name: null, device_class: null,
    unit_of_measurement: null, icon: null, entity_category: null, disabled: false, hidden: false,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  _resetEntityCache();
  mocked.searchEntities?.mockResolvedValue({
    total: 5,
    entities: [
      entity('group.upstairs', 'Upstairs'),
      entity('group.bedroom', 'Bedroom'),
      entity('light.bed_left', 'Bed left'),
      entity('light.landing', 'Landing'),
      entity('switch.fan', 'Fan'),
    ],
  });
  mocked.listHaGroups?.mockResolvedValue({
    groups: {
      'group.upstairs': ['group.bedroom', 'light.landing', 'switch.fan'],
      'group.bedroom': ['light.bed_left', 'group.upstairs'],
    },
  });
});

afterEach(() => _resetEntityCache());

async function openPicker(domains?: string[]) {
  const onChange = vi.fn();
  render(<EntityPicker value={null} onChange={onChange} domains={domains} label="Light" />);
  fireEvent.click(await screen.findByRole('button', { name: /select an entity/i }));
  return onChange;
}

describe('EntityPicker groups', () => {
  it('opens a group, and a group inside it, and picks a member', async () => {
    const onChange = await openPicker();

    fireEvent.click(await screen.findByRole('button', { name: 'Show the 3 in Upstairs' }));
    const upstairs = screen.getByRole('list', { name: 'In Upstairs' });
    expect(within(upstairs).getByText('Landing')).toBeTruthy();

    fireEvent.click(within(upstairs).getByRole('button', { name: 'Show the 1 in Bedroom' }));
    // The bedroom's way back to upstairs is not offered: it would open forever.
    const bedroom = screen.getByRole('list', { name: 'In Bedroom' });
    expect(within(bedroom).queryByText('Upstairs')).toBeNull();

    fireEvent.click(within(bedroom).getByRole('button', { name: /Bed left/ }));
    expect(onChange).toHaveBeenCalledWith('light.bed_left');
  });

  it('shows a member the picker cannot take, without letting it be chosen', async () => {
    mocked.searchEntities?.mockResolvedValue({
      total: 3,
      entities: [entity('light.upstairs', 'Upstairs lights'), entity('light.landing', 'Landing'), entity('switch.fan', 'Fan')],
    });
    mocked.listHaGroups?.mockResolvedValue({ groups: { 'light.upstairs': ['light.landing', 'switch.fan'] } });
    await openPicker(['light']);

    fireEvent.click(await screen.findByRole('button', { name: 'Show the 2 in Upstairs lights' }));
    const members = screen.getByRole('list', { name: 'In Upstairs lights' });
    expect((within(members).getByRole('button', { name: /Landing/ }) as HTMLButtonElement).disabled).toBe(false);
    expect((within(members).getByRole('button', { name: /Fan/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('still lists everything when the members cannot be had', async () => {
    mocked.listHaGroups?.mockRejectedValue(new Error('Home Assistant is not reachable'));
    await openPicker();
    expect(await screen.findByRole('button', { name: /Upstairs/ })).toBeTruthy();
    expect(screen.queryByRole('button', { name: /^Show the/ })).toBeNull();
  });
});

describe('EntityListPicker', () => {
  it('shows the chosen ones by name, adds from the picker and removes from a chip', async () => {
    const onChange = vi.fn();
    render(<EntityListPicker value={['light.landing']} onChange={onChange} label="Lights" />);
    const chosen = screen.getByRole('list', { name: 'Lights' });
    expect(await within(chosen).findByText('Landing')).toBeTruthy();
    fireEvent.click(within(chosen).getByRole('button', { name: 'Remove Landing' }));
    expect(onChange).toHaveBeenLastCalledWith([]);

    fireEvent.click(await screen.findByRole('button', { name: /select an entity/i }));
    fireEvent.click(await screen.findByText('Fan'));
    expect(onChange).toHaveBeenLastCalledWith(['light.landing', 'switch.fan']);
  });
});

describe('EntityPicker browsing (#307)', () => {
  const placed = (entityId: string, name: string, area: [string, string] | null): EntityInfo => ({
    ...entity(entityId, name), area_id: area?.[0] ?? null, area_name: area?.[1] ?? null,
  });
  beforeEach(() => {
    mocked.searchEntities?.mockResolvedValue({
      total: 4,
      entities: [
        placed('light.kitchen_main', 'Kitchen Main', ['kitchen', 'Kitchen']),
        placed('switch.kettle', 'Kettle', ['kitchen', 'Kitchen']),
        placed('sensor.dryer_status', 'Dryer', ['laundry', 'Laundry']),
        placed('vacuum.downstairs', 'Robot Vacuum', null),
      ],
    });
    mocked.listHaGroups?.mockResolvedValue({ groups: {} });
  });

  it('lists every device under its room, no room last, and picks from an opened room', async () => {
    const onChange = await openPicker();
    fireEvent.click(await screen.findByRole('button', { name: 'By room' }));
    const heads = screen.getAllByRole('button', { expanded: false }).map((b) => b.textContent);
    expect(heads).toEqual(['Kitchen2', 'Laundry1', 'No room1']);
    // Nothing is listed until a room is opened.
    expect(screen.queryByRole('button', { name: /Kettle/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /Kitchen/ }));
    const kitchen = screen.getByRole('list', { name: 'Kitchen' });
    fireEvent.click(within(kitchen).getByRole('button', { name: /Kettle/ }));
    expect(onChange).toHaveBeenCalledWith('switch.kettle');
  });

  it('lists every device under its kind, in words', async () => {
    await openPicker();
    fireEvent.click(await screen.findByRole('button', { name: 'By kind' }));
    const heads = screen.getAllByRole('button', { expanded: false }).map((b) => b.querySelector('bdi')?.textContent);
    expect(heads).toEqual(['Lights', 'Sensors', 'Switches', 'Vacuums']);
  });

  it('a search narrows the groups and opens the ones it leaves', async () => {
    await openPicker();
    fireEvent.click(await screen.findByRole('button', { name: 'By room' }));
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search entities' }), { target: { value: 'dry' } });
    const laundry = screen.getByRole('list', { name: 'Laundry' });
    expect(within(laundry).getByRole('button', { name: /Dryer/ })).toBeTruthy();
    expect(screen.queryByRole('list', { name: 'Kitchen' })).toBeNull();
    expect(screen.queryByRole('button', { name: /Kitchen/ })).toBeNull();
  });
});

describe('EntityPicker rows (#313)', () => {
  it('name a device by the name Home Assistant shows, with its room, and its id only as small print', async () => {
    mocked.searchEntities?.mockResolvedValue({
      total: 3,
      entities: [
        { ...entity('sensor.dryer_status', 'Dryer'), area_id: 'laundry', area_name: 'Laundry' },
        // A device-named entity whose own name is its id: the device's name.
        { ...entity('sensor.washer', 'sensor.washer'), device_name: 'Washer' },
        entity('switch.porch_light_2', ''),
      ],
    });
    mocked.listHaGroups?.mockResolvedValue({ groups: {} });
    await openPicker();
    const dryer = await screen.findByRole('button', { name: /Dryer/ });
    expect(dryer.querySelector('.hda-picker__name')?.textContent).toBe('Dryer');
    expect(dryer.querySelector('.hda-picker__sub .hda-picker__where')?.textContent).toBe('Laundry');
    expect(dryer.querySelector('.hda-picker__sub .hda-picker__id')?.textContent).toBe('sensor.dryer_status');
    const names = [...document.querySelectorAll('.hda-picker__option .hda-picker__name')].map((n) => n.textContent);
    expect(names).toContain('Washer');
    expect(names).toContain('Porch light 2');
    expect(names).not.toContain('sensor.washer');
  });
});
