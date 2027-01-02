/**
 * Home: what needs attention across the house, and nothing else.
 *
 * The errand that brings somebody to the admin is usually "something is
 * wrong": a screen gone quiet, Home Assistant down, an alert the house is
 * raising. Each of those used to be found on its own page; here they are one
 * list, worst first, each linking to where it is fixed. Screens are judged by
 * the server (core/screen_status.py) and read from the house status the whole
 * admin shares, so Home, the band and the Screens badge always agree.
 */

import { useEffect, useState } from 'react';

import { api, type GoneDevice, type Integration, type IntegrationsView, type LiveAlert, type ScreenHealth, type SetupProgress, type StatusScreen } from '../api';
import type { AttentionItem, FeatureCatalog } from '../api/features';
import type { MomentsOverview } from '../api/moments';
import { GOALS, GoalCard, goalsFor, goalWorking, useMoments } from './goals/Goals';
import { firstSuggestion, notNow, stopSuggesting, suggestionsStopped } from '../lib/suggestions';
import type { HaPlace, MovedPort } from '../api/system';
import { useFeatures } from './features/useFeatures';
import { HOME_READS, useReadTogether } from '../api/bundles';
import { attentionLine, featureName, featureSummary } from './features/names';
import { setupStep, skippedSteps } from '../lib/setupSteps';
import { needsAttention, oneNeedingAttention, statusLine, useHouseStatus, useHouseStatusError, useRefreshHouseStatus } from '../lib/houseStatus';
import { problemSentence } from '../lib/integrations';
import { tvHub, type TvCheckin } from '../tvhub';
import { HouseholdInbox } from './HouseholdInbox';
import { Button, Chip, EmptyState, Status, StatusWord } from './ui/ad';
import { Section } from './Shell';
import { IntegrationsBanner } from './IntegrationsBanner';
import { ScreenFix } from './health/HealthCard';
import { nameFromId } from './EntityPicker';
import { browserZone } from '../lib/thisBrowser';
import { t } from '../../src/core/i18n.js';

type Tone = 'alert' | 'warn' | 'idle';

export interface Concern {
  key: string;
  tone: Tone;
  title: string;
  detail: string;
  /** Where it is fixed: none when that is outside the admin (Home Assistant's own settings). */
  href?: string;
  /** A screen that is offline or not showing its board: Diagnose and Restart go beside it (#357). */
  screen?: { source: StatusScreen['source']; id: string };
}

export interface HouseState {
  haConnected: boolean | null;
  /** False on a fresh install: there is no Home Assistant to be down yet. */
  haConfigured?: boolean;
  /** The house said No to Home Assistant: not having one is its choice, not a problem. */
  haStandalone?: boolean;
  /** Every screen and its verdict, from /api/status. */
  screens: StatusScreen[];
  /** Published boards naming a device Home Assistant no longer has, from /api/status (#357). */
  goneDevices?: GoneDevice[];
  alerts: LiveAlert[];
  checkin: TvCheckin | null;
  /** The house's date from the server (its zone), which a check-in's `day` is named in. */
  today?: string;
  /** The guided setup's progress, for a light "finish setting up" row. */
  setup?: SetupProgress | null;
  /** The reads that failed: "nothing needs attention" is only true of what was read. */
  unread?: string[];
  /** Features that are on and have stopped (/api/features `attention`). */
  features?: AttentionItem[];
  /** Ports another app held, so the server used others (/api/server/ports). */
  ports?: MovedPort[];
  /** Every connected service and its state (/api/integrations): the broken ones are rows. */
  integrations?: Integration[];
  /** Home Assistant's time zone and place (/api/server/ha-place). */
  haPlace?: HaPlace | null;
  /** This browser's time zone (`America/Chicago`). */
  browserZone?: string;
}

/** UTC by any of its names, so UTC and Etc/UTC are one zone. */
function sameZone(a: string, b: string): boolean {
  const plain = (zone: string) => (['UTC', 'Etc/UTC', 'Etc/GMT', 'GMT', 'Etc/Universal', 'Universal', 'Zulu'].includes(zone) ? 'UTC' : zone);
  return plain(a) === plain(b);
}

