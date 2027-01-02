/**
 * Screen time (#344), on the Chores page: each kid's daily TV minutes, a
 * different amount on weekends if wanted, "chores first", and the apps that
 * are blocked for them or don't count, and (#364) a PIN so a sibling can't
 * pick their face on the TV, and (#367) a bedtime after which it's over
 * for the day. Below, the TVs that ask "Who's watching?" (the
 * TV's own page links here) and how early the heads-up comes. A reward can add minutes
 * (the reward form's "Adds TV time"); a grown-up's PIN on the TV adds more.
 *
 * The minutes are the shared allowance ledger's (backend allowance/): TV, and
 * console time (#341, ./Consoles.tsx: the consoles and each kid's minutes on
 * them), and internet time (#345, ./Internet.tsx: each kid's devices,
 * paused at the router).
 */

import { useCallback, useEffect, useMemo, useState } from 'react';

import { ApiError } from '../../api';
import { allowanceApi, type Allowance, type AllowanceSetup, type KidApps, type TvTime } from '../../api/allowance';
import { tvHub, type TvInfo } from '../../tvhub';
import { RowMenu } from '../RowMenu';
import { Consoles } from './Consoles';
import { Internet } from './Internet';
import { Section } from '../Shell';
import { Button, Check, EmptyState, Field, FIELD_FLOW, Input, Note, RowForm, Select, Status, Table } from '../ui/ad';
import { formatTime, isolate } from '../../../src/core/format.js';
import { t } from '../../../src/core/i18n.js';

type Feedback = { tone: 'ok' | 'error' | 'busy'; message: string } | null;
type App = { package: string; label: string };

const KIND = 'tv';
const NO_APPS: KidApps = { blocked: [], free: [] };

/** "1 h 30 min", "45 min": minutes as a parent reads them. */
export function minutesWords(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (!hours) return t('admin.chores.screen.minutes', { count: rest });
  if (!rest) return t('admin.chores.screen.hours', { count: hours });
  return t('admin.chores.screen.hoursMinutes', { hours, minutes: rest });
}

/** Every app the TVs have reported, by name, each once. */
export function appsOf(tvs: TvInfo[]): App[] {
  const seen = new Map<string, App>();
  for (const tv of tvs) for (const app of tv.apps ?? []) if (app.package && !seen.has(app.package)) seen.set(app.package, app);
  return [...seen.values()].sort((a, b) => a.label.localeCompare(b.label));
}

/** Whole minutes from a field, clamped to a day; '' (no weekend amount) stays null. */
function minutesFrom(value: string): number | null {
  if (value.trim() === '') return null;
  const n = Math.round(Number(value));
  return Number.isFinite(n) ? Math.max(0, Math.min(1440, n)) : null;
}

/** A change to a kid's TV PIN from the form: a new one, taking it away, or neither. */
export type PinChange = { pin: string } | { remove: true } | null;

/** 4 to 12 digits, as the server takes a PIN; '' is no change. */
/** " · Bedtime 8:00 PM" after a rule's minutes (#367), or nothing; with a morning
 *  (#345), " · Bedtime 8:00 PM to 7:00 AM". */
export function bedtimeWords(bedtime?: string | null, morning?: string | null): string {
  if (!bedtime) return '';
  const clock = (hhmm: string) => {
    const [h, m] = hhmm.split(':').map(Number);
    return formatTime(new Date(2000, 0, 1, h, m));
  };
  if (morning) return ` · ${t('admin.chores.screen.bedtime.until', { time: clock(bedtime), morning: clock(morning) })}`;
  return ` · ${t('admin.chores.screen.bedtime.short', { time: clock(bedtime) })}`;
}

export const pinOk = (pin: string) => pin === '' || /^[0-9]{4,12}$/.test(pin);

