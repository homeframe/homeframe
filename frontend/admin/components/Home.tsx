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

import { api, type Integration, type IntegrationsView, type LiveAlert, type SetupProgress, type StatusScreen } from '../api';
import type { AttentionItem, FeatureInfo } from '../api/features';
import type { HaPlace, MovedPort } from '../api/system';
import { useFeatures } from './features/useFeatures';
import { setupStep, skippedSteps } from '../lib/setupSteps';
import { statusLine, useHouseStatus, useHouseStatusError } from '../lib/houseStatus';
import { problemSentence } from '../lib/integrations';
import { tvHub, type TvCheckin } from '../tvhub';
import { HouseholdInbox } from './HouseholdInbox';
import { Chip, EmptyState, Status, StatusWord } from './ui/ad';
import { Section } from './Shell';
import { IntegrationsBanner } from './IntegrationsBanner';
import { t } from '../../src/core/i18n.js';

type Tone = 'alert' | 'warn' | 'idle';

export interface Concern {
  key: string;
  tone: Tone;
  title: string;
  detail: string;
  /** Where it is fixed: none when that is outside the admin (Home Assistant's own settings). */
  href?: string;
}

export interface HouseState {
  haConnected: boolean | null;
  /** False on a fresh install: there is no Home Assistant to be down yet. */
  haConfigured?: boolean;
  /** Every screen and its verdict, from /api/status. */
  screens: StatusScreen[];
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
  /** Recommended features not turned on yet, for "Finish setting up". */
  recommended?: FeatureInfo[];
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
  if (state.haConfigured === false) {
    list.push({
      key: 'ha', tone: 'alert', title: 'Connect Home Assistant',
      detail: 'Nothing can show or control the house until it is connected.', href: '#/settings',
    });
  } else if (state.haConnected === false) {
    list.push({
      key: 'ha', tone: 'alert', title: 'Home Assistant is not connected',
      detail: 'Screens show their last known state until it is back.', href: '#/settings',
    });
  }
  for (const alert of state.alerts) {
    list.push({
      key: `alert-${alert.rule_id}-${alert.entity_id}`,
      tone: alert.severity === 'critical' ? 'alert' : alert.severity === 'warning' ? 'warn' : 'idle',
      title: alert.text,
      // `house:<key>`: raised from Home Assistant (the integration's alert
      // service or a house_alert event), not by one of Homeframe's rules.
      detail: alert.rule_id.startsWith('house:') ? 'Raised by Home Assistant.' : 'Raised by an alert rule.',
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
        ? `Finish setting up ${screen.name}`
        : verdict === 'offline' ? `${screen.name} isn’t responding` : `${screen.name} needs attention`,
      detail: statusLine(screen, now),
      href: screen.href,
    });
  }
  // Features that are on and stopped, one row per broken thing they need
  // (§16.2): what it stops, what is wrong, what to do. Screens are not here:
  // their own rows above say which screen and since when.
  for (const item of state.features ?? []) {
    list.push({
      key: `feature-${item.feature}-${item.dependency ?? ''}`, tone: 'alert',
      title: item.text, detail: item.detail || item.fix || 'Open it to see what to do.',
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
      title: `This morning's TV check-in found ${problems.length === 1 ? 'a problem' : `${problems.length} problems`}`,
      detail: problems.length > 2 ? `${shown}; and ${problems.length - 2} more.` : `${shown}.`,
      href: '#/screens/health',
    });
  }
  // The guided setup, lightly: one to-do row at most, never a problem. A guide
  // never started is an install that predates it, and says nothing.
  const setup = state.setup;
  if (setup?.started_at && !setup.finished_at) {
    list.push({
      key: 'setup', tone: 'idle', title: 'Finish setting up',
      detail: `The guided setup stopped at ${setupStep(setup.current_step).label}. It picks up where you left off.`,
      href: '#/settings/guide',
    });
  } else if (setup?.finished_at) {
    const skipped = skippedSteps(setup);
    if (skipped.length) {
      list.push({
        key: 'setup', tone: 'idle',
        title: `${skipped.length === 1 ? 'One optional step' : `${skipped.length} optional steps`} skipped during setup`,
        detail: `${skipped.map((step) => step.label).join(', ')}. Set ${skipped.length === 1 ? 'it' : 'them'} up whenever you like.`,
        href: '#/settings/guide',
      });
    }
  }
  const offered = state.recommended ?? [];
  if (offered.length) {
    const names = offered.slice(0, 3).map((feature) => feature.name).join(', ');
    list.push({
      key: 'recommended', tone: 'idle',
      title: offered.length === 1 ? `Turn on ${offered[0]!.name}` : `${offered.length} recommended features are off`,
      detail: offered.length === 1 ? offered[0]!.summary : `${names}${offered.length > 3 ? ', and more' : ''}. Turn on what you want.`,
      href: '#/features',
    });
  }
  return list.sort((a, b) => RANK[a.tone] - RANK[b.tone]);
}

/** This browser's own time zone, or nothing when it does not say. */
function browserZone(): string | undefined {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || undefined;
  } catch {
    return undefined;
  }
}

