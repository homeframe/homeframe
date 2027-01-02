/**
 * A screen's page (ADMIN-UX-PLAN §6.3, §9.1, the approved comp 03): every
 * wall, tablet and browser screen has one, at #/screens/panel/<id>[/<tab>].
 *
 * The anatomy is the object page's: back to Screens, the name (rename in
 * place), its status word, Identify and the rest in a menu; what kind of
 * screen it is in one line; three tabs. On the right, the signature move: the
 * device frame with what it shows, a stage strip, and the apply line that
 * says when the screen took a change.
 *
 * - Overview: room, what it shows (inherited from the room unless it picks
 *   its own), its theme (the same, then the house's), when it rests, and
 *   night and waking. The preview wears the theme the screen wears. Then its
 *   Frame section (FrameSettings.tsx): a Frame's form owns what it shows,
 *   when it rests and its night, so those give way to it.
 * - Device: setting the device up again, and its console (the screen, its
 *   battery, voice, camera; what the device reports).
 * - Diagnostics: its id and numbers, its token, and Remove.
 *
 * This page replaces the Screens list's drawers: the list only links here.
 */

import { showUndo } from '../ui/UndoToast';
import { ArrowLeft, Locate, Pencil } from 'lucide-react';
import { lazy, Suspense, useCallback, useEffect, useRef, useState, type ReactNode } from 'react';

import { api, ApiError, type AccountInfo, type DashboardSummary, type PanelInfo, type RoomInfo, type ScreenTextSize, type TextSize } from '../../api';
import { boardModeHash, isWindowBoard } from '../../lib/boards';
import { KIND_WORDS, screenOf, screenWord, statusLine, useHouseStatus, useRefreshHouseStatus } from '../../lib/houseStatus';
import { capitalise } from '../../lib/utils';
import { useAction } from '../action';
import { PanelConsole } from '../PanelConsole';
import { ScreenPolicyEditor } from '../Panels';
import { PiSetup } from '../PiSetup';
import { RowMenu } from '../RowMenu';
import { ScreenSoftwareLine } from '../ScreenSoftware';
import { TabletSetup } from '../TabletSetup';
import { TokenReveal, type Issued } from '../TokenReveal';
import { ApplyStatus, useApply } from '../ui/ApplyStatus';
import { Button, Id, Input, Segmented, Select, Status, StatusWord, Skeleton } from '../ui/ad';
import { confirmDialog } from '../ui/confirm';
import { DevicePreview, StageStrip, type DeviceKind, type Stage } from '../ui/DevicePreview';
import { t } from '../../../src/core/i18n.js';
import { isolate } from '../../../src/core/format.js';
import { ThemePick } from '../themes/ThemePick';
import { HelpLink } from '../help/HelpSheet';
import { RungStrip, rungsFor, since } from '../PanelHealth';
import { KIOSK_APP_HELP, kioskAppName, kioskKindLine } from '../../lib/kiosk';
import { HandledByApp, RestBrightnessNote, RestTablet, SatelliteRemote, isRestTablet } from './AdoptedExtras';
import { useThemes, wornBy } from '../themes/useThemes';
import { BasicFaceNote } from './BasicFaceNote';
import { DeviceHealth } from './DeviceHealth';
import { IgnoreTouch } from './IgnoreTouch';
import { OwnDevice } from './OwnDevice';
import { NowPlayingRow } from './NowPlayingRow';
import { SoundInRoomsRow } from './SoundInRoomsRow';
import { WallWatch } from './WallWatch';
import { languageLabel, ScreenLanguage, useHouseLanguage } from '../ScreenLanguage';
import { FrameSection } from './FrameSettings';
import { PhotoOffsetRow, PhotosFromRow } from './PhotosFrom';
import { ShowPhotoNow } from './ShowPhotoNow';

/** A wall's microphone, speaker and camera (#232): fetched when its Device tab opens. */
const ScreenSound = lazy(() => import('./ScreenSound'));
/** Look inside a screen (#235): its device report and remote access, fetched the same way. */
const ScreenSupport = lazy(() => import('./ScreenSupport'));

/** The built-in board every Frame shows (backend models/frame.py FRAME_BOARD_ID). */
const FRAME_BOARD = 'frame';
import { RotationRow } from './RotationRow';
import { StayOpenRow } from './StayOpen';
import { ScreenNowRow } from './ScreenNow';
import { ScreenAudio } from './ScreenAudio';

type Tab = '' | 'device' | 'audio' | 'diagnostics';
/** Each tab's words are said at render, in the admin's language. */
const TABS: Array<{ value: Tab; label: () => string }> = [
  { value: '', label: () => t('admin.screen.tab.overview') },
  { value: 'device', label: () => t('admin.screen.tab.device') },
  { value: 'audio', label: () => t('admin.screen.tab.audio') },
  { value: 'diagnostics', label: () => t('admin.screen.tab.diagnostics') },
];

type Feedback = { tone: 'ok' | 'error' | 'busy'; message: string } | null;
type Undo = { label?: string; onUndo: () => void } | null;

