/**
 * The guided setup — the contracts a first-run flow gets wrong.
 *
 * It resumes where the server says it was; Home Assistant's Next stays off
 * until a connection has passed its test and been saved, while Skip on an
 * optional step works even after a failed test; starting over clears the
 * place and nothing else; and every way an HA test fails is said in words,
 * never as the exception text behind it.
 */

import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../api', () => {
  class MockApiError extends Error {
    constructor(
      message: string,
      readonly status: number,
      readonly detail?: unknown,
    ) {
      super(message);
    }
  }
  return {
    ApiError: MockApiError,
    api: {
      getSetupProgress: vi.fn(),
      saveSetupProgress: vi.fn(),
      resetSetupProgress: vi.fn(),
      getRoomImport: vi.fn(),
      saveRoomImport: vi.fn(),
      makeStarterBoards: vi.fn(),
      getHave: vi.fn(),
      saveHave: vi.fn(),
      haStatus: vi.fn(),
      getHaConnection: vi.fn(),
      discoverHa: vi.fn(),
      testHa: vi.fn(),
      saveHa: vi.fn(),
      forgetHa: vi.fn(),
      getFrigate: vi.fn(),
      saveFrigate: vi.fn(),
      forgetFrigate: vi.fn(),
      listCameras: vi.fn(),
      getImmich: vi.fn(),
      saveImmich: vi.fn(),
      forgetImmich: vi.fn(),
      getOverseerr: vi.fn(),
      getMusic: vi.fn(),
      getMqtt: vi.fn(),
      forgetMqtt: vi.fn(),
      getMealie: vi.fn(),
      listRooms: vi.fn(),
      listPanels: vi.fn(),
      listPeople: vi.fn(),
      listUsers: vi.fn(),
      me: vi.fn(),
      standalone: vi.fn(),
      setStandaloneMode: vi.fn(),
      listDashboards: vi.fn(),
      pairWaitingList: vi.fn(),
      pairLookup: vi.fn(),
      pairClaim: vi.fn(),
      saveRoom: vi.fn(),
      testDoorbell: vi.fn(),
      sendMessage: vi.fn(),
      starterPreview: vi.fn(),
      makeStarter: vi.fn(),
    },
  };
});

// The Pictures step is the Pictures page, which reads albums from the TV hub.
vi.mock('../tvhub', () => ({
  tvHub: {
    listAlbums: vi.fn(async () => []),
    listTvs: vi.fn(async () => []),
    immichStatus: vi.fn(async () => ({ configured: false })),
    immichAlbums: vi.fn(async () => []),
    getSeasons: vi.fn(async () => ({ plex: { configured: false, has_token: false, base_url: '' }, library: { items: 0, movies: 0, scanned_at: null, error: null } })),
  },
}));

vi.mock('qrcode', () => ({ default: { toCanvas: vi.fn(async () => undefined) } }));

import { api, ApiError, type SetupProgress } from '../api';
import { registerCatalog } from '../../src/core/i18n.js';
import adminWords from '../../src/i18n/en/admin';
import { haProblem } from './Connections';
import { plainError, SetupGuide } from './SetupGuide';
import { tvHub } from '../tvhub';
import type { PanelInfo } from '../api';

const mocked = api as unknown as Record<keyof typeof api, ReturnType<typeof vi.fn>>;
registerCatalog('en', adminWords);

const HAVE = {
  items: [
    { id: 'cameras', detected: true, chosen: true, features: ['cameras'], steps: ['frigate'] },
    { id: 'plex', detected: false, chosen: false, features: ['watch_on_tv'], steps: ['media'] },
    { id: 'music', detected: false, chosen: false, features: ['music'], steps: ['music'] },
    { id: 'photos', detected: false, chosen: false, features: [], steps: ['immich'] },
    { id: 'recipes', detected: false, chosen: false, features: ['recipes'], steps: ['mealie'] },
  ],
  basics: [{ id: 'lights', count: 12 }],
  saved: false,
  steps: ['frigate'],
};

/** The standalone record (backend api/standalone.py) in a given mode. */
function SOLO(mode: 'unset' | 'standalone' | 'full') {
  return {
    mode, effective_mode: mode === 'standalone' ? 'standalone' : 'full', ha_configured: false,
    calendars: [], weather: null, countdowns: [],
    lists: [{ id: 'shopping', name: 'Shopping', kind: 'shopping', entity_id: 'todo.homeframe_shopping', open: 0 }],
  };
}

/**
 * A screen added by code in a browser, as `Panel.public()` sends it a few
 * seconds after the board opened there: the page's own hello and nothing
 * from an agent, because a browser has none.
 */
function BROWSER_SCREEN(patch: Partial<PanelInfo> = {}): PanelInfo {
  return {
    id: 'hall', name: 'Hall', room_id: null, dashboard_id: null, has_token: true,
    token_created_at: '2026-12-29T18:00:00+00:00',
    online: false, last_seen: null, agent_last_seen: null,
    browser_last_seen: '2026-12-29T18:00:04+00:00', personal_last_seen: null,
    ...patch,
  } as PanelInfo;
}

const KITCHEN = { id: 'kitchen', name: 'Kitchen', occupancy_sources: [], board_id: null };
const OFFICE = { id: 'office', name: 'Office', occupancy_sources: [], board_id: null };

