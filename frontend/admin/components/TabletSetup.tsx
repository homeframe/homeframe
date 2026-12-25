/**
 * Adding an Android tablet that runs the Homeframe app, as a guide: what you
 * need, the tablet's own menus (Developer options, then Wireless debugging),
 * pairing with the code it shows, installing the app, handing it this server
 * and its token, making it the home screen, the optional device owner, and a
 * look at the screen. Written in the TV guide's voice: every step a heading,
 * a few short lines with the names the tablet's menus use, and Back/Next.
 *
 * The same guide switches a Fully Kiosk tablet to the app: it keeps the
 * panel's id, room and board, and the app's first report turns the panel from
 * `fully` into an `agent` (backend panels/android.py). Fully stays installed.
 *
 * The panel's token never reaches this page: the server mints it and hands it
 * to the tablet over ADB. A tablet half set up is resumed from where this
 * browser left it.
 */

import { useCallback, useEffect, useState } from 'react';

import { api, ApiError, type PanelInfo, type RoomInfo, type TabletCheck } from '../api';
import { Button, Field, Input, Note, Select, Status } from './ui/ad';
import { Section } from './Shell';
import { GuideStep, On } from './guide/GuideStep';
import { useAction } from './action';
import { parseAddress, type Address } from './TvSetup';
import { isolate } from '../../src/core/format.js';
import { t } from '../../src/core/i18n.js';
import { inline } from '../lib/inline';
import type { OwnedDevice } from '../api/panels';

type Step = 'screen' | 'need' | 'debugging' | 'pair' | 'install' | 'provision' | 'home' | 'owner' | 'check';
const STEPS: Step[] = ['screen', 'need', 'debugging', 'pair', 'install', 'provision', 'home', 'owner', 'check'];

/** How often the guide asks whether the app has reported, and for how long. */
export const REPORT_MS = 3000;
export const PATIENCE_MS = 3 * 60_000;

const message = (cause: unknown) =>
  cause instanceof ApiError ? cause.message : String(cause instanceof Error ? cause.message : cause);

/** What went wrong, said as what to do about it. The server's words stay at the end for a helper. */
export function tabletError(text: string): string {
  const said = text.toLowerCase();
  if (said.includes('no tablet apk')) {
    return t('admin.tabletSetup.error.noApk');
  }
  if (said.includes('wrong password') || said.includes('6 digits')) {
    return t('admin.tabletSetup.error.code');
  }
  if (said.includes('unauthorized') || said.includes('not authorized') || said.includes('allow')) {
    return t('admin.tabletSetup.error.unauthorized');
  }
  if (said.includes('timed out') || said.includes('connect') || said.includes('did not answer')) {
    return t('admin.tabletSetup.error.timeout');
  }
  return t('admin.tabletSetup.error.other', { text });
}

/** The guide's progress for a tablet, kept in this browser so it can be resumed. */
interface Saved {
  step?: Step;
  address?: string;
}

const savedKey = (id: string) => `hda-tablet-setup:${id}`;

function readSaved(id: string): Saved {
  try {
    return JSON.parse(window.localStorage.getItem(savedKey(id)) ?? '{}') as Saved;
  } catch {
    return {};
  }
}

function writeSaved(id: string, saved: Saved | null) {
  try {
    if (saved) window.localStorage.setItem(savedKey(id), JSON.stringify(saved));
    else window.localStorage.removeItem(savedKey(id));
  } catch {
    // Private windows refuse storage: resuming then starts at the first step.
  }
}

function Step(props: Omit<Parameters<typeof GuideStep>[0], 'total' | 'labelId'>) {
  return <GuideStep total={STEPS.length} labelId="tablet-setup-step" {...props} />;
}

