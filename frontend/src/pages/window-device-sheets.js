/**
 * The sheets behind the tiles for any device (core/device-tiles.js): a robot
 * vacuum, an alarm's keypad, today's energy. Built like every sheet in the
 * window (window-sheets.js): `{ title, icon, sections, paint(states) }`.
 *
 * Who may do what is the server's: a kid's or a guest's screen is never
 * handed an alarm or a lock tile (permissions/service.py `board_for`), and a
 * call it sends anyway is refused (api/panel_ws/services.py). The alarm's own
 * code is Home Assistant's: Homeframe passes it on and keeps nothing.
 */

import { el, setText } from '../core/dom.js';
import { friendlyName } from '../core/format.js';
import { t as tr } from '../core/i18n.js';
import { chip, chips, label, row, rowLevel, rowName, rows, sheetNote, stateWords } from './window-parts.js';

const call = (live, domain, service, entityId, serviceData = {}) =>
  live.callService?.(domain, service, { target: { entity_id: entityId }, serviceData });

function bigValue() {
  const value = el('div', { class: 'hd-win__big-value' });
  const caption = el('div', { class: 'hd-win__big-caption' });
  return { root: el('div', { class: 'hd-win__big', children: [value, caption] }), value, caption };
}

/* --- a robot vacuum: where it is, start, pause, send it home ---------------- */

export function vacuumSheet(live, id) {
  const st = () => live.states?.[id];
  const big = bigValue();
  // Home Assistant's own verbs (vacuum.start, vacuum.pause, vacuum.return_to_base).
  const start = chip(tr('tiles.vacuum.start'), () => call(live, 'vacuum', 'start', id), { solid: true });
  const pause = chip(tr('tiles.vacuum.pause'), () => call(live, 'vacuum', 'pause', id));
  const dock = chip(tr('tiles.vacuum.dock'), () => call(live, 'vacuum', 'return_to_base', id), { iconName: 'home' });
  return {
    title: friendlyName(st(), {}, id),
    icon: 'vacuum',
    sections: [big.root, chips([start, pause, dock])],
    paint(states) {
      const s = states?.[id];
      const phase = s?.state;
      setText(big.value, stateWords(s));
      const battery = Number(s?.attributes?.battery_level);
      setText(big.caption, Number.isFinite(battery) && s?.attributes?.battery_level !== null ? tr('tiles.vacuum.battery', { level: Math.round(battery) }) : '');
      start.hidden = phase === 'cleaning';
      pause.hidden = phase !== 'cleaning';
      dock.hidden = phase === 'docked';
    },
  };
}

/* --- an alarm: its state, and a keypad to arm and disarm --------------------- */

/** Home Assistant's alarm features (AlarmControlPanelEntityFeature). */
const ARM = [
  { bit: 1, service: 'alarm_arm_home', words: 'tiles.alarm.armHome' },
  { bit: 2, service: 'alarm_arm_away', words: 'tiles.alarm.armAway' },
  { bit: 4, service: 'alarm_arm_night', words: 'tiles.alarm.armNight' },
  { bit: 32, service: 'alarm_arm_vacation', words: 'tiles.alarm.armVacation' },
];
const MAX_CODE = 12;
/** How long a second tap has to disarm an alarm that asks no code. */
const CONFIRM_MS = 4000;