export function ScreenPage({ id, tab = '', dashboards, go }: {
  id: string;
  tab?: string;
  dashboards: DashboardSummary[];
  /** Move within Screens: '' is the list, `panel/<id>/<tab>` a tab here. */
  go: (path: string) => void;
}) {
  const [panel, setPanelState] = useState<PanelInfo | null>(null);
  // The record as the server last returned it: a save (and its Undo, made in
  // an earlier render) must send the revision the server has now, or it is
  // refused as changed elsewhere.
  const latest = useRef<PanelInfo | null>(null);
  const setPanel = useCallback((next: PanelInfo) => { latest.current = next; setPanelState(next); }, []);
  const [missing, setMissing] = useState<string | null>(null);
  const [rooms, setRooms] = useState<RoomInfo[]>([]);
  const [stage, setStage] = useState<Stage>('day');
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [undo, setUndo] = useState<Undo>(null);
  const house = useHouseStatus();
  const refreshHouse = useRefreshHouseStatus();
  const screen = screenOf(house, 'panel', id);
  const { line, sent } = useApply(id, panel?.name ?? 'the screen');
  const { library, setLibrary } = useThemes();

  const load = useCallback(async () => {
    try {
      setPanel(await api.getPanel(id));
      setMissing(null);
    } catch (cause) {
      setMissing((cause as ApiError).status === 404 ? t('admin.screen.page.missing') : (cause as Error).message);
    }
  }, [id, setPanel]);
  useEffect(() => {
    void load();
    api.listRooms().then(({ rooms: list }) => setRooms(list)).catch(() => undefined);
  }, [load]);

  if (missing) {
    return (
      <div className="hda-object">
        <a className="hda-back" href="#/screens"><ArrowLeft className="hda-flip-rtl" aria-hidden="true" />{t('admin.screen.page.back')}</a>
        <Status status={{ tone: 'error', message: missing }} />
      </div>
    );
  }
  if (!panel) return <Skeleton label={t('admin.screen.page.loading')} />;

  const roomOf = (roomId: string | null | undefined) => rooms.find((room) => room.id === roomId);
  const boardName = (boardId: string | null | undefined) => dashboards.find((board) => board.id === boardId)?.name ?? null;
  const roomBoard = roomOf(panel.room_id)?.board_id ?? null;
  const shownBoard = panel.frame ? FRAME_BOARD : panel.dashboard_id ?? roomBoard;
  const kind: DeviceKind = screen?.kind === 'phone' || (!screen && panel.form === 'phone') ? 'phone'
    : panel.kind === 'fully' || panel.platform === 'android' || panel.platform === 'ios' || (panel.kind === 'kiosk' && panel.kiosk_app !== 'touchkio')
      ? 'tablet' : (screen?.kind as DeviceKind | undefined) ?? 'wall';
  const viewport = panel.browser_report?.viewport;
  const kindLine = [
    panel.kind === 'fully' ? t('admin.screen.page.fullyKind')
      : panel.kind === 'kiosk' ? kioskKindLine(panel)
        : KIND_WORDS[screen?.kind ?? (kind === 'tablet' || kind === 'phone' ? kind : 'wall')],
    viewport?.w && viewport?.h ? `${viewport.w} × ${viewport.h}` : null,
  ].filter(Boolean).join(', ');

  /** One save model for a setting: save at once, say so, offer Undo, then the apply line. */
  async function save(patch: Partial<PanelInfo>, said: (next: PanelInfo) => string, before: Partial<PanelInfo>, expectBoard?: string | null) {
    const current = latest.current;
    if (!current) return;
    setFeedback({ tone: 'busy', message: t('admin.screen.rotation.saving') });
    try {
      const next = await api.updatePanel(current.id, patch, current.revision);
      setPanel(next);
      refreshHouse();
      setFeedback({ tone: 'ok', message: said(next) });
      setUndo({
        onUndo: () => {
          setUndo(null);
          void save(before, () => t('admin.screen.page.undone'), patch, before.dashboard_id ?? null);
        },
      });
      sent(expectBoard);
    } catch (cause) {
      setUndo(null);
      setFeedback({ tone: 'error', message: (cause as ApiError).message });
    }
  }

  const tabNow = (TABS.some((entry) => entry.value === tab) ? tab : '') as Tab;
  const worn = library ? wornBy(library.assignments, panel.id, panel.room_id ?? null) : null;
  const themeRow = library ? (
    <div className="hda-frow">
      <label className="hda-frow__label" htmlFor="screen-theme">{t('admin.screen.page.theme')}</label>
      <div className="hda-frow__control">
        <ThemePick
          id="screen-theme"
          scope="screen"
          target={panel.id}
          name={panel.name}
          roomId={panel.room_id ?? null}
          themes={library.themes}
          assignments={library.assignments}
          onChanged={(next) => { setLibrary({ ...library, assignments: next }); sent(); }}
          onError={(message) => setFeedback({ tone: 'error', message })}
        />
      </div>
    </div>
  ) : null;
  const previewBoard = panel.frame ? null : boardName(shownBoard);
  const previewTitle = t('admin.screen.page.previewTitle', { name: panel.name, shows: panel.frame ? 'photos' : previewBoard ? 'board' : 'nothing', board: previewBoard ?? '' });

  return (
    <div className="hda-object">
      <a className="hda-back" href="#/screens" onClick={(event) => { if (event.metaKey || event.ctrlKey) return; event.preventDefault(); go(''); }}>
        <ArrowLeft className="hda-flip-rtl" aria-hidden="true" />{t('admin.screen.page.back')}
      </a>
      <ObjectHead panel={panel} word={screen ? screenWord(screen.status) : undefined} tone={screen?.status.tone} detail={screen ? statusLine(screen, Date.now()) : ''}
        onRenamed={(next, before) => {
          setPanel(next);
          refreshHouse();
          setFeedback({ tone: 'ok', message: t('admin.screen.page.renamed', { name: next.name }) });
          setUndo({ onUndo: () => { setUndo(null); void save({ name: before }, (p) => t('admin.screen.page.renamedBack', { name: p.name }), { name: next.name }); } });
        }}
        onError={(message) => setFeedback({ tone: 'error', message })}
        onIdentified={(message) => setFeedback({ tone: 'ok', message })}
        onRemoved={() => { refreshHouse(); go(''); }}
      />
      <p className="hda-object__kind">{kindLine}</p>
      <BasicFaceNote report={panel.basic_face} />

      <nav className="hda-pagetabs" aria-label={t('admin.screen.page.tabs', { name: isolate(panel.name) })}>
        {TABS.map((entry) => (
          <a
            key={entry.value || 'overview'}
            href={`#/screens/panel/${encodeURIComponent(panel.id)}${entry.value ? `/${entry.value}` : ''}`}
            aria-current={tabNow === entry.value ? 'page' : undefined}
            onClick={(event) => {
              if (event.metaKey || event.ctrlKey) return;
              event.preventDefault();
              go(`panel/${panel.id}${entry.value ? `/${entry.value}` : ''}`);
            }}
          >
            {entry.label()}
          </a>
        ))}
      </nav>

      <div className="hda-split">
        <div className="hda-split__main">
          <Status status={feedback} undo={feedback?.tone === 'ok' ? undo : null} />
          {tabNow === '' ? (
            <Overview
              panel={panel}
              rooms={rooms}
              dashboards={dashboards}
              boardName={boardName}
              roomBoard={roomBoard}
              themeRow={themeRow}
              onSave={save}
              onReload={() => { void load(); sent(); }}
              onPolicySaved={() => { void load(); sent(); }}
              onFrameChanged={(next, said) => {
                setPanel(next);
                refreshHouse();
                setUndo(null);
                if (said) setFeedback({ tone: 'ok', message: said });
                sent(next.frame ? FRAME_BOARD : undefined);
              }}
            />
          ) : tabNow === 'device' ? (
            <DeviceTab panel={panel} onChanged={() => void load()} />
          ) : tabNow === 'audio' ? (
            <ScreenAudio panel={panel} />
          ) : (
            <Diagnostics panel={panel} onChanged={() => void load()} />
          )}
        </div>
        <aside className="hda-split__aside" aria-label={t('admin.screen.page.preview')}>
          <DevicePreview
            boardId={shownBoard}
            kind={kind}
            width={viewport?.w ?? undefined}
            height={viewport?.h ?? undefined}
            stage={stage}
            title={previewTitle}
            state={screen?.status.state === 'offline' ? 'offline' : undefined}
            theme={worn?.theme}
          />
          <StageStrip value={stage} onChange={setStage} label={t('admin.screen.page.showAt')} resting={Boolean(worn)} />
          <ApplyStatus line={line} />
        </aside>
      </div>
    </div>
  );
}

