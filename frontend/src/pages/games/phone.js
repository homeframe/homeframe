/**
 * A phone as a game's controller (`/play`, backend api/games.py): any phone's
 * browser, no app, no account.
 *
 * It joins with the QR code's secret (`?j=`, taken out of the address at
 * once) or the short code typed from the screen. A signed-in Homeframe phone
 * joins as its person without a word; any other phone is asked for a name and
 * plays as a guest. The player token is kept in this browser
 * (`localStorage`), so a phone that slept, or a page that reloaded, comes back
 * to the same seat; a game that ended forgets it.
 *
 * What it shows is this player's alone: the game's private view
 * (./quiz.js, ./trivia.js `phone`), their score, what they earned.
 */

import { el } from '../../core/dom.js';
import { deviceLocales, loadCatalogs, resolveLocale, setLocale, t } from '../../core/i18n.js';
import { postJson } from '../../runtime/api.js';
import { gameSocket } from './io.js';
import { VIEWS } from './catalog.js';
import { ranked } from './screen.js';
import { styles } from './sheet.js';
import { gameName, packagedPhone } from './packaged.js';
import * as hg from './parts.js';

const KEY = 'hd.games.player';
const CODE = /^[A-Z0-9]{4,8}$/;

function remembered(storage) {
  try {
    const kept = JSON.parse(storage?.getItem(KEY) ?? 'null');
    return kept && typeof kept.token === 'string' ? kept : null;
  } catch {
    return null;
  }
}

/** The browser's own voice for a spelling word, once per question; false: none here. */
export function makeSpeaker(win = globalThis.window) {
  const said = new Set();
  return (text, lang, once = null) => {
    const synth = win?.speechSynthesis;
    const Utterance = win?.SpeechSynthesisUtterance;
    if (!synth || !Utterance || !text) return false;
    if (once && said.has(once)) return true;
    if (once) said.add(once);
    try {
      synth.cancel();
      const line = new Utterance(text);
      if (lang) line.lang = lang;
      line.rate = 0.85;
      synth.speak(line);
    } catch {
      return false;
    }
    return true;
  };
}

/**
 * @param {object} deps `search` (the address's query), `storage`, `post`,
 *   `socket`, `speak` (tests pass stand-ins)
 */