/**
 * Home Assistant's time zone left at onboarding's default (UTC, or
 * Amsterdam's with the house pinned there) while this server or this browser
 * says the house is elsewhere: clocks, night hours and the weather follow
 * Home Assistant. A house really on UTC or in Amsterdam says nothing (#296).
 */
export function placeLooksUnset(place: HaPlace | null | undefined, browserZone?: string): boolean {
  const zone = place?.ha_time_zone;
  if (!place || !zone || !place.default_zone) return false;
  const elsewhere = [place.server_time_zone, browserZone].filter((other): other is string => Boolean(other));
  return elsewhere.some((other) => !sameZone(other, zone));
}

const RANK: Record<Tone, number> = { alert: 0, warn: 1, idle: 2 };

/** Every window setting that names devices (pages/window.js and its parts), in words. */
export const GONE_WHERE = [
  'speakers', 'locks', 'climate', 'people', 'calendars', 'weather', 'morning', 'night', 'car', 'scenes', 'rooms',
  'cameras', 'media', 'handheld', 'lines', 'phone', 'todo', 'ambient_light',
];

/** Where on the board: a window setting by its words; one without words yet, or
 *  another widget, by its own name (#366), never just "Board settings". */
export function goneWhere(gone: GoneDevice): string {
  if (gone.place === 'setting' && GONE_WHERE.includes(gone.label)) return t(`admin.home.goneDevice.where.${gone.label}`);
  const name = gone.label.replace(/[_-]+/g, ' ').trim();
  if (!name) return t('admin.home.goneDevice.where.other');
  return gone.place === 'widget'
    ? t('admin.home.goneDevice.where.widget', { name })
    : t('admin.home.goneDevice.where.setting', { name });
}

/** Everything worth somebody's attention, worst first. Pure, so it is tested on its own. */
/**
 * Whether Home opens the guided setup instead (#296): the server asks once, for
 * the first account made by signing in through Home Assistant, which never saw
 * the first-run form that leads into the guide. Never over a finished guide.
 */
export function opensGuide(setup: SetupProgress | null | undefined): boolean {
  return Boolean(setup?.open_on_arrival && !setup.finished_at);
}