function ObjectHead({ panel, word, tone, detail, onRenamed, onError, onIdentified, onRemoved }: {
  panel: PanelInfo;
  word?: string;
  tone?: 'ok' | 'idle' | 'warn' | 'alert';
  detail: string;
  onRenamed: (next: PanelInfo, before: string) => void;
  onError: (message: string) => void;
  onIdentified: (message: string) => void;
  onRemoved: () => void;
}) {
  const [renaming, setRenaming] = useState(false);
  const [draft, setDraft] = useState(panel.name);
  const [identifying, setIdentifying] = useState(false);

  async function rename() {
    const name = draft.trim();
    setRenaming(false);
    if (!name || name === panel.name) { setDraft(panel.name); return; }
    try {
      onRenamed(await api.updatePanel(panel.id, { name }, panel.revision), panel.name);
    } catch (cause) {
      setDraft(panel.name);
      onError((cause as ApiError).message);
    }
  }

  async function identify() {
    setIdentifying(true);
    try {
      const { delivered } = await api.identifyPanel(panel.id);
      onIdentified(delivered
        ? t('admin.screen.identify.done', { name: panel.name })
        : t('admin.screen.identify.offline', { name: panel.name }));
    } catch (cause) {
      onError((cause as ApiError).message);
    } finally {
      setIdentifying(false);
    }
  }

  return (
    <header className="hda-objhead">
      {renaming ? (
        <Input
          autoFocus
          className="hda-objhead__rename"
          aria-label={t('admin.screen.rename.field', { name: isolate(panel.name) })}
          value={draft}
          maxLength={64}
          onChange={(event) => setDraft(event.target.value)}
          onBlur={() => void rename()}
          onKeyDown={(event) => {
            if (event.key === 'Enter') event.currentTarget.blur();
            if (event.key === 'Escape') { setDraft(panel.name); setRenaming(false); }
          }}
        />
      ) : (
        <h1 className="hda-h1 hda-objhead__name">
          <bdi>{panel.name}</bdi>
          <Button variant="quiet" icon aria-label={t('admin.screen.rename.button', { name: isolate(panel.name) })} onClick={() => { setDraft(panel.name); setRenaming(true); }}>
            <Pencil aria-hidden="true" />
          </Button>
        </h1>
      )}
      {word ? (
        <span className="hda-objhead__status">
          <StatusWord tone={tone ?? 'idle'}>{word}</StatusWord>
          {detail ? <small>{detail}</small> : null}
        </span>
      ) : null}
      <div className="hda-objhead__actions">
        <Button state={identifying ? 'loading' : 'idle'} onClick={() => void identify()}>
          <Locate aria-hidden="true" />{identifying ? t('admin.screen.identify.busy') : t('admin.screen.identify.action')}
        </Button>
        <RowMenu
          name={panel.name}
          actions={[
            { label: t('admin.screen.rename.action'), onSelect: () => { setDraft(panel.name); setRenaming(true); } },
            {
              label: t('admin.screen.reload.action'),
              onSelect: async () => {
                try {
                  const { delivered } = await api.reloadPanel(panel.id);
                  onIdentified(t(delivered ? 'admin.screen.reload.done' : 'admin.screen.reload.offline', { name: panel.name }));
                } catch (cause) {
                  onError((cause as ApiError).message);
                }
              },
            },
            {
              label: t('admin.screen.remove.menu', { name: panel.name }),
              danger: true,
              onSelect: async () => {
                if (!(await confirmDialog({
                  title: t('admin.screen.remove.title', { name: panel.name }),
                  body: t('admin.screen.remove.body'),
                  action: t('admin.screen.remove.action'),
                }))) return;
                try {
                  const { undo } = await api.deletePanel(panel.id);
                  onRemoved();
                  showUndo(t('admin.screen.remove.done', { name: panel.name }), undo);
                } catch (cause) {
                  onError((cause as ApiError).message);
                }
              },
            },
          ]}
        />
      </div>
    </header>
  );
}

