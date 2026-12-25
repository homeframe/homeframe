/**
 * The On TV now tile (#310, #314): the live channels, the antenna's (an
 * HDHomeRun) first and then the house's own (Tunarr), what is on each, and
 * putting one on a TV. Loaded on demand (core/lazy.js), by a board with the
 * tile only: neither the reads nor the sheet are in the start-up bundle
 * (NFR-2). The server's readers answer /api/live-tv/channels, one group per
 * connected source (backend media/live_tv.py); a tap goes through the Watch on
 * TV chain (backend media/watch.py `watch_live`). Its words are i18n/<tag>/livetv.json.
 */

import { el, setText } from '../core/dom.js';
import { formatTime } from '../core/format.js';
import { registerCatalog, registerCatalogLoaders, t as tr } from '../core/i18n.js';
import { chip, chips, label, row, rowLevel, rowName, rowOpen, rows, sheetNote } from './window-parts.js';
import { getJson, postJson } from '../runtime/api.js';
import words from '../i18n/en/livetv.json';

registerCatalog('en', words);
registerCatalogLoaders(import.meta.glob(['../i18n/*/livetv.json', '!../i18n/en/**'], { import: 'default' }));

/** How often a board with the tile reads the channels again: what is on turns over. */
const REFRESH_MS = 60_000;

/**
 * A read's groups: /api/live-tv/channels' own, or (a read of Tunarr's alone) its channels as one.
 * @returns {{id: string, channels: object[]}[]}
 */
export function liveGroups(live) {
  if (!live) return [];
  if (Array.isArray(live.groups)) return live.groups.filter((g) => Array.isArray(g?.channels));
  return Array.isArray(live.channels) ? [{ id: 'tunarr', channels: live.channels }] : [];
}

/** What the tile says for a read of /api/live-tv/channels: how many channels; the sheet says what is on. */
export function liveTile(live) {
  if (!live) return { value: '—' };
  const count = liveGroups(live).reduce((n, g) => n + g.channels.length, 0);
  if (!live.configured || !count) return { value: tr('liveTv.none') };
  // The count big, the word small, as "1 open" on a blinds tile: "4 channels" in full did not fit.
  return { value: String(count), unit: ` ${tr('liveTv.unit', { count })}`, on: true };
}

/**
 * Reads the channels now and every minute, onto the face: `w.liveTv` (the
 * read, with `tile`, what the tile says) and a repaint of the tiles and of an
 * open sheet. The face's stop clears `w.liveTimer`.
 * @param {object} w the face
 * @param {(states: object) => void} paintTiles
 */
export function startLive(w, paintTiles) {
  const read = w.liveIo?.channels ?? (() => getJson('/api/live-tv/channels'));
  async function refresh() {
    try {
      w.liveTv = await read();
    } catch {
      // The last read stays: what was on a minute ago mostly still is.
      w.liveTv ??= null;
    }
    if (w.liveTv) w.liveTv.tile = liveTile(w.liveTv);
    paintTiles(w.live.states);
    w.paintLive?.();
  }
  clearInterval(w.liveTimer);
  w.liveTimer = setInterval(refresh, REFRESH_MS);
  return refresh();
}

/** What a program is called: its title, else the words for a break. */
function programTitle(p) {
  if (!p) return tr('liveTv.nothing');
  if (p.title) return p.title;
  return p.kind === 'flex' ? tr('liveTv.break') : tr('liveTv.nothing');
}

/** How far through the program it is at `now`, 0..1. */
export function liveProgress(p, now) {
  if (!p || !(p.stop > p.start)) return 0;
  return Math.min(1, Math.max(0, (now - p.start) / (p.stop - p.start)));
}

/** The TVs a channel can go on: the watch targets with a Homeframe TV (a Plex client cannot tune one). */
export function liveTargets(targets) {
  return (Array.isArray(targets) ? targets : []).filter((t) => t?.tv_id && t?.name);
}

/**
 * The On TV now sheet: a row per channel with what is on now (a thin bar for how far in)
 * and what is next. A tap on a channel offers the house's TVs; a tap on one puts it on,
 * through the Watch on TV chain (backend media/watch.py `watch_live`).
 *
 * @param {() => object|null} liveOf the face's last read of /api/live-tv/channels
 * @param {object} w the face (its `paintLive` repaints this sheet when a read lands)
 * @param {{targets?: () => Promise<object[]>, watch?: (target: string, channel: string) => Promise<object>, now?: () => number}} [io]
 */
