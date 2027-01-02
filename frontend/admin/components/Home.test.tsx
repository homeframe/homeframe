/**
 * Home's list: what counts as needing attention, and in what order.
 */

import { afterEach, describe, expect, it } from 'vitest';

import { registerCatalog, setLocale } from '../../src/core/i18n.js';
import { translatedAdmin } from '../../src/i18n/translated-admin';

import type { Integration, StatusScreen } from '../api';
import type { FeatureCatalog } from '../api/features';
import { concerns, GONE_WHERE, goneWhere, isNewHouse, nextSteps, opensGuide, suggestionIds, type Concern, type HouseState } from './Home';
import { _resetSuggestions, firstSuggestion, notNow, stopSuggesting } from '../lib/suggestions';

const NOW = Date.UTC(2026, 9, 29, 15, 0, 0);
const BASE: HouseState = { haConnected: true, screens: [], alerts: [], checkin: null };

/** A screen as /api/status serves it (backend core/screen_status.py decides the verdict). */
function screen(over: Partial<StatusScreen> & { state: StatusScreen['status']['state'] }): StatusScreen {
  const { state, ...rest } = over;
  const words = { working: 'Working', asleep: 'Asleep', offline: 'Offline', attention: 'Needs attention', setup: 'Setting up' };
  const tones = { working: 'ok', asleep: 'idle', offline: 'alert', attention: 'alert', setup: 'idle' } as const;
  return {
    id: 'office', source: 'tv', kind: 'tv', name: 'Office TV', room_id: 'office', href: '#/screens/tv/office',
    status: { state, word: words[state], tone: tones[state], detail: 'It may be switched off at the wall, or off the network.', seen: null },
    ...rest,
  };
}
const TV = screen({ state: 'offline' });

