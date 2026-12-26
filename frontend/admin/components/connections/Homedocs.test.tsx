/** Homedocs: the house guide's share link, saved only once it shares pages, and never shown again. */

import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({ getHouseGuide: vi.fn(), saveHouseGuide: vi.fn(), forgetHouseGuide: vi.fn(), houseGuideOptions: vi.fn() }));
vi.mock('../../api', async (importOriginal) => {
  const real = await importOriginal<typeof import('../../api')>();
  return { ...real, api: { ...real.api, ...mocks } };
});

import { Homedocs } from './Homedocs';

const LINK = 'http://homedocs.example:8098/s/abc.def';

beforeEach(() => {
  for (const fn of Object.values(mocks)) fn.mockReset();
  mocks.getHouseGuide.mockResolvedValue({ configured: false, base_url: '', guests: false, kids: false });
});

describe('Homedocs', () => {
  it('connects, says how many pages, and clears the link', async () => {
    mocks.saveHouseGuide.mockResolvedValue({ configured: true, base_url: 'http://homedocs.example:8098', guests: false, kids: false, pages: 14 });
    render(<Homedocs />);
    const box = await screen.findByLabelText(/Share link/) as HTMLInputElement;
    fireEvent.change(box, { target: { value: LINK } });
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }));
    expect(await screen.findByText('Connected. 14 pages.')).toBeTruthy();
    expect(mocks.saveHouseGuide).toHaveBeenCalledWith({ link: LINK });
    expect(box.value).toBe('');
    expect(screen.getByRole('button', { name: 'Disconnect' })).toBeTruthy();
  });

  it('says why a link does not work, and keeps it to correct', async () => {
    mocks.saveHouseGuide.mockRejectedValue(new Error('Homedocs does not share that any more'));
    render(<Homedocs />);
    const box = await screen.findByLabelText(/Share link/) as HTMLInputElement;
    fireEvent.change(box, { target: { value: LINK } });
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }));
    expect(await screen.findByText(/does not share that any more/)).toBeTruthy();
    expect(box.value).toBe(LINK);
    expect(screen.queryByRole('button', { name: 'Disconnect' })).toBeNull();
  });

  it('disconnects', async () => {
    mocks.getHouseGuide.mockResolvedValue({ configured: true, base_url: 'http://homedocs.example:8098', guests: false, kids: false });
    mocks.forgetHouseGuide.mockResolvedValue({ configured: false, base_url: '', guests: false, kids: false });
    render(<Homedocs />);
    fireEvent.click(await screen.findByRole('button', { name: 'Disconnect' }));
    expect(await screen.findByText(/Disconnected/)).toBeTruthy();
    expect(mocks.forgetHouseGuide).toHaveBeenCalled();
  });

  it.each([
    ['Guest', { guests: true }],
    ['Kid', { kids: true }],
  ])('keeps the guide off a %s TV until that is turned on', async (profile, change) => {
    const off = { configured: true, base_url: 'http://homedocs.example:8098', guests: false, kids: false };
    mocks.getHouseGuide.mockResolvedValue(off);
    mocks.houseGuideOptions.mockResolvedValue({ ...off, ...change });
    render(<Homedocs />);
    const box = await screen.findByLabelText(`Show the guide on a ${profile} TV`) as HTMLInputElement;
    expect(box.checked).toBe(false);
    fireEvent.click(box);
    expect(await screen.findByText('Saved.')).toBeTruthy();
    expect(mocks.houseGuideOptions).toHaveBeenCalledWith(change);
    expect(box.checked).toBe(true);
    expect(screen.getAllByRole('checkbox', { checked: true })).toHaveLength(1);
  });

  it('shows both turned off again after a different link', async () => {
    const on = { configured: true, base_url: 'http://homedocs.example:8098', guests: true, kids: true };
    mocks.getHouseGuide.mockResolvedValue(on);
    mocks.saveHouseGuide.mockResolvedValue({ ...on, guests: false, kids: false, pages: 2 });
    render(<Homedocs />);
    expect(await screen.findAllByRole('checkbox', { checked: true })).toHaveLength(2);
    fireEvent.change(screen.getByLabelText(/Share link/), { target: { value: LINK } });
    fireEvent.click(screen.getByRole('button', { name: 'Use this link' }));
    expect(await screen.findByText('Connected. 2 pages.')).toBeTruthy();
    expect(screen.queryAllByRole('checkbox', { checked: true })).toHaveLength(0);
  });
});
