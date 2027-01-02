/**
 * The window's sheets for one thing at a time (Phase 5, Direction B).
 *
 * The window used to hand anything it had no sheet for to the classic
 * full-screen detail (`openMoreInfo`): a light's color, the climate, the fan,
 * a timer, a TV, the locks — and a camera tile jumped to the old Cameras page.
 * Each of those cut in over a black frame in a different design, which is the
 * flash the household kept seeing. Every one of them has its own sheet here,
 * in the window's language, opened in place over the picture; nothing the
 * window shows leaves it.
 *
 * A builder takes the live context and returns
 *   { title, icon, sections: [Node], paint(states), destroy?() }
 * and the window wraps it in its sheet frame (window-parts.js `sheetFrame`).
 * Painters write only what changed (setText, class toggles): a sheet is under
 * a finger, and a node pulled out mid-tap is a tap lost (window.js `changed`).
 */

import { el, setText } from '../core/dom.js';
import { brightnessToPercent, friendlyName, isolate } from '../core/format.js';
import { playerPhase } from '../core/playing.js';
import { dimTarget, gestureTargets } from '../core/levels.js';
import { rangeOf, rangeServiceData, rangeText, stepRange } from '../core/setpoints.js';
import { createSlider } from '../core/slider.js';
import { createRemote } from './window-media.js';
import { HVAC_WORDS, chip, chips, hasNumber, label, optimistic, roomReadingOf, row, rowLevel, rowName, rows, section, sheetNote, stateWords, switchButton } from './window-parts.js';
import { refusalWords } from '../core/access.js';
import { featureOn } from '../core/features.js';
import { formatLocale, t } from '../core/i18n.js';
import { sheetsWords } from './window-sheets-words.js';
import { bigValue, clockText, contactName, isDoorCover, remainingSeconds, setPointText } from './window-sheet-values.js';

// The start-up pieces, where they always were for whoever reads them from here.
export { bigValue, clockText, contactName, isDoorCover, remainingSeconds, setPointText };
export { cameraSheet, posterWhenDecoded } from './window-camera-sheet.js';
export { roomSheets } from './window-room-sheets.js';
/** This chunk's words in the screen's language (window-sheets-words.js): `sheetsPart` waits for them. */
export const words = sheetsWords;

const call = (live, domain, service, entityId, serviceData = {}) =>
  live.callService?.(domain, service, { target: { entity_id: entityId }, serviceData });

/** A labeled on/off switch row. */
function switchRow(text, onToggle, isOn = () => false) {
  const hold = optimistic();
  let repaint = () => {};
  const sw = switchButton(text, () => {
    // From what the switch shows: a second tap before HA answers undoes the first.
    hold.press(!hold.shown(isOn()));
    repaint();
    onToggle();
  });
  const level = rowLevel();
  return {
    row: row([rowName(text), level, sw], ['hd-win__row--solo']),
    sw,
    level,
    hold,
    onRepaint(fn) { repaint = fn; },
  };
}

function slider(text, extraClass, onCommit, { min = 0, max = 100, step = 1 } = {}) {
  const s = createSlider({ value: min, min, max, step, label: text, onCommit });
  s.root.classList.add('hd-win__master', extraClass);
  return s;
}

// The light sheet's color swatches: a catalog id (`window.sheet.swatch.<name>`) and the hue/saturation.
const SWATCHES = [
  ['warm', [30, 70]], ['peach', [20, 55]], ['red', [0, 100]], ['orange', [28, 100]],
  ['green', [120, 80]], ['teal', [175, 80]], ['blue', [220, 90]], ['purple', [275, 80]], ['pink', [320, 70]],
];

