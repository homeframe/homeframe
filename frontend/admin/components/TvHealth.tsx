/**
 * How the TVs have been — the last 24 hours per TV, and the morning check-in.
 *
 * Every day at 7:45 the server looks back over the night and tells Home
 * Assistant only if something went wrong (a crash, a long time without the
 * server, a morning screen that was expected and did not show; through the day,
 * a TV still on after its morning screen, for one set to go off). This page
 * shows that report, can run it now, and has each TV's own day underneath.
 * It refreshes itself every 30 seconds.
 */

import { useCallback, useEffect, useState } from 'react';

import { ApiError } from '../api';
import { tvHub, type TvCheckin, type TvHealthInfo } from '../tvhub';
import { Button, Chip, Empty, EmptyState, Status } from './ui/ad';
import { Section } from './Shell';
import { useAction } from './action';
import { t } from '../../src/core/i18n.js';

const time = (ts: number | null | undefined) =>
  ts ? new Date(ts * 1000).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }) : '—';
const when = (ts: number | null | undefined) =>
  ts ? new Date(ts * 1000).toLocaleString('en-US', { weekday: 'short', hour: 'numeric', minute: '2-digit' }) : '—';

/** Each event kind's id in the catalog. */
const EVENT_LABEL: Record<string, string> = {
  connect: 'admin.tvHealth.event.connect',
  disconnect: 'admin.tvHealth.event.disconnect',
  crash: 'admin.tvHealth.event.crash',
  screen_on: 'admin.tvHealth.event.screenOn',
  screen_off: 'admin.tvHealth.event.screenOff',
  morning_shown: 'admin.tvHealth.event.morningShown',
  updated: 'admin.tvHealth.event.updated',
  update_failed: 'admin.tvHealth.event.updateFailed',
  migrated: 'admin.tvHealth.event.migrated',
  migration_rolled_back: 'admin.tvHealth.event.migrationRolledBack',
  migration_old_kept: 'admin.tvHealth.event.migrationOldKept',
};

/** An event's words, from the catalog; a kind it does not know as it is. */
function eventLabel(kind: string): string {
  if (kind === 'restart') return t('admin.tvHealth.event.restart');
  if (kind === 'asked_restart') return t('admin.tvHealth.event.askedRestart');
  const id = EVENT_LABEL[kind];
  return id ? t(id) : kind;
}


function TvDay({ tv }: { tv: TvHealthInfo }) {
  const [open, setOpen] = useState(false);
  const state = tv.state ?? {};
  const fine = tv.online && !tv.crashes && !tv.long_offline.length;
  return (
    <article className="hda-surface hda-surface--tight grid content-start gap-sm" aria-label={tv.name}>
      <div className="hda-row">
        <strong dir="auto">{tv.name}</strong>
        <span className="hda-grow" />
        <Chip tone={fine ? 'ok' : 'warn'}>{t(!tv.online ? 'admin.tvHealth.chip.offline' : fine ? 'admin.tvHealth.chip.healthy' : 'admin.tvHealth.chip.look')}</Chip>
      </div>
      {/* Label column, value column. */}
      <dl className="m-0 grid grid-cols-[auto_minmax(0,1fr)] gap-x-sm gap-y-3xs text-sm [&_dd]:m-0 [&_dd]:[overflow-wrap:anywhere] [&_dt]:text-ink-2">
        <dt>{t('admin.tvHealth.day.last24')}</dt>
        <dd>
          {t('admin.tvHealth.day.counts', { reconnects: tv.reconnects, crashes: tv.crashes, minutes: String(tv.offline_minutes) })}
        </dd>
        <dt>{t('admin.tvHealth.day.ha')}</dt>
        <dd>{state.ha_connected ? t('admin.tvHealth.day.haConnected') : state.ha_connected === false ? t('admin.tvHealth.day.haDisconnected') : '—'}</dd>
        <dt>App</dt>
        <dd>{tv.version || '—'}{state.safe_mode ? ' · safe mode' : ''}</dd>
        {(tv.morning_shown || tv.morning_check?.expected || tv.morning_check?.off_after) && (
          <>
            <dt>{t('admin.tvHealth.day.morning')}</dt>
            <dd>{tv.morning_shown ? t('admin.tvHealth.day.morningAt', { time: time(tv.morning_shown) }) : t('admin.tvHealth.day.morningNot')}</dd>
          </>
        )}
        <dt>Screen</dt>
        <dd>
          {tv.screen_on.length ? `on ${time(tv.screen_on.at(-1))}` : '—'}
          {tv.screen_off.length ? ` · off ${time(tv.screen_off.at(-1))}` : ''}
        </dd>
      </dl>
      {tv.long_offline.map((span) => (
        <p key={span.from} className="hda-small m-0 text-warn">{t('admin.tvHealth.notConnected', { from: when(span.from), to: time(span.to) })}</p>
      ))}
      <div>
        <Button size="tiny" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? t('admin.tvHealth.hideEvents') : t('admin.tvHealth.showEvents')}</Button>
      </div>
      {open && (
        <ol className="m-0 grid list-none gap-2xs p-0 text-xs [&_time]:me-1.5 [&_time]:text-ink-2 [&_time]:tabular-nums">
          {tv.last_events.slice().reverse().map((event, index) => (
            <li key={`${event.ts}-${index}`}>
              <time>{when(event.ts)}</time> {eventLabel(event.kind)}
              {event.detail && event.kind === 'crash' ? `: ${event.detail.split('\n')[0]}` : ''}
            </li>
          ))}
        </ol>
      )}
    </article>
  );
}

