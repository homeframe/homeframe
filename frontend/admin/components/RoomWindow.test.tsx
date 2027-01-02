import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({ roomWindow: vi.fn(), publishRoomWindow: vi.fn(), windowTemplates: vi.fn(), previewRoomWindow: vi.fn(), features: vi.fn() }));
vi.mock('../api', async (importOriginal) => {
  const real = await importOriginal<typeof import('../api')>();
  return { ...real, api: { ...real.api, ...mocks } };
});

import { RoomWindow, panelShows } from './RoomWindow';
import { _setFeatures } from './features/useFeatures';
import { registerCatalog } from '../../src/core/i18n.js';
import adminWords from '../../src/i18n/en/admin';

registerCatalog('en', adminWords);

afterEach(() => _setFeatures(null));

const PLAN = {
  room: { id: 'kitchen', name: 'Kitchen' },
  board_id: 'kitchen-window',
  exists: false,
  candidates: [
    { key: 'lights', kind: 'light', label: 'Kitchen lights', entity: 'light.kitchen', entities: ['light.a', 'light.b'] },
    { key: 'speaker:media_player.kitchen', kind: 'media', label: 'Kitchen speaker', entity: 'media_player.kitchen' },
    { key: 'camera:frontdoor', kind: 'camera', label: 'Frontdoor', camera: 'frontdoor', default: false },
  ],
  scenes: [{ entity: 'scene.kitchen_relax', label: 'Relax' }, { entity: 'scene.kitchen_read', label: 'Read' }],
  pick: { tiles: [{ key: 'lights', label: 'Kitchen lights' }, { key: 'speaker:media_player.kitchen', label: 'Kitchen speaker' }],
    scenes: ['scene.kitchen_relax'] },
  unmatched: [],
  panels: [{ id: 'kitchen', name: 'Kitchen wall', dashboard_id: 'kitchen' }],
};