describe('what needs attention', () => {
  it('is nothing when everything is fine', () => {
    expect(concerns(BASE, NOW)).toEqual([]);
  });

  it('puts Home Assistant being down first, linked to where it is fixed', () => {
    const list = concerns({
      ...BASE,
      haConnected: false,
      screens: [TV],
      alerts: [{ rule_id: 'r', entity_id: 'lock.front', text: 'Front door unlocked', severity: 'warning', seconds: 60 }],
    }, NOW);
    expect(list.map((c) => c.title)).toEqual([
      // An offline screen is broken now (alert); the warning-level alert ranks after it.
      'Home Assistant is not connected', 'Office TV isn’t responding', 'Front door unlocked',
    ]);
    expect(list[0]!.href).toBe('#/settings');
    expect(list[1]!.detail).toBe('It may be switched off at the wall, or off the network.');
    expect(list[1]!.href).toBe('#/screens/tv/office');
  });

  it('lists the names this server answers to as still to finish while there are none', () => {
    const setup = { current_step: 'done' as const, steps: {}, started_at: 'x', updated_at: 'y', finished_at: 'y' };
    const open = concerns({ ...BASE, setup: { ...setup, hosts: [] } }, NOW);
    expect(open.map((c) => [c.key, c.title, c.href])).toEqual([
      ['hosts', 'Finish: names this server answers to', '#/settings/network'],
    ]);
    expect(open[0]!.tone).toBe('idle');
    expect(concerns({ ...BASE, setup: { ...setup, hosts: ['screens.lan'] } }, NOW)).toEqual([]);
    // A server from before says nothing about them: nothing is asked.
    expect(concerns({ ...BASE, setup }, NOW)).toEqual([]);
  });

  it('says who raised an alert: one of its rules, or Home Assistant', () => {
    const list = concerns({
      ...BASE,
      alerts: [
        { rule_id: 'r', entity_id: 'lock.front', text: 'Front door unlocked', severity: 'warning', seconds: 60 },
        { rule_id: 'house:washer_done', entity_id: '', text: 'The washer is done', severity: 'warning', seconds: 5 },
      ],
    }, NOW);
    expect(list.map((c) => c.detail)).toEqual(['Raised by an alert rule.', 'Raised by Home Assistant.']);
  });

  it('asks a fresh install to connect Home Assistant rather than calling it down', () => {
    const list = concerns({ ...BASE, haConnected: false, haConfigured: false }, NOW);
    expect(list.map((c) => [c.title, c.href])).toEqual([['Connect Home Assistant', '#/settings']]);
  });

  it('says nothing of Home Assistant to a house that answered No to it', () => {
    // As /api/status says it after "I don't use it" in the guided setup.
    const list = concerns({ ...BASE, haConnected: false, haConfigured: false, haStandalone: true }, NOW);
    expect(list.filter((c) => c.key === 'ha')).toEqual([]);
  });

  it('calls a screen still being set up a to-do, not a fault, and ranks it last', () => {
    const garage = screen({ id: 'garage', name: 'Garage TV', state: 'setup' });
    const list = concerns({ ...BASE, screens: [garage, TV] }, NOW);
    expect(list.map((c) => [c.title, c.tone])).toEqual([
      ['Office TV isn’t responding', 'alert'], ['Finish setting up Garage TV', 'idle'],
    ]);
  });

  it('never lists a working or sleeping screen, whatever kind it is', () => {
    const browser = screen({ id: 'hall', source: 'panel', kind: 'browser', name: 'Hall screen', state: 'working' });
    const asleep = screen({ id: 'bed', source: 'panel', kind: 'tablet', name: 'Bedside tablet', state: 'asleep' });
    expect(concerns({ ...BASE, screens: [browser, asleep] }, NOW)).toEqual([]);
  });

  it("sums up today's check-in in one row, and ignores yesterday's", () => {
    // No `today` from the server (an older one): the browser's local day of NOW,
    // which is 2026-10-30 east of UTC+9.
    const day = (ms: number) => new Date(ms).toLocaleDateString('en-CA');
    const today = { day: day(NOW), at: 0, problems: ['Bedroom: the morning screen didn\'t show', 'Office: offline', 'Desk: offline'] };
    const [row, ...rest] = concerns({ ...BASE, checkin: today }, NOW);
    expect(rest).toEqual([]);
    expect(row!.title).toBe("This morning's TV check-in found 3 problems");
    expect(row!.detail).toBe("Bedroom: the morning screen didn't show; Office: offline; and 1 more.");
    expect(row!.href).toBe('#/screens/health');
    expect(concerns({ ...BASE, checkin: { ...today, day: day(NOW - 86_400_000) } }, NOW)).toEqual([]);
  });

  describe('opened from a browser a day ahead of the house', () => {
    const zone = process.env.TZ;
    afterEach(() => {
      if (zone === undefined) delete process.env.TZ;
      else process.env.TZ = zone;
    });

    it("goes by the house's today, not the browser's date", () => {
      // NOW is 15:00 UTC on the 29th: 05:00 on the 30th in Kiritimati (UTC+14),
      // still the 29th at a house in the Americas, whose check-in says the 29th.
      process.env.TZ = 'Pacific/Kiritimati';
      expect(new Date(NOW).toLocaleDateString('en-CA'), 'the zone took').toBe('2026-10-30');
      const checkin = { day: '2026-10-29', at: 0, problems: ['Office: offline'] };
      const house = { ...BASE, today: '2026-10-29' };
      expect(concerns({ ...house, checkin }, NOW).map((c) => c.title)).toEqual(["This morning's TV check-in found a problem"]);
      // The browser's date is the house's tomorrow: a check-in named that is not this morning's.
      expect(concerns({ ...house, checkin: { ...checkin, day: '2026-10-30' } }, NOW)).toEqual([]);
    });
  });

  it('names a board using a device that is gone, where on it and which, linked to the board (#357)', () => {
    const list = concerns({
      ...BASE,
      goneDevices: [
        { board_id: 'kitchen', board_name: 'Kitchen', place: 'tile', label: 'Coffee', entity_id: 'switch.old_coffee' },
        { board_id: 'kitchen', board_name: 'Kitchen', place: 'setting', label: 'locks', entity_id: 'lock.side_gate' },
      ],
    }, NOW);
    expect(list.map((c) => [c.title, c.detail, c.href, c.tone])).toEqual([
      ['The “Kitchen” board uses a device that’s gone',
        'The tile “Coffee” uses Old coffee, which is no longer in Home Assistant. Open the board to choose another or remove the tile.',
        '#/design/board/kitchen', 'warn'],
      ['The “Kitchen” board uses a device that’s gone',
        'Doors and locks: Side gate is no longer in Home Assistant. Open the board to choose another.',
        '#/design/board/kitchen', 'warn'],
    ]);
  });

  it('links a gone tile to that tile in Arrange, where Replace with… is open (review, Dec 29)', () => {
    const [row] = concerns({
      ...BASE,
      goneDevices: [{ board_id: 'kitchen', board_name: 'Kitchen', place: 'tile', label: 'Coffee', entity_id: 'switch.old_coffee', tile_key: 'switch:switch.old_coffee' }],
    }, NOW);
    expect(row!.href).toBe('#/design/board/kitchen/arrange/switch%3Aswitch.old_coffee');
    expect(row!.detail).toBe('The tile “Coffee” uses Old coffee, which is no longer in Home Assistant. Open it to replace the device.');
  });

  it('names every window setting a gone device can be in, and any other by its own name (#366)', () => {
    const at = (place: 'setting' | 'widget' | 'tile', label: string) => goneWhere({ board_id: 'b', board_name: 'B', place, label, entity_id: 'sensor.x' });
    expect(at('setting', 'handheld')).toBe('Handheld view');
    expect(at('setting', 'cameras')).toBe('Cameras');
    expect(at('setting', 'todo')).toBe('Shopping list');
    expect(at('setting', 'ambient_light')).toBe('Light sensor, in the board’s settings');
    // A setting without words of its own yet is still named, not "Board settings".
    expect(at('setting', 'sleep_sensor')).toBe('The board’s “sleep sensor” setting');
    expect(at('widget', 'clock')).toBe('The “clock” widget');
    expect(at('setting', '')).toBe('Board settings');
    // Every one has its words in each admin language.
    const de = translatedAdmin('de');
    const ar = translatedAdmin('ar');
    for (const key of GONE_WHERE) {
      expect(at('setting', key), key).not.toMatch(/admin\.home|Board settings/);
      expect(de[`admin.home.goneDevice.where.${key}`], `de ${key}`).toBeTruthy();
      expect(ar[`admin.home.goneDevice.where.${key}`], `ar ${key}`).toBeTruthy();
    }
  });

  it('says what to try when Home Assistant is down (#357)', () => {
    const [row] = concerns({ ...BASE, haConnected: false }, NOW);
    expect(row!.detail).toMatch(/Check that Home Assistant is running, then check its address under Connections/);
  });

  it('puts Diagnose and Restart only beside a screen in trouble, not one being set up (#357)', () => {
    const garage = screen({ id: 'garage', name: 'Garage TV', state: 'setup' });
    const list = concerns({ ...BASE, screens: [TV, garage] }, NOW);
    expect(list.map((c) => c.screen)).toEqual([{ source: 'tv', id: 'office' }, undefined]);
  });

  it('names a screen that needs attention after itself', () => {
    const kitchen = screen({ id: 'k', source: 'panel', kind: 'wall', name: 'Kitchen screen', href: '#/screens/k', state: 'attention' });
    const [row] = concerns({ ...BASE, screens: [kitchen] }, NOW);
    expect([row!.title, row!.href, row!.tone]).toEqual(['Kitchen screen needs attention', '#/screens/k', 'alert']);
  });

  it('opens the guided setup once when the server asks, never over a finished one (#296)', () => {
    const fresh = { current_step: 'welcome', steps: {}, started_at: 'x', updated_at: 'x', finished_at: null } as const;
    expect(opensGuide({ ...fresh, open_on_arrival: true })).toBe(true);
    expect(opensGuide({ ...fresh, open_on_arrival: false })).toBe(false);
    expect(opensGuide(fresh)).toBe(false);
    expect(opensGuide({ ...fresh, open_on_arrival: true, finished_at: 'y' })).toBe(false);
    expect(opensGuide(null)).toBe(false);
  });

  it('mentions the guided setup lightly: one to-do row, never a problem', () => {
    const empty = { steps: {}, started_at: null, updated_at: null, finished_at: null } as const;
    // Never started: an install from before the guide, which says nothing.
    expect(concerns({ ...BASE, setup: { ...empty, current_step: 'welcome' } }, NOW)).toEqual([]);

    const stopped = concerns({ ...BASE, setup: { ...empty, current_step: 'immich', started_at: 'x' } }, NOW);
    expect(stopped.map((c) => [c.tone, c.title, c.href])).toEqual([['idle', 'Finish setting up', '#/settings/guide']]);
    expect(stopped[0]!.detail).toMatch(/stopped at Immich/);

    const skipped = concerns({
      ...BASE,
      setup: {
        ...empty, current_step: 'done', started_at: 'x', finished_at: 'y',
        steps: { mealie: { state: 'skipped', at: 'x' }, frigate: { state: 'skipped', at: 'x' }, ha: { state: 'done', at: 'x' } },
      },
    }, NOW);
    expect(skipped.map((c) => c.title)).toEqual(['2 optional steps skipped during setup']);
    expect(skipped[0]!.detail).toBe('Frigate, Mealie. Set them up whenever you like.');

    const finished = { ...empty, current_step: 'done' as const, started_at: 'x', finished_at: 'y' };
    expect(concerns({ ...BASE, setup: finished }, NOW)).toEqual([]);
  });

  it('says which port the server used when another app held its own (#79)', () => {
    expect(concerns({ ...BASE, ports: [] }, NOW)).toEqual([]);
    const list = concerns({
      ...BASE,
      ports: [{
        listener: 'web', wanted: 8095, port: 8541,
        title: 'Port 8095 was in use, so screens use 8541', detail: 'Another app has port 8095.',
      }],
    }, NOW);
    expect(list.map((c) => [c.tone, c.title, c.href])).toEqual([
      ['warn', 'Port 8095 was in use, so screens use 8541', undefined],
    ]);
  });

  describe('a service that is not working (#156)', () => {
    /** One entry of /api/integrations (backend api/integrations.py `entry`). */
    const service = (over: Partial<Integration>): Integration => ({
      id: 'x', name: 'X', credential: 'api_key', fix: '#/settings', help: '', live: true,
      set_up: true, state: 'ok', since: null, checked_at: null, problem: null, host: '',
      version: '', compat: { status: 'unknown', oldest: null, newest: null },
      failing: 0, total: 0, powers: [], screens: 0, ...over,
    });
    const immich = service({ id: 'immich', name: 'Immich', state: 'problem', problem: { code: 'refused' }, screens: 3 });
    const mealie = service({ id: 'mealie', name: 'Mealie', state: 'problem', problem: { code: 'no_answer' } });
    const ha = service({
      id: 'home_assistant', name: 'Home Assistant', credential: 'token', state: 'problem',
      problem: { code: 'no_answer' }, screens: 2,
    });

    it('is a problem when screens rely on it, a check when none does, linked to Integrations', () => {
      const list = concerns({ ...BASE, integrations: [mealie, immich] }, NOW);
      expect(list.map((c) => [c.tone, c.title, c.detail, c.href])).toEqual([
        ['alert', 'Immich rejected the API key', '3 screens rely on it.', '#/settings/services'],
        ['warn', "Mealie didn't answer", 'No screen relies on it right now.', '#/settings/services'],
      ]);
      // What the heading counts: neither is a to-do.
      expect(list.filter((c) => c.tone !== 'idle')).toHaveLength(2);
    });

    it('leaves out what works, what was not checked yet and what is not set up', () => {
      const quiet = [
        service({ id: 'plex', state: 'ok', screens: 2 }),
        service({ id: 'frigate', state: 'unknown', screens: 1 }),
        service({ id: 'seerr', state: 'off', set_up: false }),
      ];
      expect(concerns({ ...BASE, integrations: quiet }, NOW)).toEqual([]);
    });

    it('does not say Home Assistant is down twice', () => {
      const down = concerns({ ...BASE, haConnected: false, integrations: [ha] }, NOW);
      expect(down.map((c) => c.key)).toEqual(['ha']);
      // Connected as far as the screens know, yet its check failed: that is said once too.
      const failing = concerns({ ...BASE, integrations: [ha] }, NOW);
      expect(failing.map((c) => [c.key, c.title])).toEqual([
        ['integration-home_assistant', "Home Assistant didn't answer"],
      ]);
    });
  });
});