export function createPlayPage({ search = '', storage = globalThis.localStorage, post = postJson, socket = gameSocket, speak = makeSpeaker(), clearAddress = () => {} } = {}) {
  const params = new URLSearchParams(search);
  let secret = params.get('j') || null;
  if (secret) clearAddress();
  let kept = remembered(storage);
  let conn = null;
  let state = null;
  let status = 'idle';
  let said = '';
  let busy = false;
  let askName = false;

  const root = hg.frame('main', { class: 'hd-games--phone', attrs: { 'data-surface': 'phone' } });

  const packaged = packagedPhone({ send: (move) => conn?.send({ type: 'move', move }) });

  const keep = (value) => {
    kept = value;
    try {
      if (value) storage?.setItem(KEY, JSON.stringify(value));
      else storage?.removeItem(KEY);
    } catch { /* private browsing: this tab only */ }
  };

  function connect() {
    conn?.close();
    status = 'connecting';
    conn = socket({
      hello: { player: kept.token },
      onMessage: (msg) => {
        if (msg?.type === 'state') {
          state = msg;
          status = 'open';
          draw();
        }
      },
      onStatus: (next) => {
        if (next === 'ended') {
          keep(null);
          conn = null;
          status = 'ended';
          state = null;
        } else status = next === 'open' ? (state ? 'open' : 'connecting') : next;
        draw();
      },
    });
  }

  async function join({ code = null, name = '' } = {}) {
    if (busy) return;
    busy = true;
    said = '';
    draw();
    try {
      const body = secret ? { secret } : { code };
      if (name) body.name = name;
      const answer = await post('/api/games/join', body);
      keep({ token: answer.token, session: answer.session });
      secret = null;
      askName = false;
      connect();
    } catch (error) {
      const code = error?.code ?? 'failed';
      askName = askName || code === 'name_needed';
      said = t(`games.phone.error.${code}`) === `games.phone.error.${code}` ? t('games.phone.error.failed') : t(`games.phone.error.${code}`);
      if (code === 'no_game' || code === 'over') secret = null;
    } finally {
      busy = false;
      draw();
    }
  }

  function joinForm() {
    const code = el('input', {
      class: ['hd-input', 'hd-games__input'],
      attrs: { type: 'text', inputmode: 'text', autocomplete: 'off', autocapitalize: 'characters', maxlength: '8', 'aria-label': t('games.phone.code'), placeholder: t('games.phone.code'), dir: 'ltr' },
    });
    const name = el('input', {
      class: ['hd-input', 'hd-games__input'],
      attrs: { type: 'text', autocomplete: 'nickname', maxlength: '20', 'aria-label': t('games.phone.name'), placeholder: t('games.phone.name'), dir: 'auto' },
    });
    const go = hg.btn('button', { class: ['is-primary'], attrs: { type: 'submit', disabled: busy }, text: busy ? t('games.phone.joining') : t('games.phone.join') });
    const form = hg.form('form', { children: [secret ? null : code, askName || !secret ? name : null, go] });
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const typed = code.value.trim().toUpperCase();
      if (!secret && !CODE.test(typed)) {
        said = t('games.phone.error.no_game');
        draw();
        return;
      }
      void join({ code: secret ? null : typed, name: name.value.trim() });
    });
    return form;
  }

  function lobby(session, you) {
    const parts = [
      hg.big('p', { text: t('games.phone.welcome', { name: you.name }) }),
      hg.sub('p', { attrs: { dir: 'auto' }, text: gameName(session) }),
      hg.label('p', { text: t('games.players', { count: session.players.length }) }),
      el('ul', { class: 'hd-games__names', children: session.players.map((p) => el('li', { attrs: { dir: 'auto' }, text: p.name })) }),
    ];
    if (session.may_start) {
      parts.push(hg.btn('button', { class: ['is-primary'], attrs: { type: 'button' }, text: t('games.start'), on: { click: () => conn?.send({ type: 'start' }) } }));
    } else {
      parts.push(hg.sub('p', { attrs: { role: 'status' }, text: t('games.phone.waiting') }));
    }
    return parts;
  }

  function results(session, you) {
    const order = ranked(session.players);
    const place = order.findIndex((p) => p.id === you.id) + 1;
    const mine = order[place - 1];
    const parts = [
      hg.big('p', { text: t('games.phone.score', { score: mine?.score ?? 0 }) }),
      place ? hg.sub('p', { text: t('games.phone.place', { place, count: order.length }) }) : null,
      session.paid?.points ? hg.note('p', { text: t('games.paidPoints', { name: you.name, count: session.paid.points }) }) : null,
      session.paid?.minutes ? hg.note('p', { text: t('games.paidMinutes', { name: you.name, count: session.paid.minutes }) }) : null,
    ];
    if (session.may_start) {
      parts.push(hg.btn('button', { class: ['is-primary'], attrs: { type: 'button' }, text: t('games.again'), on: { click: () => conn?.send({ type: 'start' }) } }));
    }
    return parts.filter(Boolean);
  }

  function draw() {
    const parts = [hg.heading('h1', { text: t('games.title') })];
    if (status === 'lost') parts.push(hg.status('p', { attrs: { role: 'status' }, text: t('games.lost') }));
    if (!(state?.session?.package && state.session.phase === 'playing')) packaged.close();
    if (state && kept) {
      const { session, you, view } = state;
      if (session.phase === 'lobby') parts.push(...lobby(session, you));
      else if (session.phase === 'playing') {
        const module = VIEWS[session.game];
        if (session.package) parts.push(...packaged.nodes(session, view));
        else if (module) parts.push(module.phone(view, { session, send: (move) => conn?.send({ type: 'move', move }), speak }));
      } else parts.push(...results(session, you));
      parts.push(hg.btn('button', {
        class: ['is-quiet'], attrs: { type: 'button' }, text: t('games.phone.leave'),
        on: { click: () => { conn?.send({ type: 'leave' }); conn?.close(); conn = null; keep(null); state = null; status = 'idle'; draw(); } },
      }));
    } else if (kept && status === 'connecting') {
      parts.push(hg.status('p', { attrs: { role: 'status' }, text: t('games.connecting') }));
    } else {
      if (status === 'ended') parts.push(hg.note('p', { attrs: { role: 'status' }, text: t('games.phone.ended') }));
      parts.push(hg.sub('p', { text: t('games.phone.title') }), joinForm());
    }
    if (said) parts.push(hg.note('p', { class: 'is-error', attrs: { role: 'alert' }, text: said }));
    // In place: a drawing pad or a guess being typed stays put (./parts.js).
    hg.placeChildren(root, parts);
    root.dataset.phase = state?.session?.phase ?? 'join';
  }

  return {
    node: root,
    start() {
      // A link from a QR code is a new game: it wins over a seat kept from before.
      if (secret) {
        keep(null);
        void join();
      } else if (kept) connect();
      draw();
    },
    destroy() {
      packaged.close();
      conn?.close();
    },
    _state: () => ({ state, status, kept, secret, askName }),
  };
}

export async function mountPlay(mountPoint) {
  await setLocale(resolveLocale({ device: deviceLocales() }));
  await Promise.all([styles(), loadCatalogs()]);
  document.title = t('games.title');
  const page = createPlayPage({
    search: globalThis.location?.search ?? '',
    clearAddress: () => globalThis.history?.replaceState?.(null, '', globalThis.location.pathname),
  });
  mountPoint.replaceChildren(page.node);
  page.start();
  return page;
}
