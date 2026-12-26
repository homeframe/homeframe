/**
 * Where is everyone (backend where/): which room each person is in, why, and
 * the last day of what every source said — so "why does it think I am in the
 * bedroom" has an answer on the page rather than in a log.
 *
 * Three parts, top to bottom:
 *
 * 1. **Now**: per person the room, how sure, the reason in words, and the
 *    Home Assistant sensor it is published as.
 * 2. **Timeline**: one lane per source — the decided room, the watch's room,
 *    the phone's, faces, sleep, home/away — and every room's occupancy and
 *    the stairs, on one time axis. Hover (or tap) a stretch for its value.
 * 3. **Setup**: each person's devices (saved on the person), the house's
 *    stairs sensors and timings. A room's floor and cameras are on Rooms.
 *
 * Usable at phone width: the lanes stack their labels above the bars.
 */

import { useCallback, useEffect, useMemo, useState } from 'react';

import {
  api,
  ApiError,
  type PersonInfo,
  type PersonWhere,
  type RoomInfo,
  type WhereConfidence,
  type WhereNow,
  type WhereSettings,
  type WhereTimeline,
} from '../api';
import { EntityPicker } from './EntityPicker';
import { Section } from './Shell';
import { Button, Check, Chip, Empty, EmptyState, Field, Id, Input, Segmented, Select, Status, type ChipTone } from './ui/ad';
import { isolate } from '../../src/core/format.js';
import { formatLocale, t } from '../../src/core/i18n.js';

type Feedback = { tone: 'ok' | 'error' | 'busy'; message: string } | null;

const POLL_MS = 10_000;
const TIMELINE_POLL_MS = 30_000;
const HOURS = ['1', '6', '24'] as const;
type Hours = (typeof HOURS)[number];

const EMPTY_WHERE: PersonWhere = {
  watch: null, phone: null, presence: null, sleep: null, sleep_states: ['in_bed', 'asleep'], bedroom: null,
};

const CONFIDENCE_TONE: Record<WhereConfidence, ChipTone> = { high: 'ok', medium: 'accent', low: 'warn' };

/** A stable color per room id, readable on light and dark paper. */
export function roomColour(room: string): string {
  if (room === 'away') return 'color-mix(in srgb, var(--color-ink) 22%, transparent)';
  if (room.startsWith('?')) return 'var(--color-warn)';
  let hash = 0;
  for (const char of room) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return `hsl(${hash % 360} 55% 52%)`;
}

function ago(seconds: number): string {
  if (seconds < 90) return `${Math.max(0, Math.round(seconds))} s`;
  if (seconds < 5400) return `${Math.round(seconds / 60)} min`;
  return `${Math.round(seconds / 3600)} h`;
}

function clock(at: number): string {
  return new Date(at * 1000).toLocaleTimeString(formatLocale(), { hour: 'numeric', minute: '2-digit' });
}

// --- now ---------------------------------------------------------------------

function NowCard({ person, now, rooms }: { person: WhereNow['people'][number]; now: number; rooms: Map<string, string> }) {
  const name = (room: string | null) => (room ? rooms.get(room) ?? (room === 'away' ? t('admin.where.away') : room) : '—');
  /** A device's room; an area that is no room here, said as such. */
  const device = (room: string | null) => (room?.startsWith('?') ? t('admin.where.noRoom', { room: room.slice(1) }) : name(room));
  const watch = person.sources.watch;
  const phone = person.sources.phone;
  return (
    <article className="grid gap-2xs" aria-label={t('admin.where.ariaWhere', { name: isolate(person.name) })}>
      <div className="flex flex-wrap items-baseline gap-sm">
        <h3 className="m-0" dir="auto">{person.name}</h3>
        <strong className="text-lg" dir="auto">{person.room_name}</strong>
        <Chip tone={CONFIDENCE_TONE[person.confidence]}>{t(`admin.where.confidence.${person.confidence}`)}</Chip>
        {person.since ? <span className="hda-dim hda-small">{t('admin.where.for', { time: ago(now - person.since) })}</span> : null}
      </div>
      <p className="m-0">{person.reason}</p>
      <p className="m-0 hda-dim hda-small">
        {watch ? <>{t('admin.where.watch', { room: device(watch.room) })}{' '}</> : null}
        {phone ? <>{t('admin.where.phone', { room: device(phone.room) })}{' '}</> : null}
        {person.face ? <>{t('admin.where.face', { camera: person.face.camera, age: ago(person.face.age) })}{' '}</> : null}
        {t('admin.where.ha')} <Id>{person.sensor}</Id>
      </p>
    </article>
  );
}