export function concerns(state: HouseState, now = Date.now()): Concern[] {
  const list: Concern[] = [];
  if (state.haStandalone && state.haConfigured === false) {
    // "I don't use it" to Home Assistant: its absence is the house's choice.
  } else if (state.haConfigured === false) {
    list.push({
      key: 'ha', tone: 'alert', title: t('admin.home.ha.connect.title'),
      detail: t('admin.home.ha.connect.detail'), href: '#/settings',
    });
  } else if (state.haConnected === false) {
    list.push({
      key: 'ha', tone: 'alert', title: t('admin.home.ha.down.title'),
      // What to try, not only the news (#357): Connections has its address.
      detail: t('admin.home.ha.down.detail'), href: '#/settings',
    });
  }
  for (const alert of state.alerts) {
    list.push({
      key: `alert-${alert.rule_id}-${alert.entity_id}`,
      tone: alert.severity === 'critical' ? 'alert' : alert.severity === 'warning' ? 'warn' : 'idle',
      title: alert.text,
      // `house:<key>`: raised from Home Assistant (the integration's alert
      // service or a house_alert event), not by one of Homeframe's rules.
      detail: alert.rule_id.startsWith('house:') ? t('admin.home.alert.fromHa') : t('admin.home.alert.fromRule'),
      href: '#/automations',
    });
  }
  for (const screen of state.screens) {
    const { state: verdict } = screen.status;
    if (verdict === 'working' || verdict === 'asleep') continue;
    list.push({
      key: `${screen.source}-${screen.id}`,
      tone: verdict === 'setup' ? 'idle' : screen.status.tone === 'warn' ? 'warn' : 'alert',
      title: verdict === 'setup'
        ? t('admin.home.screen.setup', { name: screen.name })
        : t(verdict === 'offline' ? 'admin.home.screen.offline' : 'admin.home.screen.attention', { name: screen.name }),
      detail: statusLine(screen, now),
      href: screen.href,
      ...(verdict === 'setup' ? {} : { screen: { source: screen.source, id: screen.id } }),
    });
  }
  // A published board naming a device Home Assistant no longer has (#357):
  // which board, where on it and which device, linked to the board to change it.
  for (const gone of state.goneDevices ?? []) {
    const device = nameFromId(gone.entity_id);
    list.push({
      key: `gone-${gone.board_id}-${gone.place}-${gone.label}-${gone.entity_id}`, tone: 'warn',
      title: t('admin.home.goneDevice.title', { board: gone.board_name }),
      detail: gone.place === 'tile' && gone.label
        ? t(gone.tile_key ? 'admin.home.goneDevice.tileReplace' : 'admin.home.goneDevice.tile', { tile: gone.label, device })
        : t('admin.home.goneDevice.setting', { where: goneWhere(gone), device }),
      // A tile: its row in Arrange mode, "Replace with…" open (one press here, one there).
      href: gone.place === 'tile' && gone.tile_key
        ? `#/design/board/${encodeURIComponent(gone.board_id)}/arrange/${encodeURIComponent(gone.tile_key)}`
        : `#/design/board/${encodeURIComponent(gone.board_id)}`,
    });
  }
  // Features that are on and stopped, one row per broken thing they need
  // (§16.2): what it stops, what is wrong, what to do. Screens are not here:
  // their own rows above say which screen and since when.
  for (const item of state.features ?? []) {
    const { title, detail } = attentionLine(item);
    list.push({
      key: `feature-${item.feature}-${item.dependency ?? ''}`, tone: 'alert',
      title, detail: detail || t('admin.home.feature.open'),
      href: `#/features/${item.feature}`,
    });
  }
  // A service that is set up and not working (#156): the same read as the
  // banner and Settings → Integrations, so the count above the banner agrees
  // with it. A problem when a screen relies on it, a "check" when none does.
  // Home Assistant has its own row above when it is the one that is down.
  const haListed = list.some((item) => item.key === 'ha');
  for (const item of state.integrations ?? []) {
    if (item.state !== 'problem' || (haListed && item.id === 'home_assistant')) continue;
    list.push({
      key: `integration-${item.id}`, tone: item.screens > 0 ? 'alert' : 'warn',
      title: problemSentence(item),
      detail: item.screens > 0
        ? t('admin.home.integration.screens', { count: item.screens })
        : t('admin.home.integration.noScreens'),
      href: '#/settings/services',
    });
  }
  // A port another app held at start (Music Assistant has 8095): the server
  // used another, and says which. Fixed in Home Assistant, so no link.
  for (const moved of state.ports ?? []) {
    list.push({ key: `port-${moved.listener}`, tone: 'warn', title: moved.title, detail: moved.detail });
  }
  if (placeLooksUnset(state.haPlace, state.browserZone)) {
    list.push({
      key: 'ha-place', tone: 'warn', title: t('admin.home.haPlace.title'),
      detail: t(state.haPlace?.default_location ? 'admin.home.haPlace.detailLocation' : 'admin.home.haPlace.detail', {
        zone: state.haPlace?.ha_time_zone ?? '',
        here: state.browserZone ?? state.haPlace?.server_time_zone ?? '',
      }),
    });
  }
  // The morning check-in, as one row: much of it repeats the live rows above
  // ("offline"), and the rest ("the morning screen didn't show") is the
  // history TV health shows in full. Only today's; yesterday's is history.
  // The house's today, not this browser's: opened from another zone, the
  // browser's date hid this morning's check-in or showed yesterday's. An
  // older server that does not say falls back to the browser's date.
  const today = state.today ?? new Date(now).toLocaleDateString('en-CA');
  const problems = state.checkin && state.checkin.day === today ? state.checkin.problems : [];
  if (problems.length) {
    const shown = problems.slice(0, 2).join('; ');
    list.push({
      key: 'checkin', tone: 'warn',
      title: t('admin.home.checkin.title', { count: problems.length }),
      detail: problems.length > 2 ? t('admin.home.checkin.more', { shown, count: problems.length - 2 }) : `${shown}.`,
      href: '#/screens/health',
    });
  }
  // The names this server answers to, still empty (core/hosts.py): a to-do,
  // never a problem. Only a server that says so is asked about.
  if (Array.isArray(state.setup?.hosts) && state.setup.hosts.length === 0) {
    list.push({
      key: 'hosts', tone: 'idle', title: t('admin.home.hosts.title'),
      detail: t('admin.home.hosts.detail'), href: '#/settings/network',
    });
  }
  // The guided setup, lightly: one to-do row at most, never a problem. A guide
  // never started is an install that predates it, and says nothing.
  const setup = state.setup;
  if (setup?.started_at && !setup.finished_at) {
    list.push({
      key: 'setup', tone: 'idle', title: t('admin.home.setup.title'),
      detail: t('admin.home.setup.stopped', { step: setupStep(setup.current_step).label }),
      href: '#/settings/guide',
    });
  } else if (setup?.finished_at) {
    const skipped = skippedSteps(setup);
    if (skipped.length) {
      list.push({
        key: 'setup', tone: 'idle',
        title: t('admin.home.setup.skipped', { count: skipped.length }),
        detail: t('admin.home.setup.skippedDetail', { steps: skipped.map((step) => step.label).join(', '), count: skipped.length }),
        href: '#/settings/guide',
      });
    }
  }
  return list.sort((a, b) => RANK[a.tone] - RANK[b.tone]);
}

