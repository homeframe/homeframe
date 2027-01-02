/**
 * Screens → E-ink: the e-paper displays, adding one, and what each would show.
 *
 * Two ways a display joins (docs/E-INK.md):
 *
 * - A TRMNL-firmware display is pointed at this server in its own Wi-Fi setup,
 *   registers itself and shows a six-letter code; typing the code here adds it.
 *   Nothing on the network can add itself.
 * - An ESPHome board is added here: the server makes its key (shown once) and
 *   its config, which is copied into Home Assistant's ESPHome add-on. Nothing
 *   is pushed to a device from this page.
 *
 * - A Kindle or a Kobo running a TRMNL client is added here too (eink/Reader.tsx):
 *   its key and this server's address go into the client's own config files.
 *
 * Each display draws the same house its room's wall shows (the room's board),
 * at its own size and grays; the preview is that picture, drawn now.
 */

import { goTo } from '../lib/utils';
import { useCallback, useEffect, useState } from 'react';

import { api, ApiError, type DashboardSummary, type RoomInfo } from '../api';
import {
  displayPreviewUrl,
  previewUrl,
  type EinkDisplay,
  type EinkKeyed,
  type EinkLayout,
  type EinkListing,
  type EinkModelId,
  type EinkReaderKeyed,
  type EinkRefresh,
} from '../api/eink';
import { AddReader, ReaderReveal, ReaderTurn } from './eink/Reader';
import { Section } from './Shell';
import { Button, Check, Chip, Empty, EmptyState, Field, Input, Note, Select, Status, Textarea, Skeleton } from './ui/ad';
import { confirmDialog } from './ui/confirm';
import { Copyable } from './ui/Copyable';
import { formatRelative, isolate } from '../../src/core/format.js';
import { withBase } from '../lib/base';
import { useServerOrigin } from '../lib/serverOrigin';
import { ScreenLanguage, useHouseLanguage } from './ScreenLanguage';
import { t } from '../../src/core/i18n.js';

type Feedback = { tone: 'ok' | 'error' | 'busy'; message: string } | null;

const said = (cause: unknown) =>
  cause instanceof ApiError ? cause.message : String(cause instanceof Error ? cause.message : cause);