/** A kid's daily minutes of one kind. TV's has their apps and their PIN too; a console's has neither. */
export function RuleForm({ initial, isNew, kids, apps, kidApps, onSave, onCancel, kind = KIND, hasPin = false }: {
  initial: Allowance; isNew: boolean; kids: { id: string; name: string }[]; apps: App[]; kidApps: KidApps;
  onSave: (rule: Allowance, apps: KidApps, pin: PinChange) => void; onCancel: () => void; kind?: string; hasPin?: boolean;
}) {
  const tvKind = kind === KIND;
  const words = (key: string) => (tvKind ? `admin.chores.screen.${key}` : `admin.chores.screen.${kind === 'internet' ? 'internet' : 'console'}.${key}`);
  const [draft, setDraft] = useState(initial);
  const [daily, setDaily] = useState(String(initial.daily_minutes));
  const [weekend, setWeekend] = useState(initial.weekend_minutes === null ? '' : String(initial.weekend_minutes));
  const [chosen, setChosen] = useState(kidApps);
  const [pin, setPin] = useState('');
  const [dropPin, setDropPin] = useState(false);
  const dailyMinutes = minutesFrom(daily);
  const ok = Boolean(draft.person) && dailyMinutes !== null && pinOk(pin);
  const pinChange: PinChange = pin ? { pin } : dropPin ? { remove: true } : null;
  const name = isolate(kids.find((k) => k.id === draft.person)?.name ?? draft.person);
  const mark = (pkg: string, as: 'counts' | 'free' | 'blocked') => setChosen({
    blocked: as === 'blocked' ? [...new Set([...chosen.blocked, pkg])] : chosen.blocked.filter((p) => p !== pkg),
    free: as === 'free' ? [...new Set([...chosen.free, pkg])] : chosen.free.filter((p) => p !== pkg),
  });
  const markOf = (pkg: string) => (chosen.blocked.includes(pkg) ? 'blocked' : chosen.free.includes(pkg) ? 'free' : 'counts');
  return (
    <RowForm reveal title={isNew ? t(words('form.new')) : t(words('form'), { name })}
      hint={t(words('form.hint'))}>
      <div className={FIELD_FLOW}>
        {isNew && (
          <Field label={t('admin.chores.screen.person')}>
            <Select value={draft.person} onChange={(event) => setDraft({ ...draft, person: event.target.value })}>
              {kids.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
            </Select>
          </Field>
        )}
        <Field label={t(words('daily'))} hint={t('admin.chores.screen.daily.hint')}
          error={dailyMinutes === null ? t('admin.chores.screen.minutes.bad') : undefined}>
          <Input type="number" inputMode="numeric" min={0} max={1440} value={daily} onChange={(event) => setDaily(event.target.value)} />
        </Field>
        <Field label={t('admin.chores.screen.weekend')} hint={t('admin.chores.screen.weekend.hint')}>
          <Input type="number" inputMode="numeric" min={0} max={1440} value={weekend} onChange={(event) => setWeekend(event.target.value)} />
        </Field>
        <Field label={t('admin.chores.screen.bedtime')} hint={t(words('bedtime.hint'))}>
          <Input type="time" value={draft.bedtime ?? ''} onChange={(event) => setDraft({ ...draft, bedtime: event.target.value || null })} />
        </Field>
        {kind === 'internet' && draft.bedtime && (
          <Field label={t('admin.chores.screen.internet.morning')} hint={t('admin.chores.screen.internet.morning.hint')}>
            <Input type="time" value={draft.morning ?? ''} onChange={(event) => setDraft({ ...draft, morning: event.target.value || null })} />
          </Field>
        )}
      </div>
      <Field as="div" label={t('admin.chores.screen.choresFirst')} hint={t(words('choresFirst.hint'))}>
        <Check label={t(words('choresFirst.on'))} checked={draft.chores_first}
          onChange={(event) => setDraft({ ...draft, chores_first: event.target.checked })} />
      </Field>
      {tvKind && <Field as="div" label={t('admin.chores.screen.apps')} hint={apps.length ? t('admin.chores.screen.apps.hint') : t('admin.chores.screen.apps.none')}>
        {apps.length > 0 && (
          <Table>
            <thead><tr><th scope="col">{t('admin.chores.screen.apps.col')}</th><th scope="col">{t('admin.chores.screen.apps.mark')}</th></tr></thead>
            <tbody>
              {apps.map((app) => (
                <tr key={app.package}>
                  <td dir="auto" title={app.package}>{app.label}</td>
                  <td>
                    <Select aria-label={t('admin.chores.screen.apps.markFor', { app: isolate(app.label) })} value={markOf(app.package)}
                      onChange={(event) => mark(app.package, event.target.value as 'counts' | 'free' | 'blocked')}>
                      <option value="counts">{t('admin.chores.screen.apps.counts')}</option>
                      <option value="free">{t('admin.chores.screen.apps.free')}</option>
                      <option value="blocked">{t('admin.chores.screen.apps.blocked')}</option>
                    </Select>
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Field>}
      {tvKind && <Field label={t('admin.chores.screen.pin')} hint={t(hasPin ? 'admin.chores.screen.pin.hintSet' : 'admin.chores.screen.pin.hint')}
        error={pinOk(pin) ? undefined : t('admin.chores.screen.pin.bad')}>
        <Input type="password" inputMode="numeric" autoComplete="new-password" maxLength={12} value={pin}
          placeholder={hasPin ? t('admin.chores.screen.pin.placeholderSet') : ''}
          onChange={(event) => { setPin(event.target.value.trim()); if (event.target.value) setDropPin(false); }} />
      </Field>}
      {tvKind && hasPin && !pin && <Check label={t('admin.chores.screen.pin.remove')} checked={dropPin} onChange={(event) => setDropPin(event.target.checked)} />}
      <div className="flex flex-wrap gap-xs">
        <Button variant="primary" disabled={!ok}
          onClick={() => onSave({ ...draft, kind, daily_minutes: dailyMinutes ?? 0, weekend_minutes: minutesFrom(weekend) }, chosen, tvKind ? pinChange : null)}>
          {t('admin.chores.house.action.save')}
        </Button>
        <Button variant="quiet" onClick={onCancel}>{t('admin.chores.house.action.cancel')}</Button>
      </div>
    </RowForm>
  );
}

/** An Apple TV (the tvOS app): it can't see, count or stop other apps. */
const isAppleTv = (tv: TvInfo) => tv.state?.platform === 'tvos';

/**
 * What a TV that asks can't do, as it last said (its hello), by the words' key
 * under admin.chores.screen.tvs (#364): `silent`, no heads-up at all; `short`,
 * a short message in place of its card (`shortFire`: a Fire TV, whose settings
 * have no switch for it); `blind`, it isn't told which app is open. A TV that
 * says nothing of it runs an older app: nothing to say here either.
 */
export function tvLimits(tv: TvInfo): ('silent' | 'short' | 'shortFire' | 'blind')[] {
  const s = tv.state ?? {};
  if (isAppleTv(tv)) return [];
  const out: ('silent' | 'short' | 'shortFire' | 'blind')[] = [];
  if (s.overlay === false) {
    if (s.notifications === false) out.push('silent');
    else out.push(s.fire_os === true || s.distribution === 'amazon' ? 'shortFire' : 'short');
  }
  if (s.usage_access === false) out.push('blind');
  return out;
}

export function ScreenTime({ version }: { version: number }) {
  const [setup, setSetup] = useState(null as AllowanceSetup | null);
  const [tvs, setTvs] = useState([] as TvInfo[]);
  const [editing, setEditing] = useState(null as { person: string | null } | null);
  const [warn, setWarn] = useState('');
  const [status, setStatus] = useState(null as Feedback);

  const read = useCallback(async () => {
    try {
      const got = await allowanceApi.setup();
      setSetup(got);
      setWarn(String(got.warn_minutes));
    } catch (error) {
      setStatus({ tone: 'error', message: (error as ApiError).message });
    }
    try {
      setTvs(await tvHub.listTvs());
    } catch {
      setTvs([]); // no TVs set up: the list of TVs and apps is empty
    }
  }, []);
  useEffect(() => {
    void read();
  }, [read, version]);

  const apps = useMemo(() => appsOf(tvs), [tvs]);
  if (!setup) return null;
  const kids = setup.people.filter((p) => p.kid);
  const nameOf = (id: string) => setup.people.find((p) => p.id === id)?.name ?? id;
  const rules = setup.allowances.filter((a) => a.kind === KIND);
  const without = kids.filter((k) => !rules.some((r) => r.person === k.id));
  const tv: TvTime = setup.tv;
  // Apple TVs in the list: they ask and take PINs, but can't count or stop other apps (#376).
  const apple = tvs.filter(isAppleTv).map((one) => isolate(one.name || one.room));

  // What the TVs that ask can't do there, each said once with the TVs it is true of.
  const limits = (['silent', 'short', 'shortFire', 'blind'] as const).flatMap((key) => {
    const names = tvs.filter((one) => tv.tvs.includes(one.id) && tvLimits(one).includes(key)).map((one) => isolate(one.name || one.room));
    return names.length ? [{ key, names: names.join(', ') }] : [];
  });

  async function run(action: () => Promise<unknown>, message: string): Promise<boolean> {
    setStatus({ tone: 'busy', message: t('admin.chores.screen.saving') });
    try {
      await action();
      setEditing(null);
      setStatus({ tone: 'ok', message });
      await read();
      return true;
    } catch (error) {
      setStatus({ tone: 'error', message: (error as ApiError).message });
      return false;
    }
  }

  const save = (rule: Allowance, kidApps: KidApps, pin: PinChange) => run(async () => {
    await allowanceApi.saveRule(rule);
    await allowanceApi.saveTv({ ...tv, apps: { ...tv.apps, [rule.person]: kidApps } });
    if (pin && 'pin' in pin) await allowanceApi.setKidPin(rule.person, pin.pin);
    else if (pin) await allowanceApi.removeKidPin(rule.person);
  }, t('admin.chores.screen.saved', { name: isolate(nameOf(rule.person)) }));
  const pins = new Set(tv.pins ?? []);

  const toggleTv = (id: string, on: boolean) => run(
    () => allowanceApi.saveTv({ ...tv, tvs: on ? [...new Set([...tv.tvs, id])] : tv.tvs.filter((x) => x !== id) }),
    t('admin.chores.screen.tvs.saved'),
  );

  const edited = editing
    ? rules.find((r) => r.person === editing.person)
      ?? { person: without[0]?.id ?? '', kind: KIND, daily_minutes: 60, weekend_minutes: null, chores_first: false, active: true }
    : null;
  const add = without.length > 0 ? <Button onClick={() => setEditing({ person: null })}>{t('admin.chores.screen.add')}</Button> : undefined;
  const warnMinutes = Math.round(Number(warn));

  return (
    <Section id="chores-screen-time" title={t('admin.chores.screen.title')} hint={t('admin.chores.screen.hint')} actions={add}>
      {kids.length === 0 ? <p className="hda-empty" data-nothing-to-do="">{t('admin.chores.screen.noKids')}</p>
        : rules.length === 0 ? (
          <EmptyState title={t('admin.chores.screen.empty.title')} action={add}>{t('admin.chores.screen.empty')}</EmptyState>
        ) : (
          <Table>
            <thead><tr>
              <th scope="col">{t('admin.chores.wallet.col.person')}</th>
              <th scope="col">{t('admin.chores.screen.col.daily')}</th>
              <th scope="col">{t('admin.chores.screen.col.today')}</th>
              <th scope="col">{t('admin.chores.screen.col.apps')}</th>
              <th scope="col"><span className="hda-sr-only">{t('admin.chores.house.col.actions')}</span></th>
            </tr></thead>
            <tbody>
              {rules.map((rule) => {
                const day = setup.today[rule.person]?.[KIND];
                const own = tv.apps[rule.person] ?? NO_APPS;
                const name = nameOf(rule.person);
                return (
                  <tr key={rule.person}>
                    <td><span className="hda-table__name" dir="auto">{name}</span>{rule.chores_first ? ` · ${t('admin.chores.screen.choresFirst.short')}` : ''}{pins.has(rule.person) ? ` · ${t('admin.chores.screen.pin.short')}` : ''}</td>
                    <td>{rule.weekend_minutes === null ? minutesWords(rule.daily_minutes)
                      : t('admin.chores.screen.withWeekend', { daily: minutesWords(rule.daily_minutes), weekend: minutesWords(rule.weekend_minutes) })}{bedtimeWords(rule.bedtime)}</td>
                    <td>{day?.limited ? t('admin.chores.screen.today', { used: minutesWords(day.used), left: minutesWords(day.left) }) : '—'}</td>
                    <td>{t('admin.chores.screen.appsCount', { blocked: own.blocked.length, free: own.free.length })}</td>
                    <td><div className="hda-table__actions">
                      <Button size="tiny" onClick={() => setEditing({ person: rule.person })}>{t('admin.chores.house.action.edit')}</Button>
                      <RowMenu name={name} actions={[
                        { label: t('admin.chores.screen.more15'), onSelect: () => void run(() => allowanceApi.adjust(rule.person, KIND, 15, ''), t('admin.chores.screen.added', { name: isolate(name) })) },
                        { label: t('admin.chores.house.action.delete'), danger: true, onSelect: () => void run(() => allowanceApi.deleteRule(rule.person, KIND), t('admin.chores.screen.removed', { name: isolate(name) })) },
                      ]} />
                    </div></td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
        )}
      {edited && <RuleForm key={editing?.person ?? 'new'} initial={edited} isNew={!editing?.person} kids={kids.filter((k) => k.id === edited.person || without.some((w) => w.id === k.id))}
        apps={apps} kidApps={tv.apps[edited.person] ?? NO_APPS} hasPin={pins.has(edited.person)}
        onCancel={() => setEditing(null)} onSave={(rule, kidApps, pin) => void save(rule, kidApps, pin)} />}
      <Field as="div" label={t('admin.chores.screen.tvs')} hint={!tvs.length ? t('admin.chores.screen.tvs.none')
        : apple.length ? `${t('admin.chores.screen.tvs.hint')} ${t('admin.chores.screen.tvs.apple', { names: apple.join(', ') })}`
          : t('admin.chores.screen.tvs.hint')}>
        <div className="flex flex-wrap gap-sm">
          {tvs.map((one) => <Check key={one.id} label={one.name || one.room} checked={tv.tvs.includes(one.id)} onChange={(event) => void toggleTv(one.id, event.target.checked)} />)}
        </div>
        {limits.map(({ key, names }) => (
          <Note key={key} tone="alert">{t(`admin.chores.screen.tvs.${key}`, { names })}</Note>
        ))}
      </Field>
      <div className="flex flex-wrap items-end gap-sm">
        <Field label={t('admin.chores.screen.warn')} hint={t('admin.chores.screen.warn.hint')}>
          <Input type="number" inputMode="numeric" min={1} max={30} value={warn} onChange={(event) => setWarn(event.target.value)} />
        </Field>
        <Button disabled={!(warnMinutes >= 1 && warnMinutes <= 30) || warnMinutes === setup.warn_minutes}
          onClick={() => void run(() => allowanceApi.saveOptions(warnMinutes), t('admin.chores.screen.warn.saved'))}>
          {t('admin.chores.house.action.save')}
        </Button>
      </div>
      {kids.length > 0 && <Consoles setup={setup} kids={kids} nameOf={nameOf} run={run} />}
      {kids.length > 0 && <Internet setup={setup} kids={kids} nameOf={nameOf} run={run} />}
      <Status status={status} />
    </Section>
  );
}
