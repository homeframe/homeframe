/**
 * Household → Morning brief (ADMIN-UX-PLAN §16.1): a brief is a Homeframe
 * object. Who it is for, what it says, whether it speaks, when it starts and
 * where it goes, with the brief drawn in its device frame and the words it
 * would say now beside it.
 *
 * Every brief is in **shadow mode** for now: Homeframe decides and writes down
 * what it would have done, and Home Assistant keeps speaking. So "Run it now"
 * is here and disabled, saying why, and the shadow log sits under the words,
 * set beside Home Assistant's own briefs.
 *
 * The editor is an explicit form (Save), with the one unsaved-changes guard
 * and the Saved tick after a 2xx (§9.3).
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import { flushSync } from 'react-dom';
import { ArrowDown, ArrowLeft, ArrowUp, Plus, X } from 'lucide-react';

import { api } from '../../api';
import type { ApiError, Brief, BriefGuardKind, BriefPreview, BriefSectionId, BriefTrigger, BriefTriggerKind, PanelInfo, PersonInfo, RoomInfo, ShadowEntry } from '../../api';
import { useUnsavedGuard } from '../../hooks/useUnsavedGuard';
import { useHouseStatus } from '../../lib/houseStatus';
import { EntityPicker } from '../EntityPicker';
import { confirmDialog, promptDialog } from '../ui/confirm';
import { DevicePreview, type DeviceKind } from '../ui/DevicePreview';
import { DependencyBadge } from '../features/DependencyBadge';
import { BriefSensorNotes } from './BriefSensors';
import { BriefCommutes } from './BriefCommutes';
import { Advanced, Button, Check, Chip, EmptyState, Field, FieldGroup, Input, Note, SavedTick, Segmented, Select, Status, Switch, useSavedTick } from '../ui/ad';
import { isolate } from '../../../src/core/format.js';
import { formatList, formatLocale, t } from '../../../src/core/i18n.js';

type Feedback = { tone: 'busy' | 'ok' | 'error'; message: string } | null;

const SECTION_KEY: Record<BriefSectionId, string> = {
  weather: 'admin.brief.section.weather',
  events: 'admin.brief.section.events',
  leave_by: 'admin.brief.section.leaveBy',
  doors: 'admin.brief.section.doors',
  car: 'admin.brief.section.car',
  bins: 'admin.brief.section.bins',
  reminders: 'admin.brief.section.reminders',
  sleep: 'admin.brief.section.sleep',
};
/** What a section is called, in the admin's language. */
export const sectionLabel = (id: BriefSectionId): string => t(SECTION_KEY[id]);
/** Sections Homeframe does not read yet: they stay silent. */
const NOT_YET = new Set<BriefSectionId>(['doors', 'car', 'bins']);

const TRIGGER_KEY: Record<BriefTriggerKind, string> = {
  left_bedroom: 'admin.brief.trigger.leftBedroom',
  off_charger: 'admin.brief.trigger.offCharger',
  awake: 'admin.brief.trigger.awake',
  first_motion: 'admin.brief.trigger.firstMotion',
  time: 'admin.brief.trigger.time',
};
const triggerLabel = (kind: BriefTriggerKind): string => t(TRIGGER_KEY[kind]);

const GUARD_KEY: Record<BriefGuardKind, { label: string; hint: string }> = {
  away: { label: 'admin.brief.guard.away', hint: 'admin.brief.guard.awayHint' },
  vacation: { label: 'admin.brief.guard.vacation', hint: 'admin.brief.guard.vacationHint' },
  guests: { label: 'admin.brief.guard.guests', hint: 'admin.brief.guard.guestsHint' },
  asleep: { label: 'admin.brief.guard.asleep', hint: 'admin.brief.guard.asleepHint' },
};

export function MorningBrief({ route, go }: { route: string[]; go: (path: string) => void }) {
  const id = route[0] === 'brief' ? route[1] : undefined;
  const [briefs, setBriefs] = useState<Brief[] | null>(null);
  const [people, setPeople] = useState<PersonInfo[]>([]);
  const [rooms, setRooms] = useState<RoomInfo[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [listed, persons, roomList] = await Promise.all([api.listBriefs(), api.listPeople(), api.listRooms()]);
      setBriefs(listed.briefs);
      setPeople(persons.people);
      setRooms(roomList.rooms);
      setError(null);
    } catch (cause) {
      setError((cause as ApiError).message);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const personSaved = useCallback((saved: PersonInfo) =>
    setPeople((all) => all.map((p) => (p.id === saved.id ? saved : p))), []);

  const nameOf = useCallback((entity: string) => people.find((p) => p.entity_id === entity)?.name
    ?? entity.split('.')[1]?.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase()) ?? entity, [people]);

  if (error && !briefs) return <Status status={{ tone: 'error', message: t('admin.brief.unreadable', { error }) }} />;
  if (!briefs) return <Status status={{ tone: 'busy', message: t('admin.brief.reading') }} />;

  const open = id ? briefs.find((b) => b.id === id) : undefined;
  if (id && open) {
    return (
      <BriefEditor
        key={open.id}
        initial={open}
        people={people}
        rooms={rooms}
        nameOf={nameOf}
        onPersonSaved={personSaved}
        onBack={() => go('brief')}
        onSaved={(saved) => setBriefs((all) => (all ?? []).map((b) => (b.id === saved.id ? saved : b)))}
        onDeleted={() => { go('brief'); void load(); }}
      />
    );
  }
  return (
    <>
      {id ? <Note>{t('admin.brief.gone')}</Note> : null}
      <BriefList briefs={briefs} people={people} onPersonSaved={personSaved} nameOf={nameOf} onOpen={(briefId) => go(`brief/${briefId}`)} onChanged={load} />
    </>
  );
}