const TEXT_SIZES: TextSize[] = ['standard', 'large', 'larger'];
/**
 * The text sizes with their words, said at render in the admin's language:
 * first the house's (#368), which follows Design → Look, then a step of the
 * screen's own, smaller than the house's or larger.
 */
const textSizes = (house: TextSize | null): Array<{ value: ScreenTextSize; label: string }> => [
  { value: 'house', label: house ? t('admin.screen.textSize.houseIs', { size: t(`admin.screen.textSize.${house}`) }) : t('admin.screen.textSize.houseOwn') },
  ...TEXT_SIZES.map((value) => ({ value, label: t(`admin.screen.textSize.${value}`) })),
];

/** The house's text size (Design → Look), once loaded; null until then or on an old server. */
function useHouseTextSize(): TextSize | null {
  const [size, setSize] = useState<TextSize | null>(null);
  useEffect(() => {
    let live = true;
    Promise.resolve(api.getAppearance?.())
      .then((body) => { if (live && body) setSize(body.text_size ?? 'standard'); })
      .catch(() => undefined);
    return () => { live = false; };
  }, []);
  return size;
}

/** What the screen draws at: its own step, else the house's. */
const drawnAt = (own: ScreenTextSize | null | undefined, house: TextSize | null): TextSize =>
  own && own !== 'house' ? own : house ?? 'standard';

/** What a saved text size says: the step it draws at now, or that it follows the house. */
const textSizeSaved = (next: PanelInfo) => next.text_size && next.text_size !== 'house'
  ? t('admin.screen.textSize.saved', { name: isolate(next.name), size: next.text_size })
  : t('admin.screen.textSize.savedHouse', { name: isolate(next.name) });
/** A short side this small (CSS px) reads small from across a room: 800×480, 1024×600 (#332). */
const SMALL_SHORT_SIDE = 600;

/**
 * Whether to suggest Large text: a wall or tablet whose page last said it is
 * small, still on standard text. A phone follows its own text-size setting,
 * so it is never asked.
 */
export function suggestsLargeText(panel: Pick<PanelInfo, 'text_size' | 'form' | 'browser_report'>, house: TextSize | null = null): { width: number; height: number } | null {
  if (drawnAt(panel.text_size, house) !== 'standard' || panel.form === 'phone') return null;
  const viewport = panel.browser_report?.viewport;
  if (!viewport?.w || !viewport?.h) return null;
  return Math.min(viewport.w, viewport.h) <= SMALL_SHORT_SIDE ? { width: viewport.w, height: viewport.h } : null;
}


/** Going back home after a quiet spell (runtime/home-return.js): the server's default and the choices, in seconds. */
const HOME_AFTER_DEFAULT_S = 120;
const HOME_AFTER_CHOICES_S = [0, 60, 120, 300, 900];

/** The choices, with a value set some other way (the API) kept as it is. */
function homeChoices(current: number | undefined): number[] {
  const value = current ?? HOME_AFTER_DEFAULT_S;
  return HOME_AFTER_CHOICES_S.includes(value) ? HOME_AFTER_CHOICES_S : [...HOME_AFTER_CHOICES_S, value].sort((a, b) => a - b);
}

function homeChoiceWord(seconds: number): string {
  return seconds ? t('admin.screen.home.after', { minutes: Math.round((seconds / 60) * 10) / 10 }) : t('admin.screen.home.never');
}

/**
 * What the Homeframe app is for (#90): a screen for a room, or one person's
 * own app (their board, opened on demand, no kiosk, camera or microphone).
 * The app hears the change at once and opens the other way; nothing pairs again.
 */
