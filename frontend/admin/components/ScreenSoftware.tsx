/**
 * Settings → System → Wall screens: the Raspberry Pi and mini PC screens' software and system updates
 * (backend api/screen_updates.py, ADMIN-UX-PLAN §16.3), and the same facts on
 * one screen's Device tab.
 *
 * An update installs beside the running version on the Pi, which switches to
 * it and back again by itself if the new one does not start within three
 * minutes; the row then says what it kept. "Update all screens" updates one
 * screen first and the rest once it has kept the new version.
 *
 * A Pi set up before updates existed cannot update from here: its row asks
 * for a reinstall instead of offering a button that would do nothing.
 *
 * Finding Homeframe: adopted screens announce the server on their own network
 * (agent relay.py), for a new screen on a network the server's own
 * announcement does not reach. On by default; one switch for the house.
 *
 * Test builds: "Allow test builds" (on for an hour) puts "Send a test build"
 * on each screen's Device tab. The screen installs it the same way as an
 * update, and the next normal update puts the release back.
 */

import { useCallback, useEffect, useState } from 'react';

import { api, type OsUpdatePolicy, type ScreenSoftware as Software, type ScreenSoftwareRow } from '../api';
import { useAction } from './action';
import { HelpLink } from './help/HelpSheet';
import { Section } from './Shell';
import { Button, Field, Input, Status, StatusWord, Switch, Table } from './ui/ad';
import { confirmDialog } from './ui/confirm';
import { isolate } from '../../src/core/format.js';
import { formatLocale, t } from '../../src/core/i18n.js';

const BUSY_POLL_MS = 10_000;

export function useScreenSoftware(): [Software | null, () => void, string | null] {
  const [data, setData] = useState<Software | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    api.screenSoftware()
      .then((found) => { setData(found); setError(null); })
      .catch((cause: Error) => setError(cause.message));
  }, []);
  useEffect(load, [load]);
  // While something is updating, read again until it settles.
  const moving = data?.screens.some((row) => row.state === 'updating' || row.state === 'queued') ?? false;
  useEffect(() => {
    if (!moving) return undefined;
    const timer = window.setInterval(load, BUSY_POLL_MS);
    return () => window.clearInterval(timer);
  }, [moving, load]);
  return [data, load, error];
}

/** Where a screen's software stands, in one sentence, and how it should look. */
export function softwareState(row: ScreenSoftwareRow, shipped: string | null): { tone: 'ok' | 'idle' | 'warn' | 'alert'; text: string } {
  if (!row.ota) return { tone: 'warn', text: row.message ?? t('admin.updates.sw.reinstall') };
  if (row.state === 'updating' && row.channel === 'test') return { tone: 'idle', text: t('admin.updates.sw.installingTest') };
  if (row.state === 'updating') {
    return { tone: 'idle', text: t('admin.updates.sw.updatingTo', { version: shipped ?? t('admin.updates.sw.newVersion') }) };
  }
  if (row.state === 'queued') return { tone: 'idle', text: t('admin.updates.sw.queued') };
  if (row.state === 'failed') return { tone: 'alert', text: row.message ?? t('admin.updates.sw.failed') };
  if (isTestBuild(row.version)) return { tone: 'warn', text: t('admin.updates.sw.testBuild') };
  if (row.current) return { tone: 'ok', text: t('admin.updates.sw.current') };
  if (row.message) return { tone: 'warn', text: row.message };
  return { tone: 'warn', text: shipped ? t('admin.updates.sw.available', { version: shipped }) : t('admin.updates.sw.newer') };
}

export function isTestBuild(version: string | null | undefined): boolean {
  return Boolean(version && /\+test\.\d+$/.test(version));
}

function clock(iso: string): string {
  return new Date(iso).toLocaleTimeString(formatLocale(), { hour: '2-digit', minute: '2-digit' });
}

export function canUpdate(row: ScreenSoftwareRow, shipped: string | null): boolean {
  return Boolean(shipped) && row.ota && !row.current && row.state !== 'updating' && row.state !== 'queued';
}

function osWaiting(count: number | null): string {
  if (count === null) return '–';
  if (count === 0) return t('admin.updates.sw.noneWaiting');
  return t('admin.updates.sw.waiting', { count });
}