/* --- one light: its switch, level, white and color ---------------------- */
export function lightSheet(live, id) {
  const st = () => live.states?.[id];
  const modes = st()?.attributes?.supported_color_modes ?? [];
  const toggle = switchRow(t('window.state.on'), () => call(live, 'light', 'toggle', id), () => st()?.state === 'on');
  const targets = gestureTargets(() => dimTarget(id, live.states));
  const level = slider(t('window.sheet.brightness'), 'hd-win__master--light', (v) => call(live, 'light', 'turn_on', targets(), { brightness_pct: v }), { min: 1 });
  const children = [toggle.row, level.root];
  let white = null;
  if (modes.includes('color_temp')) {
    const a = st()?.attributes ?? {};
    const min = a.min_color_temp_kelvin ?? 2000;
    const max = a.max_color_temp_kelvin ?? 6500;
    white = slider(t('window.sheet.white'), 'hd-win__master--white', (v) => call(live, 'light', 'turn_on', id, { color_temp_kelvin: v }), { min, max, step: 50 });
    children.push(label(t('window.sheet.white')), white.root);
  }
  if (modes.some((m) => ['hs', 'xy', 'rgb', 'rgbw', 'rgbww'].includes(m))) {
    children.push(label(t('window.sheet.color')), el('div', {
      class: 'hd-win__swatches',
      children: SWATCHES.map(([name, hs]) => el('button', {
        class: 'hd-win__swatch',
        attrs: { type: 'button', 'aria-label': t(`window.sheet.swatch.${name}`), 'data-control': '' },
        style: { background: `hsl(${hs[0]} ${Math.max(45, hs[1])}% 60%)` },
        on: { click: () => call(live, 'light', 'turn_on', id, { hs_color: hs }) },
      })),
    }));
  }
  const built = {
    title: friendlyName(st(), {}, id),
    icon: 'light',
    sections: children,
    paint(states) {
      const s = states?.[id];
      const real = s?.state === 'on';
      const on = toggle.hold.shown(real);
      toggle.sw.classList.toggle('is-on', on);
      setText(toggle.level, on ? (real ? `${brightnessToPercent(s.attributes?.brightness) || 100}%` : t('window.state.on')) : t('window.state.off'));
      if (real === on) level.setValue(on ? brightnessToPercent(s.attributes?.brightness) || 100 : 0);
      if (white && s?.attributes?.color_temp_kelvin) white.setValue(s.attributes.color_temp_kelvin);
    },
  };
  toggle?.onRepaint(() => built.paint(live.states));
  return built;
}

/* --- climate: the set point, big, with a step either side ------------------ */
const HVAC_LABEL = HVAC_WORDS;

/** The heating schedule's pieces in the window's chips (detail/heating.js `kit`, #398). */
const SCHEDULE_KIT = {
  section: (title, children) => section({ title, children }),
  choice(groupLabel, options, current, onPick) {
    const group = chips(options.map(([value, words]) => {
      const node = chip(words, () => onPick(value), { solid: value === current });
      node.setAttribute('aria-pressed', value === current ? 'true' : 'false');
      return node;
    }));
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', groupLabel);
    return group;
  },
  step: (glyph, stepLabel, onPress) => chip(glyph, onPress, { label: stepLabel }),
  action: (words, onPress, primary = false, actionLabel = null) => chip(words, onPress, { solid: primary, label: actionLabel }),
};

