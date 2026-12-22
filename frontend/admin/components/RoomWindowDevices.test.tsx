import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

/* Tiles for any device (src/core/device-tiles.js): picked from a list, never
 * typed; the kind of tile chosen from what the device is, and changeable. */

const mocks = vi.hoisted(() => ({
  roomWindow: vi.fn(), publishRoomWindow: vi.fn(), windowTemplates: vi.fn(),
  searchEntities: vi.fn(), listAreas: vi.fn(), listHaGroups: vi.fn(), listDomains: vi.fn(),
}));
vi.mock('../api', async (importOriginal) => {
  const real = await importOriginal<typeof import('../api')>();
  return { ...real, api: { ...real.api, ...mocks } };
});

import { registerCatalog } from '../../src/core/i18n.js';
import adminWords from '../../src/i18n/en/admin';
import { RoomWindow } from './RoomWindow';
import { _resetEntityCache } from './EntityPicker';

registerCatalog('en', adminWords);

const entity = (entity_id: string, name: string, area_id: string | null, extra: Record<string, unknown> = {}) => ({
  entity_id, name, area_id, area_name: area_id ? 'Kitchen' : null, domain: entity_id.split('.')[0]!, device_id: null,
  device_name: null, device_class: null, unit_of_measurement: null, icon: null, entity_category: null, disabled: false,
  hidden: false, ...extra,
});
const ENTITIES = [
  entity('sensor.washer_power', 'Washer power', 'kitchen', { device_class: 'power', unit_of_measurement: 'W' }),
  entity('lock.back_door', 'Back door', null),
  entity('button.restart', 'Restart', 'kitchen'),
];

const PLAN = {
  room: { id: 'kitchen', name: 'Kitchen' },
  board_id: 'kitchen-window',
  exists: true,
  candidates: [
    { key: 'lights', kind: 'light', label: 'Kitchen lights', entity: 'light.kitchen' },
    ...Array.from({ length: 6 }, (_, i) => ({ key: `fan:fan.f${i}`, kind: 'fan', label: `Fan ${i}`, entity: `fan.f${i}` })),
  ],
  scenes: [],
  pick: { tiles: [{ key: 'lights', label: 'Kitchen lights' }], scenes: [] },
  unmatched: [],
  panels: [],
};

beforeEach(() => {
  _resetEntityCache();
  mocks.roomWindow.mockReset();
  mocks.roomWindow.mockResolvedValue(PLAN);
  mocks.windowTemplates.mockResolvedValue({ templates: [] });
  mocks.publishRoomWindow.mockResolvedValue({ ok: true, board_id: 'kitchen-window', version: 2, assigned: [] });
  mocks.searchEntities.mockResolvedValue({ entities: ENTITIES, total: ENTITIES.length });
  mocks.listAreas.mockResolvedValue({ areas: [{ area_id: 'kitchen', name: 'Kitchen', floor_id: null }] });
  mocks.listHaGroups.mockResolvedValue({ groups: {} });
  mocks.listDomains.mockResolvedValue({ domains: [] });
});

describe('adding a device to a room’s board', () => {
  it('picks from the room’s own devices, gives the tile it suits, and its kind can change', async () => {
    render(<RoomWindow roomId="kitchen" />);
    fireEvent.click(await screen.findByRole('button', { name: /Add a device/ }));
    const dialog = await screen.findByRole('dialog', { name: 'Choose Add a device' });
    // The room's own first: the back door is in no area, a button makes no tile.
    await waitFor(() => expect(within(dialog).getByText('Washer power')).toBeTruthy());
    expect(within(dialog).queryByText('Back door')).toBe(null);
    expect(within(dialog).queryByText('Restart')).toBe(null);
    fireEvent.click(within(dialog).getByText('Washer power'));
    const kind = screen.getByLabelText('Tile for Washer power') as HTMLSelectElement;
    expect(kind.value).toBe('power');
    expect([...kind.options].map((o) => o.textContent)).toEqual(['Power now', 'Appliance finished', 'Sensor']);
    fireEvent.change(kind, { target: { value: 'appliance' } });
    // Every area, for the rest of the house.
    fireEvent.click(screen.getByRole('button', { name: /Add a device/ }));
    const again = await screen.findByRole('dialog', { name: 'Choose Add a device' });
    fireEvent.change(within(again).getByLabelText('Area'), { target: { value: '' } });
    fireEvent.click(within(again).getByText('Back door'));
    fireEvent.click(screen.getByRole('button', { name: 'Publish changes' }));
    await waitFor(() => expect(mocks.publishRoomWindow).toHaveBeenCalled());
    expect(mocks.publishRoomWindow.mock.calls[0]![1].tiles).toEqual([
      { key: 'lights', label: 'Kitchen lights' },
      { key: 'device:sensor.washer_power', label: 'Washer power', kind: 'appliance' },
      { key: 'device:lock.back_door', label: 'Back door', kind: 'lock' },
    ]);
  });

  it('more than six tiles: the rest on page 2', async () => {
    render(<RoomWindow roomId="kitchen" />);
    for (let i = 0; i < 6; i += 1) fireEvent.click(await screen.findByRole('button', { name: `+ Fan ${i}` }));
    expect(screen.getByText('Page 1')).toBeTruthy();
    expect(screen.getByText('Page 2')).toBeTruthy();
    expect(screen.getByText(/6 tiles fit on a page/)).toBeTruthy();
    expect(screen.getByText('Tiles (7/24)')).toBeTruthy();
  });
});