export function ScreenSoftware() {
  const [data, load, error] = useScreenSoftware();
  const { status, run, busy } = useAction();
  if (!data && !error) return null;
  const shipped = data?.shipped ?? null;
  const screens = data?.screens ?? [];
  const behind = screens.filter((row) => canUpdate(row, shipped));

  const updateAll = async () => {
    const [first, ...rest] = behind;
    if (!first) return;
    if (!(await confirmDialog({
      title: t('admin.updates.sw.all.confirm'),
      body: [
        t('admin.updates.sw.all.first', { name: isolate(first.name) }),
        rest.length ? t('admin.updates.sw.all.rest', { count: rest.length }) : '',
        t('admin.updates.sw.all.blank'),
      ].filter(Boolean).join(' '),
      action: t('admin.updates.sw.all.action'),
      tone: 'default',
    }))) return;
    void run(t('admin.updates.sw.all.asking'), async () => {
      const { asked, version } = await api.updateAllScreens();
      load();
      if (!asked.length) return t('admin.updates.sw.all.none');
      const name = screens.find((row) => row.id === asked[0])?.name ?? asked[0];
      const said = t('admin.updates.sw.all.started', { name, version });
      return asked.length > 1 ? `${said} ${t('admin.updates.sw.all.more', { count: asked.length - 1 })}` : said;
    });
  };

  return (
    <Section
      id="screen-software"
      title={t('admin.updates.sw.title')}
      hint={<>
        {shipped ? `${t('admin.updates.sw.shipped', { version: shipped })} ` : ''}
        {t('admin.updates.sw.how')} <HelpLink article="screen-updates">{t('admin.updates.sw.howLink')}</HelpLink>
      </>}
      actions={
        <Button disabled={busy || behind.length === 0} onClick={() => void updateAll()}>{t('admin.updates.sw.all.action')}</Button>
      }
    >
      {error ? <Status status={{ tone: 'error', message: t('admin.updates.sw.readFailed', { error }) }} /> : null}
      {data && screens.length === 0 ? (
        <p className="hda-dim m-0">{t('admin.updates.sw.none')}</p>
      ) : null}
      {screens.length > 0 ? (
        <Table className="hda-table">
          <thead>
            <tr>
              <th scope="col">{t('admin.updates.sw.col.screen')}</th>
              <th scope="col">{t('admin.updates.sw.col.version')}</th>
              <th scope="col">{t('admin.updates.sw.col.now')}</th>
              <th scope="col">{t('admin.updates.sw.os')}</th>
              <th scope="col"><span className="hda-sr-only">{t('admin.updates.sw.update')}</span></th>
            </tr>
          </thead>
          <tbody>
            {screens.map((row) => (
              <SoftwareRow key={row.id} row={row} shipped={shipped} onChanged={load} />
            ))}
          </tbody>
        </Table>
      ) : null}
      <Status status={status} />
      {data ? <OsSchedule policy={data.os} onSaved={load} /> : null}
      {data?.relay ? <Relay enabled={data.relay.enabled} onSaved={load} /> : null}
      {data ? <TestBuilds until={data.test_builds_until ?? null} onSaved={load} /> : null}
    </Section>
  );
}

function SoftwareRow({ row, shipped, onChanged }: { row: ScreenSoftwareRow; shipped: string | null; onChanged: () => void }) {
  const { status, run, busy } = useAction();
  const state = softwareState(row, shipped);
  return (
    <tr data-software={row.id}>
      <td>
        <a href={`#/screens/panel/${encodeURIComponent(row.id)}`}><b dir="auto">{row.name}</b></a>
        {row.support ? <div className="hda-dim hda-small">{row.support.sentence}</div> : null}
      </td>
      <td className="tabular-nums">{row.version ?? '–'}</td>
      <td><StatusWord tone={state.tone}>{state.text}</StatusWord><Status status={status} /></td>
      <td>{osWaiting(row.os_updates)}</td>
      <td>
        {canUpdate(row, shipped) ? (
          <Button
            size="sm"
            disabled={busy}
            onClick={() => run(t('admin.updates.sw.row.asking', { name: isolate(row.name) }), async () => {
              const { state, version } = await api.updateScreen(row.id);
              onChanged();
              if (state === 'current') return t('admin.updates.sw.row.current', { name: isolate(row.name), version });
              return t('admin.updates.sw.row.started', { name: isolate(row.name), version });
            })}
          >
            {t('admin.updates.sw.update')}
          </Button>
        ) : null}
      </td>
    </tr>
  );
}

function OsSchedule({ policy, onSaved }: { policy: OsUpdatePolicy; onSaved: () => void }) {
  const [enabled, setEnabled] = useState(policy.enabled);
  const [at, setAt] = useState(policy.at);
  const { status, run } = useAction();
  useEffect(() => { setEnabled(policy.enabled); setAt(policy.at); }, [policy.enabled, policy.at]);

  const save = (next: OsUpdatePolicy) => run(t('admin.updates.sw.saving'), async () => {
    const saved = await api.setOsUpdates(next);
    onSaved();
    return saved.enabled
      ? t('admin.updates.sw.os.savedOn', { at: saved.at })
      : t('admin.updates.sw.os.savedOff');
  });

  return (
    <div className="hda-stack" data-os-updates="">
      <h3 className="hda-h3 m-0">{t('admin.updates.sw.os')}</h3>
      <div className="hda-row flex-wrap items-end gap-sm">
        <label className="hda-row items-center gap-xs">
          <Switch
            checked={enabled}
            label={t('admin.updates.sw.os.switch')}
            onChange={(next) => { setEnabled(next); void save({ enabled: next, at }); }}
          />
          <span>{t('admin.updates.sw.os.nightly')}</span>
        </label>
        <Field label={t('admin.updates.sw.os.at')} className="w-auto">
          <Input
            type="time"
            size="sm"
            value={at}
            disabled={!enabled}
            onChange={(event) => setAt(event.target.value)}
            onBlur={() => { if (at !== policy.at && /^\d{2}:\d{2}$/.test(at)) void save({ enabled, at }); }}
          />
        </Field>
      </div>
      <p className="hda-dim hda-small m-0">{t('admin.updates.sw.os.hint')}</p>
      <Status status={status} />
    </div>
  );
}