// --- the timeline ----------------------------------------------------------------

interface LaneProps {
  label: string;
  points: [number, string | null][];
  start: number;
  end: number;
  /** What a value is called, for the hover text. */
  name: (value: string) => string;
  colour: (value: string) => string;
  strong?: boolean;
}

export function Lane({ label, points, start, end, name, colour, strong = false }: LaneProps) {
  const span = Math.max(1, end - start);
  const stretches = points
    .map(([at, value], index) => ({ at, value, until: points[index + 1]?.[0] ?? end }))
    .filter((stretch) => stretch.value !== null && stretch.until > start);
  return (
    <div className="grid grid-cols-1 sm:grid-cols-[9rem_1fr] items-center gap-x-sm" role="group" aria-label={label}>
      <span className={`hda-small ${strong ? '' : 'hda-dim'} truncate`}>{label}</span>
      <div
        className="relative overflow-hidden"
        style={{ height: strong ? 18 : 12, borderRadius: 3, background: 'color-mix(in srgb, var(--color-ink) 6%, transparent)' }}
      >
        {stretches.map(({ at, value, until }) => {
          const left = Math.max(0, (at - start) / span) * 100;
          const width = Math.max(0.25, ((Math.min(until, end) - Math.max(at, start)) / span) * 100);
          const text = `${name(value as string)} · ${clock(Math.max(at, start))}–${clock(until)}`;
          // A time axis, drawn left to right in every language like the
          // clock under it (rtl-physical: chart axis).
          return (
            <span
              key={`${at}-${value}`}
              className="absolute top-0 bottom-0"
              title={text}
              aria-label={text}
              style={{ left: `${left}%`, width: `${width}%`, background: colour(value as string) }}
            />
          );
        })}
      </div>
    </div>
  );
}

function Timeline({ now, timeline }: { now: WhereNow; timeline: WhereTimeline }) {
  const rooms = useMemo(() => new Map(now.rooms.map((room) => [room.id, room.name])), [now.rooms]);
  const roomName = (value: string) =>
    value === 'away' ? t('admin.where.away') : value.startsWith('?') ? t('admin.where.noRoom', { room: value.slice(1) }) : rooms.get(value) ?? value;
  const onOff = (value: string) => (value === 'on' ? t('admin.where.someone') : t('admin.where.noOne'));
  const onColour = (value: string) => (value === 'on' ? 'var(--color-accent)' : 'transparent');
  const lane = (key: string) => timeline.lanes[key] ?? [];
  const { start, end } = timeline;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => start + (end - start) * f);
  const present = new Set(now.rooms.map((room) => room.id));
  const legend = [...present].filter((id) => Object.entries(timeline.lanes).some(
    ([key, points]) => !key.startsWith('room:') && points.some(([, value]) => value === id)));
  return (
    <div className="grid gap-md">
      {now.people.map((person) => (
        <div key={person.id} className="grid gap-2xs" aria-label={t('admin.where.timelineOf', { name: isolate(person.name) })}>
          <h4 className="m-0" dir="auto">{person.name}</h4>
          <Lane label={t('admin.where.lane.decided')} strong points={lane(`${person.id}:room`)} start={start} end={end} name={roomName} colour={roomColour} />
          {person.sources.watch ? <Lane label={t('admin.where.lane.watch')} points={lane(`${person.id}:watch`)} start={start} end={end} name={roomName} colour={roomColour} /> : null}
          {person.sources.phone ? <Lane label={t('admin.where.lane.phone')} points={lane(`${person.id}:phone`)} start={start} end={end} name={roomName} colour={roomColour} /> : null}
          <Lane label={t('admin.where.lane.face')} points={lane(`${person.id}:face`)} start={start} end={end} name={roomName} colour={roomColour} />
          {person.sources.sleep ? (
            <Lane label={t('admin.where.lane.sleep')} points={lane(`${person.id}:sleep`)} start={start} end={end}
              name={(value) => value.replace('_', ' ')}
              colour={(value) => (['in_bed', 'asleep'].includes(value) ? 'var(--color-accent)' : 'transparent')} />
          ) : null}
          <Lane label={t('admin.where.lane.home')} points={lane(`${person.id}:presence`)} start={start} end={end}
            name={(value) => value} colour={(value) => (['on', 'home'].includes(value) ? 'var(--color-ok)' : 'transparent')} />
        </div>
      ))}
      <div className="grid gap-2xs" aria-label={t('admin.where.roomsSensors')}>
        <h4 className="m-0">{t('admin.where.rooms')}</h4>
        {now.rooms.filter((room) => room.occupancy.length).map((room) => (
          <Lane key={room.id} label={room.name} points={lane(`room:${room.id}`)} start={start} end={end} name={onOff} colour={onColour} />
        ))}
        {now.transition.entities.length ? (
          <Lane label={t('admin.where.stairs')} points={lane('transition')} start={start} end={end} name={onOff} colour={onColour} />
        ) : null}
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-[9rem_1fr] gap-x-sm">
        <span />
        <div className="flex justify-between hda-dim hda-small">
          {ticks.map((at) => <span key={at}>{clock(at)}</span>)}
        </div>
      </div>
      {legend.length ? (
        <div className="flex flex-wrap gap-xs" aria-label={t('admin.where.roomsColors')}>
          {legend.map((id) => (
            <span key={id} className="hda-small inline-flex items-center gap-2xs">
              <span className="inline-block" style={{ width: 12, height: 12, borderRadius: 3, background: roomColour(id) }} />
              <bdi>{rooms.get(id)}</bdi>
            </span>
          ))}
        </div>
      ) : null}
    </div>
  );
}

