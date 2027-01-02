/**
 * Photos on a Samsung Frame TV in Art Mode (#398, backend api/art_tvs.py),
 * at the end of Pictures: the TVs paired here, whose photos each shows and
 * how often they change, and what the last look at each came to, in words.
 *
 * Adding one asks the TV, which shows its own Allow prompt; the first one
 * added turns the feature on. A new TV shows nothing until somebody has
 * looked at its photos here and switched it on.
 */

import { useCallback, useEffect, useState } from 'react';

import { ApiError } from '../api';
import { artTvsApi, type ArtTv, type ArtTvs, type ArtTvSettings } from '../api/artTvs';
import { tvHub, type TvAlbum } from '../tvhub';
import { isolate } from '../../src/core/format.js';
import { t } from '../../src/core/i18n.js';
import { when } from '../lib/integrations';
import { useAction } from './action';
import { LeaveOutPeople } from './screen/LeaveOutPeople';
import { PhotoRulesFields } from './screen/PhotoRulesFields';
import { Section } from './Shell';
import { Button, Check, EmptyState, Field, FieldGroup, Input, Note, Select, Status } from './ui/ad';
import { confirmDialog } from './ui/confirm';

/** What a look at the TV came to (art_tv/service.py `OUTCOMES`). */
const OUTCOMES = new Set([
  'changed', 'off', 'unsure', 'watching', 'slideshow', 'upright', 'no_photos', 'other_tv', 'too_old', 'left_art',
  'not_shown', 'cannot_delete', 'not_paired', 'no_answer', 'storage_full', 'busy', 'terms', 'failed',
]);
/** Why the server refused (api/art_tvs.py `_WHY`). */
const REFUSALS = new Set([
  'unreachable', 'not_paired', 'standby', 'no_art', 'other_tv', 'known', 'full', 'off', 'address',
]);

export const outcomeWords = (outcome: string): string =>
  t(`admin.frameTvs.outcome.${OUTCOMES.has(outcome) ? outcome : 'failed'}`);

/** The refusal in the admin's language, or the error as it came. */
function said(cause: unknown): Error {
  const body = cause instanceof ApiError ? (cause.detail as { detail?: unknown } | undefined)?.detail : undefined;
  const { code, error } = (typeof body === 'object' && body !== null ? body : {}) as { code?: string; error?: string };
  if (code && REFUSALS.has(code)) return new Error(t(`admin.frameTvs.refused.${code}`));
  if (error) return new Error(error);
  return cause instanceof Error ? cause : new Error(String(cause));
}

function statusWords(tv: ArtTv): string {
  const { outcome, changed_at: changed } = tv.status;
  if (!tv.on) return t('admin.frameTvs.status.paused');
  if (!outcome) return t('admin.frameTvs.status.waiting');
  if (outcome === 'changed' && changed) {
    return t('admin.frameTvs.status.changed', { when: when(changed) });
  }
  return outcomeWords(outcome);
}

const settingsOf = (tv: ArtTv): ArtTvSettings => ({
  name: tv.name, on: tv.on, every: tv.every, room_id: tv.room_id, albums: tv.albums,
  leave_out: tv.leave_out, rules: tv.rules, trust_standby: tv.trust_standby,
});

type Whose = 'house' | 'own' | `room:${string}`;
const whoseOf = (tv: ArtTvSettings): Whose => (tv.room_id ? `room:${tv.room_id}` : tv.albums.length ? 'own' : 'house');

