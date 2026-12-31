/**
 * A thermostat's weekly schedule, under its controls on the detail screen (#398).
 *
 * Loaded only when a climate screen opens in a house that turned the heating
 * schedule on (detail/entity.js asks `featureOn('heating_schedule')` first),
 * with its own words (i18n/<tag>/heating.json) and stylesheet: nothing of it
 * is in the start-up bundle (NFR-2), and a house that never turned it on never
 * fetches it. One read when the screen opens (`GET /api/heating/thermostats/<id>`),
 * one write per Save; no polling.
 *
 * What the server says decides what is drawn: off or hidden from this screen
 * (a Kid screen, api/heating.py) draws nothing at all; a profile that may not
 * set the thermostat sees the plan without its buttons. Edits are a draft:
 * the − and + buttons move a change's time by 30 minutes and its temperature
 * by one step of the house's unit, and nothing reaches the server until Save,
 * which asks for a grown-up's PIN when the house locked it. The server checks
 * the PIN and the profile again; the screen only asks.
 */

import sheetUrl from './heating.css?url';
import words from '../i18n/en/heating.json';
import { confirmDialog } from '../core/actions.js';
import { el } from '../core/dom.js';
import { formatTime } from '../core/format.js';
import { formatLocale, loadCatalogs, registerCatalog, registerCatalogLoaders, t } from '../core/i18n.js';
import { lazySheet } from '../core/lazy.js';
import { pinRefusalWords } from '../core/pin-words.js';
import { getJson, sendJson } from '../runtime/api.js';

registerCatalog('en', words);
registerCatalogLoaders(import.meta.glob(['../i18n/*/heating.json', '!../i18n/en/**'], { import: 'default' }));

const DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
const PAIR = ['weekdays', 'weekend'];
/** One press of a change's time. */
export const TIME_STEP_MIN = 30;
const PIN_CODES = new Set(['pin_required', 'pin_wrong', 'pin_locked']);

const path = (entityId) => `/api/heating/thermostats/${encodeURIComponent(entityId)}`;

/** "06:30" as minutes after midnight, and back. */
export const toMinutes = (at) => Number(at.slice(0, 2)) * 60 + Number(at.slice(3, 5));
export const fromMinutes = (minutes) => {
  const wrapped = ((minutes % 1440) + 1440) % 1440;
  return `${String(Math.floor(wrapped / 60)).padStart(2, '0')}:${String(wrapped % 60).padStart(2, '0')}`;
};

/** A wall time, as this house writes times ("6:30 AM", "06:30"). */
export function wallTime(at) {
  const minutes = toMinutes(at);
  return formatTime(new Date(2000, 0, 3, Math.floor(minutes / 60), minutes % 60));
}

const degrees = (value) => `${Math.round(value * 10) / 10}°`;

/** A day's short name in the screen's language ("Mon", "lun."). */
function dayName(key, style = 'short') {
  // 2024-01-01 was a Monday.
  const date = new Date(2024, 0, 1 + DAYS.indexOf(key));
  try {
    return new Intl.DateTimeFormat(formatLocale(), { weekday: style }).format(date);
  } catch {
    return key;
  }
}

/** Which plan today is in: today's own, or the weekdays' or the weekend's. */
export function todayKey(byDay, now = new Date()) {
  const index = (now.getDay() + 6) % 7;
  if (byDay) return DAYS[index];
  return index >= 5 ? 'weekend' : 'weekdays';
}

/** The plans in the other shape: a day each from the pair, or the pair from Monday and Saturday. */
export function reshape(days, byDay) {
  const copy = (plan) => (plan ?? []).map((change) => ({ ...change }));
  if (byDay) return Object.fromEntries(DAYS.map((key) => [key, copy(days[DAYS.indexOf(key) >= 5 ? 'weekend' : 'weekdays'])]));
  return { weekdays: copy(days.mon), weekend: copy(days.sat) };
}

/** A new change: an hour after the day's last (or 07:00), at its temperature, at a free time. */
export function newChange(plan, fallbackTemp) {
  const last = plan[plan.length - 1];
  let minutes = last ? toMinutes(last.at) + 60 : 7 * 60;
  const taken = new Set(plan.map((change) => change.at));
  for (let tries = 0; tries < 48 && taken.has(fromMinutes(minutes)); tries += 1) minutes += TIME_STEP_MIN;
  return { at: fromMinutes(minutes), temp: last ? last.temp : fallbackTemp };
}