function ShadowNote() {
  return (
    <Note tone="accent">
      {t('admin.brief.shadowNote')}
    </Note>
  );
}

/** Who a brief's sensors are for: its people, or everyone when it is for whoever is up. */
function peopleOf(entities: string[], people: PersonInfo[]): PersonInfo[] {
  return entities.length ? people.filter((p) => entities.includes(p.entity_id)) : people;
}

function says(brief: Brief, section: BriefSectionId): boolean {
  return brief.sections.some((s) => s.id === section && s.on);
}

function BriefList({ briefs, people, onPersonSaved, nameOf, onOpen, onChanged }: {
  briefs: Brief[];
  people: PersonInfo[];
  onPersonSaved: (person: PersonInfo) => void;
  nameOf: (entity: string) => string;
  onOpen: (id: string) => void;
  onChanged: () => Promise<void>;
}) {
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [importing, setImporting] = useState(false);

  async function bringIn() {
    setImporting(true);
    setFeedback({ tone: 'busy', message: t('admin.brief.import.reading') });
    try {
      const { added, kept, people: sensors = [] } = await api.importBriefs();
      await onChanged();
      const took = sensors.flatMap((p) => [
        p.set.travel_time ? t('admin.brief.import.travelTime', { name: isolate(nameOf(p.person)) }) : null,
        p.set.sleep_duration ? t('admin.brief.import.sleepSensor', { name: isolate(nameOf(p.person)) }) : null,
      ]).filter((x): x is string => !!x);
      const also = took.length ? ` ${t('admin.brief.import.also', { sensors: formatList(took) })}` : '';
      setFeedback(added.length
        ? { tone: 'ok', message: `${t('admin.brief.import.added', { count: added.length })}${also}` }
        : kept.length
          ? { tone: 'ok', message: `${t('admin.brief.import.kept')}${also}` }
          : { tone: 'ok', message: t('admin.brief.import.none') });
    } catch (cause) {
      setFeedback({ tone: 'error', message: (cause as ApiError).message });
    } finally {
      setImporting(false);
    }
  }

  async function start() {
    const name = await promptDialog({ title: t('admin.brief.start.title'), body: t('admin.brief.start.body'), action: t('admin.brief.start.action'), initial: t('admin.brief.start.initial') });
    if (!name?.trim()) return;
    try {
      const { brief } = await api.createBrief({ name: name.trim(), people: [] });
      await onChanged();
      onOpen(brief.id);
    } catch (cause) {
      setFeedback({ tone: 'error', message: (cause as ApiError).message });
    }
  }

  return (
    <section className="hda-section hda-brief" aria-labelledby="brief-list-title">
      <h2 className="hda-h2" id="brief-list-title">{t('admin.brief.title')}</h2>
      <DependencyBadge feature="morning_brief" />
      {briefs.length ? (
        <BriefSensorNotes
          people={peopleOf([...new Set(briefs.filter((b) => b.on).flatMap((b) => b.people))], people)}
          wants={{ travel_time: briefs.some((b) => b.on && says(b, 'leave_by')), sleep_duration: briefs.some((b) => b.on && says(b, 'sleep')) }}
          onPersonSaved={onPersonSaved}
        />
      ) : null}
      <ShadowNote />
      <Status status={feedback} />
      {briefs.length === 0 ? (
        <EmptyState
          title={t('admin.brief.empty.title')}
          action={(
            <>
              <Button variant="primary" onClick={() => void bringIn()} state={importing ? 'loading' : 'idle'}>{t('admin.brief.bringIn')}</Button>
              <Button variant="quiet" onClick={() => void start()}>{t('admin.brief.startOne')}</Button>
            </>
          )}
        >
          {t('admin.brief.empty.body')}
        </EmptyState>
      ) : (
        <>
          <ul className="hda-brief__list">
            {briefs.map((brief) => (
              <li key={brief.id}>
                <a
                  className="hda-brief__row"
                  href={`#/household/brief/${encodeURIComponent(brief.id)}`}
                  onClick={(event) => { if (event.metaKey || event.ctrlKey) return; event.preventDefault(); onOpen(brief.id); }}
                >
                  <span className="hda-brief__name" dir="auto">{brief.name}</span>
                  <span className="hda-brief__facts">
                    {t('admin.brief.list.facts', {
                      who: brief.people.length ? 'some' : 'anyone',
                      names: formatList(brief.people.map(nameOf)),
                      start: brief.when.start,
                      end: brief.when.end,
                      days: brief.when.days === 'workdays' ? 'workdays' : 'every',
                      speaks: brief.speaks.on ? 'yes' : 'no',
                    })}
                  </span>
                  <Chip tone={brief.on ? 'accent' : 'idle'}>{brief.on ? t('admin.brief.shadowMode') : t('admin.brief.off')}</Chip>
                </a>
              </li>
            ))}
          </ul>
          <div className="hda-row">
            <Button onClick={() => void start()}><Plus aria-hidden="true" />{t('admin.brief.startOne')}</Button>
            <Button variant="quiet" onClick={() => void bringIn()} state={importing ? 'loading' : 'idle'}>{t('admin.brief.bringIn')}</Button>
          </div>
        </>
      )}
    </section>
  );
}

