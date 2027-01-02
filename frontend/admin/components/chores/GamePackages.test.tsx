/**
 * Games people made (#355) in Household → Chores: hidden until turned on, a
 * file looked at before it is kept, exactly that file added, and a game taken
 * away. A made-up game.
 */

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({
  list: vi.fn(), inspect: vi.fn(), install: vi.fn(), remove: vi.fn(), exportUrl: (id: string) => `/export/${id}`,
}));
const confirm = vi.hoisted(() => vi.fn(async () => true));

vi.mock('../../api/gamePackages', () => ({ gamePackagesApi: mocks }));
vi.mock('../ui/confirm', () => ({ confirmDialog: confirm }));

import { GamePackages } from './GamePackages';
import { _setFeatures } from '../features/useFeatures';

const GAME = {
  id: 'only-one', name: 'Only one', version: '1.0.0', description: 'Pick a number.', author: 'Alex', license: 'MIT',
  min_players: 2, max_players: 8, hash: 'a'.repeat(64), bytes: 4000, problem: null,
};
const on = (enabled: boolean) => _setFeatures({ mode: 'full', features: [{ id: 'game_packages', standalone: 'full', enabled }] } as never);

beforeEach(() => {
  vi.clearAllMocks();
  mocks.list.mockResolvedValue({ enabled: true, games: [] });
  mocks.inspect.mockResolvedValue({ game: GAME, installed: false, replaces: null });
  mocks.install.mockResolvedValue(GAME);
  mocks.remove.mockResolvedValue({ ok: true });
});
afterEach(() => _setFeatures(null));

const choose = (container: HTMLElement, file: File) =>
  fireEvent.change(container.querySelector('input[type="file"]') as HTMLInputElement, { target: { files: [file] } });

describe('games people made', () => {
  it('is not there while it is off, and asks nothing', () => {
    on(false);
    const { container } = render(<GamePackages />);
    expect(container.textContent).toBe('');
    expect(mocks.list).not.toHaveBeenCalled();
  });

  it('shows what a file is before anything is kept, then adds exactly that file', async () => {
    on(true);
    const { container } = render(<GamePackages />);
    await screen.findByText('No games added yet.');
    const file = new File(['x'], 'only-one.hfgame');
    choose(container, file);
    await screen.findByText(/Nobody reviewed this file for Homeframe/);
    expect(screen.getByText(GAME.hash)).toBeTruthy();
    expect(mocks.install).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Add this game' }));
    await waitFor(() => expect(mocks.install).toHaveBeenCalledWith(file, GAME.hash));
  });

  it('says what it would replace, and why a screen stopped one', async () => {
    on(true);
    mocks.list.mockResolvedValue({ enabled: true, games: [{ ...GAME, problem: { reason: 'flood', at: '2026-01-01T00:00:00+00:00' } }] });
    mocks.inspect.mockResolvedValue({ game: { ...GAME, version: '1.1.0' }, installed: false, replaces: { name: 'Only one', version: '1.0.0' } });
    const { container } = render(<GamePackages />);
    await screen.findByText('Stopped last time: it sent too many messages');
    choose(container, new File(['x'], 'only-one.hfgame'));
    await screen.findByText(/takes the place of/);
  });

  it('removes a game once it is confirmed', async () => {
    on(true);
    mocks.list.mockResolvedValue({ enabled: true, games: [GAME] });
    render(<GamePackages />);
    fireEvent.click(await screen.findByRole('button', { name: 'Remove' }));
    await waitFor(() => expect(mocks.remove).toHaveBeenCalledWith('only-one'));
  });
});