// --- setup -------------------------------------------------------------------------

/** An entity picker (itself a field, with its own label) and a hint under it. */
function Picked({ label, hint, value, domains, onChange }: {
  label: string;
  hint: string;
  value: string | null;
  domains: string[];
  onChange: (entityId: string | null) => void;
}) {
  return (
    <div className="grid gap-2xs">
      <EntityPicker label={label} value={value} domains={domains} allowClear onChange={onChange} />
      <span className="hda-field__hint">{hint}</span>
    </div>
  );
}

function PersonSetup({ person, rooms, onSaved }: {
  person: PersonInfo;
  rooms: RoomInfo[];
  onSaved: (next: PersonInfo) => void;
}) {
  const [where, setWhere] = useState<PersonWhere>({ ...EMPTY_WHERE, ...(person.where ?? {}) });
  const [states, setStates] = useState(where.sleep_states.join(', '));
  const [status, setStatus] = useState<Feedback>(null);
  const set = (patch: Partial<PersonWhere>) => setWhere((current) => ({ ...current, ...patch }));

  async function save() {
    setStatus({ tone: 'busy', message: t('admin.where.saving') });
    try {
      const body = { ...where, sleep_states: states.split(/[,\s]+/).filter(Boolean) };
      onSaved(await api.updatePerson(person.id, { entity_id: person.entity_id, where: body }, person.revision));
      setStatus({ tone: 'ok', message: body.watch || body.phone || body.sleep
        ? t('admin.where.placed', { name: person.name }) : t('admin.where.notPlaced', { name: person.name }) });
    } catch (error) {
      setStatus({ tone: 'error', message: (error as ApiError).message });
    }
  }

  return (
    <details className="grid gap-xs" aria-label={t('admin.where.devicesOf', { name: isolate(person.name) })}>
      <summary>
        <strong dir="auto">{person.name}</strong>{' '}
        <span className="hda-dim hda-small">
          {person.where?.watch || person.where?.phone || person.where?.sleep ? t('admin.where.setUp') : t('admin.where.notSetUp')}
        </span>
      </summary>
      <div className="hda-fields hda-fields--pair">
        <Picked label={t('admin.where.watchArea')} hint={t('admin.where.watchAreaHint')}
          value={where.watch} domains={['sensor']} onChange={(watch) => set({ watch })} />
        <Picked label={t('admin.where.phoneArea')} hint={t('admin.where.phoneAreaHint')}
          value={where.phone} domains={['sensor']} onChange={(phone) => set({ phone })} />
        <Picked label={t('admin.where.homeAway')} hint={t('admin.where.homeAwayHint', { name: isolate(person.name) })}
          value={where.presence} domains={['binary_sensor', 'person', 'device_tracker', 'input_boolean']}
          onChange={(presence) => set({ presence })} />
        <Picked label={t('admin.where.sleep')} hint={t('admin.where.sleepHint')}
          value={where.sleep} domains={['sensor', 'binary_sensor', 'input_select']}
          onChange={(sleep) => set({ sleep })} />
        <Field label={t('admin.where.sleepStates')} hint={t('admin.where.sleepStatesHint')}>
          <Input size="sm" value={states} onChange={(event) => setStates(event.target.value)} />
        </Field>
        <Field label={t('admin.where.bedroom')}>
          <Select value={where.bedroom ?? ''} onChange={(event) => set({ bedroom: event.target.value || null })}>
            <option value="">{t('admin.where.noBedroom')}</option>
            {rooms.map((room) => <option key={room.id} value={room.id}>{room.name}</option>)}
          </Select>
        </Field>
      </div>
      <div className="flex items-center gap-sm">
        <Button size="tiny" variant="primary" onClick={() => void save()}>{t('admin.where.save', { name: person.name })}</Button>
        <Status status={status} />
      </div>
    </details>
  );
}