/** "15 min", "1 h 30 min", "45 s": how long a display sleeps. */
export function interval(seconds: number | null): string {
  if (seconds === null) return '—';
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${hours} h ${rest} min` : `${hours} h`;
}

function RoomBoard({ rooms, boards, room, board, onRoom, onBoard }: {
  rooms: RoomInfo[];
  boards: DashboardSummary[];
  room: string;
  board: string;
  onRoom: (value: string) => void;
  onBoard: (value: string) => void;
}) {
  return (
    <>
      <Field label={t('admin.eink.room.label')} hint={t('admin.eink.room.hint')}>
        <Select value={room} onChange={(event) => onRoom(event.target.value)}>
          <option value="">{t('admin.eink.room.none')}</option>
          {rooms.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
        </Select>
      </Field>
      <Field label={t('admin.eink.board.label')} hint={t('admin.eink.board.hint')}>
        <Select value={board} onChange={(event) => onBoard(event.target.value)}>
          <option value="">{t('admin.eink.board.rooms')}</option>
          {boards.filter((b) => b.published).map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
        </Select>
      </Field>
    </>
  );
}


/** The key and config of an ESPHome display, the one time the key is shown. */
function KeyReveal({ keyed, onDone }: { keyed: EinkKeyed; onDone: () => void }) {
  return (
    <Section id="eink-key" title={t('admin.eink.key.title', { name: isolate(keyed.display.name) })}
      hint={t('admin.eink.key.hint')}>
      <Copyable label={t('admin.eink.key.secrets')} text={keyed.secrets} rows={2} />
      <Copyable label={t('admin.eink.key.config')} text={keyed.yaml} rows={18} />
      <Button variant="primary" onClick={onDone}>{t('admin.eink.done')}</Button>
    </Section>
  );
}

function AddTrmnl({ rooms, boards, onAdded }: {
  rooms: RoomInfo[]; boards: DashboardSummary[]; onAdded: () => void;
}) {
  const origin = useServerOrigin();
  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [room, setRoom] = useState('');
  const [board, setBoard] = useState('');
  const [status, setStatus] = useState<Feedback>(null);
  const add = async () => {
    setStatus({ tone: 'busy', message: t('admin.eink.trmnl.adding') });
    try {
      const { display } = await api.claimEink({
        code: code.trim(), name: name.trim() || undefined, room_id: room || undefined, board_id: board || undefined,
      });
      setStatus({ tone: 'ok', message: t('admin.eink.trmnl.added', { name: isolate(display.name) }) });
      setCode('');
      setName('');
      onAdded();
    } catch (cause) {
      setStatus({ tone: 'error', message: said(cause) });
    }
  };
  return (
    <Section id="eink-add-trmnl" title={t('admin.eink.trmnl.title')}
      hint={t('admin.eink.trmnl.hint', { origin })}>
      <Field label={t('admin.eink.trmnl.code')}>
        <Input id="eink-trmnl-code" mono value={code} maxLength={12} onChange={(event) => setCode(event.target.value.toUpperCase())} />
      </Field>
      <Field label={t('admin.eink.name')}><Input value={name} maxLength={128} onChange={(event) => setName(event.target.value)} /></Field>
      <RoomBoard rooms={rooms} boards={boards} room={room} board={board} onRoom={setRoom} onBoard={setBoard} />
      <Button variant="primary" disabled={code.trim().length < 4} onClick={add}>{t('admin.eink.trmnl.add')}</Button>
      <Status status={status} />
    </Section>
  );
}

function AddEsphome({ listing, rooms, boards, onKeyed }: {
  listing: EinkListing; rooms: RoomInfo[]; boards: DashboardSummary[]; onKeyed: (keyed: EinkKeyed) => void;
}) {
  const [name, setName] = useState('');
  const [model, setModel] = useState<EinkModelId>(listing.esphome_models[0] ?? 'reterminal_e1001');
  const [room, setRoom] = useState('');
  const [board, setBoard] = useState('');
  const origin = useServerOrigin();
  const [server, setServer] = useState(window.location.origin);
  // Inside Home Assistant, the server's own address arrives a moment later.
  useEffect(() => setServer((current) => (current === window.location.origin ? origin : current)), [origin]);
  const [status, setStatus] = useState<Feedback>(null);
  const models = listing.models.filter((m) => m.protocol === 'esphome');
  const add = async () => {
    setStatus({ tone: 'busy', message: t('admin.eink.trmnl.adding') });
    try {
      const keyed = await api.addEsphomeEink({
        name: name.trim(), model, server: server.trim(), room_id: room || undefined, board_id: board || undefined,
      });
      setStatus(null);
      setName('');
      onKeyed(keyed);
    } catch (cause) {
      setStatus({ tone: 'error', message: said(cause) });
    }
  };
  return (
    <Section id="eink-add-esphome" title={t('admin.eink.esphome.title')}
      hint={t('admin.eink.esphome.hint')}>
      <Field label={t('admin.eink.name')}><Input value={name} maxLength={128} onChange={(event) => setName(event.target.value)} /></Field>
      <Field label={t('admin.eink.esphome.model')}>
        <Select value={model} onChange={(event) => setModel(event.target.value as EinkModelId)}>
          {models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
        </Select>
      </Field>
      <RoomBoard rooms={rooms} boards={boards} room={room} board={board} onRoom={setRoom} onBoard={setBoard} />
      <Field label={t('admin.eink.esphome.server')} hint={t('admin.eink.esphome.serverHint')}>
        <Input mono value={server} onChange={(event) => setServer(event.target.value)} />
      </Field>
      <Button variant="primary" disabled={!name.trim()} onClick={add}>{t('admin.eink.esphome.add')}</Button>
      <Status status={status} />
    </Section>
  );
}

/** "800 × 480", width first on a right-to-left page too. */
const sizeText = (width: number, height: number) => `\u2066${width} × ${height}\u2069`;

/** Which face a display shows, with what the picked one is for. */
function LayoutField({ layouts, value, onChange }: { layouts: EinkLayout[]; value: EinkLayout; onChange: (layout: EinkLayout) => void }) {
  return (
    <Field label={t('admin.eink.layout.label')} hint={t(`admin.eink.layout.${value}.hint`)}>
      <Select value={value} onChange={(event) => onChange(event.target.value as EinkLayout)}>
        {layouts.map((layout) => (
          <option key={layout} value={layout}>{t(`admin.eink.layout.${layout}`)}</option>
        ))}
      </Select>
    </Field>
  );
}

function Preview({ listing, rooms, boards }: { listing: EinkListing; rooms: RoomInfo[]; boards: DashboardSummary[] }) {
  const [size, setSize] = useState('800x480');
  const [levels, setLevels] = useState(2);
  const [layout, setLayout] = useState<EinkLayout>('day');
  const [room, setRoom] = useState('');
  const [board, setBoard] = useState('');
  const [sample, setSample] = useState(false);
  const [locale, setLocale] = useState<string | null>(null);
  const house = useHouseLanguage();
  const [nonce, setNonce] = useState(0);
  const [width, height] = size.split('x').map(Number) as [number, number];
  return (
    <Section id="eink-preview" title={t('admin.eink.preview.title')} hint={t('admin.eink.preview.hint')}>
      <Field label={t('admin.eink.preview.size')}>
        <Select value={size} onChange={(event) => setSize(event.target.value)}>
          {listing.sizes.map((s) => (
            <option key={`${s.width}x${s.height}`} value={`${s.width}x${s.height}`}>{sizeText(s.width, s.height)}</option>
          ))}
        </Select>
      </Field>
      <Field label={t('admin.eink.preview.grays')}>
        <Select value={String(levels)} onChange={(event) => setLevels(Number(event.target.value))}>
          <option value="2">{t('admin.eink.preview.bw')}</option>
          <option value="4">{t('admin.eink.preview.gray4')}</option>
          <option value="16">{t('admin.eink.preview.gray16')}</option>
        </Select>
      </Field>
      {listing.layouts ? <LayoutField layouts={listing.layouts} value={layout} onChange={setLayout} /> : null}
      <RoomBoard rooms={rooms} boards={boards} room={room} board={board} onRoom={setRoom} onBoard={setBoard} />
      <div className="hda-field">
        <label className="hda-field__label" htmlFor="eink-preview-language">{t('admin.eink.preview.language.label')}</label>
        <ScreenLanguage id="eink-preview-language" value={locale} house={house} onChange={setLocale} />
        <span className="hda-field__hint" id="eink-preview-language-hint">{t('admin.eink.preview.language.hint')}</span>
      </div>
      <Check label={t('admin.eink.preview.sample')} checked={sample}
        onChange={(event) => setSample(event.target.checked)} />
      <Button size="sm" onClick={() => setNonce(nonce + 1)}>{t('admin.eink.preview.again')}</Button>
      <img
        className="max-w-full border"
        alt={t('admin.eink.preview.alt', { width: String(width), height: String(height) })}
        src={withBase(previewUrl({ width, height, levels, room_id: room || undefined, board_id: board || undefined, sample, locale: locale || undefined, layout: layout === 'day' ? undefined : layout }, nonce))}
      />
    </Section>
  );
}

/** The most a display keeps (backend: eink/models.py MAX_NOTES, MAX_NOTE_LENGTH). */
export const MAX_NOTES = 100;
export const MAX_NOTE_LENGTH = 120;

/** The textarea's lines as the notes: trimmed, blanks dropped. */
export function notesFrom(text: string): string[] {
  return text.split('\n').map((line) => line.trim()).filter(Boolean);
}

/** `value` within [low, high], whole; `fallback` when it is not a number. */
export function clamp(value: number, low: number, high: number, fallback: number): number {
  return Number.isFinite(value) ? Math.min(high, Math.max(low, Math.round(value))) : fallback;
}

/** How often a long list's page turns on its own (EinkDisplay.page_minutes): 0 never. */
export const PAGE_MINUTES = [0, 15, 30, 60, 120, 240];

/** The shortest a page stays before it turns on its own, when an old server doesn't say (eink/models.py page_floor). */
export const PAGE_FLOOR = 15;

/** A display's Turn the page as it can be set: never, or at least `floor` minutes (a turn is a full refresh). */
export function pageStart(current: number, floor: number = PAGE_FLOOR): number {
  return current > 0 && current < floor ? floor : current;
}

/** The choices at or above the panel's floor, with a display's own value kept when it is not one of them. */
export function pageChoices(current: number, floor: number = PAGE_FLOOR): number[] {
  const offered = PAGE_MINUTES.filter((minutes) => minutes === 0 || minutes >= floor);
  return offered.includes(current) ? offered : [...offered, current].sort((a, b) => a - b);
}

export function pageWords(minutes: number): string {
  if (minutes <= 0) return t('admin.eink.pages.never');
  if (minutes % 60 === 0) return t('admin.eink.pages.hours', { hours: minutes / 60 });
  return t('admin.eink.pages.minutes', { minutes });
}

type Urgent = Pick<EinkRefresh, 'urgent_severity' | 'urgent_seconds' | 'urgent_per_alert' | 'urgent_per_day'>;

/** A display's own settings: the notes along the bottom, and waking early for alerts. */
function DisplaySettings({ display, layouts, onSaved }: { display: EinkDisplay; layouts?: EinkLayout[]; onSaved: () => void }) {
  const [notes, setNotes] = useState(display.notes.join('\n'));
  const [override, setOverride] = useState(display.note_override ?? '');
  const [largeText, setLargeText] = useState(Boolean(display.large_text));
  const [layout, setLayout] = useState<EinkLayout>(display.layout ?? 'day');
  const [opened] = useState(() => Date.now());
  const floor = display.page_floor ?? PAGE_FLOOR;
  const [pageMinutes, setPageMinutes] = useState(pageStart(display.page_minutes ?? 30, floor));
  // Its board's named pages (#353): all of them in turn, or one alone.
  const boardPages = display.board_pages ?? [];
  // A page the board no longer has is shown as the display draws it: every page in turn.
  const [namedPage, setNamedPage] = useState(
    boardPages.some((page) => page.id === display.named_page) ? display.named_page ?? '' : '');
  const [locale, setLocale] = useState<string | null>(display.locale ?? null);
  const house = useHouseLanguage();
  const [urgent, setUrgent] = useState<Urgent>({
    urgent_severity: display.refresh.urgent_severity,
    urgent_seconds: display.refresh.urgent_seconds,
    urgent_per_alert: display.refresh.urgent_per_alert,
    urgent_per_day: display.refresh.urgent_per_day,
  });
  const [status, setStatus] = useState<Feedback>(null);
  const lines = notesFrom(notes);
  const tooLong = lines.filter((line) => line.length > MAX_NOTE_LENGTH).length;
  const problem = lines.length > MAX_NOTES
    ? t('admin.eink.notes.atMost', { max: MAX_NOTES, count: lines.length })
    : tooLong
      ? t('admin.eink.notes.tooLong', { count: tooLong, max: MAX_NOTE_LENGTH })
      : null;
  const minutes = Math.round(urgent.urgent_seconds / 60);
  const save = async () => {
    setStatus({ tone: 'busy', message: t('admin.eink.settings.saving') });
    try {
      await api.patchEink(display.id, {
        notes: lines,
        note_override: override.trim(),
        locale: locale ?? '',
        large_text: largeText,
        ...(layouts && display.layout ? { layout } : {}),
        page_minutes: pageMinutes,
        ...(boardPages.length > 1 ? { named_page: namedPage } : {}),
        refresh: {
          ...display.refresh,
          urgent_severity: urgent.urgent_severity,
          urgent_seconds: clamp(urgent.urgent_seconds, 120, 900, 300),
          urgent_per_alert: clamp(urgent.urgent_per_alert, 1, 10, 3),
          urgent_per_day: clamp(urgent.urgent_per_day, 0, 48, 12),
        },
      });
      setStatus({ tone: 'ok', message: t('admin.eink.settings.saved') });
      onSaved();
    } catch (cause) {
      setStatus({ tone: 'error', message: said(cause) });
    }
  };
  return (
    <div className="grid basis-full grid-cols-1 gap-md" role="group" aria-label={t('admin.eink.settings.group', { name: isolate(display.name) })}>
      {layouts && display.layout ? (
        <>
          <LayoutField layouts={layouts} value={layout} onChange={setLayout} />
          {display.room_id ? <p className="hda-field__hint">{t('admin.eink.layout.guest')}</p> : null}
          <img className="max-w-full border" alt={t('admin.eink.layout.preview', { name: isolate(display.name), layout: t(`admin.eink.layout.${layout}`) })}
            src={withBase(displayPreviewUrl(display.id, opened, { layout, large_text: largeText }))} />
        </>
      ) : null}
      <Field label={t('admin.eink.notes.label')}
        hint={t('admin.eink.notes.hint', { count: lines.length, max: MAX_NOTES, length: MAX_NOTE_LENGTH })}
        error={problem ?? undefined}>
        <Textarea rows={5} value={notes} onChange={(event) => setNotes(event.target.value)} />
      </Field>
      <Field label={t('admin.eink.override.label')} hint={t('admin.eink.override.hint')}>
        <Input value={override} maxLength={MAX_NOTE_LENGTH} onChange={(event) => setOverride(event.target.value)} />
      </Field>
      <div className="hda-field">
        <label className="hda-field__label" htmlFor={`eink-language-${display.id}`}>{t('admin.eink.language.label')}</label>
        <ScreenLanguage id={`eink-language-${display.id}`} value={locale} house={house} onChange={setLocale} />
        <span className="hda-field__hint" id={`eink-language-${display.id}-hint`}>{t('admin.eink.language.hint')}</span>
      </div>
      <div className="hda-field">
        <Check label={t('admin.eink.largeText.label')} checked={largeText}
          onChange={(event) => setLargeText(event.target.checked)} />
        <span className="hda-field__hint">{t('admin.eink.largeText.hint')}</span>
      </div>
      {boardPages.length > 1 && layout === 'day' ? (
        <Field label={t('admin.eink.namedPage.label')} hint={t('admin.eink.namedPage.hint')}>
          <Select value={namedPage} onChange={(event) => setNamedPage(event.target.value)}>
            <option value="">{t('admin.eink.namedPage.all')}</option>
            {boardPages.map((page) => (
              <option key={page.id} value={page.id}>{t('admin.eink.namedPage.one', { name: isolate(page.name) })}</option>
            ))}
          </Select>
        </Field>
      ) : null}
      {layout === 'day' ? (
        <Field label={t('admin.eink.pages.label')}
          hint={`${t('admin.eink.pages.hint')} ${t('admin.eink.pages.floor', { minutes: floor })}`}>
          <Select value={String(pageMinutes)} onChange={(event) => setPageMinutes(Number(event.target.value))}>
            {pageChoices(pageMinutes, floor).map((minutes) => (
              <option key={minutes} value={String(minutes)}>{pageWords(minutes)}</option>
            ))}
          </Select>
        </Field>
      ) : null}
      <Field label={t('admin.eink.urgent.label')}
        hint={t('admin.eink.urgent.hint')}>
        <Select value={urgent.urgent_severity}
          onChange={(event) => setUrgent({ ...urgent, urgent_severity: event.target.value as Urgent['urgent_severity'] })}>
          <option value="critical">{t('admin.eink.urgent.critical')}</option>
          <option value="warning">{t('admin.eink.urgent.warning')}</option>
          <option value="info">{t('admin.eink.urgent.info')}</option>
          <option value="off">{t('admin.eink.urgent.off')}</option>
        </Select>
      </Field>
      {urgent.urgent_severity !== 'off' ? (
        <div className="hda-fields hda-fields--pair">
          <Field label={t('admin.eink.urgent.every')}>
            <Input type="number" min={2} max={15} value={minutes}
              onChange={(event) => setUrgent({ ...urgent, urgent_seconds: Number(event.target.value) * 60 })} />
          </Field>
          <Field label={t('admin.eink.urgent.perAlert')}>
            <Input type="number" min={1} max={10} value={urgent.urgent_per_alert}
              onChange={(event) => setUrgent({ ...urgent, urgent_per_alert: Number(event.target.value) })} />
          </Field>
          <Field label={t('admin.eink.urgent.perDay')}>
            <Input type="number" min={0} max={48} value={urgent.urgent_per_day}
              onChange={(event) => setUrgent({ ...urgent, urgent_per_day: Number(event.target.value) })} />
          </Field>
        </div>
      ) : null}
      <div>
        <Button variant="primary" size="sm" disabled={Boolean(problem)} onClick={save}>{t('admin.eink.settings.save')}</Button>
        <Status status={status} />
      </div>
    </div>
  );
}

function DisplayRow({ display, layouts, rooms, onChanged, onKeyed }: {
  display: EinkDisplay; layouts?: EinkLayout[]; rooms: RoomInfo[]; onChanged: () => void; onKeyed: (keyed: EinkKeyed | EinkReaderKeyed) => void;
}) {
  const origin = useServerOrigin();
  const [preview, setPreview] = useState<number | null>(null);
  const [config, setConfig] = useState<string | null>(null);
  const [settings, setSettings] = useState(false);
  const [status, setStatus] = useState<Feedback>(null);
  const room = rooms.find((r) => r.id === display.room_id)?.name;
  const remove = async () => {
    if (!(await confirmDialog({ title: t('admin.eink.row.removeTitle', { name: isolate(display.name) }), body: t('admin.eink.row.removeBody'), action: t('admin.eink.row.remove') }))) return;
    try {
      await api.deleteEink(display.id);
      onChanged();
    } catch (cause) {
      setStatus({ tone: 'error', message: said(cause) });
    }
  };
  const showConfig = async () => {
    try {
      setConfig(config === null ? await api.einkConfig(display.id, origin) : null);
    } catch (cause) {
      setStatus({ tone: 'error', message: said(cause) });
    }
  };
  const rotate = async () => {
    if (!(await confirmDialog({ title: t('admin.eink.row.newKeyTitle', { name: isolate(display.name) }), body: t('admin.eink.row.newKeyBody'), action: t('admin.eink.row.newKeyAction'), tone: 'default' }))) return;
    try {
      onKeyed(await api.newEinkKey(display.id, origin));
    } catch (cause) {
      setStatus({ tone: 'error', message: said(cause) });
    }
  };
  return (
    <li className="hda-row flex-wrap" aria-label={display.name} data-eink={display.id}>
      <div className="hda-grow">
        <strong dir="auto">{display.name}</strong>{' '}
        {display.status === 'pending'
          ? <Chip tone="alert">{t('admin.eink.waitingCode', { code: display.code })}</Chip>
          : <Chip tone="ok">{display.reader ? t(`admin.eink.reader.chip.${display.reader}`) : display.protocol === 'trmnl' ? 'TRMNL' : 'ESPHome'}</Chip>}
        {display.overdue ? <>{' '}<Chip tone="alert">{t('admin.eink.overdue.chip')}</Chip></> : null}
        <div>
          {display.model_name} · {sizeText(display.width, display.height)} · {display.levels === 2 ? t('admin.eink.row.blackWhite') : t('admin.eink.row.grays', { levels: display.levels })}
          {room ? ` · ${room}` : ''}
        </div>
        <div>
          {t('admin.eink.lastSeen', { time: formatRelative(display.last_seen) || t('time.never') })}
          {display.battery_percent !== null ? ` · ${t('admin.eink.row.battery', { percent: display.battery_percent })}` : ''}
          {display.last_refresh_seconds !== null ? ` · ${t('admin.eink.row.next', { interval: interval(display.last_refresh_seconds), reason: display.last_refresh_reason })}` : ''}
        </div>
        {display.overdue ? <div role="alert">{t('admin.eink.overdue.hint')}</div> : null}
        <Status status={status} />
      </div>
      <Button size="sm" onClick={() => setPreview(preview === null ? Date.now() : null)}>
        {preview === null ? t('admin.eink.row.preview') : t('admin.eink.row.hidePreview')}
      </Button>
      {display.status === 'active' ? (
        <Button size="sm" onClick={() => setSettings(!settings)}>{settings ? t('admin.eink.row.hideSettings') : t('admin.eink.row.settings')}</Button>
      ) : null}
      {display.protocol === 'esphome' ? (
        <>
          <Button size="sm" onClick={showConfig}>{config === null ? t('admin.eink.row.config') : t('admin.eink.row.hideConfig')}</Button>
          <Button size="sm" onClick={rotate}>{t('admin.eink.row.newKey')}</Button>
        </>
      ) : null}
      {display.reader ? <Button size="sm" onClick={rotate}>{t('admin.eink.reader.newKey')}</Button> : null}
      <Button size="sm" variant="danger" onClick={remove}>{t('admin.eink.row.remove')}</Button>
      {preview !== null ? (
        <img className="max-w-full border basis-full" alt={t('admin.eink.row.shows', { name: display.name })} src={withBase(displayPreviewUrl(display.id, preview))} />
      ) : null}
      {settings && display.reader ? <div className="basis-full"><ReaderTurn display={display} onSaved={onChanged} /></div> : null}
      {settings ? <DisplaySettings display={display} layouts={layouts} onSaved={onChanged} /> : null}
      {config !== null ? <div className="basis-full"><Copyable label={t('admin.eink.row.configOf', { name: display.name })} text={config} rows={18} /></div> : null}
    </li>
  );
}

/** `focus`: a display's id from its link (`#/screens/eink/<id>`, as Home and
 *  the status endpoint write it): that row is brought into view and focused. */
