/**
 * Appearance — what the wall looks like, and when it decides it is night.
 *
 * A picker rather than a hex field. "Background" is a *look*, and looks are
 * chosen by seeing them: the palette here is a grid of swatches you tap, the
 * gradients are named, and a picture is chosen from the library rather than by
 * pasting a path. A text input asking for `linear-gradient(...)` is a config
 * file with a border around it, and nobody browsing for a nice background is
 * holding CSS in their head.
 *
 * Two decisions worth knowing about.
 *
 * **Night is a setting, not a clock.** `auto` asks the house's own sun, which
 * beats a fixed 21:00 by two hours twice a year. But auto is wrong for real
 * rooms — a windowless hallway is dark at noon, and a panel above a desk used
 * only in the evening should not dim while somebody is working at it — so it
 * can be pinned either way. The same choice drives the palette *and* the
 * background, because two independent notions of night means the wallpaper
 * going dark while the palette stays light, which reads as a rendering bug.
 *
 * **The after-dark background is optional and off by default.** A dashboard
 * with no night variant simply keeps its background, which is what almost
 * everyone wants. Making it a toggle rather than a second always-present form
 * keeps the common case to one decision.
 *
 * Shape: a head and stacked sections, each a heading, a one-line hint and its
 * controls. It is the body of a board's editor, beside the window's own
 * settings, which are picked per room.
 */

import { useEffect, useId, useState } from 'react';

import { api, type AlertRule } from '../api';
import type {
  Ambient, Background, ChromeConfig, Dashboard, NightButton, NightMode, Phase,
} from '../types';

import { EntityListPicker, EntityPicker } from './EntityPicker';
import { t } from '../../src/core/i18n.js';
import { PresenceRules } from './PresenceRules';
import { Section } from './Shell';
import { Button, Check, Field, Input, Select } from './ui/ad';

/** A list of choices (radios, checks), each a label and a dim aside. */
const CHOICES = 'm-0 grid list-none gap-xs p-0 [&_b]:font-semibold';
/** A background swatch: the stored value painted as itself, its name along the foot. */
const SWATCH = 'relative grid aspect-[4/3] w-full cursor-pointer items-end overflow-hidden rounded-(--radius-chip) border border-rule p-0 transition-transform duration-(--dur-micro) hover:border-[color-mix(in_srgb,var(--color-ink)_30%,transparent)] focus-visible:[box-shadow:var(--ring-offset)] focus-visible:outline-none active:scale-[0.98] [&_img]:absolute [&_img]:inset-0 [&_img]:block [&_img]:size-full [&_img]:object-cover';
const SWATCH_CURRENT = 'border-accent shadow-[0_0_0_1px_var(--color-accent)]';

/**
 * Grounds worth offering, dark first.
 *
 * Chosen against the runtime's own palettes rather than picked for the swatch
 * grid: these are the colors the tiles were designed to sit on. A background
 * that fights the cards is worse than no background. They are *data* — the
 * value a board stores — not the admin's own paint, which is why they are hex
 * here and nowhere else in this file.
 */

const SOLIDS: { value: string; name: string }[] = [
  { value: '#0b0d12', name: 'admin.appearance.solid.ink' },
  { value: '#12151c', name: 'admin.appearance.solid.slate' },
  { value: '#151318', name: 'admin.appearance.solid.aubergine' },
  { value: '#101613', name: 'admin.appearance.solid.pine' },
  { value: '#1a1512', name: 'admin.appearance.solid.umber' },
  { value: '#f6f7f9', name: 'admin.appearance.solid.paper' },
  { value: '#eceef2', name: 'admin.appearance.solid.fog' },
  { value: '#f3efe9', name: 'admin.appearance.solid.linen' },
];

const GRADIENTS: { value: string; name: string }[] = [
  { value: 'linear-gradient(160deg, #10131b 0%, #1c2333 100%)', name: 'admin.appearance.style.dusk' },
  { value: 'linear-gradient(160deg, #131018 0%, #2a1f33 100%)', name: 'admin.appearance.style.violet' },
  { value: 'linear-gradient(160deg, #0d1512 0%, #162b24 100%)', name: 'admin.appearance.style.forest' },
  { value: 'linear-gradient(160deg, #17110d 0%, #33221a 100%)', name: 'admin.appearance.style.ember' },
  { value: 'radial-gradient(120% 90% at 20% 0%, #1b2433 0%, #0b0d12 70%)', name: 'admin.appearance.style.halo' },
  { value: 'linear-gradient(160deg, #f7f8fa 0%, #e4e8ef 100%)', name: 'admin.appearance.style.overcast' },
];

