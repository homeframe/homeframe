/**
 * The car's remote start on a wall (#307): the one control the People sheet's
 * car has, and only where the car's integration offers one (a button or a
 * switch, backend ha/vehicles.py `remote_start`).
 *
 * Guarded like a door's lock: a second tap within four seconds, then an
 * adult's PIN, which the server asks for whatever this page does
 * (models/dashboard.py `control_scope`); a kid's or a guest's screen is never
 * sent it (permissions/service.py `board_for`). Code on demand (core/lazy.js).
 */

import { setText } from '../core/dom.js';
import { t } from '../core/i18n.js';
import '../core/ondemand-words.js';
import { confirmChip, row, rowLevel, rowName } from './window-parts.js';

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

/** The car's line on the People sheet (pages/window-menu.js `carPart`). */
export function carStart(w, id) {
  const { line, paint } = remoteStartLine(w.live, id, (text) => w.showNote?.(text, 'error'));
  return { id, read: null, level: null, paintSelf: paint, line };
}