function BriefEditor({ initial, people, rooms, nameOf, onPersonSaved, onBack, onSaved, onDeleted }: {
  initial: Brief;
  people: PersonInfo[];
  rooms: RoomInfo[];
  nameOf: (entity: string) => string;
  onPersonSaved: (person: PersonInfo) => void;
  onBack: () => void;
  onSaved: (brief: Brief) => void;
  onDeleted: () => void;
}) {
  const [saved, setSaved] = useState(initial);
  const [draft, setDraft] = useState(initial);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [saving, setSaving] = useState(false);
  const [tick, showTick] = useSavedTick();
  const [deleting, setDeleting] = useState(false);
  const dirty = useMemo(() => !deleting && JSON.stringify(draft) !== JSON.stringify(saved), [draft, saved, deleting]);
  const missing = draft.when.triggers.some((t) => (t.kind === 'time' ? !t.at : !t.entity))
    || !draft.when.start || !draft.when.end;
  const leave = useUnsavedGuard(dirty, t('admin.brief.unsavedWhat', { name: isolate(saved.name) }));
  const [version, setVersion] = useState(0);

  const edit = (patch: (brief: Brief) => Brief) => setDraft((current) => patch(structuredClone(current)));

  async function save() {
    setSaving(true);
    setFeedback(null);
    try {
      const { brief } = await api.saveBrief(draft);
      setSaved(brief);
      setDraft(brief);
      onSaved(brief);
      showTick();
      setVersion((v) => v + 1);
    } catch (cause) {
      const failure = cause as ApiError;
      if (failure.status === 409) {
        // Saved elsewhere since this was opened (another tab, another person).
        const reload = await confirmDialog({
          title: t('admin.brief.conflict.title'),
          body: t('admin.brief.conflict.body'),
          action: t('admin.brief.conflict.action'),
          tone: 'default',
        });
        if (reload) {
          const latest = (await api.listBriefs()).briefs.find((b) => b.id === saved.id);
          if (latest) { setSaved(latest); setDraft(latest); onSaved(latest); setVersion((v) => v + 1); }
          setFeedback({ tone: 'ok', message: t('admin.brief.conflict.loaded') });
        } else {
          setFeedback({ tone: 'error', message: t('admin.brief.conflict.notSaved') });
        }
      } else {
        setFeedback({ tone: 'error', message: failure.message });
      }
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    const ok = await confirmDialog({
      title: t('admin.brief.delete.title', { name: isolate(saved.name) }),
      body: t('admin.brief.delete.body'),
      action: t('admin.brief.delete.action'),
    });
    if (!ok) return;
    try {
      await api.deleteBrief(saved.id);
      flushSync(() => setDeleting(true));
      onDeleted();
    } catch (cause) {
      setFeedback({ tone: 'error', message: (cause as ApiError).message });
    }
  }

  return (
    <div className="hda-object hda-brief">
      <a className="hda-back" href="#/household/brief" onClick={(event) => { if (event.metaKey || event.ctrlKey) return; event.preventDefault(); void leave(onBack); }}>
        <ArrowLeft className="hda-flip-rtl" aria-hidden="true" />{t('admin.brief.title')}
      </a>
      <header className="hda-objhead">
        <h2 className="hda-h1 hda-objhead__name" dir="auto">{saved.name}</h2>
        <span className="hda-objhead__status"><Chip tone={saved.on ? 'accent' : 'idle'}>{saved.on ? t('admin.brief.shadowMode') : t('admin.brief.off')}</Chip></span>
      </header>
      <DependencyBadge feature="morning_brief" />
      <BriefSensorNotes
        people={peopleOf(draft.people, people)}
        wants={{ travel_time: says(draft, 'leave_by'), sleep_duration: says(draft, 'sleep') }}
        onPersonSaved={onPersonSaved}
      />
      <ShadowNote />

      <div className="hda-split">
        <form className="hda-split__main" onSubmit={(event) => { event.preventDefault(); void save(); }}>
          <FieldGroup legend={t('admin.brief.edit.legend')}>
            <Field label={t('admin.brief.edit.name')}>
              <Input value={draft.name} maxLength={64} onChange={(event) => { const name = event.target.value; edit((b) => ({ ...b, name })); }} />
            </Field>
            <Field label={t('admin.brief.edit.on')} inline as="div">
              <Switch checked={draft.on} label={t('admin.brief.edit.on')} onChange={(on) => edit((b) => ({ ...b, on }))} />
            </Field>
            <Field label={t('admin.brief.edit.who')} as="div" hint={t('admin.brief.edit.whoHint')}>
              <div className="flex flex-wrap gap-sm">
                {people.map((person) => (
                  <Check
                    key={person.entity_id}
                    label={person.name}
                    checked={draft.people.includes(person.entity_id)}
                    onChange={(event) => {
                      const on = event.target.checked;
                      edit((b) => ({ ...b, people: on ? [...b.people, person.entity_id] : b.people.filter((p) => p !== person.entity_id) }));
                    }}
                  />
                ))}
              </div>
            </Field>
          </FieldGroup>

          <Says draft={draft} edit={edit} />
          <BriefCommutes people={peopleOf(draft.people, people)} onPersonSaved={onPersonSaved} />
          <Speaks draft={draft} edit={edit} />
          <When draft={draft} edit={edit} nameOf={nameOf} />
          <Where draft={draft} edit={edit} rooms={rooms} />

          <Advanced summary={t('admin.brief.edit.more')}>
            {draft.when.follow_entity !== null || draft.source ? (
              <EntityPicker
                label={t('admin.brief.edit.follow')}
                value={draft.when.follow_entity}
                domains={['input_boolean', 'switch']}
                onChange={(entity) => edit((b) => ({ ...b, when: { ...b.when, follow_entity: entity } }))}
              />
            ) : null}
            {saved.source ? (
              <p className="hda-dim hda-small">
                {t('admin.brief.edit.source', { name: isolate(saved.source.name ?? t('admin.brief.title')) })}
              </p>
            ) : null}
            <Button variant="danger" onClick={() => void remove()}>{t('admin.brief.delete.action')}</Button>
          </Advanced>

          <div className="hda-row items-center gap-sm">
            <Button type="submit" variant="primary" disabled={!dirty || missing} state={saving ? 'loading' : 'idle'}>{saving ? t('admin.brief.edit.saving') : t('admin.brief.edit.save')}</Button>
            <SavedTick show={tick && !dirty} />
            {dirty && missing ? <span className="hda-dim hda-small">{t('admin.brief.edit.missing')}</span> : null}
            <Status status={feedback} />
          </div>
        </form>

        <aside className="hda-split__aside" aria-label={t('admin.brief.preview.label')}>
          <BriefPreviewPane brief={saved} version={version} nameOf={nameOf} />
        </aside>
      </div>
    </div>
  );
}

type Edit = (patch: (brief: Brief) => Brief) => void;

function Says({ draft, edit }: { draft: Brief; edit: Edit }) {
  const move = (index: number, by: number) => edit((b) => {
    const sections = [...b.sections];
    const [item] = sections.splice(index, 1);
    sections.splice(index + by, 0, item!);
    return { ...b, sections };
  });
  return (
    <FieldGroup legend={t('admin.brief.says.legend')} hint={t('admin.brief.says.hint')}>
      <ol className="hda-brief__sections">
        {draft.sections.map((section, index) => (
          <li key={section.id} className="hda-brief__section">
            <Switch
              checked={section.on}
              label={sectionLabel(section.id)}
              onChange={(on) => edit((b) => ({ ...b, sections: b.sections.map((s) => (s.id === section.id ? { ...s, on } : s)) }))}
            />
            <span className="hda-brief__section-name">
              {sectionLabel(section.id)}
              {NOT_YET.has(section.id) ? <span className="hda-dim hda-small"> {t('admin.brief.says.notYet')}</span> : null}
            </span>
            <Button size="sm" variant="quiet" icon disabled={index === 0} aria-label={t('admin.brief.says.up', { name: sectionLabel(section.id) })} onClick={() => move(index, -1)}><ArrowUp aria-hidden="true" /></Button>
            <Button size="sm" variant="quiet" icon disabled={index === draft.sections.length - 1} aria-label={t('admin.brief.says.down', { name: sectionLabel(section.id) })} onClick={() => move(index, 1)}><ArrowDown aria-hidden="true" /></Button>
          </li>
        ))}
      </ol>
    </FieldGroup>
  );
}

function Speaks({ draft, edit }: { draft: Brief; edit: Edit }) {
  return (
    <FieldGroup legend={t('admin.brief.speaks.legend')} hint={t('admin.brief.speaks.hint')}>
      <Field label={t('admin.brief.speaks.on')} inline as="div">
        <Switch checked={draft.speaks.on} label={t('admin.brief.speaks.on')} onChange={(on) => edit((b) => ({ ...b, speaks: { ...b.speaks, on } }))} />
      </Field>
      <Field
        label={t('admin.brief.voice.label')}
        as="div"
        hint={draft.speaks.voice === 'short' ? t('admin.brief.voice.shortHint') : t('admin.brief.voice.fullHint')}
      >
        <Segmented
          label={t('admin.brief.voice.label')}
          value={draft.speaks.voice}
          options={[{ value: 'short', label: t('admin.brief.voice.short') }, { value: 'full', label: t('admin.brief.voice.full') }]}
          onChange={(voice) => edit((b) => ({ ...b, speaks: { ...b.speaks, voice } }))}
        />
      </Field>
    </FieldGroup>
  );
}

function triggerLine(trigger: BriefTrigger): string {
  const parts: string[] = [];
  if (trigger.hold_s) parts.push(t('admin.brief.trigger.after', { minutes: Math.round(trigger.hold_s / 60) || 1 }));
  if (trigger.on_days === 'workdays') parts.push(t('admin.brief.trigger.onWorkdays'));
  if (trigger.on_days === 'days_off') parts.push(t('admin.brief.trigger.onDaysOff'));
  return parts.join(t('admin.brief.trigger.join'));
}

function When({ draft, edit, nameOf }: { draft: Brief; edit: Edit; nameOf: (entity: string) => string }) {
  const [adding, setAdding] = useState<BriefTriggerKind>('left_bedroom');
  const setWhen = (patch: Partial<Brief['when']>) => edit((b) => ({ ...b, when: { ...b.when, ...patch } }));
  const setTrigger = (index: number, patch: Partial<BriefTrigger>) =>
    edit((b) => ({ ...b, when: { ...b.when, triggers: b.when.triggers.map((t, i) => (i === index ? { ...t, ...patch } : t)) } }));
  const guard = (kind: BriefGuardKind) => draft.when.never_when.find((g) => g.kind === kind);
  return (
    <FieldGroup legend={t('admin.brief.when.legend')} hint={t('admin.brief.when.hint')}>
      <div className="hda-brief__window">
        <Field label={t('admin.brief.when.from')}>
          <Input type="time" value={draft.when.start} onChange={(event) => { const start = event.target.value; setWhen({ start }); }} />
        </Field>
        <Field label={t('admin.brief.when.until')}>
          <Input type="time" value={draft.when.end} onChange={(event) => { const end = event.target.value; setWhen({ end }); }} />
        </Field>
      </div>
      <Field label={t('admin.brief.when.days')} as="div">
        <Segmented
          label={t('admin.brief.when.days')}
          value={draft.when.days}
          options={[{ value: 'workdays', label: t('admin.brief.when.workdays') }, { value: 'every_day', label: t('admin.brief.when.everyDay') }]}
          onChange={(days) => setWhen({ days })}
        />
      </Field>
      <EntityPicker
        label={t('admin.brief.when.workday')}
        value={draft.when.workday_entity}
        domains={['binary_sensor', 'sensor', 'input_boolean', 'calendar']}
        onChange={(workday_entity) => setWhen({ workday_entity })}
      />
      <Check label={t('admin.brief.when.once')} checked={draft.when.once_a_day} onChange={(event) => setWhen({ once_a_day: event.target.checked })} />

      <h3 className="hda-h3">{t('admin.brief.when.starts')}</h3>
      <ul className="hda-brief__triggers">
        {draft.when.triggers.map((trigger, index) => (
          <li key={`${index}-${trigger.kind}-${trigger.entity ?? trigger.at ?? ''}`} className="hda-brief__trigger">
            <span className="hda-brief__trigger-kind">
              {triggerLabel(trigger.kind)}
              {trigger.person && draft.people.length > 1 ? ` ${t('admin.brief.trigger.whose', { name: isolate(nameOf(trigger.person)) })}` : ''}
              {triggerLine(trigger) ? <span className="hda-dim hda-small"> {triggerLine(trigger)}</span> : null}
            </span>
            {trigger.kind === 'time' ? (
              <Field label={t('admin.brief.when.at')}>
                <Input type="time" value={trigger.at ?? ''} onChange={(event) => { const at = event.target.value; setTrigger(index, { at }); }} />
              </Field>
            ) : (
              <EntityPicker label={t('admin.brief.when.sensor')} allowClear={false} value={trigger.entity} onChange={(entity) => setTrigger(index, { entity })} />
            )}
            <Button
              size="sm"
              variant="quiet"
              icon
              aria-label={t('admin.brief.trigger.remove', { name: triggerLabel(trigger.kind) })}
              onClick={() => edit((b) => ({ ...b, when: { ...b.when, triggers: b.when.triggers.filter((_, i) => i !== index) } }))}
            >
              <X aria-hidden="true" />
            </Button>
          </li>
        ))}
      </ul>
      <div className="hda-brief__add">
        <Field label={t('admin.brief.when.addStart')}>
          <Select value={adding} onChange={(event) => setAdding(event.target.value as BriefTriggerKind)}>
            {(Object.keys(TRIGGER_KEY) as BriefTriggerKind[]).map((kind) => <option key={kind} value={kind}>{triggerLabel(kind)}</option>)}
          </Select>
        </Field>
        <Button
          onClick={() => edit((b) => ({
            ...b,
            when: {
              ...b.when,
              triggers: [...b.when.triggers, {
                kind: adding, entity: null, from_states: adding === 'left_bedroom' ? ['Bedroom'] : [],
                to_states: adding === 'awake' ? ['awake'] : adding === 'first_motion' || adding === 'off_charger' ? ['on'] : [],
                hold_s: 0, at: adding === 'time' ? b.when.start : null, person: null, on_days: 'any',
              }],
            },
          }))}
        >
          <Plus aria-hidden="true" />{t('admin.brief.when.add')}
        </Button>
      </div>

      <h3 className="hda-h3">{t('admin.brief.when.never')}</h3>
      {(Object.keys(GUARD_KEY) as BriefGuardKind[]).map((kind) => {
        const current = guard(kind);
        return (
          <div key={kind} className="hda-brief__guard">
            <Check
              label={t(GUARD_KEY[kind].label)}
              checked={!!current}
              onChange={(event) => {
                const on = event.target.checked;
                setWhen({ never_when: on ? [...draft.when.never_when, { kind, entity: null }] : draft.when.never_when.filter((g) => g.kind !== kind) });
              }}
            />
            {current ? (
              <EntityPicker
                label={t(GUARD_KEY[kind].hint)}
                value={current.entity}
                onChange={(entity) => setWhen({ never_when: draft.when.never_when.map((g) => (g.kind === kind ? { ...g, entity } : g)) })}
              />
            ) : null}
          </div>
        );
      })}
    </FieldGroup>
  );
}

function RoomChecks({ rooms, value, onChange, label }: { rooms: RoomInfo[]; value: string[]; onChange: (next: string[]) => void; label: string }) {
  return (
    <div className="flex flex-wrap gap-sm" role="group" aria-label={label}>
      {rooms.map((room) => (
        <Check
          key={room.id}
          label={room.name}
          checked={value.includes(room.id)}
          onChange={(event) => onChange(event.target.checked ? [...value, room.id] : value.filter((r) => r !== room.id))}
        />
      ))}
    </div>
  );
}

/** A room that now has a speaker speaks in its own; a room no longer a speaker room is no target. */
function keepSpeakFor(speakFor: Record<string, string>, speakers: string[]): Record<string, string> {
  if (!speakers.length) return {};
  return Object.fromEntries(Object.entries(speakFor).filter(([room, target]) => !speakers.includes(room) && speakers.includes(target)));
}

/** Rooms without a speaker of their own, each speaking in one that has one
 * (Home Assistant's "living room speaks in the kitchen"). Only when the brief
 * names its speaker rooms: with none named, every room is a speaker room. */
function SpeaksFor({ draft, rooms, onChange }: { draft: Brief; rooms: RoomInfo[]; onChange: (next: Record<string, string>) => void }) {
  const speakers = draft.where.speaker_rooms;
  if (!speakers.length) return null;
  const nameOf = (id: string) => rooms.find((room) => room.id === id)?.name ?? id.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());
  const without = [
    ...rooms.map((room) => room.id).filter((id) => !speakers.includes(id)),
    ...Object.keys(draft.where.speak_for).filter((id) => !rooms.some((room) => room.id === id) && !speakers.includes(id)),
  ];
  if (!without.length) return null;
  const set = (room: string, target: string) => {
    const next = { ...draft.where.speak_for };
    if (target) next[room] = target;
    else delete next[room];
    onChange(next);
  };
  return (
    <Field label={t('admin.brief.where.without')} as="div" hint={t('admin.brief.where.withoutHint')}>
      <div className="grid gap-sm sm:grid-cols-2">
        {without.map((room) => (
          <Field key={room} label={nameOf(room)}>
            <Select value={draft.where.speak_for[room] ?? ''} onChange={(event) => set(room, event.target.value)}>
              <option value="">{t('admin.brief.where.noRoom')}</option>
              {speakers.map((id) => <option key={id} value={id}>{nameOf(id)}</option>)}
            </Select>
          </Field>
        ))}
      </div>
    </Field>
  );
}