describe("Home Assistant's place left at onboarding's default (#296)", () => {
  const LEFT = { ha_time_zone: 'UTC', default_zone: true, default_location: true, server_time_zone: null };

  it('says so when this browser is elsewhere, with where to change it', () => {
    const list = concerns({ ...BASE, haPlace: LEFT, browserZone: 'America/Los_Angeles' }, NOW);
    const row = list.find((item) => item.key === 'ha-place');
    expect(row?.title).toBe('Home Assistant’s location and time zone look unset');
    expect(row?.detail).toContain('America/Los_Angeles');
    expect(row?.detail).toContain('Settings → System → General');
    expect(row?.tone).toBe('warn');
    expect(row?.href).toBeUndefined();
  });

  it('says so when the server was started elsewhere', () => {
    const list = concerns({ ...BASE, haPlace: { ...LEFT, ha_time_zone: 'Europe/Amsterdam', server_time_zone: 'America/Chicago' }, browserZone: 'Europe/Amsterdam' }, NOW);
    expect(list.some((item) => item.key === 'ha-place')).toBe(true);
  });

  it('keeps quiet for a house really on UTC or in Amsterdam, or one that chose its zone', () => {
    expect(concerns({ ...BASE, haPlace: LEFT, browserZone: 'Etc/UTC' }, NOW)).toEqual([]);
    expect(concerns({ ...BASE, haPlace: { ...LEFT, ha_time_zone: 'Europe/Amsterdam' }, browserZone: 'Europe/Amsterdam' }, NOW)).toEqual([]);
    expect(concerns({ ...BASE, haPlace: { ...LEFT, ha_time_zone: 'America/Denver', default_zone: false }, browserZone: 'America/New_York' }, NOW)).toEqual([]);
    expect(concerns({ ...BASE, haPlace: null, browserZone: 'America/New_York' }, NOW)).toEqual([]);
  });
});

