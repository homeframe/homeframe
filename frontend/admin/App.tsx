/**
 * The admin: sign-in, then the shell — the band, the seven sections, the
 * section's page — with the polls that feed the band (Home Assistant, the
 * screens needing attention). Boards (components/Boards.tsx) and a board's
 * own settings (components/BoardEditor.tsx) are routed from here; every other
 * section's page is chosen in components/Settings.tsx.
 */

import { ChangePassword } from './components/ChangePassword';
import { Suspense, useCallback, useEffect, useRef, useState } from 'react';
import { api, ApiError, SIGNED_OUT_EVENT, type AdminUser, type DashboardSummary, type HouseStatus, type PanelInfo } from './api';
import { BOARDS_CHANGED_EVENT } from './api/http';
import { ConfirmHost } from './components/ui/confirm';
import { Skeleton } from './components/ui/ad';
import { RESTORED_EVENT, UndoHost } from './components/ui/UndoToast';
import { installListMotion } from './lib/motion';
import { usePageTop } from './lib/pageTop';
import { useAdminEvents } from './hooks/useAdminEvents';
import { useAdminWords } from './hooks/useAdminWords';
import { adminWordsReady } from './lib/adminEnglishWords';
import { HelpHost, openHelp } from './components/help/HelpSheet';
import { ShortcutsHost } from './components/Shortcuts';
import { DeviceUsesHost } from './components/DeviceUses';
import { useShowIds } from './lib/showIds';
import { installUnsavedGuard } from './hooks/useUnsavedGuard';
import { SettingsSection } from './components/Settings';
import { wearFace } from './components/HouseAppearance';
import { PageHead, SECTIONS, SectionTabs, Shell, useNavigating, useSection, useSubRoute, type JumpTarget, type Vitals } from './components/Shell';
import { isWindowBoard } from './lib/boards';
import { HouseStatusContext, oneNeedingAttention, screenWord } from './lib/houseStatus';
import { rowId, spotlight } from './lib/spotlight';
import type { Dashboard, DeviceProfile } from './types';
import { BoardEditor } from './components/BoardEditor';
import { DashboardList } from './components/Boards';
import { FirstRun, SignInNotice } from './components/SignIn';
import { applyHouseLanguage, pinLocale, setPersonalDevice, setPersonLocale } from '../src/core/locale.js';
import { setLocale, t } from '../src/core/i18n.js';
import { browserLanguage } from './lib/thisBrowser';
import { lazyPage } from './lib/lazyPage';

// The first-run guide: once per house, so not in every visit's first load.
const SetupGuide = lazyPage(() => import('./components/SetupGuide').then((m) => m.SetupGuide), /^\/settings\/guide(\/|$)/);

// The admin is a person's own browser: its British English counts (core/locale.js).
setPersonalDevice();
// `?locale=<tag>` in the admin's address wins over the house and the person,
// as on a screen: `?locale=ar-XB` lays the admin out right to left with its
// English words (the admin crawl's seeded-rtl, a translator checking a page).
{
  const pinned = new URLSearchParams(globalThis.location?.search ?? '').get('locale');
  if (pinned) void pinLocale(pinned);
}

/**
 * Jump to's rooms, people and help articles (#358), read when the palette
 * first opens rather than with every page. One that cannot be read is left out.
 */
export async function loadJumpTargets(): Promise<JumpTarget[]> {
  const [rooms, people, help] = await Promise.all([
    api.listRooms().then((body) => body.rooms, () => []),
    api.listPeople().then((body) => body.people, () => []),
    api.helpArticles().then((body) => body.articles, () => []),
  ]);
  return [
    // A room or a person opens its page at its own row, marked for a moment (#368).
    ...rooms.map((room) => ({
      group: t('admin.jump.group.rooms'), label: room.name,
      onPick: () => { window.location.hash = '#/rooms'; spotlight(rowId('room', room.id)); },
    })),
    ...people.map((person) => ({
      group: t('admin.jump.group.people'), label: person.name,
      onPick: () => { window.location.hash = '#/people'; spotlight(rowId('person', person.id)); },
    })),
    { group: t('admin.jump.group.help'), label: t('admin.jump.help.all'), detail: t('admin.jump.help.allWhere'), onPick: () => openHelp() },
    ...help.map((article) => ({
      group: t('admin.jump.group.help'), label: article.title, detail: article.group || undefined,
      onPick: () => openHelp(article.name),
    })),
  ];
}