function UseRow({ panel, onSave }: {
  panel: PanelInfo;
  onSave: (patch: Partial<PanelInfo>, said: (next: PanelInfo) => string, before: Partial<PanelInfo>) => Promise<void>;
}) {
  const [accounts, setAccounts] = useState<AccountInfo[]>([]);
  useEffect(() => {
    void Promise.resolve(api.listUsers()).then(({ users }) => setAccounts(users)).catch(() => undefined);
  }, []);
  const value = panel.use === 'personal' && panel.user_id ? `personal:${panel.user_id}` : 'room';
  const nameOf = (id: string | null | undefined) => accounts.find((account) => account.id === id)?.name ?? id ?? '';
  return (
    <div className="hda-frow">
      <label className="hda-frow__label" htmlFor="screen-use">{t('admin.personal.screen.label')}</label>
      <div className="hda-frow__control">
        <Select
          id="screen-use"
          value={value}
          onChange={(event) => {
            const picked = event.target.value;
            const patch: Partial<PanelInfo> = picked === 'room'
              ? { use: 'room' }
              : { use: 'personal', user_id: picked.slice('personal:'.length) };
            void onSave(
              patch,
              (next) => (next.use === 'personal'
                ? t('admin.personal.screen.nowPersonal', { name: next.name, owner: nameOf(next.user_id) })
                : t('admin.personal.screen.nowRoom', { name: next.name })),
              { use: panel.use ?? 'room', user_id: panel.user_id ?? null },
            );
          }}
        >
          <option value="room">{t('admin.personal.use.room')}</option>
          {/* Someone kept from before, even before the accounts load. */}
          {panel.user_id && !accounts.some((account) => account.id === panel.user_id)
            ? <option value={`personal:${panel.user_id}`}>{t('admin.personal.screen.own', { name: panel.user_id })}</option>
            : null}
          {accounts.map((account) => (
            <option key={account.id} value={`personal:${account.id}`}>{t('admin.personal.screen.own', { name: account.name })}</option>
          ))}
        </Select>
        <p className="hda-frow__from">
          {panel.use === 'personal'
            ? t('admin.personal.screen.personalHint')
            : t('admin.personal.use.roomHint')}
        </p>
      </div>
    </div>
  );
}