export function alarmSheet(live, id) {
  const st = () => live.states?.[id];
  const big = bigValue();
  let code = '';
  let armed = null;
  const shown = el('div', { class: 'hd-win__alarm-code', attrs: { 'aria-live': 'polite' } });
  const note = sheetNote('');
  const codeFormat = () => st()?.attributes?.code_format ?? null;
  const asksCode = (arming) => Boolean(codeFormat()) && (!arming || st()?.attributes?.code_arm_required !== false);
  const paintCode = () => {
    // The digits never on the glass: one dot each.
    setText(shown, code ? '•'.repeat(code.length) : tr('tiles.alarm.enterCode'));
    shown.classList.toggle('is-empty', !code);
  };
  const press = (digit) => {
    if (code.length < MAX_CODE) code += digit;
    setText(note, '');
    paintCode();
  };
  const keys = el('div', {
    class: 'hd-win__keypad',
    children: [
      ...['1', '2', '3', '4', '5', '6', '7', '8', '9'].map((d) => chip(d, () => press(d))),
      chip('', () => { code = code.slice(0, -1); paintCode(); }, { iconName: 'backspace', label: tr('tiles.alarm.erase') }),
      chip('0', () => press('0')),
      chip(tr('tiles.alarm.clear'), () => { code = ''; paintCode(); }),
    ],
  });
  const pad = el('div', { class: 'hd-win__alarm-pad', children: [shown, keys] });

  function send(service, arming) {
    const needs = asksCode(arming);
    if (needs && !code) {
      setText(note, tr('tiles.alarm.codeFirst'));
      return;
    }
    const data = needs ? { code } : {};
    code = '';
    paintCode();
    call(live, 'alarm_control_panel', service, id, data);
  }
  const arms = ARM.map((a) => ({ ...a, node: chip(tr(a.words), () => send(a.service, true)) }));
  const disarm = chip(tr('tiles.alarm.disarm'), () => {
    // With no code to ask, disarming from a wall takes a second tap.
    if (!asksCode(false)) {
      if (!armed) {
        setText(disarm.querySelector('span'), tr('tiles.alarm.tapAgain'));
        disarm.classList.add('is-armed');
        armed = setTimeout(() => {
          armed = null;
          disarm.classList.remove('is-armed');
          setText(disarm.querySelector('span'), tr('tiles.alarm.disarm'));
        }, CONFIRM_MS);
        return;
      }
      clearTimeout(armed);
      armed = null;
      disarm.classList.remove('is-armed');
      setText(disarm.querySelector('span'), tr('tiles.alarm.disarm'));
    }
    send('alarm_disarm', false);
  }, { solid: true });
  paintCode();
  return {
    title: friendlyName(st(), {}, id),
    icon: 'shieldHome',
    kind: 'alarm',
    sections: [big.root, pad, chips([...arms.map((a) => a.node), disarm]), note],
    paint(states) {
      const s = states?.[id];
      const phase = String(s?.state ?? '');
      setText(big.value, stateWords(s));
      const off = phase === 'disarmed';
      const features = Number(s?.attributes?.supported_features ?? 0);
      // An alarm that says nothing of what it can do: home and away, the two every panel has.
      for (const a of arms) a.node.hidden = !off || (features ? !(features & a.bit) : a.bit > 2);
      disarm.hidden = off || phase === 'unavailable' || phase === 'unknown' || !phase;
      pad.hidden = !codeFormat() || (off && s?.attributes?.code_arm_required === false);
      big.root.classList.toggle('is-attention', phase === 'triggered' || phase === 'pending');
    },
    destroy: () => clearTimeout(armed),
  };
}

/* --- today's energy ------------------------------------------------------------ */

const kwh = (value, unit = 'kWh') => {
  const n = Number(value);
  if (value === null || value === undefined || !Number.isFinite(n)) return '—';
  return `${n >= 100 ? Math.round(n) : Math.round(n * 10) / 10} ${unit}`;
};
const money = (value, currency) => {
  const n = Number(value);
  if (value === null || value === undefined || !Number.isFinite(n)) return '';
  if (currency) {
    try {
      return new Intl.NumberFormat(undefined, { style: 'currency', currency }).format(n);
    } catch {
      /* an unknown code: the bare number */
    }
  }
  return n.toFixed(2);
};

/** Today and this week, from Home Assistant's energy dashboard (`/api/ha/energy/summary`). */
export function energySheet(summaryOf) {
  const big = bigValue();
  const weekLevel = rowLevel();
  const week = row([rowName(tr('tiles.energy.week')), weekLevel], ['hd-win__row--solo']);
  const note = sheetNote('');
  return {
    title: tr('tiles.energy.title'),
    icon: 'flash',
    sections: [label(tr('tiles.energy.today')), big.root, rows([week]), note],
    paint() {
      const summary = summaryOf();
      const configured = Boolean(summary?.configured);
      const unit = summary?.consumption?.unit ?? 'kWh';
      setText(big.value, configured ? kwh(summary.consumption?.today, unit) : '—');
      setText(big.caption, configured ? money(summary.cost?.today, summary.cost?.currency) : '');
      setText(weekLevel, configured ? [kwh(summary.consumption?.week, unit), money(summary.cost?.week, summary.cost?.currency)].filter(Boolean).join(' · ') : '—');
      setText(note, summary && !configured ? tr('tiles.energy.notSetUp') : '');
    },
  };
}
