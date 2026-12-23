/**
 * The Sports tile (#306), loaded only by a board that has one
 * (window-tiles.js `sportsPart`): out of the start-up bundle (NFR-2).
 *
 * The server says, per team the household follows, what to show now
 * (`GET /api/sports`, backend/homeframe/sports/service.py `view`): `live`,
 * `final` (for about a day), `next` (within the week) or `quiet`, with the game.
 * This reads it on mount and again when the server says (every 30 seconds
 * while a game is on, every five minutes otherwise; the server's own poller
 * decides what that costs ESPN, never the number of screens), and words it:
 *
 *   live    "Kraken vs PHI ●"   "2–1  12:34 - 2nd"   lit, with a quiet dot
 *   next    "Patriots at NYJ"   "Sun  10 AM · CBS"   the house's own clock
 *   final   "Kraken vs SJ"      "2–5  Final"
 *   quiet   "Sound"          "Next: Jan 10", or "No games soon", small
 *
 * One tile for every team: the one that matters most is shown (a game on,
 * then a final, then the soonest game, then the quiet ones), and a tap shows
 * the next team.
 */

import sheetUrl from './window-sports.css?url';
import { lazySheet } from '../core/lazy.js';
import { formatLocale, t } from '../core/i18n.js';
import { formatTime, houseTimeZone } from '../core/format.js';
import { getJson } from '../runtime/api.js';
import { sportsWords } from './sports-words.js';

/** After a read fails, how long until the next. */
const RETRY_MS = 60_000;
/** The fastest and slowest the server may ask a screen to come back. */
const ASK_MIN_S = 15;
const ASK_MAX_S = 15 * 60;

const ORDER = { live: 0, final: 1, next: 2, quiet: 3 };

/** The teams in the order the tile shows them. */
export function ordered(view) {
  const teams = Array.isArray(view?.teams) ? view.teams : [];
  const when = (team) => team.game?.start ?? team.next?.start ?? '9999';
  return [...teams].sort((a, b) => (ORDER[a.show] ?? 9) - (ORDER[b.show] ?? 9) || when(a).localeCompare(when(b)));
}

/** A calendar day in the house's zone, for "today" and "tomorrow". */
function dayKey(date, zone) {
  try {
    return new Intl.DateTimeFormat('en-CA', { timeZone: zone ?? undefined, year: 'numeric', month: '2-digit', day: '2-digit' }).format(date);
  } catch {
    return date.toDateString();
  }
}

function dayFormat(date, options) {
  const zone = houseTimeZone();
  try {
    return new Intl.DateTimeFormat(formatLocale(), { ...options, timeZone: zone ?? undefined }).format(date);
  } catch {
    return new Intl.DateTimeFormat(undefined, options).format(date);
  }
}

/** "Today", "Tomorrow" or "Sun"; past a week, "Jan 10". */
export function dayWords(start, now) {
  const date = new Date(start);
  const zone = houseTimeZone();
  const today = dayKey(new Date(now), zone);
  const day = dayKey(date, zone);
  if (day === today) return t('sports.tile.today');
  if (day === dayKey(new Date(now + 86_400_000), zone)) return t('sports.tile.tomorrow');
  if (date.getTime() - now < 6 * 86_400_000) return dayFormat(date, { weekday: 'short' });
  return dayFormat(date, { month: 'short', day: 'numeric' });
}

function against(team, game) {
  const other = game?.opponent?.abbr || game?.opponent?.short || game?.opponent?.name || '';
  if (!other) return team.short || team.name;
  return t(game.home ? 'sports.tile.vs' : 'sports.tile.at', { team: team.short || team.name, opponent: other });
}

/**
 * What the tile says for the team shown: `{ label, value, unit, on, live }`.
 * `index` is how many taps since the first team.
 */
export function sportsValue(view, index = 0, now = Date.now()) {
  if (!view) return { value: '—' };
  const teams = ordered(view);
  if (!teams.length) return { value: '', unit: t('sports.tile.noTeams') };
  const team = teams[((index % teams.length) + teams.length) % teams.length];
  const game = team.game;
  if (team.show === 'live' && game) {
    const score = game.score ? t('sports.tile.score', { team: game.score.team, opponent: game.score.opponent }) : '—';
    return { label: against(team, game), value: score, unit: game.status ? ` ${game.status}` : undefined, on: true, live: true, team: team.key };
  }
  if (team.show === 'final' && game) {
    const score = game.score ? t('sports.tile.score', { team: game.score.team, opponent: game.score.opponent }) : '';
    return { label: against(team, game), value: score, unit: ` ${t('sports.tile.final')}`, team: team.key };
  }
  if (team.show === 'next' && game) {
    const time = game.time_known === false ? t('sports.tile.tbd') : formatTime(game.start, { house: true });
    const where = game.network ? t('sports.tile.on', { time, network: game.network }) : time;
    return { label: against(team, game), value: dayWords(game.start, now), unit: ` ${where}`, team: team.key };
  }
  const later = team.next ? t('sports.tile.later', { day: dayWords(team.next.start, now) }) : t('sports.tile.none');
  return { label: team.short || team.name, value: '', unit: later, team: team.key };
}

/** The tile's label line: the team (and who they play), and the live dot. */
export function paintSports(tile, v) {
  const text = tile.label?.lastElementChild;
  if (text && v.label !== undefined && text.textContent !== v.label) text.textContent = v.label;
  tile.node.classList.toggle('is-live', Boolean(v.live));
  const words = v.live ? `${v.label ?? ''}. ${t('sports.tile.live')}` : null;
  if (words) tile.node.setAttribute('aria-description', words);
  else tile.node.removeAttribute('aria-description');
}

/**
 * Read the teams now and when the server says. `repaint` draws the tiles
 * again; `w.sports` holds the last answer (null until the first).
 */
export function installSports(w, repaint) {
  const io = w.sportsIo ?? { games: () => getJson('/api/sports') };
  let timer = null;
  let gone = false;
  let index = 0;
  w.sports = w.sports ?? null;
  w.sportsValue = (tile, now) => sportsValue(w.sports, index, now);
  w.paintSports = paintSports;
  w.nextSports = () => {
    index += 1;
    repaint();
  };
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
    timer = setTimeout(refresh, wait);
  }
  w.stopSports = () => {
    gone = true;
    clearTimeout(timer);
  };
  void refresh();
}

/** The tile's words and its stylesheet, in before it is drawn. */
export function ready() {
  return Promise.all([sportsWords(), lazySheet(sheetUrl)]);
}