export function Home() {
  const house = useHouseStatus();
  const houseError = useHouseStatusError();
  const features = useFeatures();
  const [state, setState] = useState<Omit<HouseState, 'screens' | 'haConnected' | 'haConfigured'> | null>(null);
  // One read for the list's rows and the banner, so the two cannot disagree.
  const [services, setServices] = useState<IntegrationsView | null>(null);
  // Features of what "What do you have?" was answered without: not nagged about.
  const [declined, setDeclined] = useState<Set<string>>(new Set());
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
      const [alerts, tvHealth, setup, ports, integrations, place] = await Promise.allSettled([
        api.liveAlerts(), tvHub.health(),
        // Light, so a failed read is simply no row rather than an "unread".
        Promise.resolve().then(api.getSetupProgress),
        Promise.resolve().then(api.serverPorts),
        // A failed read is no banner and no rows: the others still say what they know.
        Promise.resolve().then(() => api.integrations()),
        Promise.resolve().then(() => api.haPlace()),
      ]);
      if (!live) return;
      // The first account made by signing in through Home Assistant never saw the
      // first-run form that leads into the guide: the server asks for it once (#296).
      if (setup.status === 'fulfilled' && opensGuide(setup.value)) {
        window.location.hash = '#/settings/guide';
        return;
      }
      setServices(integrations.status === 'fulfilled' ? integrations.value ?? null : null);
      setState({
        alerts: alerts.status === 'fulfilled' ? alerts.value.alerts : [],
        checkin: tvHealth.status === 'fulfilled' ? tvHealth.value.checkin : null,
        today: tvHealth.status === 'fulfilled' ? tvHealth.value.today : undefined,
        setup: setup.status === 'fulfilled' ? setup.value : null,
        ports: ports.status === 'fulfilled' ? ports.value?.moved ?? [] : [],
        haPlace: place.status === 'fulfilled' ? place.value ?? null : null,
        browserZone: browserZone(),
        unread: [[alerts, 'the alerts'], [tvHealth, 'the TV check-in']]
          .filter(([result]) => (result as PromiseSettledResult<unknown>).status === 'rejected')
          .map(([, name]) => name as string),
      });
    };
    load();
    const timer = window.setInterval(load, 30_000);
    return () => { live = false; window.clearInterval(timer); };
  }, []);

  if (house === undefined && houseError) {
    return <Status status={{ tone: 'error', message: `Could not read the screens: ${houseError}. Trying again every 30 seconds.` }} />;
  }
  if (state === null || house === undefined) return <p className="hda-empty" data-nothing-to-do="">Looking at the house…</p>;

  const list = concerns({
    ...state,
    integrations: services?.integrations ?? [],
    features: features?.attention ?? [],
    recommended: (features?.features ?? []).filter((feature) => feature.tier === 'recommended' && !feature.enabled && !declined.has(feature.id)),
    screens: house.screens,
    haConnected: house.ha.connected,
    haConfigured: house.ha.configured,
  });
  const problems = list.filter((item) => item.tone !== 'idle').length;
  const { counts } = house;
  const noScreens = house.screens.length === 0;

  return (
    <>
      <div className="hda-home-status">
        <p className="hda-home-status__head">
          {problems === 0 ? 'Everything’s working' : `${problems} ${problems === 1 ? 'thing needs' : 'things need'} attention`}
        </p>
        <p className="hda-home-status__facts">
          {counts.total > 0 ? (
            <StatusWord tone={counts.attention ? 'warn' : 'ok'}>
              {t('admin.home.screensWorking', { working: counts.working, total: counts.total })}
            </StatusWord>
          ) : null}
          {house.ha.configured ? (
            <StatusWord tone={house.ha.connected ? 'ok' : 'alert'}>
              {house.ha.connected ? 'Home Assistant connected' : 'Home Assistant not connected'}
            </StatusWord>
          ) : null}
        </p>
      </div>
      <IntegrationsBanner view={services} />
      {noScreens ? (
        <EmptyState
          title="Add your first screen"
          action={<a className="hda-btn hda-btn--primary" href="#/screens/add">Add a screen</a>}
        >
          Any tablet, TV, phone or spare monitor can be one. It shows your home’s rooms, lights and cameras.
        </EmptyState>
      ) : null}
      <Section title="Needs attention">
        {state.unread?.length ? (
          <Status status={{ tone: 'error', message: `Could not read ${state.unread.join(', ')}. What is below leaves those out.` }} />
        ) : null}
        {list.length === 0 && !state.unread?.length ? (
          <p className="hda-empty" data-nothing-to-do="">Nothing needs attention.</p>
        ) : (
          <ul className="m-0 flex list-none flex-col p-0">
            {list.map((item) => {
              const body = (
                <>
                  <Chip tone={item.tone} className="mt-0.5 w-22 shrink-0 justify-center">
                    {item.tone === 'alert' ? 'Problem' : item.tone === 'warn' ? 'Check' : 'To do'}
                  </Chip>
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
                </li>
              );
            })}
          </ul>
        )}
      </Section>
      <HouseholdInbox />
    </>
  );
}