/** The kitchen's starter board, as the server previews it (api/starter.py). */
const STARTER = {
  scope: 'room', room: { id: 'kitchen', name: 'Kitchen' }, board_id: 'kitchen-window', kind: 'kitchen', template: 'kitchen',
  tiles: [{ kind: 'light', label: 'Lights' }], scenes: [], notes: [],
  house: { weather: true, calendars: 1, people: 2, doors: 1, cameras: 0 },
  state: 'starter', current_board: 'kitchen-window', choice: 'starter', accepted: true, can_make: true,
};

function progress(patch: Partial<SetupProgress> = {}): SetupProgress {
  return { current_step: 'welcome', steps: {}, started_at: null, updated_at: null, finished_at: null, ...patch };
}

beforeEach(() => {
  mocked.makeStarterBoards.mockResolvedValue({ made: [], skipped: [] });
  mocked.getHave.mockResolvedValue(HAVE);
  mocked.saveHave.mockResolvedValue({ chosen: ['cameras'], turned_on: ['cameras'], steps: ['frigate'] });
  mocked.getSetupProgress.mockResolvedValue(progress());
  mocked.saveSetupProgress.mockImplementation(async (patch: { current_step?: string }) =>
    progress({ current_step: (patch.current_step ?? 'welcome') as SetupProgress['current_step'] }));
  mocked.resetSetupProgress.mockResolvedValue(progress());
  mocked.haStatus.mockResolvedValue({ configured: false, connected: false, state: 'idle', ha_version: null });
  mocked.standalone.mockResolvedValue(SOLO('unset'));
  mocked.setStandaloneMode.mockImplementation(async (mode: 'standalone' | 'full') => SOLO(mode));
  mocked.getHaConnection.mockResolvedValue({ configured: false, base_url: null, token_set: false, verified: false });
  mocked.getFrigate.mockResolvedValue({ configured: false, base_url: null, credentials_set: false, verified: false });
  mocked.getImmich.mockResolvedValue({ configured: false, base_url: '', verified: false, has_api_key: false });
  mocked.getOverseerr.mockResolvedValue({ configured: false, base_url: '', has_api_key: false, verified: false });
  mocked.getMusic.mockResolvedValue({ configured: false, base_url: '', verified: false, has_token: false });
  mocked.getMqtt.mockResolvedValue({ configured: false, connected: false, connection: null });
  mocked.getMealie.mockResolvedValue({ configured: false, base_url: '', has_token: false });
  mocked.listRooms.mockResolvedValue({ rooms: [] });
  mocked.listPanels.mockResolvedValue({ panels: [] });
  mocked.listDashboards.mockResolvedValue({ dashboards: [] });
  mocked.pairWaitingList.mockResolvedValue({ waiting: [] });
  mocked.listUsers.mockResolvedValue({ users: [] });
  mocked.starterPreview.mockResolvedValue(STARTER);
});

afterEach(() => {
  vi.restoreAllMocks();
  for (const fn of Object.values(mocked)) fn.mockReset();
});

const heading = () => screen.getByRole('heading', { level: 3 });
const button = (name: string | RegExp) => screen.getByRole('button', { name }) as HTMLButtonElement;
const haSection = () => screen.getByRole('region', { name: 'Home Assistant' });

async function fillHa(url = 'http://ha.local:8123', token = 'tok') {
  await waitFor(() => expect(mocked.getHaConnection).toHaveBeenCalled());
  fireEvent.change(within(haSection()).getByLabelText(/Address/), { target: { value: url } });
  // The token is the fallback to signing in with Home Assistant.
  fireEvent.click(within(haSection()).getByRole('button', { name: 'Use a long-lived token instead' }));
  fireEvent.change(within(haSection()).getByLabelText(/Long-lived access token/), { target: { value: token } });
}

describe('resuming', () => {
  it('opens on the step the server saved, not on Welcome', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({
      current_step: 'immich',
      started_at: '2026-10-30T10:00:00+00:00',
      steps: { welcome: { state: 'done', at: 'x' }, ha: { state: 'done', at: 'x' }, frigate: { state: 'skipped', at: 'x' } },
    }));
    render(<SetupGuide />);
    await waitFor(() => expect(heading().textContent).toMatch(/^Immich/));
    // The Immich section is the Connections page's own.
    expect(screen.getByRole('region', { name: 'Immich' })).toBeTruthy();
    // The step list says where this is.
    // The step list says where this is: among the extras, after the first screen.
    const current = screen.getByRole('button', { name: /^More/ });
    expect(current.getAttribute('aria-current')).toBe('step');
    expect(heading().textContent).toMatch(/5 of 11/);
    expect(screen.getByRole('heading', { level: 2, name: 'More, when you want it' })).toBeTruthy();
  });

  it('still opens, from the top, when the saved place cannot be read', async () => {
    mocked.getSetupProgress.mockRejectedValue(new ApiError('boom', 500));
    render(<SetupGuide />);
    await waitFor(() => expect(heading().textContent).toBe('Welcome'));
    expect(screen.getByText(/Could not load your saved place/).textContent).toMatch(/server ran into a problem/);
  });

  it('saves the place on every move, marking the step being left', async () => {
    render(<SetupGuide />);
    await waitFor(() => expect(heading().textContent).toBe('Welcome'));
    fireEvent.click(button('Start'));
    await waitFor(() => expect(heading().textContent).toBe('Home Assistant'));
    expect(mocked.saveSetupProgress).toHaveBeenCalledWith({ current_step: 'ha', steps: { welcome: 'done' } });
    // Said once on the glass (#332): the step's heading is for the reader; its section's title shows.
    expect(heading().querySelector('.hda-sr-only')?.textContent).toBe('Home Assistant');
  });
});