const NIGHT_MODES: { value: NightMode; label: string; hint: string }[] = [
  { value: 'auto', label: 'admin.appearance.night.auto', hint: 'admin.appearance.night.autoHint' },
  { value: 'day', label: 'admin.appearance.night.day', hint: 'admin.appearance.night.dayHint' },
  { value: 'night', label: 'admin.appearance.night.night', hint: 'admin.appearance.night.nightHint' },
];

const EMPTY: Background = { kind: 'solid', value: '', blur: 0, dim: 0 };

/**
 * The three states of one surface, and which of them this room wants.
 *
 * The user's own framing: "we should be able to enable which modes per endpoint
 * — maybe some we always want dark or light or only night. Or some we want all
 * 3 (bedroom) but only 2 dark and light (office)." The set is the mechanism and
 * its size does the work: one entry pins the board, several and the schedule
 * picks among *those* and never a phase the room has turned off.
 *
 * Nothing wrote this field. The schema has carried it, `resolvePhase` has
 * consulted it, the stylesheet has carried the entire `data-night` board
 * treatment — and with the default stuck at [day, evening] and no way to change
 * it, `night` was unreachable on every board in the house. The whole night tier
 * was dead behind this checkbox not existing.
 */
const PHASE_CHOICES: { value: Phase; label: string; hint: string }[] = [
  { value: 'day', label: 'admin.appearance.phase.day', hint: 'admin.appearance.phase.dayHint' },
  { value: 'evening', label: 'admin.appearance.phase.evening', hint: 'admin.appearance.phase.eveningHint' },
  {
    value: 'night',
    label: 'admin.appearance.phase.night',
    hint: 'admin.appearance.phase.nightHint',
  },
];

const PHASE_ORDER: Phase[] = ['day', 'evening', 'night'];

/**
 * Which phases this board may resolve to.
 *
 * Refuses to empty the set rather than letting it happen and correcting it
 * later: a board with no phases has no appearance at all, and the backend
 * validator would reject the save anyway — much further from the click.
 */
function Phases({
  phases,
  onChange,
}: {
  phases: Phase[];
  onChange: (phases: Phase[]) => void;
}) {
  const current = phases.length ? phases : (['day', 'evening'] as Phase[]);
  const toggle = (phase: Phase) => {
    const next = current.includes(phase)
      ? current.filter((candidate) => candidate !== phase)
      : [...current, phase];
    if (!next.length) return;
    onChange(PHASE_ORDER.filter((candidate) => next.includes(candidate)));
  };

  return (
    <Section
      className="hda-section--pane"
      title={t('admin.appearance.phases.title')}
      hint={
        current.length === 1
          ? t('admin.appearance.phases.pinned')
          : t('admin.appearance.phases.pick')
      }
    >
      <ul className={CHOICES}>
        {PHASE_CHOICES.map((choice) => {
          const on = current.includes(choice.value);
          return (
            <li key={choice.value}>
              <Check
                checked={on}
                onChange={() => toggle(choice.value)}
                label={
                  <>
                    <b>{t(choice.label)}</b>
                    <span className="font-normal text-ink-2"> — {t(choice.hint)}</span>
                  </>
                }
              />
            </li>
          );
        })}
      </ul>
      {current.includes('night') ? null : (
        <p className="m-0 text-xs text-ink-2">
          {t('admin.appearance.phases.noNight')}
        </p>
      )}
    </Section>
  );
}

/**
 * What the night face offers — the part that makes it more than a clock.
 *
 * The model has validated up to four of these since the phase system landed and
 * nothing could write one, so every night face in the house was a bare clock.
 * Four is the cap because it is pressed in the dark by somebody half awake, and
 * a fifth is one nobody finds.
 *
 * Each row is a label and an entity. The action is left as the model's default
 * (`toggle`) rather than exposed here: at 2am the answer to a lamp, a lock and
 * "all off" is the same verb, and a service-call editor on this sheet would be
 * a config file with a border round it. A scene or a script entity covers
 * everything else, and whatever guard that entity carries — a confirmation, a
 * PIN — still applies, because the button runs through the ordinary action path.
 */