/** The live line after pairing: where the tablet stands. */
export function TabletCheckMessage({ check }: { check: TabletCheck | null }) {
  if (!check) return null;
  switch (check.state) {
    case 'ready':
      return <Note tone="ok">{inline('admin.tabletSetup.check.ready', { connected: <strong>{t('admin.tabletSetup.check.connected')}</strong> }, { model: check.model || t('admin.tabletSetup.theTablet') })}</Note>;
    case 'unauthorized':
      return <Note tone="accent">{t('admin.tabletSetup.check.unauthorized')}</Note>;
    case 'offline':
      return <Note>{t('admin.tabletSetup.check.offline')}</Note>;
    default:
      return (
        <Note tone="alert">
          <strong>{t('admin.tabletSetup.check.unreachable')}</strong> {t('admin.tabletSetup.check.unreachableWhat')}
        </Note>
      );
  }
}

/**
 * The guide. Without `panel` it starts by naming the screen and creates it;
 * with one (a re-install, or a Fully tablet switching to the app) it picks up
 * where this browser left it.
 */
export function TabletSetup({ panel, foundAt, onAdded, onClose }: {
  panel?: PanelInfo;
  /** Where a tablet found on the network answers Wireless debugging ("ip:port"). */
  foundAt?: string;
  onAdded?: () => void;
  onClose?: () => void;
}) {
  const [made, setMade] = useState<{ id: string; name: string } | null>(panel ? { id: panel.id, name: panel.name } : null);
  const [saved] = useState<Saved>(() => (panel ? readSaved(panel.id) : {}));
  const [step, setStep] = useState<Step>(panel ? saved.step && saved.step !== 'screen' ? saved.step : 'need' : 'screen');
  const [addressText, setAddressText] = useState(saved.address ?? panel?.adb_address ?? foundAt ?? '');
  const id = made?.id ?? '';
  const address = parseAddress(addressText, null);
  const switching = panel?.kind === 'fully';
  // A device somebody already owned (#148): one that must keep the home app
  // it came with (a Shelly Wall Display) gets no home-app step and no owner step.
  const [devices, setDevices] = useState([] as OwnedDevice[]);
  const [deviceId, setDeviceId] = useState(panel?.device_model ?? '');
  useEffect(() => {
    let live = true;
    // Without the catalog the guide is the ordinary one.
    Promise.resolve()
      .then(() => api.ownedDevices())
      .then((body) => { if (live) setDevices((body?.devices ?? []).filter((one) => one.way === 'app')); })
      .catch(() => undefined);
    return () => { live = false; };
  }, []);
  const keepHome = Boolean(devices.find((one) => one.id === deviceId)?.keep_home);

  useEffect(() => {
    if (id && step !== 'screen' && step !== 'check') writeSaved(id, { step, address: addressText });
  }, [id, step, addressText]);

  const at = STEPS.indexOf(step) + 1;
  const go = (to: Step) => () => setStep(to);

  return (
    <div className="hda-stack min-w-0 max-w-(--measure)" data-step={step}>
      {step === 'screen' && <ScreenStep number={at} devices={devices} onCreated={(created, device) => { setMade(created); setDeviceId(device); onAdded?.(); setStep('need'); }} />}

      {step === 'need' && (
        <Step
          number={at}
          title={switching ? t('admin.tabletSetup.need.switchTitle', { name: panel?.name ?? t('admin.tabletSetup.theTablet') }) : t('admin.tabletSetup.need.title')}
          lines={[
            t('admin.tabletSetup.need.tablet'),
            t('admin.tabletSetup.need.android'),
            t('admin.tabletSetup.need.time'),
            ...(switching ? [t('admin.tabletSetup.need.switching')] : []),
          ]}
          back={panel ? onClose : undefined}
          next={go('debugging')}
        />
      )}

      {step === 'debugging' && (
        <Step
          number={at}
          title={t('admin.tabletSetup.debugging.title')}
          lines={[
            inline('admin.tabletSetup.debugging.build', {
              about: <On>{t('admin.tabletSetup.menu.aboutTablet')}</On>, build: <On>{t('admin.tabletSetup.menu.buildNumber')}</On>,
            }),
            inline('admin.tabletSetup.debugging.turnOn', {
              developer: <On>{t('admin.tabletSetup.menu.developerOptions')}</On>, wireless: <On>{t('admin.tabletSetup.menu.wireless')}</On>,
            }),
            t('admin.tabletSetup.debugging.keepOpen'),
          ]}
          back={go('need')}
          next={go('pair')}
        />
      )}

      {step === 'pair' && (
        <PairStep
          number={at}
          id={id}
          addressText={addressText}
          onAddress={setAddressText}
          back={go('debugging')}
          next={go('install')}
        />
      )}

      {step === 'install' && (
        <RunStep
          number={at}
          title={t('admin.tabletSetup.install.title')}
          lines={[t('admin.tabletSetup.install.line')]}
          label={t('admin.tabletSetup.install.action')}
          busyLabel={t('admin.tabletSetup.install.busy')}
          action={async () => {
            const result = await api.tabletInstall(id, target(address));
            return t('admin.tabletSetup.install.done', { apk: result.apk });
          }}
          extra={<UploadApp />}
          back={go('pair')}
          next={go('provision')}
        />
      )}

      {step === 'provision' && (
        <ProvisionStep number={at} id={id} address={address} switching={switching} back={go('install')} next={go('home')} />
      )}

      {step === 'home' && keepHome && (
        <RunStep
          number={at}
          title={t('admin.owned.tablet.keepHome.title')}
          lines={[t('admin.owned.tablet.keepHome.why'), t('admin.owned.tablet.keepHome.what')]}
          label={t('admin.owned.tablet.keepHome.action')}
          busyLabel={t('admin.owned.tablet.keepHome.busy')}
          action={async () => {
            const missing = await notGranted(id, address);
            return missing.length
              ? t('admin.owned.tablet.keepHome.missing', { missing: missing.join(', ') })
              : t('admin.owned.tablet.keepHome.done');
          }}
          back={go('provision')}
          next={go('check')}
        />
      )}

      {step === 'home' && !keepHome && (
        <RunStep
          number={at}
          title={t('admin.tabletSetup.home.title')}
          lines={[t('admin.tabletSetup.home.line1'), t('admin.tabletSetup.home.line2')]}
          label={t('admin.tabletSetup.home.title')}
          busyLabel={t('admin.tabletSetup.home.busy')}
          action={async () => {
            await api.tabletHome(id, target(address));
            const missing = await notGranted(id, address);
            return missing.length
              ? t('admin.tabletSetup.home.missing', { missing: missing.join(', ') })
              : t('admin.tabletSetup.home.done');
          }}
          back={go('provision')}
          next={go('owner')}
        />
      )}

      {step === 'owner' && !keepHome && <OwnerStep number={at} id={id} address={address} back={go('home')} next={go('check')} />}

      {step === 'check' && (
        <CheckStep
          number={at}
          id={id}
          name={made?.name ?? ''}
          back={go(keepHome ? 'home' : 'owner')}
          onDone={() => { writeSaved(id, null); onClose?.(); }}
        />
      )}
    </div>
  );
}