function Where({ draft, edit, rooms }: { draft: Brief; edit: Edit; rooms: RoomInfo[] }) {
  const setWhere = (patch: Partial<Brief['where']>) => edit((b) => ({ ...b, where: { ...b.where, ...patch } }));
  return (
    <FieldGroup legend={t('admin.brief.where.legend')}>
      <Check label={t('admin.brief.where.screens')} checked={draft.where.screens} onChange={(event) => setWhere({ screens: event.target.checked })} />
      {draft.where.screens ? (
        <Field label={t('admin.brief.where.onlyRooms')} as="div" hint={t('admin.brief.where.onlyRoomsHint')}>
          <RoomChecks rooms={rooms} label={t('admin.brief.where.onlyRooms')} value={draft.where.screen_rooms} onChange={(screen_rooms) => setWhere({ screen_rooms })} />
        </Field>
      ) : null}
      <Check
        label={t('admin.brief.where.tv')}
        checked={draft.where.tv_minutes !== null}
        onChange={(event) => setWhere({ tv_minutes: event.target.checked ? 120 : null })}
      />
      {draft.where.tv_minutes !== null ? (
        <Field label={t('admin.brief.where.tvMinutes')} className="max-w-48">
          <Input type="number" min={5} max={480} value={draft.where.tv_minutes} onChange={(event) => setWhere({ tv_minutes: Number(event.target.value) || 5 })} />
        </Field>
      ) : null}
      <Check label={t('admin.brief.where.speakers')} checked={draft.where.speakers} onChange={(event) => setWhere({ speakers: event.target.checked })} />
      {draft.where.speakers ? (
        <>
          <Field label={t('admin.brief.where.speakerRooms')} as="div" hint={t('admin.brief.where.speakerRoomsHint')}>
            <RoomChecks rooms={rooms} label={t('admin.brief.where.speakerRooms')} value={draft.where.speaker_rooms} onChange={(speaker_rooms) => setWhere({ speaker_rooms, speak_for: keepSpeakFor(draft.where.speak_for, speaker_rooms) })} />
          </Field>
          <SpeaksFor draft={draft} rooms={rooms} onChange={(speak_for) => setWhere({ speak_for })} />
          <Field label={t('admin.brief.where.otherwise')}>
            <Select value={draft.where.default_room ?? ''} onChange={(event) => setWhere({ default_room: event.target.value || null })}>
              <option value="">{t('admin.brief.where.nowhere')}</option>
              {rooms.map((room) => <option key={room.id} value={room.id}>{room.name}</option>)}
            </Select>
          </Field>
          {draft.where.room_from.length ? (
            <p className="hda-fieldset__hint" title={draft.where.room_from.map((s) => s.entity).join(', ')}>
              {t('admin.brief.where.roomFrom', { count: draft.where.room_from.length })}
            </p>
          ) : null}
        </>
      ) : null}
      <Check label={t('admin.brief.where.phones')} checked={draft.where.phones} onChange={(event) => setWhere({ phones: event.target.checked })} />
    </FieldGroup>
  );
}