/** A change's time moved by one step, past times the day already has. */
export function stepTime(plan, index, direction) {
  const taken = new Set(plan.filter((_, i) => i !== index).map((change) => change.at));
  let minutes = toMinutes(plan[index].at);
  for (let tries = 0; tries < 48; tries += 1) {
    minutes += direction * TIME_STEP_MIN;
    const at = fromMinutes(minutes);
    if (!taken.has(at)) return at;
  }
  return plan[index].at;
}

function stepTemp(value, direction, view) {
  const next = Math.round((value + direction * view.step) * 10) / 10;
  return Math.min(view.max, Math.max(view.min, next));
}

/** The line under the heading: what happens next, held, away, or off. */
export function statusLine(view) {
  const status = view.status ?? {};
  if (!view.schedule?.on) return t('heating.isOff');
  if (status.away) {
    return view.away?.mode === 'temp'
      ? t('heating.awayTemp', { temp: degrees(view.away.temp) })
      : t('heating.awaySkip');
  }
  const next = status.next;
  if (!next) return '';
  const at = next.at.slice(11, 16);
  const time = wallTime(at);
  const days = next.in_days ?? 0;
  const day = days === 1 ? t('heating.tomorrow') : dayName(DAYS[(new Date(`${next.at.slice(0, 10)}T12:00`).getDay() + 6) % 7], 'long');
  if (status.held) return days === 0 ? t('heating.held', { time }) : t('heating.heldDay', { day, time });
  return days === 0
    ? t('heating.next', { temp: degrees(next.temp), time })
    : t('heating.nextDay', { temp: degrees(next.temp), day, time });
}

/**
 * Fill `host` with the schedule of `entityId` once its words, styles and the
 * server's answer are in; leaves it empty when the house does not show one here.
 * Resolves with the section's controller (tests), or null.
 *
 * `kit` draws the pieces in the look of the screen it is on, so the schedule
 * wears the detail screen's buttons there (detail/entity.js) and the window's
 * chips in the window's climate sheet (pages/window-sheets.js), and this file
 * imports neither:
 *   section(title, children)              the titled block
 *   choice(label, [[value, words]], current, onPick)   a group of chips, one on
 *   step(glyph, label, onPress)           a round − or +
 *   action(words, onPress, primary, label)   Save, Cancel, Add a change, Remove
 */