export function Eink({ dashboards, focus }: { dashboards: DashboardSummary[]; focus?: string }) {
  const [listing, setListing] = useState<EinkListing | null>(null);
  const [rooms, setRooms] = useState<RoomInfo[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [keyed, setKeyed] = useState<EinkKeyed | EinkReaderKeyed | null>(null);
  const load = useCallback(() => {
    api.einkDisplays().then((body) => { setListing(body); setError(null); }, (cause) => setError(said(cause)));
    api.listRooms().then((body) => setRooms(body.rooms), () => undefined);
  }, []);
  useEffect(load, [load]);
  const loaded = listing !== null;
  useEffect(() => {
    if (!focus || !loaded) return;
    const row = [...document.querySelectorAll<HTMLElement>('li[data-eink]')].find((li) => li.dataset.eink === focus);
    row?.scrollIntoView?.({ block: 'center' });
    row?.querySelector<HTMLElement>('button')?.focus();
  }, [focus, loaded]);

  if (keyed && 'setup' in keyed) return <ReaderReveal keyed={keyed} onDone={() => { setKeyed(null); load(); }} />;
  if (keyed) return <KeyReveal keyed={keyed} onDone={() => { setKeyed(null); load(); }} />;
  if (!listing) {
    return (
      <Section id="eink" title={t('admin.eink.list.title')}>
        {error ? (
          <div className="hda-row">
            <Status status={{ tone: 'error', message: t('admin.eink.list.couldNot', { error }) }} className="hda-grow" />
            <Button onClick={load}>{t('admin.eink.list.retry')}</Button>
          </div>
        ) : <Skeleton label={t('admin.eink.list.loading')} />}
      </Section>
    );
  }
  const waiting = listing.displays.filter((d) => d.status === 'pending');
  return (
    <>
      <Section id="eink" title={t('admin.eink.list.title')}
        hint={t('admin.eink.list.hint')}>
        {waiting.length > 0 ? (
          <Note tone="accent">
            {t('admin.eink.list.waiting', { count: waiting.length })}
          </Note>
        ) : null}
        {listing.displays.length === 0 ? (
          <EmptyState
            title={t('admin.eink.list.none')}
            action={<Button variant="primary" onClick={() => goTo('eink-trmnl-code')}>{t('admin.eink.trmnl.title')}</Button>}
          >
            {t('admin.eink.list.noneHint')}
          </EmptyState>
        ) : (
          <ul className="m-0 list-none p-0" aria-label={t('admin.eink.list.title')}>
            {listing.displays.map((display) => (
              <DisplayRow layouts={listing.layouts} key={display.id} display={display} rooms={rooms} onChanged={load} onKeyed={setKeyed} />
            ))}
          </ul>
        )}
      </Section>
      <AddTrmnl rooms={rooms} boards={dashboards} onAdded={load} />
      <AddEsphome listing={listing} rooms={rooms} boards={dashboards} onKeyed={setKeyed} />
      <AddReader listing={listing} rooms={rooms} boards={dashboards} onKeyed={setKeyed} />
      <Preview listing={listing} rooms={rooms} boards={dashboards} />
    </>
  );
}