export function climateSheet(live, id, { reading = [] } = {}) {
  const st = () => live.states?.[id];
  const big = bigValue();
  const stepOf = () => Number(st()?.attributes?.target_temp_step) || 1;
  // The set point and the mode answer the finger, not the round trip (0.5-0.7 s
  // to Home Assistant and back read as a missed tap; uicrawl, 2026-10-29).
  let wanted = null;
  let wantedMode = null;
  let built = null;
  // A heat/cool unit's two set points: which one the steps move ('low' heat to,
  // 'high' cool to), chosen by the chips under the number.
  let side = 'low';
  let wantedRange = null;
  const nudgeRange = (dir, a, range) => {
    const from = wantedRange?.until > Date.now() ? wantedRange.value : range;
    const next = stepRange(from, side, dir, stepOf(), a);
    wantedRange = { value: next, until: Date.now() + 4000 };
    built?.paint(live.states);
    call(live, 'climate', 'set_temperature', id, rangeServiceData(next));
  };
  const sides = chips([]);
  const nudge = (dir) => {
    const a = st()?.attributes ?? {};
    const range = rangeOf(a);
    if (range) {
      nudgeRange(dir, a, range);
      return;
    }
    // Only a single set point steps: Number(null) is 0, and a range unit or one just
    // switched on (no set point yet) stepped to its minimum (review, 2026-10-29).
    const from = wanted?.until > Date.now() ? wanted.value : a.temperature;
    if (!hasNumber(from)) return;
    const current = Number(from);
    const next = Math.min(Number(a.max_temp ?? 90), Math.max(Number(a.min_temp ?? 45), current + dir * stepOf()));
    wanted = { value: next, until: Date.now() + 4000 };
    built?.paint(live.states);
    call(live, 'climate', 'set_temperature', id, { temperature: next });
  };
  const stepper = el('div', {
    class: 'hd-win__stepper',
    children: [chip('−', () => nudge(-1), { label: t('window.climate.cooler') }), big.root, chip('+', () => nudge(1), { label: t('window.climate.warmer') })],
  });
  const modes = chips([]);
  let drawnModes = null;
  // The weekly schedule (#398): its code only in a house that turned it on, drawn
  // once the server says this screen shows it; the paint below never touches it.
  const schedule = el('div', { class: 'hd-win__schedule' });
  if (featureOn('heating_schedule')) {
    import('../detail/heating.js')
      .then((module) => module.mountHeatingSchedule(schedule, id, { kit: SCHEDULE_KIT }))
      .catch(() => {});
  }
  built = {
    title: friendlyName(st(), {}, id),
    icon: 'climate',
    sections: [stepper, sides, label(t('window.climate.mode')), modes, schedule],
    paint(states) {
      const s = states?.[id];
      const a = s?.attributes ?? {};
      if (wanted && (Date.now() > wanted.until || Number(a.temperature) === wanted.value)) wanted = null;
      if (wantedMode && (Date.now() > wantedMode.until || [s?.state].includes(wantedMode.value))) wantedMode = null;
      const mode = String(wantedMode?.value ?? s?.state ?? '');
      const off = mode === 'off';
      const single = hasNumber(wanted?.value ?? a.temperature);
      const range = rangeOf(a);
      if (wantedRange && Date.now() > wantedRange.until) wantedRange = null;
      // Off has no set point: the unit reads Off. The steps work a single set point
      // or a heat/cool range (the side chips pick which end); a unit not yet
      // reporting one waits.
      setText(big.value, off ? t('window.state.off') : wanted ? `${Math.round(wanted.value)}°`
        : wantedRange ? rangeText(wantedRange.value) : setPointText(a) ?? '—');
      stepper.querySelectorAll('.hd-win__chip').forEach((c) => { c.disabled = off || !(single || range); });
      sides.hidden = off || !range;
      sides.replaceChildren(...(range ? [['low', t('window.sheet.heatTo')], ['high', t('window.sheet.coolTo')]] : []).map(([key, word]) =>
        chip(word, () => { side = key; built.paint(live.states); }, { solid: side === key })));
      // With a room sensor: what it is here first, then the thermostat's own reading.
      const here = reading.length ? roomReadingOf(reading.map((r) => states?.[r])) : null;
      setText(big.caption, [
        here === null ? '' : t('window.climate.here', { temp: here }),
        hasNumber(a.current_temperature) ? t(here === null ? 'window.climate.now' : 'window.climate.thermostat', { temp: Math.round(a.current_temperature) }) : '',
        off || !a.hvac_action ? '' : stateWords(a.hvac_action)].filter(Boolean).join(' · '));
      const sig = JSON.stringify([a.hvac_modes, mode]);
      if (sig !== drawnModes) {
        drawnModes = sig;
        // A climate entity's state is its HVAC mode.
        modes.replaceChildren(...(a.hvac_modes ?? []).map((m) =>
          chip(HVAC_LABEL[m] ?? m.replace(/_/g, ' '), () => {
            wantedMode = { value: m, until: Date.now() + 4000 };
            built.paint(live.states);
            call(live, 'climate', 'set_hvac_mode', id, { hvac_mode: m });
          }, { solid: mode === m })));
      }
    },
  };
  return built;
}