function NightButtons({
  buttons,
  onChange,
}: {
  buttons: NightButton[];
  onChange: (buttons: NightButton[]) => void;
}) {
  const patch = (index: number, fields: Partial<NightButton>) =>
    onChange(buttons.map((button, i) => (i === index ? { ...button, ...fields } : button)));

  return (
    <Section
      className="hda-section--pane"
      title={t('admin.appearance.nightFace.title')}
      hint={t('admin.appearance.nightFace.hint')}
    >
      {buttons.length > 0 && (
        <ul className="m-0 grid list-none gap-sm p-0">
          {buttons.map((button, index) => (
            // Index-keyed on purpose: these rows have no identity of their own,
            // and a label somebody is halfway through typing must not be
            // remounted because the row above it changed.
            // eslint-disable-next-line react/no-array-index-key
            <li key={index} className="grid gap-xs border-b border-rule pb-sm">
              <Field label={t('admin.appearance.nightFace.label')}>
                <Input
                  type="text"
                  maxLength={24}
                  value={button.label}
                  placeholder={t('admin.appearance.nightFace.placeholder')}
                  onChange={(event) => patch(index, { label: event.target.value })}
                />
              </Field>
              <EntityPicker
                label={t('admin.appearance.nightFace.doesWhat')}
                value={button.entity_id || null}
                onChange={(entityId) => patch(index, { entity_id: entityId ?? '' })}
                allowClear
              />
              <Button
                size="sm"
                variant="quiet"
                className="justify-self-end"
                onClick={() => onChange(buttons.filter((_, i) => i !== index))}
              >
                {t('admin.appearance.nightFace.remove')}
              </Button>
            </li>
          ))}
        </ul>
      )}
      {buttons.length < 4 ? (
        <div>
          <Button
            size="sm"
            onClick={() => onChange([...buttons, { label: '', entity_id: '', action: {} }])}
          >
            {t('admin.appearance.nightFace.add')}
          </Button>
        </div>
      ) : (
        <p className="m-0 text-xs text-ink-2">
          {t('admin.appearance.nightFace.limit')}
        </p>
      )}
    </Section>
  );
}

/**
 * The band across the top, and what rides in it.
 *
 * The band itself is not a choice: every page gets one. What is a choice is
 * whether this particular surface should have one at all — a floorplan or a
 * photo wall is a single composed image and a strip across the top of it is
 * vandalism — and which scenes are worth a chip. "Every scene in the house" is
 * a menu; the point is the three you actually press.
 */
function ChromeBand({
  chrome,
  onChange,
}: {
  chrome: ChromeConfig;
  onChange: (chrome: ChromeConfig) => void;
}) {
  const scenes = chrome.scenes ?? [];
  return (
    <Section
      className="hda-section--pane"
      title={t('admin.appearance.band.title')}
      hint={chrome.enabled !== false ? t('admin.appearance.band.hint') : undefined}
    >
      <Check
        checked={chrome.enabled !== false}
        onChange={(event) => onChange({ ...chrome, enabled: event.target.checked })}
        label={t('admin.appearance.band.show')}
      />

      {chrome.enabled !== false ? (
        <>
          {scenes.length > 0 && (
            <ul className="m-0 grid list-none gap-sm p-0">
              {scenes.map((entityId, index) => (
                // eslint-disable-next-line react/no-array-index-key
                <li key={index} className="grid gap-xs border-b border-rule pb-sm">
                  <EntityPicker
                    label={t('admin.appearance.band.scene')}
                    value={entityId || null}
                    onChange={(next) =>
                      onChange({
                        ...chrome,
                        scenes: scenes.map((current, i) => (i === index ? (next ?? '') : current)),
                      })
                    }
                    allowClear
                  />
                  <Button
                    size="sm"
                    variant="quiet"
                    className="justify-self-end"
                    onClick={() =>
                      onChange({ ...chrome, scenes: scenes.filter((_, i) => i !== index) })
                    }
                  >
                    {t('admin.appearance.band.remove')}
                  </Button>
                </li>
              ))}
            </ul>
          )}
          {scenes.length < 8 ? (
            <div>
              <Button
                size="sm"
                onClick={() => onChange({ ...chrome, scenes: [...scenes, ''] })}
              >
                {t('admin.appearance.band.add')}
              </Button>
            </div>
          ) : null}
        </>
      ) : null}
    </Section>
  );
}

