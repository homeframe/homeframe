/**
 * The guided setup: from "I just ran docker compose up" to a screen that works.
 *
 * The way there is short (release review, Dec 29): Welcome, Home Assistant or
 * "I don't use it", one room, the screen in it (a browser first, and any
 * screen already showing a code listed with Set it up), its ready-made board,
 * one button that makes the new screen react, and Done. Everything else (the
 * other rooms, people, cameras, music, photos) comes after, when asked for:
 * from Done's "More, when you want it", or from the room step's "Connect my
 * systems now" for somebody with everything ready.
 *
 * It owns no forms of its own where one already exists. Each connection step
 * is the Connections page's own section (test before save, secrets in and
 * never back out), Pictures is the Pictures page, and the invite is the
 * Accounts page's dialog — so what somebody learns here is what they will
 * find again later, and a fix to one is a fix to both.
 *
 * Four rules the flow keeps:
 *
 *   - **It resumes.** Where you are and what you did or skipped live on the
 *     server (`/api/setup/progress`), so a reload, a crash or another browser
 *     opens on the same step.
 *   - **Every step can be revisited.** The step list is buttons, not a record
 *     of the past; "Start setup over" clears the place and the marks, never a
 *     saved connection.
 *   - **Home Assistant is the one gate.** Next stays off until a connection
 *     has been tested and saved, because every other step reads from it.
 *     Everything after is optional, and a failed test never takes Skip away.
 *     As a Home Assistant add-on it is already connected: the server marks
 *     the step done and Start passes over it (it stays in the step list).
 *   - **Errors are sentences.** What reaches the reader is what to do next,
 *     not the exception text behind it.
 */

import { useCallback, useEffect, useRef, useState, type MutableRefObject } from 'react';
import { ChevronDown } from 'lucide-react';

import {
  api,
  ApiError,
  type AccountInfo,
  type AreaChoice,
  type PairClaimed,
  type PanelInfo,
  type PersonInfo,
  type RoomInfo,
  type SetupProgress,
  type SetupStepId,
  type SetupStepState,
} from '../api';
import { freeId } from '../lib/ids';
import { useServerOrigin } from '../lib/serverOrigin';
import { tvHub } from '../tvhub';
import { CONNECTION_STEPS, SETUP_GROUPS, SETUP_STEPS, asked, setupGroupLabel, setupStep, type SetupStep } from '../lib/setupSteps';
import { t } from '../../src/core/i18n.js';
import { WhatYouHave, type HaveSaver } from './guide/WhatYouHave';
import { forgetGuide, rememberGuide } from './guide/BackToSetup';
import { HaChoice } from './standalone/HaChoice';
import { StandaloneSources } from './standalone/Sources';
import { HomeAssistant, Frigate, Immich, Mealie, MediaServers, Mqtt, MusicAssistant, Overseerr, Plex } from './Connections';
import { PairByCode, type Handed } from './PairByCode';
import { Pictures } from './Pictures';
import { Section } from './Shell';
import { StarterBoard } from './StarterBoard';
import { InviteDialog, throwawayPassword } from './Users';
import { WaitingCard, waitingWithCode } from './FoundOnNetwork';
import { useWaiting } from './screen/Waiting';
import { LoopbackNote } from './screen/ServerAddress';
import { Button, Check, Chip, ChipButton, EmptyState, Field, Input, Note, Status, Skeleton } from './ui/ad';
import { confirmDialog } from './ui/confirm';
import { isolate } from '../../src/core/format.js';
import { inline } from '../lib/inline';

type Feedback = { tone: 'ok' | 'error' | 'busy'; message: string } | null;
type Marks = SetupProgress['steps'];

/**
 * Whatever went wrong, as something to do about it. The server's own refusals
 * are written as sentences ("Office tablet is in this room. Move it first.")
 * and pass through; anything that is not one — a 500, a validation dump, a
 * traceback, a network failure — becomes a plain line instead.
 */
export function plainError(cause: unknown): string {
  if (cause instanceof ApiError) {
    if (cause.status === 401) return t('admin.guide.error.signedOut');
    if (cause.status === 403) return t('admin.guide.error.admin');
    if (cause.status >= 500) return t('admin.guide.error.server');
    const message = cause.message ?? '';
    const readable = message.length > 0 && message.length < 240
      && !/Traceback|File "|\n|\[object |^\d{3} /.test(message);
    return readable ? message : t('admin.guide.error.refused');
  }
  return t('admin.guide.error.offline');
}

// --- the steps' bodies -----------------------------------------------------

/** The steps whose form brings its own titled section, named as the step is. */
const OWN_TITLE = new Set<SetupStepId>(['ha', 'pictures', ...CONNECTION_STEPS]);

function Welcome() {
  return (
    <div className="grid gap-sm">
      <p className="m-0">{t('admin.guide.welcome.intro')}</p>
      <ol className="m-0 grid gap-2xs ps-lg">
        <li><strong>{t('admin.guide.welcome.haTitle')}</strong> — {t('admin.guide.welcome.ha')}</li>
        <li><strong>{t('admin.guide.welcome.screenTitle')}</strong> — {t('admin.guide.welcome.screen')}</li>
        <li><strong>{t('admin.guide.welcome.tryTitle')}</strong> — {t('admin.guide.welcome.try')}</li>
      </ol>
      <p className="hda-dim hda-small m-0">{t('admin.guide.welcome.later')}</p>
    </div>
  );
}

function HaStep({ onReady, viaAddon }: { onReady: () => void; viaAddon: boolean }) {
  // Signing in is the way in (§15.1): the guide says so first, and a token is
  // the fallback, its steps inside the token option where they are needed.
  const tokenHelp = (
    <details className="text-sm">
      <summary className="cursor-pointer">{t('admin.guide.ha.how')}</summary>
      <ol className="m-0 mt-2xs grid gap-2xs ps-lg">
        <li>{t('admin.guide.ha.how1')}</li>
        <li>{inline('admin.guide.ha.how2', { security: <strong>{t('admin.guide.ha.security')}</strong> })}</li>
        <li>{inline('admin.guide.ha.how3', {
          tokens: <strong>{t('admin.guide.ha.tokens')}</strong>, create: <strong>{t('admin.guide.ha.create')}</strong>,
        })}</li>
        <li>{t('admin.guide.ha.how4')}</li>
      </ol>
    </details>
  );
  return (
    <div className="grid gap-md">
      {viaAddon ? null : (
        <p className="m-0">{inline('admin.guide.ha.signIn', {
          find: <strong>{t('admin.guide.ha.find')}</strong>,
          signIn: <strong>{t('admin.homeAssistant.signIn')}</strong>,
        })}</p>
      )}
      <HomeAssistant onSaved={onReady} back="guide" tokenHelp={tokenHelp} />
    </div>
  );
}

