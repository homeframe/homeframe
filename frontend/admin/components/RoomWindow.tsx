/**
 * A room's tiles and scenes: what its screens show at rest and in use (api/window.py).
 *
 * The candidates come from Home Assistant: the room's lights, blinds, speaker,
 * TV, climate, fans, timers and the house's cameras, and any other device a
 * household picks from the list (a sensor, a switch, a lock, an appliance, a
 * plug's power, a vacuum, an alarm: src/core/device-tiles.js). This picks up
 * to four pages of six, orders and names them, chooses the room's scenes, and publishes — then, if
 * asked, puts the room's panels on it. A board template (kitchen, bedroom,
 * hallway, kids' room, guest) is a starting point: it picks from this room's
 * own candidates and sets a few of the window's settings when published. A new room in HA is a new window here,
 * not a change to anybody's script.
 */

import { Fragment, useEffect, useRef, useState, type MutableRefObject } from 'react';

import { api, ApiError, type BoardTemplate, type RoomWindowPlan, type RoomWindowPreview, type WindowCandidate } from '../api';
import { Button, Check, ChipButton, Empty, EmptyState, Field, Input, Note, Select, Status, Table } from './ui/ad';
import { useUnsaved } from '../hooks/useUnsavedGuard';
import { BOARD_TILES, WALL_ROW } from '../../src/core/arrange.js';
import { LINK_URL_MAX, linkUrlProblem } from '../../src/core/custom-links.js';
import { DEVICE_DOMAINS, kindsFor } from '../../src/core/device-tiles.js';
import { isolate } from '../../src/core/format.js';
import { t } from '../../src/core/i18n.js';
import { EntityPicker } from './EntityPicker';
import { DevicePreview, StageStrip, type Stage } from './ui/DevicePreview';
import { isOn, useFeatures } from './features/useFeatures';

/** `kind`, `kinds`: a device picked from the list (`device:<entity>`), the kind of
 *  tile it is and the ones it could be. `open`, `path`, `icon`, `statusEntity`,
 *  `url`: an `open` tile, its own state and its outside page (null: none). */
type Pick = {
  key: string; label: string; kind?: string; kinds?: string[]; open?: boolean;
  path?: string; icon?: string; statusEntity?: string; url?: string | null;
};

/** A candidate as a pick: an `open` tile keeps its own state and outside page. */
function pickOfCandidate(c: WindowCandidate): Pick {
  const pick: Pick = { key: c.key, label: c.label };
  if (c.kind === 'open') {
    pick.kind = 'open';
    pick.open = true;
    pick.url = typeof c.url === 'string' ? c.url : null;
    if (typeof c.path === 'string') pick.path = c.path;
    if (typeof c.icon === 'string') pick.icon = c.icon;
    if (typeof c.status_entity === 'string') pick.statusEntity = c.status_entity;
  }
  return pick;
}
type Feedback = { tone: 'busy' | 'ok' | 'error'; message: string } | null;

/** A board holds pages of the room's row (core/arrange.js): six to a page, four pages at most. */
const MAX_TILES = BOARD_TILES;
const DEVICE = 'device:';
/** A tile kind in the household's words: the room's own kinds here, the rest Arrange mode's. */
const kindWords = (kind: string | undefined) => KIND_NAMES[kind ?? ''] ?? t(`admin.arrange.kind.${kind ?? 'entity'}`);
const KIND_NAMES: Record<string, string> = {
  light: 'Lights', cover: 'Blinds', media: 'Speaker / TV', climate: 'Climate', fan: 'Fan',
  timer: 'Timer', camera: 'Camera', pets: 'Pets',
};

