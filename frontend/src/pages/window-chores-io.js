/**
 * What a screen needs of the chores before their sheet is open: the server's
 * endpoints and a chore's one line (the phone face's chores card, the house
 * menu's "has chores" ask). The chart itself (./window-chores.js) is code on
 * demand (./window-menu.js `choresPart`, NFR-2): the start-up bundle carries
 * only this.
 */

import { formatTime, isolate } from '../core/format.js';
import { getJson, postJson, sendJson } from '../runtime/api.js';
import { t } from '../core/i18n.js';

/** The server's endpoints (api/chores.py), as the sheet uses them. */
export const choresIo = {
  today: () => getJson('/api/chores/today'),
  done: (choreId, done) => postJson(`/api/chores/${encodeURIComponent(choreId)}/done`, { done }),
  step: (routineId, index, done) =>
    postJson(`/api/chores/routines/${encodeURIComponent(routineId)}/steps/${index}`, { done }),
  claim: (choreId, person) => postJson(`/api/chores/${encodeURIComponent(choreId)}/claim`, { person }),
  fed: (petId, person, again = false) =>
    postJson(`/api/chores/pets/${encodeURIComponent(petId)}/fed`, { ...(person ? { person } : {}), again }),
  wallets: () => getJson('/api/chores/wallets'),
  goal: (person, reward) => sendJson('PUT', `/api/chores/goals/${encodeURIComponent(person)}`, { reward }),
  redeem: (rewardId, person, pin = null) =>
    postJson(`/api/chores/rewards/${encodeURIComponent(rewardId)}/redeem`, { person, ...(pin ? { pin } : {}) }),
  trade: (person, points, pin = null) =>
    postJson(`/api/chores/wallets/${encodeURIComponent(person)}/trade`, { points, ...(pin ? { pin } : {}) }),
  check: (routineId, pin = null) =>
    postJson(`/api/chores/routines/${encodeURIComponent(routineId)}/check`, pin ? { pin } : {}),
  swap: (choreId, person, pin = null) =>
    postJson(`/api/chores/${encodeURIComponent(choreId)}/swap`, { person, ...(pin ? { pin } : {}) }),
};

/** "by 6:00 PM", "after 3:00 PM", "3:00–6:00 PM", or nothing. */
export function windowWords(window = {}) {
  const at = (hhmm) => {
    const [h, m] = hhmm.split(':').map(Number);
    return formatTime(new Date(2000, 0, 1, h, m));
  };
  if (window.start && window.end) return t('chores.window.between', { start: at(window.start), end: at(window.end) });
  if (window.end) return t('chores.window.by', { time: at(window.end) });
  if (window.start) return t('chores.window.after', { time: at(window.start) });
  return '';
}

export const clock = (iso) => formatTime(new Date(iso));

/** What a chore's row says beside its name. */
export function choreLine(chore) {
  let when = chore.state === 'late' ? t(chore.once ? 'chores.late.once' : 'chores.grabs.late') : windowWords(chore.window);
  // A sensor's chore that fell due overnight: "by 8:00 AM tomorrow".
  if (!when && chore.sensor && chore.due_at) when = t('chores.due.tomorrow', { time: clock(chore.due_at) });
  const points = chore.points ? `+${chore.points}` : '';
  return [when, chore.offered ? t('chores.offered') : '', ...turnWords(chore.turn), points].filter(Boolean).join(' · ');
}

/** A chore that goes round: who is away, whether it was swapped, who is next. */
export function turnWords(turn) {
  if (!turn) return [];
  return [
    turn.away_name ? t('chores.turn.away', { name: isolate(turn.away_name) }) : '',
    turn.swapped ? t('chores.turn.swapped') : '',
    turn.next_name ? t('chores.turn.next', { name: isolate(turn.next_name) }) : '',
  ].filter(Boolean);
}