const target = (address: Address | null) => (address ? { ip: address.ip, port: address.port } : {});

/** Grants the app what it needs on a wall; the names of what Android did not give. */
async function notGranted(id: string, address: Address | null): Promise<string[]> {
  const granted = await api.tabletPermissions(id, target(address));
  return Object.entries(granted.granted).filter(([, ok]) => !ok).map(([name]) => name.replace(/_/g, ' '));
}

function ScreenStep({ number, devices, onCreated }: {
  number: number;
  devices: OwnedDevice[];
  onCreated: (made: { id: string; name: string }, device: string) => void;
}) {
  const [device, setDevice] = useState('');
  const [rooms, setRooms] = useState<RoomInfo[]>([]);
  const [room, setRoom] = useState('');
  const [id, setId] = useState('');
  const [name, setName] = useState('');
  const { status, run, busy } = useAction();
  useEffect(() => {
    api.listRooms().then(({ rooms: list }) => setRooms(list)).catch(() => undefined);
  }, []);
  const add = () =>
    run(t('admin.tabletSetup.screen.adding'), async () => {
      // The token this returns is not shown: the app is handed its own over ADB.
      await api.createPanel({ id: id.trim(), name: name.trim(), ...(room ? { room_id: room } : {}) });
      // Before any step that could make it the home app: the server refuses that for such a device.
      if (device) await api.updatePanel(id.trim(), { device_model: device });
      onCreated({ id: id.trim(), name: name.trim() }, device);
      return t('admin.tabletSetup.screen.added', { name: isolate(name.trim()) });
    });
  return (
    <Step number={number} title={t('admin.tabletSetup.screen.title')} lines={[t('admin.tabletSetup.screen.line')]}>
      <div className="hda-fields hda-fields--pair">
        <Field label={t('admin.tabletSetup.screen.id')}>
          <Input mono value={id} placeholder="hall-tablet" onChange={(event) => setId(event.target.value)} />
        </Field>
        <Field label={t('admin.tabletSetup.screen.name')}>
          <Input value={name} placeholder={t('admin.tabletSetup.screen.namePlaceholder')} onChange={(event) => setName(event.target.value)} />
        </Field>
        <Field label={t('admin.tabletSetup.screen.room')}>
          <Select value={room} onChange={(event) => setRoom(event.target.value)}>
            <option value="">—</option>
            {rooms.map((entry) => <option key={entry.id} value={entry.id}>{entry.name}</option>)}
          </Select>
        </Field>
        {devices.length > 0 ? (
          <Field label={t('admin.owned.tablet.device')} hint={t('admin.owned.tablet.device.hint')}>
            <Select value={device} onChange={(event) => setDevice(event.target.value)}>
              <option value="">{t('admin.owned.tablet.device.none')}</option>
              {devices.map((entry) => <option key={entry.id} value={entry.id}>{entry.name}</option>)}
            </Select>
          </Field>
        ) : null}
      </div>
      <div className="hda-row">
        <Button variant="primary" disabled={busy || !id.trim() || !name.trim()} state={busy ? 'loading' : 'idle'} onClick={() => void add()}>
          {t(busy ? 'admin.tabletSetup.screen.adding' : 'admin.tabletSetup.next')}
        </Button>
        <Status status={status} className="hda-grow" />
      </div>
    </Step>
  );
}