/** Each timing's label and hint: ids in the catalog (a hint is empty when it has none). */
const TIMINGS: { key: keyof WhereSettings; label: string; hint: string }[] = [
  { key: 'dwell_seconds', label: 'admin.where.t.dwell', hint: 'admin.where.t.dwellHint' },
  { key: 'dwell_unsensed_seconds', label: 'admin.where.t.dwellUnsensed', hint: '' },
  { key: 'floor_dwell_seconds', label: 'admin.where.t.floor', hint: 'admin.where.t.floorHint' },
  { key: 'transition_seconds', label: 'admin.where.t.stairs', hint: 'admin.where.t.stairsHint' },
  { key: 'face_seconds', label: 'admin.where.t.face', hint: '' },
  { key: 'arrival_seconds', label: 'admin.where.t.arrival', hint: '' },
  { key: 'quiet_seconds', label: 'admin.where.t.quiet', hint: '' },
  { key: 'empty_seconds', label: 'admin.where.t.empty', hint: '' },
  { key: 'override_seconds', label: 'admin.where.t.override', hint: 'admin.where.t.overrideHint' },
];

function HouseSetup({ settings, onSaved }: { settings: WhereSettings; onSaved: () => void }) {
  const [draft, setDraft] = useState<WhereSettings>(settings);
  const [status, setStatus] = useState<Feedback>(null);
  // The page polls: only a *different* saved value replaces what is being typed.
  const saved = JSON.stringify(settings);
  useEffect(() => setDraft(JSON.parse(saved) as WhereSettings), [saved]);

  async function save(next: WhereSettings, message: string) {
    setStatus({ tone: 'busy', message: t('admin.where.saving') });
    try {
      setDraft(await api.saveWhereSettings(next));
      setStatus({ tone: 'ok', message });
      onSaved();
    } catch (error) {
      setStatus({ tone: 'error', message: (error as ApiError).message });
    }
  }

  return (
    <div className="grid gap-sm" aria-label={t('admin.where.houseSettings')}>
      <Check
        label={t('admin.where.publish')}
        checked={draft.publish}
        onChange={(event) => void save({ ...draft, publish: event.target.checked },
          event.target.checked ? t('admin.where.publishing') : t('admin.where.notPublishing'))}
      />
      <div className="grid gap-xs" aria-label={t('admin.where.stairsSensors')}>
        <div className="flex flex-wrap gap-xs">
          {draft.transition_sources.map((entityId) => (
            <Chip key={entityId} mono tone="plain">
              {entityId}{' '}
              <button type="button" aria-label={t('admin.where.removeEntity', { entity: entityId })}
                onClick={() => void save({ ...draft, transition_sources: draft.transition_sources.filter((e) => e !== entityId) },
                  t('admin.where.noLongerStairs', { entity: entityId }))}>×</button>
            </Chip>
          ))}
        </div>
        <Picked label={t('admin.where.addStairs')}
          hint={t('admin.where.addStairsHint')}
          value={null} domains={['binary_sensor']}
          onChange={(entityId) => {
            if (entityId && !draft.transition_sources.includes(entityId)) {
              void save({ ...draft, transition_sources: [...draft.transition_sources, entityId] },
                t('admin.where.isStairs', { entity: entityId }));
            }
          }} />
      </div>
      <details>
        <summary>{t('admin.where.timings')}</summary>
        <div className="hda-fields hda-fields--pair">
          <Field label={t('admin.where.faceScore')} hint={t('admin.where.faceScoreHint')}>
            <Input size="sm" type="number" min={0.5} max={1} step={0.01} value={draft.face_min_score}
              onChange={(event) => setDraft({ ...draft, face_min_score: Number(event.target.value) })} />
          </Field>
          {TIMINGS.map(({ key, label, hint }) => (
            <Field key={key} label={t(label)} hint={hint ? t(hint) : undefined}>
              <Input size="sm" type="number" min={0} value={Number(draft[key])}
                onChange={(event) => setDraft({ ...draft, [key]: Number(event.target.value) })} />
            </Field>
          ))}
          <Field label={t('admin.where.presenceDwell')} hint={t('admin.where.presenceDwell.hint')}>
            <Input size="sm" type="number" min={0} value={Number(draft.presence_dwell_seconds)}
              onChange={(event) => setDraft({ ...draft, presence_dwell_seconds: Number(event.target.value) })} />
          </Field>
        </div>
        <Button size="tiny" variant="primary" onClick={() => void save(draft, t('admin.where.timingsSaved'))}>{t('admin.where.saveTimings')}</Button>
      </details>
      <Status status={status} />
    </div>
  );
}