const DEVICE_OF: Record<string, DeviceKind> = { wall: 'wall', tablet: 'tablet', browser: 'browser', phone: 'phone' };

function when(at: string): string {
  const date = new Date(at);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleString(formatLocale(), { weekday: 'short', hour: 'numeric', minute: '2-digit' });
}

function BriefPreviewPane({ brief, version, nameOf }: { brief: Brief; version: number; nameOf: (entity: string) => string }) {
  const house = useHouseStatus();
  const [panels, setPanels] = useState<PanelInfo[]>([]);
  const [roomBoards, setRoomBoards] = useState<Record<string, string | null>>({});
  const [screenId, setScreenId] = useState<string>('');
  const [person, setPerson] = useState<string | null>(brief.people[0] ?? null);
  const [voice, setVoice] = useState<'short' | 'full'>(brief.speaks.voice);
  const [preview, setPreview] = useState<BriefPreview | null>(null);
  const [shadow, setShadow] = useState<{ entries: ShadowEntry[]; summary: { mornings: number; matched: number } } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  // A save can change who it is for and its voice: follow it.
  useEffect(() => {
    setPerson((current) => (current && brief.people.includes(current) ? current : brief.people[0] ?? null));
  }, [brief.people]);
  useEffect(() => { setVoice(brief.speaks.voice); }, [brief.speaks.voice]);

  useEffect(() => {
    void Promise.all([api.listPanels(), api.listRooms()]).then(([listed, roomList]) => {
      setPanels(listed.panels);
      setRoomBoards(Object.fromEntries(roomList.rooms.map((room) => [room.id, room.board_id ?? null])));
    }).catch(() => undefined);
  }, []);

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.briefPreview(brief.id, person), api.briefShadow(brief.id)])
      .then(([words, log]) => { if (!cancelled) { setPreview(words); setShadow(log); setProblem(null); } })
      .catch((cause) => { if (!cancelled) setProblem((cause as ApiError).message); });
    return () => { cancelled = true; };
  }, [brief.id, person, version]);

  const kinds = Object.fromEntries((house?.screens ?? []).map((s) => [s.id, s.kind]));
  const choices = panels.filter((panel) => (panel.dashboard_id ?? roomBoards[panel.room_id ?? '']) && DEVICE_OF[kinds[panel.id] ?? 'wall']);
  const inRoom = choices.find((panel) => brief.where.screen_rooms.includes(panel.room_id ?? ''));
  const shown = choices.find((panel) => panel.id === screenId) ?? inRoom ?? choices[0];
  const board = shown ? (shown.dashboard_id ?? roomBoards[shown.room_id ?? ''] ?? null) : null;

  return (
    <div className="hda-brief__preview">
      {choices.length ? (
        <>
          <Field label={t('admin.brief.preview.showOn')}>
            <Select value={shown?.id ?? ''} onChange={(event) => setScreenId(event.target.value)}>
              {choices.map((panel) => <option key={panel.id} value={panel.id}>{panel.name}</option>)}
            </Select>
          </Field>
          <DevicePreview
            key={version}
            boardId={board}
            kind={DEVICE_OF[kinds[shown?.id ?? ''] ?? 'wall'] ?? 'wall'}
            title={t('admin.brief.preview.title', { screen: shown ? isolate(shown.name) : t('admin.brief.preview.aScreen'), whose: person ? 'person' : 'house', name: person ? isolate(nameOf(person)) : '' })}
            query={{ morning: '1', ...(person ? { person } : {}) }}
          />
          <p className="hda-dim hda-small">{t('admin.brief.preview.today')}</p>
        </>
      ) : (
        <p className="hda-dim hda-small">{t('admin.brief.preview.noScreen')}</p>
      )}
      {brief.people.length > 1 ? (
        <Field label={t('admin.brief.preview.whose')} as="div">
          <Segmented label={t('admin.brief.preview.whose')} value={person ?? ''} options={brief.people.map((p) => ({ value: p, label: nameOf(p) }))} onChange={(p) => setPerson(p)} />
        </Field>
      ) : null}

      <h3 className="hda-h3">{t('admin.brief.preview.now')}</h3>
      <Segmented label={t('admin.brief.voice.label')} value={voice} options={[{ value: 'short', label: t('admin.brief.voice.short') }, { value: 'full', label: t('admin.brief.voice.full') }]} onChange={setVoice} />
      {problem ? <Status status={{ tone: 'error', message: problem }} /> : null}
      {preview ? (
        <>
          <blockquote className="hda-brief__words">{preview.words[voice]}</blockquote>
          {voice === 'short' ? <p className="hda-dim hda-small">{t('admin.brief.preview.shortLive')}</p> : null}
          <p className="hda-brief__now">{preview.now.sentence}</p>
        </>
      ) : !problem ? <Status status={{ tone: 'busy', message: t('admin.brief.preview.reading') }} /> : null}
      <div className="hda-row">
        <Button aria-disabled="true" aria-describedby="brief-run-why" onClick={() => undefined}>{t('admin.brief.preview.run')}</Button>
      </div>
      <p className="hda-dim hda-small" id="brief-run-why">{t('admin.brief.preview.runWhy')}</p>

      <h3 className="hda-h3">{t('admin.brief.log.title')}</h3>
      {shadow ? (
        shadow.entries.length ? (
          <>
            <p className="hda-brief__summary">
              {shadow.summary.mornings
                ? t('admin.brief.log.matched', { matched: shadow.summary.matched, count: shadow.summary.mornings })
                : t('admin.brief.log.none')}
            </p>
            <ol className="hda-brief__log">
              {shadow.entries.slice(0, 12).map((entry, index) => (
                <li key={`${entry.at}-${index}`} data-kind={entry.kind}>
                  <time dateTime={entry.at}>{when(entry.at)}</time>
                  <span>{entry.sentence}</span>
                </li>
              ))}
            </ol>
          </>
        ) : (
          <p className="hda-empty" data-nothing-to-do="">{t('admin.brief.log.empty')}</p>
        )
      ) : null}
    </div>
  );
}
