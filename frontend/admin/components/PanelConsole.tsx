/**
 * One panel, up close: what its glass shows right now, a finger on it, and
 * what has happened to it.
 *
 * Before this, "what is the kitchen showing?" meant walking to the kitchen,
 * and "what happened to it last night?" meant grepping the container log for
 * its id. The screenshot is the panel's own (the agent captures the page over
 * DevTools; a Fully tablet answers its own API), a tap on it is a real touch
 * at that point on the page, and the history is the server's per-panel event
 * log (core/panel_events.py), newest first.
 *
 * A tablet running the Homeframe app (`platform: "android"`) has no Pi under
 * it, so the Pi's controls (Restart screen over USB) are not offered; its
 * battery, lockdown and app version are, with Update app and Reinstall, and
 * battery care (its own charge limit, or a smart plug), and its front camera as a security camera (an RTSP
 * stream to go2rtc that Frigate takes as a camera; always, or only when nobody is home; and the motion
 * sensor read off its frames), and display care (face wake, auto brightness, the
 * burn-in pixel shift), and the voice satellite (wake words heard on the tablet,
 * speech to Home Assistant's Assist over ESPHome). A Fully tablet can switch
 * to the app from here.
 */

import { useCallback, useEffect, useRef, useState } from 'react';

import { api } from '../api';
import { screenAvApi, type CameraPicture } from '../api/screenAv';
import type {
  BatteryCareMode, BluetoothProxyStatus, CameraMode, GestureAction, TabletGesture, TabletGestures, CameraStream, CameraStreamUpdate, PanelEvent, PanelInfo, TabletDisplay,
  TabletSpeaker, TabletVoice, TabletVolume,
} from '../api';
import { confirmDialog } from './ui/confirm';
import { Button, Check, Input, Note, Segmented, Select, Status } from './ui/ad';
import { TabletSetup } from './TabletSetup';
import { WhoIsLooking } from './WhoIsLooking';
import { useAction } from './action';
import { RungStrip, rungsFor } from './PanelHealth';
import { EntityPicker } from './EntityPicker';
import { isolate } from '../../src/core/format.js';
import { formatLocale, t } from '../../src/core/i18n.js';
import { formatTemperature } from '../../src/core/locale.js';
import { inline } from '../lib/inline';

const POLL_MS = 600;
const WAIT_MS = 10_000;

function describe(event: PanelEvent): string {
  const { at: _at, kind, ...detail } = event;
  const parts = Object.entries(detail)
    .filter(([, value]) => value !== null && value !== undefined && value !== '')
    .map(([key, value]) => `${key} ${typeof value === 'object' ? JSON.stringify(value) : String(value)}`);
  return parts.length ? `${kind} — ${parts.join(', ')}` : kind;
}