function PairStep({ number, id, addressText, onAddress, back, next }: {
  number: number;
  id: string;
  addressText: string;
  onAddress: (text: string) => void;
  back: () => void;
  next: () => void;
}) {
  const [where, setWhere] = useState('');
  const [code, setCode] = useState('');
  const [check, setCheck] = useState<TabletCheck | null>(null);
  const { status, run, busy } = useAction();
  const pairing = parseAddress(where, null);
  const connect = parseAddress(addressText, null);
  const pair = () =>
    pairing && connect && run(t('admin.tabletSetup.pair.pairing'), async () => {
      try {
        const result = await api.tabletPair(id, { ip: pairing.ip, pair_port: pairing.port, code: code.trim(), port: connect.port });
        setCheck(result.check ?? null);
      } catch (cause) {
        throw new Error(tabletError(message(cause)));
      }
      return t('admin.tabletSetup.pair.done');
    });
  const recheck = () =>
    connect && run(t('admin.tabletSetup.pair.looking'), async () => {
      try {
        setCheck(await api.tabletCheck(id, { ip: connect.ip, port: connect.port }));
      } catch (cause) {
        throw new Error(tabletError(message(cause)));
      }
      return t('admin.tabletSetup.pair.checked');
    });
  return (
    <Step
      number={number}
      title={t('admin.tabletSetup.pair.title')}
      lines={[
        inline('admin.tabletSetup.pair.line1', {
          wireless: <On>{t('admin.tabletSetup.menu.wireless')}</On>, address: <On>{t('admin.tabletSetup.menu.address')}</On>,
        }),
        inline('admin.tabletSetup.pair.line2', {
          pairCode: <On>{t('admin.tabletSetup.menu.pairCode')}</On>, address: <On>{t('admin.tabletSetup.menu.address')}</On>,
          code: <On>{t('admin.tabletSetup.menu.code')}</On>,
        }),
      ]}
      back={back}
      next={next}
      nextDisabled={check?.state !== 'ready'}
    >
      <div className="hda-fields hda-fields--pair">
        <Field label={t('admin.tabletSetup.menu.address')} hint={t('admin.tabletSetup.pair.addressHint')} error={addressText.trim() && !connect ? t('admin.tabletSetup.pair.like', { example: '192.0.2.40:37123' }) : undefined}>
          <Input mono inputMode="decimal" autoComplete="off" value={addressText} placeholder="192.0.2.40:37123" onChange={(event) => onAddress(event.target.value)} />
        </Field>
        <Field label={t('admin.tabletSetup.pair.pairingAddress')} error={where.trim() && !pairing ? t('admin.tabletSetup.pair.like', { example: '192.0.2.40:41234' }) : undefined}>
          <Input mono inputMode="decimal" autoComplete="off" value={where} placeholder="192.0.2.40:41234" onChange={(event) => setWhere(event.target.value)} />
        </Field>
        <Field label={t('admin.tabletSetup.menu.code')}>
          <Input
            mono
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            value={code}
            placeholder="123456"
            onChange={(event) => setCode(event.target.value.replace(/\D/g, ''))}
          />
        </Field>
      </div>
      <TabletCheckMessage check={check} />
      <div className="hda-row">
        <Button disabled={busy || !pairing || !connect || code.length !== 6} state={busy ? 'loading' : 'idle'} onClick={() => void pair()}>
          {t(busy ? 'admin.tabletSetup.pair.pairing' : 'admin.tabletSetup.pair.action')}
        </Button>
        <Button variant="quiet" disabled={busy || !connect} onClick={() => void recheck()}>{t('admin.tabletSetup.pair.already')}</Button>
        <Status status={status} className="hda-grow" />
      </div>
    </Step>
  );
}

