/**
 * The Sports tile (#306), loaded only by a board that has one
 * (window-tiles.js): out of the start-up bundle (NFR-2), which holds nothing
 * of the tile but the check for it and one call per paint (`w.paintSports`).
 *
 * The server says, per team the household follows, what to show now
 * (`GET /api/sports`, backend/homeframe/sports/service.py `view`): `live`,
 * `final` (for about a day), `next` (within the week) or `quiet`, with the game.
 * This reads it on mount and again when the server says (every 30 seconds
 * while a game is on, every five minutes otherwise; the server's own poller
 * decides what that costs ESPN, never the number of screens), and words it:
 *
 *   live    "Kraken vs PHI ●"   "2–1  12:34 - 2nd"     lit, with a quiet dot
 *   next    "Patriots at NYJ"   "Sun  10:00 AM · CBS"  the house's own clock
 *   final   "Kraken vs SJ"      "2–5  Final"
 *   quiet   "Sound FC"          "Next: Jan 10", or "No games soon", small
 *
 * One tile for every team: the one that matters most is shown (a game on,
 * then a final, then the soonest game, then the quiet ones), and a press
 * shows the next team. While the team shown has a game on, or one starting
 * within half an hour (the server's `watch`, #311), a press opens "Watch on
 * <TV>" instead (./window-sports-watch.js, its own part), whose "Next team"
 * goes on to the next.
 */

import sheetUrl from './window-sports.css?url';
import { lazySheet } from '../core/lazy.js';
import { el, icon } from '../core/dom.js';
import { formatLocale, t } from '../core/i18n.js';
import { clockIsTwelveHour } from '../core/format.js';
import { getJson } from '../runtime/api.js';
import { sportsWords } from './sports-words.js';

/** After a read fails, how long until the next. */
const RETRY_MS = 60_000;
/** The fastest and slowest the server may ask a screen to come back. */
const ASK_MIN_S = 15;
const ASK_MAX_S = 15 * 60;
const DAY_MS = 86_400_000;

/** A cup on a stem, in the window's stroked glyph language (core/icons.js). */
const TROPHY = { d: 'M8 4h8v5a4 4 0 0 1-8 0V4ZM8 6H5v1a3 3 0 0 0 3 3M16 6h3v1a3 3 0 0 1-3 3M12 13v4M9 20.2h6M10 17h4v3.2', stroke: true };

const ORDER = { live: 0, final: 1, next: 2, quiet: 3 };

/** The teams in the order the tile shows them. */
export function ordered(view) {
  const teams = Array.isArray(view?.teams) ? view.teams : [];
  const when = (team) => team.game?.start ?? team.next?.start ?? '9999';
  return [...teams].sort((a, b) => (ORDER[a.show] ?? 9) - (ORDER[b.show] ?? 9) || when(a).localeCompare(when(b)));
}

function format(date, options, zone) {
  try {
    return new Intl.DateTimeFormat(formatLocale(), { ...options, timeZone: zone || undefined }).format(date);
  } catch {
    return new Intl.DateTimeFormat(formatLocale(), options).format(date);
  }
}

/** A calendar day in the house's zone, for "today" and "tomorrow". */
const dayKey = (date, zone) => format(date, { year: 'numeric', month: 'numeric', day: 'numeric' }, zone);

/** "Today", "Tomorrow" or "Sun"; a week or more ahead, "Jan 10". In the house's zone. */
export function dayWords(start, now, zone = null) {
  const date = new Date(start);
  const day = dayKey(date, zone);
  if (day === dayKey(new Date(now), zone)) return t('sports.tile.today');
  if (day === dayKey(new Date(now + DAY_MS), zone)) return t('sports.tile.tomorrow');
  if (date.getTime() - now < 6 * DAY_MS) return format(date, { weekday: 'short' }, zone);
  return format(date, { month: 'short', day: 'numeric' }, zone);
}

/** "10:00 AM" on the house's clock: its zone, and the 12- or 24-hour clock it chose. */
export function timeWords(start, zone = null) {
  return format(new Date(start), { hour: 'numeric', minute: '2-digit', hour12: clockIsTwelveHour() }, zone);
}

function against(team, game) {
  const name = team.short || team.name;
  const other = game?.opponent?.abbr || game?.opponent?.short || game?.opponent?.name || '';
  return other ? t(game.home ? 'sports.tile.vs' : 'sports.tile.at', { team: name, opponent: other }) : name;
}

function scoreOf(game) {
  return game.score ? t('sports.tile.score', { team: game.score.team, opponent: game.score.opponent }) : '—';
}

/**
 * What the tile says for the team shown: `{ label, value, unit, on, live, team }`.
 * `index` is how many presses since the first team.
 */