function when(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime())
    ? iso
    : date.toLocaleString(formatLocale(), { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', second: '2-digit' });
}

/** A catalog id's words, or `other` when there is no id. */
const said = (id: string | undefined, other: string) => (id ? t(id) : other);

/** Each lockdown's id in the catalog. */
const LOCKDOWN: Record<string, string> = {
  device_owner: 'admin.console.lockdown.deviceOwner',
  home_app: 'admin.console.lockdown.homeApp',
  none: 'admin.console.lockdown.none',
};

/** The tablet app's own rungs, in a line of chips; unknown says so. */
export function TabletFacts({ panel }: { panel: PanelInfo }) {
  const android = panel.android ?? {};
  // The iPhone and iPad app says the battery's level, its charger, and whether
  // Guided Access (the one lock iOS has) holds the device to it.
  const ipad = android.platform === 'ios';
  const hot = typeof android.battery_temp_c === 'number' && android.battery_temp_c >= 45;
  const worn = Boolean(android.battery_health && !['good', 'unknown'].includes(android.battery_health));
  // "Only when nobody is home" holding the camera off is the setting working, not a fault.
  const waiting = Boolean(android.camera_error?.startsWith('waiting:'));
  // A call has the camera and gives it back: the stream waiting for that is not a fault either.
  const paused = !android.camera_streaming && Boolean(panel.call_camera?.paused_stream);
  return (
    <ul className="m-0 flex list-none flex-wrap gap-xs p-0 text-xs" aria-label={t('admin.console.facts.label')}>
      <li className="hda-chip">{t('admin.screen.batteryLevel', { level: typeof android.battery === 'number' ? `${android.battery}%` : t('admin.screen.unknownValue') })}</li>
      <li className="hda-chip">{t(android.plugged === true ? 'admin.console.facts.plugged' : android.plugged === false ? 'admin.console.facts.onBattery' : 'admin.console.facts.chargerUnknown')}</li>
      {ipad ? (
        android.lockdown ? <li className="hda-chip">{t(android.lockdown === 'guided_access' ? 'admin.screen.guidedAccess.on' : 'admin.screen.guidedAccess.off')}</li> : null
      ) : (
        <>
          <li className={`hda-chip ${hot ? 'hda-chip--warn' : ''}`}>
            {typeof android.battery_temp_c === 'number' ? formatTemperature(android.battery_temp_c, { digits: 1 }) : t('admin.console.facts.tempUnknown')}
          </li>
          <li className={`hda-chip ${worn ? 'hda-chip--warn' : ''}`}>{t('admin.screen.batteryHealth', { health: android.battery_health ?? t('admin.screen.unknownValue') })}</li>
          <li className="hda-chip">{android.lockdown ? said(LOCKDOWN[android.lockdown], android.lockdown) : t('admin.console.facts.lockdownUnknown')}</li>
        </>
      )}
      <li className="hda-chip">{t('admin.screen.appVersion', { version: panel.health?.agent_version ?? t('admin.screen.unknownValue') })}</li>
      {(panel.camera_stream?.enabled || typeof android.camera_streaming === 'boolean') && (
        <li className={`hda-chip ${panel.camera_stream?.enabled && !android.camera_streaming && !waiting && !paused ? 'hda-chip--warn' : ''}`}>
          {android.camera_streaming
            ? t('admin.console.facts.cameraStreaming')
            : paused
              ? t('admin.screen.cameraPaused.chip')
              : android.camera_error
                ? t('admin.console.facts.cameraNotStreamingWhy', { error: android.camera_error })
                : t('admin.console.facts.cameraNotStreaming')}
        </li>
      )}
      {typeof android.motion === 'boolean' && (
        <li className="hda-chip">
          {t(android.motion ? 'admin.console.facts.motion' : 'admin.console.facts.noMotion')}
          {android.motion_source ? ` (${said(MOTION_SOURCE[android.motion_source], android.motion_source)})` : ''}
        </li>
      )}
      {android.face_wake && (
        <li className={`hda-chip ${FACE_WAKE[android.face_wake] ? '' : 'hda-chip--warn'}`}>
          {said(FACE_WAKE[android.face_wake], t('admin.console.faceWake.other', { state: android.face_wake }))}
        </li>
      )}
      {typeof android.light_lux === 'number' && (
        <li className="hda-chip">
          {typeof android.glass_brightness === 'number'
            ? t('admin.console.facts.luxScreen', { lux: Math.round(android.light_lux), level: android.glass_brightness })
            : t('admin.console.facts.lux', { lux: Math.round(android.light_lux) })}
        </li>
      )}
    </ul>
  );
}

/** Whose frames the motion sensor reads. */
const MOTION_SOURCE: Record<string, string> = {
  stream: 'admin.console.motionSource.stream',
  face_wake: 'admin.console.motionSource.faceWake',
  motion_sensor: 'admin.console.motionSource.motionSensor',
};

/** Face wake's state in the report, in words; anything else is why it cannot look. */
const FACE_WAKE: Record<string, string> = {
  off: 'admin.console.faceWake.off',
  idle: 'admin.console.faceWake.idle',
  watching: 'admin.console.faceWake.watching',
  watching_stream: 'admin.console.faceWake.watchingStream',
};

const DISPLAY_DEFAULTS: TabletDisplay = {
  face_wake: true, auto_brightness: true, burn_in_shift: true, burn_in_minutes: 3, burn_in_px: 4, orientation: 'auto',
};

/**
 * What the tablet does for its own glass (backend models/panel.py
 * `TabletDisplay`): wake on a face while it rests, brightness from its light
 * sensor under the screen's own levels, and a pixel shift against burn-in.
 */
export function DisplayCareEditor({ panel }: { panel: PanelInfo }) {
  const saved = { ...DISPLAY_DEFAULTS, ...panel.tablet_display };
  const [face, setFace] = useState(saved.face_wake);
  const [auto, setAuto] = useState(saved.auto_brightness);
  const [shift, setShift] = useState(saved.burn_in_shift);
  const [minutes, setMinutes] = useState(String(saved.burn_in_minutes));
  const [px, setPx] = useState(String(saved.burn_in_px));
  const { status, run } = useAction();
  const minutesOk = Number.isInteger(Number(minutes)) && Number(minutes) >= 1 && Number(minutes) <= 60;
  const pxOk = Number.isInteger(Number(px)) && Number(px) >= 1 && Number(px) <= 12;
  return (
    <section className="flex flex-col gap-xs" aria-label={t('admin.console.display.title')}>
      <h3 className="m-0 text-sm">{t('admin.console.display.title')}</h3>
      <p className="m-0 text-xs">{t('admin.console.display.about')}</p>
      <div className="hda-row flex-wrap items-end gap-sm">
        <Check label={t('admin.console.display.face')} checked={face} onChange={(event) => setFace(event.target.checked)} />
        <Check label={t('admin.console.display.auto')} checked={auto} onChange={(event) => setAuto(event.target.checked)} />
        <Check label={t('admin.console.display.shift')} checked={shift} onChange={(event) => setShift(event.target.checked)} />
        <label className="hda-field">
          <span className="hda-field__label">{t('admin.console.display.every')}</span>
          <Input size="sm" type="number" min={1} max={60} value={minutes} disabled={!shift} onChange={(event) => setMinutes(event.target.value)} />
        </label>
        <label className="hda-field">
          <span className="hda-field__label">{t('admin.console.display.upTo')}</span>
          <Input size="sm" type="number" min={1} max={12} value={px} disabled={!shift} onChange={(event) => setPx(event.target.value)} />
        </label>
      </div>
      {panel.screen?.brightness_follows ? (
        <p className="m-0 text-xs" data-testid="brightness-follows-note">
          {t('admin.screen.policy.brightnessFollows.note', { entity: isolate(panel.screen.brightness_follows) })}
        </p>
      ) : null}
      <div className="hda-row flex-wrap items-center gap-sm">
        <Button
          size="tiny"
          variant="primary"
          disabled={!minutesOk || !pxOk}
          onClick={() =>
            run(t('admin.messages.privacy.saving'), async () => {
              await api.tabletDisplay(panel.id, {
                face_wake: face,
                auto_brightness: auto,
                burn_in_shift: shift,
                burn_in_minutes: Number(minutes),
                burn_in_px: Number(px),
              });
              return t('admin.console.savedAtOnce');
            })}
        >
          {t('admin.console.display.save')}
        </Button>
        <Status status={status} />
      </div>
    </section>
  );
}

const VOICE_DEFAULTS: TabletVoice = {
  enabled: false, wake_word: 'okay_nabu', second_wake_word: 'hey_jarvis', name: null, sensitivity: null,
};

/** The wake sensitivity's choices, "" for standard (as on a wall's Sound section). */
const SENSITIVITIES = ['less', '', 'more', 'most'] as const;

/** The wake words the app bundles a model for (its ids, as the server stores them). */
const WAKE_WORDS: Array<{ value: string; label: string }> = [
  { value: 'okay_nabu', label: 'Okay Nabu' },
  { value: 'hey_jarvis', label: 'Hey Jarvis' },
  { value: 'hey_mycroft', label: 'Hey Mycroft' },
  { value: 'alexa', label: 'Alexa' },
];

/** An ESPHome device name: lowercase letters, digits and hyphens, at most 31. */
const ESPHOME_NAME = /^[a-z0-9][a-z0-9-]{0,30}$/;

/** What the tablet advertises with no name set (backend models/panel.py `TabletVoice.device_name`). */
function defaultDeviceName(panelId: string): string {
  return `homeframe-${panelId.replace(/_/g, '-')}`.toLowerCase().slice(0, 31);
}

/** A stored id the list does not know is still shown, as itself. */
function wakeWordOptions(...current: Array<string | null>) {
  const known = new Set(WAKE_WORDS.map((w) => w.value));
  const extra = current.filter((id): id is string => !!id && !known.has(id));
  return [...WAKE_WORDS, ...[...new Set(extra)].map((id) => ({ value: id, label: id }))];
}

/**
 * The tablet as a Home Assistant voice satellite (backend models/panel.py
 * `TabletVoice`): it hears the wake word itself and only then streams speech
 * to Assist, as the ESPHome device it advertises.
 */
export function VoiceSatelliteEditor({ panel, ios = false }: { panel: PanelInfo; ios?: boolean }) {
  const saved = { ...VOICE_DEFAULTS, ...panel.tablet_voice };
  // A Kid or Guest screen's voice runs only through the Homeframe integration's
  // scoped agent (#68, docs/PERMISSIONS.md "Voice"): Assist acts past every
  // profile, so a wake word routed anywhere else could unlock a door. Off while
  // that profile's voice is off or a guest's stay ended (not changed here), and
  // until Home Assistant routes it (the switch still saves).
  const heldBy = panel.voice_held_by ?? null;
  const why = panel.voice_held_why ?? (heldBy ? 'profile_off' : null);
  const held = heldBy && why !== 'routing' ? heldBy : null;
  const scoped = panel.voice_scoped ?? null;
  const [enabled, setEnabled] = useState(saved.enabled);
  const [wake, setWake] = useState(saved.wake_word);
  const [second, setSecond] = useState(saved.second_wake_word ?? '');
  const [name, setName] = useState(saved.name ?? '');
  const [sensitivity, setSensitivity] = useState<string>(saved.sensitivity ?? '');
  const { status, run } = useAction();
  const fallback = defaultDeviceName(panel.id);
  const nameOk = name === '' || ESPHOME_NAME.test(name);
  const same = second !== '' && second === wake;
  const options = wakeWordOptions(wake, second);
  return (
    <section className="flex flex-col gap-xs" aria-label={t('admin.console.voice.title')}>
      <h3 className="m-0 text-sm">{t('admin.console.voice.title')}</h3>
      {ios ? (
        // The iPhone and iPad app (ios-app/ Voice/): the same satellite and wake words,
        // only while the app is in front (iOS gives a hidden app no microphone).
        <p className="m-0 text-xs" data-voice-ios="">{t('admin.voice.ios.intro', { name: name || fallback })}</p>
      ) : (
        <p className="m-0 text-xs">{inline('admin.console.voice.about', { name: <code>{name || fallback}</code> })}</p>
      )}
      {/* On, and Home Assistant does not hold its ESPHome connection: no wake word (#299). */}
      {saved.enabled && panel.voice_status?.connected === false ? (
        <Note tone="alert">{t('admin.voice.noHomeAssistant', { name: name || fallback })}</Note>
      ) : null}
      {heldBy ? (
        <Note tone="accent">{t(`admin.voice.held.${why}`, { profile: t(`admin.permissions.profile.${heldBy}`) })}</Note>
      ) : null}
      {scoped ? (
        <Note>{t('admin.voice.scoped', { profile: t(`admin.permissions.profile.${scoped}`) })}</Note>
      ) : null}
      <div className="hda-row flex-wrap items-end gap-sm">
        <Check label={t('admin.console.voice.on')} checked={held ? false : enabled} disabled={Boolean(held)}
          onChange={(event) => setEnabled(event.target.checked)} />
        <label className="hda-field">
          <span className="hda-field__label">{t('admin.console.voice.wake')}</span>
          <Select value={wake} onChange={(event) => setWake(event.target.value)}>
            {options.map((w) => <option key={w.value} value={w.value}>{w.label}</option>)}
          </Select>
        </label>
        <label className="hda-field">
          <span className="hda-field__label">{t('admin.console.voice.second')}</span>
          <Select value={second} onChange={(event) => setSecond(event.target.value)}>
            <option value="">{t('admin.console.voice.none')}</option>
            {options.map((w) => <option key={w.value} value={w.value}>{w.label}</option>)}
          </Select>
        </label>
        <label className="hda-field">
          <span className="hda-field__label">{t('admin.sound.sensitivity')}</span>
          <Select value={sensitivity} onChange={(event) => setSensitivity(event.target.value)}>
            {SENSITIVITIES.map((level) => (
              <option key={level} value={level}>{t(`admin.sound.sensitivity.${level || 'standard'}`)}</option>
            ))}
          </Select>
        </label>
        <label className="hda-field">
          <span className="hda-field__label">{t('admin.console.voice.deviceName')}</span>
          <Input
            size="sm"
            value={name}
            placeholder={fallback}
            maxLength={31}
            onChange={(event) => setName(event.target.value.trim())}
          />
        </label>
      </div>
      <p className="m-0 text-xs">{t(ios ? 'admin.voice.ios.sensitivity.hint' : 'admin.voice.sensitivity.hint')}</p>
      {same && <Note tone="alert">{t('admin.console.voice.same')}</Note>}
      {!nameOk && (
        <Note tone="alert">{t('admin.console.voice.badName')}</Note>
      )}
      <div className="hda-row flex-wrap items-center gap-sm">
        <Button
          size="tiny"
          variant="primary"
          disabled={same || !nameOk}
          onClick={() =>
            run(t('admin.console.saving'), async () => {
              await api.tabletVoice(panel.id, {
                // Held off: the other settings still save, and nothing asks to turn it on.
                ...(held ? {} : { enabled }),
                wake_word: wake,
                second_wake_word: second === '' ? null : second,
                sensitivity: (sensitivity || null) as TabletVoice['sensitivity'],
                name,
              });
              return ios ? t('admin.voice.ios.saved') : t('admin.console.savedAtOnce');
            })}
        >
          {t('admin.console.voice.save')}
        </Button>
        <Status status={status} />
      </div>
    </section>
  );
}

const SPEAKER_DEFAULTS: TabletSpeaker = { enabled: false, server_url: null, duck: true };

/** A Sendspin server's address (backend models/panel.py `SENDSPIN_URL`). */
const SENDSPIN_URL = /^wss?:\/\/[^\s/?#]+(\/[^\s?#]*)?$/;

/**
 * The tablet as a speaker (backend models/panel.py `TabletSpeaker`, #85): a player in
 * Music Assistant that plays in sync with the house's other speakers (Sendspin), and a
 * media player in Home Assistant (the tablet's ESPHome device) for announcements,
 * chimes and URLs. Off unless turned on here.
 */
export function SpeakerEditor({ panel, ios = false }: { panel: PanelInfo; ios?: boolean }) {
  const saved = { ...SPEAKER_DEFAULTS, ...panel.tablet_speaker };
  const [enabled, setEnabled] = useState(saved.enabled);
  const [address, setAddress] = useState(saved.server_url ?? '');
  const [duck, setDuck] = useState(saved.duck !== false);
  const { status, run } = useAction();
  const device = panel.tablet_voice?.name || defaultDeviceName(panel.id);
  const addressOk = address === '' || SENDSPIN_URL.test(address);
  return (
    <section className="flex flex-col gap-xs" aria-label={t('admin.speaker.title')}>
      <h3 className="m-0 text-sm">{t('admin.speaker.title')}</h3>
      <p className="m-0 text-xs">
        {ios ? t('admin.speaker.ios.about', { player: panel.name }) : t('admin.speaker.about', { player: panel.name, device })}
      </p>
      {saved.enabled && <p className="m-0 text-xs"><strong>{speakerStatusText(panel.speaker_status, ios)}</strong></p>}
      <div className="hda-row flex-wrap items-end gap-sm">
        <Check label={t('admin.speaker.use')} checked={enabled} onChange={(event) => setEnabled(event.target.checked)} />
        <label className="hda-field">
          <span className="hda-field__label">{t('admin.speaker.address')}</span>
          <Input
            size="sm"
            value={address}
            placeholder="ws://music-assistant:8927/sendspin"
            maxLength={255}
            onChange={(event) => setAddress(event.target.value.trim())}
          />
        </label>
      </div>
      <p className="m-0 text-xs">{t('admin.speaker.addressHint')}</p>
      {!addressOk && <Note tone="alert">{t('admin.speaker.addressBad')}</Note>}
      <div className="hda-row flex-wrap items-center gap-sm">
        <Check
          label={t('admin.speaker.duck')}
          checked={duck}
          onChange={(event) => {
            const wanted = event.target.checked;
            run(t('admin.speaker.saving'), async () => {
              await api.tabletSpeaker(panel.id, { duck: wanted });
              setDuck(wanted);
              return wanted ? t('admin.speaker.duckOn') : t('admin.speaker.duckOff');
            });
          }}
        />
      </div>
      <div className="hda-row flex-wrap items-center gap-sm">
        <Button
          size="tiny"
          variant="primary"
          disabled={!addressOk}
          onClick={() =>
            run(t('admin.speaker.saving'), async () => {
              await api.tabletSpeaker(panel.id, { enabled, server_url: address });
              return ios ? t('admin.speaker.ios.saved') : t('admin.speaker.saved');
            })}
        >
          {t('admin.speaker.save')}
        </Button>
        <Status status={status} />
      </div>
    </section>
  );
}

const BLUETOOTH_STATUS: Record<BluetoothProxyStatus['state'], string> = {
  waiting: 'admin.bluetoothProxy.status.waiting',
  scanning: 'admin.bluetoothProxy.status.scanning',
  no_permission: 'admin.bluetoothProxy.status.noPermission',
  bluetooth_off: 'admin.bluetoothProxy.status.bluetoothOff',
  unsupported: 'admin.bluetoothProxy.status.unsupported',
  failed: 'admin.bluetoothProxy.status.failed',
};

/**
 * The tablet as a Home Assistant Bluetooth proxy (backend models/panel.py
 * `TabletBluetoothProxy`, #241): passive scanning on its ESPHome device, raw
 * advertisements to Home Assistant as an ESP32 proxy sends them, and active connections
 * on their own switch. Off unless turned on here.
 */
export function BluetoothProxyEditor({ panel }: { panel: PanelInfo }) {
  const [enabled, setEnabled] = useState(panel.tablet_bluetooth_proxy?.enabled === true);
  const [connections, setConnections] = useState(panel.tablet_bluetooth_proxy?.connections === true);
  const { status, run } = useAction();
  const device = panel.tablet_voice?.name || defaultDeviceName(panel.id);
  const said = panel.bluetooth_proxy_status;
  return (
    <section className="flex flex-col gap-xs" aria-label={t('admin.bluetoothProxy.title')}>
      <h3 className="m-0 text-sm">{t('admin.bluetoothProxy.title')}</h3>
      <p className="m-0 text-xs">{t('admin.bluetoothProxy.about', { device })}</p>
      <p className="m-0 text-xs">{t('admin.bluetoothProxy.beta')}</p>
      {enabled && panel.tablet_bluetooth_proxy?.enabled && (
        <p className="m-0 text-xs">
          <strong>{t(said ? BLUETOOTH_STATUS[said.state] ?? 'admin.bluetoothProxy.status.none' : 'admin.bluetoothProxy.status.none')}</strong>
        </p>
      )}
      <div className="hda-row flex-wrap items-center gap-sm">
        <Check
          label={t('admin.bluetoothProxy.use')}
          checked={enabled}
          onChange={(event) => {
            const wanted = event.target.checked;
            run(t('admin.bluetoothProxy.saving'), async () => {
              await api.tabletBluetoothProxy(panel.id, { enabled: wanted });
              setEnabled(wanted);
              return wanted ? t('admin.bluetoothProxy.on') : t('admin.bluetoothProxy.off');
            });
          }}
        />
        {enabled && (
          <Check
            label={t('admin.bluetoothProxy.connections')}
            checked={connections}
            onChange={(event) => {
              const wanted = event.target.checked;
              run(t('admin.bluetoothProxy.saving'), async () => {
                await api.tabletBluetoothProxy(panel.id, { connections: wanted });
                setConnections(wanted);
                return wanted ? t('admin.bluetoothProxy.connectionsOn') : t('admin.bluetoothProxy.connectionsOff');
              });
            }}
          />
        )}
        <Status status={status} />
      </div>
    </section>
  );
}

const GESTURE_NAMES: TabletGesture[] = [
  'open_palm', 'closed_fist', 'pointing_up', 'thumb_up', 'thumb_down', 'victory', 'i_love_you', 'swipe_left', 'swipe_right',
];
const GESTURE_ACTIONS: GestureAction[] = ['none', 'play_pause', 'next', 'previous', 'volume_up', 'volume_down'];
const GESTURE_KEY: Record<TabletGesture, string> = {
  open_palm: 'openPalm', closed_fist: 'closedFist', pointing_up: 'pointingUp', thumb_up: 'thumbUp', thumb_down: 'thumbDown',
  victory: 'victory', i_love_you: 'iLoveYou', swipe_left: 'swipeLeft', swipe_right: 'swipeRight',
};
const ACTION_KEY: Record<GestureAction, string> = {
  none: 'none', play_pause: 'playPause', next: 'next', previous: 'previous', volume_up: 'volumeUp', volume_down: 'volumeDown',
};

/**
 * Hand gestures in front of the tablet's camera (backend models/panel.py `TabletGestures`,
 * #241): seen on the tablet only, each one mapped to an action on a picked media player,
 * and every one a `homeframe_gesture` event in Home Assistant. Off unless turned on here.
 */
export function GesturesEditor({ panel, wall = false }: { panel: PanelInfo; wall?: boolean }) {
  const saved = panel.tablet_gestures;
  // A wall's words where they differ from a tablet's: the page's browser looks, and shares the camera.
  const w = (key: string) => t(wall ? `admin.gestures.wall.${key}` : `admin.gestures.${key}`);
  const stopped = !saved?.enabled ? saved?.stopped : null;
  const [enabled, setEnabled] = useState(saved?.enabled === true);
  const [player, setPlayer] = useState<string | null>(saved?.media_player ?? null);
  const [actions, setActions] = useState<Partial<Record<TabletGesture, GestureAction>>>(saved?.actions ?? {
    open_palm: 'play_pause', thumb_up: 'next', thumb_down: 'previous', swipe_left: 'next', swipe_right: 'previous',
  });
  const { status, run } = useAction();
  const said = panel.gesture_status;
  const save = (body: Partial<TabletGestures>, done: string) => run(t('admin.gestures.saving'), async () => {
    await (wall ? api.screenGestures : api.tabletGestures)(panel.id, body);
    return done;
  });
  return (
    <section className="flex flex-col gap-xs" aria-label={t('admin.gestures.title')}>
      <h3 className="m-0 text-sm">{t('admin.gestures.title')}</h3>
      <p className="m-0 text-xs">{w('about')}</p>
      <p className="m-0 text-xs"><strong>{w('privacy')}</strong></p>
      <p className="m-0 text-xs">{w('beta')}</p>
      {wall && <p className="m-0 text-xs">{t('admin.gestures.wall.camera')}</p>}
      {stopped && !enabled && (
        <p className="m-0 text-xs" role="status">{t('admin.gestures.wall.tooSlow', { ms: stopped.ms })}</p>
      )}
      <div className="hda-row flex-wrap items-center gap-sm">
        <Check
          label={t('admin.gestures.use')}
          checked={enabled}
          onChange={(event) => {
            const wanted = event.target.checked;
            setEnabled(wanted);
            save({ enabled: wanted }, wanted ? w('on') : w('off'));
          }}
        />
        <Status status={status} />
      </div>
      {enabled && saved?.enabled && (
        <p className="m-0 text-xs">
          {said
            ? t('admin.gestures.last', { gesture: t(`admin.gestures.gesture.${GESTURE_KEY[said.gesture] ?? 'openPalm'}`) })
            : t('admin.gestures.none')}
        </p>
      )}
      {enabled && (
        <>
          <EntityPicker
            label={t('admin.gestures.player')}
            domains={['media_player']}
            value={player}
            onChange={(id) => {
              setPlayer(id);
              save({ media_player: id }, t('admin.gestures.saved'));
            }}
          />
          {!player && <p className="m-0 text-xs">{t('admin.gestures.noPlayer')}</p>}
          <div className="flex flex-col gap-xs">
            {GESTURE_NAMES.map((gesture) => (
              <label key={gesture} className="hda-field">
                <span className="hda-field__label">{t(`admin.gestures.gesture.${GESTURE_KEY[gesture]}`)}</span>
                <Select
                  value={actions[gesture] ?? 'none'}
                  onChange={(event) => {
                    const next = { ...actions, [gesture]: event.target.value as GestureAction };
                    setActions(next);
                    save({ actions: next }, t('admin.gestures.saved'));
                  }}
                >
                  {GESTURE_ACTIONS.map((action) => (
                    <option key={action} value={action}>{t(`admin.gestures.action.${ACTION_KEY[action]}`)}</option>
                  ))}
                </Select>
              </label>
            ))}
          </div>
          <p className="m-0 text-xs">{t('admin.gestures.event')}</p>
        </>
      )}
    </section>
  );
}

/** What the tablet's speaker is doing, in words (`speaker_status`, #112). */
export function speakerStatusText(status: PanelInfo['speaker_status'], ios = false): string {
  if (!status) return ios ? t('admin.speaker.ios.status.waiting') : t('admin.speaker.status.waiting');
  const server = status.server || t('admin.speaker.status.server');
  if (status.state === 'playing') return t('admin.speaker.status.playing', { server });
  if (status.state === 'connected') return t('admin.speaker.status.connected', { server });
  return status.error
    ? t('admin.speaker.status.cannotConnect', { error: status.error })
    : t('admin.speaker.status.connecting');
}

/** Each kind of sound, with its label's id in the catalog. */
const VOLUME_KINDS: Array<{ key: keyof TabletVolume; label: string }> = [
  { key: 'replies', label: 'admin.console.levels.replies' },
  { key: 'announcements', label: 'admin.console.levels.announcements' },
  { key: 'calls', label: 'admin.console.levels.calls' },
  { key: 'alarms', label: 'admin.console.levels.alarms' },
];

const asText = (value: number | null | undefined) => (value === null || value === undefined ? '' : String(value));

/**
 * How loud each kind of sound is on the tablet (backend models/panel.py
 * `TabletVolume`), the same levels as the screen's own Volume sheet. Opens at
 * what is saved, then at what the server shows (the tablet's own streams
 * where nothing is saved yet).
 */
export function SoundLevelsEditor({ panel }: { panel: PanelInfo }) {
  const saved = panel.tablet_volume;
  const [levels, setLevels] = useState<Record<keyof TabletVolume, string>>({
    replies: asText(saved?.replies), announcements: asText(saved?.announcements),
    calls: asText(saved?.calls), alarms: asText(saved?.alarms),
  });
  // Only the levels changed here are sent: one shown from the tablet's stream or
  // the house's alarm default stays unsaved until somebody sets it.
  const [changed, setChanged] = useState<Set<keyof TabletVolume>>(new Set());
  const edited = useRef(false);
  const { status, run } = useAction();
  useEffect(() => {
    let live = true;
    api.tabletVolume(panel.id).then((reply) => {
      if (!live || edited.current || !reply?.levels) return;
      const shown = reply.levels;
      setLevels((now) => ({
        replies: now.replies || asText(shown.replies),
        announcements: now.announcements || asText(shown.announcements),
        calls: now.calls || asText(shown.calls),
        alarms: now.alarms || asText(shown.alarms),
      }));
    }, () => {});
    return () => { live = false; };
  }, [panel.id]);
  const ok = (text: string) => text === '' || (Number.isInteger(Number(text)) && Number(text) >= 0 && Number(text) <= 100);
  const allOk = VOLUME_KINDS.every(({ key }) => ok(levels[key]));
  const toSend = VOLUME_KINDS.filter(({ key }) => changed.has(key) && levels[key] !== '');
  return (
    <section className="flex flex-col gap-xs" aria-label={t('admin.console.levels.title')}>
      <h3 className="m-0 text-sm">{t('admin.console.levels.title')}</h3>
      <p className="m-0 text-xs">{t('admin.console.levels.about')}</p>
      <div className="hda-row flex-wrap items-end gap-sm">
        {VOLUME_KINDS.map(({ key, label }) => (
          <label key={key} className="hda-field">
            <span className="hda-field__label">{t(label)}</span>
            <Input
              size="sm"
              type="number"
              min={0}
              max={100}
              value={levels[key]}
              placeholder="—"
              onChange={(event) => {
                edited.current = true;
                const value = event.target.value;
                setLevels((now) => ({ ...now, [key]: value }));
                setChanged((now) => new Set(now).add(key));
              }}
            />
          </label>
        ))}
      </div>
      {!allOk && <Note tone="alert">{t('admin.console.levels.bad')}</Note>}
      <div className="hda-row flex-wrap items-center gap-sm">
        <Button
          size="tiny"
          variant="primary"
          disabled={!allOk || toSend.length === 0}
          onClick={() =>
            run(t('admin.console.saving'), async () => {
              const body: Partial<TabletVolume> = {};
              for (const { key } of toSend) body[key] = Number(levels[key]);
              await api.setTabletVolume(panel.id, body);
              setChanged(new Set());
              return t('admin.console.savedAtOnce');
            })}
        >
          {t('admin.console.levels.save')}
        </Button>
        <Status status={status} />
      </div>
    </section>
  );
}

/**
 * Why this tablet's camera cannot be in a call, in a sentence: its app is from
 * before the camera in calls, or it has no front camera. Nothing when it can,
 * or when the server cannot tell (#242: the switch used to sit on with nothing said).
 */
export function callCameraWords(panel: PanelInfo): string | null {
  const said = panel.call_camera;
  if (said?.state === 'app_too_old') {
    return t('admin.screen.intercomCamera.appTooOld', {
      version: panel.health?.agent_version ?? t('admin.screen.unknownValue'), needs: said.needs,
    });
  }
  if (said?.state === 'no_camera') return t('admin.screen.intercomCamera.noCamera');
  return null;
}

/** Intercom calls to this tablet: rung and answered by hand, unless the household says otherwise. */
export function IntercomEditor({ panel }: { panel: PanelInfo }) {
  const [auto, setAuto] = useState(Boolean(panel.intercom_auto_answer));
  const [camera, setCamera] = useState(Boolean(panel.intercom_camera));
  const { status, run } = useAction();
  const cannot = callCameraWords(panel);
  return (
    <section className="flex flex-col gap-xs" aria-label={t('admin.console.intercom.title')}>
      <h3 className="m-0 text-sm">{t('admin.console.intercom.title')}</h3>
      <p className="m-0 text-xs">{t('admin.console.intercom.about')}</p>
      <div className="hda-row flex-wrap items-center gap-sm">
        <Check
          label={t('admin.console.intercom.auto')}
          checked={auto}
          onChange={(event) => {
            const on = event.target.checked;
            run(t('admin.console.saving'), async () => {
              await api.updatePanel(panel.id, { intercom_auto_answer: on });
              setAuto(on);
              return t(on ? 'admin.console.intercom.autoOn' : 'admin.console.intercom.autoOff');
            });
          }}
        />
        <Check
          label={t('admin.screen.intercomCamera')}
          checked={camera}
          onChange={(event) => {
            const on = event.target.checked;
            run(t('admin.console.saving'), async () => {
              await api.updatePanel(panel.id, { intercom_camera: on });
              setCamera(on);
              // Turned on where it cannot work yet: the reason below is the answer, not "is shown".
              if (on && cannot) return t('admin.screen.intercomCamera.saidOnNotYet');
              return t(on ? 'admin.screen.intercomCamera.saidOn' : 'admin.screen.intercomCamera.saidOff');
            });
          }}
        />
        <Status status={status} />
      </div>
      {cannot && <p className="m-0 text-xs" role="note" aria-label={t('admin.screen.intercomCamera.whyLabel')}>{cannot}</p>}
      <p className="m-0 text-xs">{t('admin.screen.intercomCamera.hint')}</p>
    </section>
  );
}

/**
 * An iPhone or iPad as a room's screen: its front camera in calls, the
 * tablet's switch and rules (ios-app/ Intercom/CallCamera.swift). Calls
 * themselves need no setting there: the app rings and answers by hand.
 */
export function DeviceCameraEditor({ panel }: { panel: PanelInfo }) {
  const [camera, setCamera] = useState(Boolean(panel.intercom_camera));
  const { status, run } = useAction();
  const cannot = panel.call_camera?.state === 'no_camera' ? t('admin.screen.intercomCamera.iosNoCamera') : null;
  return (
    <section className="flex flex-col gap-xs" aria-label={t('admin.screen.intercomCamera.whyLabel')}>
      <h3 className="m-0 text-sm">{t('admin.screen.intercomCamera.whyLabel')}</h3>
      <div className="hda-row flex-wrap items-center gap-sm">
        <Check
          label={t('admin.screen.intercomCamera.ios')}
          checked={camera}
          onChange={(event) => {
            const on = event.target.checked;
            run(t('admin.sound.saving'), async () => {
              await api.updatePanel(panel.id, { intercom_camera: on });
              setCamera(on);
              if (on && cannot) return t('admin.screen.intercomCamera.iosNotYet');
              return t(on ? 'admin.screen.intercomCamera.saidOn' : 'admin.screen.intercomCamera.saidOff');
            });
          }}
        />
        <Status status={status} />
      </div>
      {cannot && <p className="m-0 text-xs" role="note">{cannot}</p>}
      <p className="m-0 text-xs">{t('admin.screen.intercomCamera.iosHint')}</p>
    </section>
  );
}

/**
 * A message's chime on this screen (backend messages/chime.py): one soft chime
 * when a message arrives here. A Pi or the tablet app plays it itself; any
 * other screen has its room's voice speaker play it.
 */
export function MessageChimeEditor({ panel }: { panel: PanelInfo }) {
  const [on, setOn] = useState(panel.message_chime !== false);
  const { status, run } = useAction();
  return (
    <section className="flex flex-col gap-xs" aria-label={t('admin.screen.messageChime')}>
      <h3 className="m-0 text-sm">{t('admin.screen.messageChime')}</h3>
      <p className="m-0 text-xs">{t('admin.screen.messageChime.hint')}</p>
      <div className="hda-row flex-wrap items-center gap-sm">
        <Check
          label={t('admin.screen.messageChime.on')}
          checked={on}
          onChange={(event) => {
            const wanted = event.target.checked;
            run(t('admin.console.saving'), async () => {
              await api.updatePanel(panel.id, { message_chime: wanted });
              setOn(wanted);
              return wanted ? t('admin.screen.messageChime.saidOn') : t('admin.screen.messageChime.saidOff');
            });
          }}
        />
        <Status status={status} />
      </div>
    </section>
  );
}

const BATTERY_CARE: Array<{ value: BatteryCareMode; label: string }> = [
  { value: 'builtin', label: 'admin.console.battery.builtin' },
  { value: 'smart_plug', label: 'admin.console.battery.plug' },
  { value: 'off', label: 'admin.console.battery.off' },
];

/** A record from a server too old to say: a plug meant smart plug mode. */
function careOf(panel: PanelInfo): BatteryCareMode {
  return panel.battery_care ?? (panel.charger_switch ? 'smart_plug' : 'builtin');
}

/**
 * Within this of the limit, plugged in and not charging is the limit holding
 * (backend panels/charge_limit.py says 10 before it calls it a fault; the
 * line here is closer, so "holding" is never said of a stalled charger).
 */
const HOLDING_WITHIN = 5;

/**
 * What the tablet's own charge limit is doing, in a sentence: from what the
 * server found over ADB and what the tablet last reported.
 */
export function builtinStatus(panel: PanelInfo): { text: string; warn: boolean } {
  const android = panel.android ?? {};
  const limit = panel.charge_limit_percent ?? 80;
  switch (android.charge_limit) {
    case 'unsupported':
      return { text: t('admin.console.limit.unsupported'), warn: true };
    case 'off':
      return { text: t('admin.console.limit.off'), warn: true };
    case 'error':
      return { text: t('admin.console.limit.error'), warn: true };
    case 'on':
      break;
    default:
      return { text: t('admin.console.limit.notYet'), warn: false };
  }
  const battery = android.battery;
  if (android.plugged === false) return { text: t('admin.console.limit.onBattery', { limit }), warn: false };
  if (android.plugged !== true || typeof battery !== 'number') return { text: t('admin.console.limit.stopsAt', { limit }), warn: false };
  if (android.charging === true && battery < limit) return { text: t('admin.console.limit.chargingTo', { limit }), warn: false };
  if (battery >= limit - HOLDING_WITHIN) return { text: t('admin.console.limit.holding', { battery }), warn: false };
  if (android.charging === false) return { text: t('admin.console.limit.stalled', { battery }), warn: true };
  return { text: t('admin.console.limit.chargingTo', { limit }), warn: false };
}

/**
 * Battery care: how this tablet's battery is kept off 100% (backend
 * panels/battery.py, panels/charge_limit.py). The tablet's own limit needs
 * nothing bought; a smart plug works on any tablet; off does neither.
 */
export function BatteryCareEditor({ panel }: { panel: PanelInfo }) {
  const [saved, setSaved] = useState<BatteryCareMode>(careOf(panel));
  const [mode, setMode] = useState<BatteryCareMode>(saved);
  const [plug, setPlug] = useState(panel.charger_switch ?? '');
  const [low, setLow] = useState(String(panel.charge_low ?? 40));
  const [high, setHigh] = useState(String(panel.charge_high ?? 80));
  const { status, run } = useAction();
  const plugOk = /^switch\.[a-z0-9_]+$/.test(plug);
  const band = Number(high) - Number(low) >= 10;
  const plugMode = mode === 'smart_plug';
  const builtin = mode === 'builtin' && saved === 'builtin' ? builtinStatus(panel) : null;
  return (
    <section className="flex flex-col gap-xs" aria-label={t('admin.console.battery.title')}>
      <h3 className="m-0 text-sm">{t('admin.console.battery.title')}</h3>
      <p className="m-0 text-xs">{t('admin.console.battery.about')}</p>
      <Segmented label={t('admin.console.battery.how')} value={mode} onChange={setMode}
        options={BATTERY_CARE.map((option) => ({ ...option, label: t(option.label) }))} />
      {mode === 'builtin' && (
        <Note tone={builtin?.warn ? 'alert' : 'default'}>
          {builtin ? builtin.text : t('admin.console.limit.notYet')}
        </Note>
      )}
      {mode === 'off' && (
        <p className="m-0 text-xs">{t('admin.console.battery.offNote')}</p>
      )}
      <div className="hda-row flex-wrap items-end gap-sm">
        {plugMode && (
          <>
            <div className="hda-field">
              {/* A picker, not a typed id: the switch the charger is plugged into, by its name. */}
              <EntityPicker label={t('admin.console.battery.plugLabel')} value={plug || null} domains={['switch']} onChange={(entityId) => setPlug(entityId ?? '')} />
              <span className="hda-field__hint">{t('admin.console.battery.plugHint')}</span>
            </div>
            <label className="hda-field">
              <span className="hda-field__label">{t('admin.console.battery.onAt')}</span>
              <Input size="sm" type="number" min={5} max={90} value={low} onChange={(event) => setLow(event.target.value)} />
            </label>
            <label className="hda-field">
              <span className="hda-field__label">{t('admin.console.battery.offAt')}</span>
              <Input size="sm" type="number" min={15} max={100} value={high} onChange={(event) => setHigh(event.target.value)} />
            </label>
          </>
        )}
        <Button
          size="tiny"
          variant="primary"
          disabled={plugMode && (!plugOk || !band)}
          title={plugMode && !plugOk ? t('admin.console.battery.choosePlug') : plugMode && !band ? t('admin.console.battery.band') : undefined}
          onClick={() =>
            run(t('admin.console.saving'), async () => {
              await api.updatePanel(
                panel.id,
                plugMode
                  ? { battery_care: mode, charger_switch: plug, charge_low: Number(low), charge_high: Number(high) }
                  : { battery_care: mode },
              );
              setSaved(mode);
              if (plugMode) return t('admin.console.battery.kept', { low, high });
              return t(mode === 'builtin' ? 'admin.console.battery.savedBuiltin' : 'admin.console.battery.savedOff');
            })}
        >
          {t('admin.console.battery.save')}
        </Button>
        <Status status={status} />
      </div>
    </section>
  );
}

const CAMERA_DEFAULTS: CameraStream = {
  enabled: false, mode: 'off', motion_sensor: false, only_when_plugged: true, resolution: '1280x720', fps: 5,
  bitrate_kbps: 1200, url: null, has_url: false,
};

const CAMERA_MODES: Array<{ value: CameraMode; label: string }> = [
  { value: 'off', label: 'admin.console.camera.mode.off' },
  { value: 'always', label: 'admin.console.camera.mode.always' },
  { value: 'away', label: 'admin.console.camera.mode.away' },
];

/** A record from a server too old to say: on meant always. */
function cameraMode(stream: CameraStream): CameraMode {
  return stream.mode ?? (stream.enabled ? 'always' : 'off');
}

/** The server's answer to "is the house empty?", in words, for `away`. */
function houseWords(presence: CameraStream['presence']): string {
  if (!presence) return t('admin.console.camera.house.unknown');
  if (presence.house_empty === true) return t('admin.console.camera.house.empty', { reason: presence.reason });
  if (presence.house_empty === false) return t('admin.console.camera.house.waits', { reason: presence.reason });
  return t('admin.console.camera.house.off', { reason: presence.reason });
}

/** An RTSP publish URL the server will take (backend panels/tablet_camera.py has the full check). */
const RTSP_URL = /^rtsp:\/\/([^\s/?#@]+@)?[A-Za-z0-9.\-[\]:]+\/[A-Za-z0-9._~%/-]+$/i;
/** A wall's streamer also speaks `rtsps://`, for an RTSP server that offers TLS. */
const RTSP_URL_WALL = /^rtsps?:\/\/([^\s/?#@]+@)?[A-Za-z0-9.\-[\]:]+\/[A-Za-z0-9._~%/-]+$/i;

/** Why a wall's stream is not live, for the codes its agent sends (agent camera.py, camstream.py). */
const WALL_WHY = [
  'someone_home', 'presence_unknown', 'unreachable', 'refused', 'needs_login', 'rejected', 'tls',
  'no_answer', 'lost', 'no_camera', 'camera_busy', 'intercom', 'not_installed', 'no_tools', 'no_ffmpeg',
  'no_format', 'encoder', 'no_picture', 'stalled', 'not_running',
];

/** What a wall screen's house camera is doing, in a sentence; nothing while it is off. */
export function wallCameraWords(status: CameraStream['status']): string | null {
  if (!status || status.state === 'off') return null;
  if (status.state === 'live') return t('admin.houseCamera.state.live', { size: status.size ?? '' });
  if (status.state === 'starting') return t('admin.houseCamera.state.starting');
  return t(`admin.houseCamera.why.${WALL_WHY.includes(status.why ?? '') ? status.why : 'other'}`);
}

/**
 * A screen's own camera as a security camera: H.264 pushed over RTSP to
 * go2rtc, which Frigate then takes as a camera. The URL may carry a password,
 * so it is write-only here: the server only ever shows it masked. A tablet
 * with the app, or (`wall`) a Pi or PC screen whose agent reports a camera:
 * the same setting and the same server code, less what only a tablet has
 * (a battery, the motion sensor setting).
 */
export function CameraStreamEditor({ panel, wall = false }: { panel: PanelInfo; wall?: boolean }) {
  const [saved, setSaved] = useState<CameraStream>({ ...CAMERA_DEFAULTS, ...panel.camera_stream });
  const [mode, setMode] = useState<CameraMode>(cameraMode(saved));
  const [motion, setMotion] = useState(Boolean(saved.motion_sensor));
  const [plugged, setPlugged] = useState(saved.only_when_plugged);
  const enabled = mode !== 'off';
  const [url, setUrl] = useState('');
  const [resolution, setResolution] = useState(saved.resolution);
  const [fps, setFps] = useState(String(saved.fps));
  const [bitrate, setBitrate] = useState(String(saved.bitrate_kbps));
  const [turned, setTurned] = useState(Boolean(saved.upside_down));
  const [sharpness, setSharpness] = useState(saved.sharpness == null ? '' : String(saved.sharpness));
  const [mains, setMains] = useState(saved.mains_hz == null ? '' : String(saved.mains_hz));
  const [picture, setPicture] = useState<CameraPicture | null>(null);
  const { status, run } = useAction();
  // What the screen's camera offers (its own sizes and sharpness range), as its agent last said.
  useEffect(() => {
    if (!wall) return;
    let live = true;
    screenAvApi.get(panel.id).then(
      (view) => {
        const cams = view.devices?.cameras ?? [];
        const picked = cams.find((c) => c.id === view.devices?.picked.camera) ?? cams[0];
        if (live) setPicture(picked?.picture ?? null);
      },
      () => undefined,
    );
    return () => { live = false; };
  }, [wall, panel.id]);
  const sizes = picture?.sizes ?? [];
  const urlOk = url === '' || (wall ? RTSP_URL_WALL : RTSP_URL).test(url);
  const sizeOk = /^[1-9][0-9]{2,3}x[1-9][0-9]{2,3}$/.test(resolution);
  const fpsOk = Number(fps) >= 1 && Number(fps) <= 30;
  const rateOk = Number(bitrate) >= 100 && Number(bitrate) <= 8000;
  const hasUrl = url !== '' || Boolean(saved.has_url);
  const save = (body: CameraStreamUpdate, said: (now: CameraStream) => string) =>
    run(t('admin.console.saving'), async () => {
      const now = await (wall ? api.screenCamera : api.tabletCamera)(panel.id, body);
      setSaved(now);
      setUrl('');
      return said(now);
    });
  return (
    <section className="flex flex-col gap-xs" aria-label={t('admin.console.camera.title')}>
      <h3 className="m-0 text-sm">{t('admin.console.camera.title')}</h3>
      {wall ? (
        <p className="m-0 text-xs">{t('admin.houseCamera.intro')}</p>
      ) : (
        <p className="m-0 text-xs">
          {inline('admin.console.camera.about', { address: <code>rtsp://&lt;host&gt;:8554/&lt;name&gt;</code> })}
        </p>
      )}
      <Segmented label={t('admin.console.camera.when')} value={mode} onChange={setMode}
        options={CAMERA_MODES.map((option) => ({ ...option, label: t(option.label) }))} />
      {mode === 'away' && (
        <p className="m-0 text-xs" role="note" aria-label={t('admin.console.camera.houseLabel')}>
          {t('admin.console.camera.away')} {houseWords(saved.presence)}
        </p>
      )}
      {!wall && panel.call_camera?.paused_stream && !panel.android?.camera_streaming && (
        <p className="m-0 text-xs" role="note" aria-label={t('admin.screen.cameraPaused.label')}>{t('admin.screen.cameraPaused')}</p>
      )}
      {wall && <p className="m-0 text-xs" role="note">{t('admin.houseCamera.sharing')}</p>}
      {wall && (
        <Check
          label={t('admin.houseCamera.upsideDown')}
          checked={turned}
          onChange={(event) => setTurned(event.target.checked)}
        />
      )}
      {!wall && (
        <div className="hda-row flex-wrap items-end gap-sm">
          <Check label={t('admin.console.camera.plugged')} checked={plugged} onChange={(event) => setPlugged(event.target.checked)} />
          <Check label={t('admin.console.camera.motion')} checked={motion} onChange={(event) => setMotion(event.target.checked)} />
        </div>
      )}
      {!wall && (
        <p className="m-0 text-xs">
          {inline('admin.console.camera.motionAbout', { entity: <code>binary_sensor.&lt;tablet&gt;_motion</code> })}
        </p>
      )}
      <div className="hda-row flex-wrap items-end gap-sm">
        <label className="hda-field">
          <span className="hda-field__label">{t('admin.console.camera.url')}</span>
          <Input
            mono
            size="sm"
            autoComplete="off"
            spellCheck={false}
            value={url}
            placeholder={saved.url ? t('admin.console.camera.urlSaved', { url: saved.url }) : 'rtsp://192.0.2.10:8554/hall_tablet'}
            onChange={(event) => setUrl(event.target.value.trim())}
          />
          <span className="hda-field__hint">{t('admin.console.camera.urlHint')}</span>
        </label>
        <label className="hda-field">
          <span className="hda-field__label">{t('admin.console.camera.size')}</span>
          {wall && sizes.length > 0 ? (
            <Select value={resolution} onChange={(event) => setResolution(event.target.value)}>
              {(sizes.includes(resolution) ? sizes : [resolution, ...sizes]).map((size) => (
                <option key={size} value={size}>{size}</option>
              ))}
            </Select>
          ) : (
            <Input mono size="sm" value={resolution} onChange={(event) => setResolution(event.target.value.trim())} />
          )}
          {wall && <span className="hda-field__hint">{t('admin.houseCamera.sizeHint')}</span>}
        </label>
        <label className="hda-field">
          <span className="hda-field__label">{t('admin.console.camera.fps')}</span>
          <Input size="sm" type="number" min={1} max={30} value={fps} onChange={(event) => setFps(event.target.value)} />
        </label>
        <label className="hda-field">
          <span className="hda-field__label">kbit/s</span>
          <Input size="sm" type="number" min={100} max={8000} value={bitrate} onChange={(event) => setBitrate(event.target.value)} />
        </label>
      </div>
      {wall && (
        <div className="hda-row flex-wrap items-end gap-sm" role="group" aria-label={t('admin.houseCamera.picture')}>
          {picture?.sharpness && (
            <label className="hda-field">
              <span className="hda-field__label">{t('admin.houseCamera.sharpness')}</span>
              <Select value={sharpness} onChange={(event) => setSharpness(event.target.value)}>
                <option value="">{t('admin.houseCamera.cameraOwn')}</option>
                {[0, 2, 4, 6, 8, 10].map((step) => (
                  <option key={step} value={String(step)}>{String(step)}</option>
                ))}
              </Select>
              <span className="hda-field__hint">{t('admin.houseCamera.sharpnessHint')}</span>
            </label>
          )}
          <label className="hda-field">
            <span className="hda-field__label">{t('admin.houseCamera.mains')}</span>
            <Select value={mains} onChange={(event) => setMains(event.target.value)}>
              <option value="">{t('admin.houseCamera.mainsAuto')}</option>
              <option value="50">50 Hz</option>
              <option value="60">60 Hz</option>
            </Select>
            <span className="hda-field__hint">{t('admin.houseCamera.mainsHint')}</span>
          </label>
        </div>
      )}
      <div className="hda-row flex-wrap items-center gap-sm">
        <Button
          size="tiny"
          variant="primary"
          disabled={!urlOk || !sizeOk || !fpsOk || !rateOk || (enabled && !hasUrl)}
          title={!urlOk ? 'rtsp://host:8554/name' : enabled && !hasUrl ? t('admin.console.camera.urlFirst') : undefined}
          onClick={() =>
            save(
              {
                mode,
                // A wall has no battery and no motion sensor setting.
                ...(wall ? {
                  upside_down: turned,
                  sharpness: sharpness === '' ? null : Number(sharpness),
                  mains_hz: mains === '' ? null : (Number(mains) as 50 | 60),
                } : { motion_sensor: motion, only_when_plugged: plugged }),
                resolution,
                fps: Number(fps),
                bitrate_kbps: Number(bitrate),
                ...(url ? { url } : {}),
              },
              (now) => {
                const set = cameraMode(now);
                if (set === 'away') return t('admin.console.camera.savedAway', { url: now.url ?? '' });
                return set === 'always' ? t('admin.console.camera.savedAlways', { url: now.url ?? '' }) : t('admin.console.camera.savedOff');
              },
            )}
        >
          {t('admin.console.camera.save')}
        </Button>
        {saved.has_url && (
          <Button
            size="tiny"
            onClick={() => {
              setMode('off');
              save({ mode: 'off', url: null }, () => t('admin.console.camera.cleared'));
            }}
          >
            {t('admin.console.camera.clear')}
          </Button>
        )}
        <Status status={status} />
      </div>
      {wall && wallCameraWords(saved.status) && (
        <p className="hda-field__hint m-0" role="status" aria-label={t('admin.houseCamera.statusLabel')}>
          {wallCameraWords(saved.status)}
          {saved.status?.controls ? ` ${t('admin.houseCamera.applied', { controls: saved.status.controls })}` : ''}
        </p>
      )}
    </section>
  );
}

/** The PIN behind the app's hidden exit (five taps in a corner). Write-only. */
export function ExitPinEditor({ panel }: { panel: PanelInfo }) {
  const [pin, setPin] = useState('');
  const [has, setHas] = useState(Boolean(panel.has_exit_pin));
  const { status, run } = useAction();
  return (
    <div className="hda-row flex-wrap items-end gap-sm" aria-label={t('admin.console.pin.title')}>
      <label className="hda-field">
        <span className="hda-field__label">{t('admin.console.pin.title')}</span>
        <Input
          mono
          size="sm"
          type="password"
          inputMode="numeric"
          autoComplete="off"
          value={pin}
          placeholder={t(has ? 'admin.console.pin.set' : 'admin.console.pin.digits')}
          onChange={(event) => setPin(event.target.value.replace(/\D/g, ''))}
        />
        <span className="hda-field__hint">{t('admin.console.pin.hint')}</span>
      </label>
      <Button
        size="tiny"
        disabled={pin.length < 4 || pin.length > 12}
        onClick={() =>
          run(t('admin.console.saving'), async () => {
            setHas((await api.tabletExitPin(panel.id, pin)).has_exit_pin);
            setPin('');
            return t('admin.console.pin.saved');
          })}
      >
        {t('admin.console.pin.save')}
      </Button>
      {has && (
        <Button
          size="tiny"
          onClick={() =>
            run(t('admin.console.pin.clearing'), async () => {
              setHas((await api.tabletExitPin(panel.id, null)).has_exit_pin);
              return t('admin.console.pin.cleared');
            })}
        >
          {t('admin.console.pin.clear')}
        </Button>
      )}
      <Status status={status} />
    </div>
  );
}

export function PanelConsole({ panel, onClose, hideAudio = false }: {
  panel: PanelInfo;
  onClose: () => void;
  /** The speaker, sound levels, intercom and chime live on the screen's Audio page. */
  hideAudio?: boolean;
}) {
  const fully = (panel.kind ?? 'agent') === 'fully';
  // The Homeframe tablet app: an agent with no Pi under it.
  const tablet = panel.platform === 'android';
  // The iPhone and iPad app (in development): the app's battery and exit PIN, and
  // nothing of a Pi's (its USB port) or of an Android tablet's over ADB.
  const ipad = panel.platform === 'ios';
  // A Pi or PC screen as a house camera: offered only where its agent reports a camera; one
  // already set up stays in view (the camera unplugged), so it can be turned off.
  const wallCamera = !tablet && !ipad && !fully && (Boolean(panel.has_camera)
    || Boolean(panel.camera_stream?.has_url) || (panel.camera_stream?.mode ?? 'off') !== 'off');
  // Hand gestures on a wall (#241): where its agent reports a camera; turned on, they stay in view.
  const wallGestures = !tablet && !ipad && !fully && (Boolean(panel.has_camera)
    || Boolean(panel.tablet_gestures?.enabled));
  // The computer behind the screen, by name: a mini PC runs the Pi's agent.
  const computer = panel.platform === 'pc' ? 'PC' : 'Pi';
  /** The tablet app's guide, inline: a reinstall, or Fully switching to the app. */
  const [guide, setGuide] = useState(false);
  const [shot, setShot] = useState<{ url: string; takenAt: string } | null>(null);
  const [events, setEvents] = useState<PanelEvent[] | null>(null);
  const [capturing, setCapturing] = useState(false);
  const { status, run } = useAction();
  // Restart screen needs the USB port the screen is powered from.
  const [usbPort, setUsbPort] = useState(panel.screen_usb_port ?? '');
  const [askPort, setAskPort] = useState(false);
  const [restartOnWake, setRestartOnWake] = useState(Boolean(panel.screen_restart_on_wake));
  const [portDraft, setPortDraft] = useState('');
  const image = useRef<HTMLImageElement>(null);

  const [eventsError, setEventsError] = useState<string | null>(null);
  const loadEvents = useCallback(() => {
    api.panelEvents(panel.id)
      .then(({ events: list }) => { setEvents(list); setEventsError(null); })
      .catch((cause: Error) => { setEvents((current) => current ?? []); setEventsError(cause.message); });
  }, [panel.id]);

  const capture = useCallback(async () => {
    setCapturing(true);
    try {
      const before = shot?.takenAt ?? '';
      const { ready } = await api.requestScreenshot(panel.id);
      const deadline = Date.now() + (ready ? 0 : WAIT_MS);
      for (;;) {
        const next = await api.fetchScreenshot(panel.id);
        if (next && next.takenAt !== before) {
          setShot((old) => {
            if (old) URL.revokeObjectURL(old.url);
            return next;
          });
          return;
        }
        if (next) URL.revokeObjectURL(next.url);
        if (Date.now() >= deadline) throw new Error(t('admin.console.shot.late'));
        await new Promise((resolve) => { setTimeout(resolve, POLL_MS); });
      }
    } finally {
      setCapturing(false);
    }
  }, [panel.id, shot?.takenAt]);

  useEffect(() => {
    loadEvents();
    run(t('admin.console.shot.asking'), async () => {
      await capture();
      return t('admin.console.shot.upToDate');
    });
    // First open only: later refreshes are the person's.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => () => {
    if (shot) URL.revokeObjectURL(shot.url);
  }, [shot]);

  /** A click on the picture is a touch at the same place on the page. */
  const tap = (event: React.MouseEvent<HTMLImageElement>) => {
    if (fully || !image.current) return;
    const box = image.current.getBoundingClientRect();
    const report = panel.browser_report?.viewport;
    const dpr = report?.dpr || 1;
    const pageWidth = report?.w || image.current.naturalWidth / dpr;
    const pageHeight = report?.h || image.current.naturalHeight / dpr;
    const x = ((event.clientX - box.left) / box.width) * pageWidth;
    const y = ((event.clientY - box.top) / box.height) * pageHeight;
    run(t('admin.console.tap.tapping'), async () => {
      await api.remoteTap(panel.id, x, y);
      await new Promise((resolve) => { setTimeout(resolve, 700); });
      await capture();
      loadEvents();
      return t('admin.console.tap.done');
    });
  };

  const report = panel.browser_report;
  return (
    // The wall's screen beside its history; under it on a narrow screen.
    <div className="hda-surface grid gap-md">
      {/* Diagnostics: what the device reports about itself, rung by rung. The
          verdict is on the row; this is its evidence. */}
      <div>
        <strong className="block text-sm">{t('admin.console.readings')}</strong>
        <RungStrip rungs={rungsFor(panel)} />
      </div>
      <div className="flex flex-wrap items-center gap-sm">
        <strong dir="auto">{panel.name}</strong>
        {panel.health?.safe_mode && (
          <span className="hda-chip hda-chip--warn" title={t('admin.console.safe.hint')}>
            {t('admin.console.safe.chip')}
          </span>
        )}
        {panel.health?.compositor_fallback && (
          <span className="hda-chip hda-chip--warn" title={t('admin.health.compositor.fallback.hint')}>
            {t('admin.health.compositor.fallback')}
          </span>
        )}
        <span className="flex-1" />
        {panel.health?.safe_mode && (
          <Button
            size="tiny"
            onClick={async () => {
              if (!(await confirmDialog({
                title: t('admin.console.safe.confirm', { name: isolate(panel.name) }),
                body: t('admin.console.safe.body'),
                action: t('admin.console.safe.leave'),
                tone: 'default',
              }))) return;
              run(t('admin.console.safe.telling'), async () => {
                const result = await api.leaveSafeMode(panel.id);
                return t(result.agent_connected ? 'admin.console.safe.told' : 'admin.console.safe.queued');
              });
            }}
          >
            {t('admin.console.safe.leave')}
          </Button>
        )}
        {fully && (
          <Button size="tiny" aria-expanded={guide} onClick={() => setGuide((open) => !open)}>
            {t('admin.console.app.switchTo')}
          </Button>
        )}
        {tablet && (
          <>
            <Button
              size="tiny"
              onClick={() =>
                run(t('admin.console.app.installing'), async () => {
                  const result = await api.tabletInstall(panel.id);
                  return t('admin.console.app.installed', { apk: result.apk });
                })}
            >
              {t('admin.console.app.update')}
            </Button>
            <Button
              size="tiny"
              title={t('admin.console.app.idleHint')}
              onClick={() =>
                run(t('admin.console.app.queueing'), async () => {
                  await api.tabletUpdateWhenIdle([panel.id]);
                  return t('admin.console.app.queued');
                })}
            >
              {t('admin.console.app.idle')}
            </Button>
            <Button size="tiny" aria-expanded={guide} onClick={() => setGuide((open) => !open)}>{t('admin.console.app.reinstall')}</Button>
            {panel.fully_host && (
              <Button
                size="tiny"
                onClick={async () => {
                  if (!(await confirmDialog({
                    title: t('admin.console.fully.confirm', { name: isolate(panel.name) }),
                    body: t('admin.console.fully.body'),
                    action: t('admin.console.fully.action'),
                  }))) return;
                  run(t('admin.console.fully.switching'), async () => (await api.tabletSwitchBack(panel.id)).note);
                }}
              >
                {t('admin.console.fully.button')}
              </Button>
            )}
          </>
        )}
        {panel.kind !== 'fully' && !tablet && !ipad && !usbPort && (
          <Button
            size="tiny"
            title={t('admin.console.restart.setupHint', { computer })}
            onClick={() => setAskPort(true)}
          >
            {t('admin.console.restart.setup')}
          </Button>
        )}
        {panel.kind !== 'fully' && !tablet && !ipad && usbPort && (
          <Button
            size="tiny"
            title={t('admin.console.restart.hint', { computer })}
            onClick={() =>
              run(t('admin.console.restart.restarting'), async () => {
                const result = await api.restartScreen(panel.id);
                return result.delivered
                  ? t('admin.console.restart.asked', { computer })
                  : t('admin.console.restart.notTaken');
              })}
          >
            {t('admin.console.restart.button')}
          </Button>
        )}
        {panel.kind !== 'fully' && !tablet && !ipad && usbPort && (
          <label
            className="hda-row gap-xs items-center text-sm"
            title={t('admin.console.restart.wakeHint')}
          >
            <input
              type="checkbox"
              checked={restartOnWake}
              onChange={(event) => {
                const on = event.target.checked;
                run(t(on ? 'admin.console.restart.turningOn' : 'admin.console.restart.turningOff'), async () => {
                  await api.updatePanel(panel.id, { screen_restart_on_wake: on });
                  setRestartOnWake(on);
                  return t(on ? 'admin.console.restart.wakeOn' : 'admin.console.restart.wakeOff');
                });
              }}
            />
            {t('admin.console.restart.wake')}
          </label>
        )}
        <Button size="tiny" disabled={capturing} onClick={() => run(t('admin.console.shot.refreshing'), async () => { await capture(); return t('admin.console.shot.upToDate'); })}>
          {t(capturing ? 'admin.console.shot.capturing' : 'admin.console.shot.refresh')}
        </Button>
        <Button size="tiny" onClick={loadEvents}>{t('admin.console.history.refresh')}</Button>
        <Button size="tiny" onClick={onClose}>{t('admin.console.close')}</Button>
      </div>

      {(tablet || ipad) && <TabletFacts panel={panel} />}
      {tablet && <BatteryCareEditor panel={panel} />}
      {(tablet || ipad) && <ExitPinEditor panel={panel} />}
      {tablet && <CameraStreamEditor panel={panel} />}
      {wallCamera && <CameraStreamEditor panel={panel} wall />}
      {tablet && <DisplayCareEditor panel={panel} />}
      {tablet && <VoiceSatelliteEditor panel={panel} />}
      {ipad && panel.use !== 'personal' && <VoiceSatelliteEditor panel={panel} ios />}
      {tablet && <BluetoothProxyEditor panel={panel} />}
      {tablet && <GesturesEditor panel={panel} />}
      {wallGestures && <GesturesEditor panel={panel} wall />}
      {!hideAudio && tablet && <SpeakerEditor panel={panel} />}
      {!hideAudio && ipad && panel.use !== 'personal' && <SpeakerEditor panel={panel} ios />}
      {!hideAudio && tablet && <SoundLevelsEditor panel={panel} />}
      {!hideAudio && tablet && <IntercomEditor panel={panel} />}
      {!hideAudio && ipad && panel.use !== 'personal' && <DeviceCameraEditor panel={panel} />}
      {!hideAudio && panel.use !== 'personal' && <MessageChimeEditor panel={panel} />}
      {guide && (fully || tablet) && <TabletSetup panel={panel} onClose={() => setGuide(false)} />}
      <WhoIsLooking panel={panel} />

      {askPort && (
        <div className="hda-row gap-sm flex-wrap items-end">
          <label className="hda-field">
            <span className="hda-field__label">{t('admin.console.usb.label')}</span>
            <Input mono size="sm" value={portDraft} placeholder="1-1.2" onChange={(event) => setPortDraft(event.target.value.trim())} />
            <span className="hda-field__hint">
              {inline('admin.console.usb.hint', { command: <code>sudo uhubctl</code> }, { computer })}
            </span>
          </label>
          <Button
            size="tiny"
            variant="primary"
            disabled={!/^[0-9]+-[0-9]+(\.[0-9]+)+$/.test(portDraft)}
            onClick={() =>
              run(t('admin.console.saving'), async () => {
                await api.updatePanel(panel.id, { screen_usb_port: portDraft });
                setUsbPort(portDraft);
                setAskPort(false);
                return t('admin.console.usb.saved');
              })}
          >
            {t('admin.console.usb.save')}
          </Button>
          <Button size="tiny" onClick={() => setAskPort(false)}>{t('admin.console.usb.cancel')}</Button>
        </div>
      )}

      <div className="grid grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-md max-[900px]:grid-cols-1">
        <figure className="m-0 grid gap-xs [&_figcaption]:text-xs [&_figcaption]:text-ink-2">
          {shot ? (
            <img
              ref={image}
              src={shot.url}
              alt={t('admin.console.shot.alt', { name: panel.name })}
              className={`h-auto w-full rounded-lg border border-rule ${fully ? '' : 'cursor-crosshair'}`}
              onClick={tap}
            />
          ) : (
            <div className="hda-empty" data-nothing-to-do="">{t(capturing ? 'admin.console.shot.waiting' : 'admin.console.shot.none')}</div>
          )}
          <figcaption>
            {shot ? t('admin.console.shot.taken', { when: when(shot.takenAt) }) : ''}
            {!fully && shot ? ` · ${t('admin.console.shot.tapHint')}` : ''}
            {report ? ` · ${t('admin.console.report.showing', { face: report.face ?? t('admin.console.report.board') })}`
              + `${report.page_id ? `, ${t('admin.console.report.page', { page: report.page_id })}` : ''}`
              + `${report.active ? `, ${t('admin.console.report.active')}` : ''}`
              + `${report.viewport?.w ? `, ${report.viewport.w}×${report.viewport.h} @${report.viewport.dpr}x` : ''}`
              + `${report.render_errors ? `, ${t('admin.console.report.errors', { count: report.render_errors })}` : ''}` : ''}
          </figcaption>
        </figure>

        <section tabIndex={0} className="max-h-105 overflow-auto [&_ol]:m-0 [&_ol]:grid [&_ol]:list-none [&_ol]:gap-1 [&_ol]:p-0 [&_ol]:text-xs [&_time]:me-1.5 [&_time]:text-ink-2 [&_time]:tabular-nums" aria-label={t('admin.console.history.title')}>
          <h4 className="mt-0 mb-xs">{t('admin.console.history.title')}</h4>
          {eventsError ? (
            <p className="hda-empty text-alert" data-nothing-to-do="">{t('admin.screen.historyFailed', { error: eventsError })}</p>
          ) : events === null ? (
            <p className="hda-empty" data-nothing-to-do="">{t('admin.console.history.loading')}</p>
          ) : events.length === 0 ? (
            <p className="hda-empty" data-nothing-to-do="">{t('admin.console.history.none')}</p>
          ) : (
            <ol>
              {events.map((event, index) => (
                <li key={`${event.at}-${index}`}>
                  <time dateTime={event.at}>{when(event.at)}</time> {describe(event)}
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>
      <Status status={status} />
    </div>
  );
}
