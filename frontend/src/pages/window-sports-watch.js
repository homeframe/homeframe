/**
 * "Watch on <TV>" from the Sports tile (#311), loaded only when a tile showing
 * a game that is on (or starts within half an hour) is pressed: out of the
 * start-up bundle, and out of the tile's own part too.
 *
 * The server says which TV apps carry the game (backend/homeframe/sports/
 * watch.py: ESPN's network, "CBS", matched to Paramount+ and the live-TV
 * services) and which of them each TV has (`GET /api/sports/watch/<team>`).
 * A press wakes that TV and opens that app (`POST /api/sports/watch`). It
 * never says the game will be on: finding it in the app is the person's.
 * With no TV that has one, the sheet says which app would carry it.
 */

import { el } from '../core/dom.js';
import { formatLocale, t } from '../core/i18n.js';
import { getJson, postJson } from '../runtime/api.js';
import { chip, chips, label, sheetNote } from './window-parts.js';
import { sportsValue } from './window-sports.js';

/** "A, B or C" in the screen's language. */
function either(names) {
  try {
    return new Intl.ListFormat(formatLocale(), { type: 'disjunction' }).format(names);
  } catch {
    return names.join(', ');
  }
}

/** What the sheet says when no TV can open the game (`offers` is the server's answer). */
export function noTvWords(offers) {
  if (offers?.missing?.length) return t('sports.watch.noApp', { apps: either(offers.missing) });
  if (offers?.network) return t('sports.watch.noCarrier', { network: offers.network });
  return t('sports.watch.unknown');
}

/**
 * The sheet, as window-open.js `openBuilt` takes it. `index` is the tile's
 * press count (which team it shows); `onNext` shows the tile's next team (none
 * with one team); `io` is for the tests.
 */
export function watchSheet(w, view, index, { io = null, onNext = null } = {}) {
  const calls = io ?? {
    offers: (key) => getJson(`/api/sports/watch/${encodeURIComponent(key)}`),
    watch: (body) => postJson('/api/sports/watch', body),
  };
  const v = sportsValue(view, index);
  const key = v.team;
  const score = el('div', { class: 'hd-sports-watch__now', children: [el('strong', { text: v.value || '' }), el('span', { text: (v.unit ?? '').trim() })] });
  const buttons = chips([], 'hd-sports-watch__apps');
  const note = sheetNote(t('sports.watch.looking'));
  const said = sheetNote('');
  let gone = false;

  async function open(tv, app, button) {
    button.disabled = true;
    said.textContent = t('sports.watch.opening', { app: app.name, tv: tv.name });
    try {
      await calls.watch({ team: key, tv: tv.tv, package: app.package });
      if (!gone) said.textContent = t('sports.watch.opened', { app: app.name, tv: tv.name });
    } catch (error) {
      if (!gone) said.textContent = error?.message || t('sports.watch.failed');
    } finally {
      button.disabled = false;
    }
  }

  function paintOffers(offers) {
    const tvs = Array.isArray(offers?.tvs) ? offers.tvs : [];
    if (!offers?.on) {
      note.textContent = t('sports.watch.notNow');
      buttons.replaceChildren();
      return;
    }
    if (!tvs.length) {
      note.textContent = noTvWords(offers);
      buttons.replaceChildren();
      return;
    }
    note.textContent = t('sports.watch.hint');
    buttons.replaceChildren(...tvs.flatMap((tv) => tv.apps.map((app, i) => {
      const button = chip(t('sports.watch.on', { app: app.name, tv: tv.name }), () => open(tv, app, button), { solid: i === 0 && tv === tvs[0] });
      return button;
    })));
  }

  return {
    title: v.label || t('sports.watch.title'),
    icon: 'mediaPlayer',
    kind: 'sports-watch',
    sections: [score, label(t('sports.watch.label')), buttons, note, said, ...(onNext ? [chips([chip(t('sports.watch.next'), onNext)])] : [])],
    start() {
      calls.offers(key).then((offers) => { if (!gone) paintOffers(offers); }, () => {
        if (!gone) note.textContent = t('sports.watch.failed');
      });
    },
    paint() {},
    destroy() {
      gone = true;
    },
  };
}
