/**
 * One TV's editor: how its home screen looks, what is on it, what its buttons
 * do, its photos and which screensaver it uses — and installing and managing Homeframe on it.
 *
 * Edits are a draft until Save. Save sends only the top-level keys that
 * changed (the server merges shallowly, so a nested object goes whole), and
 * the server pushes the result straight to the TV if it is connected — the
 * line beside the button says which happened. A save with nothing changed
 * still pushes, which is the hub's way of nudging a TV that missed one.
 *
 * The pickers are fed from Home Assistant's live state list (one fetch, then
 * filtered by domain here), not from Homeframe's entity registry, because the TV
 * reads HA directly and only cares about what HA has right now.
 *
 * "Install and manage" is ADB against the TV itself. Discovery is read-only
 * and backs the TV's own settings up first; rollback restores exactly that
 * backup; the two steps that change what the TV boots into ask first.
 */

import { useEffect, useId, useMemo, useState } from 'react';

import { api, ApiError } from '../api';
import { ArrowLeft } from 'lucide-react';
import { allowanceApi } from '../api/allowance';
import { passDraft, useUnsavedGuard } from '../hooks/useUnsavedGuard';
import { screenOf, screenWord, statusLine, useHouseStatus } from '../lib/houseStatus';
import { ROW_ORDERS, rowOrderName, rowOrderOf, tvHub, type AdbAction, type HaEntityLite, type TvAlbum, type TvConfig, type TvEntities, type TvGameMode, type TvInfo, type TvLeaveBy, type NotifyTarget, type OtherInputTry, type TvOtherInput, type TvRoomControls, type TvState, type TvVehicle } from '../tvhub';
import { playingApi, type PlayingRow, type TvPlaying } from '../api/playing';
import { isOn, useFeatures } from './features/useFeatures';
import { confirmDialog } from './ui/confirm';
import { EntityPicker } from './EntityPicker';
import { Button, Check, Chip, ChipAction, Empty, Field, Input, Note, Select, Status, StatusWord, Textarea } from './ui/ad';
import { Section } from './Shell';
import { useAction } from './action';
import { ScreensaverPicker } from './Screensavers';
import { clockFaces } from './screen/clockFaces';
import { TvPhotoOffset } from './screen/PhotosFrom';
import { THEMES, themeLabel, TvPreview } from './TvPreview';
import { TvSetup, parseTvAddress } from './TvSetup';
import { isolate } from '../../src/core/format.js';
import { t } from '../../src/core/i18n.js';
import { TvTheme } from './themes/TvTheme';
import { ScreenLanguage, useHouseLanguage } from './ScreenLanguage';

// --- the vocabulary ------------------------------------------------------------

/**
 * The page's tabs (#356), the wall screen's design: each one's words are
 * admin.tv.tab.<id> ('' is admin.tv.tab.look), its address
 * `#/screens/tv/<id>/<tab>`. Look keeps the background and screensaver; the
 * home screen its apps, lines and extras; Buttons the remote's and its
 * pop-ups; Morning and night those two screens; Device installing and managing Homeframe on the TV.
 */
export const TV_TABS = ['', 'home', 'buttons', 'times', 'device'] as const;
export type TvTab = (typeof TV_TABS)[number];
const tvTab = (value: string | undefined): TvTab => ((TV_TABS as readonly string[]).includes(value ?? '') ? ((value ?? '') as TvTab) : '');

/** The layouts, by id; their names and hints are admin.tv.layout.<id>.name and .hint. */
const LAYOUTS = ['frame', 'panel', 'minimal'];
/** A choice card (a layout, a theme): the chosen one ringed in the accent. */
const OPTION = 'flex cursor-pointer rounded-(--radius-chip) border border-rule bg-paper-2 px-sm py-xs text-start text-ink [font:inherit] focus-visible:[box-shadow:var(--ring-offset)] focus-visible:outline-none aria-pressed:border-accent aria-pressed:shadow-[inset_0_0_0_1px_var(--color-accent)]';

/** The info card's lines, by id; each one's label is admin.tv.info.<id> (said when drawn, in the admin's language). */
const INFO = ['people', 'doors', 'dogs', 'packages', 'laundry', 'timers', 'now_playing', 'alerts', 'leave_by', 'sun', 'alarms', 'tomorrow', 'trash', 'energy', 'air'];
/**
 * One-press buttons the server runs from this TV's own entities (backend tv/actions.py): id
 * (its label is admin.tv.quick.<id>), default icon. "Your script's action" passes any name to the house's own one-press
 * script (Setup → Connections → Your own Home Assistant scripts), which then runs every button.
 */
const QUICK_ACTIONS: [string, string][] = [
  ['scene', 'bulb'], ['script', 'bulb'], ['lights_toggle', 'bulb'], ['timer_10', 'timer'],
  ['dogs_fed', 'paw'], ['music_resume', 'music'], ['music_pause_all', 'music'], ['bedtime', 'moon'],
  ['bedroom_lights_off_30', 'timer'], ['lock_up', 'lock'], ['garage_close', 'garage'], ['laundry_ack', 'bulb'],
  ['tv_off', 'moon'], ['custom', 'bulb'],
];
const PICKED = new Set(['scene', 'script']);
/** What the editor's select shows for a stored action. */
function quickKind(action: string): string {
  if (action.startsWith('scene:')) return 'scene';
  if (action.startsWith('script:')) return 'script';
  return QUICK_ACTIONS.some(([value]) => value === action && value !== 'custom' && !PICKED.has(value)) ? action : 'custom';
}
const QUICK_ICONS = ['bulb', 'timer', 'paw', 'music', 'moon', 'lock', 'garage', 'film', 'game'];
/** An app's icon on the home screen, by id; each one's name is admin.tv.iconStyle.<id>. */
const ICON_STYLES = ['glyph', 'banner', 'custom'];
/** What a color key does, by id ('' does nothing); each one's name is admin.tv.key.<id>, '' admin.tv.key.none. */
const KEY_ACTIONS = ['', 'show_cameras', 'next_wallpaper', 'start_screensaver', 'go_home'];
const COLOR_KEYS = ['red', 'green', 'yellow', 'blue'];
/** The Extras' ticks, by id; each one's label is admin.tv.extras.<id>. */
const EXTRAS = ['new_in_plex', 'library_rows', 'coming_soon', 'resume', 'bedtime', 'guest', 'notes', 'sounds'];
/** Ids and their words, for <Checks>. */
const said = (ids: string[], group: string): [string, string][] => ids.map((id) => [id, t(`admin.tv.${group}.${id}`)]);

const domainOf = (entityId: string) => entityId.split('.')[0] ?? '';
/** A comma-separated field, forgiving about spaces. */
// A note per line; blank lines are kept while typing (the server drops them on save).
const asLines = (value: string) => (value === '' ? [] : value.split('\n'));
const asList = (value: string) => value.split(',').map((part) => part.trim()).filter(Boolean);
/** Swap two places in a list, for the ↑/↓ buttons. */
function swap<T>(list: T[], a: number, b: number): T[] {
  const next = [...list];
  const first = next[a];
  const second = next[b];
  if (first === undefined || second === undefined) return list;
  next[a] = second;
  next[b] = first;
  return next;
}

/** The top-level keys whose values differ — the shallow patch the server merges. */
export function configPatch(before: TvConfig, after: TvConfig): Partial<TvConfig> {
  const patch: Partial<TvConfig> = {};
  for (const key of new Set([...Object.keys(before), ...Object.keys(after)])) {
    // Missing and null are the same (a TV's row order: the house's, #315); null clears a key.
    if (JSON.stringify(before[key] ?? null) !== JSON.stringify(after[key] ?? null)) patch[key] = after[key] ?? null;
  }
  return patch;
}

// --- small controls --------------------------------------------------------------

/** A set of ticks over a list of ids. */
function Checks({ options, value, onChange }: { options: [string, string][]; value: string[]; onChange: (next: string[]) => void }) {
  return (
    <div className="flex flex-wrap gap-x-md gap-y-2xs">
      {options.map(([id, label]) => (
        <Check
          key={id}
          label={label}
          checked={value.includes(id)}
          onChange={(event) => onChange(event.target.checked ? [...value, id] : value.filter((entry) => entry !== id))}
        />
      ))}
    </div>
  );
}

/**
 * Which cameras the TV shows: all of the house's (Frigate's, else Home Assistant's),
 * so one added appears by itself, or only the ones ticked. Its favorites (long-press a tile on the TV) lead its
 * grid, in the order they were favourited; here they can be reordered or cleared.
 */
export function CameraChoice({
  cameras,
  fromHa = false,
  mode,
  chosen,
  favorites,
  onChange,
}: {
  /** The house's cameras, in order, by the household's names. */
  cameras: [string, string][];
  /** Home Assistant's cameras (a house without Frigate), not Frigate's. */
  fromHa?: boolean;
  mode: 'all' | 'chosen';
  chosen: string[];
  favorites: string[];
  onChange: (patch: Partial<Pick<TvConfig, 'cameras_mode' | 'cameras' | 'camera_favorites'>>) => void;
}) {
  const name = useId();
  const labels = new Map(cameras);
  const label = (camera: string) => labels.get(camera) ?? (fromHa
    ? t('admin.tv.cameras.notInHa', { camera: tidyCamera(camera) })
    : t('admin.tv.cameras.notInFrigate', { camera }));
  // A camera the house no longer has stays listed while it is ticked, so it can be unticked.
  const options: [string, string][] = [
    ...cameras,
    ...chosen.filter((camera) => !labels.has(camera)).map((camera): [string, string] => [camera, label(camera)]),
  ];
  const choices: ['all' | 'chosen', string, string][] = [
    ['all', t('admin.tv.cameras.all'), t('admin.tv.cameras.allHint')],
    ['chosen', t('admin.tv.cameras.only'), t('admin.tv.cameras.onlyHint')],
  ];
  return (
    <>
      <Field as="div" label={t('admin.tv.cameras.label')}>
        <ul className={CAMERA_CHOICES} role="radiogroup" aria-label={t('admin.tv.cameras.label')}>
          {choices.map(([value, title, hint]) => (
            <li key={value}>
              <label className={CAMERA_CHOICE}>
                <input
                  type="radio"
                  name={name}
                  checked={mode === value}
                  onChange={() => onChange(
                    // "Only these" starts from every camera ticked, to untick the unwanted.
                    value === 'chosen' && chosen.length === 0
                      ? { cameras_mode: value, cameras: cameras.map(([id]) => id) }
                      : { cameras_mode: value },
                  )}
                />
                <span><b>{title}</b><span className="font-normal text-ink-2"> — {hint}</span></span>
              </label>
            </li>
          ))}
        </ul>
        {mode === 'chosen' && (
          <Checks options={options} value={chosen} onChange={(next) => onChange({ cameras: next })} />
        )}
      </Field>
      <Field as="div" label={t('admin.tv.cameras.favorites')} hint={t('admin.tv.cameras.favoritesHint')}>
        {favorites.length === 0 ? (
          <span className="text-xs text-ink-2">{t('admin.tv.cameras.noneYet')}</span>
        ) : (
          <div className="hda-stack hda-stack--tight">
            <div className="hda-chips">
              {favorites.map((camera, index) => (
                <Chip tone="plain" className="gap-1 pe-1" key={camera}>
                  <bdi>{label(camera)}</bdi>
                  {index > 0 && (
                    <ChipAction label={t('admin.tv.moveEarlier', { name: label(camera) })} onClick={() => onChange({ camera_favorites: swap(favorites, index - 1, index) })}>‹</ChipAction>
                  )}
                  <ChipAction label={t('admin.tv.cameras.unfavorite', { camera: label(camera) })} onClick={() => onChange({ camera_favorites: favorites.filter((entry) => entry !== camera) })}>×</ChipAction>
                </Chip>
              ))}
            </div>
            <div><Button size="sm" variant="quiet" onClick={() => onChange({ camera_favorites: [] })}>{t('admin.tv.cameras.clear')}</Button></div>
          </div>
        )}
      </Field>
    </>
  );
}

