/**
 * Custom links in the board editor (#339, BoardLinks.tsx): add, edit, reorder
 * and remove a board's links, pick one from Home Assistant's sidebar, refuse
 * an address that is not a web page, and off until the feature is on.
 */

import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { useState } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../api', () => {
  class MockApiError extends Error {
    constructor(message: string, readonly status: number) { super(message); }
  }
  return {
    ApiError: MockApiError,
    api: { haPanels: vi.fn(), linkCheck: vi.fn(), features: vi.fn(), switchFeature: vi.fn() },
  };
});

import { api } from '../api';
import { registerCatalog } from '../../src/core/i18n.js';
import adminWords from '../../src/i18n/en/admin';
import type { CustomLink, Dashboard } from '../types';
import { BoardLinks, linkId } from './BoardLinks';
import { _setFeatures } from './features/useFeatures';

registerCatalog('en', adminWords);
const mocked = api as unknown as Record<string, ReturnType<typeof vi.fn>>;

const DARTS: CustomLink = { id: 'darts', label: 'Darts', url: 'http://homeassistant.local:8123/dartnest', icon: null, kids: false, guests: false };
const UPKEEP: CustomLink = { id: 'upkeep', label: 'Upkeep', url: 'https://example.com/upkeep', icon: 'list', kids: true, guests: false };

function board(links: CustomLink[]): Dashboard {
  return { id: 'kitchen', name: 'Kitchen', profile_id: 'p', revision: 1, version: 1, links, pages: [] } as unknown as Dashboard;
}

function Harness({ start = [], spy }: { start?: CustomLink[]; spy: (links: CustomLink[]) => void }) {
  const [dashboard, setDashboard] = useState(board(start));
  return (
    <BoardLinks
      dashboard={dashboard}
      onChange={(links) => {
        spy(links);
        setDashboard((d) => ({ ...d, links }));
      }}
    />
  );
}

const last = (spy: ReturnType<typeof vi.fn>) => spy.mock.calls.at(-1)![0] as CustomLink[];
const rows = () => within(screen.getByRole('list', { name: 'Links on this board' })).getAllByRole('listitem');

beforeEach(() => {
  vi.clearAllMocks();
  mocked.features!.mockResolvedValue({ features: [], mode: 'full' });
  _setFeatures(null);
});