/** One button that does the step, its outcome, and Next once it has worked. */
function RunStep({ number, title, lines, label, busyLabel, action, extra, back, next }: {
  number: number;
  title: string;
  lines: string[];
  label: string;
  busyLabel: string;
  action: () => Promise<string>;
  extra?: React.ReactNode;
  back: () => void;
  next: () => void;
}) {
  const [done, setDone] = useState(false);
  const { status, run, busy } = useAction();
  const go = () =>
    run(busyLabel, async () => {
      try {
        const said = await action();
        setDone(true);
        return said;
      } catch (cause) {
        throw new Error(tabletError(message(cause)));
      }
    });
  return (
    <Step number={number} title={title} lines={lines} back={busy ? undefined : back} next={next} nextDisabled={!done}>
      <div className="hda-row">
        <Button variant="primary" disabled={busy} state={busy ? 'loading' : 'idle'} onClick={() => void go()}>
          {busy ? busyLabel : done ? t('admin.tabletSetup.again') : label}
        </Button>
        <Status status={status} className="hda-grow" />
      </div>
      {extra}
    </Step>
  );
}

/** For a server that has no tablet build yet: the APK, uploaded here. */
function UploadApp() {
  const [newest, setNewest] = useState<string | null | undefined>(undefined);
  const { status, run } = useAction();
  useEffect(() => {
    api.tabletApks().then((found) => setNewest(found.newest)).catch(() => setNewest(null));
  }, []);
  return (
    <div className="hda-row">
      <span className="hda-dim hda-small">{newest ? t('admin.tabletSetup.upload.newest', { apk: newest }) : newest === null ? t('admin.tabletSetup.upload.none') : ''}</span>
      <label className="hda-small">
        <span className="hda-sr-only">{t('admin.tabletSetup.upload.label')}</span>
        <input
          type="file"
          accept=".apk"
          aria-label={t('admin.tabletSetup.upload.label')}
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) run(t('admin.tabletSetup.upload.uploading'), async () => {
              const saved = await api.uploadTabletApk(file);
              setNewest(saved.apk);
              return t('admin.tabletSetup.upload.done', { apk: saved.apk });
            });
          }}
        />
      </label>
      <Status status={status} className="hda-grow" />
    </div>
  );
}