/** A board's editor's own address (#331). */
export function boardHash(id: string): string {
  return `#/design/board/${encodeURIComponent(id)}`;
}

function safeDecode(segment: string): string {
  try {
    return decodeURIComponent(segment);
  } catch {
    return segment;
  }
}

export function App() {
  // A language's words arriving redraws the admin (hooks/useAdminWords.ts).
  useAdminWords();
  // Every page's lists show their changes (a row deleted, put back, moved), once, here (#373).
  useEffect(() => installListMotion(document.body), []);
  const [ready, setReady] = useState(false);
  /** Signed in, signed out, or a fresh install with nobody to sign in as. */
  const [authed, setAuthed] = useState<boolean | 'first-run' | null>(null);
  // The account, when there is one. `must_change_password` gates everything.
  const [account, setAccount] = useState<AdminUser | null>(null);
  const [dashboards, setDashboards] = useState<DashboardSummary[]>([]);
  const [profiles, setProfiles] = useState<DeviceProfile[]>([]);
  const [current, setCurrent] = useState<Dashboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Which rail section is showing, from the URL hash.
  const [section, setSection] = useSection();
  // The rest of the hash: the section's tab, or a drill-down inside it.
  const [route, go] = useSubRoute(section);
  // A move waiting for its page's code: the page on screen stays, marked busy.
  const navigating = useNavigating();
  // Names everywhere; ids beside them only with "Show ids" on (#359).
  const withIds = useShowIds();
  // Every page opens at its top (#356): a section, a tab or an item's page.
  usePageTop(`${section}/${route.join('/')}`);
  /**
   * The house's status: every screen's verdict and the totals, from the one
   * status source (`/api/status`). The band, the badge, Home and the Screens
   * list all read this object, so their counts cannot disagree. It arrives
   * over the admin's event stream whenever it changes (hooks/useAdminEvents),
   * so a wall going dark is seen within seconds while you are doing something
   * else; polled every 30 s only while the stream is down. `undefined` until
   * the first answer.
   */
  const [houseStatus, setHouseStatus] = useState<HouseStatus | undefined>(undefined);
  /**
   * Every panel record, as last polled — `undefined` until the first answer.
   * Only the Boards list reads it (which wall shows which board); verdicts and
   * counts come from the house status above.
   */
  const [panels, setPanels] = useState<PanelInfo[] | undefined>(undefined);

  const [statusError, setStatusError] = useState<string | null>(null);
  const refreshStatus = useCallback(() => {
    api.houseStatus()
      .then((status) => { setHouseStatus(status); setStatusError(null); })
      // A failed read keeps the last answer (flashing the badge off because one
      // request timed out is worse than a stale number) and says it failed.
      .catch((cause: Error) => setStatusError(cause.message || 'no answer'));
  }, []);

  const streaming = useAdminEvents(ready, useCallback((status: HouseStatus) => {
    setHouseStatus(status);
    setStatusError(null);
  }, []));
  // Read by the poll, not a dependency of it: a stream going up and down
  // must not restart the poll each time.
  const streamingRef = useRef(streaming);
  streamingRef.current = streaming;

  useEffect(() => {
    if (!ready) return undefined;
    let live = true;
    const poll = async () => {
      // The stream carries the status while it is up; the panel records still
      // come from here (once, and every 30 s), for the Boards list.
      if (!streamingRef.current) refreshStatus();
      try {
        // The panel records, for the Boards list (which wall shows which board).
        const { panels: polled } = await api.listPanels();
        if (live) setPanels(polled);
      } catch {
        /* the last list stands */
      }
    };
    poll();
    const timer = window.setInterval(poll, 30_000);
    return () => {
      live = false;
      window.clearInterval(timer);
    };
  }, [ready, refreshStatus]);

  // One guard for unsaved changes, however somebody leaves (hooks/useUnsavedGuard.ts).
  useEffect(() => installUnsavedGuard(), []);

  // A session that ends while the page is open: every screen's reads would
  // fail as empty lists, so the whole admin says "sign in" instead.
  useEffect(() => {
    const signedOut = () => setAuthed(false);
    window.addEventListener(SIGNED_OUT_EVENT, signedOut);
    return () => window.removeEventListener(SIGNED_OUT_EVENT, signedOut);
  }, []);

  useEffect(() => {
    (async () => {
      try {
        // The admin's words, in beside the main bundle (index.html preloads them):
        // nothing is drawn that would say an id.
        const [{ user }] = await Promise.all([api.me(), adminWordsReady]);
        setPersonLocale(user.locale ?? null);
        setAccount(user);
        setAuthed(true);
        if (user.must_change_password) {
          // Nothing else is loaded behind the gate. Fetching dashboards for a
          // session that is about to be replaced is work thrown away, and it
          // would put the builder one React state change from being visible.
          return;
        }
      } catch (cause) {
        // Only "not signed in" is a sign-in page; anything else (the server
        // down, a 500) is said as itself below rather than as a sign-in loop.
        if (!(cause instanceof ApiError) || cause.status !== 401) throw cause;
        const [{ setup_complete }] = await Promise.all([api.setupStatus(), adminWordsReady]);
        // Nobody has chosen a language yet: the first page speaks the browser's.
        if (!setup_complete) await setLocale(browserLanguage() ?? 'en-US').catch(() => undefined);
        setAuthed(setup_complete ? false : 'first-run');
        return;
      }

      // The house's face, before anything paints: the admin wears it too, so
      // its previews show the face the wall has. A failed read leaves the
      // artifact face, which is the stylesheet's resting state anyway.
      try {
        const appearance = await api.getAppearance();
        wearFace(appearance.face);
        // The language, clock and units: the person's own, else the house's.
        // Awaited: a language other than English is fetched the first time.
        await applyHouseLanguage(appearance);
      } catch {
        /* the artifact face, and US English */
      }

      const [dashboardList, profileList] = await Promise.all([
        api.listDashboards(),
        api.listProfiles(),
      ]);
      setDashboards(dashboardList.dashboards);
      setProfiles(profileList.profiles);
      setReady(true);
    })().catch((cause: Error) => setError(cause.message));
  }, []);

  /** Re-read the boards; a failure is said on the Boards page rather than thrown away. */
  const refreshBoards = async () => {
    try {
      setDashboards((await api.listDashboards()).dashboards);
      setError(null);
    } catch (cause) {
      setError(`Could not read the boards: ${(cause as Error).message}`);
    }
  };
  // Something put back from the trash: the lists and the counts read again.
  useEffect(() => {
    const restored = () => { refreshStatus(); void refreshBoards(); };
    window.addEventListener(RESTORED_EVENT, restored);
    return () => window.removeEventListener(RESTORED_EVENT, restored);
  });
  // A board made, published or deleted anywhere in the admin (Rooms, the setup
  // guide, a pairing's starter board; api/http.ts): the list reads again (#386),
  // where it was read once at start and Design said "No boards yet".
  useEffect(() => {
    const changed = () => { void refreshBoards(); };
    window.addEventListener(BOARDS_CHANGED_EVENT, changed);
    return () => window.removeEventListener(BOARDS_CHANGED_EVENT, changed);
  });
  // And on opening Design or Screens, the two pages that list boards: answered
  // from the read cache while nothing has been written (api/http.ts KEEP_MS).
  const opened = useRef(section);
  useEffect(() => {
    const was = opened.current;
    opened.current = section;
    if (!ready || was === section || (section !== 'design' && section !== 'screens')) return;
    void refreshBoards();
    // refreshBoards is a fresh closure every render; the section is what matters.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [section, ready]);
  /** Profiles are edited under Screens; the board editor and the Boards list read them. */
  const refreshProfiles = async () => {
    try {
      setProfiles((await api.listProfiles()).profiles);
    } catch {
      /* the last list stands; Device profiles says its own errors */
    }
  };
  // Each board's editor has its own address, `#/design/board/<id>` (#331):
  // Back, a bookmark and a shared link open it, and leaving the address closes it.
  const openBoard = (id: string) => { window.location.hash = boardHash(id); };
  const editingId = section === 'design' && route[0] === 'board' && route[1]
    ? safeDecode(route[1]) : null;
  const shown = useRef<Dashboard | null>(null);
  shown.current = current;
  useEffect(() => {
    if (!ready) return;
    if (!editingId) {
      // Away from a board's address: out of its editor, and the list read again.
      if (shown.current) {
        setCurrent(null);
        void refreshBoards();
      }
      return;
    }
    if (shown.current?.id === editingId) return;
    let live = true;
    api.getDashboard(editingId).then((board) => {
      if (live) setCurrent(board);
    }).catch((cause: Error) => {
      if (!live) return;
      setCurrent(null);
      setError(`Could not open the board: ${cause.message}`);
      // Back to the list in place, so Back does not land on the broken address again.
      window.location.replace('#/design');
    });
    return () => { live = false; };
    // refreshBoards is a fresh closure every render; the address is what matters.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editingId, ready]);

  if (authed === 'first-run') return <FirstRun />;
  if (authed === false) return <SignInNotice />;
  // Before the builder, not beside it. A prompt that can be dismissed is a
  // prompt that is always dismissed, and this account controls the locks.
  if (account?.must_change_password) {
    return (
      <ChangePassword
        username={account.id}
        onDone={() => window.location.reload()}
      />
    );
  }
  if (!ready) {
    return (
      <div className="hda-boot p-lg">
        {error ? (
          <>
            <h1 className="hda-h2 text-ink">The admin could not load</h1>
            <p className="m-0">{error}</p>
            <button type="button" className="hda-btn hda-btn--primary mt-sm justify-self-center" onClick={() => window.location.reload()}>
              Try again
            </button>
          </>
        ) : (
          <p>Loading…</p>
        )}
      </div>
    );
  }

  const meta = SECTIONS.find((entry) => entry.id === section) ?? SECTIONS[0];
  const tab = meta.tabs?.some((entry) => entry.value === route[0]) ? (route[0] ?? '') : '';
  // A drill-down (one TV's page) has its own heading and back button.
  // A drill-down (one screen's page) has its own heading and back link.
  const drilled = (section === 'screens' && (route[0] === 'tv' || route[0] === 'panel') && !!route[1])
    // One theme's page (the editor) has its own heading and back link too.
    || (section === 'design' && route[0] === 'themes' && route[1] === 'edit' && !!route[2])
    // A board's editor too, inside the normal page (#356): the menu and ⌘K stay.
    || !!editingId;

  const vitals: Vitals = {
    // Nothing to be disconnected from before Home Assistant is set up.
    haConnected: houseStatus?.ha.configured ? houseStatus.ha.connected : null,
    screens: houseStatus?.counts.total,
    attention: houseStatus?.counts.attention ?? 0,
    attentionHref: houseStatus ? oneNeedingAttention(houseStatus.screens)?.href : undefined,
    setup: houseStatus?.counts.setup ?? 0,
    account: account ? { name: account.name } : null,
  };
  // ⌘K reaches every board and every panel by name, not only the sections.
  const jumpTargets: JumpTarget[] = [
    ...dashboards.filter(isWindowBoard).map((dashboard) => ({
      group: t('admin.jump.group.boards'),
      label: dashboard.name,
      ...(withIds ? { detail: dashboard.id, mono: true } : {}),
      // Its id still finds it, shown or not.
      keywords: [dashboard.id],
      onPick: () => openBoard(dashboard.id),
    })),
    // Every screen, whatever kind: walls, tablets, TVs, e-ink.
    ...(houseStatus?.screens ?? []).map((screen) => ({
      group: t('admin.jump.group.screens'),
      label: screen.name,
      detail: screenWord(screen.status),
      onPick: () => { window.location.hash = screen.href.slice(1); },
    })),
  ];

  // The guided setup is full screen, with no nav (ADMIN-UX-PLAN §7.1): one
  // task, its steps, and a way out to Home.
  if (section === 'settings' && route[0] === 'guide') {
    return (
      <HouseStatusContext.Provider value={{ status: houseStatus, error: statusError, refresh: refreshStatus }}>
        <ConfirmHost />
        <UndoHost />
        <HelpHost />
        <div className="hda-wizard">
          <header className="hda-wizard__bar">
            <span className="hda-wordmark">Homeframe</span>
            <a className="hda-btn hda-btn--quiet hda-btn--sm" href="#/home">{t('admin.nav.setup.leave')}</a>
          </header>
          <main className="hda-wizard__main" id="hda-main">
            <h1 className="hda-h1">{t('admin.nav.setup.title')}</h1>
            <Suspense fallback={<Skeleton />}><SetupGuide /></Suspense>
          </main>
        </div>
      </HouseStatusContext.Provider>
    );
  }

  return (
    <HouseStatusContext.Provider value={{ status: houseStatus, error: statusError, refresh: refreshStatus }}>
    <Shell
      section={section}
      onSection={setSection}
      badges={{ screens: houseStatus?.counts.attention ?? 0 }}
      vitals={vitals}
      jumpTargets={jumpTargets}
      loadJumpTargets={loadJumpTargets}
      busy={navigating}
    >
      <ConfirmHost />
        <UndoHost />
      <HelpHost />
      <ShortcutsHost />
      <DeviceUsesHost />
      <div className="hda-page">
        {!drilled && <PageHead title={meta.label} hint={meta.hint} />}
        {!drilled && <SectionTabs section={meta} value={tab} onChange={go} />}
        {/* One boundary for every page loaded on demand (lib/lazyPage.tsx). A
            move between pages waits for the next page's code with the last one
            on screen (Shell.tsx navigate), so only an address opened straight
            onto such a page shows this fallback. */}
        <Suspense fallback={<Skeleton />}>
        {editingId ? (
          current?.id === editingId ? (
            <BoardEditor
              key={current.id}
              initial={current}
              profiles={profiles}
              initialMode={route[2]}
              focusTile={route[2] === 'arrange' && route[3] ? safeDecode(route[3]) : undefined}
              onClose={() => {
                // Out first: a failed list read must not keep somebody in the editor.
                setCurrent(null);
                void refreshBoards();
                window.location.hash = '#/design';
              }}
              onOpen={(id) => openBoard(id)}
            />
          ) : <Skeleton />
        ) : section === 'design' && tab === '' ? (
          <DashboardList
            dashboards={dashboards}
            profiles={profiles}
            panels={panels}
            error={error}
            onOpen={openBoard}
            onDeleted={refreshBoards}
          />
        ) : (
          <SettingsSection
            section={section}
            tab={tab}
            route={route}
            go={go}
            dashboards={dashboards}
            onDashboardsChanged={refreshBoards}
            onProfilesChanged={refreshProfiles}
          />
        )}
        </Suspense>
      </div>
    </Shell>
    </HouseStatusContext.Provider>
  );
}
