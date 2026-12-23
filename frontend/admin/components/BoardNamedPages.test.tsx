/**
 * Named pages (#305): turn them on, name and order the pages, give each its
 * tiles, pick tabs or a rail, and turn them off; each change one value
 * through the editor's commit.
 */

import { fireEvent, render, screen, within } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { registerCatalog } from '../../src/core/i18n.js';
import adminWords from '../../src/i18n/en/admin';
import type { Dashboard, NamedPages } from '../types';
import { BoardNamedPages } from './BoardNamedPages';

registerCatalog('en', adminWords);

const TILES = [
  { kind: 'light', entity: 'light.k', label: 'Lights' },
  { kind: 'camera', camera: 'front', label: 'Front door' },
  { kind: 'switch', entity: 'switch.fan' },
];

function board(named: NamedPages | null = null): Dashboard {
  return {
    id: 'kitchen', name: 'Kitchen', profile_id: 'p', revision: 1, version: 1, named_pages: named,
    pages: [{ id: 'home', name: 'Home', widgets: [{ id: 'window', type: 'window', config: { tiles: TILES } }] }],
  } as unknown as Dashboard;
}

function Harness({ start = null, spy }: { start?: NamedPages | null; spy: (n: NamedPages | null) => void }) {
  const [dashboard, setDashboard] = useState(board(start));
  return (
    <BoardNamedPages
      dashboard={dashboard}
      onChange={(named_pages) => {
        spy(named_pages);
        setDashboard((d) => ({ ...d, named_pages }));
      }}
    />
  );
}

const ON: NamedPages = {
  nav: 'tabs',
  pages: [
    { id: 'home', name: 'Home', icon: 'home', tiles: [] },
    { id: 'cameras', name: 'Cameras', icon: 'camera', tiles: ['camera:front'] },
  ],
};
const pages = () => within(screen.getByRole('list', { name: /Pages, in the order/ })).getAllByRole('listitem');
const last = (spy: ReturnType<typeof vi.fn>) => spy.mock.calls.at(-1)![0] as NamedPages | null;

describe('Named pages in the board editor', () => {
  it('is off until asked; on, it is Home and a new page, as tabs', () => {
    const spy = vi.fn();
    render(<Harness spy={spy} />);
    expect(screen.queryByRole('list', { name: /Pages, in the order/ })).toBe(null);
    fireEvent.click(screen.getByRole('button', { name: 'Add named pages' }));
    expect(last(spy)).toEqual({
      nav: 'tabs',
      pages: [
        { id: 'home', name: 'Home', icon: 'home', tiles: [] },
        { id: 'new-page', name: 'New page', icon: null, tiles: [] },
      ],
    });
    expect(pages()).toHaveLength(2);
  });

  it('names a page, picks its picture and its tiles; never an entity id on screen', () => {
    const spy = vi.fn();
    render(<Harness start={ON} spy={spy} />);
    expect(screen.queryByText(/switch\.fan/)).toBe(null);
    fireEvent.change(screen.getByRole('textbox', { name: 'Name of page 2' }), { target: { value: 'Outside' } });
    expect(last(spy)!.pages[1]!.name).toBe('Outside');
    fireEvent.change(screen.getByRole('combobox', { name: 'Picture for Outside' }), { target: { value: 'star' } });
    expect(last(spy)!.pages[1]!.icon).toBe('star');
    const second = within(pages()[1]!);
    fireEvent.click(second.getByRole('checkbox', { name: 'Lights' }));
    // In the board's order, whichever was ticked first.
    expect(last(spy)!.pages[1]!.tiles).toEqual(['light', 'camera:front']);
  });

  it('Home keeps every tile no other page has', () => {
    render(<Harness start={ON} spy={vi.fn()} />);
    const home = within(pages()[0]!);
    // On Cameras: Home may also show it, or not.
    expect((home.getByRole('checkbox', { name: 'Front door' }) as HTMLInputElement).checked).toBe(false);
    // On no other page: it stays on Home.
    const lights = home.getByRole('checkbox', { name: 'Lights' }) as HTMLInputElement;
    expect(lights.checked).toBe(true);
    expect(lights.disabled).toBe(true);
  });

  it('reorders, adds, removes, picks the rail, and turns off', () => {
    const spy = vi.fn();
    render(<Harness start={ON} spy={spy} />);
    fireEvent.click(screen.getByRole('button', { name: 'Move Cameras up' }));
    expect(last(spy)!.pages.map((p) => p.id)).toEqual(['cameras', 'home']);
    fireEvent.click(screen.getByRole('button', { name: 'A rail down the side' }));
    expect(last(spy)!.nav).toBe('rail');
    fireEvent.click(screen.getByRole('button', { name: 'Add a page' }));
    expect(last(spy)!.pages).toHaveLength(3);
    fireEvent.click(screen.getByRole('button', { name: 'Remove New page' }));
    expect(last(spy)!.pages).toHaveLength(2);
    // One page left is no named pages.
    fireEvent.click(screen.getByRole('button', { name: 'Remove Home' }));
    expect(last(spy)).toBe(null);
    expect(screen.getByRole('button', { name: 'Add named pages' })).toBeTruthy();
  });

  it('says so when a page has no name', () => {
    render(<Harness start={{ ...ON, pages: [ON.pages[0]!, { ...ON.pages[1]!, name: '' }] }} spy={vi.fn()} />);
    expect(screen.getByRole('alert').textContent).toContain('Give every page a name');
  });
});