function ProvisionStep({ number, id, address, switching, back, next }: {
  number: number;
  id: string;
  address: Address | null;
  switching: boolean;
  back: () => void;
  next: () => void;
}) {
  const [phase, setPhase] = useState<'idle' | 'waiting' | 'late' | 'arrived'>('idle');
  const { status, run, busy } = useAction();
  const wait = useCallback(async () => {
    setPhase('waiting');
    const started = Date.now();
    for (;;) {
      try {
        const latest = await api.getPanel(id);
        // Its first report, not the provision: the server marks the panel a
        // tablet when it hands over, before the app has said anything.
        if (latest.android?.reported_at && latest.online !== false) {
          setPhase('arrived');
          return;
        }
      } catch {
        // A blip is not the tablet's answer; ask again.
      }
      if (Date.now() - started >= PATIENCE_MS) {
        setPhase('late');
        return;
      }
      await new Promise((resolve) => { setTimeout(resolve, REPORT_MS); });
    }
  }, [id]);
  const provision = () =>
    run(t('admin.tabletSetup.provision.busy'), async () => {
      try {
        await api.provisionTablet(id, target(address));
      } catch (cause) {
        throw new Error(tabletError(message(cause)));
      }
      void wait();
      return t('admin.tabletSetup.provision.done');
    });
  return (
    <Step
      number={number}
      title={t('admin.tabletSetup.provision.title')}
      lines={[
        t('admin.tabletSetup.provision.line'),
        ...(switching ? [t('admin.tabletSetup.provision.switching')] : []),
      ]}
      back={busy ? undefined : back}
      next={next}
      nextDisabled={phase !== 'arrived'}
    >
      <div className="hda-row">
        <Button variant="primary" disabled={busy || phase === 'waiting'} state={busy ? 'loading' : 'idle'} onClick={() => void provision()}>
          {t(phase === 'idle' ? 'admin.tabletSetup.provision.connect' : 'admin.tabletSetup.provision.again')}
        </Button>
        <Status status={status} className="hda-grow" />
      </div>
      {phase === 'waiting' && <Note>{t('admin.tabletSetup.provision.waiting')}</Note>}
      {phase === 'arrived' && <Note tone="ok"><strong>{t('admin.tabletSetup.provision.arrived')}</strong></Note>}
      {phase === 'late' && (
        <>
          <Note tone="alert">{t('admin.tabletSetup.provision.late')}</Note>
          <div><Button onClick={() => void wait()}>{t('admin.tabletSetup.provision.waitAgain')}</Button></div>
        </>
      )}
    </Step>
  );
}