/** HA's areas, ticked to be rooms. Each tick saves on its own: nothing is lost by pressing Next. */
function RoomsStep() {
  const [areas, setAreas] = useState<AreaChoice[] | null>(null);
  const [status, setStatus] = useState<Feedback>(null);

  useEffect(() => {
    api.getRoomImport()
      .then((body) => setAreas(body.areas))
      .catch((cause) => {
        setAreas([]);
        setStatus({ tone: 'error', message: plainError(cause) });
      });
  }, []);

  const toggle = async (id: string, on: boolean) => {
    if (!areas) return;
    const before = areas;
    const wanted = areas.filter((area) => (area.id === id ? on : area.is_room)).map((area) => area.id);
    setAreas(areas.map((area) => (area.id === id ? { ...area, is_room: on, skipped: !on } : area)));
    setStatus({ tone: 'busy', message: t('admin.guide.saving') });
    try {
      const result = await api.saveRoomImport(wanted);
      setAreas(result.areas);
      const kept = result.kept.map((entry) => t('admin.guide.rooms.kept', {
        name: isolate(entry.name), screens: entry.screens.map(isolate).join(', '), count: entry.screens.length,
      }));
      setStatus({ tone: kept.length ? 'error' : 'ok', message: kept.length ? kept.join(' ') : t('admin.guide.saved') });
    } catch (cause) {
      setAreas(before);
      setStatus({ tone: 'error', message: plainError(cause) });
    }
  };

  return (
    <div className="grid gap-sm">
      <p className="m-0">{t('admin.guide.rooms.intro')}</p>
      {areas === null && <Skeleton label={t('admin.guide.rooms.loading')} />}
      {areas !== null && areas.length === 0 && !status && (
        <EmptyState
          title={t('admin.guide.rooms.none.title')}
          action={<a className="hda-btn hda-btn--sm" href="https://www.home-assistant.io/docs/organizing/areas/" target="_blank" rel="noreferrer">{t('admin.guide.rooms.none.action')}</a>}
        >
          {t('admin.guide.rooms.none.why')}
        </EmptyState>
      )}
      {areas !== null && areas.length > 0 && (
        <fieldset className="m-0 grid gap-2xs border-0 p-0">
          <legend className="hda-sr-only">{t('admin.guide.rooms.legend')}</legend>
          {areas.map((area) => (
            <Check
              key={area.id}
              label={area.name}
              checked={area.is_room}
              onChange={(event) => void toggle(area.id, event.target.checked)}
            />
          ))}
        </fieldset>
      )}
      <Status status={status} />
    </div>
  );
}

