/**
 * Music mode — "Listen along" (docs/help/music-listen-along.md): a room whose
 * Sonos home theater plays its TV can lend that sound to another room's
 * speaker. Painted from the session's `listen_with` block: for each room that
 * offers, one chip per other room to listen with it. A speaker that could not
 * join stays pressed and says why (the same words as a failing music room).
 */

import { el } from '../../core/dom.js';
import { isolate } from '../../core/format.js';
import { t } from '../../core/i18n.js';
import { roomProblem } from './rooms.js';

export function createListenAlong({ controller }) {
  const root = el('section', { class: 'hd-mm__listen', attrs: { 'aria-label': t('music.listen.title') } });
  root.hidden = true;
  let drawn = '';

  function paint(session) {
    const block = session.listen_with ?? { offers: [], listening: [] };
    const rooms = (session.rooms ?? []).filter((room) => room.available && room.audio === 'speaker');
    const shown = block.offers.length || block.listening.length ? { block, rooms: rooms.map((r) => [r.id, r.name]) } : null;
    root.hidden = !shown;
    const key = shown ? JSON.stringify(shown) : '';
    if (key === drawn) return;
    drawn = key;
    if (!shown) return;
    const sources = new Map(block.offers.map((offer) => [offer.room, offer.name]));
    for (const entry of block.listening) {
      if (!sources.has(entry.with)) sources.set(entry.with, rooms.find((r) => r.id === entry.with)?.name ?? entry.with);
    }
    root.replaceChildren(...[...sources].map(([sourceId, sourceName]) => {
      const chips = rooms.filter((room) => room.id !== sourceId).map((room) => {
        const mine = block.listening.find((entry) => entry.room === room.id && entry.with === sourceId);
        const chip = el('button', {
          class: `hd-mm__listenchip${mine ? ' is-on' : ''}${mine?.problem ? ' is-failing' : ''}`,
          attrs: { type: 'button', 'aria-pressed': String(Boolean(mine)) },
          text: room.name,
          on: { click: () => controller.listenWith(room.id, mine ? null : sourceId) },
        });
        return chip;
      });
      const problems = block.listening.filter((entry) => entry.with === sourceId && entry.problem).map((entry) => {
        const room = rooms.find((r) => r.id === entry.room);
        return el('p', { class: 'hd-mm__listenproblem', attrs: { role: 'status' },
          text: roomProblem({ in: true, name: room?.name ?? entry.room, problem: entry.problem }) });
      });
      return el('div', { class: 'hd-mm__listenrow', children: [
        el('b', { text: t('music.listen.with', { room: isolate(sourceName) }) }),
        el('div', { class: 'hd-mm__listenchips', attrs: { role: 'group', 'aria-label': t('music.listen.with', { room: isolate(sourceName) }) }, children: chips }),
        ...problems,
      ] });
    }));
  }

  return { root, paint };
}
