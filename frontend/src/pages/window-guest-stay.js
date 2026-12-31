/**
 * The "Guest staying" switch (#410, backend guest_stay/, docs/help/guest-staying.md):
 * while it is on, nothing Homeframe does by itself turns the room's lights on.
 * One switch, the time it turns itself off (the next morning at 11 unless
 * moved), an hour earlier or later, or no end at all.
 *
 * On a room's wall from its house menu (`guestStaySheet`), and on a phone in
 * the room sheet and app mode's room page (`guestStayPart`). Code loaded on
 * demand: start-up carries only the rooms' state (core/guest-stay.js).
 */

import { el, setText } from '../core/dom.js';
import { formatTime, isolate } from '../core/format.js';
import { formatLocale, t } from '../core/i18n.js';
import { getGuestStay, onGuestStay, setGuestStay } from '../core/guest-stay.js';
import { sendJson } from '../runtime/api.js';
import { chip, chips, row, rowLevel, rowName, rows, section, switchButton } from './window-parts.js';
import './window-sheets-words.js';

const HOUR_MS = 3_600_000;

/** The guest room a house-menu room is (its lights' area, else its name), or null. */
export function guestRoomFor(room, registry) {
  const rooms = getGuestStay();
  if (!rooms.length || !room) return null;
  const ids = [...(room.lights ?? []), ...(room.covers ?? []), ...(room.fans ?? [])];
  const area = ids.map((id) => registry?.[id]?.area_id).find(Boolean);
  const name = String(room.label ?? '').trim().toLowerCase();
  return rooms.find((r) => r.id === area) ?? rooms.find((r) => String(r.name).toLowerCase() === name) ?? null;
}

/** "Until 11:00 AM", "Until tomorrow, 11:00 AM", "Until Sunday, 11:00 AM"; "Until you turn it off". */
export function untilWords(until, now = new Date()) {
  if (!until) return t('guestStay.untilOff');
  const end = new Date(until);
  if (Number.isNaN(end.getTime())) return '';
  const time = formatTime(end);
  const day = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((day(end) - day(now)) / 86_400_000);
  if (days <= 0) return t('guestStay.until', { time });
  if (days === 1) return t('guestStay.untilTomorrow', { time });
  const weekday = end.toLocaleDateString(formatLocale(), days < 7 ? { weekday: 'long' } : { month: 'short', day: 'numeric' });
  return t('guestStay.untilDay', { day: weekday, time });
}

/** Ask the server; what it answers is the room's stay (and every screen is pushed it too). */
async function send(roomId, body) {
  const answer = await sendJson('PUT', `/api/guest-stay/${encodeURIComponent(roomId)}`, body);
  if (answer && answer.id) setGuestStay(getGuestStay().map((r) => (r.id === answer.id ? { ...r, ...answer } : r)));
  return answer;
}

/** The switch, its end and the buttons that move it: `{ root, paint }`. `say(text)` reports a failure. */
export function guestStayPart(roomId, { say = () => {}, titled = true } = {}) {
  const stay = () => getGuestStay().find((r) => r.id === roomId) ?? null;
  const name = rowName(t('guestStay.title'));
  const level = rowLevel();
  let busy = false;
  const act = (body) => {
    if (busy) return;
    busy = true;
    send(roomId, body).catch((error) => say(error?.detail?.error ?? error?.message ?? t('guestStay.failed')))
      .finally(() => { busy = false; paint(); });
  };
  const control = switchButton(t('guestStay.title'), () => {
    const now = stay();
    if (!now) return;
    control.classList.toggle('is-on', !now.on);
    act({ on: !now.on });
  });
  const move = (hours) => {
    const now = stay();
    if (!now?.on) return;
    const from = now.until ? new Date(now.until).getTime() : Date.now();
    const next = Math.max(Date.now() + HOUR_MS, from + hours * HOUR_MS);
    act({ on: true, until: new Date(next).toISOString() });
  };
  const earlier = chip(t('guestStay.earlier'), () => move(-1), { iconName: 'chevronLeft' });
  const later = chip(t('guestStay.later'), () => move(1), { iconName: 'chevronRight' });
  const noEnd = chip(t('guestStay.noEnd'), () => act({ on: true, open_ended: true }));
  const morning = chip(t('guestStay.nextMorning'), () => act({ on: true }));
  const moves = chips([earlier, later, noEnd, morning], 'hd-guest-stay__moves');
  const hint = el('p', { class: 'hd-guest-stay__hint', text: t('guestStay.hint') });
  const body = [rows([row([name, level, control], ['hd-win__row--guest-stay'])]), moves, hint];
  const root = titled
    ? section({ title: stay()?.name ? t('guestStay.titleIn', { room: isolate(stay().name) }) : t('guestStay.title'), icon: 'sleep', children: body })
    : el('div', { class: 'hd-guest-stay', children: body });
  function paint() {
    const now = stay();
    const on = Boolean(now?.on);
    control.classList.toggle('is-on', on);
    control.setAttribute('aria-pressed', String(on));
    setText(level, on ? untilWords(now.until) : t('guestStay.off'));
    moves.hidden = !on;
    earlier.disabled = !now?.until;
    later.disabled = !now?.until;
    noEnd.hidden = !now?.until;
    morning.hidden = Boolean(now?.until);
  }
  // Followed while it is on the glass; once it has left, the next change lets go.
  let shown = false;
  const off = onGuestStay(() => {
    if (root.isConnected) { shown = true; paint(); } else if (shown) off();
  });
  paint();
  return { root, paint };
}

/** The wall's own room, from its house menu: a sheet as the menu's others are (window-menu.js). */
export function guestStaySheet(w, roomId) {
  const part = guestStayPart(roomId, { say: (text) => w.showNote?.(text, 'warning'), titled: false });
  return {
    title: t('guestStay.title'),
    icon: 'sleep',
    sections: [part.root],
    start: () => part.paint(),
    paint: () => {},
    destroy: () => {},
  };
}