/** How long after the guided setup a house still counts as new. */
const NEW_FOR_MS = 14 * 24 * 3600 * 1000;

/**
 * A house in its first days (#332): no screen yet, the guided setup under
 * way, or finished within two weeks. Its Home leads with what to do next
 * rather than telling a newcomer three times that all is well.
 */
export function isNewHouse(state: Pick<HouseState, 'screens' | 'setup'>, now = Date.now()): boolean {
  if (state.screens.length === 0) return true;
  const setup = state.setup;
  if (setup?.started_at && !setup.finished_at) return true;
  const finished = setup?.finished_at ? Date.parse(setup.finished_at) : NaN;
  return Number.isFinite(finished) && now - finished < NEW_FOR_MS;
}

/** The longest "next" list: a short one is read, a long one is a chore. */
const NEXT_MAX = 4;

/**
 * A new house's next steps: its to-do rows (setup to finish, a screen to set
 * up). Short: four at most. What most homes do next is not here: it is Home's
 * one suggestion (`suggestionIds`), one at a time.
 */
export function nextSteps(todo: Concern[]): Concern[] {
  return todo.slice(0, NEXT_MAX);
}

/** What Home's one suggestion may be, in the order they are offered. */
export interface SuggestionFacts {
  /** Whether a screen works yet: the goals are asked only after the first one does. */
  screenWorks: boolean;
  catalog: FeatureCatalog | null;
  /** The doorbells, for the door's goal; undefined while being read. */
  moments?: MomentsOverview | null;
  /** How many people the household has, when it was read. */
  people?: number;
  /** Features of what "What do you have?" was answered without: not suggested. */
  declined?: Set<string>;
}

/**
 * Every suggestion Home could make now, best first. Once a screen works: the
 * weather and the calendar, which make that first screen worth looking at
 * (#332: a new house was asked about the kids' screen over an empty board),
 * then the other outcomes not working yet. Then the household with nobody in it, then the
 * recommended features still off. Home shows the first not put away
 * (lib/suggestions.ts), and never more than one.
 */
export function suggestionIds(facts: SuggestionFacts): string[] {
  const ids: string[] = [];
  const weather = facts.catalog?.features.find((feature) => feature.id === 'weather');
  if (facts.screenWorks && weather && (!weather.enabled || weather.state === 'unavailable') && !facts.declined?.has('weather')) {
    ids.push('feature:weather');
  }
  if (facts.screenWorks && facts.catalog && facts.moments !== undefined) {
    const goals = goalsFor(facts.catalog);
    for (const goal of [...goals.filter((one) => one.id === 'calendar'), ...goals.filter((one) => one.id !== 'calendar')]) {
      if (!goalWorking(goal, { catalog: facts.catalog, moments: facts.moments })) ids.push(`goal:${goal.id}`);
    }
  }
  if (facts.people !== undefined && facts.people <= 1) ids.push('people');
  for (const feature of facts.catalog?.features ?? []) {
    const id = `feature:${feature.id}`;
    if (feature.tier === 'recommended' && !feature.enabled && !facts.declined?.has(feature.id) && !ids.includes(id)) ids.push(id);
  }
  return ids;
}