export function TvHealth() {
  const [data, setData] = useState<{ tvs: TvHealthInfo[]; checkin: TvCheckin | null } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { status, run, busy } = useAction();

  const load = useCallback(async () => {
    try {
      setData(await tvHub.health());
      setError(null);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : String(cause));
    }
  }, []);
  useEffect(() => {
    load();
    const timer = setInterval(load, 30_000);
    return () => clearInterval(timer);
  }, [load]);

  const checkNow = () =>
    run('Checking…', async () => {
      const report = await tvHub.runCheckin();
      await load();
      return report.problems.length ? t('admin.tvHealth.checked.problems', { count: report.problems.length }) : t('admin.tvHealth.checked.fine');
    });

  if (!data) return error ? <Status status={{ tone: 'error', message: error }} /> : <Empty nothingToDo>Loading…</Empty>;
  const checkin = data.checkin;
  return (
    <>
      {/* Once loaded, a failed refresh still says so: the numbers below are then old. */}
      {error ? <Status status={{ tone: 'error', message: t('admin.tvHealth.refreshError', { error }) }} /> : null}
      <Section
        id="tv-checkin"
        title={t('admin.tvHealth.checkin.title')}
        hint={t('admin.tvHealth.checkin.hint')}
        actions={
          <Button size="sm" onClick={checkNow} disabled={busy} state={busy ? 'loading' : 'idle'}>
            {busy ? 'Checking…' : t('admin.tvHealth.checkin.now')}
          </Button>
        }
      >
        {!checkin ? (
          <Empty nothingToDo>{t('admin.tvHealth.checkin.none')}</Empty>
        ) : checkin.problems.length === 0 ? (
          <p className="hda-row">
            <Chip tone="ok">{t('admin.tvHealth.checkin.fine')}</Chip>
            <span className="hda-dim hda-small">({checkin.day})</span>
          </p>
        ) : (
          <ul className="m-0 grid list-none justify-items-start gap-xs p-0" aria-label="Problems">
            {checkin.problems.map((problem) => (
              <li key={problem}><Chip tone="warn">{problem}</Chip></li>
            ))}
          </ul>
        )}
        <Status status={status} />
      </Section>
      <Section id="tv-days" title={t('admin.tvHealth.days.title')}>
        {data.tvs.filter((tv) => tv.version).length === 0 ? (
          <EmptyState
            title={t('admin.tvHealth.days.none')}
            action={<a className="hda-btn hda-btn--primary" href="#/screens/add">{t('admin.tvHealth.days.add')}</a>}
          >
            {t('admin.tvHealth.days.noneBody')}
          </EmptyState>
        ) : (
          <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,21rem),1fr))] gap-md">
            {/* A TV that has never run the app (no version) has no day to show. */}
            {data.tvs.filter((tv) => tv.version).map((tv) => <TvDay key={tv.id} tv={tv} />)}
          </div>
        )}
      </Section>
    </>
  );
}
