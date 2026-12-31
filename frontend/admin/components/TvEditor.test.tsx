/**
 * One TV's editor, against a stubbed hub API.
 *
 * Pinned: a save sends only what changed — the server merges top-level keys,
 * so the patch is the changed keys, nested objects whole — and reports
 * whether the TV got it; and the two ADB steps that change what the TV boots
 * into do nothing until confirmed.
 */

import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { registerCatalog, setLocale } from '../../src/core/i18n.js';
import { translatedAdmin } from '../../src/i18n/translated-admin';
import arWhere from '../../src/i18n/ar/admin/featureWhere.json';
import deWhere from '../../src/i18n/de/admin/featureWhere.json';
import type { TvConfig, TvInfo } from '../tvhub';
import { statusScreen, WithHouseStatus } from '../lib/houseStatus.testutil';

const mocks = vi.hoisted(() => ({
  getTv: vi.fn(),
  listAlbums: vi.fn(),
  haEntities: vi.fn(),
  haNotifyTargets: vi.fn(),
  tryOtherInput: vi.fn(),
  saveConfig: vi.fn(),
  vehicles: vi.fn(),
  homeRows: vi.fn(),
  adb: vi.fn(),
  adbKeyboard: vi.fn(),
  confirmDialog: vi.fn(),
}));
vi.mock('../tvhub', async (importOriginal) => {
  const real = await importOriginal<typeof import('../tvhub')>();
  const { confirmDialog: _confirm, ...hub } = mocks;
  return { ...real, tvHub: { ...real.tvHub, ...hub } };
});
vi.mock('./ui/confirm', () => ({ confirmDialog: mocks.confirmDialog }));

import { TvEditor, configPatch, roomControlsStatus } from './TvEditor';

const CONFIG: TvConfig = {
  layout: 'frame',
  theme: 'night',
  accent: '#e0a040',
  favorites: [{ package: 'com.plexapp.android', icon: 'glyph' }],
  calendars: ['calendar.family'],
  wallpaper: { albums: ['bundled'], rotate_minutes: 30 },
  screensaver: { albums: [], show_weather: true },
  quick_actions: [],
};
const TV: TvInfo = {
  id: 'office',
  room: 'office',
  name: 'Office',
  config: CONFIG,
  last_seen: 0,
  last_ip: '192.0.2.50',
  adb_port: 5555,
  app_version: '1.4.2',
  state: {},
  apps: [{ package: 'com.plexapp.android', label: 'Plex' }],
  created: 0,
  online: true,
  connected: true,
};

beforeEach(() => {
  // What the editor reads beside the hub (camera names, the areas and entities
  // of its pickers, the screensavers, the themes) has no server here. Those
  // were real requests to jsdom's localhost, five a test, each refused
  // whenever the loaded box got round to it: an error and a re-render landing
  // mid-test, or in the next one. Refused at once instead; every caller
  // already copes with that.
  vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('no server in this test'); }));
  mocks.getTv.mockResolvedValue(TV);
  mocks.haNotifyTargets.mockResolvedValue([]);
  mocks.vehicles.mockResolvedValue({ vehicles: [] });
  mocks.homeRows.mockResolvedValue({ home_rows: ['live_tv', 'plex', 'apps'] });
  mocks.listAlbums.mockResolvedValue([{ id: 'bundled', name: 'Built-in', kind: 'bundled', count: 3, images: ['b/a.jpg'] }]);
  mocks.haEntities.mockResolvedValue([
    { entity_id: 'calendar.family', name: 'Family', state: 'off' },
    { entity_id: 'calendar.work', name: 'Work', state: 'off' },
    { entity_id: 'weather.home', name: 'Home', state: 'cloudy' },
  ]);
});
afterEach(() => {
  for (const fn of Object.values(mocks)) fn.mockReset();
  vi.unstubAllGlobals();
});

/** A group of choices by its name (a selector, not a role query). */
function group(name: string): HTMLElement {
  const found = document.querySelector<HTMLElement>(`[role="group"][aria-label="${name}"]`);
  expect(found, name).toBeTruthy();
  return found!;
}

/** The page's one Save, with what it says beside it (#356). */
function savebar(): HTMLElement {
  const found = document.querySelector<HTMLElement>('[data-tv-save]');
  expect(found, 'the save bar').toBeTruthy();
  return found!;
}