/**
 * The now-playing bar's per-board settings, and the phase's light sensor.
 *
 * All four have been in the schema and none of them reachable. The dock ones
 * were asked for directly — "is there a good way where the media thing at the
 * bottom only shows if media is playing?", "how do we pick which speakers" —
 * and both answers are defensible per room, which is exactly why they are
 * settings rather than a judgment in the runtime.
 */
function RoomSettings({
  dashboard,
  onChange,
}: {
  dashboard: Dashboard;
  onChange: (patch: Partial<Dashboard>) => void;
}) {
  return (
    <Section className="hda-section--pane" title={t('admin.appearance.room.title')}>
      <Check
        checked={dashboard.dock_enabled !== false}
        onChange={(event) => onChange({ dock_enabled: event.target.checked })}
        label={t('admin.appearance.room.nowPlaying')}
      />

      {dashboard.dock_enabled !== false ? (
        <Check
          checked={dashboard.dock_while_paused !== false}
          onChange={(event) => onChange({ dock_while_paused: event.target.checked })}
          label={
            <>
              {t('admin.appearance.room.keepPaused')}
              <span className="font-normal text-ink-2">
                {' '}
                {t('admin.appearance.room.keepPausedHint')}
              </span>
            </>
          }
        />
      ) : null}

      <Check
        checked={dashboard.calendar_edits === true}
        onChange={(event) => onChange({ calendar_edits: event.target.checked })}
        label={
          <>
            {t('admin.appearance.room.calendarEdits')}
            <span className="font-normal text-ink-2">
              {' '}
              {t('admin.appearance.room.calendarEditsHint')}
            </span>
          </>
        }
      />

      <div className="grid gap-2xs">
        <EntityListPicker
          label={t('admin.board.calendarHidden')}
          value={dashboard.calendar_hidden ?? []}
          domains={['calendar']}
          onChange={(calendar_hidden) => onChange({ calendar_hidden })}
        />
        <p className="m-0 text-xs text-ink-2">{t('admin.board.calendarHiddenHint')}</p>
      </div>

      <EntityPicker
        label={t('admin.appearance.room.lightSensor')}
        value={dashboard.ambient_light_entity || null}
        onChange={(entityId) => onChange({ ambient_light_entity: entityId })}
        domains={['sensor']}
        allowClear
      />
      <p className="m-0 text-xs text-ink-2">
        {t('admin.appearance.room.lightSensorHint')}
      </p>
    </Section>
  );
}

/** What a background looks like, as a CSS value for a preview box. */
export function previewStyle(background: Background): React.CSSProperties {
  if (!background.value) return { background: 'var(--color-paper-3)' };
  if (background.kind === 'image') {
    return {
      backgroundImage: `url("${background.value}")`,
      backgroundSize: 'cover',
      backgroundPosition: 'center',
    };
  }
  if (background.kind === 'camera' || background.kind === 'album') return { background: 'var(--color-paper-3)' };
  return { background: background.value };
}