function Overview({ panel, rooms, dashboards, boardName, roomBoard, themeRow, onSave, onReload, onPolicySaved, onFrameChanged }: {
  panel: PanelInfo;
  /** The screen's theme picker, under what it shows. */
  themeRow?: ReactNode;
  rooms: RoomInfo[];
  dashboards: DashboardSummary[];
  boardName: (id: string | null | undefined) => string | null;
  roomBoard: string | null;
  onSave: (patch: Partial<PanelInfo>, said: (next: PanelInfo) => string, before: Partial<PanelInfo>, expectBoard?: string | null) => Promise<void>;
  /** A setting saved through its own endpoint (a tablet's orientation): load the screen again. */
  onReload: () => void;
  onPolicySaved: () => void;
  onFrameChanged: (next: PanelInfo, said?: string) => void;
}) {
  const windowBoards = dashboards.filter(isWindowBoard);
  /** The board it shows, and where its editor opens: the room's tiles when it follows the room (#356). */
  const shows = panel.dashboard_id ?? roomBoard;
  const editShows = shows ? boardModeHash(shows, panel.dashboard_id && panel.dashboard_id !== roomBoard ? 'settings' : 'tiles') : null;
  const house = useHouseLanguage();
  const houseTextSize = useHouseTextSize();
  // Retired: a grid board in the list. One not in the list at all (made a
  // moment ago elsewhere, #386) is said by its id, never called retired.
  const listed = panel.dashboard_id ? dashboards.some((board) => board.id === panel.dashboard_id) : false;
  const retired = panel.dashboard_id && !windowBoards.some((board) => board.id === panel.dashboard_id) ? panel.dashboard_id : null;
  const roomName = (id: string | null | undefined) => rooms.find((room) => room.id === id)?.name ?? null;
  const boardOfRoom = (id: string | null | undefined) => rooms.find((room) => room.id === id)?.board_id ?? null;

  const personal = panel.use === 'personal';

  return (
    <>
      <div className="hda-form" role="group" aria-label={`${isolate(panel.name)} settings`}>
        {/* First: whether it is on, and a person's "on" holding the night (#104). */}
        <ScreenNowRow panel={panel} />
        {(panel.platform === 'android' || panel.platform === 'ios') && !panel.frame ? <UseRow panel={panel} onSave={onSave} /> : null}
        {personal ? null : <div className="hda-frow">
          <label className="hda-frow__label" htmlFor="screen-room">{t('admin.screen.list.col.room')}</label>
          <div className="hda-frow__control">
            <Select
              id="screen-room"
              value={panel.room_id ?? ''}
              onChange={(event) => {
                const room = event.target.value || null;
                void onSave(
                  { room_id: room },
                  (next) => {
                    const where = roomName(next.room_id);
                    const shows = boardName(next.dashboard_id ?? boardOfRoom(next.room_id));
                    return where
                      ? t('admin.screen.room.saved', { name: next.name, room: where, shows: shows ? 'yes' : 'no', board: shows ?? '' })
                      : t('admin.screen.room.savedNone', { name: next.name });
                  },
                  { room_id: panel.room_id ?? null },
                  panel.dashboard_id ?? boardOfRoom(room),
                );
              }}
            >
              <option value="">{t('admin.screen.list.noRoom')}</option>
              {rooms.map((room) => <option key={room.id} value={room.id}>{room.name}</option>)}
            </Select>
          </div>
        </div>}

        {personal ? null : panel.frame ? (
          <div className="hda-frow">
            <span className="hda-frow__label">{t('admin.screen.list.col.shows')}</span>
            <div className="hda-frow__control">
              <p className="m-0">{t('admin.frame.shows')}</p>
            </div>
          </div>
        ) : (
          <div className="hda-frow">
            <label className="hda-frow__label" htmlFor="screen-board">{t('admin.screen.list.col.shows')}</label>
            <div className="hda-frow__control">
              <Select
                id="screen-board"
                value={panel.dashboard_id ?? ''}
                onChange={(event) => {
                  const board = event.target.value || null;
                  void onSave(
                    { dashboard_id: board },
                    (next) => (board
                      ? t('admin.screen.board.saved', { name: next.name, board: boardName(board) ?? t('admin.screen.board.that') })
                      : t('admin.screen.board.savedRoom', { name: next.name })),
                    { dashboard_id: panel.dashboard_id ?? null },
                    board ?? roomBoard,
                  );
                }}
              >
                {/* No board of its own: its room's (rules/presence.py). Offered only
                    when the room has one: the server refuses a screen with nothing. */}
                <option value="" disabled={!roomBoard && !!panel.dashboard_id}>
                  {roomBoard ? t('admin.screen.board.roomOption', { board: boardName(roomBoard) ?? t('admin.screen.board.its') }) : t('admin.screen.board.noRoomBoard')}
                </option>
                {retired ? <option value={retired} disabled>{listed ? t('admin.screen.board.retired') : retired}</option> : null}
                {windowBoards.map((board) => (
                  <option key={board.id} value={board.id} disabled={!board.published}>
                    {board.published ? board.name : t('admin.screen.board.unpublished', { name: board.name })}
                  </option>
                ))}
              </Select>
              <p className="hda-frow__from">
                {panel.dashboard_id
                  ? t('admin.screen.board.from.own')
                  : roomBoard
                    ? t('admin.screen.board.from.room')
                    : t('admin.screen.board.from.none')}
                {panel.board?.reason ? ` ${capitalise(panel.board.reason)}.` : ''}
              </p>
              {/* The board this screen shows, edited in one place (#356): its room's
                  tiles and scenes first when it follows the room. */}
              {editShows ? (
                <div>
                  <a className="hda-btn hda-btn--sm" data-edit-shows="" href={editShows}>
                    <Pencil aria-hidden="true" />{t('admin.screen.board.edit')}
                  </a>
                </div>
              ) : null}
            </div>
          </div>
        )}

        {themeRow}

        <div className="hda-frow">
          <span className="hda-frow__label">{t('admin.screen.textSize.label')}</span>
          <div className="hda-frow__control">
            <Segmented<ScreenTextSize>
              label={t('admin.screen.textSize.label')}
              value={panel.text_size ?? 'house'}
              options={textSizes(houseTextSize)}
              onChange={(value) => {
                void onSave(
                  { text_size: value },
                  textSizeSaved,
                  { text_size: panel.text_size ?? 'house' },
                );
              }}
            />
            {(() => {
              const small = suggestsLargeText(panel, houseTextSize);
              return small ? (
                <div className="hda-note flex flex-wrap items-center gap-sm text-sm" data-suggest="large-text">
                  <span className="min-w-0 flex-[1_1_16rem]">{t('admin.screen.textSize.suggest', { width: small.width, height: small.height })}</span>
                  <Button size="sm" onClick={() => {
                    void onSave(
                      { text_size: 'large' },
                      textSizeSaved,
                      { text_size: panel.text_size ?? 'house' },
                    );
                  }}>{t('admin.screen.textSize.useLarge')}</Button>
                </div>
              ) : null;
            })()}
            <p className="hda-frow__from">
              {t('admin.screen.textSize.hint')}
            </p>
            <p className="hda-frow__from">
              {t('admin.screen.textSize.house')}{' '}
              <a className="hda-link" href="#/design/look/house-text-size">{t('admin.screen.textSize.houseLink')}</a>
            </p>
          </div>
        </div>

        <div className="hda-frow">
          <label className="hda-frow__label" htmlFor="screen-language">{t('admin.screen.language.label')}</label>
          <div className="hda-frow__control">
            <ScreenLanguage
              id="screen-language"
              value={panel.locale}
              house={house}
              onChange={(locale) => {
                void onSave(
                  { locale },
                  (next) => (next.locale
                    ? t('admin.screen.language.saved', { name: next.name, language: languageLabel(next.locale) })
                    : t('admin.screen.language.saved_house', { name: next.name })),
                  { locale: panel.locale ?? null },
                );
              }}
            />
            <p className="hda-frow__from" id="screen-language-hint">{t('admin.screen.language.hint')}</p>
          </div>
        </div>
        <RotationRow panel={panel} onSave={onSave} onChanged={onReload} />
        <div className="hda-frow">
          <label className="hda-frow__label" htmlFor="screen-home">{t('admin.screen.home.label')}</label>
          <div className="hda-frow__control">
            <Select
              id="screen-home"
              value={String(panel.home_after_s ?? HOME_AFTER_DEFAULT_S)}
              onChange={(event) => {
                const seconds = Number(event.target.value);
                void onSave(
                  { home_after_s: seconds },
                  (next) => (next.home_after_s
                    ? t('admin.screen.home.saved.after', { name: next.name, minutes: next.home_after_s / 60 })
                    : t('admin.screen.home.saved.never', { name: next.name })),
                  { home_after_s: panel.home_after_s ?? HOME_AFTER_DEFAULT_S },
                );
              }}
            >
              {homeChoices(panel.home_after_s).map((seconds) => (
                <option key={seconds} value={seconds}>{homeChoiceWord(seconds)}</option>
              ))}
            </Select>
            <p className="hda-frow__from">{t('admin.screen.home.hint')}</p>
          </div>
        </div>

        <StayOpenRow panel={panel} onSave={onSave} />
        {/* Now Playing (#202): a wall's or a tablet's card; a phone has its mini player, a Frame no board. */}
        {personal || panel.frame ? null : <NowPlayingRow panel={panel} onSave={onSave} />}
        {/* Its sound in other rooms (#265): only where the feature is on and the screen can. */}
        <SoundInRoomsRow panel={panel} onSave={onSave} />
        {panel.use === 'personal' ? null : <PhotosFromRow panel={panel} rooms={rooms} onSave={onSave} />}
        {panel.use === 'personal' ? null : <PhotoOffsetRow panel={panel} rooms={rooms} onSave={onSave} />}
      </div>

      {/* When it rests (its screensaver), night and waking: one form, saved
          together. A Frame's own form sets these, so it has no second one. */}
      {panel.frame ? null : (
        <>
          <h2 className="hda-h2">{t('admin.screen.rest.title')}</h2>
          <ScreenPolicyEditor panel={panel} onClose={() => undefined} onSaved={onPolicySaved} />
        </>
      )}
      <FrameSection panel={panel} onChanged={onFrameChanged} />
      {panel.use === 'personal' ? null : <ShowPhotoNow panel={panel} />}
    </>
  );
}