/** One of the editor's sections, by its title (a DOM walk, not a role query). */
function sectionTitled(title: string): HTMLElement {
  const heading = [...document.querySelectorAll('section h2')].find((h) => h.textContent === title);
  expect(heading, title).toBeTruthy();
  return heading!.closest('section')!;
}

describe('the TV editor', () => {
  it('saves the changed keys as a patch with PUT, and says the TV got it', async () => {
    mocks.saveConfig.mockImplementation(async (_id: string, patch: Partial<TvConfig>) => ({
      ok: true, pushed: true, config: { ...CONFIG, ...patch },
    }));
    render(<TvEditor id="office" onBack={() => {}} />);
    // Every load is an answered mock: wait for the editor once, by a selector,
    // then ask each question inside the part of the page it is about. A role
    // query over the whole editor (500-odd nodes) costs 50-200 ms, and
    // findByRole ran one per poll and per DOM change while the editor loaded:
    // the first test of the file took 15 s under a loaded CI run and timed out
    // (vitest-clock, 2026-12-03). Same questions, each over the few nodes it is about.
    const layout = within(await waitFor(() => group('Layout')));
    const theme = within(group('Theme'));
    const bar = within(savebar());

    fireEvent.click(layout.getByRole('button', { name: /^Minimal/ }));
    fireEvent.click(theme.getByRole('button', { name: /^Frost/ }));
    expect(bar.getByText('Not saved')).toBeTruthy();
    // Another tab of the same page (#356): the draft goes along, nothing asks.
    fireEvent.click(screen.getByRole('link', { name: 'Home screen' }));
    const info = within(await waitFor(() => sectionTitled('Home screen information')));
    // An ordered pick list: search, pick, and it lands after what was there.
    fireEvent.change(info.getByRole('textbox', { name: 'Add a calendar' }), { target: { value: 'wor' } });
    fireEvent.click(info.getByRole('option', { name: /Work/ }));

    fireEvent.click(bar.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(mocks.saveConfig).toHaveBeenCalledTimes(1));
    expect(mocks.saveConfig).toHaveBeenCalledWith('office', {
      layout: 'minimal',
      theme: 'frost',
      calendars: ['calendar.family', 'calendar.work'],
    });
    expect(await bar.findByText('Saved and sent to the TV.')).toBeTruthy();
    // Saved: nothing is pending, so the button offers a resend instead.
    expect(bar.getByRole('button', { name: 'Save and resend' })).toBeTruthy();
  });

  it('leaves official weather alerts off until each choice is turned on (#240)', async () => {
    mocks.saveConfig.mockImplementation(async (_id: string, patch: Partial<TvConfig>) => ({
      ok: true, pushed: true, config: { ...CONFIG, ...patch },
    }));
    render(<TvEditor id="office" tab="buttons" onBack={() => {}} />);
    await screen.findByLabelText('Show official weather alerts on this TV');
    const box = (name: string) => screen.queryByLabelText(name) as HTMLInputElement | null;
    expect(box('Show official weather alerts on this TV')!.checked).toBe(false);
    expect(box('Wake this TV for a Severe or Extreme alert')!.checked).toBe(false);
    // The night choice is offered only to a TV that wakes at all.
    expect(box('Also in its quiet hours, for Extreme alerts only')).toBeNull();
    fireEvent.click(box('Show official weather alerts on this TV')!);
    fireEvent.click(box('Wake this TV for a Severe or Extreme alert')!);
    expect(box('Also in its quiet hours, for Extreme alerts only')!.checked).toBe(false);
    const bar = within(savebar());
    fireEvent.click(bar.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(mocks.saveConfig).toHaveBeenCalledTimes(1));
    expect(mocks.saveConfig).toHaveBeenCalledWith('office', { weather_alerts: true, wake_for_weather: true });
  });

  it('leaves room controls off, then turns them on with a key and says what the TV lacks (#398)', async () => {
    mocks.getTv.mockResolvedValue({ ...TV, state: { overlay: false, key_service: true } });
    mocks.saveConfig.mockImplementation(async (_id: string, patch: Partial<TvConfig>) => ({
      ok: true, pushed: true, config: { ...CONFIG, ...patch },
    }));
    render(<TvEditor id="office" tab="buttons" onBack={() => {}} />);
    const box = (await screen.findByLabelText('Open room controls with a remote key')) as HTMLInputElement;
    expect(box.checked).toBe(false);
    const section = within(sectionTitled('Room controls over other apps'));
    expect(section.queryByLabelText('Key')).toBeNull();
    fireEvent.click(box);
    // Without "Display over other apps" the admin says what to allow on the TV.
    expect(section.getByText(/Special app access → Display over other apps/)).toBeTruthy();
    fireEvent.change(section.getByLabelText('Key'), { target: { value: 'KEYCODE_PROG_GREEN' } });
    fireEvent.click(within(savebar()).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(mocks.saveConfig).toHaveBeenCalledTimes(1));
    expect(mocks.saveConfig).toHaveBeenCalledWith('office', { room_controls: { enabled: true, key: 'KEYCODE_PROG_GREEN' } });
  });

  it('reads what stands between a TV and its room controls (#398)', () => {
    expect(roomControlsStatus({ overlay: true, key_service: true })).toEqual({ key: 'ready', warn: false });
    expect(roomControlsStatus({ overlay: false, key_service: true }).key).toBe('overlay');
    expect(roomControlsStatus({ overlay: true, key_service: false }).key).toBe('keyService');
    expect(roomControlsStatus({ distribution: 'amazon', overlay: false }).key).toBe('amazon');
    // an app older than the feature says neither
    expect(roomControlsStatus({ overlay: true }).key).toBe('unknown');
    expect(roomControlsStatus(undefined).key).toBe('unknown');
  });

  it('sets the language on this TV, or gives it back to the house (#95)', async () => {
    mocks.saveConfig.mockImplementation(async (_id: string, patch: Partial<TvConfig>) => ({
      ok: true, pushed: true, config: { ...CONFIG, ...patch },
    }));
    render(<TvEditor id="office" onBack={() => {}} />);
    const language = await screen.findByLabelText('Language on this screen') as HTMLSelectElement;
    expect(language.value).toBe('');
    expect([...language.options].map((option) => option.value)).toContain('ar');
    fireEvent.change(language, { target: { value: 'ar' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(mocks.saveConfig).toHaveBeenCalledWith('office', { locale: 'ar' }));
    await screen.findByText('Saved and sent to the TV.');
    fireEvent.change(language, { target: { value: '' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(mocks.saveConfig).toHaveBeenLastCalledWith('office', { locale: null }));
  });

  it('connects to a TV it lost again with the setup guide, from the top (#333)', async () => {
    render(<TvEditor id="office" tab="device" onBack={() => {}} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Connect again' }));
    expect(await screen.findByText('Which TV is it?')).toBeTruthy();
    expect(screen.getByRole('radio', { name: /Google TV/ })).toBeTruthy();
  });

  it('sends a port typed after the TV address, and holds back an address that is not one', async () => {
    mocks.adb.mockResolvedValue({ ok: true });
    render(<TvEditor id="office" tab="device" onBack={() => {}} />);
    const address = await screen.findByPlaceholderText("from the TV's last check-in");
    fireEvent.change(address, { target: { value: '10.0.0.7:37123' } });
    fireEvent.click(screen.getByRole('button', { name: '1. Discover + back up' }));
    await waitFor(() => expect(mocks.adb).toHaveBeenCalledWith('office', 'discover', { ip: '10.0.0.7', port: 37123 }));
    fireEvent.change(address, { target: { value: '10.0.0.7:70000' } });
    expect((screen.getByRole('button', { name: '1. Discover + back up' }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/1 to 65535/)).toBeTruthy();
  });

  it('sets how often the background changes, in plain words and within a day', async () => {
    mocks.saveConfig.mockImplementation(async (_id: string, patch: Partial<TvConfig>) => ({
      ok: true, pushed: true, config: { ...CONFIG, ...patch },
    }));
    render(<TvEditor id="office" onBack={() => {}} />);
    const every = await screen.findByLabelText(/^Change the background every/);
    fireEvent.change(every, { target: { value: '5000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(mocks.saveConfig).toHaveBeenCalledWith('office', {
      wallpaper: { albums: ['bundled'], rotate_minutes: 1440 },
    }));
  });

  it('sets the morning and night notes a line each, empty for the built-in ones', async () => {
    mocks.getTv.mockResolvedValue({ ...TV, config: { ...CONFIG, night_notes: ['Sleep well.'] } });
    mocks.saveConfig.mockImplementation(async (_id: string, patch: Partial<TvConfig>) => ({
      ok: true, pushed: true, config: { ...CONFIG, ...patch },
    }));
    render(<TvEditor id="office" tab="times" onBack={() => {}} />);
    const morning = await screen.findByLabelText(/^Morning notes \(one per line/);
    fireEvent.change(morning, { target: { value: 'Have a good day.\nHi {pets}.' } });
    const night = screen.getByLabelText(/^Night notes \(one per line/);
    expect((night as HTMLTextAreaElement).value).toBe('Sleep well.');
    fireEvent.change(night, { target: { value: '' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(mocks.saveConfig).toHaveBeenCalledWith('office', {
      morning_notes: ['Have a good day.', 'Hi {pets}.'],
      night_notes: [],
    }));
  });

  it('says when the TV was not there to receive it', async () => {
    mocks.saveConfig.mockResolvedValue({ ok: true, pushed: false, config: { ...CONFIG, accent: '#ff0000' } });
    render(<TvEditor id="office" onBack={() => {}} />);
    fireEvent.click(await screen.findByRole('radio', { name: 'Its own' }));
    fireEvent.change(screen.getByLabelText('This TV’s accent'), { target: { value: '#ff0000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(mocks.saveConfig).toHaveBeenCalledWith('office', { accent: '#ff0000' }));
    expect(await screen.findByText('Saved. The TV picks it up when it reconnects.')).toBeTruthy();
  });

  it('only rolls the TV back to the Google home once confirmed', async () => {
    mocks.adb.mockResolvedValue({ done: ['restored'] });
    mocks.confirmDialog.mockResolvedValue(false);
    render(<TvEditor id="office" tab="device" onBack={() => {}} />);
    const rollback = await screen.findByRole('button', { name: 'Restore Google home' });
    fireEvent.click(rollback);
    await waitFor(() => expect(mocks.confirmDialog).toHaveBeenCalled());
    expect(mocks.adb).not.toHaveBeenCalled();

    mocks.confirmDialog.mockResolvedValue(true);
    fireEvent.click(rollback);
    await waitFor(() => expect(mocks.adb).toHaveBeenCalledWith('office', 'rollback', { ip: '192.0.2.50' }));
    expect((await screen.findByTestId('adb-output')).textContent).toMatch(/restored/);
  });

  it('offers the on-screen keyboard only when the TV types on a phone, and only on a click', async () => {
    mocks.getTv.mockResolvedValue({ ...TV, keyboard: { default: 'com.google.android.tv.remote.service/.ImeBridgeService', on_screen: false } });
    mocks.adbKeyboard.mockResolvedValue({ keyboard: 'com.google.android.inputmethod.latin/com.android.inputmethod.latin.LatinIME' });
    render(<TvEditor id="office" tab="device" onBack={() => {}} />);
    const offer = await screen.findByRole('button', { name: 'Use the on-screen keyboard' });
    expect(mocks.adbKeyboard).not.toHaveBeenCalled();
    fireEvent.click(offer);
    await waitFor(() => expect(mocks.adbKeyboard).toHaveBeenCalledWith('office', { ip: '192.0.2.50' }));
    await waitFor(() => expect(screen.queryByTestId('tv-keyboard')).toBeNull());
    expect((await screen.findByTestId('adb-output')).textContent).toMatch(/on-screen keyboard again/);
  });

  it('says nothing about the keyboard when the TV draws its own, or does not say', async () => {
    mocks.getTv.mockResolvedValue({ ...TV, keyboard: { default: 'com.google.android.inputmethod.latin/com.android.inputmethod.latin.LatinIME', on_screen: true } });
    render(<TvEditor id="office" tab="device" onBack={() => {}} />);
    await screen.findByRole('button', { name: 'Restore Google home' });
    expect(screen.queryByTestId('tv-keyboard')).toBeNull();
  });

  it('sets what the info lines read, sending the roles whole', async () => {
    mocks.getTv.mockResolvedValue({ ...TV, config: { ...CONFIG, entities: { people: [], front_lock: 'lock.porch' } } });
    mocks.haEntities.mockResolvedValue([{ entity_id: 'person.ann', name: 'Ann', state: 'home' }]);
    mocks.saveConfig.mockImplementation(async (_id: string, patch: Partial<TvConfig>) => ({
      ok: true, pushed: true, config: { ...CONFIG, ...patch },
    }));
    render(<TvEditor id="office" tab="home" onBack={() => {}} />);

    expect(await screen.findByText('What the info lines read')).toBeTruthy();
    fireEvent.change(screen.getByRole('textbox', { name: 'Add a person' }), { target: { value: 'an' } });
    fireEvent.click(screen.getByRole('option', { name: /Ann/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Add a leave-by time' }));
    fireEvent.change(screen.getByRole('combobox', { name: 'Whose' }), { target: { value: 'person.ann' } });

    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(mocks.saveConfig).toHaveBeenCalledTimes(1));
    expect(mocks.saveConfig).toHaveBeenCalledWith('office', {
      entities: { people: ['person.ann'], front_lock: 'lock.porch', leave_by: [{ sensor: '', person: 'person.ann' }] },
    });
  });

  it('sends alerts elsewhere while another input is on, set in its own section (#340)', async () => {
    mocks.haEntities.mockResolvedValue([
      { entity_id: 'media_player.office_tv', name: 'Office TV', state: 'on' },
      { entity_id: 'assist_satellite.office', name: 'Office voice', state: 'idle' },
      { entity_id: 'light.desk', name: 'Desk lamp', state: 'off' },
      { entity_id: 'person.ann', name: 'Ann', state: 'home' },
    ]);
    mocks.haNotifyTargets.mockResolvedValue([
      { id: 'notify.office_tv', name: 'office_tv', kind: 'action' },
      { id: 'notify.kitchen_display', name: 'Kitchen display', kind: 'entity' },
    ]);
    mocks.saveConfig.mockImplementation(async (_id: string, patch: Partial<TvConfig>) => ({
      ok: true, pushed: true, config: { ...CONFIG, ...patch },
    }));
    render(<TvEditor id="office" tab="buttons" onBack={() => {}} />);
    const section = within(await waitFor(() => sectionTitled('Alerts while another input is on')));
    // Off until it is turned on: nothing else to fill in yet.
    expect(section.queryByRole('combobox', { name: /Input or source entity/ })).toBeNull();
    fireEvent.click(section.getByRole('checkbox', { name: /Send this TV's alerts elsewhere/ }));

    // A media player's input is its source: picked, the attribute fills itself in.
    fireEvent.change(section.getByRole('combobox', { name: /Input or source entity/ }), { target: { value: 'media_player.office_tv' } });
    expect((section.getByRole('textbox', { name: /Attribute to read/ }) as HTMLInputElement).value).toBe('source');
    // Typed as text: "PlayStation 5" keeps its space while it is typed.
    const values = section.getByRole('textbox', { name: /^Values/ }) as HTMLInputElement;
    fireEvent.change(values, { target: { value: 'PlayStation ' } });
    expect(values.value).toBe('PlayStation ');
    fireEvent.change(values, { target: { value: 'PlayStation 5, HDMI 2' } });
    // The pop-up's targets: a notify action Home Assistant lists (not an entity), picked;
    // and one it doesn't list, typed and taken with Enter.
    const notify = await waitFor(() => {
      const box = section.getByRole('textbox', { name: 'Add a pop-up target' });
      fireEvent.change(box, { target: { value: 'office' } });
      section.getByRole('option', { name: /office_tv.*action/ });
      return box;
    });
    fireEvent.click(section.getByRole('option', { name: /office_tv.*action/ }));
    fireEvent.change(notify, { target: { value: 'lg den' } });
    fireEvent.keyDown(notify, { key: 'Enter' });
    expect(section.getByText('notify.lg_den')).toBeTruthy();
    fireEvent.change(section.getByRole('combobox', { name: /Announce on a speaker/ }), { target: { value: 'assist_satellite.office' } });
    // A voice assistant speaks with its own voice: no engine to pick.
    expect(section.queryByRole('combobox', { name: /Text-to-speech engine/ })).toBeNull();
    fireEvent.change(section.getByRole('textbox', { name: 'Add a light to flash' }), { target: { value: 'de' } });
    fireEvent.click(section.getByRole('option', { name: /Desk lamp/ }));
    fireEvent.change(section.getByRole('textbox', { name: 'Add a person to tell' }), { target: { value: 'an' } });
    fireEvent.click(section.getByRole('option', { name: /Ann/ }));
    fireEvent.change(section.getByRole('combobox', { name: /Alerts that aren't urgent/ }), { target: { value: 'phones' } });

    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(mocks.saveConfig).toHaveBeenCalledTimes(1));
    expect(mocks.saveConfig).toHaveBeenCalledWith('office', {
      other_input: {
        enabled: true, entity: 'media_player.office_tv', attribute: 'source',
        values: ['PlayStation 5', 'HDMI 2'], match: 'other', notify: ['notify.office_tv', 'notify.lg_den'],
        speaker: 'assist_satellite.office', tts: '', flash: ['light.desk'], phones: ['person.ann'],
        non_urgent: 'phones',
      },
    });
  });

  it("picks a media player's text-to-speech engine and tries the targets (#363)", async () => {
    mocks.haEntities.mockResolvedValue([
      { entity_id: 'media_player.kitchen', name: 'Kitchen speaker', state: 'idle' },
      { entity_id: 'tts.piper', name: 'Piper', state: 'unknown' },
      { entity_id: 'tts.cloud', name: 'Home Assistant Cloud', state: 'unknown' },
    ]);
    mocks.haNotifyTargets.mockResolvedValue([]);
    mocks.tryOtherInput.mockResolvedValue({ ok: true, results: [
      { kind: 'speaker', target: 'media_player.kitchen', ok: true },
      { kind: 'notify', target: 'notify.office_tv', ok: false },
    ] });
    render(<TvEditor id="office" tab="buttons" onBack={() => {}} />);
    const section = within(await waitFor(() => sectionTitled('Alerts while another input is on')));
    fireEvent.click(section.getByRole('checkbox', { name: /Send this TV's alerts elsewhere/ }));
    const tryButton = section.getByRole('button', { name: 'Send a test' }) as HTMLButtonElement;
    // Nothing to send to yet.
    expect(tryButton.disabled).toBe(true);
    await waitFor(() => expect(section.getAllByRole('option', { name: 'Kitchen speaker' }).length).toBeGreaterThan(0));
    fireEvent.change(section.getByRole('combobox', { name: /Announce on a speaker/ }), { target: { value: 'media_player.kitchen' } });
    const engine = section.getByRole('combobox', { name: /Text-to-speech engine/ }) as HTMLSelectElement;
    // Left alone, the first one Home Assistant has, as before.
    expect(engine.value).toBe('');
    fireEvent.change(engine, { target: { value: 'tts.piper' } });
    const notify = section.getByRole('textbox', { name: 'Add a pop-up target' });
    fireEvent.change(notify, { target: { value: 'notify.office_tv' } });
    fireEvent.keyDown(notify, { key: 'Enter' });

    // Tried as it is on the page, before a save.
    fireEvent.click(tryButton);
    await waitFor(() => expect(mocks.tryOtherInput).toHaveBeenCalledTimes(1));
    expect(mocks.tryOtherInput).toHaveBeenCalledWith('office', expect.objectContaining({
      speaker: 'media_player.kitchen', tts: 'tts.piper', notify: ['notify.office_tv'],
    }));
    await waitFor(() => section.getByText(/Sent to 1 of 2\. These didn't take it: notify\.office_tv/));
    expect(mocks.saveConfig).not.toHaveBeenCalled();
  });

  it('offers a picker when Home Assistant has several cars, filling the car role from the one chosen', async () => {
    mocks.vehicles.mockResolvedValue({
      vehicles: [
        { id: 'dev-a', name: 'Rover', platform: 'tesla_fleet', tv_role: { name: 'Rover', level: 'sensor.rover_battery_level', range: 'sensor.rover_battery_range' } },
        { id: 'dev-b', name: 'Scout', platform: 'kia_uvo', tv_role: { name: 'Scout', level: 'sensor.scout_ev_battery_level', cable: 'binary_sensor.scout_plugged_in' } },
      ],
    });
    mocks.saveConfig.mockImplementation(async (_id: string, patch: Partial<TvConfig>) => ({
      ok: true, pushed: true, config: { ...CONFIG, ...patch },
    }));
    render(<TvEditor id="office" tab="home" onBack={() => {}} />);

    const picker = await screen.findByRole('combobox', { name: /Which car/ });
    fireEvent.change(picker, { target: { value: 'dev-b' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(mocks.saveConfig).toHaveBeenCalledTimes(1));
    expect(mocks.saveConfig).toHaveBeenCalledWith('office', {
      entities: { car: { name: 'Scout', level: 'sensor.scout_ev_battery_level', cable: 'binary_sensor.scout_plugged_in' } },
    });
  });

  it('shows no car picker for a house with one car or none', async () => {
    mocks.vehicles.mockResolvedValue({
      vehicles: [{ id: 'dev-a', name: 'Rover', platform: 'tesla_fleet', tv_role: { name: 'Rover', level: 'sensor.rover_battery_level' } }],
    });
    render(<TvEditor id="office" tab="home" onBack={() => {}} />);
    expect(await screen.findByText('What the info lines read')).toBeTruthy();
    await waitFor(() => expect(mocks.vehicles).toHaveBeenCalled());
    expect(screen.queryByRole('combobox', { name: /Which car/ })).toBeNull();
  });

  it("follows the house's row order until it picks its own, and goes back by clearing it (#315)", async () => {
    mocks.saveConfig.mockImplementation(async (_id: string, patch: Partial<TvConfig>) => ({
      ok: true, pushed: true, config: { ...CONFIG, ...patch },
    }));
    render(<TvEditor id="office" tab="home" onBack={() => {}} />);
    const extras = within(await waitFor(() => sectionTitled('Extras')));
    const rows = extras.getByRole('combobox', { name: /^Order of the home screen's rows/ }) as HTMLSelectElement;
    // No order of its own: the house's, named.
    await waitFor(() => expect(within(rows).getByRole('option', { name: 'Use the house default (Live TV, then Plex, then apps)' })).toBeTruthy());
    expect(rows.value).toBe('');

    fireEvent.change(rows, { target: { value: 'apps,plex,live_tv' } });
    const bar = within(savebar());
    fireEvent.click(bar.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(mocks.saveConfig).toHaveBeenCalledWith('office', { home_rows: ['apps', 'plex', 'live_tv'] }));

    await waitFor(() => expect(rows.value).toBe('apps,plex,live_tv'));
    fireEvent.change(rows, { target: { value: '' } });
    fireEvent.click(bar.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(mocks.saveConfig).toHaveBeenLastCalledWith('office', { home_rows: null }));
  });

  it("turns Twitch's Live now row on from Home screen's Extras, off until then (#343)", async () => {
    render(<TvEditor id="office" tab="home" onBack={() => {}} />);
    const extras = within(await waitFor(() => sectionTitled('Extras')));
    const twitch = extras.getByRole('checkbox', { name: /^Twitch: Live now row/ }) as HTMLInputElement;
    expect(twitch.checked).toBe(false);
    // It sits under the Live TV row's tick, as the row sits under Live TV on the TV.
    const ticks = extras.getAllByRole('checkbox').map((box) => box.getAttribute('aria-label') ?? box.closest('label')?.textContent ?? '');
    expect(ticks.findIndex((words) => /^Twitch/.test(words))).toBe(ticks.findIndex((words) => /^Live TV row/.test(words)) + 1);
    fireEvent.click(twitch);
    fireEvent.click(within(savebar()).getByRole('button', { name: 'Save' }));
    // Every Extras tick is sent with it (one onChange for all of them); this one is on.
    await waitFor(() => expect(mocks.saveConfig).toHaveBeenCalledWith('office', expect.objectContaining({ twitch_live: true })));
  });

  it('counts a missing key and null as the same, and sends null for one cleared', () => {
    expect(configPatch(CONFIG, { ...CONFIG, home_rows: null })).toEqual({});
    expect(configPatch({ ...CONFIG, home_rows: ['apps', 'plex', 'live_tv'] }, CONFIG)).toEqual({ home_rows: null });
  });

  it('diffs only top-level keys, sending a nested object whole', () => {
    const after = { ...CONFIG, wallpaper: { ...CONFIG.wallpaper, rotate_minutes: 5 } };
    expect(configPatch(CONFIG, after)).toEqual({ wallpaper: { albums: ['bundled'], rotate_minutes: 5 } });
    expect(configPatch(CONFIG, { ...CONFIG })).toEqual({});
  });
});

describe("the TV's page, the wall screen's design (#356)", () => {
  for (const width of [390, 1280]) {
    it(`has Back above the name, its status word, tabs and one Save beside the preview at ${width} px`, async () => {
      window.innerWidth = width;
      render(
        <WithHouseStatus screens={[statusScreen({ id: 'office', source: 'tv', kind: 'tv', state: 'working', name: 'Office' })]}>
          <TvEditor id="office" tab="buttons" onBack={() => {}} />
        </WithHouseStatus>,
      );
      const heading = await screen.findByRole('heading', { level: 1, name: 'Office' });
      const page = heading.closest('.hda-object')!;
      // Back first, then the name: the same place and size as a wall screen's page.
      const back = within(page as HTMLElement).getByRole('link', { name: 'Screens' });
      expect(back.compareDocumentPosition(heading) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(back.className).toBe('hda-back');
      expect(within(heading.closest('header')!).getByText('Working')).toBeTruthy();
      expect(screen.getByText('TV · Homeframe 1.4.2')).toBeTruthy();
      // The tab in the address is the one showing, and only its sections are drawn.
      const tabs = screen.getByRole('navigation', { name: 'Office pages' });
      expect(within(tabs).getAllByRole('link').map((link) => link.textContent)).toEqual(['Look', 'Home screen', 'Buttons', 'Morning and night', 'Device']);
      expect(within(tabs).getByRole('link', { name: 'Buttons' }).getAttribute('aria-current')).toBe('page');
      expect(within(tabs).getByRole('link', { name: 'Device' }).getAttribute('href')).toBe('#/screens/tv/office/device');
      sectionTitled('One-press buttons and pop-ups');
      expect(screen.queryByText('Install and manage')).toBeNull();
      // The preview beside the fields (on top on a phone, by the stylesheet), on every tab.
      expect(screen.getByRole('complementary', { name: 'Preview' })).toBeTruthy();
      // One Save, in the bar that stays in view (sticky under the phone's top bar).
      const bar = savebar();
      expect(bar.className).toBe('hda-savebar');
      expect(within(bar).getByRole('button', { name: 'Save and resend' })).toBeTruthy();
      expect(screen.getAllByRole('button', { name: /^Save/ })).toHaveLength(1);
    });
  }

  it('says "Not saved" beside Save while a change waits, and opens the tab it is told', async () => {
    const { rerender } = render(<TvEditor id="office" onBack={() => {}} />);
    const layout = within(await waitFor(() => group('Layout')));
    expect(within(savebar()).queryByText('Not saved')).toBeNull();
    fireEvent.click(layout.getByRole('button', { name: /^Minimal/ }));
    expect(within(savebar()).getByText('Not saved')).toBeTruthy();
    expect(within(savebar()).getByRole('button', { name: 'Save' })).toBeTruthy();
    // Back or a link to `#/screens/tv/office/times` moves the page to that tab.
    rerender(<TvEditor id="office" tab="times" onBack={() => {}} />);
    await waitFor(() => sectionTitled('Morning screen'));
    expect(within(savebar()).getByText('Not saved')).toBeTruthy();
  });
});

describe("the TV editor in the admin's language (#332)", () => {
  afterEach(async () => { await setLocale('en-US'); });

  for (const tag of ['de', 'ar'] as const) {
    it(`names its sections, the layouts and the buttons in ${tag}, as Features' set-up paths do`, async () => {
      const words = translatedAdmin(tag);
      registerCatalog(tag, words);
      await setLocale(tag);
      render(<TvEditor id="office" onBack={() => {}} />);
      const layout = within(await waitFor(() => group(words['admin.tv.layout.label']!)));
      sectionTitled(words['admin.tv.section.look']!);
      expect(layout.getByRole('button', { name: new RegExp(`^${words['admin.tv.layout.minimal.name']}`) })).toBeTruthy();
      // Each tab by its own words, and the sections on it (#356).
      const open = async (tab: string, sections: string[]) => {
        fireEvent.click(screen.getByRole('link', { name: words[`admin.tv.tab.${tab}`]! }));
        await waitFor(() => sectionTitled(words[sections[0]!]!));
        for (const key of sections) sectionTitled(words[key]!);
      };
      await open('home', ['admin.tv.section.info', 'admin.tv.section.entities', 'admin.tv.section.extras']);
      await open('buttons', ['admin.tv.section.buttons', 'admin.tv.otherInput.title']);
      await open('device', ['admin.tv.section.install']);
      expect(screen.getByRole('button', { name: words['admin.tv.rollback.action'] })).toBeTruthy();
      // The set-up paths on the Features page name these sections by the same words.
      const where: Record<string, string> = tag === 'de' ? deWhere : arWhere;
      expect(where['admin.featureWhere.tv_buttons']).toContain(words['admin.tv.section.buttons']);
      expect(where['admin.featureWhere.car']).toContain(words['admin.tv.section.entities']);
      expect(where['admin.featureWhere.plex_rows']).toContain(words['admin.tv.section.extras']);
      expect(where['admin.featureWhere.tv_music']).toContain(words['admin.tv.speakers.label']);
      for (const english of ['One-press buttons and pop-ups', 'What the info lines read', 'Install and manage', 'Restore Google home']) {
        expect(screen.queryByText(english)).toBeNull();
      }
    });
  }
});