describe('as a Home Assistant add-on', () => {
  beforeEach(() => {
    mocked.getHaConnection.mockResolvedValue({ configured: true, base_url: 'http://supervisor', token_set: true, verified: true, via: 'addon' });
    mocked.haStatus.mockResolvedValue({ configured: true, connected: true, state: 'connected', ha_version: '2026.10.1' });
    // The server marks the step done itself.
    mocked.getSetupProgress.mockResolvedValue(progress({ steps: { ha: { state: 'done', at: 'x' } } }));
    mocked.getRoomImport.mockResolvedValue({ areas: [], registry_synced: true });
  });

  it('Start passes over Home Assistant to the first room, and Home Assistant shows as done', async () => {
    render(<SetupGuide />);
    await waitFor(() => expect(mocked.getHaConnection).toHaveBeenCalled());
    expect(screen.getByRole('button', { name: /Home Assistant/ }).textContent).toMatch(/\(done\)/);
    fireEvent.click(button('Start'));
    await waitFor(() => expect(heading().textContent).toBe('Your first room'));
    expect(mocked.saveSetupProgress).toHaveBeenCalledWith({ current_step: 'room', steps: { welcome: 'done' } });
  });

  it('still opens from the step list, with nothing to fill in', async () => {
    render(<SetupGuide />);
    await waitFor(() => expect(heading().textContent).toBe('Welcome'));
    fireEvent.click(screen.getByRole('button', { name: /Home Assistant/ }));
    await waitFor(() => expect(heading().textContent).toBe('Home Assistant'));
    await waitFor(() => expect(haSection().textContent).toMatch(/Connected through the Home Assistant add-on/));
    expect(screen.queryByText(/long-lived access token/)).toBeNull();
    expect(button('Next').disabled).toBe(false);
  });
});

describe('the Home Assistant step', () => {
  beforeEach(() => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'ha' }));
  });

  it('keeps Next off until the connection has passed its test and been saved', async () => {
    mocked.testHa.mockResolvedValue({ ok: true, ha_version: '2026.10.1', areas: 14, people: 2 });
    mocked.saveHa.mockResolvedValue({ ok: true, ha_version: '2026.10.1' });
    mocked.getRoomImport.mockResolvedValue({ areas: [], registry_synced: true });
    render(<SetupGuide />);
    await waitFor(() => expect(heading().textContent).toBe('Home Assistant'));
    expect(button('Next').disabled).toBe(true);
    // Home Assistant is the one step without a Skip.
    expect(screen.queryByRole('button', { name: 'Skip' })).toBeNull();

    await fillHa();
    expect(button('Next').disabled).toBe(true);
    fireEvent.click(within(haSection()).getByRole('button', { name: 'Test' }));
    await waitFor(() => expect(within(haSection()).getByRole('status').textContent)
      .toBe('Connected to Home Assistant 2026.10.1 with 14 areas and 2 people. Save to keep it.'));
    expect(button('Next').disabled).toBe(true);

    fireEvent.click(within(haSection()).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(button('Next').disabled).toBe(false));
    expect(mocked.saveHa).toHaveBeenCalledWith('http://ha.local:8123', 'tok');
    fireEvent.click(button('Next'));
    await waitFor(() => expect(heading().textContent).toBe('Your first room'));
  });

  it('lets an already-connected house straight through', async () => {
    mocked.haStatus.mockResolvedValue({ configured: true, connected: true, state: 'connected', ha_version: '2026.10.1' });
    render(<SetupGuide />);
    await waitFor(() => expect(button('Next').disabled).toBe(false));
  });

  it('stays shut after a failed test', async () => {
    mocked.testHa.mockResolvedValue({ ok: false, reason: 'auth', error: 'Invalid access token' });
    render(<SetupGuide />);
    await fillHa();
    fireEvent.click(within(haSection()).getByRole('button', { name: 'Test' }));
    await waitFor(() => expect(within(haSection()).getByRole('alert').textContent).toMatch(/turned the token down/));
    expect(button('Next').disabled).toBe(true);
    expect((within(haSection()).getByRole('button', { name: 'Save' }) as HTMLButtonElement).disabled).toBe(true);
  });

  const RAW = 'Could not reach Home Assistant: [Errno 111] Connect call failed (\'10.0.0.2\', 8123)';
  it.each([
    ['invalid_url', /does not look right/],
    ['not_ha', /not Home Assistant/],
    ['unreachable', /Could not reach Home Assistant at that address/],
    ['timeout', /did not answer in time/],
    ['ssl', /secure \(https\) connection failed/],
    ['auth', /turned the token down/],
    ['unknown', /Could not connect to Home Assistant/],
  ] as const)('says a %s failure in plain words, never the raw error', async (reason, words) => {
    mocked.testHa.mockResolvedValue({ ok: false, reason, error: RAW });
    render(<SetupGuide />);
    await fillHa();
    fireEvent.click(within(haSection()).getByRole('button', { name: 'Test' }));
    const line = await within(haSection()).findByRole('alert');
    await waitFor(() => expect(line.textContent).toMatch(words));
    expect(line.textContent).not.toMatch(/Errno|Connect call failed/);
    expect(haProblem({ reason })).toMatch(words);
  });
});