/* --- fan: on/off and speed ---------------------------------------------------- */
export function fanSheet(live, id) {
  const st = () => live.states?.[id];
  const toggle = switchRow(t('window.state.on'), () => call(live, 'fan', 'toggle', id), () => st()?.state === 'on');
  const a = st()?.attributes ?? {};
  // A fan that reports a percentage gets the slider; one whose speeds are presets
  // only ("1".."6", percentage null: the bedroom fan) gets those as buttons. Its
  // slider sat empty while the fan ran at speed 2 (2026-10-28).
  const hasPercent = a.percentage !== null && a.percentage !== undefined;
  const presets = Array.isArray(a.preset_modes) ? a.preset_modes : [];
  const step = Number(a.percentage_step) || 1;
  const speed = hasPercent
    ? slider(t('window.sheet.speed'), 'hd-win__master--white', (v) => call(live, 'fan', 'set_percentage', id, { percentage: v }), { min: 0, max: 100, step })
    : null;
  const presetLabel = (p) => (/^\d+$/.test(p) ? p : p.charAt(0).toUpperCase() + p.slice(1).replace(/_/g, ' '));
  const presetChips = presets.map((p) => {
    const b = chip(presetLabel(p), () => call(live, 'fan', 'set_preset_mode', id, { preset_mode: p }));
    b.dataset.preset = p;
    return b;
  });
  const sections = [toggle.row];
  if (speed || presetChips.length) sections.push(label(t('window.sheet.speed')));
  if (speed) sections.push(speed.root);
  if (presetChips.length) sections.push(chips(presetChips));
  const built = {
    title: friendlyName(st(), {}, id),
    icon: 'fan',
    sections,
    paint(states) {
      const s = states?.[id];
      const on = toggle.hold.shown(s?.state === 'on');
      toggle.sw.classList.toggle('is-on', on);
      const pct = Number(s?.attributes?.percentage) || 0;
      const preset = s?.attributes?.preset_mode;
      setText(toggle.level, on ? (pct ? `${pct}%` : preset ? t('window.tile.speed', { step: presetLabel(preset) }) : t('window.state.on')) : t('window.state.off'));
      speed?.setValue(on ? pct : 0);
      for (const b of presetChips) b.classList.toggle('is-solid', on && b.dataset.preset === preset);
    },
  };
  toggle?.onRepaint(() => built.paint(live.states));
  return built;
}

/* --- a timer: a live countdown, quick starts, pause, cancel ------------------ */
export function timerSheet(live, id) {
  const st = () => live.states?.[id];
  const big = bigValue();
  const start = (minutes) => call(live, 'timer', 'start', id, { duration: `00:${String(minutes).padStart(2, '0')}:00` });
  const quick = chips([1, 3, 5, 10, 15, 30].map((m) => chip(t('timers.minutes', { count: m }), () => start(m))));
  const pause = chip(t('window.timer.pause'), () => call(live, 'timer', 'pause', id));
  const resume = chip(t('window.timer.resume'), () => call(live, 'timer', 'start', id), { solid: true });
  const cancel = chip(t('window.timer.cancel'), () => call(live, 'timer', 'cancel', id));
  const controls = chips([pause, resume, cancel]);
  const tick = setInterval(() => paint(live.states), 1000);
  function paint(states) {
    const s = states?.[id];
    const phase = s?.state ?? 'idle';
    setText(big.value, phase === 'idle' ? t('window.tile.ready') : clockText(remainingSeconds(s)));
    setText(big.caption, phase === 'active' ? t('window.timer.running') : phase === 'paused' ? t('window.state.paused') : t('window.sheet.startOne'));
    pause.hidden = phase !== 'active';
    resume.hidden = phase !== 'paused';
    cancel.hidden = phase === 'idle';
  }
  return {
    title: friendlyName(st(), {}, id),
    icon: 'timer',
    sections: [big.root, controls, label(t('window.timer.start')), quick],
    paint,
    destroy: () => clearInterval(tick),
  };
}