describe("a new house's next list (#332)", () => {
  const DAY = 24 * 3600 * 1000;
  const working = screen({ state: 'working' });
  const setup = { current_step: 'done' as const, steps: {}, started_at: 'x', updated_at: 'x', finished_at: null };

  it('is a house with no screen, a setup under way, or one finished in the last two weeks', () => {
    expect(isNewHouse({ screens: [] }, NOW)).toBe(true);
    expect(isNewHouse({ screens: [working], setup }, NOW)).toBe(true);
    expect(isNewHouse({ screens: [working], setup: { ...setup, finished_at: new Date(NOW - 3 * DAY).toISOString() } }, NOW)).toBe(true);
    expect(isNewHouse({ screens: [working], setup: { ...setup, finished_at: new Date(NOW - 30 * DAY).toISOString() } }, NOW)).toBe(false);
    // An install older than the guide, with screens: not new.
    expect(isNewHouse({ screens: [working], setup: null }, NOW)).toBe(false);
  });

  const todo: Concern = { key: 'setup', tone: 'idle', title: 'Finish setting up', detail: '', href: '#/settings/guide' };

  it('lists only the to-do rows, and is short: what to do next is one suggestion (review, Dec 29)', () => {
    expect(nextSteps([todo]).map((c) => c.key)).toEqual(['setup']);
    const many = [1, 2, 3, 4, 5].map((n) => ({ ...todo, key: `t${n}` }));
    expect(nextSteps(many)).toHaveLength(4);
  });
});