describe('optional steps', () => {
  it('Skip works on an optional step even after its test failed', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'frigate' }));
    mocked.saveFrigate.mockResolvedValue({ ok: false, error: 'Connection refused' });
    render(<SetupGuide />);
    await waitFor(() => expect(heading().textContent).toMatch(/^Frigate/));
    const frigate = screen.getByRole('region', { name: 'Frigate' });
    fireEvent.change(within(frigate).getByLabelText(/Address/), { target: { value: 'http://frigate.local:5000' } });
    fireEvent.click(within(frigate).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(within(frigate).getByRole('alert').textContent).toMatch(/Connection refused/));

    fireEvent.click(button('Skip'));
    await waitFor(() => expect(heading().textContent).toMatch(/^Immich/));
    expect(mocked.saveSetupProgress).toHaveBeenCalledWith({ current_step: 'immich', steps: { frigate: 'skipped' } });
  });

  it('every step after the room but Done offers Skip', async () => {
    for (const step of ['screen', 'board', 'try', 'rooms', 'people', 'have', 'frigate', 'immich', 'media', 'music', 'mqtt', 'mealie', 'pictures'] as const) {
      mocked.getSetupProgress.mockResolvedValue(progress({ current_step: step }));
      mocked.getRoomImport.mockResolvedValue({ areas: [], registry_synced: true });
      mocked.listPeople.mockResolvedValue({ people: [] });
      mocked.listUsers.mockResolvedValue({ users: [] });
      mocked.me.mockResolvedValue({ user: { id: 'alex', name: 'Alex', role: 'admin', must_change_password: false } });
      const { unmount } = render(<SetupGuide />);
      await waitFor(() => expect(screen.getByRole('button', { name: 'Skip' })).toBeTruthy());
      unmount();
    }
  });

  it('the screen step makes no board silently', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'screen', room: 'kitchen' }));
    mocked.listRooms.mockResolvedValue({ rooms: [KITCHEN] });
    render(<SetupGuide />);
    expect(await screen.findByText((_, el) => el?.tagName === 'P' && /^On the Kitchen screen, open .*\/pair in its browser/.test(el.textContent ?? ''))).toBeTruthy();
    expect(mocked.makeStarterBoards).not.toHaveBeenCalled();
    expect(mocked.makeStarter).not.toHaveBeenCalled();
  });

  it('What do you have? ticks what was found, saves on Next and asks only for what was ticked', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'have' }));
    render(<SetupGuide />);
    const cameras = await screen.findByRole('checkbox', { name: /^Cameras/ }) as HTMLInputElement;
    expect(cameras.checked).toBe(true);
    expect((screen.getByRole('checkbox', { name: /Plex/ }) as HTMLInputElement).checked).toBe(false);
    expect(screen.getByText('12 lights')).toBeTruthy();
    fireEvent.click(button('Next'));
    await waitFor(() => expect(mocked.saveHave).toHaveBeenCalledWith(['cameras']));
    await waitFor(() => expect(heading().textContent).toMatch(/^Frigate/));
    // Frigate's Next passes over the connections nobody ticked (and MQTT, which
    // this Home Assistant has no broker for), to Pictures.
    fireEvent.click(button('Next'));
    await waitFor(() => expect(heading().textContent).toMatch(/^Pictures/));
  });

  it('can revisit an earlier step from the step list', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'mqtt' }));
    render(<SetupGuide />);
    await waitFor(() => expect(heading().textContent).toMatch(/^MQTT/));
    fireEvent.click(screen.getByRole('button', { name: /Home Assistant/ }));
    await waitFor(() => expect(heading().textContent).toBe('Home Assistant'));
    expect(mocked.saveSetupProgress).toHaveBeenLastCalledWith({ current_step: 'ha' });
  });

  it('Rooms: unticking an area saves at once and says why a room with a screen stays', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'rooms' }));
    mocked.getRoomImport.mockResolvedValue({
      areas: [
        { id: 'kitchen', name: 'Kitchen', is_room: true, skipped: false },
        { id: 'office', name: 'Office', is_room: true, skipped: false },
      ],
      registry_synced: true,
    });
    mocked.saveRoomImport.mockResolvedValue({
      areas: [
        { id: 'kitchen', name: 'Kitchen', is_room: true, skipped: false },
        { id: 'office', name: 'Office', is_room: true, skipped: false },
      ],
      added: [], removed: [], kept: [{ id: 'office', name: 'Office', screens: ['Office tablet'] }],
    });
    render(<SetupGuide />);
    const office = await screen.findByLabelText('Office');
    fireEvent.click(office);
    await waitFor(() => expect(mocked.saveRoomImport).toHaveBeenCalledWith(['kitchen']));
    await waitFor(() => expect(screen.getByText(/Office stays: Office tablet is in it\./)).toBeTruthy());
  });
});