/* --- a TV: power, input, volume, and its room's remote ------------------------ */

/** What an app is called on a screen: never a package id ("app.homeframe.tv"). */
export function appLabel(app) {
  if (!app) return '';
  if (/homeframe/i.test(app)) return t('window.media.home');
  if (!/^[a-z0-9_]+(\.[a-z0-9_]+)+$/i.test(app)) return app;
  const generic = new Set(['com', 'org', 'net', 'io', 'tv', 'android', 'app', 'apps', 'mobile', 'google', 'amazon']);
  const word = app.split('.').find((part) => !generic.has(part.toLowerCase()) && part.length > 2) ?? '';
  return word ? word.charAt(0).toUpperCase() + word.slice(1) : '';
}
export function tvSheet(live, id, { room = null } = {}) {
  const st = () => live.states?.[id];
  const big = bigValue();
  const power = chip(t('window.sheet.turnOn'), () => call(live, 'media_player', isOff() ? 'turn_on' : 'turn_off', id), { solid: true });
  const sources = chips([]);
  let drawnSources = null;
  const remote = room ? createRemote(live, room, null) : null;
  const volume = chips([
    label(t('window.remote.volume')),
    chip('−', () => call(live, 'media_player', 'volume_down', id), { label: t('window.remote.quieter') }),
    chip('+', () => call(live, 'media_player', 'volume_up', id), { label: t('window.remote.louder') }),
  ], 'hd-win__tv-volume');
  /* One answer to "is it on, what is on": the TV box's own when it can say
   * (asleep, home screen, the app), else Home Assistant's. The sheet said Off on
   * one side and On on the other, and its left column was a lone status with
   * the remote crammed beside it (desk, 2026-10-28). Now: what is on and what
   * to put on (power, volume, apps) on the left; the remote's keys on the right. */
  const box = () => remote?.last ?? null;
  function isOff() {
    const b = box();
    if (b) return !b.online || b.asleep;
    const s = st();
    return !s || s.state === 'off' || s.state === 'unavailable';
  }
  function paint(states) {
    const s = states?.[id];
    const a = s?.attributes ?? {};
    const b = box();
    const off = isOff();
    const showing = b && !off
      ? (b.screensaver ? t('window.media.photos') : b.home ? t('window.media.home') : b.foreground_label || t('window.state.on'))
      : (a.media_title || appLabel(a.app_name || a.app_id) || a.source || t('window.state.on'));
    setText(big.value, off ? t('window.state.off') : isolate(showing));
    setText(big.caption, off ? '' : [playerPhase(s) === 'playing' ? t('window.state.playing') : playerPhase(s) === 'paused' ? t('window.state.paused') : '', isolate(a.source)].filter(Boolean).join(' · '));
    setText(power.querySelector('span'), t(off ? 'window.sheet.turnOn' : 'window.sheet.turnOff'));
    const sig = JSON.stringify([off, a.source_list, a.source]);
    if (sig !== drawnSources) {
      drawnSources = sig;
      // A TV with the box's app buttons does not also list HA's inputs.
      sources.replaceChildren(...(off || remote ? [] : (a.source_list ?? []).slice(0, 6).map((src) =>
        chip(src, () => call(live, 'media_player', 'select_source', id, { source: src }), { solid: src === a.source }))));
    }
  }
  const refresh = () => remote?.refresh().then(() => paint(live.states));
  refresh();
  const poll = remote ? setInterval(refresh, 10_000) : null;
  const keys = remote
    ? el('section', { class: 'hd-win__tv-keys', children: [remote.parts.pad, remote.parts.nav] })
    : null;
  // A room's TV is that room's TV ("Living room TV"), not its box's name ("Living Room ADB").
  const title = room ? t('window.remote.roomTv', { room: room.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()) }) : friendlyName(st(), {}, id);
  const body = [big.root, chips([power]), sources, ...(remote ? [label(t('window.remote.apps')), remote.parts.apps] : []), volume];
  return {
    title,
    icon: 'mediaPlayer',
    split: Boolean(remote),
    // Unsplit, the window's frame titles the sheet: a section of its own here said
    // "LG Living Room TV" twice, one over the other.
    sections: remote ? [section({ title, icon: 'mediaPlayer', children: body }), keys] : body,
    paint,
    destroy: () => clearInterval(poll),
  };
}