function DeviceTab({ panel, onChanged }: { panel: PanelInfo; onChanged: () => void }) {
  const [installing, setInstalling] = useState(false);
  const fully = (panel.kind ?? 'agent') === 'fully';
  const tablet = panel.platform === 'android';
  if (panel.platform === 'ios') {
    // The iPhone and iPad app (ios-app/, in development): set up on the device itself, so
    // nothing here installs it, and nothing of a Pi's applies (its agent's
    // update, its touchscreen, its sound, video on the screen).
    return (
      <>
        <h2 className="hda-sr-only">{t('admin.screen.tab.device')}</h2>
        <p className="m-0 max-w-(--measure) text-sm text-ink-2">{t('admin.screen.iosApp.note', { device: panel.form === 'phone' ? 'iPhone' : 'iPad' })}</p>
        <DeviceHealth panel={panel} />
        <PanelConsole panel={panel} onClose={() => undefined} hideAudio />
      </>
    );
  }
  if (panel.kind === 'kiosk') {
    return (
      <>
        <h2 className="hda-sr-only">{t('admin.screen.tab.device')}</h2>
        <AdoptedDevice panel={panel} onChanged={onChanged} />
        <DeviceHealth panel={panel} />
      </>
    );
  }
  return (
    <>
      {/* The tab's own heading, so the sections below (h3) sit under one. */}
      <h2 className="hda-sr-only">{t('admin.screen.tab.device')}</h2>
      <div className="hda-row flex-wrap gap-sm">
        <Button onClick={() => setInstalling((open) => !open)} aria-expanded={installing}>
          {t('admin.screen.install.action', { kind: fully ? 'fully' : tablet ? 'tablet' : panel.health?.agent_version ? 'reinstall' : 'install' })}
        </Button>
      </div>
      {!fully && !tablet ? <ScreenSoftwareLine panelId={panel.id} /> : null}
      <DeviceHealth panel={panel} />
      {panel.use === 'personal' ? null : <IgnoreTouch panel={panel} onChanged={onChanged} />}
      {panel.use === 'personal' ? null : <OwnDevice panel={panel} onChanged={onChanged} />}
      {!fully && !tablet && panel.use !== 'personal' ? (
        <Suspense fallback={null}><ScreenSound panel={panel} /></Suspense>
      ) : null}
      {(panel.kind ?? 'agent') === 'agent' && !tablet && panel.use !== 'personal' ? (
        <Suspense fallback={null}><ScreenSupport panel={panel} /></Suspense>
      ) : null}
      {/* Video on the screen itself (#234): a wall's, never a tablet's or a phone's. */}
      {panel.use === 'personal' || fully || tablet ? null : <WallWatch panel={panel} onChanged={onChanged} />}
      {installing ? (
        fully || tablet
          ? <TabletSetup panel={panel} onClose={() => { setInstalling(false); onChanged(); }} />
          : <PiSetup panel={panel} onClose={() => setInstalling(false)} onInstalled={onChanged} />
      ) : null}
      <PanelConsole panel={panel} onClose={() => undefined} hideAudio />
    </>
  );
}

/** A screen run by another kiosk app (#51): which, and the way to the Homeframe app. */
function AdoptedDevice({ panel, onChanged }: { panel: PanelInfo; onChanged?: () => void }) {
  const app = kioskAppName(panel);
  const android = panel.kiosk_app !== 'touchkio';
  return (
    <div className="grid gap-xs">
      <h3 className="hda-h3">{t('admin.kiosk.device.title', { app })}</h3>
      <p className="m-0 max-w-(--measure) text-sm text-ink-2">
        {t('admin.kiosk.device.body', { app })}{' '}
        {android ? t('admin.kiosk.switch.android') : t('admin.kiosk.switch.pi')}{' '}
        {panel.kiosk_app ? (
          <HelpLink article={KIOSK_APP_HELP[panel.kiosk_app]}>{t('admin.kiosk.help', { app })}</HelpLink>
        ) : null}
      </p>
      <RungStrip rungs={rungsFor(panel)} />
      <HandledByApp panel={panel} />
      {panel.kiosk_app === 'kiosk_satellite' ? <SatelliteRemote panel={panel} /> : null}
      {isRestTablet(panel) ? <RestTablet panel={panel} onChanged={onChanged} /> : null}
      <RestBrightnessNote panel={panel} />
    </div>
  );
}