describe('starting over', () => {
  it('clears the place, keeps every connection, and asks first', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({
      current_step: 'pictures', started_at: 'x',
      steps: { ha: { state: 'done', at: 'x' }, frigate: { state: 'skipped', at: 'x' } },
    }));
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    render(<SetupGuide />);
    await waitFor(() => expect(heading().textContent).toMatch(/^Pictures/));

    fireEvent.click(button('Start setup over'));
    await waitFor(() => expect(confirm).toHaveBeenCalled());
    expect(confirm.mock.calls[0]![0]).toMatch(/stays exactly as it is/);
    expect(mocked.resetSetupProgress).not.toHaveBeenCalled();

    confirm.mockReturnValue(true);
    fireEvent.click(button('Start setup over'));
    await waitFor(() => expect(heading().textContent).toBe('Welcome'));
    expect(mocked.resetSetupProgress).toHaveBeenCalledTimes(1);
    for (const forget of ['forgetHa', 'forgetFrigate', 'forgetImmich', 'forgetMqtt'] as const) {
      expect(mocked[forget]).not.toHaveBeenCalled();
    }
    expect(screen.getByText(/saved connections are untouched/)).toBeTruthy();
  });
});

describe('Done', () => {
  it('says the screen works by its room, offers one idea, and the rest when wanted', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'done', started_at: 'x', finished_at: 'y', room: 'kitchen' }));
    mocked.listRooms.mockResolvedValue({ rooms: [KITCHEN] });
    mocked.listPanels.mockResolvedValue({ panels: [BROWSER_SCREEN({ room_id: 'kitchen' })] });
    render(<SetupGuide />);
    expect(await screen.findByText("You're set up. The Kitchen screen works, and it will keep working if you stop here.")).toBeTruthy();
    expect(screen.getByText('One idea for next: give the kids their own chores.')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Show me' }).getAttribute('href')).toBe('#/household/chores');
    fireEvent.click(button('Not now'));
    expect(screen.queryByText(/One idea for next/)).toBeNull();
    // The rest of setup, each a step to open: Home Assistant's, not the no-Home-Assistant one.
    for (const name of ['Other rooms', 'People and accounts', 'What do you have?', 'Pictures']) {
      expect(button(`Set up ${name}`)).toBeTruthy();
    }
    expect(screen.queryByRole('button', { name: 'Set up Calendars & weather' })).toBeNull();
    fireEvent.click(button('Set up What do you have?'));
    await waitFor(() => expect(heading().textContent).toMatch(/^What do you have/));
    expect(mocked.saveSetupProgress).toHaveBeenLastCalledWith({ current_step: 'have' });
  });

  it('shows the names this server now answers to, with a way to change them', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'done', finished_at: 'y', hosts: ['screens.lan', '192.0.2.71'] }));
    render(<SetupGuide />);
    expect(await screen.findByText('Homeframe now answers only to these names. Your screens use them:')).toBeTruthy();
    expect(screen.getByText('screens.lan, 192.0.2.71')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Change the names' }).getAttribute('href')).toBe('#/settings/network');
  });

  it('without Home Assistant, the rest is that house\'s own: calendars and weather, not rooms and people', async () => {
    mocked.standalone.mockResolvedValue(SOLO('standalone'));
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'done', finished_at: 'y' }));
    render(<SetupGuide />);
    await waitFor(() => expect(button('Set up Calendars & weather')).toBeTruthy());
    expect(screen.queryByRole('button', { name: 'Set up Other rooms' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Set up People and accounts' })).toBeNull();
    // No screen yet: it says so, rather than naming a room.
    expect(screen.getByText(/You're set up. Add a screen whenever you like/)).toBeTruthy();
  });
});

describe('the way to the first screen (release review)', () => {
  it('in order: Welcome, Home Assistant, the room, the screen, its board, Try it, Done', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'ha' }));
    render(<SetupGuide />);
    const steps = await screen.findByRole('navigation', { name: 'Setup steps' });
    // The list itself: a phone's one line above it is a button too.
    await waitFor(() => expect(within(within(steps).getByRole('list')).getAllByRole('button').map((b) => b.textContent)).toEqual([
      '1. Welcome', '2. Home Assistant', '3. Room', '4. Screen', '5. Board', '6. Try it', '7. Done',
    ]));
  });

  it('the room: one tap on Next, the kitchen chosen already, and kept for the steps after', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'room' }));
    mocked.listRooms.mockResolvedValue({ rooms: [OFFICE, KITCHEN] });
    render(<SetupGuide />);
    const kitchen = await screen.findByRole('radio', { name: 'Kitchen' }) as HTMLInputElement;
    await waitFor(() => expect(kitchen.checked).toBe(true));
    // No Skip: the screen needs its room. The rest can come first, for somebody with everything ready.
    expect(screen.queryByRole('button', { name: 'Skip' })).toBeNull();
    expect(button('Connect my systems now')).toBeTruthy();
    await waitFor(() => expect(button('Next').disabled).toBe(false));
    fireEvent.click(button('Next'));
    await waitFor(() => expect(heading().textContent).toBe('Your first screen'));
    expect(mocked.saveSetupProgress).toHaveBeenCalledWith({ current_step: 'screen', steps: { room: 'done' }, room: 'kitchen' });
  });

  it('the room: a house with no rooms names one, and it is made', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'room' }));
    mocked.saveRoom.mockResolvedValue({ ...KITCHEN });
    render(<SetupGuide />);
    const name = await screen.findByRole('textbox', { name: /^Room name/ });
    expect(button('Next').disabled).toBe(true);
    fireEvent.change(name, { target: { value: 'Kitchen' } });
    await waitFor(() => expect(button('Next').disabled).toBe(false));
    fireEvent.click(button('Next'));
    await waitFor(() => expect(mocked.saveRoom).toHaveBeenCalledWith('kitchen', { name: 'Kitchen', occupancy_sources: [] }));
    await waitFor(() => expect(heading().textContent).toBe('Your first screen'));
  });

  it('the room: Connect my systems now goes to What do you have?, and its last step comes back to the room', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'room' }));
    mocked.listRooms.mockResolvedValue({ rooms: [KITCHEN] });
    mocked.saveHave.mockResolvedValue({ chosen: [], turned_on: [], steps: [] });
    render(<SetupGuide />);
    fireEvent.click(await screen.findByRole('button', { name: 'Connect my systems now' }));
    await waitFor(() => expect(heading().textContent).toMatch(/^What do you have/));
    fireEvent.click(button('Next'));
    await waitFor(() => expect(heading().textContent).toMatch(/^Pictures/));
    fireEvent.click(button('Next'));
    await waitFor(() => expect(heading().textContent).toBe('Your first room'));
  });

  it('the screen: a browser first, and a screen showing a code is one Set it up away', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'screen', room: 'kitchen' }));
    mocked.listRooms.mockResolvedValue({ rooms: [KITCHEN] });
    mocked.pairWaitingList.mockResolvedValue({ waiting: [{
      kind: 'browser', kind_label: 'A browser', label: 'Kitchen tablet', code: 'ACD3FG', address: '192.0.2.4',
      expires_in: 600, shown: true, invite: null,
    }] });
    mocked.pairLookup.mockResolvedValue({
      kind: 'browser', kind_label: 'A browser', label: 'Kitchen tablet', address: '192.0.2.4', expires_in: 600,
      setup_key: false, relayed: false, screen_url: null, use: 'room',
    });
    render(<SetupGuide />);
    const card = await screen.findByRole('button', { name: /^Set up .*Kitchen tablet/ });
    fireEvent.click(card);
    await waitFor(() => expect(mocked.pairLookup).toHaveBeenCalledWith('ACD-3FG'));
    // Its room is the one chosen, so the screen is named for it: nothing to choose or type.
    await waitFor(() => expect((screen.getByPlaceholderText('Hall screen') as HTMLInputElement).value).toBe('Kitchen screen'));
    // The room was the last step, the board is the next, and there is no screen to replace.
    expect(screen.queryByRole('combobox')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Replace a screen' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Use this board' })).toBeNull();
  });

  it('a screen paired here that has connected: says so, with no form left to fill', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'screen', room: 'kitchen', screen: 'hall' }));
    mocked.listRooms.mockResolvedValue({ rooms: [KITCHEN] });
    mocked.listPanels.mockResolvedValue({ panels: [BROWSER_SCREEN({ room_id: 'kitchen' })] });
    render(<SetupGuide />);
    expect(await screen.findByText('Hall is connected.')).toBeTruthy();
    await waitFor(() => expect(screen.queryByLabelText('Code on the screen')).toBeNull());
    expect(screen.queryByText(/No screen has connected yet/)).toBeNull();
    expect(button('Next').disabled).toBe(false);
  });

  it('Done without Home Assistant offers the calendars and the weather first', async () => {
    mocked.standalone.mockResolvedValue(SOLO('standalone'));
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'done', room: 'kitchen' }));
    render(<SetupGuide />);
    expect(await screen.findByText(/put your calendars and your town’s weather on it/)).toBeTruthy();
    expect(screen.queryByText(/kids their own chores/)).toBeNull();
    const more = screen.getAllByRole('button', { name: /^Set up / });
    expect(more[0]!.getAttribute('aria-label')).toMatch(/Calendars/);
  });

  it('the board: the screen\'s ready-made board, kept or swapped', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'board', room: 'kitchen', screen: 'hall' }));
    mocked.listRooms.mockResolvedValue({ rooms: [KITCHEN] });
    mocked.listPanels.mockResolvedValue({ panels: [BROWSER_SCREEN({ room_id: 'kitchen' })] });
    render(<SetupGuide />);
    expect(await screen.findByText(/The Kitchen screen starts with a ready-made board/)).toBeTruthy();
    await waitFor(() => expect(mocked.starterPreview).toHaveBeenCalledWith('kitchen', 'starter'));
    expect(await screen.findByRole('button', { name: 'Start blank' })).toBeTruthy();
    // The screen shows it already: Next keeps it, with nothing else to press.
    expect(screen.getByText('In use')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Use this board' })).toBeNull();
  });

  it('Try it with Home Assistant: one button rings this screen alone, with no doorbell needed', async () => {
    mocked.haStatus.mockResolvedValue({ configured: true, connected: true, state: 'connected', ha_version: '2026.10.1' });
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'try', room: 'kitchen', screen: 'hall' }));
    mocked.listRooms.mockResolvedValue({ rooms: [KITCHEN] });
    mocked.listPanels.mockResolvedValue({ panels: [BROWSER_SCREEN({ room_id: 'kitchen' })] });
    mocked.testDoorbell.mockResolvedValue({ rang: 1, screens: ['hall'], camera: null, place: 'the front door', skipped: [] });
    render(<SetupGuide />);
    expect(await screen.findByText('Your Kitchen screen is ready.')).toBeTruthy();
    expect(screen.getByText('Try it. Press the button and look at the screen.')).toBeTruthy();
    fireEvent.click(button('Ring a test doorbell'));
    await waitFor(() => expect(mocked.testDoorbell).toHaveBeenCalledWith({ silent: false, tvs: false, screen: 'hall' }));
    expect(await screen.findByText(/It's ringing/)).toBeTruthy();
    fireEvent.click(button('Finish'));
    await waitFor(() => expect(heading().textContent).toBe('Done'));
  });

  it('Try it with no ring: says why, in words', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'try', room: 'kitchen', screen: 'hall' }));
    mocked.listRooms.mockResolvedValue({ rooms: [KITCHEN] });
    mocked.listPanels.mockResolvedValue({ panels: [BROWSER_SCREEN({ room_id: 'kitchen' })] });
    mocked.testDoorbell.mockResolvedValue({ rang: 0, screens: [], camera: null, place: '', skipped: [{ screen: 'hall', name: 'Hall', why: 'quiet' }] });
    render(<SetupGuide />);
    fireEvent.click(await screen.findByRole('button', { name: 'Ring a test doorbell' }));
    expect(await screen.findByText("The screen didn't ring: it's in its night.")).toBeTruthy();
  });

  it('Try it without Home Assistant: Dinner\'s ready, or words of your own, on this screen', async () => {
    mocked.standalone.mockResolvedValue(SOLO('standalone'));
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'try', room: 'kitchen', screen: 'hall' }));
    mocked.listRooms.mockResolvedValue({ rooms: [KITCHEN] });
    mocked.listPanels.mockResolvedValue({ panels: [BROWSER_SCREEN({ room_id: 'kitchen' })] });
    mocked.sendMessage.mockResolvedValue({ ok: true, message: {} });
    render(<SetupGuide />);
    expect(await screen.findByText('Say something to it.')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Ring a test doorbell' })).toBeNull();
    fireEvent.click(button("Dinner's ready"));
    await waitFor(() => expect(mocked.sendMessage).toHaveBeenCalledWith({ room: 'kitchen', screens: ['hall'], text: "Dinner's ready", hours: 1 }));
    fireEvent.click(button('Type your own'));
    fireEvent.change(screen.getByRole('textbox', { name: 'What the screen says' }), { target: { value: 'Shoes on!' } });
    fireEvent.click(button('Send'));
    await waitFor(() => expect(mocked.sendMessage).toHaveBeenLastCalledWith({ room: 'kitchen', screens: ['hall'], text: 'Shoes on!', hours: 1 }));
    expect(await screen.findByText('Sent. Look at the screen.')).toBeTruthy();
  });
});