// --- the page ----------------------------------------------------------------------

export function Where() {
  const [now, setNow] = useState<WhereNow | null>(null);
  const [timeline, setTimeline] = useState<WhereTimeline | null>(null);
  const [hours, setHours] = useState<Hours>('6');
  const [people, setPeople] = useState<PersonInfo[]>([]);
  const [rooms, setRooms] = useState<RoomInfo[]>([]);
  const [error, setError] = useState<Feedback>(null);

  const refresh = useCallback(async () => {
    try {
      setNow(await api.where());
      setError(null);
    } catch (failure) {
      setError({ tone: 'error', message: (failure as ApiError).message });
    }
  }, []);
  const refreshTimeline = useCallback(async () => {
    try {
      setTimeline(await api.whereTimeline(Number(hours)));
    } catch {
      // The page still says where everyone is; the lanes come back on the next poll.
    }
  }, [hours]);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [refresh]);
  useEffect(() => {
    void refreshTimeline();
    const timer = window.setInterval(() => void refreshTimeline(), TIMELINE_POLL_MS);
    return () => window.clearInterval(timer);
  }, [refreshTimeline]);
  useEffect(() => {
    api.listPeople().then(({ people: found }) => setPeople(found.filter((p) => p.in_ha))).catch(() => undefined);
    api.listRooms().then(({ rooms: found }) => setRooms(found)).catch(() => undefined);
  }, []);

  const roomNames = useMemo(() => new Map((now?.rooms ?? []).map((room) => [room.id, room.name])), [now]);

  return (
    <>
      <Section
        id="where"
        title={t('admin.where.title')}
        hint={t('admin.where.hint')}
      >
        {now === null && !error ? <p className="hda-empty" data-nothing-to-do="">{t('admin.where.loading')}</p> : null}
        {now !== null && now.people.length === 0 ? (
          people.length > 0 ? (
            <EmptyState
              title={t('admin.where.nobody')}
              action={<Button variant="primary" onClick={() => document.getElementById('where-setup')?.scrollIntoView?.({ block: 'start' })}>{t('admin.where.setUpDevices')}</Button>}
            >
              {t('admin.where.giveArea')}
            </EmptyState>
          ) : (
            <Empty nothingToDo>{t('admin.where.nobodyNoPeople')}</Empty>
          )
        ) : null}
        {now?.people.map((person) => (
          <NowCard key={person.id} person={person} now={now.now} rooms={roomNames} />
        ))}
        {now && !now.publishing && now.people.length ? (
          <p className="hda-dim hda-small m-0">{t('admin.where.notPublished')}</p>
        ) : null}
        <Status status={error} />
      </Section>

      {now && now.people.length ? (
        <Section
          id="where-timeline"
          title={t('admin.where.why')}
          hint={t('admin.where.whyHint')}
          actions={<Segmented label={t('admin.where.howFar')} value={hours} onChange={setHours}
            options={HOURS.map((value) => ({ value, label: `${value} h` }))} />}
        >
          {timeline ? <Timeline now={now} timeline={timeline} /> : <p className="hda-empty" data-nothing-to-do="">{t('admin.where.loading')}</p>}
        </Section>
      ) : null}

      <Section
        id="where-setup"
        title={t('admin.where.setupTitle')}
        hint={t('admin.where.setupHint')}
      >
        {people.length === 0 ? <Empty nothingToDo>{t('admin.where.noPeople')}</Empty> : null}
        {people.map((person) => (
          <PersonSetup key={person.id} person={person} rooms={rooms}
            onSaved={(next) => {
              setPeople((current) => current.map((p) => (p.id === next.id ? { ...next, in_ha: p.in_ha } : p)));
              window.setTimeout(() => void refresh(), 500);
            }} />
        ))}
        {now ? <HouseSetup settings={now.settings} onSaved={() => void refresh()} /> : null}
      </Section>
    </>
  );
}