/** The room's pick as the editor holds it: a device's tile with its kind, and the kinds it could be. */
function picksOf(plan: RoomWindowPlan): Pick[] {
  const byKey = new Map(plan.candidates.map((c) => [c.key, c]));
  return plan.pick.tiles.map((tile) => {
    const candidate = byKey.get(tile.key);
    const pick: Pick = { key: tile.key, label: tile.label ?? candidate?.label ?? tile.key };
    if (tile.key.startsWith(DEVICE) && candidate) {
      pick.kind = candidate.kind;
      pick.kinds = candidate.kinds?.length ? candidate.kinds : [candidate.kind];
    }
    if (candidate?.kind === 'open' || tile.path !== undefined || tile.status_entity !== undefined || tile.url !== undefined) {
      pick.kind = 'open';
      pick.open = true;
      pick.url = typeof tile.url === 'string' ? tile.url : (typeof candidate?.url === 'string' ? candidate.url : null);
      const path = tile.path ?? candidate?.path;
      const icon = tile.icon ?? candidate?.icon;
      const status = tile.status_entity ?? candidate?.status_entity;
      if (typeof path === 'string') pick.path = path;
      if (typeof icon === 'string') pick.icon = icon;
      if (typeof status === 'string') pick.statusEntity = status;
    }
    return pick;
  });
}

/**
 * What one of the room's screens shows now, by the one rule the server serves
 * it by (its own pick, else the room's board): `board`, not its own
 * `dashboard_id`, which is empty for a screen that follows its room.
 */
export function panelShows(panel: RoomWindowPlan['panels'][number], boardId: string): string {
  const shown = panel.board !== undefined ? panel.board : panel.dashboard_id;
  if (shown === boardId) return t('admin.roomWindow.shows.this');
  return t(shown ? 'admin.roomWindow.shows.other' : 'admin.roomWindow.shows.nothing');
}

/** The pick as the server takes it: a device's tile says its kind, an open
 *  tile its own state and outside page (null removes it). */
const tilesOf = (picks: Pick[]) => picks.map(({ key, label, kind, open, url, path, icon, statusEntity }) => {
  if (key.startsWith(DEVICE)) return { key, label, kind };
  if (open || url !== undefined) {
    return {
      key, label,
      ...(path !== undefined ? { path } : {}),
      ...(icon !== undefined ? { icon } : {}),
      ...(statusEntity !== undefined ? { status_entity: statusEntity } : {}),
      url,
    };
  }
  return { key, label };
});

function describe(candidate: WindowCandidate | undefined): string {
  if (!candidate) return '';
  if (candidate.camera) return 'Camera';
  const members = candidate.entities?.length ?? 0;
  return [members > 1 ? `${members} lights together` : '', candidate.tv_room ? 'with the TV remote' : '']
    .filter(Boolean).join(' · ');
}