describe('plain errors', () => {
  it('passes the server’s own sentences and replaces everything else', () => {
    expect(plainError(new ApiError('Office tablet is in this room. Move it first.', 409)))
      .toBe('Office tablet is in this room. Move it first.');
    expect(plainError(new ApiError('Traceback (most recent call last):\n  File "x.py"', 400))).not.toMatch(/Traceback/);
    expect(plainError(new ApiError('[object Object]', 422))).toMatch(/not accepted/);
    expect(plainError(new ApiError('Internal Server Error', 500))).toMatch(/server ran into a problem/);
    expect(plainError(new ApiError('nope', 401))).toMatch(/signed out/);
    expect(plainError(new TypeError('Failed to fetch'))).toMatch(/Could not reach the server/);
  });
});

describe('without Home Assistant', () => {
  beforeEach(() => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'ha' }));
    mocked.listPeople.mockResolvedValue({ people: [] });
    mocked.getHave.mockResolvedValue({
      ...HAVE, basics: [], steps: [], items: HAVE.items.map((item) => ({ ...item, detected: false, chosen: false })),
    });
  });

  it('No says what is lost, needs no connection, and goes on to the first room', async () => {
    render(<SetupGuide />);
    await waitFor(() => expect(heading().textContent).toBe('Home Assistant'));
    expect(button('Next').disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: "I don't use it" }));
    await waitFor(() => expect(mocked.setStandaloneMode).toHaveBeenCalledWith('standalone'));
    expect(screen.getByText(/does a lot less/)).toBeTruthy();
    expect(screen.queryByText(/long-lived access token/)).toBeNull();
    await waitFor(() => expect(button('Next').disabled).toBe(false));
    fireEvent.click(button('Next'));
    await waitFor(() => expect(heading().textContent).toBe('Your first room'));
    // The rest, for somebody with it all ready: calendars and weather instead of rooms and people.
    fireEvent.click(await screen.findByRole('button', { name: 'Connect my systems now' }));
    await waitFor(() => expect(heading().textContent).toMatch(/What do you have/));
    // Nothing about what Home Assistant has, to somebody who said there is none.
    await screen.findByText(/turn anything on later/);
    expect(screen.queryByText(/found in Home Assistant/i)).toBeNull();
    fireEvent.click(button('Next'));
    await waitFor(() => expect(heading().textContent).toMatch(/^Calendars & weather/));
    expect(await screen.findByRole('textbox', { name: 'Your town' })).toBeTruthy();
  });

  it('a house that already answered No opens on its own steps', async () => {
    mocked.standalone.mockResolvedValue(SOLO('standalone'));
    render(<SetupGuide />);
    await waitFor(() => expect(button('Next').disabled).toBe(false));
    expect(screen.getByRole('button', { name: "I don't use it" }).getAttribute('aria-pressed')).toBe('true');
    fireEvent.click(screen.getByRole('button', { name: 'Yes, connect it' }));
    await waitFor(() => expect(mocked.setStandaloneMode).toHaveBeenCalledWith('full'));
    expect(button('Next').disabled).toBe(true);
  });
});