describe('one suggestion at a time (review, Dec 29)', () => {
  const DAY = 24 * 3600 * 1000;
  const feature = (id: string, over: Record<string, unknown> = {}) => ({
    id, tier: 'optional', enabled: false, state: 'unavailable', needs: [], ...over,
  });
  const catalog = (features: ReturnType<typeof feature>[], deps: { id: string; state: string }[] = []) => ({
    migrated: 'fresh', attention: [], features, dependencies: deps,
  }) as unknown as FeatureCatalog;
  const every = ['chores', 'kids', 'calendar', 'photos', 'music', 'cameras', 'tv_app'].map((id) => feature(id));
  const moments = { settings: { doorbell: true }, doorbells: [] } as never;

  it('asks what the home should do only once a screen works, and only what is not working yet', () => {
    const before = suggestionIds({ screenWorks: false, catalog: catalog(every), moments });
    expect(before.some((id) => id.startsWith('goal:'))).toBe(false);
    const after = suggestionIds({ screenWorks: true, catalog: catalog(every), moments });
    expect(after.filter((id) => id.startsWith('goal:'))).toEqual(
      ['goal:calendar', 'goal:door', 'goal:kids', 'goal:photos', 'goal:music', 'goal:cameras', 'goal:tv']);
    const musicWorks = every.map((one) => (one.id === 'music' ? { ...one, enabled: true, state: 'ready' } : one));
    expect(suggestionIds({ screenWorks: true, catalog: catalog(musicWorks), moments })).not.toContain('goal:music');
    // The doorbells still being read: no goal yet, so the first one shown does not change under the reader.
    expect(suggestionIds({ screenWorks: true, catalog: catalog(every), moments: undefined }).some((id) => id.startsWith('goal:'))).toBe(false);
  });

  it('puts what fills the first screen first: the weather, then the calendar, each until it works (#332)', () => {
    const list = (weather: Record<string, unknown>, calendar: Record<string, unknown> = {}) => catalog([
      feature('weather', { tier: 'recommended', ...weather }),
      ...every.map((one) => (one.id === 'calendar' ? { ...one, ...calendar } : one)),
    ]);
    const ids = (one: FeatureCatalog) => suggestionIds({ screenWorks: true, catalog: one, moments, people: 1 });
    expect(ids(list({ enabled: true })).slice(0, 2)).toEqual(['feature:weather', 'goal:calendar']);
    expect(ids(list({ enabled: false })).filter((id) => id === 'feature:weather')).toHaveLength(1);
    const ready = { enabled: true, state: 'ready' };
    expect(ids(list(ready))[0]).toBe('goal:calendar');
    expect(ids(list(ready, ready))).not.toContain('goal:calendar');
    expect(suggestionIds({ screenWorks: true, catalog: list({ enabled: true }), moments, declined: new Set(['weather']) }))
      .not.toContain('feature:weather');
  });

  it('then the household with nobody in it, then the recommended features still off, not the declined', () => {
    const list = catalog([feature('weather', { tier: 'recommended' }), feature('alarms', { tier: 'recommended' })]);
    expect(suggestionIds({ screenWorks: false, catalog: list, people: 1, declined: new Set(['alarms']) }))
      .toEqual(['people', 'feature:weather']);
  });

  it('shows the first not put away; Not now puts one away for a week, Stop suggesting ends them', () => {
    _resetSuggestions();
    const ids = ['goal:door', 'goal:kids'];
    expect(firstSuggestion(ids, NOW)).toBe('goal:door');
    notNow('goal:door', NOW);
    expect(firstSuggestion(ids, NOW)).toBe('goal:kids');
    expect(firstSuggestion(ids, NOW + 8 * DAY)).toBe('goal:door');
    stopSuggesting();
    expect(firstSuggestion(ids, NOW)).toBeNull();
    _resetSuggestions();
  });

  it('never lists a recommended feature among the problems', () => {
    expect(concerns({ ...BASE }, NOW).some((item) => item.key === 'recommended')).toBe(false);
  });
});