export function RoomWindow({ roomId, onDirty, onPublished, publishRef, startTemplate }: {
  roomId: string;
  /** Start the pick from this template once the room is read (Design → Templates → Use, #393). */
  startTemplate?: string;
  /** Inside the board's editor (#356): told when the tiles are published, and no button over to it. */
  onPublished?: () => void;
  /** Whether there are picks not yet published, so closing can ask first. */
  onDirty?: (dirty: boolean) => void;
  /** Inside the board's editor: its own Publish publishes the picks not yet published
   *  (a tile added here and the header's Publish pressed left the screens without it). */
  publishRef?: MutableRefObject<(() => Promise<void>) | null>;
}) {
  const [plan, setPlan] = useState<RoomWindowPlan | null>(null);
  const [picks, setPicks] = useState<Pick[]>([]);
  const [scenes, setScenes] = useState<string[]>([]);
  const [assign, setAssign] = useState(true);
  const [status, setStatus] = useState<Feedback>(null);
  const [saving, setSaving] = useState(false);
  const [tried, setTried] = useState(false);
  const catalog = useFeatures();
  const linksOn = isOn(catalog, 'custom_links');
  const [templates, setTemplates] = useState<BoardTemplate[]>([]);
  /** The template the current pick came from; its settings go with the publish. */
  const [template, setTemplate] = useState<string | null>(null);
  /** The preview's stage (#332): the board at any hour, as in the board editor. */
  const [stage, setStage] = useState<Stage>('day');
  useEffect(() => {
    api.windowTemplates().then(({ templates: list }) => setTemplates(list)).catch(() => undefined);
  }, []);

  /** Whether `startTemplate` was applied: once, not again after a publish. */
  const startedFrom = useRef(false);

  async function startFrom(id: string) {
    try {
      const next = await api.roomWindow(roomId, id);
      setPicks(picksOf(next));
      setScenes(next.pick.scenes);
      setTemplate(id);
      setStatus(null);
    } catch (error) {
      setStatus({ tone: 'error', message: (error as ApiError).message });
    }
  }

  /** Bumped after a publish: the plan is read again, so what the board holds
   *  now (and what it no longer offers) is the server's word, not a guess. */
  const [read, setRead] = useState(0);
  useEffect(() => {
    let live = true;
    api.roomWindow(roomId)
      .then((next) => {
        if (!live) return;
        setPlan(next);
        setPicks(picksOf(next));
        setScenes(next.pick.scenes);
        setTemplate(null);
        setAssign(next.panels.some((p) => p.dashboard_id !== next.board_id));
        if (startTemplate && !startedFrom.current) {
          startedFrom.current = true;
          void startFrom(startTemplate);
        }
      })
      .catch((error) => live && setStatus({ tone: 'error', message: (error as ApiError).message }));
    return () => { live = false; };
    // startTemplate is read once, on the first read (startedFrom).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [roomId, read]);

  const said = (list: Pick[]) => JSON.stringify(list.map(({ key, label, kind, url, path, icon, statusEntity }) => [
    key, label, kind ?? null, url ?? null, path ?? null, icon ?? null, statusEntity ?? null,
  ]));
  const urlProblemOf = (pick: Pick) => (pick.open && typeof pick.url === 'string' ? linkUrlProblem(pick.url) : null);
  const dirty = plan !== null && (
    said(picks) !== said(picksOf(plan))
    || JSON.stringify(scenes) !== JSON.stringify(plan.pick.scenes)
  );
  useEffect(() => onDirty?.(dirty), [dirty, onDirty]);
  useUnsaved(dirty, t('admin.roomWindow.unsaved'));

  /* The preview of picks not published yet (#332): the board as Publish would make
     it, composed by the server and saved nowhere, drawn in the frame's draft. A
     pick Publish would refuse keeps the last good preview; Publish says why. */
  const [unpublished, setUnpublished] = useState<RoomWindowPreview | null>(null);
  useEffect(() => {
    if (!dirty || !plan?.exists) {
      setUnpublished(null);
      return undefined;
    }
    let live = true;
    const timer = setTimeout(async () => {
      try {
        const view = await api.previewRoomWindow(roomId, { tiles: tilesOf(picks), scenes, ...(template ? { template } : {}) });
        if (live) setUnpublished(view);
      } catch {
        // Refused or unreachable: the last good preview stays.
      }
    }, 400);
    return () => { live = false; clearTimeout(timer); };
  }, [dirty, plan?.exists, roomId, picks, scenes, template]);

  if (!plan) return <Status status={status ?? { tone: 'busy', message: 'Reading Home Assistant…' }} />;

  const byKey = new Map(plan.candidates.map((c) => [c.key, c]));
  const unpicked = plan.candidates.filter((c) => !picks.some((p) => p.key === c.key));

  /** A new open tile on the board: its name and address are filled in below. */
  const addOpenTile = () => setPicks((current) => {
    if (current.length >= MAX_TILES) return current;
    let n = 1;
    while (current.some((pick) => pick.key === `open:${n}`)) n += 1;
    return [...current, {
      key: `open:${n}`,
      label: t('admin.roomWindow.newOpenTile'),
      kind: 'open',
      open: true,
      url: '',
    }];
  });

  const move = (index: number, by: number) => setPicks((current) => {
    const next = [...current];
    const [item] = next.splice(index, 1);
    if (!item) return current;
    next.splice(Math.max(0, Math.min(next.length, index + by)), 0, item);
    return next;
  });

  async function publish() {
    if (picks.some((pick) => urlProblemOf(pick))) {
      setTried(true);
      setStatus({ tone: 'error', message: t('admin.roomWindow.fixTiles') });
      return;
    }
    setSaving(true);
    setStatus({ tone: 'busy', message: 'Publishing…' });
    try {
      const out = await api.publishRoomWindow(roomId, { tiles: tilesOf(picks), scenes, assign, ...(template ? { template } : {}) });
      setStatus({
        tone: 'ok',
        message: `${plan ? isolate(plan.room.name) : 'The room'}'s board is published.`
          + (out.assigned.length
            ? ` ${out.assigned.map((id) => plan?.panels.find((p) => p.id === id)?.name ?? id).join(', ')} ${out.assigned.length === 1 ? 'shows' : 'show'} it now.`
            : ''),
      });
      setRead((n) => n + 1);
      onPublished?.();
    } catch (error) {
      setStatus({ tone: 'error', message: (error as ApiError).message });
    } finally {
      setSaving(false);
    }
  }

  if (publishRef) publishRef.current = dirty && picks.length > 0 ? publish : null;

  return (
    <div className="grid items-start gap-lg min-[1100px]:grid-cols-[minmax(0,1fr)_minmax(18rem,26rem)]">
    <div className="flex min-w-0 flex-col gap-sm">
      <Note>
        {plan.exists
          ? `${isolate(plan.room.name)}'s board, as it is now.`
          : `${isolate(plan.room.name)} has no board yet. These are suggestions from what Home Assistant has in the room.`}
      </Note>

      {templates.length > 0 && (
        <div className="flex flex-wrap items-center gap-2xs">
          <span className="hda-dim hda-small">What is this screen for?</span>
          {templates.map((entry) => (
            <ChipButton
              key={entry.id}
              tone={(template ?? plan.job) === entry.id ? 'accent' : 'idle'}
              pressed={(template ?? plan.job) === entry.id}
              title={entry.description}
              onClick={() => void startFrom(entry.id)}
            >
              <bdi>{entry.name}</bdi>
              {entry.id === plan.job && !template ? ' (now)' : ''}
              {entry.id === plan.suggested_template && !plan.job ? ' (suggested)' : ''}
            </ChipButton>
          ))}
        </div>
      )}
      {template && (
        <Note>
          {templates.find((entry) => entry.id === template)?.description} Publishing gives the screen
          this job: its menu, its face, what it shows at rest and at night.
        </Note>
      )}

      {plan.unmatched.length > 0 && (
        <Note tone="alert">
          On the board now but not offered by Home Assistant, so publishing drops them: {plan.unmatched.map(isolate).join(', ')}.
        </Note>
      )}

      <h4 className="mt-xs mb-0 font-semibold">{t('admin.roomWindow.tiles', { count: picks.length, max: MAX_TILES })}</h4>
      {picks.length === 0 ? (unpicked.length > 0 ? (
        <EmptyState
          title="No tiles yet"
          action={<Button variant="primary" onClick={() => { const first = document.querySelector<HTMLElement>('#room-window-choices button'); first?.scrollIntoView?.({ block: 'center' }); first?.focus(); }}>Choose tiles</Button>}
        >
          Tiles are what this room's screens show. Pick some from the list below.
        </EmptyState>
      ) : <Empty nothingToDo>No tiles, and Home Assistant offers none for this room.</Empty>) : (
        <Table>
          <tbody>
            {picks.map((pick, index) => (
              <Fragment key={pick.key}>
              {picks.length > WALL_ROW && index % WALL_ROW === 0 && (
                <tr>
                  <th colSpan={3} scope="rowgroup" className="text-start text-sm font-semibold">
                    {t('admin.roomWindow.page', { n: index / WALL_ROW + 1 })}
                  </th>
                </tr>
              )}
              <tr>
                <td>
                  <Input
                    size="sm"
                    aria-label={`Label for ${pick.key}`}
                    value={pick.label}
                    onChange={(event) => {
                      const label = event.target.value;
                      setPicks((current) => current.map((p, at) => (at === index ? { ...p, label } : p)));
                    }}
                  />
                  {pick.open && linksOn ? (
                    <div className="mt-2xs grid gap-2xs">
                      <Check
                        label={t('admin.roomWindow.outsidePage')}
                        checked={pick.url != null}
                        onChange={(event) => {
                          const url = event.target.checked ? '' : null;
                          setPicks((current) => current.map((p, at) => (at === index ? { ...p, url } : p)));
                        }}
                      />
                      {pick.url != null ? (
                        <Field
                          label={t('admin.roomWindow.outsidePageAddress', { label: isolate(pick.label) })}
                          error={tried && urlProblemOf(pick) ? t(`admin.customLinks.bad.${urlProblemOf(pick)}`) : undefined}
                        >
                          <Input
                            mono
                            type="url"
                            inputMode="url"
                            autoCapitalize="off"
                            spellCheck={false}
                            dir="ltr"
                            value={pick.url}
                            maxLength={LINK_URL_MAX}
                            placeholder="https://"
                            onChange={(event) => {
                              const url = event.target.value;
                              setPicks((current) => current.map((p, at) => (at === index ? { ...p, url } : p)));
                            }}
                          />
                        </Field>
                      ) : null}
                    </div>
                  ) : null}
                </td>
                <td className="hda-dim hda-small">
                  {(pick.kinds?.length ?? 0) > 1 ? (
                    <Select
                      aria-label={t('admin.roomWindow.kindFor', { label: isolate(pick.label) })}
                      value={pick.kind}
                      onChange={(event) => {
                        const kind = event.target.value;
                        setPicks((current) => current.map((p, at) => (at === index ? { ...p, kind } : p)));
                      }}
                    >
                      {pick.kinds!.map((kind) => <option key={kind} value={kind}>{kindWords(kind)}</option>)}
                    </Select>
                  ) : (
                    <>{kindWords(pick.kind ?? byKey.get(pick.key)?.kind)}{describe(byKey.get(pick.key)) ? ` · ${describe(byKey.get(pick.key))}` : ''}</>
                  )}
                </td>
                <td>
                  <div className="hda-table__actions">
                    <Button size="tiny" icon variant="quiet" disabled={index === 0} aria-label="Move up" onClick={() => move(index, -1)}>↑</Button>
                    <Button size="tiny" icon variant="quiet" disabled={index === picks.length - 1} aria-label="Move down" onClick={() => move(index, 1)}>↓</Button>
                    <Button size="tiny" variant="quiet" onClick={() => setPicks((current) => current.filter((_, at) => at !== index))}>Remove</Button>
                  </div>
                </td>
              </tr>
              </Fragment>
            ))}
          </tbody>
        </Table>
      )}
      {picks.length > WALL_ROW && <Note>{t('admin.roomWindow.pagesHint', { perPage: WALL_ROW })}</Note>}
      {unpicked.length > 0 && (
        <div id="room-window-choices" className="flex flex-wrap gap-2xs">
          {unpicked.map((c) => (
            <ChipButton
              key={c.key}
              disabled={picks.length >= MAX_TILES}
              title={describe(c)}
              onClick={() => setPicks((current) => [...current, pickOfCandidate(c)])}
            >
              + <bdi>{c.label}</bdi>
            </ChipButton>
          ))}
        </div>
      )}

      <div className="grid gap-2xs">
        <EntityPicker
          label={t('admin.roomWindow.addDevice')}
          value={null}
          allowClear={false}
          domains={DEVICE_DOMAINS}
          area={roomId}
          onChoose={(entity) => {
            if (!entity || picks.length >= MAX_TILES) return;
            const key = `${DEVICE}${entity.entity_id}`;
            const kinds = kindsFor({ domain: entity.domain, device_class: entity.device_class, unit: entity.unit_of_measurement }) as string[];
            if (!kinds.length) return;
            setPicks((current) => (current.some((p) => p.key === key) ? current
              : [...current, { key, label: entity.name || entity.entity_id, kind: kinds[0], kinds }]));
          }}
          onChange={() => undefined}
        />
        <span className="hda-dim hda-small">{t('admin.roomWindow.addDeviceHint')}</span>
      </div>

      {linksOn && (
        <div className="grid gap-2xs">
          <div>
            <Button onClick={addOpenTile} disabled={picks.length >= MAX_TILES}>
              {t('admin.roomWindow.addOpenTile')}
            </Button>
          </div>
          <span className="hda-dim hda-small">{t('admin.roomWindow.addOpenTileHint')}</span>
        </div>
      )}

      <h4 className="mt-xs mb-0 font-semibold">Scenes</h4>
      {plan.scenes.length === 0 ? <Empty nothingToDo>This room has no scenes in Home Assistant.</Empty> : (
        <div className="flex flex-wrap gap-2xs">
          {plan.scenes.map((s) => (
            <ChipButton
              key={s.entity}
              tone={scenes.includes(s.entity) ? 'accent' : 'idle'}
              pressed={scenes.includes(s.entity)}
              onClick={() => setScenes((current) => (current.includes(s.entity)
                ? current.filter((x) => x !== s.entity) : [...current, s.entity]))}
            >
              <bdi>{s.label}</bdi>
            </ChipButton>
          ))}
        </div>
      )}

      <h4 className="mt-xs mb-0 font-semibold">Screens in this room</h4>
      {plan.panels.length === 0 ? <EmptyState
          title="No screen is in this room yet"
          action={<a className="hda-btn hda-btn--primary" href="#/screens">Open Screens</a>}
        >
          Set a screen's room under Screens and it shows up here.
        </EmptyState> : (
        <ul className="m-0 ps-[1.2em]">
          {plan.panels.map((p) => (
            <li key={p.id}><bdi>{p.name}</bdi> <span className="hda-dim hda-small">{panelShows(p, plan.board_id)}</span></li>
          ))}
        </ul>
      )}
      {plan.panels.length > 0 && (
        <Check label="Make it this room’s board (its screens follow it)" checked={assign} onChange={(event) => setAssign(event.target.checked)} />
      )}

      <div className="flex gap-xs">
        <Button onClick={publish} state={saving ? 'loading' : 'idle'} disabled={saving || picks.length === 0}>
          {plan.exists ? 'Publish changes' : 'Create and publish'}
        </Button>
      </div>
      <Status status={status} />
    </div>
      {/* The board beside its tiles (#332), as the board editor shows it, and
          one button over to it for everything else about the board. */}
      {plan.exists ? (
        <aside className="grid min-w-0 content-start gap-xs" aria-label={t('admin.roomWindow.preview.label')} data-room-preview="">
          <DevicePreview
            key={`room-preview-${read}`}
            boardId={plan.board_id}
            kind="wall"
            stage={stage}
            title={t(unpublished ? 'admin.roomWindow.preview.changesTitle' : 'admin.roomWindow.preview.title', { name: plan.room.name })}
            {...(unpublished ? {
              query: { draft: '1', arrange: 'draft' },
              arrange: unpublished.arrange,
              namedPages: unpublished.named_pages,
              window: unpublished.window,
              windowEntities: unpublished.entity_ids,
            } : {})}
          />
          <StageStrip value={stage} onChange={setStage} label={t('admin.roomWindow.preview.stage', { name: plan.room.name })} />
          <p className="hda-apply m-0">{t(unpublished ? 'admin.roomWindow.preview.changes' : dirty ? 'admin.roomWindow.preview.unpublished' : 'admin.roomWindow.preview.hint')}</p>
          {onPublished ? null : (
            <div>
              <a className="hda-btn hda-btn--sm" href={`#/design/board/${encodeURIComponent(plan.board_id)}`} data-to-design="">
                {t('admin.roomWindow.preview.toDesign')}
              </a>
            </div>
          )}
        </aside>
      ) : null}
    </div>
  );
}