describe('first-time review (#332)', () => {
  it('Home Assistant: signing in leads, and the token steps wait inside the token option', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'ha' }));
    render(<SetupGuide />);
    await waitFor(() => expect(mocked.getHaConnection).toHaveBeenCalled());
    expect(screen.getByText(/then press/).textContent).toMatch(/Sign in with Home Assistant/);
    expect(screen.queryByText('How do I get a token?')).toBeNull();
    fireEvent.click(within(haSection()).getByRole('button', { name: 'Use a long-lived token instead' }));
    expect(within(haSection()).getByText('How do I get a token?')).toBeTruthy();
  });

  it('one title says where you are, counting only the steps this house is asked', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'ha' }));
    render(<SetupGuide />);
    // The way to the first screen: seven steps; the rest come after Done.
    expect(await screen.findByRole('heading', { level: 2, name: 'Step 2 of 7' })).toBeTruthy();
    expect(screen.queryByRole('heading', { name: 'Guided setup' })).toBeNull();
    expect(screen.queryByRole('button', { name: /Calendars & weather/ })).toBeNull();
  });

  it('a phone opens the step list from one line, goes back to a done step, and Escape closes it (#332)', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'room', steps: { welcome: { state: 'done', at: 'x' } } }));
    render(<SetupGuide />);
    const steps = await screen.findByRole('navigation', { name: 'Setup steps' });
    const now = within(steps).getByRole('button', { name: 'Show every step: 3. Room' });
    const list = document.getElementById(now.getAttribute('aria-controls')!)!;
    expect(now.getAttribute('aria-expanded')).toBe('false');
    fireEvent.click(now);
    expect(now.getAttribute('aria-expanded')).toBe('true');
    expect(list.hasAttribute('data-open')).toBe(true);
    fireEvent.keyDown(list, { key: 'Escape' });
    expect(list.hasAttribute('data-open')).toBe(false);
    expect(document.activeElement).toBe(now);
    // The step it is on, picked again: nothing moves, and the focus is not lost with the list.
    fireEvent.click(now);
    fireEvent.click(within(list).getByRole('button', { name: /Room/ }));
    expect(document.activeElement).toBe(now);
    fireEvent.click(now);
    fireEvent.click(within(list).getByRole('button', { name: /Welcome \(done\)/ }));
    await waitFor(() => expect(heading().textContent).toBe('Welcome'));
    expect(list.hasAttribute('data-open')).toBe(false);
    expect(document.activeElement).toBe(heading());
  });

  it('a step passed over says optional in the step list, not skipped', async () => {
    mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'done', steps: { screen: { state: 'skipped', at: 'x' } } }));
    render(<SetupGuide />);
    const steps = await screen.findByRole('navigation', { name: 'Setup steps' });
    const first = within(steps).getByRole('button', { name: /Screen/ });
    expect(first.textContent).toMatch(/optional/);
    expect(first.textContent).not.toMatch(/skipped/);
  });

  it('First screen finishes only once a screen has connected, and its cards keep a way back', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      mocked.getSetupProgress.mockResolvedValue(progress({ current_step: 'screen' }));
      render(<SetupGuide />);
      await screen.findByText(/No screen has connected yet/);
      expect(button('Next').disabled).toBe(true);
      expect(button('Skip').disabled).toBe(false);
      fireEvent.click(screen.getByRole('link', { name: /A wall screen/ }));
      expect(window.sessionStorage.getItem('homeframe.guide.return')).toBe('1');
      expect(mocked.saveSetupProgress).not.toHaveBeenCalledWith(expect.objectContaining({ current_step: 'done' }));

      // What a screen added by code in a browser really reports: only the
      // page says hello (`browser_last_seen`); there is no agent, so
      // `online` and `last_seen` stay empty.
      mocked.listPanels.mockResolvedValue({ panels: [BROWSER_SCREEN()] });
      await vi.advanceTimersByTimeAsync(5500);
      expect(await screen.findByText('Hall is connected.')).toBeTruthy();
      await waitFor(() => expect(button('Next').disabled).toBe(false));
    } finally {
      vi.useRealTimers();
      window.sessionStorage.clear();
      window.location.hash = '';
    }
  });
});