/** The one suggestion, with Not now, Stop suggesting and See everything. */
function HomeSuggestion({ id, catalog, moments, onMoments, onPut }: {
  id: string;
  catalog: FeatureCatalog | null;
  moments: MomentsOverview | null | undefined;
  onMoments: () => void;
  /** Put away: `stop` for every suggestion. */
  onPut: (stop: boolean) => void;
}) {
  const goal = id.startsWith('goal:') ? GOALS.find((entry) => `goal:${entry.id}` === id) : undefined;
  const feature = id.startsWith('feature:') ? catalog?.features.find((entry) => `feature:${entry.id}` === id) : undefined;
  const actions = (
    <div className="flex flex-wrap items-center gap-xs" data-suggestion-actions="">
      <Button size="sm" variant="quiet" onClick={() => { notNow(id); onPut(false); }}>{t('admin.home.suggestion.notNow')}</Button>
      <Button size="sm" variant="quiet" onClick={() => { stopSuggesting(); onPut(true); }}>{t('admin.home.suggestion.stop')}</Button>
      <a className="hda-btn hda-btn--sm hda-btn--quiet" href={goal ? '#/features/goals' : '#/features'}>{t('admin.goals.seeEverything')}</a>
    </div>
  );
  if (goal) {
    return (
      <Section title={t('admin.goals.ask')} id="home-suggestion">
        <ul className="m-0 grid list-none p-0" data-suggestion={id}>
          <GoalCard goal={goal} moments={moments} onMoments={onMoments} />
        </ul>
        {actions}
      </Section>
    );
  }
  const row = id === 'people'
    ? { title: t('admin.home.next.people.title'), detail: t('admin.home.next.people.detail'), href: '#/people' }
    : feature
      ? { title: t(feature.enabled ? 'admin.home.recommended.setUp' : 'admin.home.recommended.one', { name: featureName(feature) }), detail: featureSummary(feature), href: `#/features/${feature.id}` }
      : null;
  if (!row) return null;
  return (
    <Section title={t('admin.home.suggestion.heading')} id="home-suggestion">
      <div className="grid gap-sm" data-suggestion={id}>
        <a href={row.href} className="flex min-h-12 items-start gap-3 py-xs text-ink no-underline hover:text-accent-text">
          <span className="min-w-0">
            <span className="block font-semibold">{row.title}</span>
            <span className="block text-sm text-ink-2">{row.detail}</span>
          </span>
        </a>
        {actions}
      </div>
    </Section>
  );
}

