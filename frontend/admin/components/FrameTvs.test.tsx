/**
 * Samsung Frame TVs under Pictures (#398): the address is asked in the empty
 * state, a new TV opens on its photos and shows nothing until switched on,
 * what the last look came to is in words, and a refusal is said in the
 * admin's own words.
 */

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../api/artTvs', () => ({
  artTvsApi: { list: vi.fn(), add: vi.fn(), save: vi.fn(), pair: vi.fn(), change: vi.fn(), remove: vi.fn() },
}));
vi.mock('./screen/LeaveOutPeople', () => ({ LeaveOutPeople: () => null }));
vi.mock('../tvhub', async (importOriginal) => {
  const real = await importOriginal<typeof import('../tvhub')>();
  return { ...real, tvHub: { ...real.tvHub, listAlbums: vi.fn(async () => [{ id: 'trips', name: 'Trips', kind: 'upload', count: 4, images: [] }]) } };
});

import { ApiError } from '../api';
import { artTvsApi, type ArtTv } from '../api/artTvs';
import { NO_RULES } from '../api/frames';
import { FrameTvs, outcomeWords } from './FrameTvs';

const api = vi.mocked(artTvsApi);
const HALL: ArtTv = {
  id: 'hall0001', name: 'Hall', host: '192.0.2.40', model: 'QN43LS03B', year: 2022, on: false, every: 24, room_id: null,
  albums: [], leave_out: [], rules: NO_RULES, trust_standby: false, paired: true, standby_in_art: false,
  status: { outcome: '', stopped: '', changed_at: null, checked_at: null, pictures: 0 },
};
const NONE = { feature_on: false, tvs: [], rooms: [{ id: 'den', name: 'Den' }] };
const ONE = { ...NONE, feature_on: true, tvs: [HALL] };

beforeEach(() => { api.list.mockResolvedValue(NONE); });
afterEach(() => { vi.clearAllMocks(); });

describe('FrameTvs', () => {
  it('connects a TV by its address and opens its photos, to be switched on there', async () => {
    api.add.mockResolvedValue(ONE);
    api.save.mockResolvedValue({ ...ONE, tvs: [{ ...HALL, on: true, albums: ['trips'] }] });
    render(<FrameTvs />);
    const empty = (await screen.findByText('No Frame TV yet.')).closest('[data-empty-state]') as HTMLElement;
    expect(empty.querySelector('button')).toBeTruthy();
    fireEvent.change(screen.getByLabelText("The TV's IP address"), { target: { value: ' 192.0.2.40 ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Connect the TV' }));
    await waitFor(() => expect(api.add).toHaveBeenCalledWith('192.0.2.40'));

    fireEvent.click(await screen.findByLabelText('Show photos on this TV'));
    fireEvent.change(screen.getByLabelText('Which photos'), { target: { value: 'own' } });
    const save = screen.getByRole('button', { name: 'Save' }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.click(await screen.findByLabelText('Trips (4)'));
    fireEvent.click(save);
    await waitFor(() => expect(api.save).toHaveBeenCalled());
    expect(api.save.mock.calls[0]?.[1]).toMatchObject({ on: true, every: 24, albums: ['trips'], room_id: null });
  });

  it('says a refusal in its own words', async () => {
    api.add.mockRejectedValue(new ApiError('[object Object]', 409, { detail: { code: 'standby', error: 'x' } }));
    render(<FrameTvs />);
    fireEvent.change(await screen.findByLabelText("The TV's IP address"), { target: { value: '192.0.2.40' } });
    fireEvent.click(screen.getByRole('button', { name: 'Connect the TV' }));
    expect(await screen.findByText(/Turn the TV on first, so it can ask/)).toBeTruthy();
  });

  it('offers to connect again when the TV forgot Homeframe, and says why it stopped', async () => {
    const stopped = { ...HALL, on: true, status: { ...HALL.status, outcome: 'not_paired', stopped: 'not_paired' } };
    api.list.mockResolvedValue({ ...ONE, tvs: [stopped] });
    api.pair.mockResolvedValue({ ...ONE, tvs: [{ ...HALL, on: true }] });
    render(<FrameTvs />);
    expect(await screen.findByText(outcomeWords('not_paired'))).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /^Connect .*Hall.* again$/ }));
    expect(await screen.findByText('The TV lets Homeframe in again.')).toBeTruthy();
  });

  it('says what Change now came to, as an error when the picture stayed', async () => {
    const on = { ...ONE, tvs: [{ ...HALL, on: true }] };
    api.list.mockResolvedValue(on);
    api.change.mockResolvedValue({ ...on, outcome: 'watching' });
    render(<FrameTvs />);
    fireEvent.click(await screen.findByRole('button', { name: /^Change the picture on/ }));
    expect(await screen.findByText('The TV is not in Art Mode. The photo waits.')).toBeTruthy();
  });

  it('asks about standby only on a model where it can mean Art Mode', async () => {
    api.list.mockResolvedValue({ ...ONE, tvs: [{ ...HALL, standby_in_art: true }] });
    render(<FrameTvs />);
    fireEvent.click(await screen.findByRole('button', { name: /^Settings for/ }));
    expect(await screen.findByLabelText(/even when the TV says it is on standby/)).toBeTruthy();
  });
});
