/** Tunarr (#310): the address is saved only once Tunarr says its version. */

import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({ getTunarr: vi.fn(), saveTunarr: vi.fn(), forgetTunarr: vi.fn(), tunarrOptions: vi.fn() }));
vi.mock('../../api', async (importOriginal) => {
  const real = await importOriginal<typeof import('../../api')>();
  return { ...real, api: { ...real.api, ...mocks } };
});

import { Tunarr } from './Tunarr';

beforeEach(() => {
  for (const fn of Object.values(mocks)) fn.mockReset();
  mocks.getTunarr.mockResolvedValue({ configured: false, base_url: '', version: '' });
});

describe('Tunarr', () => {
  it('connects and says the version and how many channels', async () => {
    mocks.saveTunarr.mockResolvedValue({ configured: true, base_url: 'http://tunarr.example:8000', version: '2026.12.1', channels: 4 });
    render(<Tunarr />);
    fireEvent.change(await screen.findByLabelText(/Address/), { target: { value: 'tunarr.example:8000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }));
    expect(await screen.findByText('Connected. Tunarr 2026.12.1, 4 channels.')).toBeTruthy();
    expect(mocks.saveTunarr).toHaveBeenCalledWith({ base_url: 'tunarr.example:8000' });
    expect(screen.getByRole('button', { name: 'Disconnect' })).toBeTruthy();
  });

  it('says why when the address is not Tunarr', async () => {
    mocks.saveTunarr.mockRejectedValue(new Error('That address answered, but not as Tunarr'));
    render(<Tunarr />);
    fireEvent.change(await screen.findByLabelText(/Address/), { target: { value: 'http://router.example' } });
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }));
    expect(await screen.findByText(/not as Tunarr/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Disconnect' })).toBeNull();
  });

  it('disconnects', async () => {
    mocks.getTunarr.mockResolvedValue({ configured: true, base_url: 'http://tunarr.example:8000', version: '2026.12.1' });
    mocks.forgetTunarr.mockResolvedValue({ configured: false, base_url: '', version: '' });
    render(<Tunarr />);
    fireEvent.click(await screen.findByRole('button', { name: 'Disconnect' }));
    expect(await screen.findByText(/Disconnected/)).toBeTruthy();
    expect(mocks.forgetTunarr).toHaveBeenCalled();
  });

  it('converts channel sound by default, and can turn it off', async () => {
    mocks.getTunarr.mockResolvedValue({ configured: true, base_url: 'http://tunarr.example:8000', version: '2026.12.1', convert_sound: true, sound_available: true });
    mocks.tunarrOptions.mockResolvedValue({ configured: true, base_url: 'http://tunarr.example:8000', version: '2026.12.1', convert_sound: false, sound_available: true });
    render(<Tunarr />);
    const box = await screen.findByLabelText('Convert channel sound so every TV can play it');
    expect((box as HTMLInputElement).checked).toBe(true);
    fireEvent.click(box);
    expect(await screen.findByText(/Saved\. The TVs use it within a minute\./)).toBeTruthy();
    expect(mocks.tunarrOptions).toHaveBeenCalledWith({ convert_sound: false });
    expect((screen.getByLabelText('Convert channel sound so every TV can play it') as HTMLInputElement).checked).toBe(false);
  });

  it('says when this server has no ffmpeg to convert with', async () => {
    mocks.getTunarr.mockResolvedValue({ configured: true, base_url: 'http://tunarr.example:8000', version: '2026.12.1', convert_sound: true, sound_available: false });
    render(<Tunarr />);
    expect(await screen.findByText(/This server has no ffmpeg/)).toBeTruthy();
  });

  it('shows no sound option until Tunarr is connected', async () => {
    render(<Tunarr />);
    await screen.findByLabelText(/Address/);
    expect(screen.queryByLabelText('Convert channel sound so every TV can play it')).toBeNull();
  });
});