export function sportsValue(view, index = 0, now = Date.now()) {
  if (!view) return { value: '—' };
  const teams = ordered(view);
  if (!teams.length) return { value: '', unit: t('sports.tile.noTeams') };
  const team = teams[((index % teams.length) + teams.length) % teams.length];
  const { game } = team;
  const zone = view.zone ?? null;
  const watch = team.watch ? { watch: true } : {};
  if (team.show === 'live' && game) {
    return { label: against(team, game), value: scoreOf(game), unit: game.status ? ` ${game.status}` : undefined, on: true, live: true, team: team.key, ...watch };
  }
  if (team.show === 'final' && game) {
    return { label: against(team, game), value: scoreOf(game), unit: ` ${t('sports.tile.final')}`, team: team.key };
  }
  if (team.show === 'next' && game) {
    const time = game.time_known === false ? t('sports.tile.tbd') : timeWords(game.start, zone);
    // An antenna channel it is on (#314): "CBS 7.1", by the HDHomeRun's network map.
    const network = game.network && game.antenna?.number ? t('sports.tile.network', { network: game.network, channel: game.antenna.number }) : game.network;
    const where = network ? t('sports.tile.on', { time, network }) : time;
    // A playoff game says its round over the time, which has no room for it ("Wild Card · Patriots at NYJ").
    const who = against(team, game);
    const label = game.round ? t('sports.tile.round', { round: game.round, rest: who }) : who;
    return { label, value: dayWords(game.start, now, zone), unit: ` ${where}`, team: team.key, ...watch };
  }
  const later = team.next ? t('sports.tile.later', { day: dayWords(team.next.start, now, zone) }) : t('sports.tile.none');
  return { label: team.short || team.name, value: '', unit: later, team: team.key };
}

/**
 * Draw one tile (`{ tile, node, value, label }`, window-tiles.js `tileButton`)
 * from what `sportsValue` says; any other kind of tile is left alone. Called
 * after the board's own paint, so what it sets is what stays.
 */
export function paintTile(drawn, v, onPress) {
  if (drawn?.tile?.kind !== 'sports') return;
  const { node, label, value } = drawn;
  if (!node.dataset.sports) {
    // Once per tile: its glyph (the start-up icons have no trophy to spare), and its press.
    node.dataset.sports = '1';
    label?.querySelector('svg')?.replaceWith(icon(TROPHY));
    node.addEventListener('click', onPress);
  }
  const text = label?.lastElementChild;
  if (text && v.label !== undefined && text.textContent !== v.label) text.textContent = v.label;
  if (value && value.textContent !== `${v.value}${v.unit ?? ''}`) {
    value.replaceChildren(el('span', { text: v.value }), ...(v.unit ? [el('small', { text: v.unit })] : []));
  }
  node.classList.toggle('is-on', Boolean(v.on));
  node.classList.toggle('is-live', Boolean(v.live));
  if (v.live) node.setAttribute('aria-description', t('sports.tile.live'));
  else node.removeAttribute('aria-description');
}

/**
 * Read the teams now and when the server says, and draw them on every paint.
 * `repaint` draws the board's tiles again (the phone's, on a phone); `w.sports` holds the last answer
 * (null until the first). The reads stop with the board (`w.stopPower`), or
 * once its window is off the page: a board torn down before this part
 * arrived reads once, then never again.
 */
export async function installSports(w, repaint = () => (w.phone ? w.paintPhone?.(w.live.states) : w.paintTiles(w.live.states))) {
  await ready();
  const io = w.sportsIo ?? { games: () => getJson('/api/sports') };
  let timer = null;
  let gone = false;
  let index = 0;
  w.sports ??= null;
  const next = () => {
    if (w.justSwiped?.()) return;
    index += 1;
    repaint();
  };
  w.nextSports = next;
  const press = () => {
    if (w.justSwiped?.()) return;
    if (sportsValue(w.sports, index).watch && w.openBuilt) openWatch(w, index, next);
    else next();
  };
  w.paintSports = (drawn) => paintTile(drawn, sportsValue(w.sports, index), press);
  async function refresh() {
    let wait = RETRY_MS;
    try {
      const view = await io.games();
      if (gone) return;
      w.sports = view && typeof view === 'object' ? view : { teams: [] };
      const ask = Number(view?.ask_again);
      if (Number.isFinite(ask)) wait = Math.min(ASK_MAX_S, Math.max(ASK_MIN_S, ask)) * 1000;
    } catch {
      // The last answer stays: a score from a minute ago beats a dash.
      if (gone) return;
    }
    repaint();
    timer = setTimeout(() => (w.root?.isConnected === false ? stop() : refresh()), wait);
  }
  function stop() {
    gone = true;
    clearTimeout(timer);
  }
  const stopBoard = w.stopPower;
  w.stopPower = () => {
    stop();
    stopBoard?.();
  };
  await refresh();
}

/** "Watch on <TV>" for the team the tile shows: its own part, fetched on the press. */
function openWatch(w, index, next) {
  const at = w.nav?.path?.();
  import('./window-sports-watch.js').then(({ watchSheet }) => {
    if (w.nav?.path?.() !== at) return;
    const teams = Array.isArray(w.sports?.teams) ? w.sports.teams.length : 0;
    w.openBuilt(watchSheet(w, w.sports, index, {
      onNext: teams > 1 ? () => {
        w.closeSheet?.();
        next();
      } : null,
    }));
  }, (error) => console.error('homeframe: the sheet could not be loaded', error));
}

/** The tile's words and its stylesheet, in before it is drawn. */
export function ready() {
  return Promise.all([sportsWords(), lazySheet(sheetUrl)]);
}