/**
 * The basic view's Home Screen icon on an old iPad (#271, backend
 * panels/home_link.py): paired by its first opening, with a key of its own
 * that ends with the screen's. Shown and signed out here like the screen's token.
 */
function HomeIcon({ panel, onChanged }: { panel: PanelInfo; onChanged: () => void }) {
  const { status, run } = useAction();
  const icon = panel.home_icon;
  if (!icon) return null;
  const opened = since(icon.last_seen);
  return (
    <div data-home-icon="" className="grid gap-sm">
      <p className="hda-object__kind">
        {t('admin.screen.homeIcon.paired', { when: icon.created_at ? new Date(icon.created_at).toLocaleDateString() : '' })}
        {opened ? ` ${t('admin.screen.homeIcon.opened', { ago: opened })}` : ''}
      </p>
      <div className="hda-row flex-wrap gap-sm">
        <Button variant="danger" onClick={async () => {
          if (!(await confirmDialog({
            title: t('admin.screen.homeIcon.confirmTitle', { name: panel.name }),
            body: t('admin.screen.homeIcon.confirmBody'),
            action: t('admin.screen.homeIcon.action'),
          }))) return;
          run(t('admin.screen.homeIcon.busy'), async () => {
            await api.forgetHomeIcon(panel.id);
            onChanged();
            return t('admin.screen.homeIcon.done', { name: panel.name });
          });
        }}>{t('admin.screen.homeIcon.action')}</Button>
      </div>
      <Status status={status} />
    </div>
  );
}

function Diagnostics({ panel, onChanged }: { panel: PanelInfo; onChanged: () => void }) {
  const [issued, setIssued] = useState<Issued | null>(null);
  const { status, run } = useAction();
  const fully = (panel.kind ?? 'agent') === 'fully';
  const fps = panel.health?.fps ?? panel.fps;
  const memory = panel.health?.memory_mb ?? panel.memory_mb;
  return (
    <div data-diagnostics="" className="grid gap-md">
      <dl className="hda-facts">
        <dt>{t('admin.screen.facts.id')}</dt><dd><Id>{panel.id}</Id></dd>
        {fully && panel.fully_host ? <><dt>{t('admin.screen.facts.fully')}</dt><dd><Id>{panel.fully_host}</Id></dd></> : null}
        {panel.kind === 'kiosk' && panel.kiosk_ref ? (
          <><dt>{t('admin.kiosk.device.ref', { app: kioskAppName(panel) })}</dt><dd><Id>{panel.kiosk_ref}</Id></dd></>
        ) : null}
        {typeof fps === 'number' ? <><dt>{t('admin.screen.facts.fps')}</dt><dd>{Math.round(fps)}</dd></> : null}
        {typeof memory === 'number' ? <><dt>{t('admin.screen.facts.memory')}</dt><dd>{t('admin.screen.facts.mb', { mb: Math.round(memory) })}</dd></> : null}
        <dt>{panel.platform === 'android' || panel.platform === 'ios' ? t('admin.screen.facts.app') : t('admin.screen.facts.agent')}</dt><dd>{panel.health?.agent_version ? <Id>{panel.health.agent_version}</Id> : t('admin.screen.facts.none')}</dd>
      </dl>
      {/* What it reports over time lives on one page for every screen (#358). */}
      <p className="hda-field__hint m-0">
        {t('admin.screen.diagnostics.health')}{' '}
        <a className="hda-link" href="#/screens/health">{t('admin.screen.diagnostics.healthLink')}</a>
      </p>
      <div className="hda-row flex-wrap gap-sm">
        <Button onClick={async () => {
          if (!(await confirmDialog({
            title: t('admin.screen.token.new.title', { name: panel.name }),
            body: t('admin.screen.token.new.body'),
            action: t('admin.screen.token.new.action'),
          }))) return;
          run(t('admin.screen.token.new.busy'), async () => {
            const result = await api.rotatePanelToken(panel.id);
            setIssued({ id: panel.id, token: result.token, url: result.kiosk_url, note: result.note });
            onChanged();
            return t('admin.screen.token.new.done', { name: panel.name });
          });
        }}>{t('admin.screen.token.new.button')}</Button>
        {panel.has_token ? (
          <Button variant="danger" onClick={async () => {
            if (!(await confirmDialog({
              title: t('admin.screen.token.revoke.title', { name: panel.name }),
              body: t('admin.screen.token.revoke.body'),
              action: t('admin.screen.token.revoke.action'),
            }))) return;
            run(t('admin.screen.token.revoke.busy'), async () => {
              await api.revokePanelToken(panel.id);
              onChanged();
              return t('admin.screen.token.revoke.done', { name: panel.name });
            });
          }}>{t('admin.screen.token.revoke.action')}</Button>
        ) : null}
      </div>
      {issued ? <TokenReveal issued={issued} onDone={() => setIssued(null)} /> : null}
      <HomeIcon panel={panel} onChanged={onChanged} />
      <Status status={status} />
    </div>
  );
}
