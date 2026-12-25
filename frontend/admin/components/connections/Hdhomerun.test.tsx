/** HDHomeRun (#314): saved only once the tuner answers; Find offers tuners; Test says tuners, channels and guide; networks are picked from lists. */

import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({
  getHdhomerun: vi.fn(), saveHdhomerun: vi.fn(), forgetHdhomerun: vi.fn(),
  findHdhomerun: vi.fn(), testHdhomerun: vi.fn(), hdhomerunOptions: vi.fn(),
}));
vi.mock('../../api', async (importOriginal) => {
  const real = await importOriginal<typeof import('../../api')>();
  return { ...real, api: { ...real.api, ...mocks } };
});

import { Hdhomerun } from './Hdhomerun';

const NONE = { configured: false, base_url: '', model: '', name: '', firmware: '', tuner_count: 0, guide: true, networks: {}, channels: [], network_channels: [], error: '', guide_error: '' };
const CONNECTED = {
  ...NONE, configured: true, base_url: 'http://tuner.example', model: 'HDFX-4K', name: 'HDHomeRun FLEX 4K', firmware: '20261224', tuner_count: 4,
  channels: [{ number: '4.1', name: 'KAAA' }, { number: '7.1', name: 'KCCC' }],
  network_channels: [
    { network: 'ABC', number: '4.1', from_guide: true, picked: false },
    { network: 'CBS', number: '7.1', from_guide: true, picked: false },
  ],
};

beforeEach(() => {
  for (const fn of Object.values(mocks)) fn.mockReset();
  mocks.getHdhomerun.mockResolvedValue(NONE);
});

describe('HDHomeRun', () => {
  it('connects and says the tuner, its tuners and its channels', async () => {
    mocks.saveHdhomerun.mockResolvedValue(CONNECTED);
    render(<Hdhomerun />);
    fireEvent.change(await screen.findByLabelText(/Address/), { target: { value: 'tuner.example' } });
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }));
    expect(await screen.findByText('Connected to HDHomeRun FLEX 4K, 4 tuners, 2 channels.')).toBeTruthy();
    expect(mocks.saveHdhomerun).toHaveBeenCalledWith({ base_url: 'tuner.example' });
    expect(screen.getByRole('button', { name: 'Disconnect' })).toBeTruthy();
  });

  it('says why when the address is not a tuner', async () => {
    mocks.saveHdhomerun.mockRejectedValue(new Error('That address answered, but not as an HDHomeRun'));
    render(<Hdhomerun />);
    fireEvent.change(await screen.findByLabelText(/Address/), { target: { value: 'http://router.example' } });
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }));
    expect(await screen.findByText(/not as an HDHomeRun/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Disconnect' })).toBeNull();
  });

  it('finds a tuner on the network and connects to the one picked', async () => {
    mocks.findHdhomerun.mockResolvedValue({ tuners: [{ base_url: 'http://tuner.example', name: 'HDHomeRun FLEX 4K', model: 'HDFX-4K', tuner_count: 4 }] });
    mocks.saveHdhomerun.mockResolvedValue(CONNECTED);
    render(<Hdhomerun />);
    fireEvent.click(await screen.findByRole('button', { name: 'Find on the network' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Use HDHomeRun FLEX 4K (4 tuners)' }));
    expect(await screen.findByText(/Connected to HDHomeRun FLEX 4K/)).toBeTruthy();
    expect(mocks.saveHdhomerun).toHaveBeenCalledWith({ base_url: 'http://tuner.example' });
  });

  it('tests: tuners free, channels with the encrypted ones left out, and the guide', async () => {
    mocks.getHdhomerun.mockResolvedValue(CONNECTED);
    mocks.testHdhomerun.mockResolvedValue({ ok: true, model: 'HDFX-4K', tuner_count: 4, free_tuners: 3, channels: 70, drm_skipped: 5, guide: 'ok' });
    render(<Hdhomerun />);
    fireEvent.click(await screen.findByRole('button', { name: 'Test' }));
    expect(await screen.findByText('4 tuners, 3 free. 70 channels (5 encrypted ones left out). The guide answers.')).toBeTruthy();
  });

  it('a network is picked from the channels, or left to the guide', async () => {
    mocks.getHdhomerun.mockResolvedValue(CONNECTED);
    mocks.hdhomerunOptions.mockResolvedValue({ ...CONNECTED, networks: { CBS: '4.1' } });
    render(<Hdhomerun />);
    const cbs = await screen.findByLabelText(/^CBS/);
    expect(screen.getAllByRole('option', { name: 'From the guide: 7.1 KCCC' })).toHaveLength(1);
    fireEvent.change(cbs, { target: { value: '4.1' } });
    expect(mocks.hdhomerunOptions).toHaveBeenCalledWith({ networks: { CBS: '4.1' } });
    expect(await screen.findByText('Saved.')).toBeTruthy();
  });
});