describe('a room’s window in the admin', () => {
  beforeEach(() => {
    mocks.roomWindow.mockReset();
    mocks.roomWindow.mockResolvedValue(PLAN);
    mocks.features.mockResolvedValue({ features: [], mode: 'full' });
    _setFeatures(null);
    mocks.windowTemplates.mockResolvedValue({ templates: [
      { id: 'kitchen', name: 'Kitchen', description: 'Timers and music first.' },
      { id: 'kids', name: "Kids' room", description: 'Simple.' },
      { id: 'bedroom', name: 'Bedroom', description: 'Dark early.' },
      { id: 'bedside', name: 'Bedside', description: 'A bedside clock.' },
    ] });
    mocks.publishRoomWindow.mockResolvedValue({ ok: true, board_id: 'kitchen-window', version: 1, assigned: ['kitchen'] });
  });

  it('adds, reorders, renames and publishes, moving the room’s panels', async () => {
    render(<RoomWindow roomId="kitchen" />);
    fireEvent.click(await screen.findByRole('button', { name: '+ Frontdoor' }));
    fireEvent.change(screen.getByLabelText('Label for camera:frontdoor'), { target: { value: 'Front door' } });
    fireEvent.click(screen.getAllByRole('button', { name: 'Move up' })[2]!);
    fireEvent.click(screen.getByRole('button', { name: 'Read' }));
    fireEvent.click(screen.getByRole('button', { name: 'Create and publish' }));
    await waitFor(() => expect(mocks.publishRoomWindow).toHaveBeenCalled());
    expect(mocks.publishRoomWindow).toHaveBeenCalledWith('kitchen', {
      tiles: [
        { key: 'lights', label: 'Kitchen lights' },
        { key: 'camera:frontdoor', label: 'Front door' },
        { key: 'speaker:media_player.kitchen', label: 'Kitchen speaker' },
      ],
      scenes: ['scene.kitchen_relax', 'scene.kitchen_read'],
      assign: true,
    });
    expect(await screen.findByText("Kitchen's board is published. Kitchen wall shows it now.")).toBeTruthy();
  });

  it('says which job the board has now', async () => {
    mocks.roomWindow.mockImplementation(async () => ({ ...PLAN, job: 'bedside', suggested_template: 'bedroom' }));
    render(<RoomWindow roomId="kitchen" />);
    const now = await screen.findByRole('button', { name: 'Bedside (now)' });
    expect(now.getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByRole('button', { name: 'Bedroom' })).toBeTruthy();
  });

  it('starts from a template: the template’s pick from this room, published with its settings', async () => {
    mocks.roomWindow.mockImplementation(async (_id: string, template?: string) => (template === 'kids'
      ? { ...PLAN, template: 'kids', pick: { tiles: [{ key: 'lights', label: 'Kitchen lights' }], scenes: ['scene.kitchen_read'] } }
      : { ...PLAN, suggested_template: 'kitchen' }));
    render(<RoomWindow roomId="kitchen" />);
    expect(await screen.findByRole('button', { name: 'Kitchen (suggested)' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: "Kids' room" }));
    await waitFor(() => expect(mocks.roomWindow).toHaveBeenCalledWith('kitchen', 'kids'));
    expect(await screen.findByText(/Simple\. Publishing gives the screen/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Create and publish' }));
    await waitFor(() => expect(mocks.publishRoomWindow).toHaveBeenCalledWith('kitchen', {
      tiles: [{ key: 'lights', label: 'Kitchen lights' }],
      scenes: ['scene.kitchen_read'],
      assign: true,
      template: 'kids',
    }));
  });
});

describe('the preview of picks not published yet (#332)', () => {
  beforeEach(() => {
    mocks.roomWindow.mockReset();
    mocks.roomWindow.mockResolvedValue({ ...PLAN, exists: true });
    mocks.features.mockResolvedValue({ features: [], mode: 'full' });
    _setFeatures(null);
    mocks.windowTemplates.mockResolvedValue({ templates: [] });
    mocks.previewRoomWindow.mockReset();
    mocks.previewRoomWindow.mockResolvedValue({
      board_id: 'kitchen-window', window: { tiles: [{ kind: 'camera' }] }, arrange: null, named_pages: null,
      entity_ids: ['camera.frontdoor'],
    });
  });

  it('shows the board as Publish would make it, from the server, in the frame’s draft', async () => {
    const { container } = render(<RoomWindow roomId="kitchen" />);
    const frame = () => container.querySelector('[data-room-preview] iframe') as HTMLIFrameElement | null;
    await screen.findByRole('button', { name: '+ Frontdoor' });
    // Published picks: the board as the screens show it.
    expect(frame()?.getAttribute('src')).not.toContain('draft=1');
    expect(screen.getByText('As the screens show it now.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '+ Frontdoor' }));
    await waitFor(() => expect(mocks.previewRoomWindow).toHaveBeenCalledWith('kitchen', {
      tiles: [
        { key: 'lights', label: 'Kitchen lights' },
        { key: 'speaker:media_player.kitchen', label: 'Kitchen speaker' },
        { key: 'camera:frontdoor', label: 'Frontdoor' },
      ],
      scenes: ['scene.kitchen_relax'],
    }), { timeout: 2000 });
    await waitFor(() => expect(frame()?.getAttribute('src')).toContain('draft=1&arrange=draft'));
    expect(screen.getByText('With your changes. The screens get them when you publish.')).toBeTruthy();
    // Put back as published: no preview call needed, the screens' board again.
    fireEvent.click(screen.getAllByRole('button', { name: 'Remove' })[2]!);
    await waitFor(() => expect(frame()?.getAttribute('src')).not.toContain('draft=1'));
  });
});

describe('an open tile\'s outside page in the tile editor', () => {
  const OPEN_PLAN = {
    ...PLAN,
    exists: true,
    candidates: [
      { key: 'lights', kind: 'light', label: 'Kitchen lights', entity: 'light.kitchen', entities: ['light.a'] },
      { key: 'kept:1', kind: 'open', label: 'Weather' },
    ],
    pick: {
      tiles: [
        { key: 'lights', label: 'Kitchen lights' },
        { key: 'kept:1', label: 'Weather' },
      ],
      scenes: [],
    },
  };
  const preview = { board_id: 'kitchen-window', window: { tiles: [] }, arrange: null, named_pages: null, entity_ids: [] };

  beforeEach(() => {
    mocks.roomWindow.mockReset();
    mocks.publishRoomWindow.mockReset();
    mocks.publishRoomWindow.mockResolvedValue({ ok: true, board_id: 'kitchen-window', version: 1, assigned: ['kitchen'] });
    mocks.windowTemplates.mockResolvedValue({ templates: [] });
    mocks.previewRoomWindow.mockReset();
    mocks.previewRoomWindow.mockResolvedValue(preview);
    mocks.features.mockResolvedValue({ features: [], mode: 'full' });
    _setFeatures(null);
  });

  const featureOff = {
    mode: 'full',
    features: [{ id: 'custom_links', name: 'Custom links', enabled: false, standalone: 'full', maturity: 'stable', summary: '', needs: [] }],
  } as never;

  it('ticks the choice, checks the address and publishes it on the open tile', async () => {
    mocks.roomWindow.mockResolvedValue(OPEN_PLAN);
    render(<RoomWindow roomId="kitchen" />);
    const box = (await screen.findByLabelText('Opens an outside page')) as HTMLInputElement;
    expect(box.checked).toBe(false);
    fireEvent.click(box);
    fireEvent.change(screen.getByLabelText('Address for Weather'), { target: { value: 'https://weather.example/' } });
    fireEvent.click(screen.getByRole('button', { name: 'Publish changes' }));
    await waitFor(() => expect(mocks.publishRoomWindow).toHaveBeenCalledWith('kitchen', {
      tiles: [
        { key: 'lights', label: 'Kitchen lights' },
        { key: 'kept:1', label: 'Weather', url: 'https://weather.example/' },
      ],
      scenes: [],
      assign: true,
    }));
  });

  it('blocks publish with the same words as a link when the address is missing or wrong', async () => {
    mocks.roomWindow.mockResolvedValue(OPEN_PLAN);
    render(<RoomWindow roomId="kitchen" />);
    fireEvent.click(await screen.findByLabelText('Opens an outside page'));
    fireEvent.click(screen.getByRole('button', { name: 'Publish changes' }));
    expect(await screen.findByText("Type the page's address.")).toBeTruthy();
    expect(screen.getByText("Fix the tile's address before publishing.")).toBeTruthy();
    expect(mocks.publishRoomWindow).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText(/Address for Weather/), { target: { value: 'ftp://weather.example' } });
    fireEvent.click(screen.getByRole('button', { name: 'Publish changes' }));
    expect(await screen.findByText('Use an address that starts with http:// or https://.')).toBeTruthy();
    expect(mocks.publishRoomWindow).not.toHaveBeenCalled();
  });

  it('turns the choice off and sends null to remove the address', async () => {
    mocks.roomWindow.mockResolvedValue({
      ...OPEN_PLAN,
      pick: { tiles: [{ key: 'lights', label: 'Kitchen lights' }, { key: 'kept:1', label: 'Weather', url: 'https://weather.example/' }], scenes: [] },
    });
    render(<RoomWindow roomId="kitchen" />);
    const box = (await screen.findByLabelText('Opens an outside page')) as HTMLInputElement;
    expect(box.checked).toBe(true);
    expect((screen.getByLabelText('Address for Weather') as HTMLInputElement).value).toBe('https://weather.example/');
    fireEvent.click(box);
    expect(screen.queryByLabelText('Address for Weather')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Publish changes' }));
    await waitFor(() => expect(mocks.publishRoomWindow).toHaveBeenCalledWith('kitchen', {
      tiles: [
        { key: 'lights', label: 'Kitchen lights' },
        { key: 'kept:1', label: 'Weather', url: null },
      ],
      scenes: [],
      assign: true,
    }));
  });

  it('hides the outside page choice and the new-tile button while custom links are off', async () => {
    _setFeatures(featureOff);
    mocks.roomWindow.mockResolvedValue(OPEN_PLAN);
    render(<RoomWindow roomId="kitchen" />);
    expect(await screen.findByLabelText('Label for kept:1')).toBeTruthy();
    expect(screen.queryByLabelText('Opens an outside page')).toBeNull();
    expect(screen.queryByLabelText('Address for Weather')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Add a tile that opens a page' })).toBeNull();
  });

  const NO_OPEN_PLAN = {
    ...OPEN_PLAN,
    candidates: [
      { key: 'lights', kind: 'light', label: 'Kitchen lights', entity: 'light.kitchen', entities: ['light.a'] },
    ],
    pick: { tiles: [{ key: 'lights', label: 'Kitchen lights' }], scenes: [] },
  };

  it('adds a new open tile on a board that has none, with its name and address', async () => {
    mocks.roomWindow.mockResolvedValue(NO_OPEN_PLAN);
    render(<RoomWindow roomId="kitchen" />);
    fireEvent.click(await screen.findByRole('button', { name: 'Add a tile that opens a page' }));
    fireEvent.change(screen.getByLabelText('Label for open:1'), { target: { value: 'Recipes' } });
    fireEvent.change(screen.getByLabelText('Address for Recipes'), { target: { value: 'https://recipes.example/' } });
    fireEvent.click(screen.getByRole('button', { name: 'Publish changes' }));
    await waitFor(() => expect(mocks.publishRoomWindow).toHaveBeenCalledWith('kitchen', {
      tiles: [
        { key: 'lights', label: 'Kitchen lights' },
        { key: 'open:1', label: 'Recipes', url: 'https://recipes.example/' },
      ],
      scenes: [],
      assign: true,
    }));
  });

  it('refuses a new open tile whose address is missing until one is typed', async () => {
    mocks.roomWindow.mockResolvedValue(NO_OPEN_PLAN);
    render(<RoomWindow roomId="kitchen" />);
    fireEvent.click(await screen.findByRole('button', { name: 'Add a tile that opens a page' }));
    fireEvent.change(screen.getByLabelText('Label for open:1'), { target: { value: 'Recipes' } });
    fireEvent.click(screen.getByRole('button', { name: 'Publish changes' }));
    expect(await screen.findByText("Type the page's address.")).toBeTruthy();
    expect(screen.getByText("Fix the tile's address before publishing.")).toBeTruthy();
    expect(mocks.publishRoomWindow).not.toHaveBeenCalled();
  });

  it('shows and keeps the state of two open tiles when publishing', async () => {
    mocks.roomWindow.mockResolvedValue({
      ...OPEN_PLAN,
      candidates: [
        { key: 'lights', kind: 'light', label: 'Kitchen lights', entity: 'light.kitchen', entities: ['light.a'] },
        { key: 'kept:1', kind: 'open', label: 'Weather', path: 'link:weather', icon: 'weather', status_entity: 'weather.home', url: 'https://weather.example/' },
        { key: 'kept:2', kind: 'open', label: 'Pollen', path: 'link:pollen', icon: 'fan', status_entity: 'sensor.example_pollen' },
      ],
      pick: {
        tiles: [
          { key: 'lights', label: 'Kitchen lights' },
          { key: 'kept:1', label: 'Weather', path: 'link:weather', icon: 'weather', status_entity: 'weather.home', url: 'https://weather.example/' },
          { key: 'kept:2', label: 'Pollen', path: 'link:pollen', icon: 'fan', status_entity: 'sensor.example_pollen' },
        ],
        scenes: [],
      },
    });
    render(<RoomWindow roomId="kitchen" />);
    const boxes = (await screen.findAllByLabelText('Opens an outside page')) as HTMLInputElement[];
    expect(boxes).toHaveLength(2);
    expect(boxes.map((box) => box.checked)).toEqual([true, false]);
    expect((screen.getByLabelText('Address for Weather') as HTMLInputElement).value).toBe('https://weather.example/');
    expect(screen.getByLabelText('Label for kept:2')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Publish changes' }));
    await waitFor(() => expect(mocks.publishRoomWindow).toHaveBeenCalledWith('kitchen', {
      tiles: [
        { key: 'lights', label: 'Kitchen lights' },
        {
          key: 'kept:1', label: 'Weather', path: 'link:weather', icon: 'weather',
          status_entity: 'weather.home', url: 'https://weather.example/',
        },
        {
          key: 'kept:2', label: 'Pollen', path: 'link:pollen', icon: 'fan',
          status_entity: 'sensor.example_pollen', url: null,
        },
      ],
      scenes: [],
      assign: true,
    }));
  });
});

describe("what each of the room's screens shows (#332)", () => {
  const panel = (patch: object) => ({ id: 'wall', name: 'Wall', dashboard_id: null, ...patch });
  it('a screen that follows its room shows the room’s board, not "nothing yet"', () => {
    expect(panelShows(panel({ board: 'kitchen-window' }), 'kitchen-window')).toBe('shows this board');
  });
  it('says another board, or nothing, from what the server serves it', () => {
    expect(panelShows(panel({ dashboard_id: 'hall', board: 'hall' }), 'kitchen-window')).toBe('shows another board');
    expect(panelShows(panel({ board: null }), 'kitchen-window')).toBe('shows nothing yet');
    // An older server without `board`: its own pick, as before.
    expect(panelShows(panel({ dashboard_id: 'kitchen-window' }), 'kitchen-window')).toBe('shows this board');
  });
});