function TvSettings({ tv, rooms, onSaved, onClose }: {
  tv: ArtTv;
  rooms: ArtTvs['rooms'];
  onSaved: (next: ArtTvs) => void;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState<ArtTvSettings>(settingsOf(tv));
  const [whose, setWhose] = useState<Whose>(whoseOf(tv));
  const [albums, setAlbums] = useState<TvAlbum[] | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const { status, run, busy } = useAction();
  const set = (patch: Partial<ArtTvSettings>) => setDraft((was) => ({ ...was, ...patch }));

  useEffect(() => {
    tvHub.listAlbums()
      .then((list) => setAlbums(Array.isArray(list) ? list : []))
      .catch((cause: Error) => { setAlbums([]); setFailure(t('admin.frame.albums.failed', { error: cause.message })); });
  }, []);

  const sent: ArtTvSettings = {
    ...draft,
    name: draft.name.trim(),
    room_id: whose.startsWith('room:') ? whose.slice(5) : null,
    albums: whose === 'own' ? draft.albums : [],
  };
  const ready = Boolean(sent.name) && (whose !== 'own' || sent.albums.length > 0);
  const changed = JSON.stringify(sent) !== JSON.stringify(settingsOf(tv));
  const toggle = (id: string) =>
    set({ albums: draft.albums.includes(id) ? draft.albums.filter((album) => album !== id) : [...draft.albums, id] });

  return (
    <FieldGroup legend={t('admin.frameTvs.settings.legend', { name: isolate(tv.name) })}>
      <Check
        label={t('admin.frameTvs.on.label')}
        checked={draft.on}
        onChange={(event) => set({ on: event.target.checked })}
      />
      <Field label={t('admin.frameTvs.name.label')}>
        <Input value={draft.name} maxLength={64} onChange={(event) => set({ name: event.target.value })} />
      </Field>
      <Field label={t('admin.frameTvs.every.label')} hint={t('admin.frameTvs.every.hint')}>
        <Select value={String(draft.every)} onChange={(event) => set({ every: Number(event.target.value) as ArtTvSettings['every'] })}>
          <option value="24">{t('admin.frameTvs.every.day')}</option>
          {[12, 6, 3].map((count) => (
            <option key={count} value={count}>{t('admin.frameTvs.every.hours', { count })}</option>
          ))}
        </Select>
      </Field>
      <Field label={t('admin.frameTvs.whose.label')}>
        <Select value={whose} onChange={(event) => setWhose(event.target.value as Whose)}>
          <option value="house">{t('admin.frameTvs.whose.house')}</option>
          <option value="own">{t('admin.frameTvs.whose.own')}</option>
          {rooms.map((room) => (
            <option key={room.id} value={`room:${room.id}`}>{t('admin.frameTvs.whose.room', { name: isolate(room.name) })}</option>
          ))}
        </Select>
      </Field>
      {whose === 'own' ? (
        <>
          <Field label={t('admin.frame.albums.label')} hint={t('admin.frameTvs.albums.hint')} error={failure ?? undefined} as="div">
            <div className="hda-row hda-wrap">
              {albums === null ? <span className="hda-dim">{t('admin.frame.albums.loading')}</span> : albums.map((album) => (
                <Check
                  key={album.id}
                  label={`${album.name} (${album.count})`}
                  checked={draft.albums.includes(album.id)}
                  onChange={() => toggle(album.id)}
                />
              ))}
            </div>
          </Field>
          <PhotoRulesFields value={draft.rules} onChange={(rules) => set({ rules })} />
        </>
      ) : null}
      <LeaveOutPeople
        label={t('admin.frame.leaveOut.label')}
        hint={t('admin.frameTvs.leaveOut.hint')}
        value={draft.leave_out}
        onChange={(ids) => set({ leave_out: ids })}
      />
      {tv.standby_in_art ? (
        <>
          <Check
            label={t('admin.frameTvs.standby.label')}
            checked={draft.trust_standby}
            onChange={(event) => set({ trust_standby: event.target.checked })}
          />
          <p className="hda-field__hint">{t('admin.frameTvs.standby.hint')}</p>
        </>
      ) : null}
      <div className="hda-row">
        <Button
          variant="primary"
          disabled={!changed || !ready || busy}
          state={busy ? 'loading' : 'idle'}
          onClick={() => run(t('admin.frameTvs.saving'), async () => {
            onSaved(await artTvsApi.save(tv.id, sent).catch((cause) => { throw said(cause); }));
            return t('admin.frameTvs.saved');
          })}
        >
          {t('admin.frameTvs.save')}
        </Button>
        <Button variant="quiet" disabled={busy} onClick={onClose}>{t('admin.frameTvs.close')}</Button>
        <Status status={status} className="hda-grow" />
      </div>
    </FieldGroup>
  );
}

function TvRow({ tv, all, open, onOpen, onChange, onRemoved }: {
  tv: ArtTv;
  all: ArtTvs;
  open: boolean;
  onOpen: (open: boolean) => void;
  onChange: (next: ArtTvs) => void;
  onRemoved: (next: ArtTvs, message: string) => void;
}) {
  const { status, run, busy } = useAction();
  const name = isolate(tv.name);
  const stopped = tv.status.stopped !== '' || !tv.paired;

  const change = () => run(t('admin.frameTvs.change.busy'), async () => {
    const next = await artTvsApi.change(tv.id).catch((cause) => { throw said(cause); });
    onChange(next);
    if (next.outcome !== 'changed') throw new Error(outcomeWords(next.outcome));
    return t('admin.frameTvs.change.done');
  });
  const pair = () => run(t('admin.frameTvs.pairing'), async () => {
    onChange(await artTvsApi.pair(tv.id).catch((cause) => { throw said(cause); }));
    return t('admin.frameTvs.paired');
  });
  const remove = async () => {
    if (!(await confirmDialog({
      title: t('admin.frameTvs.remove.title', { name }),
      body: t('admin.frameTvs.remove.body'),
      action: t('admin.frameTvs.remove.button'),
    }))) return;
    await run(t('admin.frameTvs.remove.busy'), async () => {
      const next = await artTvsApi.remove(tv.id);
      const message = next.left
        ? t('admin.frameTvs.remove.left', { name, count: next.left }) : t('admin.frameTvs.remove.done', { name });
      onRemoved(next, message);
      return message;
    });
  };

  return (
    <li className="grid gap-sm">
      <div className="hda-row hda-wrap items-center gap-sm">
        <span className="hda-grow">
          <span className="hda-table__name">{tv.name}</span>{' '}
          {tv.model ? <span className="hda-dim hda-small">{tv.model}</span> : null}
          <span className={`hda-small block ${stopped ? 'text-alert' : 'hda-dim'}`}>{statusWords(tv)}</span>
        </span>
        {tv.status.stopped === 'not_paired' ? (
          <Button size="sm" disabled={busy} aria-label={t('admin.frameTvs.pairAgain.of', { name })} onClick={pair}>
            {t('admin.frameTvs.pairAgain')}
          </Button>
        ) : tv.on && all.feature_on ? (
          <Button size="sm" disabled={busy} aria-label={t('admin.frameTvs.change.of', { name })} onClick={change}>
            {t('admin.frameTvs.change')}
          </Button>
        ) : null}
        <Button size="sm" aria-expanded={open} aria-label={t('admin.frameTvs.settings.of', { name })} onClick={() => onOpen(!open)}>
          {t('admin.frameTvs.settings')}
        </Button>
        <Button size="sm" variant="danger" disabled={busy} aria-label={t('admin.frameTvs.remove.of', { name })} onClick={remove}>
          {t('admin.frameTvs.remove.button')}
        </Button>
      </div>
      {status ? <Status status={status} /> : null}
      {open ? <TvSettings tv={tv} rooms={all.rooms} onSaved={onChange} onClose={() => onOpen(false)} /> : null}
    </li>
  );
}

export function FrameTvs() {
  const [all, setAll] = useState<ArtTvs | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [host, setHost] = useState('');
  const { status, setStatus, run, busy } = useAction();

  const load = useCallback(() => {
    artTvsApi.list()
      .then(setAll)
      .catch((cause) => setStatus({ tone: 'error', message: said(cause).message }));
  }, [setStatus]);
  useEffect(load, [load]);

  const add = () => run(t('admin.frameTvs.pairing'), async () => {
    const before = new Set(all?.tvs.map((tv) => tv.id));
    const next = await artTvsApi.add(host.trim()).catch((cause) => { throw said(cause); });
    setAll(next);
    setHost('');
    setOpen(next.tvs.find((tv) => !before.has(tv.id))?.id ?? null);
    return t('admin.frameTvs.added');
  });

  const form = (
    <div className="hda-row hda-wrap items-end gap-sm">
      <Input
        className="hda-grow w-auto flex-[1_1_12rem]"
        aria-label={t('admin.frameTvs.address.label')}
        placeholder={t('admin.frameTvs.address.label')}
        inputMode="decimal"
        autoComplete="off"
        value={host}
        onChange={(event) => setHost(event.target.value)}
      />
      <Button variant="primary" disabled={!host.trim() || busy} state={busy ? 'loading' : 'idle'} onClick={add}>
        {t('admin.frameTvs.add')}
      </Button>
    </div>
  );

  return (
    <Section id="frame-tvs" title={t('admin.frameTvs.title')} hint={t('admin.frameTvs.hint')}>
      {all === null && !status ? <p className="hda-empty">{t('admin.frameTvs.loading')}</p> : null}
      {all && all.tvs.length > 0 && !all.feature_on ? <Note>{t('admin.frameTvs.featureOff')}</Note> : null}
      {all && all.tvs.length > 0 ? (
        <>
          <ul className="m-0 grid list-none gap-md p-0">
            {all.tvs.map((tv) => (
              <TvRow
                key={tv.id}
                tv={tv}
                all={all}
                open={open === tv.id}
                onOpen={(now) => setOpen(now ? tv.id : null)}
                onChange={setAll}
                onRemoved={(next, message) => { setAll(next); setStatus({ tone: 'ok', message }); }}
              />
            ))}
          </ul>
          <Field as="div" label={t('admin.frameTvs.another')} hint={t('admin.frameTvs.address.hint')}>{form}</Field>
        </>
      ) : null}
      {all && all.tvs.length === 0 ? (
        <EmptyState title={t('admin.frameTvs.none')} action={form}>{t('admin.frameTvs.address.hint')}</EmptyState>
      ) : null}
      <Status status={status} />
    </Section>
  );
}