/* --- the locks: each one, Lock at a tap, Unlock at two ------------------------ */
/** A door or gate contact: whether it is open. Nothing to press. */
function contactLine(id) {
  const name = rowName();
  const status = rowLevel();
  const line = row([name, status], ['hd-win__row--solo']);
  function paint(states) {
    const s = states?.[id];
    setText(name, contactName(s, id));
    setText(status, s?.state === 'on' ? t('window.state.open') : s?.state === 'off' ? t('window.state.closed') : stateWords(s));
    line.classList.toggle('is-attention', s?.state === 'on');
  }
  return { line, paint };
}

/** `readOnly` (a starter board's `locks.read_only`): each door's status and
 *  nothing to press; the server refuses the commands too (models/dashboard.py).
 *  `ask`: a kid's or a guest's screen (docs/PERMISSIONS.md) says why, calmly. */
export function locksSheet(live, ids, lockouts = [], { readOnly = false, ask = null } = {}) {
  const st = live.states ?? {};
  const lockName = (id) => friendlyName(st[id], {}, id).replace(/ lock$/i, '').toLowerCase();
  // A contact whose door has a lock of the same name rides on that lock's row.
  const contactFor = new Map();
  for (const c of ids.filter((id) => id.startsWith('binary_sensor.'))) {
    const lock = ids.find((id) => id.startsWith('lock.') && lockName(id) === contactName(st[c], c).toLowerCase());
    if (lock) contactFor.set(lock, c);
  }
  const merged = new Set(contactFor.values());
  const lines = ids.filter((id) => !merged.has(id)).map((id) => (id.startsWith('cover.') ? garageLine(live, id, readOnly)
    : id.startsWith('binary_sensor.') ? contactLine(id) : lockLine(live, id, contactFor.get(id), readOnly)));
  if (!readOnly) lines.push(...lockouts.map((id) => lockoutLine(live, id)));
  return {
    // Locks and the garage door: the doors a wall can act on.
    title: t('window.sheet.doors'),
    icon: 'lock',
    sections: [rows(lines.map((r) => r.line)), ...(ask ? [sheetNote(refusalWords({ code: 'not_permitted', reason: ask }))] : [])],
    paint: (states) => lines.forEach((r) => r.paint(states)),
  };
}

function lockLine(live, id, contact = null, readOnly = false) {
  const name = rowName();
  const status = rowLevel();
  let armed = null;
  const act = chip(t('window.sheet.lock'), () => {
    const s = live.states?.[id]?.state;
    if (s === 'unlocked' || s === 'open') {
      call(live, 'lock', 'lock', id);
      return;
    }
    // Unlocking a door from a wall: the second tap within four seconds.
    if (armed) {
      clearTimeout(armed);
      armed = null;
      call(live, 'lock', 'unlock', id);
      return;
    }
    setText(act.querySelector('span'), t('window.sheet.tapUnlock'));
    act.classList.add('is-armed');
    armed = setTimeout(() => { armed = null; act.classList.remove('is-armed'); paint(live.states); }, 4000);
  });
  const line = row(readOnly ? [name, status] : [name, status, act], ['hd-win__row--solo']);
  function paint(states) {
    const s = states?.[id];
    setText(name, friendlyName(s, {}, id).replace(/ lock$/i, ''));
    // The same door's contact, when there is one: "locked · closed" on one row
    // rather than "Front Door  locked" over "Front door  Closed" (2026-10-28).
    const door = contact ? states?.[contact]?.state : null;
    const doorText = door === 'on' ? t('window.sheet.doorOpen') : door === 'off' ? t('window.sheet.doorClosed') : null;
    setText(status, [stateWords(s), doorText].filter(Boolean).join(' · '));
    line.classList.toggle('is-attention', s?.state === 'unlocked' || s?.state === 'open' || s?.state === 'jammed' || door === 'on');
    if (!armed) setText(act.querySelector('span'), s?.state === 'unlocked' || s?.state === 'open' ? t('window.sheet.lock') : t('window.sheet.unlock'));
  }
  return { line, paint };
}

