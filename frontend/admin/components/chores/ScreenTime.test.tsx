// @vitest-environment jsdom
/**
 * Screen time on the Chores page (#344): a kid's daily TV minutes, "chores
 * first", their apps, and the TVs that ask "Who's watching?". A made-up
 * family: Alex (a grown-up) and Robin (a kid profile), one TV in the den.
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({
  setup: vi.fn(),
  saveRule: vi.fn(async (item: unknown) => item),
  deleteRule: vi.fn(async () => ({ deleted: 'x' })),
  adjust: vi.fn(async () => ({})),
  saveOptions: vi.fn(async (warn: number) => ({ warn_minutes: warn })),
  saveTv: vi.fn(async (tv: unknown) => tv),
  saveConsoles: vi.fn(async (consoles: unknown) => ({ consoles, now: [] })),
  setKidPin: vi.fn(async (person: string) => ({ person, pin: true })),
  removeKidPin: vi.fn(async (person: string) => ({ person, pin: false })),
  listTvs: vi.fn(),
  listRooms: vi.fn(async () => ({ rooms: [{ id: 'den', name: 'Den room', occupancy_sources: [] }] })),
}));

vi.mock('../../api/allowance', () => ({ allowanceApi: mocks }));
vi.mock('../../tvhub', () => ({ tvHub: { listTvs: mocks.listTvs } }));
vi.mock('../../api', () => ({ ApiError: class extends Error {} }));
vi.mock('../../api/household', () => ({ roomsApi: { listRooms: mocks.listRooms } }));
// The entity picker reads Home Assistant: a plain field stands in for it here.
vi.mock('../EntityPicker', () => ({
  EntityPicker: ({ label, value, onChange }: { label: string; value: string | null; onChange: (id: string | null) => void }) => (
    <label>{label}<input aria-label={label} value={value ?? ''} onChange={(event) => onChange(event.target.value || null)} /></label>
  ),
}));

import { registerCatalog } from '../../../src/core/i18n.js';
import adminWords from '../../../src/i18n/en/admin';
import { appsOf, bedtimeWords, minutesWords, ScreenTime } from './ScreenTime';
import { consoleId } from './Consoles';
import { _setFeatures } from '../features/useFeatures';

registerCatalog('en', adminWords);

const PEOPLE = [
  { id: 'person_alex', name: 'Alex', kid: false },
  { id: 'local_robin', name: 'Robin', kid: true },
];
const DEN = { id: 'den', name: 'Den', room: 'den', apps: [
  { package: 'com.example.chat', label: 'Chat' }, { package: 'org.example.reading', label: 'Reading' }] };

function setup(withRule = true) {
  return {
    allowances: withRule ? [{ person: 'local_robin', kind: 'tv', daily_minutes: 60, weekend_minutes: 90, chores_first: true, active: true }] : [],
    warn_minutes: 5,
    kinds: ['tv', 'console', 'internet'],
    people: PEOPLE,
    today: withRule ? { local_robin: { tv: { limited: true, allowed: 60, used: 25, left: 35, open: true, gate_open: true, chores_left: 0 } } } : {},
    tv: { tvs: [], apps: withRule ? { local_robin: { blocked: ['com.example.chat'], free: [] } } : {} },
  };
}

beforeEach(() => {
  mocks.setup.mockResolvedValue(setup());
  mocks.listTvs.mockResolvedValue([DEN]);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe('minutes as a parent reads them', () => {
  it('says hours and minutes', () => {
    expect(minutesWords(45)).toBe('45 min');
    expect(minutesWords(60)).toBe('1 h');
    expect(minutesWords(90)).toBe('1 h 30 min');
  });

  it('lists each app the TVs have once, by name', () => {
    const other = { ...DEN, id: 'bedroom', apps: [{ package: 'com.example.chat', label: 'Chat' }, { package: 'com.example.art', label: 'Art' }] };
    expect(appsOf([DEN, other] as never).map((a) => a.label)).toEqual(['Art', 'Chat', 'Reading']);
  });
});

describe('screen time', () => {
  it("shows a kid's day: their minutes, weekends, chores first, today and their apps", async () => {
    render(<ScreenTime version={0} />);
    const row = (await screen.findByText('Robin')).closest('tr')!;
    expect(row.textContent).toContain('chores first');
    expect(row.textContent).toContain('1 h, weekends 1 h 30 min');
    expect(row.textContent).toContain('25 min used, 35 min left');
    expect(row.textContent).toContain('1 blocked, 0 free');
  });

  it("adds a kid's TV time with their apps marked", async () => {
    mocks.setup.mockResolvedValue(setup(false));
    render(<ScreenTime version={0} />);
    fireEvent.click((await screen.findAllByRole('button', { name: 'Add screen time' }))[0]!);
    fireEvent.change(screen.getByLabelText(/TV a day/), { target: { value: '45' } });
    fireEvent.click(screen.getByLabelText('Chores first, then TV'));
    fireEvent.change(screen.getByLabelText('Reading for them'), { target: { value: 'free' } });
    fireEvent.change(screen.getByLabelText('Chat for them'), { target: { value: 'blocked' } });
    fireEvent.click(screen.getAllByRole('button', { name: 'Save' })[0]!);
    await waitFor(() => expect(mocks.saveTv).toHaveBeenCalled());
    expect(mocks.saveRule).toHaveBeenCalledWith({ person: 'local_robin', kind: 'tv', daily_minutes: 45, weekend_minutes: null, chores_first: true, active: true });
    expect(mocks.saveTv).toHaveBeenCalledWith({ tvs: [], apps: { local_robin: { blocked: ['com.example.chat'], free: ['org.example.reading'] } } });
  });

  it('refuses minutes that are not a number', async () => {
    mocks.setup.mockResolvedValue(setup(false));
    render(<ScreenTime version={0} />);
    fireEvent.click((await screen.findAllByRole('button', { name: 'Add screen time' }))[0]!);
    fireEvent.change(screen.getByLabelText(/TV a day/), { target: { value: '' } });
    expect((screen.getAllByRole('button', { name: 'Save' })[0] as HTMLButtonElement).disabled).toBe(true);
  });

  it('picks the TVs that ask who is watching', async () => {
    render(<ScreenTime version={0} />);
    fireEvent.click(await screen.findByLabelText('Den'));
    await waitFor(() => expect(mocks.saveTv).toHaveBeenCalledWith({ tvs: ['den'], apps: setup().tv.apps }));
  });

  it('says what a TV that asks cannot do, and nothing of one that does not ask', async () => {
    const tv = (id: string, name: string, state: object) => ({ ...DEN, id, name, state });
    mocks.listTvs.mockResolvedValue([
      tv('den', 'Den', { overlay: false, notifications: true, usage_access: true }),
      tv('loft', 'Loft', { overlay: false, notifications: false, usage_access: false }),
      tv('stick', 'Stick', { overlay: false, notifications: true, usage_access: true, fire_os: true }),
      tv('fine', 'Good TV', { overlay: true, notifications: false, usage_access: true }),
      tv('old', 'Older TV', {}),
      tv('away', 'Spare TV', { overlay: false, usage_access: false }),
    ]);
    mocks.setup.mockResolvedValue({ ...setup(), tv: { tvs: ['den', 'loft', 'stick', 'fine', 'old'], apps: {} } });
    render(<ScreenTime version={0} />);
    expect(await screen.findByText(/On .*Den.*, the heads-up is a short message.*Display over other apps/)).toBeTruthy();
    expect(screen.getByText(/On .*Loft.*, the heads-up can't be shown/)).toBeTruthy();
    expect(screen.getByText(/On .*Stick.*Fire TV has no setting/)).toBeTruthy();
    expect(screen.getByText(/Loft.* doesn't tell Homeframe which app is open/)).toBeTruthy();
    expect(screen.queryByText(/Good TV.*(heads-up|which app)/)).toBeNull();
    expect(screen.queryByText(/Older TV.*(heads-up|which app)/)).toBeNull();
    expect(screen.queryByText(/Spare TV.*(heads-up|which app)/)).toBeNull();
  });

  it('says what an Apple TV in the list can and cannot do', async () => {
    render(<ScreenTime version={0} />);
    await screen.findByLabelText('Den');
    expect(screen.queryByText(/Apple TV/)).toBeNull();
    mocks.listTvs.mockResolvedValue([DEN, { id: 'office', name: 'Office', room: 'office', apps: [], state: { platform: 'tvos' } }]);
    render(<ScreenTime version={1} />);
    expect(await screen.findByText(/On an Apple TV \(.*Office.*\), Homeframe asks who's watching/)).toBeTruthy();
  });

  it('says screen time is for kids in a house without one', async () => {
    mocks.setup.mockResolvedValue({ ...setup(false), people: [PEOPLE[0]] });
    render(<ScreenTime version={0} />);
    expect(await screen.findByText(/Screen time is for kids/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Add screen time' })).toBeNull();
  });

  it("gives a kid a PIN for the TV's picker, and takes it away (#364)", async () => {
    render(<ScreenTime version={0} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Edit' }));
    const field = screen.getByLabelText(/PIN on the TV/);
    fireEvent.change(field, { target: { value: '12' } });
    expect(screen.getByText('4 to 12 digits')).toBeTruthy();
    fireEvent.change(field, { target: { value: '7391' } });
    fireEvent.click(screen.getAllByRole('button', { name: 'Save' })[0]!);
    await waitFor(() => expect(mocks.setKidPin).toHaveBeenCalledWith('local_robin', '7391'));
    cleanup();
    mocks.setup.mockResolvedValue({ ...setup(), tv: { ...setup().tv, pins: ['local_robin'] } });
    render(<ScreenTime version={0} />);
    expect((await screen.findByText('Robin')).closest('tr')!.textContent).toContain('PIN');
    fireEvent.click(screen.getByRole('button', { name: 'Edit' }));
    fireEvent.click(screen.getByLabelText(/No PIN/));
    fireEvent.click(screen.getAllByRole('button', { name: 'Save' })[0]!);
    await waitFor(() => expect(mocks.removeKidPin).toHaveBeenCalledWith('local_robin'));
  });

  it('saves how early the heads-up comes', async () => {
    render(<ScreenTime version={0} />);
    const field = await screen.findByLabelText(/Heads-up before/);
    fireEvent.change(field, { target: { value: '10' } });
    const section = field.closest('section') ?? document.body;
    const saves = within(section as HTMLElement).getAllByRole('button', { name: 'Save' });
    fireEvent.click(saves[saves.length - 1]!);
    await waitFor(() => expect(mocks.saveOptions).toHaveBeenCalledWith(10));
  });
});

const PS5 = { id: 'ps5', name: 'PS5', entity_id: 'media_player.ps5', watts: null, room: 'den', player: 'local_robin', action: 'none', action_entity: '', active: true };

describe('consoles (#341)', () => {
  it('makes an id from the name, apart from the others', () => {
    expect(consoleId('Xbox Series X', [])).toBe('xbox-series-x');
    expect(consoleId('PS5', ['ps5'])).toBe('ps5-2');
    expect(consoleId('!!', [])).toBe('console');
  });

  it("adds a kid's console minutes, without the TV's apps", async () => {
    render(<ScreenTime version={0} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Add console time' }));
    expect(screen.queryByLabelText('Chat for them')).toBeNull();
    fireEvent.change(screen.getByLabelText(/Console a day/), { target: { value: '40' } });
    fireEvent.click(screen.getByLabelText('Chores first, then the console'));
    fireEvent.click(screen.getAllByRole('button', { name: 'Save' }).at(-1)!);
    await waitFor(() => expect(mocks.saveRule).toHaveBeenCalledWith({ person: 'local_robin', kind: 'console', daily_minutes: 40, weekend_minutes: null, chores_first: true, active: true }));
    expect(mocks.saveTv).not.toHaveBeenCalled();
  });

  it('adds a console on a power sensor that turns off its plug, and warns first', async () => {
    render(<ScreenTime version={0} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Add a console' }));
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'PS5' } });
    fireEvent.change(screen.getByLabelText('Entity'), { target: { value: 'sensor.ps5_plug_power' } });
    fireEvent.change(screen.getByLabelText(/In use at/), { target: { value: '35' } });
    fireEvent.change(screen.getByLabelText(/Usually played by/), { target: { value: 'local_robin' } });
    await screen.findByRole('option', { name: 'Den room' });
    fireEvent.change(screen.getByLabelText(/^Room/), { target: { value: 'den' } });
    expect(screen.queryByText(/cuts the console's power/)).toBeNull();
    fireEvent.change(screen.getByLabelText(/When time's up/), { target: { value: 'turn_off' } });
    expect(screen.getByText(/cuts the console's power/)).toBeTruthy();
    // The form is below the heads-up's own Save.
    const save = () => screen.getAllByRole('button', { name: 'Save' }).at(-1) as HTMLButtonElement;
    expect(save().disabled).toBe(true); // nothing picked to turn off yet
    fireEvent.change(screen.getByLabelText('Turn off'), { target: { value: 'switch.ps5_plug' } });
    fireEvent.click(save());
    await waitFor(() => expect(mocks.saveConsoles).toHaveBeenCalledWith([{
      ...PS5, entity_id: 'sensor.ps5_plug_power', watts: 35, action: 'turn_off', action_entity: 'switch.ps5_plug' }]));
  });

  it('asks where a console names its game only with game mode on (#342)', async () => {
    _setFeatures({ mode: 'ha', features: [{ id: 'game_mode', standalone: 'no', enabled: true }] } as never);
    try {
      render(<ScreenTime version={0} />);
      fireEvent.click(await screen.findByRole('button', { name: 'Add a console' }));
      expect(screen.getByText('Game name from')).toBeTruthy();
      expect(screen.getByLabelText("Pick where the game's name is")).toBeTruthy();
    } finally {
      _setFeatures(null);
    }
  });

  it('lists a console: on or off, who is playing, its room and what happens at the end', async () => {
    mocks.setup.mockResolvedValue({ ...setup(), consoles: { consoles: [PS5], now: [{ id: 'ps5', name: 'PS5', on: true, player: 'local_robin', player_name: 'Robin' }] } });
    render(<ScreenTime version={0} />);
    const row = (await screen.findByText('media_player.ps5')).closest('tr')!;
    expect(row.textContent).toContain('PS5 · on');
    expect(row.textContent).toContain('Robin');
    expect(row.textContent).toContain('Only the heads-up');
    await waitFor(() => expect(row.textContent).toContain('Den room'));
  });

  it("gives a kid's console time a bedtime and shows it (#367)", async () => {
    render(<ScreenTime version={0} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Add console time' }));
    fireEvent.change(screen.getByLabelText(/Console a day/), { target: { value: '40' } });
    fireEvent.change(screen.getAllByLabelText(/^Bedtime/).at(-1)!, { target: { value: '20:00' } });
    fireEvent.click(screen.getAllByRole('button', { name: 'Save' }).at(-1)!);
    await waitFor(() => expect(mocks.saveRule).toHaveBeenCalledWith({ person: 'local_robin', kind: 'console', daily_minutes: 40,
      weekend_minutes: null, chores_first: false, bedtime: '20:00', active: true }));
    expect(bedtimeWords('20:00')).toMatch(/^ · Bedtime 8:00\sPM$/);
    expect(bedtimeWords(null)).toBe('');
  });

  it("uses a Switch's own parental controls at the end (#367)", async () => {
    render(<ScreenTime version={0} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Add a console' }));
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'PS5' } });
    fireEvent.change(screen.getByLabelText('Entity'), { target: { value: 'media_player.ps5' } });
    fireEvent.change(screen.getByLabelText(/When time's up/), { target: { value: 'limit' } });
    expect(screen.getByText(/Nintendo Switch Parental Controls/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Max screentime today'), { target: { value: 'number.switch_max_screentime_today' } });
    fireEvent.click(screen.getAllByRole('button', { name: 'Save' }).at(-1)!);
    await waitFor(() => expect(mocks.saveConsoles).toHaveBeenCalledWith([expect.objectContaining({
      action: 'limit', action_entity: 'number.switch_max_screentime_today' })]));
  });
});
