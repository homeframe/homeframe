/**
 * The car on the People sheet and a phone's car card (pages/window-menu.js
 * `carPart`), as the old Away page had it: battery, range, locked, charging,
 * where, the cable, and the charge switch. Code on demand (core/lazy.js),
 * fetched ahead in idle time: few boards have a car.
 *
 * Its remote start (#307), where the car's integration offers one (a button or
 * a switch, backend ha/vehicles.py `remote_start`), is guarded like a door's lock: a second tap within four seconds, then an
 * adult's PIN, which the server asks for whatever this page does
 * (models/dashboard.py `control_scope`); a kid's or a guest's screen is never
 * sent it (permissions/service.py `board_for`). Code on demand (core/lazy.js).
 */

import { setText } from '../core/dom.js';
import { t } from '../core/i18n.js';
import '../core/ondemand-words.js';
import { confirmChip, optimistic, row, rowLevel, rowName, rows, section, switchButton } from './window-parts.js';

/** The row: its state, and Start (Stop for a switch that is on). `say(text)` tells a refusal. */
export function remoteStartLine(live, id, say = () => {}) {
  const level = rowLevel();
  const isSwitch = id.startsWith('switch.');
  const running = () => isSwitch && live.states?.[id]?.state === 'on';
  const press = async () => {
    const [domain, service] = isSwitch ? ['switch', running() ? 'turn_off' : 'turn_on'] : ['button', 'press'];
    try {
      await live.callService?.(domain, service, { target: { entity_id: id } });
    } catch (error) {
      // A wrong or missing PIN, or no PIN set in the house: said, not swallowed.
      say(error?.message || t('car.start.failed'));
    }
  };
  const act = confirmChip(t('car.start.start'), t('car.start.again'), press);
  const line = row([rowName(t('car.start.name')), level, act], ['hd-win__row--solo']);
  function paint(states) {
    const s = states?.[id];
    // A button that was never pressed says `unknown`: it can still be pressed.
    const known = s && s.state !== 'unavailable' && (!isSwitch || s.state !== 'unknown');
    setText(level, !known ? '—' : running() ? t('car.start.running') : '');
    act.disabled = !known;
    if (!act.classList.contains('is-armed')) setText(act.querySelector('span'), running() ? t('car.start.stop') : t('car.start.start'));
  }
  return { line, paint };
}

/** The car's part: read-only rows, the charge switch, its remote start.
 *  Nothing here unlocks a car from a wall. */
export function carPart(w, car) {
  const lines = [
    ['Battery', car.battery, (s) => `${Math.round(Number(s.state))}%`],
    ['Range', car.range, (s) => `${Math.round(Number(s.state))} ${s.attributes?.unit_of_measurement ?? ''}`.trim()],
    ['Doors', car.lock, (s) => (s.state === 'locked' ? 'Locked' : s.state === 'unlocked' ? 'Unlocked' : s.state)],
    ['Charging', car.charging, (s) => s.state.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())],
    ['Where', car.location, (s) => (s.state === 'home' ? 'Home' : s.state === 'not_home' ? 'Away' : s.state)],
    ['Cable', car.cable, (s) => (s.state === 'on' ? t('car.cable.in') : s.state === 'off' ? 'Unplugged' : s.state)],
  ].filter(([, id]) => id).map(([label, id, read]) => {
    const level = rowLevel();
    return { id, read, level, line: row([rowName(label), level], ['hd-win__row--solo']) };
  });
  // Starting or stopping a charge: the old Away page's one control (its toggle).
  if (car.charge_switch) {
    const id = car.charge_switch;
    const hold = optimistic();
    const level = rowLevel();
    const sw = switchButton('Charge', () => {
      hold.press(!hold.shown(w.live.states?.[id]?.state === 'on'));
      paintCharge(w.live.states);
      w.live.callService?.('switch', 'toggle', { target: { entity_id: id } });
    });
    const paintCharge = (states) => {
      const on = hold.shown(states?.[id]?.state === 'on');
      sw.classList.toggle('is-on', on);
      setText(level, on ? 'On' : 'Off');
    };
    lines.push({ id, paintSelf: paintCharge, line: row([rowName('Charge'), level, sw], ['hd-win__row--solo']) });
  }
  // Its remote start, where the car has one (#307): behind a second tap and an adult's PIN.
  if (car.remote_start) {
    const { line, paint } = remoteStartLine(w.live, car.remote_start, (text) => w.showNote?.(text, 'error'));
    lines.push({ id: car.remote_start, paintSelf: paint, line });
  }
  const node = section({ title: car.name ?? 'Car', icon: 'car', children: [rows(lines.map((l) => l.line))] });
  const paint = (states) => lines.forEach((l) => {
    if (l.paintSelf) return l.paintSelf(states);
    const st = states?.[l.id];
    setText(l.level, st && st.state !== 'unavailable' && st.state !== 'unknown' ? l.read(st) : '—');
  });
  paint(w.live.states);
  return { node, paint };
}