export async function mountHeatingSchedule(host, entityId, { kit, get = getJson, send = sendJson, askPin = confirmDialog } = {}) {
  let view;
  try {
    [view] = await Promise.all([get(path(entityId)), loadCatalogs().catch(() => {}), lazySheet(sheetUrl)]);
  } catch {
    return null;
  }
  if (!view?.enabled || !view.visible) return null;

  let draft = null;
  let day = null;
  let note = '';
  let busy = false;

  const saved = () => ({ on: view.schedule.on, by_day: view.schedule.by_day, days: view.schedule.days });
  const reset = () => {
    draft = view.schedule ? JSON.parse(JSON.stringify(saved())) : null;
    day = draft ? todayKey(draft.by_day) : null;
  };
  const dirty = () => draft !== null && view.schedule !== null && JSON.stringify(draft) !== JSON.stringify(saved());

  const save = async (body) => {
    let pin = '';
    if (view.needs_pin) {
      // The dialog only asks; the server checks the PIN (api/heating.py).
      const answer = await askPin(t('heating.pin'), { requirePin: true });
      if (typeof answer !== 'string' || !answer) return;
      pin = answer;
    }
    busy = true;
    note = t('heating.saving');
    paint();
    try {
      view = await send('PUT', path(entityId), { ...body, ...(pin ? { pin } : {}) });
      reset();
      note = t('heating.saved');
    } catch (error) {
      note = PIN_CODES.has(error?.code)
        ? pinRefusalWords(error, error.code === 'pin_wrong' ? t('heating.pinWrong') : t('heating.pin'))
        : (error?.message || t('heating.failed'));
    }
    busy = false;
    paint();
  };

  const body = el('div', { class: 'hd-heat' });
  const section = kit.section(t('heating.title'), [body]);
  /** A control, marked so the focus finds it again once the section is drawn afresh. */
  const keyed = (node, key) => {
    node.dataset.heat = key;
    return node;
  };
  /** An edit: the draft changes, an old "Saved" goes, and the section is drawn again. */
  const edit = (change) => {
    change();
    note = '';
    paint();
  };

  function paintPlan(plan, editable) {
    if (!plan.length) return [el('p', { class: 'hd-heat__hint', text: t('heating.empty') })];
    return plan.map((change, index) => {
      const time = wallTime(change.at);
      const temp = degrees(change.temp);
      if (!editable) {
        return el('div', {
          class: 'hd-heat__change hd-heat__change--read',
          children: [el('span', { class: 'hd-heat__time', text: time }), el('span', { class: 'hd-heat__temp', text: temp })],
        });
      }
      const update = (patch) => edit(() => { plan[index] = { ...change, ...patch }; });
      return el('div', {
        class: 'hd-heat__change',
        attrs: { role: 'group', 'aria-label': t('heating.changeAt', { time }) },
        children: [
          el('div', {
            class: 'hd-heat__pair',
            children: [
              keyed(kit.step('−', t('heating.earlier', { time }), () => update({ at: stepTime(plan, index, -1) })), `${index}-earlier`),
              el('span', { class: 'hd-heat__time', text: time }),
              keyed(kit.step('+', t('heating.later', { time }), () => update({ at: stepTime(plan, index, 1) })), `${index}-later`),
            ],
          }),
          el('div', {
            class: 'hd-heat__pair',
            children: [
              keyed(kit.step('−', t('heating.cooler', { temp }), () => update({ temp: stepTemp(change.temp, -1, view) })), `${index}-cooler`),
              el('span', { class: 'hd-heat__temp', text: temp }),
              keyed(kit.step('+', t('heating.warmer', { temp }), () => update({ temp: stepTemp(change.temp, 1, view) })), `${index}-warmer`),
            ],
          }),
          el('div', {
            class: 'hd-heat__remove',
            children: [kit.action(t('heating.remove'), () => edit(() => plan.splice(index, 1)), false, t('heating.removeAt', { time }))],
          }),
        ],
      });
    });
  }

  function paint() {
    const children = [];
    if (!draft) {
      children.push(el('p', { class: 'hd-heat__hint', text: t('heating.none') }));
      if (view.can_edit) children.push(el('div', { class: 'hd-heat__row', children: [kit.action(t('heating.make'), () => save({ on: true, by_day: false }), true)] }));
      else children.push(el('p', { class: 'hd-heat__hint', text: t('heating.readOnly') }));
    } else {
      const editable = Boolean(view.can_edit);
      const line = statusLine(view);
      if (line) children.push(el('p', { class: 'hd-heat__status', text: line }));
      if (editable) {
        children.push(kit.choice(t('heating.onOff'), [[true, t('heating.on')], [false, t('heating.off')]], draft.on, (on) => edit(() => { draft.on = on; })));
        children.push(kit.choice(t('heating.shape'), [[false, t('heating.shape.pair')], [true, t('heating.shape.each')]], draft.by_day, (byDay) => {
          if (byDay === draft.by_day) return;
          edit(() => {
            draft.days = reshape(draft.days, byDay);
            draft.by_day = byDay;
            day = todayKey(byDay);
          });
        }));
      }
      const keys = draft.by_day ? DAYS : PAIR;
      const label = (key) => (draft.by_day ? dayName(key) : t(`heating.day.${key}`));
      children.push(kit.choice(t('heating.dayPicker'), keys.map((key) => [key, label(key)]), day, (key) => edit(() => { day = key; })));
      const plan = draft.days[day] ?? (draft.days[day] = []);
      children.push(el('div', { class: 'hd-heat__plan', children: paintPlan(plan, editable) }));
      if (editable && plan.length < (view.changes_max ?? 6)) {
        const add = () => edit(() => plan.push(newChange(plan, view.min + (view.max - view.min) / 2)));
        children.push(el('div', { class: 'hd-heat__row', children: [keyed(kit.action(t('heating.add'), add), 'add')] }));
      }
      if (!editable) children.push(el('p', { class: 'hd-heat__hint', text: t('heating.readOnly') }));
      if (editable && dirty()) {
        children.push(el('div', {
          class: 'hd-heat__row',
          children: [
            kit.action(t('heating.save'), () => {
              const days = Object.fromEntries(Object.entries(draft.days).map(([key, list]) => [key, [...list].sort((a, b) => a.at.localeCompare(b.at))]));
              save({ on: draft.on, by_day: draft.by_day, days });
            }, true),
            kit.action(t('heating.cancel'), () => edit(reset)),
          ],
        }));
      }
    }
    if (note) children.push(el('p', { class: 'hd-heat__note', attrs: { role: 'status' }, text: note }));
    // The control under the finger (or the keyboard) keeps the focus when the
    // section is drawn afresh: the same − or + of the same change.
    const focused = body.contains(globalThis.document?.activeElement) ? globalThis.document.activeElement.dataset?.heat : null;
    body.replaceChildren(...children);
    body.setAttribute('aria-busy', busy ? 'true' : 'false');
    for (const button of body.querySelectorAll('button')) button.disabled = busy;
    if (focused) body.querySelector(`[data-heat="${focused}"]`)?.focus();
  }

  reset();
  paint();
  host.replaceChildren(section);
  return { section, view: () => view };
}