/** Each HA person: who they are here, and whether they can sign in. */
function PeopleStep() {
  const [people, setPeople] = useState<PersonInfo[] | null>(null);
  const [accounts, setAccounts] = useState<AccountInfo[]>([]);
  const [me, setMe] = useState<string | null>(null);
  const [status, setStatus] = useState<Feedback>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [invite, setInvite] = useState<{ account: AccountInfo; url: string; expires_at: string } | null>(null);

  const load = useCallback(async () => {
    try {
      const [household, users, self] = await Promise.all([api.listPeople(), api.listUsers(), api.me()]);
      setPeople(household.people.filter((person) => person.in_ha));
      setAccounts(users.users);
      setMe(self.user.id);
    } catch (cause) {
      setPeople((current) => current ?? []);
      setStatus({ tone: 'error', message: plainError(cause) });
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const mine = accounts.find((account) => account.id === me);
  const accountFor = (person: PersonInfo) =>
    accounts.find((account) => account.person_entity_id === person.entity_id);

  const thisIsMe = async (person: PersonInfo) => {
    if (!me) return;
    setBusy(person.entity_id);
    try {
      await api.updateUser(me, { person_entity_id: person.entity_id });
      setStatus({ tone: 'ok', message: t('admin.guide.people.youAre', { name: isolate(person.name) }) });
      await load();
    } catch (cause) {
      setStatus({ tone: 'error', message: plainError(cause) });
    } finally {
      setBusy(null);
    }
  };

  const giveSignIn = async (person: PersonInfo) => {
    setBusy(person.entity_id);
    setStatus({ tone: 'busy', message: t('admin.guide.people.making', { name: isolate(person.name) }) });
    try {
      const id = freeId(person.name, accounts.map((account) => account.id), 'person').replace(/^[^a-z0-9]+/, '');
      const { user } = await api.createViewer({
        id,
        name: person.name,
        // Never shown and never kept: the invite replaces it with one they choose.
        password: throwawayPassword(),
        person_entity_id: person.entity_id,
      });
      const minted = await api.mintInvite(user.id);
      setInvite({ account: user, url: minted.url, expires_at: minted.expires_at });
      setStatus({ tone: 'ok', message: t('admin.guide.people.made', { name: isolate(person.name) }) });
      await load();
    } catch (cause) {
      setStatus({ tone: 'error', message: plainError(cause) });
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="grid gap-sm">
      <p className="m-0">{t('admin.guide.people.intro')}</p>
      {people === null && <Skeleton label={t('admin.guide.people.loading')} />}
      {people !== null && people.length === 0 && (
        <EmptyState
          title={t('admin.guide.people.none.title')}
          action={<a className="hda-btn hda-btn--sm" href="https://www.home-assistant.io/integrations/person/" target="_blank" rel="noreferrer">{t('admin.guide.people.none.action')}</a>}
        >
          {t('admin.guide.people.none.why')}
        </EmptyState>
      )}
      {people !== null && people.length > 0 && (
        <ul className="m-0 grid list-none gap-0 p-0">
          {people.map((person) => {
            const account = accountFor(person);
            return (
              <li key={person.entity_id} className="flex flex-wrap items-center gap-sm border-b border-rule py-xs last:border-b-0">
                <span className="min-w-0 flex-[1_1_10rem] font-semibold" dir="auto">{person.name}</span>
                {account ? (
                  <Chip tone="ok">{account.id === me ? t('admin.guide.people.you') : t('admin.guide.people.signsInAs', { id: account.id })}</Chip>
                ) : (
                  <span className="flex flex-wrap gap-xs">
                    {mine && !mine.person_entity_id ? (
                      <Button size="sm" disabled={busy !== null} onClick={() => void thisIsMe(person)}>{t('admin.guide.people.me')}</Button>
                    ) : null}
                    <Button
                      size="sm"
                      disabled={busy !== null}
                      state={busy === person.entity_id ? 'loading' : 'idle'}
                      onClick={() => void giveSignIn(person)}
                    >
                      {inline('admin.guide.people.give', { name: <bdi>{person.name}</bdi> })}
                    </Button>
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <Status status={status} />
      {invite && (
        <InviteDialog
          account={invite.account}
          url={invite.url}
          expiresAt={invite.expires_at}
          onClose={() => setInvite(null)}
        />
      )}
    </div>
  );
}

/** One optional connection: what it adds, then the Connections page's own section. */
function ConnectionStep({ step }: { step: SetupStep }) {
  const form = (() => {
    switch (step.id) {
      case 'frigate': return <Frigate />;
      case 'immich': return <Immich />;
      case 'media': return <><Plex /><Overseerr /></>;
      case 'media_server': return <><MediaServers /><Overseerr /></>;
      case 'music': return <MusicAssistant />;
      case 'mqtt': return <Mqtt />;
      case 'mealie': return <Mealie />;
      default: return null;
    }
  })();
  return (
    <div className="grid gap-sm">
      <p className="m-0">{step.adds} {t('admin.guide.connections.optional', { name: step.label })}</p>
      {form}
    </div>
  );
}

function PicturesStep() {
  return (
    <div className="grid gap-sm">
      <p className="m-0">{t('admin.guide.pictures.intro')}</p>
      <Pictures />
    </div>
  );
}

/**
 * Whether a screen has ever reached the server: a Pi's or a tablet's agent
 * (`last_seen`, `agent_last_seen`), or the board's page in a browser, which is
 * all a screen added by code in a browser ever sends (`browser_last_seen`).
 */
export function screenHasConnected(panel: Pick<PanelInfo, 'online' | 'last_seen' | 'agent_last_seen' | 'browser_last_seen'>): boolean {
  return Boolean(panel.online || panel.last_seen || panel.agent_last_seen || panel.browser_last_seen);
}

/** What the room step hands the guide on Next: the room's id, or null to stay (it said why). */
export type RoomSaver = MutableRefObject<(() => Promise<string | null>) | null>;

const ANOTHER = '\u0000another';

/**
 * The one room the first screen is for: one of the rooms there are (Home
 * Assistant's areas), or a room named here. A house with everything ready
 * goes to "What do you have?" from here instead ("Connect my systems now").
 */
function RoomStep({ rooms, saved, saver, onReady, onConnect, onMade }: {
  rooms: RoomInfo[] | null;
  saved: string | null;
  saver: RoomSaver;
  onReady: (ready: boolean) => void;
  onConnect: () => void;
  onMade: () => void;
}) {
  const [choice, setChoice] = useState<string>('');
  const [typed, setTyped] = useState('');
  const [status, setStatus] = useState<Feedback>(null);

  // Chosen for them, so one tap on Next is enough: the room saved before, else
  // a kitchen, else the first room; with no rooms at all, a name to type.
  useEffect(() => {
    if (rooms === null || choice) return;
    const known = (id: string | null) => rooms.some((room) => room.id === id);
    const kitchen = rooms.find((room) => /kitchen|küche|مطبخ/i.test(room.name));
    setChoice(known(saved) ? saved! : kitchen?.id ?? rooms[0]?.id ?? ANOTHER);
  }, [rooms, saved, choice]);

  const ready = Boolean(choice) && (choice !== ANOTHER || typed.trim().length > 0);
  useEffect(() => { onReady(ready); }, [ready, onReady]);

  saver.current = async () => {
    if (choice && choice !== ANOTHER) return choice;
    const name = typed.trim();
    if (!name) return null;
    setStatus({ tone: 'busy', message: t('admin.guide.saving') });
    try {
      const id = freeId(name, (rooms ?? []).map((room) => room.id), 'room');
      const made = await api.saveRoom(id, { name, occupancy_sources: [] });
      setStatus(null);
      onMade();
      return made.id;
    } catch (cause) {
      setStatus({ tone: 'error', message: plainError(cause) });
      return null;
    }
  };

  if (rooms === null) return <Skeleton label={t('admin.guide.room.loading')} />;
  return (
    <div className="grid gap-sm">
      <p className="m-0">{t('admin.guide.room.intro')}</p>
      {rooms.length ? (
        <fieldset className="m-0 grid gap-2xs border-0 p-0">
          <legend className="hda-sr-only">{t('admin.guide.room.legend')}</legend>
          {rooms.map((room) => (
            <label key={room.id} className="hda-check">
              <input type="radio" name="hda-first-room" checked={choice === room.id} onChange={() => setChoice(room.id)} />
              <span dir="auto">{room.name}</span>
            </label>
          ))}
          <label className="hda-check">
            <input type="radio" name="hda-first-room" checked={choice === ANOTHER} onChange={() => setChoice(ANOTHER)} />
            <span>{t('admin.guide.room.another')}</span>
          </label>
        </fieldset>
      ) : null}
      {choice === ANOTHER ? (
        <Field label={t('admin.guide.room.name')} hint={rooms.length ? undefined : t('admin.guide.room.nameHint')}>
          <Input value={typed} maxLength={64} placeholder={t('admin.guide.room.placeholder')} onChange={(event) => setTyped(event.target.value)} />
        </Field>
      ) : null}
      <p className="hda-dim hda-small m-0">
        {t('admin.guide.room.ready')}{' '}
        <button type="button" className="hda-link" onClick={onConnect}>{t('admin.guide.room.connect')}</button>
      </p>
      <Status status={status} />
    </div>
  );
}

/** The screen the guide set up, once it has connected: what the board and the try act on. */
export interface FirstScreen {
  id: string;
  name: string;
  /** Its room's id; null for a screen in no room (or a TV). */
  room: string | null;
  kind: 'screen' | 'tv';
}

/**
 * The first screen that has connected: the one the guide paired, else one in
 * the room chosen, else any; a TV whose app is up as a last resort. Asked
 * again every few seconds while `poll` (the screen step), so the step finishes
 * on its own once the screen added there, in another tab or on the TV comes up.
 */
function useFirstScreen(active: boolean, poll: boolean, paired: string | null, room: string | null): FirstScreen | null | undefined {
  const [found, setFound] = useState<FirstScreen | null | undefined>(undefined);
  useEffect(() => {
    if (!active) return undefined;
    let live = true;
    const look = async () => {
      const [panels, tvs] = await Promise.all([
        Promise.resolve().then(api.listPanels).then((r) => r.panels).catch(() => [] as PanelInfo[]),
        Promise.resolve().then(tvHub.listTvs).catch(() => []),
      ]);
      const up = panels.filter(screenHasConnected);
      const panel = up.find((entry) => entry.id === paired) ?? up.find((entry) => room && entry.room_id === room) ?? up[0];
      const tv = tvs.find((entry) => entry.online);
      if (!live) return;
      if (panel) setFound({ id: panel.id, name: panel.name, room: panel.room_id ?? null, kind: 'screen' });
      else if (tv) setFound({ id: tv.id, name: tv.name, room: tv.room || null, kind: 'tv' });
      else setFound(null);
    };
    void look();
    const timer = poll ? window.setInterval(() => void look(), 5000) : undefined;
    return () => { live = false; window.clearInterval(timer); };
  }, [active, poll, paired, room]);
  return found;
}

/**
 * The screen, a browser first: the address to open on it, then every screen
 * showing a code now, each with Set it up (as Add a screen lists them), which
 * fills the code in below. The room is the one just chosen. The other kinds
 * (a Pi, the tablet app, a TV) are one link away.
 */
function ScreenStep({ room, roomName, paired, connected, onPaired }: {
  room: string | null;
  roomName: string;
  /** The screen this guide paired, if it has (its id). */
  paired: string | null;
  connected: FirstScreen | null | undefined;
  onPaired: (paired: PairClaimed) => void;
}) {
  const origin = useServerOrigin();
  const codes = waitingWithCode(useWaiting(true));
  const [handed, setHanded] = useState<Handed | undefined>(undefined);
  /** Paired here just now: it is on its way, so nothing is asked for again. */
  const [opening, setOpening] = useState('');
  const others = [
    { href: '#/screens/add/pi', label: t('admin.guide.screen.pi') },
    { href: '#/screens/add/tablet', label: t('admin.guide.screen.tablet') },
    { href: '#/screens/add/tv', label: t('admin.guide.screen.tv') },
  ];
  // The step is done: what to open and the code form would only ask for another.
  if (connected && connected.id === paired) {
    return (
      <div className="grid gap-sm">
        <Status status={{ tone: 'ok', message: t('admin.guide.screen.connected', { name: isolate(connected.name) }) }} />
        <a className="justify-self-start" href="#/screens/add" onClick={rememberGuide}>{t('admin.guide.screen.another')}</a>
      </div>
    );
  }
  if (opening) {
    return (
      <div className="grid gap-sm">
        <Status status={{ tone: 'busy', message: `${t('admin.pair.isPaired', { name: isolate(opening) })} ${t('admin.guide.screen.opening')}` }} />
        <button type="button" className="hda-link justify-self-start" onClick={() => setOpening('')}>{t('admin.guide.screen.another')}</button>
      </div>
    );
  }
  return (
    <div className="grid gap-sm">
      <p className="m-0">
        {inline(roomName ? 'admin.guide.screen.open' : 'admin.guide.screen.openNoRoom', {
          address: <code className="hda-id">{origin}/pair</code>,
          room: <bdi>{roomName}</bdi>,
        })}
      </p>
      <LoopbackNote origin={origin} />
      {codes.length ? (
        <ul className="m-0 grid list-none gap-xs p-0" aria-label={t('admin.guide.screen.showing')}>
          {codes.map((entry) => (
            <WaitingCard
              key={entry.code}
              entry={entry}
              onSetUp={(prefill) => setHanded({ code: prefill.code ?? entry.code ?? '', label: prefill.name })}
            />
          ))}
        </ul>
      ) : null}
      <PairByCode key={handed?.code ?? 'typed'} handed={handed} room={room ?? undefined} boardLater onPaired={(claimed) => { if (claimed.kind !== 'tv') setOpening(claimed.name); onPaired(claimed); }} />
      <p className="hda-dim hda-small m-0">
        {t('admin.guide.screen.other')}{' '}
        {others.map((other, at) => (
          <span key={other.href}>
            {at ? ' · ' : ''}
            <a href={other.href} onClick={rememberGuide}>{other.label}</a>
          </span>
        ))}
      </p>
      {connected === undefined ? null : connected ? (
        <Status status={{ tone: 'ok', message: t('admin.guide.screen.connected', { name: isolate(connected.name) }) }} />
      ) : (
        <p className="hda-dim hda-small m-0" role="status">{t('admin.guide.screen.waiting')}</p>
      )}
    </div>
  );
}

/** The screen's ready-made board: shown, kept or swapped for a blank one. */
function BoardStep({ scope, roomName, onScreen }: { scope: string; roomName: string; onScreen: boolean }) {
  return (
    <div className="grid gap-sm">
      <p className="m-0">{roomName ? t('admin.guide.board.intro', { room: isolate(roomName) }) : t('admin.guide.board.introHouse')}</p>
      <StarterBoard key={scope} scope={scope} onScreen={onScreen} />
    </div>
  );
}

const WHY_NOT: Record<string, string> = {
  get quiet() { return t('admin.guide.try.why.quiet'); },
  get busy() { return t('admin.guide.try.why.busy'); },
  get no_page() { return t('admin.guide.try.why.no_page'); },
  get access() { return t('admin.guide.try.why.access'); },
};

/**
 * One button that makes the new screen react. With Home Assistant, the
 * doorbell's Try it (Automations → Ready-made), rung on this screen alone: it
 * needs no doorbell. Without it, a message on this screen: "Dinner's ready",
 * or words of your own.
 */
function TryStep({ screen, roomName, standalone }: {
  screen: FirstScreen | null | undefined;
  roomName: string;
  standalone: boolean;
}) {
  const [status, setStatus] = useState<Feedback>(null);
  const [own, setOwn] = useState(false);
  const [words, setWords] = useState('');

  if (screen === undefined) return <Skeleton label={t('admin.guide.try.loading')} />;
  if (screen === null) {
    return (
      <EmptyState title={t('admin.guide.try.none.title')} action={<a className="hda-btn hda-btn--sm" href="#/screens/add" onClick={rememberGuide}>{t('admin.guide.screen.add')}</a>}>
        {t('admin.guide.try.none.why')}
      </EmptyState>
    );
  }

  const ring = async () => {
    setStatus({ tone: 'busy', message: t('admin.guide.try.ringing') });
    try {
      const result = await api.testDoorbell(screen.kind === 'tv'
        ? { silent: false, tvs: true }
        : { silent: false, tvs: false, screen: screen.id });
      if (result.rang || result.tvs?.length) {
        setStatus({ tone: 'ok', message: t('admin.guide.try.rang') });
        return;
      }
      const why = result.skipped?.find((one) => one.screen === screen.id)?.why;
      setStatus({ tone: 'error', message: t('admin.guide.try.notRung', { reason: why ? WHY_NOT[why] ?? '' : t('admin.guide.try.why.closed') }) });
    } catch (cause) {
      setStatus({ tone: 'error', message: plainError(cause) });
    }
  };

  const say = async (text: string) => {
    if (!text.trim()) return;
    setStatus({ tone: 'busy', message: t('admin.guide.try.sending') });
    try {
      await api.sendMessage({
        ...(screen.room ? { room: screen.room } : { everyone: true }),
        screens: [screen.id], text: text.trim(), hours: 1,
      });
      setStatus({ tone: 'ok', message: t('admin.guide.try.sent') });
    } catch (cause) {
      setStatus({ tone: 'error', message: plainError(cause) });
    }
  };

  const ready = roomName
    ? t('admin.guide.try.ready', { room: isolate(roomName) })
    : t('admin.guide.try.readyNamed', { name: isolate(screen.name) });
  return (
    <div className="grid gap-sm">
      <p className="m-0 font-semibold">{ready}</p>
      {standalone ? (
        <>
          <p className="m-0">{t('admin.guide.try.say')}</p>
          <div className="hda-row flex-wrap gap-sm">
            <Button variant="primary" disabled={status?.tone === 'busy'} onClick={() => void say(t('admin.guide.try.dinnerText'))}>
              {t('admin.guide.try.dinner')}
            </Button>
            <Button aria-expanded={own} onClick={() => setOwn(true)}>{t('admin.guide.try.own')}</Button>
          </div>
          {own ? (
            <form className="hda-row flex-wrap items-end gap-sm" onSubmit={(event) => { event.preventDefault(); void say(words); }}>
              <Field label={t('admin.guide.try.ownLabel')}>
                <Input value={words} maxLength={200} autoFocus onChange={(event) => setWords(event.target.value)} />
              </Field>
              <Button type="submit" disabled={!words.trim() || status?.tone === 'busy'}>{t('admin.guide.try.send')}</Button>
            </form>
          ) : null}
        </>
      ) : (
        <>
          <p className="m-0">{t('admin.guide.try.look')}</p>
          <div>
            <Button variant="primary" disabled={status?.tone === 'busy'} onClick={() => void ring()}>{t('admin.guide.try.ring')}</Button>
          </div>
        </>
      )}
      <Status status={status} />
    </div>
  );
}

/** The extras Done offers, each the first step of its kind (the connections follow "What do you have?"). */
const MORE: SetupStepId[] = ['rooms', 'people', 'have', 'sources', 'pictures'];

/**
 * Done: the screen works, and keeps working if this is where they stop. One
 * idea for next (the kids' chores; without Home Assistant the calendars and the
 * weather, which the board has none of yet), and the rest of setup, each a step
 * to open when wanted.
 */
function DoneStep({ roomName, marks, shown, go, hosts, standalone }: {
  standalone: boolean;
  roomName: string;
  marks: Marks;
  shown: (step: SetupStep) => boolean;
  go: (step: SetupStepId) => void;
  /** The names this server answers to, filled as setup finished (core/hosts.py). */
  hosts?: string[];
}) {
  const [idea, setIdea] = useState(true);
  // Without Home Assistant nothing has filled the calendars and the weather: first.
  const sourcesNext = standalone && marks.sources?.state !== 'done';
  const extras = (sourcesNext ? [...new Set<SetupStepId>(['sources', ...MORE])] : MORE).map(setupStep).filter(shown);
  return (
    <div className="grid gap-md">
      <p className="m-0">{roomName ? t('admin.guide.done.set', { room: isolate(roomName) }) : t('admin.guide.done.setNoRoom')}</p>
      {hosts && hosts.length ? (
        <div className="grid gap-2xs" data-guide-hosts="">
          <p className="m-0">{t('admin.guide.done.hosts', { count: hosts.length })}</p>
          <p className="m-0 font-mono text-sm break-words">{hosts.join(', ')}</p>
          <a className="hda-btn hda-btn--sm hda-btn--quiet justify-self-start" href="#/settings/network">{t('admin.guide.done.hostsEdit')}</a>
        </div>
      ) : null}
      {idea ? (
        <div className="hda-surface grid gap-sm">
          <p className="m-0">{t(sourcesNext ? 'admin.guide.done.ideaSolo' : 'admin.guide.done.idea')}</p>
          <div className="hda-row flex-wrap gap-sm">
            {sourcesNext
              ? <Button variant="primary" onClick={() => go('sources')}>{t('admin.guide.done.showMe')}</Button>
              : <a className="hda-btn hda-btn--primary" href="#/household/chores">{t('admin.guide.done.showMe')}</a>}
            <Button variant="quiet" onClick={() => setIdea(false)}>{t('admin.guide.done.notNow')}</Button>
          </div>
        </div>
      ) : null}
      <div className="grid gap-2xs">
        <h4 className="m-0 text-sm font-semibold">{t('admin.guide.more.title')}</h4>
        <p className="hda-dim hda-small m-0">{t('admin.guide.more.hint')}</p>
        <ul className="m-0 grid list-none gap-0 p-0">
          {extras.map((step) => (
            <li key={step.id} className="flex flex-wrap items-center gap-sm border-b border-rule py-xs last:border-b-0">
              <span className="grid min-w-0 flex-[1_1_14rem]">
                <span>{step.label}</span>
                <span className="text-sm text-ink-2">{t(`admin.guide.more.${step.id}`)}</span>
              </span>
              {marks[step.id]?.state === 'done' ? <Chip tone="ok">{t('admin.guide.done.done')}</Chip> : null}
              <Button size="sm" aria-label={t('admin.guide.more.openLabel', { name: step.label })} onClick={() => go(step.id)}>
                {t('admin.guide.more.open')}
              </Button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

// --- the guide -------------------------------------------------------------

/** The steps on the way to the first screen; the rest are extras, after Done. */
const CORE = SETUP_STEPS.filter((entry) => !entry.extra);
const EXTRAS = SETUP_STEPS.filter((entry) => entry.extra);
/** The steps after the room that make the first screen work, in order. */
const FIRST_SCREEN: SetupStepId[] = ['screen', 'board', 'try'];

export function SetupGuide() {
  const [progress, setProgress] = useState<SetupProgress | null>(null);
  const [step, setStep] = useState<SetupStepId>('welcome');
  const [marks, setMarks] = useState<Marks>({});
  const [haReady, setHaReady] = useState(false);
  const [haViaAddon, setHaViaAddon] = useState(false);
  const [status, setStatus] = useState<Feedback>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  /** On a phone the step list is one line until it is opened. */
  const [listOpen, setListOpen] = useState(false);
  const listToggle = useRef<HTMLButtonElement>(null);
  const moved = useRef(false);
  /** The "What do you have?" answers: which connection steps are asked (null: all). */
  const [have, setHave] = useState<Set<string> | null>(null);
  const saver: HaveSaver = useRef(null);
  /** "Do you use Home Assistant?" answered No (docs/STANDALONE.md): its steps are passed over. */
  const [standalone, setStandalone] = useState(false);
  // Home Assistant already set up (if not answering yet): the question is not asked.
  const [haConfigured, setHaConfigured] = useState(false);
  /** The rooms there are, for the room step and every room's name after it. */
  const [rooms, setRooms] = useState<RoomInfo[] | null>(null);
  /** The first screen's room and the screen paired here (ids), kept on the server. */
  const [room, setRoom] = useState<string | null>(null);
  const [paired, setPaired] = useState<string | null>(null);
  const roomSaver: RoomSaver = useRef(null);
  const [roomReady, setRoomReady] = useState(false);
  // The screen step finishes once a screen has connected, not when a code was typed.
  const afterRoom = FIRST_SCREEN.includes(step) || step === 'done';
  const firstScreen = useFirstScreen(afterRoom, step === 'screen', paired, room);

  // Back in the guide: the pages it sent somebody to stop offering the way back.
  useEffect(() => { forgetGuide(); }, []);

  const loadRooms = useCallback(() => {
    Promise.resolve().then(api.listRooms).then((body) => setRooms(body.rooms)).catch(() => setRooms((had) => had ?? []));
  }, []);

  useEffect(() => {
    api.getSetupProgress()
      .then((saved) => {
        setProgress(saved);
        setStep(saved.current_step);
        setMarks(saved.steps);
        setRoom(saved.room ?? null);
        setPaired(saved.screen ?? null);
        // Opened as asked on arrival (#296): once is enough, any save clears it.
        if (saved.open_on_arrival) api.saveSetupProgress({ current_step: saved.current_step }).catch(() => undefined);
      })
      .catch((cause) => {
        // Still usable: the guide starts at Welcome and says why it did not resume.
        setProgress({ current_step: 'welcome', steps: {}, started_at: null, updated_at: null, finished_at: null });
        setLoadError(plainError(cause));
      });
    Promise.resolve().then(api.haStatus).then((ha) => setHaReady(ha.connected)).catch(() => undefined);
    Promise.resolve().then(api.getHave)
      .then((list) => { if (list?.saved) setHave(new Set(list.steps)); })
      .catch(() => undefined);
    Promise.resolve().then(api.getHaConnection).then((ha) => setHaViaAddon(ha.via === 'addon')).catch(() => undefined);
    Promise.resolve().then(api.standalone)
      .then((state) => {
        setStandalone(state?.effective_mode === 'standalone');
        setHaConfigured(Boolean(state?.ha_configured));
      })
      .catch(() => undefined);
  }, []);

  // The rooms, read again on the steps that name them: Home Assistant's areas
  // arrive once it is connected.
  useEffect(() => {
    if (step === 'room' || afterRoom) loadRooms();
  }, [step, afterRoom, loadRooms]);

  // Focus the step's heading when the step changes (not on first paint), so a
  // keyboard or screen-reader user lands on the new step rather than on a
  // button that has gone.
  useEffect(() => {
    if (!moved.current) return;
    heading.current?.focus();
  }, [step]);

  /** Move to a step, marking the one being left; saved, but never waited on. */
  const go = (target: SetupStepId, mark?: SetupStepState, extra: { room?: string } = {}) => {
    moved.current = true;
    const leaving = step;
    setStep(target);
    if (mark) setMarks((current) => ({ ...current, [leaving]: { state: mark, at: new Date().toISOString() } }));
    api.saveSetupProgress({
      current_step: target,
      ...(mark ? { steps: { [leaving]: mark } } : {}),
      ...(target === 'done' ? { finished: true } : {}),
      ...extra,
    })
      .then((saved) => {
        setProgress(saved);
        setStatus(null);
      })
      .catch((cause) => setStatus({
        tone: 'error',
        message: t('admin.guide.notSaved', { error: plainError(cause) }),
      }));
  };

  // Steps the answers to "What do you have?" did not ask for are passed over.
  const shown = (entry: SetupStep) => asked(entry, have, standalone);

  /**
   * Where the extras lead back to: Done once the first screen's steps are
   * behind (or setup was finished), else the first of them still to do (the
   * room, for somebody who connected their systems from it first).
   */
  const returnTo = (): SetupStepId => {
    if (progress?.finished_at) return 'done';
    return (['room', ...FIRST_SCREEN] as SetupStepId[]).find((id) => !marks[id]) ?? 'done';
  };

  /** Next: the room and "What do you have?" save first, and decide where it goes. */
  const advance = async (target: SetupStepId) => {
    if (step === 'room' && roomSaver.current) {
      const chosen = await roomSaver.current();
      if (chosen === null) return;
      setRoom(chosen);
      go(target, 'done', { room: chosen });
      return;
    }
    if (step !== 'have' || !saver.current) { go(target, 'done'); return; }
    const saved = await saver.current();
    if (saved === null) return;
    const chosen = new Set(saved);
    setHave(chosen);
    const from = EXTRAS.findIndex((entry) => entry.id === 'have');
    const after = EXTRAS.slice(from + 1).find((entry) => asked(entry, chosen, standalone));
    go(after?.id ?? returnTo(), 'done');
  };

  /** A step picked from the list: a phone's list closes, and the focus is never left on what it hid. */
  const pickStep = (target: SetupStepId) => {
    setListOpen(false);
    if (listOpen && target === step) listToggle.current?.focus();
    else go(target);
  };

  const startOver = async () => {
    const sure = await confirmDialog({
      title: t('admin.guide.over.confirm'),
      body: t('admin.guide.over.body'),
      action: t('admin.guide.over.action'),
    });
    if (!sure) return;
    try {
      const saved = await api.resetSetupProgress();
      moved.current = true;
      setProgress(saved);
      setMarks(saved.steps);
      setRoom(null);
      setPaired(null);
      setStep('welcome');
      setStatus({ tone: 'ok', message: t('admin.guide.over.done') });
    } catch (cause) {
      setStatus({ tone: 'error', message: plainError(cause) });
    }
  };

  const screenPaired = (claimed: PairClaimed) => {
    if (claimed.kind === 'tv') return;
    setPaired(claimed.id);
    api.saveSetupProgress({ screen: claimed.id }).catch(() => undefined);
  };

  if (progress === null) return <Skeleton label={t('admin.guide.loading')} />;

  const current = setupStep(step);
  const extra = Boolean(current.extra);
  // The way to the first screen and the extras are two runs: Next and Back stay
  // in the one this step is in; the last extra leads back.
  const run = extra ? EXTRAS : CORE;
  const index = run.findIndex((entry) => entry.id === step);
  const previous = run.slice(0, Math.max(0, index)).reverse().find(shown)?.id
    ?? (extra ? (progress.finished_at ? 'done' : 'room') : undefined);
  // Forward passes over Home Assistant when the add-on is already connected.
  const next = run.slice(index + 1).find((entry) => shown(entry) && !(entry.id === 'ha' && haViaAddon))?.id
    ?? (extra ? returnTo() : undefined);
  const inGroup = SETUP_STEPS.filter((entry) => entry.group === current.group && shown(entry));
  const blocked = (step === 'ha' && !haReady && !haViaAddon && !standalone) || (step === 'room' && !roomReady);
  // The screen: Next waits for a screen that has connected; Skip does not.
  const waitingForScreen = step === 'screen' && !firstScreen;

  // The first screen's room, by its name ("kitchen"), for the steps that say it.
  const screenRoom = firstScreen?.room ?? room;
  const roomName = rooms?.find((entry) => entry.id === screenRoom)?.name ?? '';

  // The step list holds the way to the first screen; the extras are one entry,
  // there while one is open.
  const groups = SETUP_GROUPS.filter((group) => (group.id === 'more'
    ? extra
    : group.id === current.group || SETUP_STEPS.some((entry) => entry.group === group.id && shown(entry))));
  const counted = groups.filter((group) => group.id !== 'more');
  const groupIndex = counted.findIndex((group) => group.id === current.group);

  const groupState = (group: string): SetupStepState | null => {
    const members = SETUP_STEPS.filter((entry) => entry.group === group && shown(entry));
    if (!members.length) return 'skipped';
    if (members.every((entry) => marks[entry.id]?.state === 'done')) return 'done';
    if (members.every((entry) => marks[entry.id])) return 'skipped';
    return null;
  };

  const body = (() => {
    switch (step) {
      case 'welcome': return <Welcome />;
      case 'ha': return (
        <>
          {haViaAddon || haReady || haConfigured ? null : <HaChoice standalone={standalone} onChange={setStandalone} />}
          {standalone ? null : <HaStep onReady={() => setHaReady(true)} viaAddon={haViaAddon} />}
        </>
      );
      case 'room': return (
        <RoomStep rooms={rooms} saved={room} saver={roomSaver} onReady={setRoomReady} onConnect={() => go('have')} onMade={loadRooms} />
      );
      case 'screen': return <ScreenStep room={room} roomName={roomName} paired={paired} connected={firstScreen} onPaired={screenPaired} />;
      case 'board': return <BoardStep scope={screenRoom ?? 'house'} roomName={roomName} onScreen={firstScreen?.kind === 'screen'} />;
      case 'try': return <TryStep screen={firstScreen} roomName={roomName} standalone={standalone} />;
      case 'done': return <DoneStep roomName={firstScreen ? roomName : ''} marks={marks} shown={shown} go={(id) => go(id)} hosts={progress?.hosts} standalone={standalone} />;
      case 'rooms': return <RoomsStep />;
      case 'people': return <PeopleStep />;
      case 'have': return <WhatYouHave saver={saver} onSaved={() => undefined} standalone={standalone} />;
      case 'sources': return <StandaloneSources />;
      case 'pictures': return <PicturesStep />;
      default: return <ConnectionStep key={current.id} step={current} />;
    }
  })();

  return (
    <Section
      id="setup-guide"
      // One title: the page's own "Set up Homeframe" (App.tsx); this is where you are in it.
      title={extra ? t('admin.guide.more.title') : t('admin.guide.stepOf', { number: groupIndex + 1, total: counted.length })}
      hint={t('admin.guide.savedAsYouGo')}
      actions={<Button size="sm" variant="quiet" onClick={() => void startOver()}>{t('admin.guide.over.button')}</Button>}
    >
      <nav
        aria-label={t('admin.guide.steps')}
        className="hda-steps"
        onKeyDown={(event) => {
          if (event.key !== 'Escape' || !listOpen) return;
          setListOpen(false);
          listToggle.current?.focus();
        }}
      >
        {/* A phone (#332): the step it is on and a slim bar; the chips took
            three rows above every step. Pressed, the whole list, to go back. */}
        <button
          ref={listToggle}
          type="button"
          className="hda-steps__now"
          aria-expanded={listOpen}
          aria-controls="setup-steps"
          onClick={() => setListOpen((open) => !open)}
        >
          <span>
            <span className="hda-sr-only">{t('admin.guide.steps.all')}: </span>
            {extra ? setupGroupLabel(current.group) : `${groupIndex + 1}. ${setupGroupLabel(current.group)}`}
          </span>
          <ChevronDown size={18} aria-hidden="true" />
        </button>
        <span className="hda-steps__bar" aria-hidden="true">
          {counted.map((group) => (
            <span
              key={group.id}
              data-state={group.id === current.group ? 'now' : groupState(group.id) === 'done' ? 'done' : undefined}
            />
          ))}
        </span>
        <ol id="setup-steps" className="hda-steps__list" data-open={listOpen || undefined}>
          {groups.map((group, at) => {
            const state = group.id === 'more' ? null : groupState(group.id);
            const first = SETUP_STEPS.find((entry) => entry.group === group.id && shown(entry))
              ?? SETUP_STEPS.find((entry) => entry.group === group.id)!;
            const target = group.id === 'more' ? current : first;
            return (
              <li key={group.id}>
                <ChipButton
                  tone={state === 'done' ? 'ok' : 'plain'}
                  pressed={group.id === current.group}
                  aria-current={group.id === current.group ? 'step' : undefined}
                  onClick={() => pickStep(target.id)}
                >
                  {group.id === 'more' ? group.label : `${at + 1}. ${group.label}`}
                  {state === 'done' ? <span className="hda-sr-only"> {t('admin.guide.stepDone')}</span> : null}
                  {/* Passed over, it is still there to do: "optional", not "skipped". */}
                  {state === 'skipped' ? <span className="text-ink-2 in-aria-pressed:text-inherit"> · {t('admin.guide.stepOptional')}</span> : null}
                </ChipButton>
              </li>
            );
          })}
        </ol>
      </nav>

      {loadError ? <Note tone="alert">{t('admin.guide.loadFailed', { error: loadError })}</Note> : null}

      <div className="grid gap-md">
        <h3 className="hda-h3 focus-visible:outline-none" ref={heading} tabIndex={-1}>
          {/* A step whose form is a titled section of its own (Home Assistant, a
              connection, Pictures) says its name once, in that section (#332):
              this heading stays for the focus and the screen reader. */}
          <span className={OWN_TITLE.has(current.id) ? 'hda-sr-only' : undefined}>{current.label}</span>
          {inGroup.length > 1 ? (
            <span className="hda-dim hda-small font-normal">
              {' '}{t('admin.guide.position', { position: inGroup.indexOf(current) + 1, total: inGroup.length })}
            </span>
          ) : null}
        </h3>
        {body}
      </div>

      {step !== 'done' ? (
        <div className="hda-row flex-wrap gap-sm border-t border-rule pt-md">
          {previous ? <Button onClick={() => go(previous)}>{t('admin.guide.back')}</Button> : null}
          {current.optional && next ? (
            <Button variant="quiet" onClick={() => go(next, 'skipped')}>{t('admin.guide.skip')}</Button>
          ) : null}
          {step === 'ha' && blocked ? (
            <a className="text-sm" href="#/home">{t('admin.guide.later')}</a>
          ) : null}
          {next ? (
            <Button
              variant="primary"
              className="ms-auto"
              disabled={blocked || waitingForScreen}
              title={step === 'ha' && blocked ? t('admin.guide.testFirst') : waitingForScreen ? t('admin.guide.screen.nextWaits') : undefined}
              onClick={() => void advance(next)}
            >
              {t(step === 'welcome' ? 'admin.guide.start' : step === 'try' ? 'admin.guide.finish' : 'admin.guide.next')}
            </Button>
          ) : null}
        </div>
      ) : (
        <div className="hda-row flex-wrap gap-sm border-t border-rule pt-md">
          {previous ? <Button onClick={() => go(previous)}>{t('admin.guide.back')}</Button> : null}
          <a className="hda-btn hda-btn--primary ms-auto" href="#/home">{t('admin.guide.goHome')}</a>
        </div>
      )}
      {step === 'ha' && blocked ? (
        <p className="hda-dim hda-small m-0">{t('admin.guide.blocked')}</p>
      ) : null}
      <Status status={status} />
    </Section>
  );
}

/** On the Connections page: back into the guide, from the top, keeping every mark. */
export function RunSetupAgain() {
  const [status, setStatus] = useState<Feedback>(null);
  const run = async () => {
    try {
      await api.saveSetupProgress({ current_step: 'welcome', finished: false });
    } catch (cause) {
      // The guide still opens; it just resumes where it was rather than at the top.
      setStatus({ tone: 'error', message: plainError(cause) });
    }
    window.location.hash = '#/settings/guide';
  };
  return (
    <Section
      id="setup-run-again"
      title={t('admin.guide.title')}
      hint={t('admin.guide.again.hint')}
      actions={<Button size="sm" onClick={() => void run()}>{t('admin.guide.again.button')}</Button>}
    >
      <Status status={status} />
    </Section>
  );
}