/**
 * A garage opener's lockout (ratgdo "lock remotes"): locked, the car remotes and
 * the wall button do nothing. Under Locks it read "Garage Door  Unlock", a door to
 * unlock (2026-10-28), so the window dropped it, and with it the old boards' way
 * to switch the remotes off. Here it says what it is, and both ways are one tap.
 */
function lockoutLine(live, id) {
  const status = rowLevel();
  const hold = optimistic();
  // The switch is lit while the remotes work, as every other switch is lit when on.
  const known = (s) => s && s.state !== 'unavailable' && s.state !== 'unknown';
  const sw = switchButton(t('window.sheet.garageRemotes'), () => {
    if (!known(live.states?.[id])) return;
    // From what the switch shows, so a quick second tap undoes the first rather than repeating it.
    const working = hold.shown(live.states?.[id]?.state !== 'locked');
    hold.press(!working);
    paint(live.states);
    call(live, 'lock', working ? 'lock' : 'unlock', id);
  });
  const line = row([rowName(t('window.sheet.garageRemotes')), status, sw], ['hd-win__row--solo']);
  function paint(states) {
    const s = states?.[id];
    const working = hold.shown(s?.state !== 'locked');
    setText(status, !known(s) ? '—' : working ? t('window.sheet.remotesWork') : t('window.sheet.lockedOut'));
    sw.classList.toggle('is-on', known(s) && working);
  }
  return { line, paint };
}

/** A garage door opens and closes; opening it from a wall takes a second tap. */
function garageLine(live, id, readOnly = false) {
  const name = rowName();
  const status = rowLevel();
  let armed = null;
  const shut = (s) => s === 'closed' || s === 'closing';
  const act = chip(t('window.sheet.close'), () => {
    const s = live.states?.[id]?.state;
    if (!shut(s)) {
      call(live, 'cover', 'close_cover', id);
      return;
    }
    if (armed) {
      clearTimeout(armed);
      armed = null;
      call(live, 'cover', 'open_cover', id);
      return;
    }
    setText(act.querySelector('span'), t('window.sheet.tapOpen'));
    act.classList.add('is-armed');
    armed = setTimeout(() => { armed = null; act.classList.remove('is-armed'); paint(live.states); }, 4000);
  });
  const line = row(readOnly ? [name, status] : [name, status, act], ['hd-win__row--solo']);
  function paint(states) {
    const s = states?.[id];
    setText(name, friendlyName(s, {}, id).replace(/^garage door garage door$/i, t('window.sheet.garageDoor')));
    setText(status, stateWords(s));
    line.classList.toggle('is-attention', !shut(s?.state) && s?.state !== 'unavailable');
    if (!armed) setText(act.querySelector('span'), shut(s?.state) ? t('window.sheet.open') : t('window.sheet.close'));
  }
  return { line, paint };
}

/* --- one blind: where it is, and the controls to move it ----------------------- */
const COVER_SET_POSITION = 4;
const COVER_STOP = 8;
const COVER_MOVING = new Set(['opening', 'closing']);

/** A blind's own sheet. Reached from a blinds row's name, where it was a read-only
 *  "open since…" card with a thermometer and no way to move the blind (2026-10-28). */