describe('Links in the board editor', () => {
  it('adds a link with a name and an address, off on Kid and Guest screens', () => {
    const spy = vi.fn();
    render(<Harness spy={spy} />);
    expect(screen.getByText('No links on this board yet.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Add a link' }));
    // Opened where you look, the name ready to type.
    expect(document.activeElement).toBe(screen.getByLabelText('Name'));
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: '  Darts  ' } });
    fireEvent.change(screen.getByLabelText(/^Address/), { target: { value: 'http://homeassistant.local:8123/dartnest' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add link' }));
    expect(last(spy)).toEqual([{ ...DARTS, id: 'darts' }]);
    expect(rows()).toHaveLength(1);
    expect(screen.getByRole('status').textContent).toBe('Darts added.');
  });

  it.each([
    ['javascript:alert(1)', 'Use an address that starts with http:// or https://.'],
    ['data:text/html,hi', 'Use an address that starts with http:// or https://.'],
    ['http://user:pw@example.com/', 'Leave the name and password out of the address.'],
    ['http://homeassistant.local:8123/?access_token=abc', 'Leave passwords and tokens out of the address. A Home Assistant page signs in on its own.'],
    ['', "Type the page's address."],
  ])('refuses %j beside its field and adds nothing', (url, said) => {
    const spy = vi.fn();
    render(<Harness spy={spy} />);
    fireEvent.click(screen.getByRole('button', { name: 'Add a link' }));
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Bad' } });
    fireEvent.change(screen.getByLabelText(/^Address/), { target: { value: url } });
    fireEvent.click(screen.getByRole('button', { name: 'Add link' }));
    expect(screen.getByText(said)).toBeTruthy();
    expect(spy).not.toHaveBeenCalled();
  });

  it('asks for a name', () => {
    const spy = vi.fn();
    render(<Harness spy={spy} />);
    fireEvent.click(screen.getByRole('button', { name: 'Add a link' }));
    fireEvent.change(screen.getByLabelText(/^Address/), { target: { value: 'https://example.com/' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add link' }));
    expect(screen.getByText('Give the link a name.')).toBeTruthy();
    expect(spy).not.toHaveBeenCalled();
  });

  it('edits a link in place, its picture and Kid and Guest screens included', () => {
    const spy = vi.fn();
    render(<Harness start={[DARTS, UPKEEP]} spy={spy} />);
    expect(within(rows()[1]!).getByText('Kid screens')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Edit Darts' }));
    expect((screen.getByLabelText('Name') as HTMLInputElement).value).toBe('Darts');
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Darts night' } });
    fireEvent.change(screen.getByLabelText('Picture'), { target: { value: 'chart' } });
    fireEvent.click(screen.getByLabelText('Show on Guest screens too'));
    fireEvent.click(screen.getByRole('button', { name: 'Done' }));
    expect(last(spy)).toEqual([{ ...DARTS, label: 'Darts night', icon: 'chart', guests: true }, UPKEEP]);
  });

  it('moves and removes links', () => {
    const spy = vi.fn();
    render(<Harness start={[DARTS, UPKEEP]} spy={spy} />);
    expect((screen.getByRole('button', { name: 'Move Darts up' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'Move Darts down' }));
    expect(last(spy).map((link) => link.id)).toEqual(['upkeep', 'darts']);
    expect(screen.getByRole('status').textContent).toBe('Darts moved to 2 of 2.');
    fireEvent.click(screen.getByRole('button', { name: 'Remove Upkeep' }));
    expect(last(spy)).toEqual([DARTS]);
  });

  it('fills the form from a page in Home Assistant\'s sidebar, and the address can still be typed', async () => {
    mocked.haPanels!.mockResolvedValue({
      base: 'http://homeassistant.local:8123',
      panels: [{ title: 'DartNest', url: 'http://homeassistant.local:8123/a0d7b954_dartnest', path: 'a0d7b954_dartnest' }],
    });
    const spy = vi.fn();
    render(<Harness spy={spy} />);
    fireEvent.click(screen.getByRole('button', { name: 'Add a link' }));
    fireEvent.click(screen.getByRole('button', { name: 'From Home Assistant' }));
    const pick = await screen.findByLabelText(/^From Home Assistant/);
    fireEvent.change(pick, { target: { value: 'a0d7b954_dartnest' } });
    expect((screen.getByLabelText('Name') as HTMLInputElement).value).toBe('DartNest');
    expect((screen.getByLabelText(/^Address/) as HTMLInputElement).value).toBe('http://homeassistant.local:8123/a0d7b954_dartnest');
    fireEvent.click(screen.getByRole('button', { name: 'Add link' }));
    expect(last(spy)[0]).toMatchObject({ id: 'dartnest', label: 'DartNest' });
  });

  it('says so when Home Assistant does not answer', async () => {
    mocked.haPanels!.mockRejectedValue(new Error('503'));
    render(<Harness spy={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Add a link' }));
    fireEvent.click(screen.getByRole('button', { name: 'From Home Assistant' }));
    expect(await screen.findByText("Home Assistant didn't answer. Type the address instead.")).toBeTruthy();
  });

  it('is off until the feature is on, with its switch in place', async () => {
    _setFeatures({ mode: 'full', features: [{ id: 'custom_links', name: 'Custom links', enabled: false, standalone: 'full', maturity: 'stable', summary: '', needs: [] }] } as never);
    mocked.switchFeature!.mockResolvedValue({ id: 'custom_links', enabled: true });
    render(<Harness spy={vi.fn()} />);
    expect(screen.queryByRole('button', { name: 'Add a link' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /Turn on/ }));
    await waitFor(() => expect(mocked.switchFeature).toHaveBeenCalledWith('custom_links', true));
  });

  it('makes ids from names, unique on the board', () => {
    expect(linkId('Darts night', [])).toBe('darts-night');
    expect(linkId('Darts', ['darts'])).toBe('darts-2');
    expect(linkId('Ünïcödé', [])).toBe('unicode');
    expect(linkId('مرحبا', [])).toBe('link');
  });
});

describe('A link on the board itself (#398)', () => {
  const add = (url: string, show: string) => {
    fireEvent.click(screen.getByRole('button', { name: 'Add a link' }));
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Radar' } });
    fireEvent.change(screen.getByLabelText(/^Address/), { target: { value: url } });
    fireEvent.change(screen.getByLabelText(/^Where it shows/), { target: { value: show } });
  };

  it('keeps a tile with how often it loads again, once the site says it may be shown', async () => {
    mocked.linkCheck!.mockResolvedValue({ frames: true });
    const spy = vi.fn();
    render(<Harness spy={spy} />);
    add('https://radar.example.com/loop', 'tile');
    fireEvent.change(screen.getByLabelText(/^Load it again/), { target: { value: '15' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add link' }));
    await waitFor(() => expect(spy).toHaveBeenCalled());
    expect(mocked.linkCheck).toHaveBeenCalledWith('https://radar.example.com/loop', globalThis.location.origin);
    expect(last(spy)[0]).toMatchObject({ id: 'radar', show: 'tile', refresh: 15 });
    expect(within(rows()[0]!).getByText('Tile')).toBeTruthy();
  });

  it('says plainly when the site refuses to be shown inside another page, and offers the menu', async () => {
    mocked.linkCheck!.mockResolvedValue({ frames: false });
    const spy = vi.fn();
    render(<Harness spy={spy} />);
    add('https://grafana.example.com/d/house', 'page');
    fireEvent.click(screen.getByRole('button', { name: 'Add link' }));
    const said = await screen.findByRole('alert');
    expect(said.textContent).toContain("This site doesn't allow being shown inside another page");
    // Nothing was kept as a page.
    expect(spy).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Keep it in the menu' }));
    await waitFor(() => expect(spy).toHaveBeenCalled());
    const [kept] = last(spy);
    expect(kept).toMatchObject({ id: 'radar', url: 'https://grafana.example.com/d/house' });
    expect(kept!.show).toBeUndefined();
    // Only in the menu: the site is not asked again.
    expect(mocked.linkCheck).toHaveBeenCalledTimes(1);
  });

  it('keeps it when the site can\'t be asked: the screen tries it', async () => {
    mocked.linkCheck!.mockRejectedValue(new Error('offline'));
    const spy = vi.fn();
    render(<Harness spy={spy} />);
    add('https://lunch.example.com/menu', 'page');
    fireEvent.click(screen.getByRole('button', { name: 'Add link' }));
    await waitFor(() => expect(spy).toHaveBeenCalled());
    expect(last(spy)[0]).toMatchObject({ show: 'page', refresh: 0 });
  });

  it('holds a few links as a tile or a page, and never asks about a menu link', () => {
    const framed = [1, 2, 3].map((n) => ({ ...DARTS, id: `t${n}`, label: `T${n}`, show: 'tile' as const }));
    const spy = vi.fn();
    render(<Harness start={framed} spy={spy} />);
    add('https://example.com/four', 'tile');
    fireEvent.click(screen.getByRole('button', { name: 'Add link' }));
    expect(screen.getByText('A board shows up to 3 links as a tile or a page.')).toBeTruthy();
    expect(spy).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText(/^Where it shows/), { target: { value: 'menu' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add link' }));
    expect(spy).toHaveBeenCalled();
    expect(mocked.linkCheck).not.toHaveBeenCalled();
  });
});
