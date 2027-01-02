/**
 * Timers (the house menu): a kitchen timer on any screen, with no recipe and
 * no Home Assistant. The server's cook service keeps them (backend
 * cook/service.py), so every screen counts the same one down, and one going
 * off interrupts every window (window-attention.js) as a recipe's timer does.
 *
 * The list holds every timer in the house, a recipe's too: the pasta's timer
 * can be stopped from the hall.
 */

import { el } from '../core/dom.js';
import { t } from '../core/i18n.js';
import './window-menu-sheets-words.js';
import { timersChanged } from '../core/native.js';
import { getCook, onCook, setCook, timerLeft } from '../core/cook.js';
import { countdownText, formatDuration } from './cook-time.js';
import { chip, chips, label, row, rowLevel, rowName, rows } from './window-parts.js';

/** What a timer with no recipe is filed under on the server (its "recipe slug"). */
export const TIMER_SLUG = 'timer';

/** The minutes offered, one tap each. */
export const PRESETS = [1, 3, 5, 10, 15, 20, 30, 45, 60];

/** A timer's name in the list: "10 min", or "10 min · Chili" for a recipe's. */
export function timerName(timer) {
  const what = timer.label || formatDuration(timer.seconds);
  return timer.recipe ? `${what} · ${timer.recipe}` : what;
}

/** Running and paused first by what ends soonest, then what has gone off. */
export function timerOrder(timers = [], nowMs = Date.now()) {
  const rank = (t) => (t.state === 'done' ? 1 : 0);
  return [...timers].sort((a, b) => (rank(a) - rank(b)) || (timerLeft(a, nowMs) - timerLeft(b, nowMs)));
}

/**
 * The sheet. `api` is the screen's (runtime/api.js): cookState, cookTimerStart,
 * cookTimer. In app mode `house` is core/house-timers.js: the list then has Home
 * Assistant's timers on the boards too, each with what this person may press
 * (appTimers, appTimer), and `note` is a line under it.
 */
export function timersSheet(api, { say = () => {}, house = null, note = '' } = {}) {
  const list = el('div', { class: 'hd-timers__list' });
  let tick = null;
  let unsubscribe = null;
  let gone = false;
  /** Each shown timer's countdown, by id: the second's tick sets only these, so a
   *  button is never swapped from under a finger (UI-STANDARDS RESP-6). */
  const levels = new Map();

  const take = (body) => { if (body) setCook(body); };
  const read = () => (house
    ? api.appTimers().then(house.takeHouseTimers, () => {})
    : api.cookState?.().then(take, () => {}));
  const press = (id, action) => (house
    ? api.appTimer(id, action).then(house.takeHouseTimers)
    : api.cookTimer(id, action).then(take));

  async function act(call, failText) {
    try {
      await call();
      // Someone's own app that is not in app mode (a board laid out for a wall)
      // hears of what was pressed here; app mode tells it of every change itself.
      if (!house) timersChanged();
    } catch (error) {
      if (!gone) say(error?.message && error.status < 500 ? error.message : failText);
    }
  }

  const start = (minutes) => act(async () => take(await api.cookTimerStart({
    slug: TIMER_SLUG, recipe: '', step: 0, key: `${minutes}m`, label: t('timers.minutes', { count: minutes }), seconds: minutes * 60,
  })), t('timers.notStarted'));

  const levelText = (timer) => {
    if (timer.state === 'done') return t('timers.done');
    const left = countdownText(timerLeft(timer));
    return timer.state === 'paused' ? t('timers.paused', { left }) : left;
  };

  const addChip = (name, go) => {
    const node = chip(t('timers.add'), go, { label: t('timers.addTo', { name }) });
    node.dataset.add = '';
    return node;
  };

  function timerRow(timer) {
    const level = rowLevel();
    level.textContent = levelText(timer);
    levels.set(timer.id, { level, timer });
    const control = (action) => () => act(() => press(timer.id, action), t('timers.failed'));
    // The kitchen's may all be pressed; the server says for Home Assistant's.
    const may = (what) => timer[what] !== false;
    const node = row([
      rowName(timerName(timer)),
      level,
      may('add') ? addChip(timerName(timer), control('add')) : null,
      timer.state === 'done' || !may('pause') ? null
        : chip('', control(timer.state === 'paused' ? 'resume' : 'pause'), {
          iconName: timer.state === 'paused' ? 'play' : 'pause',
          label: t(timer.state === 'paused' ? 'timers.resume' : 'timers.pause', { name: timerName(timer) }),
        }),
      may('stop') ? chip('', control('cancel'), { iconName: 'close', label: t('timers.stop', { name: timerName(timer) }) }) : null,
    ].filter(Boolean), ['hd-timers__row', timer.state === 'done' ? 'is-attention' : null].filter(Boolean));
    node.dataset.timer = timer.id;
    return node;
  }

  const current = () => (house ? house.getHouseTimers() : getCook().timers);

  function draw() {
    if (gone) return;
    const timers = timerOrder(current() ?? []);
    levels.clear();
    // A timer counting down here holds off going home (runtime/home-return.js).
    list.toggleAttribute('data-hd-timer-active', timers.some((timer) => timer.state !== 'done'));
    list.replaceChildren(timers.length
      ? rows(timers.map(timerRow))
      : el('p', { class: 'hd-timers__empty', text: t('timers.none') }));
  }

  const root = el('div', {
    class: 'hd-timers',
    children: [
      label(t('timers.start')),
      chips(PRESETS.map((minutes) => {
        const node = chip(t('timers.minutes', { count: minutes }), () => void start(minutes), { iconName: 'timer' });
        node.dataset.minutes = String(minutes);
        return node;
      }), 'hd-timers__presets'),
      label(t('timers.title')),
      list,
      note ? el('p', { class: 'hd-timers__note', text: note }) : null,
    ].filter(Boolean),
  });

  return {
    title: t('timers.title'),
    icon: 'timer',
    sections: [root],
    start: () => {
      draw();
      unsubscribe = house ? house.onHouseTimers(() => draw()) : onCook(() => draw());
      // The push keeps it current; this catches a screen that missed one.
      read();
      // The countdowns, each second; the rows themselves only when the timers change.
      tick = setInterval(() => {
        for (const { level, timer } of levels.values()) {
          if (timer.state === 'running') level.textContent = levelText(timer);
        }
      }, 1000);
    },
    paint: () => {},
    destroy: () => {
      gone = true;
      clearInterval(tick);
      unsubscribe?.();
    },
  };
}