/** A Home Assistant camera's id as words, for one it no longer names ("camera.back_yard" → "Back yard"). */
function tidyCamera(camera: string): string {
  const words = camera.replace(/^camera\./, '').replace(/_/g, ' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
}

const CAMERA_CHOICES = 'm-0 grid list-none gap-xs p-0 [&_b]:font-semibold';
const CAMERA_CHOICE = 'hda-check [&_input]:mt-0.5 [&_input]:mb-0 [&_input]:size-4 [&_input]:flex-none [&_input]:cursor-pointer [&_input]:accent-accent [&_input:focus-visible]:rounded-full [&_input:focus-visible]:[box-shadow:var(--ring-offset)] [&_input:focus-visible]:outline-none';

/**
 * An ordered list of entities: chips you can reorder and remove, and a search
 * under them. The order is the order on the TV.
 */
function EntityList({
  entities,
  value,
  onChange,
  placeholder,
  label,
}: {
  entities: HaEntityLite[];
  value: string[];
  onChange: (next: string[]) => void;
  placeholder?: string;
  label: string;
}) {
  const [query, setQuery] = useState('');
  const needle = query.toLowerCase();
  const matches = query.length < 2 ? [] : entities
    .filter((entity) => !value.includes(entity.entity_id) && `${entity.entity_id} ${entity.name}`.toLowerCase().includes(needle))
    .slice(0, 8);
  const names = useMemo(() => new Map(entities.map((entity) => [entity.entity_id, entity.name])), [entities]);
  return (
    <div className="hda-stack hda-stack--tight">
      {value.length > 0 && (
        <div className="hda-chips">
          {value.map((id, index) => (
            <Chip tone="plain" className="gap-1 pe-1" key={id}>
              <bdi>{names.get(id) ?? id}</bdi>
              {index > 0 && (
                <ChipAction label={t('admin.tv.moveEarlier', { name: names.get(id) ?? id })} onClick={() => onChange(swap(value, index - 1, index))}>‹</ChipAction>
              )}
              <ChipAction label={t('admin.tv.removeNamed', { name: names.get(id) ?? id })} onClick={() => onChange(value.filter((entry) => entry !== id))}>×</ChipAction>
            </Chip>
          ))}
        </div>
      )}
      <Input
        value={query}
        placeholder={placeholder ?? t('admin.tv.searchHa')}
        aria-label={label}
        onChange={(event) => setQuery(event.target.value)}
      />
      {matches.length > 0 && (
        <div className="grid overflow-hidden rounded-(--radius-chip) border border-rule bg-paper-2 [&>button]:flex [&>button]:cursor-pointer [&>button]:flex-wrap [&>button]:items-baseline [&>button]:gap-xs [&>button]:border-0 [&>button]:bg-transparent [&>button]:px-sm [&>button]:py-xs [&>button]:text-start [&>button]:text-ink [&>button]:[font:inherit] [&>button:focus-visible]:bg-paper-3 [&>button:focus-visible]:outline-none [&>button:hover]:bg-paper-3" role="listbox" aria-label={t('admin.tv.matches', { label })}>
          {matches.map((entity) => (
            <button
              type="button"
              role="option"
              aria-selected={false}
              key={entity.entity_id}
              onClick={() => {
                onChange([...value, entity.entity_id]);
                setQuery('');
              }}
            >
              <bdi>{entity.name}</bdi> <code className="hda-id">{entity.entity_id}</code>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** A comma-separated list typed as text: kept as typed, so "PlayStation 5" keeps its space. */
function ListInput({ value, onChange, ...rest }: { value: string[]; onChange: (next: string[]) => void; placeholder?: string; mono?: boolean; 'aria-label'?: string }) {
  const [text, setText] = useState(value.join(', '));
  useEffect(() => {
    // A value changed from outside (a reload, a save) shows as it now is.
    if (asList(text).join('\u0000') !== value.join('\u0000')) setText(value.join(', '));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);
  return (
    <Input
      {...rest}
      value={text}
      onChange={(event) => {
        setText(event.target.value);
        onChange(asList(event.target.value));
      }}
    />
  );
}

/** "lg_den" typed is the notify action `notify.lg_den`: a notify target is always in that domain. */
const asNotify = (typed: string) => {
  const id = typed.trim().replace(/\s+/g, '_');
  if (!id) return '';
  return id.startsWith('notify.') ? id : `notify.${id}`;
};

/**
 * Notify targets (#363): Home Assistant's notify entities and its notify actions (the legacy
 * services, an LG webOS TV's pop-up among them, which are not entities), picked from what it
 * has or typed, for one it doesn't list yet.
 */
function NotifyList({ targets, value, onChange, label }: { targets: NotifyTarget[]; value: string[]; onChange: (next: string[]) => void; label: string }) {
  const [query, setQuery] = useState('');
  const needle = query.trim().toLowerCase();
  const matches = needle.length < 1 ? [] : targets
    .filter((target) => !value.includes(target.id) && `${target.id} ${target.name}`.toLowerCase().includes(needle))
    .slice(0, 8);
  const typed = asNotify(query);
  const offerTyped = typed !== '' && typed !== 'notify.' && !value.includes(typed) && !targets.some((target) => target.id === typed);
  const names = useMemo(() => new Map(targets.map((target) => [target.id, target.name])), [targets]);
  const add = (id: string) => {
    if (id && !value.includes(id)) onChange([...value, id]);
    setQuery('');
  };
  return (
    <div className="hda-stack hda-stack--tight">
      {value.length > 0 && (
        <div className="hda-chips">
          {value.map((id) => (
            <Chip tone="plain" className="gap-1 pe-1" key={id}>
              <bdi>{names.get(id) ?? id}</bdi>
              <ChipAction label={t('admin.tv.removeNamed', { name: names.get(id) ?? id })} onClick={() => onChange(value.filter((entry) => entry !== id))}>×</ChipAction>
            </Chip>
          ))}
        </div>
      )}
      <Input
        mono
        value={query}
        placeholder={t('admin.tv.otherInput.notifyPlaceholder')}
        aria-label={label}
        onChange={(event) => setQuery(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== 'Enter') return;
          event.preventDefault();
          const exact = targets.find((target) => target.id === typed || target.name.toLowerCase() === needle);
          if (exact) add(exact.id);
          else if (offerTyped) add(typed);
        }}
      />
      {(matches.length > 0 || offerTyped) && (
        <div className="grid overflow-hidden rounded-(--radius-chip) border border-rule bg-paper-2 [&>button]:flex [&>button]:cursor-pointer [&>button]:flex-wrap [&>button]:items-baseline [&>button]:gap-xs [&>button]:border-0 [&>button]:bg-transparent [&>button]:px-sm [&>button]:py-xs [&>button]:text-start [&>button]:text-ink [&>button]:[font:inherit] [&>button:focus-visible]:bg-paper-3 [&>button:focus-visible]:outline-none [&>button:hover]:bg-paper-3" role="listbox" aria-label={t('admin.tv.matches', { label })}>
          {matches.map((target) => (
            <button type="button" role="option" aria-selected={false} key={target.id} onClick={() => add(target.id)}>
              <bdi>{target.name}</bdi> <code className="hda-id">{target.id}</code>
              <span className="text-ink-2">{t(target.kind === 'action' ? 'admin.tv.otherInput.notifyAction' : 'admin.tv.otherInput.notifyEntity')}</span>
            </button>
          ))}
          {offerTyped ? (
            <button type="button" role="option" aria-selected={false} onClick={() => add(typed)}>
              {t('admin.tv.otherInput.notifyTyped', { id: typed })}
            </button>
          ) : null}
        </div>
      )}
    </div>
  );
}

type StatusValue = { tone: 'busy' | 'ok' | 'error'; message: string };

/** A Try it's outcome in words: how many targets took it, and which didn't. */
function triedWords(tried: OtherInputTry): StatusValue {
  const reached = tried.results.filter((result) => result.ok).length;
  const failed = tried.results.filter((result) => !result.ok).map((result) => result.target);
  const said = t('admin.tv.otherInput.tried', { reached, total: tried.results.length });
  return failed.length
    ? { tone: 'error', message: `${said} ${t('admin.tv.otherInput.triedFailed', { targets: failed.join(', ') })}` }
    : { tone: 'ok', message: said };
}

const OTHER_INPUT_OFF: TvOtherInput = {
  enabled: false, entity: '', attribute: '', values: [], match: 'other',
  notify: [], speaker: '', tts: '', flash: [], phones: [], non_urgent: 'hold',
};

/**
 * Alerts while another input is on (#340): a console, a cable box. How this TV knows
 * Homeframe isn't the picture, and where its alerts go then (tv/other_input.py).
 */
export function OtherInputSection({ tvId, value, entities, onChange }: { tvId: string; value: TvOtherInput | null | undefined; entities: HaEntityLite[]; onChange: (next: TvOtherInput) => void }) {
  const current: TvOtherInput = { ...OTHER_INPUT_OFF, ...(value ?? {}) };
  const [notifyTargets, setNotifyTargets] = useState<NotifyTarget[]>([]);
  const [trying, setTrying] = useState(false);
  const [tried, setTried] = useState<StatusValue | null>(null);
  useEffect(() => {
    if (!current.enabled) return undefined;
    let live = true;
    // Without Home Assistant the list is empty: a target can still be typed.
    tvHub.haNotifyTargets().then((found) => live && setNotifyTargets(found)).catch(() => live && setNotifyTargets([]));
    return () => { live = false; };
  }, [current.enabled]);
  const ttsEngines = entities.filter((entity) => domainOf(entity.entity_id) === 'tts');
  const hasTargets = current.notify.length + current.flash.length + current.phones.length > 0 || current.speaker !== '';
  const tryIt = async () => {
    setTrying(true);
    setTried(null);
    try {
      setTried(triedWords(await tvHub.tryOtherInput(tvId, current)));
    } catch (cause) {
      const message = cause instanceof ApiError && cause.status === 429 ? t('admin.tv.otherInput.tryWait') : cause instanceof ApiError ? cause.message : String(cause);
      setTried({ tone: 'error', message });
    } finally {
      setTrying(false);
    }
  };
  const set = <K extends keyof TvOtherInput>(key: K, next: TvOtherInput[K]) => onChange({ ...current, [key]: next });
  const ofDomain = (...domains: string[]) => entities.filter((entity) => domains.includes(domainOf(entity.entity_id)));
  const sources = ofDomain('media_player', 'select', 'input_select', 'sensor');
  const picked = entities.find((entity) => entity.entity_id === current.entity);
  return (
    <Section title={t('admin.tv.otherInput.title')} hint={t('admin.tv.otherInput.hint')}>
      <Check label={t('admin.tv.otherInput.enabled')} checked={current.enabled} onChange={(event) => set('enabled', event.target.checked)} />
      {current.enabled ? (
        <>
          <Field label={t('admin.tv.otherInput.entity')} hint={t('admin.tv.otherInput.entityHint')}>
            <Select value={current.entity} onChange={(event) => onChange({ ...current, entity: event.target.value, attribute: domainOf(event.target.value) === 'media_player' && !current.attribute ? 'source' : current.attribute })}>
              <option value="">{t('admin.tv.otherInput.entityNone')}</option>
              {current.entity && !picked ? <option value={current.entity}>{current.entity}</option> : null}
              {sources.map((entity) => <option key={entity.entity_id} value={entity.entity_id}>{entity.name}</option>)}
            </Select>
          </Field>
          {current.entity ? (
            <>
              <Field label={t('admin.tv.otherInput.attribute')} hint={t('admin.tv.otherInput.attributeHint')}>
                <Input mono className="max-w-60" value={current.attribute} placeholder="source" onChange={(event) => set('attribute', event.target.value.trim())} />
              </Field>
              <Field label={t('admin.tv.otherInput.match')}>
                <Select value={current.match} onChange={(event) => set('match', event.target.value as TvOtherInput['match'])}>
                  <option value="other">{t('admin.tv.otherInput.matchOther')}</option>
                  <option value="homeframe">{t('admin.tv.otherInput.matchHomeframe')}</option>
                </Select>
              </Field>
              <Field label={t('admin.tv.otherInput.values')} hint={t('admin.tv.otherInput.valuesHint')}>
                <ListInput value={current.values} placeholder={t('admin.tv.otherInput.valuesPlaceholder')} onChange={(next) => set('values', next)} />
              </Field>
            </>
          ) : (
            <Note>{t('admin.tv.otherInput.noEntity')}</Note>
          )}
          <Field as="div" label={t('admin.tv.otherInput.notify')} hint={t('admin.tv.otherInput.notifyHint')}>
            <NotifyList label={t('admin.tv.otherInput.notifyAdd')} targets={notifyTargets} value={current.notify} onChange={(next) => set('notify', next)} />
          </Field>
          <Field label={t('admin.tv.otherInput.speaker')} hint={t('admin.tv.otherInput.speakerHint')}>
            <Select value={current.speaker} onChange={(event) => set('speaker', event.target.value)}>
              <option value="">{t('admin.tv.none')}</option>
              {ofDomain('media_player', 'assist_satellite').map((entity) => <option key={entity.entity_id} value={entity.entity_id}>{entity.name}</option>)}
            </Select>
          </Field>
          {domainOf(current.speaker) === 'media_player' ? (
            <Field label={t('admin.tv.otherInput.tts')} hint={t('admin.tv.otherInput.ttsHint')}>
              <Select value={current.tts} onChange={(event) => set('tts', event.target.value)}>
                <option value="">{t('admin.tv.otherInput.ttsFirst')}</option>
                {current.tts && !ttsEngines.some((entity) => entity.entity_id === current.tts) ? <option value={current.tts}>{current.tts}</option> : null}
                {ttsEngines.map((entity) => <option key={entity.entity_id} value={entity.entity_id}>{entity.name}</option>)}
              </Select>
            </Field>
          ) : null}
          <Field as="div" label={t('admin.tv.otherInput.flash')} hint={t('admin.tv.otherInput.flashHint')}>
            <EntityList label={t('admin.tv.otherInput.flashAdd')} entities={ofDomain('light')} value={current.flash} onChange={(next) => set('flash', next)} />
          </Field>
          <Field as="div" label={t('admin.tv.otherInput.phones')} hint={t('admin.tv.otherInput.phonesHint')}>
            <EntityList label={t('admin.tv.otherInput.phonesAdd')} entities={ofDomain('person')} value={current.phones} onChange={(next) => set('phones', next)} />
          </Field>
          <Field label={t('admin.tv.otherInput.nonUrgent')} hint={t('admin.tv.otherInput.nonUrgentHint')}>
            <Select value={current.non_urgent} onChange={(event) => set('non_urgent', event.target.value as TvOtherInput['non_urgent'])}>
              <option value="hold">{t('admin.tv.otherInput.hold')}</option>
              <option value="phones">{t('admin.tv.otherInput.toPhones')}</option>
              <option value="popup">{t('admin.tv.otherInput.popup')}</option>
            </Select>
          </Field>
          <Field as="div" label={t('admin.tv.otherInput.try')} hint={t('admin.tv.otherInput.tryHint')}>
            <div className="flex flex-wrap items-center gap-sm">
              <Button size="sm" disabled={!hasTargets || trying} state={trying ? 'loading' : 'idle'} onClick={() => void tryIt()}>{t('admin.tv.otherInput.tryAction')}</Button>
              <Status status={tried} />
            </div>
          </Field>
        </>
      ) : null}
    </Section>
  );
}

const GAME_MODE_OFF: TvGameMode = {
  enabled: false, consoles: [], lights: [], brightness: 20, input: '', input_option: '', hold_alerts: true,
};

// --- room controls over any app (#398) ------------------------------------------------

/** Off, with the key a new TV's config has (backend tv/config.py BASE). */
export const ROOM_CONTROLS_OFF: TvRoomControls = { enabled: false, key: 'KEYCODE_BOOKMARK' };
/** Keys many TV remotes send that the apps underneath seldom need; each one's name is admin.tv.roomControls.keyName.<key>. */
export const ROOM_CONTROL_KEYS = ['KEYCODE_BOOKMARK', 'KEYCODE_PROG_RED', 'KEYCODE_PROG_GREEN', 'KEYCODE_PROG_YELLOW', 'KEYCODE_PROG_BLUE', 'KEYCODE_F1', 'KEYCODE_F2'] as const;

/**
 * What stands between this TV and its room controls, as it last said (its hello):
 * the words' key under admin.tv.roomControls, and whether it is a warning.
 * An Amazon Appstore install has no "Display over other apps" at all; a TV that
 * has not said (`overlay` missing) runs an app older than the feature.
 */
export function roomControlsStatus(state: TvState | undefined): { key: string; warn: boolean } {
  const s = state ?? {};
  if (s.distribution === 'amazon') return { key: 'amazon', warn: true };
  if (typeof s.overlay !== 'boolean' || typeof s.key_service !== 'boolean') return { key: 'unknown', warn: true };
  if (!s.overlay) return { key: 'overlay', warn: true };
  if (!s.key_service) return { key: 'keyService', warn: true };
  return { key: 'ready', warn: false };
}

export function RoomControlsSection({ value, state, sleepKeys, onChange }: { value: TvRoomControls | undefined; state: TvState | undefined; sleepKeys: string[]; onChange: (next: TvRoomControls) => void }) {
  const current: TvRoomControls = { ...ROOM_CONTROLS_OFF, ...(value ?? {}) };
  const listed = (ROOM_CONTROL_KEYS as readonly string[]).includes(current.key);
  const [own, setOwn] = useState(!listed);
  const status = roomControlsStatus(state);
  return (
    <Section title={t('admin.tv.roomControls.title')} hint={t('admin.tv.roomControls.hint')}>
      <Check label={t('admin.tv.roomControls.enabled')} checked={current.enabled} onChange={(event) => onChange({ ...current, enabled: event.target.checked })} />
      {current.enabled ? (
        <>
          <Field label={t('admin.tv.roomControls.key')} hint={t('admin.tv.roomControls.keyHint')}>
            <Select
              value={own ? '' : current.key}
              onChange={(event) => {
                const next = event.target.value;
                setOwn(next === '');
                if (next) onChange({ ...current, key: next });
              }}
            >
              {ROOM_CONTROL_KEYS.map((key) => <option key={key} value={key}>{t(`admin.tv.roomControls.keyName.${key}`)}</option>)}
              <option value="">{t('admin.tv.roomControls.keyOwn')}</option>
            </Select>
          </Field>
          {own ? (
            <Field label={t('admin.tv.roomControls.keyOwnLabel')} hint={t('admin.tv.roomControls.keyOwnHint')}>
              <Input mono className="max-w-80" value={current.key} placeholder="KEYCODE_F3" onChange={(event) => onChange({ ...current, key: event.target.value.trim().toUpperCase() })} />
            </Field>
          ) : null}
          {sleepKeys.includes(current.key) ? <Note tone="alert">{t('admin.tv.roomControls.sleepClash')}</Note> : null}
          <Note tone={status.warn ? 'alert' : 'ok'}>{t(`admin.tv.roomControls.status.${status.key}`)}</Note>
          <Note>{t('admin.tv.roomControls.what')}</Note>
        </>
      ) : null}
    </Section>
  );
}

/** "Robin is playing Astro Bot on the PS5" (#342), as the walls say it. */
export function playingWords(row: PlayingRow): string {
  const values = { console: isolate(row.name), game: isolate(row.game), person: isolate(row.person_name) };
  if (row.person_name && row.game) return t('admin.gameMode.playing.line', values);
  if (row.person_name) return t('admin.gameMode.playing.noGame', values);
  if (row.game) return t('admin.gameMode.playing.nobody', values);
  return t('admin.gameMode.playing.on', values);
}

/**
 * Playing now and game mode (#342, backend consoles/playing.py): what the consoles this
 * TV is for are playing, and the scene while one plays: lights dimmed, an HDMI switch
 * set, alerts that can wait held. Off by default; put back as it was when the game stops.
 */
export function GameModeSection({ tvId, value, entities, onChange }: { tvId: string; value: TvGameMode | null | undefined; entities: HaEntityLite[]; onChange: (next: TvGameMode) => void }) {
  const catalog = useFeatures();
  const on = isOn(catalog, 'game_mode');
  const current: TvGameMode = { ...GAME_MODE_OFF, ...(value ?? {}) };
  const [now, setNow] = useState<TvPlaying | null>(null);
  useEffect(() => {
    if (!on) return undefined;
    let live = true;
    playingApi.tv(tvId).then((got) => live && setNow(got)).catch(() => live && setNow(null));
    return () => { live = false; };
  }, [tvId, on]);
  const set = <K extends keyof TvGameMode>(key: K, next: TvGameMode[K]) => onChange({ ...current, [key]: next });
  const ofDomain = (...domains: string[]) => entities.filter((entity) => domains.includes(domainOf(entity.entity_id)));
  const consoles = now?.consoles ?? [];
  const pickedConsole = (id: string, picked: boolean) =>
    set('consoles', picked ? [...current.consoles, id] : current.consoles.filter((entry) => entry !== id));
  const inputs = ofDomain('select', 'input_select', 'media_player');
  const inputPicked = entities.find((entity) => entity.entity_id === current.input);
  const scene = now?.game_mode ?? null;
  return (
    <Section title={t('admin.gameMode.title')} hint={t('admin.gameMode.hint')}>
      {!on ? (
        <Note>{t('admin.gameMode.featureOff')}</Note>
      ) : (
        <>
          <Field as="div" label={t('admin.gameMode.playing.title')}>
            {now && now.playing.length > 0 ? (
              <ul className="hda-stack hda-stack--tight">
                {now.playing.map((row) => <li key={row.console}>{playingWords(row)}</li>)}
              </ul>
            ) : (
              <p className="hda-field__hint">{consoles.length ? t('admin.gameMode.playing.none') : t('admin.gameMode.noConsoles')}</p>
            )}
            {scene ? <Note>{t('admin.gameMode.sceneOn', { lights: scene.lights.length, held: scene.held })}</Note> : null}
          </Field>
          <Check label={t('admin.gameMode.enabled')} checked={current.enabled} onChange={(event) => set('enabled', event.target.checked)} />
          {current.enabled ? (
            <>
              <Field as="div" label={t('admin.gameMode.consoles')} hint={t('admin.gameMode.consolesHint')}>
                {consoles.length ? consoles.map((entry) => (
                  <Check key={entry.id} label={entry.name} checked={current.consoles.includes(entry.id)} onChange={(event) => pickedConsole(entry.id, event.target.checked)} />
                )) : <p className="hda-field__hint">{t('admin.gameMode.noConsoles')}</p>}
              </Field>
              <Field as="div" label={t('admin.gameMode.lights')} hint={t('admin.gameMode.lightsHint')}>
                <EntityList label={t('admin.gameMode.lightsAdd')} entities={ofDomain('light')} value={current.lights} onChange={(next) => set('lights', next)} />
              </Field>
              <Field label={t('admin.gameMode.brightness')} hint={t('admin.gameMode.brightnessHint')}>
                <Input type="number" min={0} max={100} className="max-w-32" value={current.brightness} onChange={(event) => set('brightness', Math.min(100, Math.max(0, Math.round(Number(event.target.value) || 0))))} />
              </Field>
              <Field label={t('admin.gameMode.input')} hint={t('admin.gameMode.inputHint')}>
                <Select value={current.input} onChange={(event) => onChange({ ...current, input: event.target.value, input_option: event.target.value ? current.input_option : '' })}>
                  <option value="">{t('admin.tv.none')}</option>
                  {current.input && !inputPicked ? <option value={current.input}>{current.input}</option> : null}
                  {inputs.map((entity) => <option key={entity.entity_id} value={entity.entity_id}>{entity.name}</option>)}
                </Select>
              </Field>
              {current.input ? (
                <Field label={t('admin.gameMode.inputOption')} hint={t('admin.gameMode.inputOptionHint')} error={current.input_option ? undefined : t('admin.gameMode.inputOptionNeeded')}>
                  <Input className="max-w-60" value={current.input_option} placeholder={t('admin.gameMode.inputOptionPlaceholder')} onChange={(event) => set('input_option', event.target.value)} />
                </Field>
              ) : null}
              <Check label={t('admin.gameMode.hold')} checked={current.hold_alerts} onChange={(event) => set('hold_alerts', event.target.checked)} />
              <p className="hda-field__hint">{t('admin.gameMode.holdHint')}</p>
            </>
          ) : null}
        </>
      )}
    </Section>
  );
}

/**
 * Which of the house's entities the info lines, the morning and night screens and
 * the one-press buttons read. A role left empty hides its line or button on the TV.
 */
function HouseEntities({
  entities,
  value,
  onChange,
  vehicles = [],
}: {
  entities: HaEntityLite[];
  value: TvEntities;
  onChange: (next: TvEntities) => void;
  /** The cars Home Assistant has; with more than one, a picker fills the car's fields. */
  vehicles?: TvVehicle[];
}) {
  const ofDomain = (...domains: string[]) => entities.filter((entity) => domains.includes(domainOf(entity.entity_id)));
  const nameOf = (id: string) => entities.find((entity) => entity.entity_id === id)?.name ?? id;
  const set = <K extends keyof TvEntities>(key: K, next: TvEntities[K]) => onChange({ ...value, [key]: next });
  /** One entity for a role: the shared picker, cleared to "". */
  const pick = (key: keyof TvEntities, label: string, domains: string[]) => (
    <EntityPicker label={label} domains={domains} value={(value[key] as string | undefined) || null} onChange={(id) => set(key, id ?? '')} />
  );
  const people = value.people ?? [];
  const leaveBy = value.leave_by ?? [];
  const car = value.car ?? {};
  const bedtime = value.bedtime ?? {};
  const setLeave = (index: number, patch: Partial<TvLeaveBy>) =>
    set('leave_by', leaveBy.map((entry, at) => (at === index ? { ...entry, ...patch } : entry)));
  return (
    <>
      <Field as="div" label={t('admin.tv.people.label')} hint={t('admin.tv.people.hint')}>
        <EntityList label={t('admin.tv.people.add')} entities={ofDomain('person')} value={people} onChange={(next) => set('people', next)} placeholder={t('admin.tv.people.addPlaceholder')} />
      </Field>
      {people.length > 0 && (
        <div className="hda-fields hda-fields--pair">
          {people.map((person) => (
            <EntityPicker
              key={person}
              label={t('admin.tv.people.room', { name: nameOf(person) })}
              domains={['sensor']}
              value={value.person_rooms?.[person] || null}
              onChange={(id) => set('person_rooms', { ...(value.person_rooms ?? {}), [person]: id ?? '' })}
            />
          ))}
        </div>
      )}
      <Field as="div" label={t('admin.tv.alarms.label')}>
        <EntityList label={t('admin.tv.alarms.add')} entities={ofDomain('input_datetime')} value={value.alarms ?? []} onChange={(next) => set('alarms', next)} placeholder={t('admin.tv.alarms.addPlaceholder')} />
      </Field>
      <Field as="div" label={t('admin.tv.leave.label')} hint={t('admin.tv.leave.hint')}>
        <div className="hda-stack hda-stack--tight">
          {leaveBy.map((entry, index) => (
            <div key={index} className="hda-fields hda-fields--pair">
              <EntityPicker label={t('admin.tv.leave.by')} domains={['sensor', 'input_datetime']} value={entry.sensor || null} onChange={(id) => setLeave(index, { sensor: id ?? '' })} />
              <EntityPicker label={t('admin.tv.leave.worksToday')} domains={['binary_sensor', 'sensor', 'input_boolean']} value={entry.works_today || null} onChange={(id) => setLeave(index, { works_today: id ?? '' })} />
              <Field label={t('admin.tv.leave.whose')}>
                <Select value={entry.person ?? ''} onChange={(event) => setLeave(index, { person: event.target.value })}>
                  <option value="">—</option>
                  {people.map((person) => <option key={person} value={person}>{nameOf(person)}</option>)}
                </Select>
              </Field>
              <div className="hda-row items-end">
                <Field label={t('admin.tv.leave.shownAs')} className="hda-grow">
                  <Input value={entry.name ?? ''} placeholder={t('admin.tv.leave.namePlaceholder')} onChange={(event) => setLeave(index, { name: event.target.value })} />
                </Field>
                <Button size="sm" onClick={() => set('leave_by', leaveBy.filter((_, at) => at !== index))}>{t('admin.tv.remove')}</Button>
              </div>
            </div>
          ))}
          <div><Button size="sm" onClick={() => set('leave_by', [...leaveBy, { sensor: '' }])}>{t('admin.tv.leave.add')}</Button></div>
        </div>
      </Field>
      <Field as="div" label={t('admin.tv.drive.label')} hint={t('admin.tv.drive.hint')}>
        <EntityList label={t('admin.tv.drive.add')} entities={ofDomain('sensor')} value={value.travel ?? []} onChange={(next) => set('travel', next)} placeholder={t('admin.tv.drive.addPlaceholder')} />
      </Field>
      {vehicles.length > 1 && (
        <Field label={t('admin.tv.car.which')} hint={t('admin.tv.car.whichHint')}>
          <Select
            value={vehicles.find((found) => (found.tv_role.level || found.tv_role.range) && found.tv_role.level === car.level && found.tv_role.range === car.range)?.id ?? ''}
            onChange={(event) => {
              const found = vehicles.find((vehicle) => vehicle.id === event.target.value);
              if (found) set('car', { ...found.tv_role });
            }}
          >
            <option value="">{t('admin.tv.car.choose')}</option>
            {vehicles.map((vehicle) => <option key={vehicle.id} value={vehicle.id}>{vehicle.name}</option>)}
          </Select>
        </Field>
      )}
      <div className="hda-fields hda-fields--pair">
        <Field label={t('admin.tv.car.label')}>
          <Input value={car.name ?? ''} placeholder={t('admin.tv.car.label')} onChange={(event) => set('car', { ...car, name: event.target.value })} />
        </Field>
        <EntityPicker label={t('admin.tv.car.range')} domains={['sensor']} value={car.range || null} onChange={(id) => set('car', { ...car, range: id ?? '' })} />
        <EntityPicker label={t('admin.tv.car.battery')} domains={['sensor']} value={car.level || null} onChange={(id) => set('car', { ...car, level: id ?? '' })} />
        <EntityPicker label={t('admin.tv.car.plugged')} domains={['binary_sensor', 'sensor']} value={car.cable || null} onChange={(id) => set('car', { ...car, cable: id ?? '' })} />
        {pick('front_lock', t('admin.tv.entity.frontLock'), ['lock'])}
        {pick('garage_door', t('admin.tv.entity.garageDoor'), ['cover'])}
      </div>
      <Field as="div" label={t('admin.tv.doors.label')}>
        <EntityList label={t('admin.tv.doors.add')} entities={ofDomain('binary_sensor')} value={value.door_sensors ?? []} onChange={(next) => set('door_sensors', next)} placeholder={t('admin.tv.doors.addPlaceholder')} />
      </Field>
      <div className="hda-fields hda-fields--pair">
        {pick('packages', t('admin.tv.info.packages'), ['input_number', 'sensor', 'counter'])}
        {pick('pets_fed', t('admin.tv.entity.petsFed'), ['input_datetime'])}
        {pick('pets_fed_by', t('admin.tv.entity.fedBy'), ['input_text'])}
        <Field label={t('admin.tv.entity.petNames')} hint={t('admin.tv.entity.petNamesHint')}>
          <Input value={value.pet_names ?? ''} onChange={(event) => set('pet_names', event.target.value)} />
        </Field>
        {pick('severe_weather', t('admin.tv.entity.severeWeather'), ['input_datetime'])}
        {pick('guest_mode', t('admin.tv.entity.guestMode'), ['input_boolean'])}
        {pick('plex_new', t('admin.tv.entity.plexNew'), ['sensor'])}
        {pick('plex_watchlist', t('admin.tv.entity.plexWatchlist'), ['sensor'])}
        {pick('room_lights_map', t('admin.tv.entity.lightsByRoom'), ['sensor'])}
        <EntityPicker label={t('admin.tv.entity.goodnight')} domains={['timer']} value={bedtime.timer || null} onChange={(id) => set('bedtime', { ...bedtime, timer: id ?? '' })} />
        <EntityPicker label={t('admin.tv.entity.lightsOff')} domains={['timer']} value={bedtime.lights_off_timer || null} onChange={(id) => set('bedtime', { ...bedtime, lights_off_timer: id ?? '' })} />
      </div>
      <Field as="div" label={t('admin.tv.timers.label')}>
        <EntityList label={t('admin.tv.timers.add')} entities={ofDomain('timer')} value={value.timers ?? []} onChange={(next) => set('timers', next)} placeholder={t('admin.tv.timers.addPlaceholder')} />
      </Field>
      <Field as="div" label={t('admin.tv.info.laundry')} hint={t('admin.tv.laundry.hint')}>
        <EntityList label={t('admin.tv.laundry.add')} entities={ofDomain('input_boolean', 'binary_sensor')} value={value.laundry ?? []} onChange={(next) => set('laundry', next)} placeholder={t('admin.tv.laundry.addPlaceholder')} />
      </Field>
    </>
  );
}

// --- the editor --------------------------------------------------------------------

export function TvEditor({ id, onBack, tab }: {
  id: string;
  onBack: () => void;
  /** The tab in the address (`#/screens/tv/<id>/<tab>`); Look when there is none. */
  tab?: string;
}) {
  const [tabNow, setTabNow] = useState<TvTab>(tvTab(tab));
  useEffect(() => setTabNow(tvTab(tab)), [tab]);
  /** Another tab: the draft goes along, so it does not ask (it is the same page). */
  const openTab = (next: TvTab) => {
    setTabNow(next);
    passDraft(`#/screens/tv/${encodeURIComponent(id)}${next ? `/${next}` : ''}`);
  };
  const houseStatus = useHouseStatus();
  const screen = screenOf(houseStatus, 'tv', id);
  const statusDetail = screen ? statusLine(screen, Date.now()) : '';
  const [tv, setTv] = useState<TvInfo | null>(null);
  /** What the server has: the baseline the draft is diffed against. */
  const [saved, setSaved] = useState<TvConfig | null>(null);
  const [cfg, setCfg] = useState<TvConfig | null>(null);
  const [entities, setEntities] = useState<HaEntityLite[]>([]);
  const [entitiesError, setEntitiesError] = useState<string | null>(null);
  const [albums, setAlbums] = useState<TvAlbum[]>([]);
  // The house's cameras by the household's names (Connections → Camera names).
  const [cameras, setCameras] = useState<[string, string][]>([]);
  const [vehicles, setVehicles] = useState<TvVehicle[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  // The cameras are Home Assistant ones (a house without Frigate).
  const [haCameras, setHaCameras] = useState(false);
  const [ip, setIp] = useState('');
  const address = parseTvAddress(ip);
  const [adbOut, setAdbOut] = useState<string | null>(null);
  const save = useAction();
  /** An ADB step is running: one at a time, so a double click cannot start two installs. */
  const [adbBusy, setAdbBusy] = useState(false);
  /** The setup guide, open on this page: how a TV added but never installed is finished,
   *  and (`reconnect`, from the top) how one Homeframe lost its ADB link to is paired again (#333). */
  const [guide, setGuide] = useState<boolean | 'reconnect'>(false);
  /** The house's language, named by "Use the house’s". */
  const house = useHouseLanguage();
  /** The house's row order (#315), named by "Use the house default". */
  const [houseRows, setHouseRows] = useState(undefined as string[] | undefined);
  /** Whether this TV asks "Who's watching?" (#344): set under Screen time, said here (#364). */
  const [asksWho, setAsksWho] = useState(undefined as boolean | undefined);

  useEffect(() => {
    // The guide opens at the top of the page; Connect again is at the bottom.
    if (guide === 'reconnect') document.getElementById('tv-setup')?.scrollIntoView?.({ block: 'start' });
  }, [guide]);

  useEffect(() => {
    let live = true;
    tvHub.getTv(id)
      .then((loaded) => {
        if (!live) return;
        setTv(loaded);
        setSaved(loaded.config);
        setCfg(loaded.config);
        setIp(loaded.last_ip || '');
      })
      .catch((cause) => live && setLoadError(cause instanceof ApiError ? cause.message : String(cause)));
    tvHub.listAlbums().then((list) => live && setAlbums(list)).catch(() => undefined);
    tvHub.vehicles().then(({ vehicles: list }) => live && setVehicles(list)).catch(() => undefined);
    tvHub.homeRows().then(({ home_rows: rows }) => live && setHouseRows(rows)).catch(() => undefined);
    allowanceApi.setup().then((setup) => live && setAsksWho(setup.tv.tvs.includes(id))).catch(() => undefined);
    // The cameras the TV can show, as the server works them out (tv/defaults.py
    // `house_cameras`): Frigate's with a Frigate connection, else Home Assistant's.
    api.listCameras()
      .then(async ({ configured, cameras: list }) => {
        if (configured) {
          if (live) setCameras(list.map((camera) => [camera.name, camera.label ?? camera.name]));
          return;
        }
        const { cameras: found } = await api.listHaCameras();
        if (live) {
          setHaCameras(true);
          setCameras(found.map((camera) => [camera.entity_id, camera.name]));
        }
      })
      .catch(() => undefined);
    // HA being down is not a reason to refuse to edit; the pickers just say so.
    tvHub.haEntities()
      .then((list) => live && Array.isArray(list) && setEntities(list))
      .catch((cause) => live && setEntitiesError(cause instanceof ApiError ? cause.message : String(cause)));
    return () => { live = false; };
  }, [id]);

  const apps = useMemo(() => {
    const reported = new Map((tv?.apps ?? []).map((app) => [app.package, app.label] as [string, string]));
    // A favorite the TV has not reported (yet) still needs a row and a name.
    for (const favorite of cfg?.favorites ?? []) {
      if (!reported.has(favorite.package)) reported.set(favorite.package, favorite.package);
    }
    return reported;
  }, [tv, cfg]);

  const dirty = Boolean(saved && cfg && Object.keys(configPatch(saved, cfg)).length > 0);
  const leave = useUnsavedGuard(dirty, tv ? t('admin.tv.unsaved', { name: tv.name }) : t('admin.tv.unsavedThis'));
  const back = () => void leave(onBack);

  if (loadError) {
    return (
      <div className="hda-stack">
        <div><Button size="sm" variant="quiet" onClick={onBack}><span className="hda-flip-rtl" aria-hidden="true">←</span> {t('admin.nav.screens.label')}</Button></div>
        <Status status={{ tone: 'error', message: loadError }} />
      </div>
    );
  }
  if (!tv || !cfg || !saved) return <Empty>{t('admin.tv.loading')}</Empty>;

  const set = <K extends keyof TvConfig>(key: K, value: TvConfig[K]) => setCfg((current) => (current ? { ...current, [key]: value } : current));
  const setIn = <K extends 'wallpaper' | 'bedtime'>(key: K, sub: string, value: unknown) =>
    setCfg((current) => (current ? { ...current, [key]: { ...(current[key] ?? {}), [sub]: value } } : current));

  const onSave = () =>
    save.run(t('admin.tv.saving'), async () => {
      const result = await tvHub.saveConfig(id, configPatch(saved, cfg));
      setSaved(result.config);
      setCfg(result.config);
      return result.pushed ? t('admin.tv.saved.pushed') : t('admin.tv.saved.later');
    });

  const adb = async (what: AdbAction, label: string) => {
    setAdbBusy(true);
    setAdbOut(t('admin.tv.adb.working', { step: label }));
    try {
      const result = await tvHub.adb(id, what, { ip: address?.ip || null, ...(address?.port ? { port: address.port } : {}) });
      setAdbOut(JSON.stringify(result, null, 2));
    } catch (cause) {
      setAdbOut(`✕ ${cause instanceof ApiError ? cause.message : String(cause)}`);
    } finally {
      setAdbBusy(false);
    }
  };

  /** The TV's keyboard is the phone bridge: put Gboard (or Leanback) back, only when asked. */
  const restoreOnScreenKeyboard = async () => {
    setAdbBusy(true);
    setAdbOut(t('admin.tv.keyboard.working'));
    try {
      const result = await tvHub.adbKeyboard(id, { ip: address?.ip || null, ...(address?.port ? { port: address.port } : {}) });
      setTv((current) => (current ? { ...current, keyboard: { default: result.keyboard, on_screen: true } } : current));
      setAdbOut(t('admin.tv.keyboard.done'));
    } catch (cause) {
      setAdbOut(`✕ ${cause instanceof ApiError ? cause.message : String(cause)}`);
    } finally {
      setAdbBusy(false);
    }
  };

  /** After a factory reset: install, then make it the home screen, in one go. */
  const restore = async () => {
    if (!(await confirmDialog({
      title: t('admin.tv.restore.title', { name: isolate(tv.name) }),
      action: t('admin.tv.restore.action'),
      tone: 'default',
    }))) return;
    const steps: [AdbAction, string][] = [['deploy', t('admin.tv.restore.installing')], ['make-default', t('admin.tv.restore.making')]];
    setAdbBusy(true);
    try {
      for (const [what, label] of steps) {
        setAdbOut(`${label}…`);
        try {
          await tvHub.adb(id, what, { ip: address?.ip || null, ...(address?.port ? { port: address.port } : {}) });
        } catch (cause) {
          setAdbOut(t('admin.tv.restore.failed', { step: label, error: cause instanceof ApiError ? cause.message : String(cause) }));
          return;
        }
      }
      setAdbOut(t('admin.tv.restore.done'));
    } finally {
      setAdbBusy(false);
    }
  };

  const ofDomain = (...domains: string[]) => entities.filter((entity) => domains.includes(domainOf(entity.entity_id)));
  const favorites = cfg.favorites ?? [];
  const albumOptions: [string, string][] = albums.map((album) => [album.id, `${album.name} (${album.count})`]);
  const wallpaperPreview = albums.find((album) => (cfg.wallpaper?.albums ?? []).includes(album.id))?.images?.[0];
  const installed = new Set((tv.apps ?? []).map((app) => app.package));
  const quickActions = cfg.quick_actions ?? [];
  const extras = [
    cfg.new_in_plex && 'new_in_plex',
    cfg.library_rows && 'library_rows',
    cfg.coming_soon && 'coming_soon',
    cfg.live_tv !== false && 'live_tv',
    cfg.twitch_live && 'twitch_live',
    cfg.show_sports !== false && 'sports',
    cfg.resume_prompt !== false && 'resume',
    cfg.bedtime?.enabled && 'bedtime',
    cfg.guest_hide_personal && 'guest',
    cfg.notes && 'notes',
    cfg.sounds && 'sounds',
  ].filter((entry): entry is string => Boolean(entry));

  return (
    <div className="hda-object">
      {/* The wall screen's anatomy (#356, ADMIN-UX-PLAN §9.1): Back above the
          name, its status word, the tabs, then the fields beside the preview. */}
      <a className="hda-back" href="#/screens" onClick={(event) => { if (event.metaKey || event.ctrlKey) return; event.preventDefault(); back(); }}>
        <ArrowLeft className="hda-flip-rtl" aria-hidden="true" />{t('admin.screen.page.back')}
      </a>
      <header className="hda-objhead">
        <h1 className="hda-h1 hda-objhead__name"><bdi>{tv.name}</bdi></h1>
        {screen ? (
          <span className="hda-objhead__status">
            <StatusWord tone={screen.status.tone}>{screenWord(screen.status)}</StatusWord>
            {statusDetail ? <small>{statusDetail}</small> : null}
          </span>
        ) : null}
      </header>
      <p className="hda-object__kind">{tv.app_version ? t('admin.tv.page.kind', { version: tv.app_version }) : t('admin.tv.page.kindNotYet')}</p>

      <nav className="hda-pagetabs" aria-label={t('admin.tv.page.tabs', { name: isolate(tv.name) })}>
        {TV_TABS.map((entry) => (
          <a
            key={entry || 'look'}
            href={`#/screens/tv/${encodeURIComponent(tv.id)}${entry ? `/${entry}` : ''}`}
            aria-current={tabNow === entry ? 'page' : undefined}
            data-keeps-draft=""
            onClick={(event) => {
              if (event.metaKey || event.ctrlKey) return;
              event.preventDefault();
              openTab(entry);
            }}
          >
            {t(`admin.tv.tab.${entry || 'look'}`)}
          </a>
        ))}
      </nav>

      {/* Typed fields, one Save (rule 5): it stays in view while the page
          scrolls, under the phone's top bar, with "Not saved" beside it. */}
      <div className="hda-savebar" data-tv-save="">
        <Status status={save.status} className="hda-grow" />
        {dirty && !save.busy ? <span className="hda-savebar__mark">{t('admin.tv.notSaved')}</span> : null}
        <Button variant="primary" onClick={onSave} disabled={save.busy} state={save.busy ? 'loading' : 'idle'} data-save-shortcut="">
          {save.busy ? t('admin.tv.saving') : dirty ? t('admin.tv.save') : t('admin.tv.saveResend')}
        </Button>
      </div>

      {entitiesError && (
        <Note tone="alert">{t('admin.tv.entitiesFailed', { error: entitiesError })}</Note>
      )}

      {guide ? (
        <Section id="tv-setup" title={t('admin.tv.setup.title')}>
          <TvSetup tv={tv} start={guide === 'reconnect' ? 'device' : undefined} onClose={() => setGuide(false)} />
        </Section>
      ) : !tv.app_version && (
        <div className="hda-row">
          <Note tone="accent" className="hda-grow">{t('admin.tv.setup.notYet')}</Note>
          <Button variant="primary" onClick={() => setGuide(true)}>{t('admin.tv.setup.continue')}</Button>
        </div>
      )}

      {tv.keyboard && !tv.keyboard.on_screen && (
        <div className="hda-row" data-testid="tv-keyboard">
          <Note tone="accent" className="hda-grow">{t('admin.tv.keyboard.note')}</Note>
          <Button disabled={adbBusy} onClick={() => void restoreOnScreenKeyboard()}>{t('admin.tv.keyboard.use')}</Button>
        </div>
      )}

      <div className="hda-split">
        <div className="hda-split__main">
          {tabNow === '' ? (<>
            <Section title={t('admin.tv.section.look')}>
              {/* A card per choice, the chosen one ringed. */}
              <div className="flex flex-wrap gap-xs" role="group" aria-label={t('admin.tv.layout.label')}>
                {LAYOUTS.map((layout) => (
                  <button
                    type="button"
                    key={layout}
                    className={`${OPTION} flex-[1_1_9rem] flex-col gap-3xs`}
                    aria-pressed={cfg.layout === layout}
                    onClick={() => set('layout', layout)}
                  >
                    <b>{t(`admin.tv.layout.${layout}.name`)}</b><span className="text-xs text-ink-2">{t(`admin.tv.layout.${layout}.hint`)}</span>
                  </button>
                ))}
              </div>
              <div className="flex flex-wrap gap-xs" role="group" aria-label={t('admin.tv.theme.label')}>
                {THEMES.map(([theme, , swatch]) => (
                  <button
                    type="button"
                    key={theme}
                    className={`${OPTION} flex-[0_1_auto] items-center gap-xs`}
                    aria-pressed={cfg.theme === theme}
                    onClick={() => set('theme', theme)}
                  >
                    <span className="size-4.5 rounded-[4px] border border-rule" style={{ background: swatch }} />{themeLabel(theme)}
                  </button>
                ))}
              </div>
              <TvTheme
                tv={tv}
                accent={cfg.accent}
                layout={cfg.layout}
                onAccent={(accent) => set('accent', accent)}
              />
              <div className="hda-fields hda-fields--pair">
                <Field label={t('admin.tv.textSize.label')}>
                  <Select value={String(cfg.text_scale ?? 1)} onChange={(event) => set('text_scale', Number(event.target.value))}>
                    <option value="1">{t('admin.tv.textSize.normal')}</option>
                    <option value="1.12">{t('admin.tv.textSize.large')}</option>
                    <option value="1.24">{t('admin.tv.textSize.larger')}</option>
                  </Select>
                </Field>
              </div>
              <div className="hda-field">
                <label className="hda-field__label" htmlFor="tv-language">{t('admin.screen.language.label')}</label>
                <ScreenLanguage
                  id="tv-language"
                  value={cfg.locale}
                  house={house}
                  onChange={(locale) => set('locale', locale)}
                />
                <span className="hda-field__hint" id="tv-language-hint">{t('admin.screen.language.hint')}</span>
              </div>
            </Section>

            <Section title={t('admin.tv.section.background')} hint={t('admin.tv.background.hint')}>
              <Checks options={albumOptions} value={cfg.wallpaper?.albums ?? []} onChange={(next) => setIn('wallpaper', 'albums', next)} />
              <Field label={t('admin.tv.background.every')} hint={t('admin.tv.background.everyHint')}>
                <Input type="number" min={0} max={1440} className="max-w-32" value={cfg.wallpaper?.rotate_minutes ?? 30} onChange={(event) => setIn('wallpaper', 'rotate_minutes', Math.min(1440, Math.max(0, Math.round(Number(event.target.value) || 0))))} />
              </Field>
              <Field as="div" label={t('admin.tv.background.evening')} hint={t('admin.tv.background.eveningHint')}>
                <Checks options={albumOptions} value={cfg.wallpaper?.evening_albums ?? []} onChange={(next) => setIn('wallpaper', 'evening_albums', next)} />
              </Field>
              <Check label={t('admin.tv.background.dim')} checked={cfg.wallpaper?.evening_dim !== false} onChange={(event) => setIn('wallpaper', 'evening_dim', event.target.checked)} />
            </Section>

            <Section title={t('admin.tv.section.screensaver')} hint={t('admin.tv.screensaver.hint')}>
              <ScreensaverPicker
                value={cfg.screensaver_id}
                onChange={(id) => setCfg((current) => (current ? { ...current, screensaver_id: id } : current))}
              />
              {/* This TV's own face (#312): a clock instead of the screensaver's photos. */}
              <div className="hda-fields hda-fields--pair">
                <Field label={t('admin.tv.face.label')} hint={t('admin.tv.face.hint')}>
                  <Select value={cfg.clock_face ?? ''} onChange={(event) => set('clock_face', event.target.value)}>
                    <option value="">{t('admin.tv.face.saver')}</option>
                    <option value="photos">{t('admin.tv.face.photos')}</option>
                    {clockFaces().map(([face, label]) => <option key={face} value={face}>{label}</option>)}
                  </Select>
                </Field>
              </div>
              {/* Beside other photo screens (#412): not all changing at once. */}
              <TvPhotoOffset value={cfg.photo_offset_seconds} roomId={tv.room} onChange={(next) => set('photo_offset_seconds', next)} />
            </Section>
          </>) : null}
          {tabNow === 'home' ? (<>
            <Section
              title={t('admin.tv.section.apps')}
              hint={t('admin.tv.apps.hint')}
            >
              {favorites.length > 0 && (
                <div className="hda-rows">
                  {favorites.map((favorite, index) => (
                    <div className="hda-rowitem" key={favorite.package}>
                      <span className="hda-rowitem__lead">
                        <span>
                          {apps.get(favorite.package) ?? favorite.package}
                          {installed.size > 0 && !installed.has(favorite.package) && (
                            <span className="hda-dim hda-small"> · {t('admin.tv.apps.notInstalled')}</span>
                          )}
                        </span>
                      </span>
                      <span className="hda-rowitem__actions">
                        <Select
                          className="w-auto min-w-36"
                          aria-label={t('admin.tv.iconFor', { name: apps.get(favorite.package) ?? favorite.package })}
                          value={favorite.icon}
                          onChange={(event) => set('favorites', favorites.map((entry) => (entry.package === favorite.package ? { ...entry, icon: event.target.value } : entry)))}
                        >
                          {ICON_STYLES.map((value) => <option key={value} value={value}>{t(`admin.tv.iconStyle.${value}`)}</option>)}
                        </Select>
                        <Button size="tiny" icon aria-label={t('admin.tv.moveUp')} disabled={index === 0} onClick={() => set('favorites', swap(favorites, index - 1, index))}>↑</Button>
                        <Button size="tiny" icon aria-label={t('admin.tv.moveDown')} disabled={index === favorites.length - 1} onClick={() => set('favorites', swap(favorites, index, index + 1))}>↓</Button>
                        <Button size="tiny" onClick={() => set('favorites', favorites.filter((entry) => entry.package !== favorite.package))}>{t('admin.tv.remove')}</Button>
                      </span>
                    </div>
                  ))}
                </div>
              )}
              <Select
                aria-label={t('admin.tv.apps.add')}
                value=""
                onChange={(event) => event.target.value && set('favorites', [...favorites, { package: event.target.value, icon: 'glyph' }])}
              >
                <option value="">{t('admin.tv.apps.addPlaceholder')}</option>
                {[...apps].filter(([pkg]) => !favorites.some((favorite) => favorite.package === pkg)).map(([pkg, label]) => (
                  <option key={pkg} value={pkg}>{label}</option>
                ))}
              </Select>
              <p className="hda-dim hda-small">{t('admin.tv.apps.customNote')}</p>
            </Section>

            <Section title={t('admin.tv.section.info')}>
              <Field label={t('admin.tv.weather')}>
                <Select value={cfg.weather_entity ?? ''} onChange={(event) => set('weather_entity', event.target.value)}>
                  {!ofDomain('weather').some((entity) => entity.entity_id === cfg.weather_entity) && (
                    <option value={cfg.weather_entity ?? ''}>{cfg.weather_entity || '—'}</option>
                  )}
                  {ofDomain('weather').map((entity) => <option key={entity.entity_id} value={entity.entity_id}>{entity.name}</option>)}
                </Select>
              </Field>
              <Field as="div" label={t('admin.tv.calendars.label')}>
                <EntityList label={t('admin.tv.calendars.add')} entities={ofDomain('calendar')} value={cfg.calendars ?? []} onChange={(next) => set('calendars', next)} placeholder={t('admin.tv.calendars.addPlaceholder')} />
              </Field>
              {(cfg.calendars ?? []).length > 0 && (
                <Field as="div" label={t('admin.tv.calendars.styles')} hint={t('admin.tv.calendars.stylesHint')}>
                  <div className="hda-rows">
                    {(cfg.calendars ?? []).map((calendar) => {
                      const style = cfg.calendar_styles?.[calendar] ?? {};
                      const name = entities.find((entity) => entity.entity_id === calendar)?.name ?? calendar;
                      const setStyle = (patch: { color?: string; icon?: string }) =>
                        set('calendar_styles', { ...(cfg.calendar_styles ?? {}), [calendar]: { ...style, ...patch } });
                      return (
                        <div key={calendar} className="hda-row py-2xs">
                          <span className="hda-grow" dir="auto">{name}</span>
                          <Input type="color" className="hda-input--color" aria-label={t('admin.tv.calendars.color', { name: isolate(name) })} value={style.color || '#ffffff'} onChange={(event) => setStyle({ color: event.target.value })} />
                          <Input size="sm" className="w-18" aria-label={t('admin.tv.iconFor', { name: isolate(name) })} value={style.icon ?? ''} maxLength={2} placeholder={t('admin.tv.calendars.iconPlaceholder')} onChange={(event) => setStyle({ icon: event.target.value })} />
                          <Input
                            size="sm"
                            className="w-32"
                            aria-label={t('admin.tv.calendars.whose', { name: isolate(name) })}
                            value={cfg.calendar_names?.[calendar] ?? ''}
                            placeholder={t('admin.tv.calendars.shared')}
                            onChange={(event) => set('calendar_names', { ...(cfg.calendar_names ?? {}), [calendar]: event.target.value })}
                          />
                        </div>
                      );
                    })}
                  </div>
                </Field>
              )}
              <Field label={t('admin.tv.calendars.hide')} hint={t('admin.tv.calendars.hideHint')}>
                <Input value={(cfg.calendar_hide ?? []).join(', ')} onChange={(event) => set('calendar_hide', asList(event.target.value))} />
              </Field>
              <Field as="div" label={t('admin.tv.infoPanel.label')} hint={t('admin.tv.infoPanel.hint')}>
                <Checks options={said(INFO, 'info')} value={cfg.info_panel ?? []} onChange={(next) => set('info_panel', next)} />
              </Field>
              <Field as="div" label={t('admin.tv.chips.label')}>
                <EntityList label={t('admin.tv.chips.add')} entities={entities} value={cfg.sensor_chips ?? []} onChange={(next) => set('sensor_chips', next)} placeholder={t('admin.tv.chips.addPlaceholder')} />
              </Field>
            </Section>

            <Section
              title={t('admin.tv.section.entities')}
              hint={t('admin.tv.entities.hint')}
            >
              <HouseEntities entities={entities} vehicles={vehicles} value={cfg.entities ?? {}} onChange={(next) => set('entities', next)} />
            </Section>

            <Section title={t('admin.tv.section.extras')}>
              <Checks
                // The Live TV row (#310) after the Plex, Jellyfin and Emby rows': Tunarr's channels, once Tunarr is connected;
                // Twitch's Live now row (#343) under it, in the same place in the row order.
                options={[...said(EXTRAS.slice(0, 3), 'extras'), ['live_tv', t('admin.tv.liveTvRow')] as [string, string], ...said(['twitch_live'], 'extras'), ['sports', t('admin.tv.sportsLine')] as [string, string], ...said(EXTRAS.slice(3), 'extras')]}
                value={extras}
                onChange={(next) => setCfg((current) => (current ? {
                  ...current,
                  new_in_plex: next.includes('new_in_plex'),
                  library_rows: next.includes('library_rows'),
                  coming_soon: next.includes('coming_soon'),
                  live_tv: next.includes('live_tv'),
                  twitch_live: next.includes('twitch_live'),
                  show_sports: next.includes('sports'),
                  resume_prompt: next.includes('resume'),
                  bedtime: { ...current.bedtime, enabled: next.includes('bedtime') },
                  guest_hide_personal: next.includes('guest'),
                  notes: next.includes('notes'),
                  sounds: next.includes('sounds'),
                } : current))}
              />
              {/* The order of the home screen's rows (#310). */}
              <div className="hda-fields hda-fields--pair">
                <Field label={t('admin.tv.rows.label')}>
                  {/* No order of its own: the house's (Screens → The TV app, #315); choosing that clears its own. */}
                  <Select
                    value={cfg.home_rows ? rowOrderOf(cfg.home_rows) : ''}
                    onChange={(event) => set('home_rows', event.target.value ? event.target.value.split(',') : null)}
                  >
                    <option value="">
                      {houseRows
                        ? t('admin.tv.rows.houseDefaultIs', { order: rowOrderName(rowOrderOf(houseRows)) })
                        : t('admin.tv.rows.houseDefault')}
                    </option>
                    {ROW_ORDERS.map((order) => <option key={order} value={order}>{rowOrderName(order)}</option>)}
                  </Select>
                </Field>
              </div>
              {cfg.bedtime?.enabled && (
                <>
                  <div className="hda-fields hda-fields--pair">
                    <Field label={t('admin.tv.bedtime.from')}>
                      <Input type="time" value={cfg.bedtime.after ?? ''} onChange={(event) => setIn('bedtime', 'after', event.target.value)} />
                    </Field>
                    <Field label={t('admin.tv.bedtime.until')}>
                      <Input type="time" value={cfg.bedtime.until || '06:00'} onChange={(event) => setIn('bedtime', 'until', event.target.value)} />
                    </Field>
                  </div>
                  <Check label={t('admin.tv.bedtime.warm')} checked={cfg.bedtime.warm !== false} onChange={(event) => setIn('bedtime', 'warm', event.target.checked)} />
                </>
              )}
            {/* TV time for kids (#344): which TVs ask is Screen time's, with the kids' minutes (#364). */}
            <div className="hda-row" data-testid="tv-who-watching">
              <span className="hda-grow">{t(asksWho ? 'admin.tv.whoWatching.on' : 'admin.tv.whoWatching.off')}</span>
              <a className="hda-btn hda-btn--sm" href="#/household/chores">{t('admin.tv.whoWatching.open')}</a>
            </div>
            </Section>
          </>) : null}
          {tabNow === 'buttons' ? (<>
            <Section title={t('admin.tv.section.controls')} hint={t('admin.tv.controls.hint')}>
              <Field as="div" label={t('admin.tv.quickControls.label')}>
                <EntityList
                  label={t('admin.tv.quickControls.add')}
                  entities={ofDomain('light', 'switch', 'cover', 'scene', 'script', 'fan', 'media_player', 'climate')}
                  value={cfg.quick_controls ?? []}
                  onChange={(next) => set('quick_controls', next)}
                  placeholder={t('admin.tv.quickControls.addPlaceholder')}
                />
              </Field>
              <CameraChoice
                cameras={cameras}
                fromHa={haCameras}
                mode={cfg.cameras_mode ?? 'all'}
                chosen={cfg.cameras ?? []}
                favorites={cfg.camera_favorites ?? []}
                onChange={(patch) => setCfg((current) => (current ? { ...current, ...patch } : current))}
              />
              <Field as="div" label={t('admin.tv.colorKeys')}>
                <div className="hda-fields hda-fields--pair">
                  {COLOR_KEYS.map((key) => (
                    <Field key={key} label={t(`admin.tv.colorKey.${key}`)}>
                      <Select value={cfg.color_keys?.[key] ?? ''} onChange={(event) => set('color_keys', { ...(cfg.color_keys ?? {}), [key]: event.target.value })}>
                        {KEY_ACTIONS.map((value) => <option key={value} value={value}>{t(`admin.tv.key.${value || 'none'}`)}</option>)}
                      </Select>
                    </Field>
                  ))}
                </div>
              </Field>
            </Section>

            <Section
              title={t('admin.tv.section.buttons')}
              hint={t('admin.tv.buttons.hint')}
            >
              {quickActions.length > 0 && (
                <div className="hda-rows">
                  {quickActions.map((action, index, all) => {
                    const kind = quickKind(action.action);
                    const isScene = kind === 'scene';
                    const isScript = kind === 'script';
                    const isCustom = kind === 'custom';
                    const update = (patch: Partial<typeof action>) =>
                      set('quick_actions', all.map((entry, at) => (at === index ? { ...entry, ...patch } : entry)));
                    return (
                      // Label, action, icon, buttons; the scene picker under them. On a phone:
                      // two columns, the scene picker before the buttons.
                      <div key={index} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)_minmax(0,.8fr)_auto] items-center gap-xs border-b border-rule py-xs last:border-b-0 max-[560px]:grid-cols-2">
                        <Input size="sm" aria-label={t('admin.tv.buttons.label')} value={action.label} onChange={(event) => update({ label: event.target.value })} />
                        <Select
                          aria-label={t('admin.tv.buttons.does')}
                          value={kind}
                          onChange={(event) => {
                            const picked = event.target.value;
                            const known = QUICK_ACTIONS.find(([value]) => value === picked);
                            const next = PICKED.has(picked) ? `${picked}:` : picked === 'custom' ? '' : picked;
                            update({ action: next, icon: known?.[1] ?? action.icon });
                          }}
                        >
                          {QUICK_ACTIONS.map(([value]) => <option key={value} value={value}>{t(`admin.tv.quick.${value}`)}</option>)}
                        </Select>
                        <Select aria-label={t('admin.tv.buttons.icon')} value={action.icon} onChange={(event) => update({ icon: event.target.value })}>
                          {QUICK_ICONS.map((icon) => <option key={icon} value={icon}>{icon}</option>)}
                        </Select>
                        <span className="flex gap-2xs max-[560px]:order-2 max-[560px]:col-span-full max-[560px]:justify-end">
                          <Button size="tiny" icon aria-label={t('admin.tv.moveUp')} disabled={index === 0} onClick={() => set('quick_actions', swap(all, index - 1, index))}>↑</Button>
                          <Button size="tiny" icon aria-label={t('admin.tv.moveDown')} disabled={index === all.length - 1} onClick={() => set('quick_actions', swap(all, index, index + 1))}>↓</Button>
                          <Button size="tiny" onClick={() => set('quick_actions', all.filter((_, at) => at !== index))}>{t('admin.tv.remove')}</Button>
                        </span>
                        {isScene && (
                          <Select className="col-span-full max-[560px]:order-1" aria-label={t('admin.tv.buttons.scene')} value={action.action.slice(6)} onChange={(event) => update({ action: `scene:${event.target.value}` })}>
                            <option value="">{t('admin.tv.buttons.pickScene')}</option>
                            {ofDomain('scene').map((entity) => <option key={entity.entity_id} value={entity.entity_id.slice(6)}>{entity.name}</option>)}
                          </Select>
                        )}
                        {isScript && (
                          <Select className="col-span-full max-[560px]:order-1" aria-label={t('admin.tv.buttons.script')} value={action.action.slice(7)} onChange={(event) => update({ action: `script:${event.target.value}` })}>
                            <option value="">{t('admin.tv.buttons.pickScript')}</option>
                            {ofDomain('script').map((entity) => <option key={entity.entity_id} value={entity.entity_id.slice(7)}>{entity.name}</option>)}
                          </Select>
                        )}
                        {isCustom && (
                          <Input
                            size="sm"
                            mono
                            className="col-span-full max-[560px]:order-1"
                            aria-label={t('admin.tv.buttons.custom')}
                            placeholder={t('admin.tv.buttons.customPlaceholder')}
                            value={action.action}
                            onChange={(event) => update({ action: event.target.value.trim() })}
                          />
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
              <div>
                <Button size="sm" onClick={() => set('quick_actions', [...quickActions, { label: t('admin.tv.buttons.defaultLabel'), action: 'lights_toggle', icon: 'bulb' }])}>
                  {t('admin.tv.buttons.add')}
                </Button>
              </div>
              <Check
                label={t('admin.tv.buttons.goodnightNow')}
                checked={cfg.goodnight_now === true}
                onChange={(event) => set('goodnight_now', event.target.checked)}
              />
              <Check label={t('admin.tv.buttons.alerts')} checked={cfg.alerts !== false} onChange={(event) => set('alerts', event.target.checked)} />
              {/* Official weather alerts (#240): each choice off until it is turned on. */}
              <Field as="div" label={t('admin.tv.weather.label')} hint={t('admin.tv.weather.hint')}>
                <Check
                  label={t('admin.tv.weather.line')}
                  checked={cfg.weather_alerts === true}
                  onChange={(event) => set('weather_alerts', event.target.checked)}
                />
                <Check
                  label={t('admin.tv.weather.wake')}
                  checked={cfg.wake_for_weather === true}
                  onChange={(event) => set('wake_for_weather', event.target.checked)}
                />
                {cfg.wake_for_weather === true ? (
                  <Check
                    label={t('admin.tv.weather.night')}
                    checked={cfg.wake_for_weather_at_night === true}
                    onChange={(event) => set('wake_for_weather_at_night', event.target.checked)}
                  />
                ) : null}
              </Field>
              <Field label={t('admin.tv.cameraMode.label')}>
                <Select value={cfg.camera_alert_mode ?? 'pip'} onChange={(event) => set('camera_alert_mode', event.target.value)}>
                  <option value="pip">{t('admin.tv.cameraMode.pip')}</option>
                  <option value="pause">{t('admin.tv.cameraMode.pause')}</option>
                </Select>
              </Field>
              <Field as="div" label={t('admin.tv.lights.label')} hint={t('admin.tv.lights.hint')}>
                <EntityList label={t('admin.tv.lights.add')} entities={ofDomain('light')} value={cfg.room_lights ?? []} onChange={(next) => set('room_lights', next)} placeholder={t('admin.tv.lights.addPlaceholder')} />
              </Field>
              <Field label={t('admin.tv.sleepKeys.label')} hint={t('admin.tv.sleepKeys.hint')}>
                <Input mono value={(cfg.sleep_keys ?? []).join(', ')} onChange={(event) => set('sleep_keys', asList(event.target.value))} />
              </Field>
              <Field label={t('admin.tv.speaker.label')} hint={t('admin.tv.speaker.hint')}>
                <Select value={cfg.music_player ?? ''} onChange={(event) => set('music_player', event.target.value)}>
                  <option value="">{t('admin.tv.none')}</option>
                  {ofDomain('media_player').map((entity) => <option key={entity.entity_id} value={entity.entity_id}>{entity.name}</option>)}
                </Select>
              </Field>
              <Field as="div" label={t('admin.tv.speakers.label')} hint={t('admin.tv.speakers.hint')}>
                <EntityList label={t('admin.tv.speakers.add')} entities={ofDomain('media_player')} value={cfg.music_players ?? []} onChange={(next) => set('music_players', next)} placeholder={t('admin.tv.speakers.addPlaceholder')} />
              </Field>
              <Check
                label={t('admin.tv.voiceSearch')}
                checked={cfg.voice_search === true}
                onChange={(event) => set('voice_search', event.target.checked)}
              />
              <Field label={t('admin.tv.ha.label')} hint={t('admin.tv.ha.hint')}>
                <Select value={cfg.ha_transport ?? 'direct'} onChange={(event) => set('ha_transport', event.target.value as 'direct' | 'proxy')}>
                  <option value="direct">{t('admin.tv.ha.direct')}</option>
                  <option value="proxy">{t('admin.tv.ha.proxy')}</option>
                </Select>
              </Field>
              <Field label={t('admin.tv.tvSet.label')} hint={t('admin.tv.tvSet.hint')}>
                <Input mono value={cfg.tv_set?.host ?? ''} placeholder={t('admin.tv.tvSet.placeholder')} onChange={(event) => set('tv_set', event.target.value.trim() ? { kind: 'webos', host: event.target.value.trim() } : null)} />
              </Field>
              <Field label={t('admin.tv.thermostat')}>
                <Select value={cfg.climate_entity ?? ''} onChange={(event) => set('climate_entity', event.target.value)}>
                  <option value="">{t('admin.tv.none')}</option>
                  {ofDomain('climate').map((entity) => <option key={entity.entity_id} value={entity.entity_id}>{entity.name}</option>)}
                </Select>
              </Field>
            </Section>

            <RoomControlsSection value={cfg.room_controls} state={tv?.state} sleepKeys={cfg.sleep_keys ?? []} onChange={(next) => set('room_controls', next)} />

            <OtherInputSection tvId={id} value={cfg.other_input} entities={entities} onChange={(next) => set('other_input', next)} />

            <GameModeSection tvId={id} value={cfg.game_mode} entities={entities} onChange={(next) => set('game_mode', next)} />
          </>) : null}
          {tabNow === 'times' ? (<>
            <Section title={t('admin.tv.section.morning')} hint={t('admin.tv.morning.hint')}>
              <Field as="div" label={t('admin.tv.morning.expected')} hint={t('admin.tv.morning.expectedHint')}>
                <EntityPicker
                  label={t('admin.tv.morning.expectedWhen')}
                  domains={['binary_sensor', 'input_boolean', 'schedule', 'switch']}
                  value={cfg.morning_check?.expected || null}
                  onChange={(entityId) => set('morning_check', { ...cfg.morning_check, expected: entityId ?? '' })}
                />
              </Field>
              <Check
                label={t('admin.tv.morning.offAfter')}
                checked={cfg.morning_check?.off_after === true}
                onChange={(event) => set('morning_check', { ...cfg.morning_check, off_after: event.target.checked })}
              />
              <Field label={t('admin.tv.morning.notes')} hint={t('admin.tv.notesHint')}>
                <Textarea rows={4} value={(cfg.morning_notes ?? []).join('\n')} onChange={(event) => set('morning_notes', asLines(event.target.value))} />
              </Field>
            </Section>

            <Section title={t('admin.tv.section.night')}>
              <Field label={t('admin.tv.night.notes')} hint={t('admin.tv.notesHint')}>
                <Textarea rows={4} value={(cfg.night_notes ?? []).join('\n')} onChange={(event) => set('night_notes', asLines(event.target.value))} />
              </Field>
            </Section>
          </>) : null}
          {tabNow === 'device' ? (<>
            <Section title={t('admin.tv.section.install')} hint={t('admin.tv.install.hint')}>
              <Field
                label={t('admin.tv.address.label')}
                hint={t('admin.tv.address.hint')}
                error={address ? undefined : t('admin.tv.addressBad')}
              >
                <Input mono value={ip} placeholder={t('admin.tv.address.placeholder')} onChange={(event) => setIp(event.target.value)} />
              </Field>
              <div className="hda-row">
                <Button size="sm" disabled={adbBusy || !address} onClick={() => adb('discover', t('admin.tv.adb.step.discover'))}>{t('admin.tv.install.discover')}</Button>
                <Button size="sm" disabled={adbBusy || !address} onClick={() => adb('deploy', t('admin.tv.adb.step.deploy'))}>{t('admin.tv.install.deploy')}</Button>
                <Button size="sm" disabled={adbBusy || !address} onClick={() => adb('open', t('admin.tv.adb.step.open'))}>{t('admin.tv.install.open')}</Button>
                <Button
                  size="sm"
                  disabled={adbBusy || !address}
                  onClick={async () => {
                    if (await confirmDialog({
                      title: t('admin.tv.makeDefault.title'),
                      body: t('admin.tv.makeDefault.body'),
                      action: t('admin.tv.makeDefault.action'),
                      tone: 'default',
                    })) adb('make-default', t('admin.tv.adb.step.makeDefault'));
                  }}
                >
                  {t('admin.tv.makeDefault.button')}
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  disabled={adbBusy || !address}
                  onClick={async () => {
                    if (await confirmDialog({
                      title: t('admin.tv.rollback.title'),
                      action: t('admin.tv.rollback.action'),
                    })) adb('rollback', t('admin.tv.adb.step.rollback'));
                  }}
                >
                  {t('admin.tv.rollback.action')}
                </Button>
              </div>
              <p className="hda-dim hda-small">{t('admin.tv.restore.note')}</p>
              <div><Button size="sm" disabled={adbBusy || !address} onClick={restore}>{t('admin.tv.restore.button')}</Button></div>
              <p className="hda-dim hda-small">{t('admin.tv.connectAgainHint')}</p>
              <div><Button size="sm" disabled={adbBusy} onClick={() => setGuide('reconnect')}>{t('admin.tv.connectAgain')}</Button></div>
              {adbOut && <pre className="m-0 max-h-65 overflow-auto rounded-(--radius-chip) border border-rule bg-paper-3 p-xs font-mono text-xs/[1.45] break-words whitespace-pre-wrap" data-testid="adb-output">{adbOut}</pre>}
            </Section>
          </>) : null}
        </div>
        <aside className="hda-split__aside" aria-label={t('admin.tv.page.preview')}>
          <TvPreview cfg={cfg} wallpaper={wallpaperPreview} labels={apps} />
          <p className="hda-apply">{t('admin.tv.page.previewHint')}</p>
        </aside>
      </div>
    </div>
  );
}