describe('features that are on and stopped, in the admin\'s language (#332)', () => {
  const stopped = (over: Record<string, unknown> = {}) => ({
    feature: 'camera_popups', features: ['camera_popups', 'music'], dependency: 'mqtt_broker',
    text: "Camera popups and Music on screens can't work right now",
    detail: "MQTT broker isn't answering. Check that it's running. Homeframe checks again by itself.",
    fix: "Check that it's running. Homeframe checks again by itself.", help: '',
    said: { message: '', fix: '' }, ...over,
  });
  const row = (item: ReturnType<typeof stopped>) => concerns({ ...BASE, features: [item] as never }, NOW)[0]!;
  afterEach(async () => { await setLocale('en-US'); });

  it('reads in English exactly what the server sends', () => {
    const item = stopped();
    expect([row(item).title, row(item).detail]).toEqual([item.text, item.detail]);
  });

  for (const tag of ['de', 'ar'] as const) {
    it(`names the features and says the fallbacks in ${tag}, keeping the check's own words`, async () => {
      const words = translatedAdmin(tag);
      registerCatalog(tag, words);
      await setLocale(tag);
      const line = row(stopped());
      expect(line.title).toContain(words['admin.featureName.camera_popups']!);
      expect(line.title).toContain(words['admin.featureName.music']!);
      expect(line.title).not.toMatch(/can't work/);
      expect(line.detail).toContain(words['admin.home.feature.checkRunning']!);
      expect(line.detail).not.toMatch(/answering|Check that/);
      const own = row(stopped({ said: { message: 'The broker refused the sign-in.', fix: '' } }));
      expect(own.detail.startsWith('The broker refused the sign-in. ')).toBe(true);
      // An older server, or a feature no catalog names: the server's English.
      expect(row(stopped({ said: undefined })).title).toBe("Camera popups and Music on screens can't work right now");
      expect(row(stopped({ features: ['from_the_future'], feature: 'from_the_future', text: 'Newer thing can\'t work right now' })).title)
        .toBe('Newer thing can\'t work right now');
      const board = row(stopped({ dependency: null, features: ['music'], feature: 'music' }));
      expect(board.detail).toBe(words['admin.home.feature.open']);
    });
  }
});