/** New screens on another network find Homeframe through the ones already set up. */
function Relay({ enabled, onSaved }: { enabled: boolean; onSaved: () => void }) {
  const { status, run } = useAction();
  const save = (next: boolean) => run(t('admin.updates.relay.saving'), async () => {
    const saved = await api.setScreenRelay(next);
    onSaved();
    return t(saved.enabled ? 'admin.updates.relay.savedOn' : 'admin.updates.relay.savedOff');
  });
  return (
    <div className="hda-stack" data-screen-relay="">
      <h3 className="hda-h3 m-0">{t('admin.updates.relay.title')}</h3>
      <label className="hda-row items-center gap-xs">
        <Switch checked={enabled} label={t('admin.updates.relay.switch')} onChange={(next) => void save(next)} />
        <span>{t('admin.updates.relay.switch')}</span>
      </label>
      <p className="hda-dim hda-small m-0">
        {t('admin.updates.relay.hint')}{' '}
        <HelpLink article="network-discovery">{t('admin.updates.relay.help')}</HelpLink>
      </p>
      <Status status={status} />
    </div>
  );
}

/** For whoever works on Homeframe itself: try the update path on one screen. */
function TestBuilds({ until, onSaved }: { until: string | null; onSaved: () => void }) {
  const { status, run } = useAction();
  const save = (enabled: boolean) => run(t('admin.updates.sw.saving'), async () => {
    const saved = await api.setTestBuilds(enabled);
    onSaved();
    return saved.test_builds_until
      ? t('admin.updates.sw.test.savedOn', { time: clock(saved.test_builds_until) })
      : t('admin.updates.sw.test.savedOff');
  });
  return (
    <div className="hda-stack" data-test-builds="">
      <h3 className="hda-h3 m-0">{t('admin.updates.sw.test.title')}</h3>
      <label className="hda-row items-center gap-xs">
        <Switch checked={Boolean(until)} label={t('admin.updates.sw.test.switch')} onChange={(next) => void save(next)} />
        <span>{until ? t('admin.updates.sw.test.until', { time: clock(until) }) : t('admin.updates.sw.test.hour')}</span>
      </label>
      <p className="hda-dim hda-small m-0">{t('admin.updates.sw.test.hint')}</p>
      <Status status={status} />
    </div>
  );
}

/** One screen's Device tab: its version, what its Pi can do, and Update. */
export function ScreenSoftwareLine({ panelId }: { panelId: string }) {
  const [data, load] = useScreenSoftware();
  const { status, run, busy } = useAction();
  const row = data?.screens.find((entry) => entry.id === panelId);
  if (!data || !row) return null;
  const state = softwareState(row, data.shipped);
  return (
    <div className="hda-stack" data-software-line="">
      <dl className="hda-facts">
        <dt>{t('admin.updates.sw.line.software')}</dt>
        <dd><span className="tabular-nums">{row.version ?? '–'}</span> <StatusWord tone={state.tone}>{state.text}</StatusWord></dd>
        {row.support ? <><dt>{t('admin.updates.sw.line.device')}</dt><dd>{row.support.sentence}</dd></> : null}
        <dt>{t('admin.updates.sw.os')}</dt><dd>{osWaiting(row.os_updates)}</dd>
      </dl>
      {canUpdate(row, data.shipped) ? (
        <div className="hda-row">
          <Button
            disabled={busy}
            onClick={() => run(t('admin.updates.sw.line.asking'), async () => {
              const { state, version } = await api.updateScreen(row.id);
              load();
              if (state === 'current') return t('admin.updates.sw.line.current', { version });
              return t('admin.updates.sw.line.started', { version });
            })}
          >
            {t('admin.updates.updateTo', { version: data.shipped })}
          </Button>
        </div>
      ) : null}
      {data.test_builds_until && row.ota && row.state !== 'updating' && row.state !== 'queued' ? (
        <div className="hda-row" data-send-test-build="">
          <Button
            disabled={busy}
            onClick={async () => {
              if (!(await confirmDialog({
                title: t('admin.updates.sw.send.confirm', { name: row.name }),
                body: t('admin.updates.sw.send.body'),
                action: t('admin.updates.sw.send.action'),
                tone: 'default',
              }))) return;
              void run(t('admin.updates.sw.send.sending'), async () => {
                const sent = await api.sendTestBuild(row.id);
                load();
                if (sent.kind === 'broken') return t('admin.updates.sw.send.sentBroken', { version: sent.version });
                if (sent.kind === 'tampered') return t('admin.updates.sw.send.sentTampered', { version: sent.version });
                return t('admin.updates.sw.send.sent', { version: sent.version });
              });
            }}
          >
            {t('admin.updates.sw.send.action')}
          </Button>
        </div>
      ) : null}
      <Status status={status} />
    </div>
  );
}