export function coverSheet(live, id) {
  const st = () => live.states?.[id];
  const features = Number(st()?.attributes?.supported_features ?? 0);
  const positioned = Boolean(features & COVER_SET_POSITION) || st()?.attributes?.current_position !== undefined;
  const big = bigValue();
  const level = positioned
    ? slider(t('window.sheet.position'), 'hd-win__master--cover', (v) => call(live, 'cover', 'set_cover_position', id, { position: v }))
    : null;
  const buttons = chips([
    chip(t('window.sheet.open'), () => call(live, 'cover', 'open_cover', id)),
    ...(features & COVER_STOP ? [chip(t('window.sheet.stop'), () => call(live, 'cover', 'stop_cover', id))] : []),
    chip(t('window.sheet.close'), () => call(live, 'cover', 'close_cover', id)),
  ]);
  return {
    title: friendlyName(st(), {}, id).replace(/^(Kitchen|Bedroom|Office|Living Room)\s+/i, ''),
    icon: 'cover',
    sections: [big.root, ...(level ? [level.root] : []), buttons],
    paint(states) {
      const s = states?.[id];
      const pos = s?.attributes?.current_position;
      const moving = COVER_MOVING.has(s?.state);
      setText(big.value, positioned && hasNumber(pos) && !moving ? t('window.sheet.percentOpen', { pos: Math.round(Number(pos)) }) : stateWords(s));
      setText(big.caption, moving ? '' : s?.state === 'closed' ? t('window.state.closed') : '');
      if (level && pos !== undefined) level.setValue(Math.round(Number(pos)));
    },
  };
}

/* --- anything else: what it is, and a switch when it has one ------------------ */
const TOGGLES = new Set(['switch', 'input_boolean', 'light', 'fan', 'automation', 'siren', 'humidifier']);

export function entitySheet(live, id) {
  const st = () => live.states?.[id];
  const domain = id.split('.')[0];
  const big = bigValue();
  const toggle = TOGGLES.has(domain)
    ? switchRow(t('window.state.on'), () => call(live, domain === 'light' ? 'light' : 'homeassistant', 'toggle', id), () => st()?.state === 'on')
    : null;
  const built = {
    title: friendlyName(st(), {}, id),
    icon: 'sensor',
    sections: [big.root, ...(toggle ? [toggle.row] : [])],
    paint(states) {
      const s = states?.[id];
      // A text helper's state is somebody's words.
      setText(big.value, isolate(stateWords(s)));
      setText(big.caption, s?.last_changed ? `since ${new Date(s.last_changed).toLocaleString(formatLocale(), { weekday: 'short', hour: 'numeric', minute: '2-digit' })}` : '');
      if (toggle) toggle.sw.classList.toggle('is-on', toggle.hold.shown(s?.state === 'on'));
    },
  };
  toggle?.onRepaint(() => built.paint(live.states));
  return built;
}

/** The sheet for one entity, by what it is. */
export function sheetFor(live, id, opts = {}) {
  const domain = String(id).split('.')[0];
  if (domain === 'light') return lightSheet(live, id);
  if (domain === 'climate') return climateSheet(live, id, opts);
  if (domain === 'fan') return fanSheet(live, id);
  if (domain === 'timer') return timerSheet(live, id);
  if (domain === 'lock') return locksSheet(live, [id]);
  if (domain === 'media_player') return tvSheet(live, id, opts);
  // A robot vacuum's and the alarm's own sheets are code loaded on demand
  // (window-device-sheets.js): window-open.js opens them, `opts.device` here.
  if ((domain === 'vacuum' || domain === 'alarm_control_panel') && opts.device) {
    return domain === 'vacuum' ? opts.device.vacuumSheet(live, id) : opts.device.alarmSheet(live, id);
  }
  if (domain === 'cover') {
    // A garage door is a door: opened from a wall only at a second tap.
    return isDoorCover(live.states, id) ? locksSheet(live, [id]) : coverSheet(live, id);
  }
  return entitySheet(live, id);
}