export function Home() {
  // Its reads and its cards' in one request (api/bundles.ts).
  useReadTogether(HOME_READS);
  const house = useHouseStatus();
  const houseError = useHouseStatusError();
  const features = useFeatures();
  const [state, setState] = useState<Omit<HouseState, 'screens' | 'haConnected' | 'haConfigured' | 'haStandalone'> | null>(null);
  // One read for the list's rows and the banner, so the two cannot disagree.
  const [services, setServices] = useState<IntegrationsView | null>(null);
  // Features of what "What do you have?" was answered without: not nagged about.
  const [declined, setDeclined] = useState<Set<string>>(new Set());
  // For a new house's "next" list: whether anybody but the first account lives here.
  const [people, setPeople] = useState<number | undefined>(undefined);
  const refreshHouse = useRefreshHouseStatus();
  // The doorbells, for the door's goal: read only once a screen works and suggestions are wanted.
  const [moments, readMoments] = useMoments();
  // "Not now" or "Stop suggesting" this visit: no other suggestion takes its place until Home is opened again.
  const [putAway, setPutAway] = useState(() => suggestionsStopped());
  const [stopped, setStopped] = useState(false);
  // Device health's read of the screens that want somebody, for their
  // Diagnose and Restart (#357): read only while one does, again when they change.
  const [health, setHealth] = useState<ScreenHealth[]>([]);
  const [healthRead, setHealthRead] = useState(0);
  const wanting = (house?.screens ?? []).filter(needsAttention).map((screen) => `${screen.source}:${screen.id}`).join(' ');
  useEffect(() => {
    if (!wanting) {
      setHealth([]);
      return undefined;
    }
    let live = true;
    Promise.resolve().then(api.deviceHealth)
      .then((fleet) => { if (live) setHealth(fleet?.screens ?? []); })
      .catch(() => { if (live) setHealth([]); });
    return () => { live = false; };
  }, [wanting, healthRead]);
  useEffect(() => {
    Promise.resolve().then(api.getHave).then((list) => {
      if (!list?.saved) return;
      setDeclined(new Set(list.items.filter((item) => !item.chosen).flatMap((item) => item.features)));
    }).catch(() => undefined);
  }, []);

  useEffect(() => {
    let live = true;
    const load = async () => {
      // Each read stands alone: one service down must not blank the others.
      const [alerts, tvHealth, setup, ports, integrations, place, household] = await Promise.allSettled([
        api.liveAlerts(), tvHub.health(),
        // Light, so a failed read is simply no row rather than an "unread".
        Promise.resolve().then(api.getSetupProgress),
        Promise.resolve().then(api.serverPorts),
        // A failed read is no banner and no rows: the others still say what they know.
        Promise.resolve().then(() => api.integrations()),
        Promise.resolve().then(() => api.haPlace()),
        Promise.resolve().then(() => api.listPeople()),
      ]);
      if (!live) return;
      // The first account made by signing in through Home Assistant never saw the
      // first-run form that leads into the guide: the server asks for it once (#296).
      if (setup.status === 'fulfilled' && opensGuide(setup.value)) {
        window.location.hash = '#/settings/guide';
        return;
      }
      setServices(integrations.status === 'fulfilled' ? integrations.value ?? null : null);
      setPeople(household.status === 'fulfilled' && household.value ? household.value.people.length : undefined);
      setState({
        alerts: alerts.status === 'fulfilled' ? alerts.value.alerts : [],
        checkin: tvHealth.status === 'fulfilled' ? tvHealth.value.checkin : null,
        today: tvHealth.status === 'fulfilled' ? tvHealth.value.today : undefined,
        setup: setup.status === 'fulfilled' ? setup.value : null,
        ports: ports.status === 'fulfilled' ? ports.value?.moved ?? [] : [],
        haPlace: place.status === 'fulfilled' ? place.value ?? null : null,
        browserZone: browserZone(),
        unread: [[alerts, t('admin.home.unread.alerts')], [tvHealth, t('admin.home.unread.checkin')]]
          .filter(([result]) => (result as PromiseSettledResult<unknown>).status === 'rejected')
          .map(([, name]) => name as string),
      });
    };
    load();
    const timer = window.setInterval(load, 30_000);
    return () => { live = false; window.clearInterval(timer); };
  }, []);

  if (house === undefined && houseError) {
    return <Status status={{ tone: 'error', message: t('admin.home.readError', { error: houseError }) }} />;
  }
  if (state === null || house === undefined) return <p className="hda-empty" data-nothing-to-do="">{t('admin.home.looking')}</p>;

  const list = concerns({
    ...state,
    integrations: services?.integrations ?? [],
    features: features?.attention ?? [],
    screens: house.screens,
    goneDevices: house.gone_devices ?? [],
    haConnected: house.ha.connected,
    haConfigured: house.ha.configured,
    haStandalone: Boolean(house.ha.standalone),
  });
  const problems = list.filter((item) => item.tone !== 'idle').length;
  const { counts } = house;
  const screensWords = counts.setup
    ? t('admin.home.screensWorkingSetup', { working: counts.working, total: counts.total, setup: counts.setup })
    : t('admin.home.screensWorking', { working: counts.working, total: counts.total });
  const noScreens = house.screens.length === 0;
  // A new house with nothing wrong (#332): what to do next, instead of
  // "Everything's working", "Home Assistant connected" and "Nothing needs
  // attention" all at once. The band still says how Home Assistant is.
  const next = problems === 0 && isNewHouse({ screens: house.screens, setup: state.setup })
    ? nextSteps(list)
    : [];
  // One suggestion at a time, below the list: never in it, never two.
  const suggestion = putAway ? null : firstSuggestion(suggestionIds({
    screenWorks: counts.working > 0, catalog: features, moments, people, declined,
  }));
  const nextMode = next.length > 0 && !state.unread?.length;
  const shown = nextMode ? next : list;

  return (
    <>
      {nextMode ? null : (
        <div className="hda-home-status">
          <p className="hda-home-status__head">
            {problems === 0 ? t('admin.home.allWorking') : t('admin.home.problems', { count: problems })}
          </p>
          <p className="hda-home-status__facts">
            {counts.total > 0 ? (
              <StatusWord tone={counts.attention ? 'warn' : 'ok'}>
                {counts.attention ? (
                  // The one screen that wants somebody, when there is one; else the list (#357).
                  // In a span, so the link stays inline text, not a block-sized target.
                  <span><a href={oneNeedingAttention(house.screens)?.href ?? '#/screens'}>{screensWords}</a></span>
                ) : screensWords}
              </StatusWord>
            ) : null}
            {house.ha.configured ? (
              <StatusWord tone={house.ha.connected ? 'ok' : 'alert'}>
                {t(house.ha.connected ? 'admin.home.haConnected' : 'admin.home.haNotConnected')}
              </StatusWord>
            ) : null}
          </p>
        </div>
      )}
      <IntegrationsBanner view={services} />
      {noScreens ? (
        <EmptyState
          title={t('admin.home.firstScreen.title')}
          action={<a className="hda-btn hda-btn--primary" href="#/screens/add">{t('admin.home.firstScreen.action')}</a>}
        >
          {t('admin.home.firstScreen.body')}
        </EmptyState>
      ) : null}
      <Section title={t(nextMode ? 'admin.home.next.heading' : 'admin.home.needsAttention')}>
        {state.unread?.length ? (
          <Status status={{ tone: 'error', message: t('admin.home.unread', { what: state.unread.join(', ') }) }} />
        ) : null}
        {shown.length === 0 && !state.unread?.length ? (
          <p className="hda-empty" data-nothing-to-do="">{t('admin.home.nothing')}</p>
        ) : (
          <ul className="m-0 flex list-none flex-col p-0" data-next-steps={nextMode ? '' : undefined}>
            {shown.map((item) => {
              const fixable = item.screen
                ? health.find((screen) => screen.source === item.screen!.source && screen.id === item.screen!.id)
                : undefined;
              const body = (
                <>
                  {nextMode ? null : (
                    <Chip tone={item.tone} className="mt-0.5 w-22 shrink-0 justify-center">
                      {t(`admin.home.tone.${item.tone}`)}
                    </Chip>
                  )}
                  <span className="min-w-0">
                    <span className="block font-semibold">{item.title}</span>
                    <span className="block text-sm text-ink-2">{item.detail}</span>
                  </span>
                </>
              );
              return (
                <li key={item.key} className="border-b border-rule last:border-b-0">
                  {item.href ? (
                    <a
                      href={item.href}
                      className="flex min-h-12 items-start gap-3 py-3 text-ink no-underline hover:text-accent-text"
                    >
                      {body}
                    </a>
                  ) : (
                    <div className="flex min-h-12 items-start gap-3 py-3 text-ink">{body}</div>
                  )}
                  {fixable ? (
                    <div className="pb-3 ps-25">
                      <ScreenFix screen={fixable} onChanged={() => { refreshHouse(); setHealthRead((n) => n + 1); }} />
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </Section>
      {suggestion ? (
        <HomeSuggestion
          id={suggestion}
          catalog={features}
          moments={moments}
          onMoments={readMoments}
          onPut={(stop) => { setPutAway(true); setStopped(stop); }}
        />
      ) : null}
      {stopped ? <p className="hda-empty m-0" data-suggestions-stopped="">{t('admin.home.suggestion.stopped')}</p> : null}
      <HouseholdInbox />
    </>
  );
}