export function liveTvSheet(liveOf, w = {}, io = {}) {
  const now = io.now ?? (() => Date.now());
  const targetsOf = io.targets ?? (async () => {
    try {
      return (await getJson('/api/media/watch/targets'))?.targets ?? [];
    } catch {
      return [];
    }
  });
  const watch = io.watch ?? ((target, channel) => postJson('/api/live-tv/watch', { target, channel }, 60_000));
  const list = rows([]);
  const note = sheetNote('');
  let targets = [];
  let picked = null;
  let busy = false;

  async function put(target, channel) {
    if (busy) return;
    busy = true;
    setText(note, tr('liveTv.starting', { tv: target.name }));
    try {
      const done = await watch(target.name, channel.id);
      const failed = (done?.steps ?? []).find((step) => !step.ok);
      setText(note, done?.ok ? tr('liveTv.started', { channel: channel.name, tv: target.name })
        : failed?.detail ?? tr('liveTv.failed', { tv: target.name }));
    } catch (error) {
      setText(note, error?.status && error.status < 500 && error.message ? error.message : tr('liveTv.failed', { tv: target.name }));
    } finally {
      busy = false;
    }
  }

  function channelRow(channel, at) {
    const head = rowName(channel.number != null ? `${channel.number} · ${channel.name}` : channel.name);
    const title = rowLevel();
    // An antenna channel with no guide says nothing rather than "Nothing on": something is.
    setText(title, channel.now || channel.source !== 'antenna' ? programTitle(channel.now) : (channel.affiliate ?? ''));
    const fill = el('span', { style: { display: 'block', height: '100%', width: `${Math.round(liveProgress(channel.now, at) * 100)}%`, background: 'currentColor', borderRadius: '2px' } });
    const bar = el('span', { style: { display: 'block', height: '3px', marginTop: '6px', borderRadius: '2px', background: 'rgba(127, 127, 127, 0.3)' }, children: [fill] });
    const next = channel.next ? el('span', { style: { display: 'block', opacity: '0.7', marginTop: '4px' }, text: tr('liveTv.next', { time: formatTime(new Date(channel.next.start)), title: programTitle(channel.next) }) }) : null;
    const line = el('span', { style: { display: 'flex', justifyContent: 'space-between', gap: '12px' }, children: [head, title] });
    const open = rowOpen([el('span', { style: { display: 'block', width: '100%', textAlign: 'start' }, children: [line, bar, ...(next ? [next] : [])] })],
      () => { picked = picked === channel.id ? null : channel.id; paint(); }, channel.name);
    const children = [row([open], ['hd-win__row--solo'])];
    if (picked === channel.id) {
      const tvs = liveTargets(targets);
      children.push(tvs.length
        ? chips(tvs.map((target) => chip(tr('liveTv.watchOn', { tv: target.name }), () => put(target, channel), { iconName: 'mediaPlayer' })))
        : sheetNote(tr('liveTv.noTvs')));
    }
    return children;
  }

  function paint() {
    const live = liveOf();
    const groups = liveGroups(live).filter((g) => g.channels.length);
    const at = now();
    // With both sources, each under its name: the antenna's, then the house's own.
    const named = groups.length > 1;
    list.replaceChildren(...groups.flatMap((g) => [
      ...(named ? [label(tr(g.id === 'antenna' ? 'liveTv.group.antenna' : 'liveTv.group.tunarr'))] : []),
      ...g.channels.flatMap((channel) => channelRow(channel, at)),
    ]));
    if (!busy && !note.textContent) setText(note, live && !groups.length ? tr('liveTv.empty') : '');
  }

  return {
    title: tr('liveTv.title'),
    icon: 'mediaPlayer',
    sections: [list, note],
    start() {
      w.paintLive = paint;
      void targetsOf().then((found) => { targets = found; paint(); });
      paint();
    },
    paint() { paint(); },
    destroy() { if (w.paintLive === paint) w.paintLive = null; },
  };
}