function Swatches({
  options,
  kind,
  background,
  onPick,
}: {
  options: { value: string; name: string }[];
  kind: Background['kind'];
  background: Background;
  onPick: (patch: Partial<Background>) => void;
}) {
  return (
    <ul className="m-0 grid list-none grid-cols-4 gap-xs p-0">
      {options.map((option) => {
        const current = background.kind === kind && background.value === option.value;
        return (
          <li key={option.value}>
            <button
              type="button"
              className={`${SWATCH}${current ? ` ${SWATCH_CURRENT}` : ''}`}
              // The swatch *is* the stored value; painting it any other way
              // would be a picker that lies about what it picks.
              style={{ background: option.value }}
              aria-pressed={current}
              title={t(option.name)}
              onClick={() => onPick({ kind, value: option.value })}
            >
              <span className="relative justify-self-stretch truncate bg-[color-mix(in_srgb,var(--color-paper-2)_82%,transparent)] px-2xs py-0.5 text-center text-(length:--text-cap) font-semibold text-ink">{t(option.name)}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/** How often the photo changes, in minutes: '' follows the screensaver, 0 never. */
export const ROTATE_CHOICES: [string, string][] = [
  ['', 'admin.appearance.rotate.screensaver'],
  ['5', 'admin.appearance.rotate.m5'],
  ['10', 'admin.appearance.rotate.m10'],
  ['15', 'admin.appearance.rotate.m15'],
  ['30', 'admin.appearance.rotate.m30'],
  ['60', 'admin.appearance.rotate.h1'],
  ['120', 'admin.appearance.rotate.h2'],
  ['240', 'admin.appearance.rotate.h4'],
  ['1440', 'admin.appearance.rotate.daily'],
  ['0', 'admin.appearance.rotate.never'],
];

/** The board shows each screen's screensaver photos: one photo list for every
 *  screen, kept in Screensavers and Pictures rather than per board. How often
 *  the photo changes is the board's (`rotate_minutes`). */
function Photos({ background, onPick }: { background: Background; onPick: (patch: Partial<Background>) => void }) {
  const current = background.kind === 'album';
  const rotateId = useId();
  const rotate = background.rotate_minutes ?? null;
  const rotateValue = rotate === null ? '' : String(rotate);
  // A pace set some other way (the API) still shows as itself.
  const choices = ROTATE_CHOICES.some(([value]) => value === rotateValue)
    ? ROTATE_CHOICES
    : [...ROTATE_CHOICES, [rotateValue, t('admin.appearance.rotate.minutes', { minutes: rotateValue })] as [string, string]];
  return (
    <div className="hda-stack">
      <p className="m-0 text-xs text-ink-2">
        {t('admin.appearance.photos.intro')}
      </p>
      <div>
        <button
          type="button"
          className={`${SWATCH}${current ? ` ${SWATCH_CURRENT}` : ''}`}
          aria-pressed={current}
          onClick={() => onPick({ kind: 'album', value: 'screensaver' })}
        >
          {current ? t('admin.appearance.photos.showing') : t('admin.appearance.photos.use')}
        </button>
      </div>
      {current ? (
        <Field label={t('admin.appearance.photos.change')} htmlFor={rotateId} hint={t('admin.appearance.photos.changeHint')}>
          <Select
            id={rotateId}
            value={rotateValue}
            onChange={(event) => onPick({ rotate_minutes: event.target.value === '' ? null : Number(event.target.value) })}
          >
            {choices.map(([value, label]) => <option key={value} value={value}>{label.startsWith('admin.appearance.') ? t(label) : label}</option>)}
          </Select>
        </Field>
      ) : null}
    </div>
  );
}

export function Editor({
  background,
  onChange,
}: {
  background: Background;
  onChange: (next: Background) => void;
}) {
  const patch = (fields: Partial<Background>) => onChange({ ...background, ...fields });
  // Which tab is open follows the background itself, so reopening this lands on
  // what is actually set rather than on the first tab every time.
  const [tab, setTab] = useState<Background['kind']>(background.kind);
  const blurId = useId();
  const dimId = useId();

  return (
    <div className="grid gap-sm">
      <div className="relative grid h-22 place-items-center overflow-hidden rounded-(--radius-sm) border border-rule" style={previewStyle(background)}>
        {background.dim > 0 ? (
          <span className="absolute inset-0 bg-ink" style={{ opacity: background.dim / 100 }} />
        ) : null}
        <span className="relative rounded-(--radius-chip) border border-rule bg-paper-2 px-sm py-xs text-xs font-semibold text-ink">{t('admin.appearance.editor.sample')}</span>
      </div>

      <div className="hda-segmented" role="group" aria-label={t('admin.appearance.editor.kind')}>
        {(['solid', 'gradient', 'album'] as const).map((option) => (
          <button
            key={option}
            type="button"
            aria-pressed={tab === option}
            onClick={() => setTab(option)}
          >
            {option === 'solid' ? t('admin.appearance.editor.color') : option === 'gradient' ? t('admin.appearance.editor.style') : t('admin.appearance.editor.photos')}
          </button>
        ))}
      </div>

      {tab === 'solid' ? (
        <Swatches options={SOLIDS} kind="solid" background={background} onPick={patch} />
      ) : null}
      {tab === 'gradient' ? (
        <Swatches options={GRADIENTS} kind="gradient" background={background} onPick={patch} />
      ) : null}
      {tab === 'album' ? <Photos background={background} onPick={patch} /> : null}

      <div className="grid gap-xs">
        <Field
          label={t('admin.appearance.editor.blur')}
          htmlFor={blurId}
          // Blur exists so a photograph can sit behind text and still let the
          // text be read. It is a legibility control, not an effect.
          hint={t('admin.appearance.editor.blurHint')}
        >
          <input
            id={blurId}
            className="my-2xs w-full cursor-pointer accent-accent focus-visible:rounded-(--radius-pill) focus-visible:[box-shadow:var(--ring-offset)] focus-visible:outline-none"
            type="range"
            min={0}
            max={100}
            value={background.blur}
            onChange={(event) => patch({ blur: Number(event.target.value) })}
          />
        </Field>
        <Field label={t('admin.appearance.editor.dim')} htmlFor={dimId} hint={t('admin.appearance.editor.dimHint')}>
          <input
            id={dimId}
            className="my-2xs w-full cursor-pointer accent-accent focus-visible:rounded-(--radius-pill) focus-visible:[box-shadow:var(--ring-offset)] focus-visible:outline-none"
            type="range"
            min={0}
            max={100}
            value={background.dim}
            onChange={(event) => patch({ dim: Number(event.target.value) })}
          />
        </Field>
      </div>

      {background.value ? (
        <div>
          <Button size="sm" variant="quiet" onClick={() => onChange({ ...EMPTY })}>
            {t('admin.appearance.editor.clear')}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

/**
 * Which alerts this dashboard shows.
 *
 * Nothing ticked means *all* of them, said out loud in the hint rather than
 * left to be inferred. The same shape read the other way once — as "these zero
 * people" — and every unconfigured dashboard silently stopped saying who was
 * home, which nobody noticed because an empty block looks like a quiet house.
 */
function AlertChoice({
  ambient,
  onChange,
}: {
  ambient: Ambient;
  onChange: (ambient: Ambient) => void;
}) {
  const [rules, setRules] = useState<AlertRule[]>([]);
  const [rulesError, setRulesError] = useState<string | null>(null);

  useEffect(() => {
    api.listAlerts().then((body) => setRules(body.alerts)).catch((cause: Error) => setRulesError(cause.message));
  }, []);

  const chosen = ambient.alert_rules ?? [];
  const toggle = (id: string) => {
    const next = chosen.includes(id) ? chosen.filter((r) => r !== id) : [...chosen, id];
    onChange({ ...ambient, alert_rules: next });
  };

  return (
    <Section
      className="hda-section--pane"
      title={t('admin.appearance.alerts.title')}
      hint={
        ambient.alerts !== false
          ? chosen.length === 0
            ? t('admin.appearance.alerts.hintAll')
            : t('admin.appearance.alerts.hintSome', { count: chosen.length, total: rules.length })
          : undefined
      }
    >
      <Check
        checked={ambient.alerts !== false}
        onChange={(event) => onChange({ ...ambient, alerts: event.target.checked })}
        label={t('admin.appearance.alerts.show')}
      />

      {ambient.alerts !== false ? (
        <ul className={CHOICES}>
          {rules.map((rule) => (
            <li key={rule.id}>
              <Check
                checked={chosen.includes(rule.id)}
                onChange={() => toggle(rule.id)}
                label={rule.name}
              />
            </li>
          ))}
          {/* Ticked here but not in the list (deleted, or the list could not be
              read): still shown, so it can be unticked. */}
          {chosen.filter((id) => !rules.some((rule) => rule.id === id)).map((id) => (
            <li key={id}>
              <Check checked onChange={() => toggle(id)} label={t('admin.appearance.alerts.notFound', { id })} />
            </li>
          ))}
          {rulesError ? (
            <li className="m-0 text-xs text-alert">{t('admin.appearance.rulesFailed', { error: rulesError })}</li>
          ) : rules.length === 0 ? (
            <li className="m-0 text-xs text-ink-2">{t('admin.appearance.alerts.none')}</li>
          ) : null}
        </ul>
      ) : null}
    </Section>
  );
}

export function Appearance({
  dashboard,
  onChange,
  onClose,
}: {
  dashboard: Dashboard;
  onChange: (patch: Partial<Dashboard>) => void;
  /** A Done button, for a host that shows this beside something else. */
  onClose?: () => void;
}) {
  const nightModeName = useId();


  const background = dashboard.background ?? EMPTY;
  const night = background.night_variant ?? null;
  // One `ambient` for every section that edits it. Read separately, two
  // sections would each spread a stale copy and whichever saved last would
  // silently drop the other's edit.
  const ambient: Ambient = dashboard.ambient ?? { people: [], alerts: true, alert_rules: [] };

  return (
    <div className="hda-pane grid min-w-0 content-start p-md">
      <header className="flex items-start justify-between gap-sm pb-md [&_.hda-h2]:text-md">
        <div>
          <h2 className="hda-h2">{t('admin.appearance.head.title')}</h2>
          <p className="mt-3xs mb-0 text-xs text-ink-2">{t('admin.appearance.head.hint')}</p>
        </div>
        {onClose ? (
          <Button size="sm" onClick={onClose}>
            {t('admin.appearance.head.done')}
          </Button>
        ) : null}
      </header>

      <Section className="hda-section--pane" title={t('admin.appearance.dayNight.title')}>
        <ul className={CHOICES} role="radiogroup" aria-label={t('admin.appearance.dayNight.title')}>
          {NIGHT_MODES.map((mode) => {
            const current = (dashboard.night_mode ?? 'auto') === mode.value;
            return (
              <li key={mode.value}>
                <label className="hda-check [&_input]:mt-0.5 [&_input]:mb-0 [&_input]:size-4 [&_input]:flex-none [&_input]:cursor-pointer [&_input]:accent-accent [&_input:focus-visible]:rounded-full [&_input:focus-visible]:[box-shadow:var(--ring-offset)] [&_input:focus-visible]:outline-none">
                  <input
                    type="radio"
                    name={nightModeName}
                    checked={current}
                    onChange={() => onChange({ night_mode: mode.value })}
                  />
                  <span>
                    <b>{t(mode.label)}</b>
                    <span className="font-normal text-ink-2"> — {t(mode.hint)}</span>
                  </span>
                </label>
              </li>
            );
          })}
        </ul>
      </Section>

      <Phases
        phases={dashboard.phases ?? ['day', 'evening']}
        onChange={(phases) => onChange({ phases })}
      />

      {/* Only where the board can actually reach night. Offering a night face
          on a board that has turned the phase off would be authoring a screen
          that can never appear — which is the shape of the bug this whole
          section exists to close, in miniature. */}
      {(dashboard.phases ?? ['day', 'evening']).includes('night') ? (
        <NightButtons
          buttons={ambient.night_buttons ?? []}
          onChange={(night_buttons) => onChange({ ambient: { ...ambient, night_buttons } })}
        />
      ) : null}

      <ChromeBand
        chrome={dashboard.chrome ?? {}}
        onChange={(chrome) => onChange({ chrome })}
      />

      <RoomSettings dashboard={dashboard} onChange={onChange} />

      <AlertChoice
        ambient={ambient}
        onChange={(next) => onChange({ ambient: next })}
      />

      {/* The audience table (#75) lives on this sheet because it is a fact
          about the dashboard record, and this sheet is where the record's
          non-layout facts are edited — same save, same publish. */}
      <PresenceRules dashboard={dashboard} onChange={onChange} />

      <Section className="hda-section--pane" title={t('admin.appearance.background.title')}>
        <Editor
          background={background}
          onChange={(next) => onChange({ background: { ...next, night_variant: night } })}
        />
      </Section>

      <Section className="hda-section--pane" title={t('admin.appearance.afterDark.title')}>
        <Check
          checked={night !== null}
          onChange={(event) =>
            onChange({
              background: {
                ...background,
                // Seeded from the day background rather than from nothing, so
                // turning this on shows the picture you already chose and the
                // only decision left is how much darker it should be.
                night_variant: event.target.checked
                  ? { ...background, dim: Math.max(background.dim, 45), night_variant: null }
                  : null,
              },
            })
          }
          label={t('admin.appearance.afterDark.use')}
        />

        {night ? (
          <Editor
            background={night}
              onChange={(next) =>
              onChange({
                background: { ...background, night_variant: { ...next, night_variant: null } },
              })
            }
          />
        ) : null}
      </Section>
    </div>
  );
}