function OwnerStep({ number, id, address, back, next }: {
  number: number;
  id: string;
  address: Address | null;
  back: () => void;
  next: () => void;
}) {
  const [eligible, setEligible] = useState<boolean | null>(null);
  const [reason, setReason] = useState<string | null>(null);
  const [owner, setOwner] = useState(false);
  const { status, run, busy } = useAction();
  const check = () =>
    run(t('admin.tabletSetup.owner.checking'), async () => {
      const result = await api.tabletOwnerCheck(id, target(address));
      setEligible(result.eligible);
      setReason(result.reason);
      if (result.already) setOwner(true);
      return t(result.already ? 'admin.tabletSetup.owner.already' : result.eligible ? 'admin.tabletSetup.owner.eligible' : 'admin.tabletSetup.owner.notYet');
    });
  const make = () =>
    run(t('admin.tabletSetup.owner.making'), async () => {
      try {
        await api.tabletDeviceOwner(id, target(address));
      } catch (cause) {
        throw new Error(message(cause));
      }
      setOwner(true);
      return t('admin.tabletSetup.owner.done');
    });
  return (
    <Step
      number={number}
      title={t('admin.tabletSetup.owner.title')}
      lines={[t('admin.tabletSetup.owner.line1'), t('admin.tabletSetup.owner.line2')]}
      back={busy ? undefined : back}
      next={next}
      nextLabel={t(owner ? 'admin.tabletSetup.next' : 'admin.tabletSetup.skip')}
    >
      {owner && <Note tone="ok">{t('admin.tabletSetup.owner.is')}</Note>}
      {!owner && reason && <Note tone="accent">{reason}</Note>}
      {!owner && (
        <div className="hda-row">
          <Button disabled={busy} onClick={() => void check()}>{t('admin.tabletSetup.owner.check')}</Button>
          {eligible && <Button variant="primary" disabled={busy} onClick={() => void make()}>{t('admin.tabletSetup.owner.make')}</Button>}
          <Status status={status} className="hda-grow" />
        </div>
      )}
    </Step>
  );
}

function CheckStep({ number, id, name, back, onDone }: { number: number; id: string; name: string; back: () => void; onDone: () => void }) {
  const [shot, setShot] = useState<string | null>(null);
  const { status, run, busy } = useAction();
  const look = () =>
    run(t('admin.tabletSetup.look.asking'), async () => {
      const { ready } = await api.requestScreenshot(id);
      const deadline = Date.now() + (ready ? 0 : 10_000);
      for (;;) {
        const next = await api.fetchScreenshot(id);
        if (next) {
          setShot((old) => {
            if (old) URL.revokeObjectURL(old);
            return next.url;
          });
          return t('admin.tabletSetup.look.done');
        }
        if (Date.now() >= deadline) throw new Error(t('admin.tabletSetup.look.late'));
        await new Promise((resolve) => { setTimeout(resolve, 600); });
      }
    });
  useEffect(() => () => { if (shot) URL.revokeObjectURL(shot); }, [shot]);
  return (
    <Step
      number={number}
      title={t('admin.tabletSetup.look.title')}
      lines={[name ? t('admin.tabletSetup.look.line', { name }) : t('admin.tabletSetup.look.lineTablet')]}
      back={busy ? undefined : back}
      next={onDone}
      nextLabel={t('admin.tabletSetup.done')}
    >
      {shot && <img src={shot} alt={t('admin.tabletSetup.look.alt', { name: name || t('admin.tabletSetup.theTablet') })} className="h-auto w-full max-w-[32rem] rounded-lg border border-rule" />}
      <div className="hda-row">
        <Button disabled={busy} state={busy ? 'loading' : 'idle'} onClick={() => void look()}>{t(shot ? 'admin.tabletSetup.look.again' : 'admin.tabletSetup.look.show')}</Button>
        <Status status={status} className="hda-grow" />
      </div>
    </Step>
  );
}

/** "Add a screen" → Android tablet (Homeframe app): the guide, from naming it on. */
export function AddTablet({ onAdded, prefill }: { onAdded?: () => void; prefill?: { address: string; round: number } }) {
  const [key, setKey] = useState(0);
  return (
    <Section
      id="tablet-add"
      title={t('admin.tabletSetup.add.title')}
      hint={t('admin.tabletSetup.add.hint')}
    >
      <TabletSetup key={`${key}:${prefill?.round ?? 0}`} foundAt={prefill?.address} onAdded={onAdded} onClose={() => setKey((value) => value + 1)} />
    </Section>
  );
}
