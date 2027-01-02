/**
 * The shared game screen (#355): on a wall or tablet in its board's sheet
 * (the house menu's Games, window-menu.js), and on Homeframe for TV as a page
 * of its own (`/games/screen`, ./tv.js). Everybody looks at this one.
 *
 * - No game: the games to pick, then the picked one's choices and Open.
 * - The lobby: the QR code a phone's camera joins with (`/play?j=…`), the
 *   short code to type instead, who has joined (faces and names), Start.
 * - Playing: the game's own shared view (./quiz.js, ./trivia.js,
 *   ./sketch.js, ./photos.js), Next or
 *   Finish now, End.
 * - Scores: who won, what a kid earned, Play again.
 *
 * Every state the server sends is drawn whole; the focused button keeps its
 * focus across a redraw (by its `data-key`), so the remote's highlight on a
 * TV stays put while the clock ticks.
 */

import { el } from '../../core/dom.js';
import { t } from '../../core/i18n.js';
import { gameSocket, joinUrl, shortAddress } from './io.js';
import { VIEWS, optionLabel, optionWords } from './catalog.js';
import { face } from './parts.js';
import { runsGames } from '../../core/game-frame.js';
import { gameAbout, gameName, packagedScreen } from './packaged.js';
import * as hg from './parts.js';

const SVG = 'http://www.w3.org/2000/svg';
/** Games that go a question or a turn at a time: the screen's Next moves on (the quiz has Finish now). */
const STEPPED = new Set(['trivia', 'photos', 'sketch']);
/** Why a game is shown and not offered, where it isn't the guest screen. */
const WHY = { no_photos: 'games.why.no_photos', no_sandbox: 'games.why.no_sandbox' };

/** An SVG of the join code (the `qrcode` package, fetched only here). */
export async function qrSvg(text, loadQr = () => import('qrcode')) {
  const { default: QRCode } = await loadQr();
  const code = QRCode.create(text, { errorCorrectionLevel: 'M' });
  const size = code.modules.size;
  const quiet = 4;
  let d = '';
  for (let row = 0; row < size; row += 1) {
    for (let col = 0; col < size; col += 1) {
      if (code.modules.get(row, col)) d += `M${col + quiet} ${row + quiet}h1v1h-1z`;
    }
  }
  const box = size + quiet * 2;
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('viewBox', `0 0 ${box} ${box}`);
  svg.setAttribute('class', 'hd-games__qr');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', t('games.join.qr'));
  svg.setAttribute('shape-rendering', 'crispEdges');
  const back = document.createElementNS(SVG, 'rect');
  back.setAttribute('width', String(box));
  back.setAttribute('height', String(box));
  back.setAttribute('fill', '#fff');
  const dark = document.createElementNS(SVG, 'path');
  dark.setAttribute('d', d);
  dark.setAttribute('fill', '#000');
  svg.append(back, dark);
  return svg;
}

/** Players best first; a tie keeps the order they joined in. */
export function ranked(players = []) {
  return players.map((p, i) => ({ p, i })).sort((a, b) => (b.p.score ?? 0) - (a.p.score ?? 0) || a.i - b.i).map((x) => x.p);
}

/**
 * @param {object} deps `canRun()` → whether this page can run a game somebody else
 *   wrote (core/game-frame.js); `pass()` → a screen token; `socket` (./io.js
 *   gameSocket, for tests); `origin` (where phones join); `loadQr` (tests);
 *   `onEnded()` when the socket gave up for good (the pass was refused)
 * @returns {{ node: HTMLElement, start(): void, destroy(): void, _state(): object }}
 */
export function createGameScreen({ pass, socket = gameSocket, origin = globalThis.location?.origin ?? '', loadQr, onEnded = () => {}, canRun = runsGames } = {}) {
  let conn = null;
  let status = 'connecting';
  let games = null; // the catalog, from `idle`
  let session = null;
  let view = null;
  let picked = null; // the game whose choices are open
  let chosen = {};
  let failed = null;
  let gone = false;
  let qrFor = null;
  let qrNode = null;

  const root = hg.frame('div', { attrs: { 'data-surface': 'screen' } });

  const send = (msg) => conn?.send(msg);
  const packaged = packagedScreen({ send });
  let runs = false; // this screen is the one that runs it
  const button = (key, text, onClick, { primary = false, disabled = false } = {}) => hg.btn('button', {
    class: [primary ? 'is-primary' : null],
    attrs: { type: 'button', disabled }, dataset: { key }, text,
    on: { click: onClick },
  });

  function take(msg) {
    if (gone || !msg) return;
    if (msg.type === 'idle') {
      games = (msg.games ?? []).filter((g) => VIEWS[g.id] || g.package);
      session = null;
      view = null;
    } else if (msg.type === 'state') {
      session = msg.session;
      view = msg.view;
      runs = msg.runs === true;
      picked = null;
    } else if (msg.type === 'refused') {
      failed = msg.code;
    } else if (msg.type === 'ended') {
      session = null;
    } else if (msg.type === 'run' || msg.type === 'input') {
      packaged.take(msg);
      return;
    }
    draw();
  }

  function drawPick() {
    if (picked) {
      const manifest = games.find((g) => g.id === picked);
      const groups = Object.entries(manifest?.options ?? {}).map(([key, values]) => el('div', {
        class: 'hd-games__choice', attrs: { role: 'group', 'aria-label': optionLabel(key) },
        children: [
          hg.label('span', { text: optionLabel(key) }),
          hg.chips('div', { children: values.map((value) => hg.chip('button', {
            class: (chosen[key] ?? values[0]) === value ? 'is-on' : null,
            attrs: { type: 'button', 'aria-pressed': String((chosen[key] ?? values[0]) === value) },
            dataset: { key: `opt-${key}-${value}` }, text: optionWords(key, value),
            on: { click: () => { chosen = { ...chosen, [key]: value }; draw(); } },
          })) }),
        ],
      }));
      return [
        hg.heading('h3', { attrs: { dir: 'auto' }, text: gameName(manifest) }),
        ...groups,
        el('div', { class: 'hd-games__actions', children: [
          button('open', t('games.open'), () => send({ type: 'open', game: picked, options: chosen }), { primary: true }),
          button('back', t('games.back'), () => { picked = null; draw(); }),
        ] }),
      ];
    }
    return [
      hg.heading('h3', { text: t('games.pick') }),
      el('div', { class: 'hd-games__cards', children: (games ?? []).map((g) => el('button', {
        class: ['hd-games__card', g.offered ? null : 'is-off'],
        attrs: { type: 'button', disabled: !g.offered }, dataset: { key: `game-${g.id}` },
        on: { click: () => { picked = g.id; chosen = {}; failed = null; draw(); } },
        children: [
          hg.name('span', { attrs: { dir: 'auto' }, text: gameName(g) }),
          hg.sub('span', { attrs: { dir: 'auto' }, text: g.offered ? gameAbout(g) : t(WHY[g.why] ?? 'games.notHere') }),
        ],
      })) }),
    ];
  }

  function players() {
    const list = session.players ?? [];
    return el('div', { class: 'hd-games__players', children: [
      hg.label('p', { attrs: { role: 'status' }, text: t('games.players', { count: list.length }) }),
      hg.chips('ul', { children: list.map((p) => hg.chip('li', {
        class: [p.here ? null : 'is-away'],
        children: [
          face(p),
          hg.name('span', { attrs: { dir: 'auto' }, text: p.name }),
          p.guest ? el('span', { class: 'hd-games__tag', text: t('games.guest') }) : null,
          p.here ? null : el('span', { class: 'hd-games__tag', text: t('games.away') }),
        ],
      })) }),
    ] });
  }

  function qr() {
    const url = joinUrl(origin, session.join);
    const holder = el('div', { class: 'hd-games__code' });
    if (qrFor === url && qrNode) holder.append(qrNode);
    else {
      qrFor = url;
      qrNode = null;
      qrSvg(url, loadQr).then((svg) => {
        if (qrFor !== url) return;
        qrNode = svg;
        if (holder.isConnected) holder.replaceChildren(svg);
      }, (error) => console.error('homeframe: the join code could not be drawn', error));
    }
    return el('div', { class: 'hd-games__join', children: [
      holder,
      el('div', { class: 'hd-games__joinwords', children: [
        hg.big('p', { text: t('games.join.scan') }),
        hg.sub('p', { text: t('games.join.code', { address: shortAddress(origin), code: session.code }) }),
        el('p', { class: 'hd-games__typed', attrs: { dir: 'ltr' }, text: session.code }),
      ] }),
    ] });
  }

  function drawSession() {
    const parts = [hg.heading('h3', { attrs: { dir: 'auto' }, text: gameName(session) })];
    if (session.phase === 'lobby') {
      parts.push(qr(), players(), el('div', { class: 'hd-games__actions', children: [
        button('start', t('games.start'), () => send({ type: 'start' }), { primary: true, disabled: !(session.players ?? []).length }),
        button('back', t('games.back'), () => send({ type: 'end' })),
      ] }));
    } else if (session.phase === 'playing') {
      const shown = session.package
        ? packaged.nodes(session, view, runs) : [VIEWS[session.game].shared(view, { session })];
      parts.push(...shown, el('div', { class: 'hd-games__actions', children: [
        STEPPED.has(session.game)
          ? button('next', t('games.next'), () => send({ type: 'next' }), { primary: true })
          : button('finish', t('games.finish'), () => send({ type: 'next' })),
        button('end', t('games.end'), () => send({ type: 'end' })),
      ] }));
    } else {
      const paid = session.paid ?? {};
      const names = Object.fromEntries((session.players ?? []).map((p) => [p.id, p.name]));
      parts.push(
        hg.label('p', { text: t('games.results') }),
        hg.rows('ol', { children: ranked(session.players).map((p) => hg.row('li', {
           children: [
            face(p),
            hg.name('span', { attrs: { dir: 'auto' }, text: p.name }),
            hg.score('span', { text: session.game === 'quiz' ? t('games.quiz.right', { count: p.score ?? 0 }) : t('games.points', { count: p.score ?? 0 }) }),
          ],
        })) }),
        ...Object.entries(paid).flatMap(([id, given]) => [
          given.points ? hg.note('p', { text: t('games.paidPoints', { name: names[id] ?? '', count: given.points }) }) : null,
          given.minutes ? hg.note('p', { text: t('games.paidMinutes', { name: names[id] ?? '', count: given.minutes }) }) : null,
        ]).filter(Boolean),
        el('div', { class: 'hd-games__actions', children: [
          button('again', t('games.again'), () => send({ type: 'start' }), { primary: true }),
          button('back', t('games.back'), () => send({ type: 'end' })),
        ] }),
      );
    }
    return parts;
  }

  function draw() {
    if (gone) return;
    const focusKey = root.contains(document.activeElement) ? document.activeElement?.dataset?.key : null;
    const parts = [];
    if (status !== 'open') {
      parts.push(hg.status('p', { attrs: { role: 'status' }, text: t(status === 'lost' ? 'games.lost' : 'games.connecting') }));
    }
    const error = session?.error ?? failed;
    if (error) parts.push(hg.note('p', { class: 'is-error', attrs: { role: 'alert' }, text: t(`games.error.${error}`) }));
    if (!(session?.package && session.phase === 'playing')) packaged.close();
    if (session) parts.push(...drawSession());
    else if (games) parts.push(...drawPick());
    // In place: a game's sandboxed frame taken out and put back would start over.
    hg.placeChildren(root, parts);
    root.dataset.phase = session?.phase ?? (picked ? 'setup' : 'pick');
    root.dataset.game = session?.game ?? picked ?? '';
    const again = focusKey ? root.querySelector(`[data-key="${focusKey}"]`) : null;
    if (again && !again.disabled) again.focus({ preventScroll: true });
  }

  return {
    node: root,
    async start() {
      draw();
      let token;
      try {
        token = await pass();
      } catch {
        onEnded();
        failed = 'failed';
        status = 'open';
        draw();
        return;
      }
      if (gone) return;
      conn = socket({
        hello: { screen: token, packages: canRun() },
        onMessage: take,
        onStatus: (next) => {
          status = next === 'ended' ? 'open' : next;
          if (next === 'ended') {
            session = null;
            failed = 'failed';
            onEnded();
          }
          draw();
        },
      });
    },
    destroy() {
      gone = true;
      packaged.close();
      conn?.close();
    },
    _state: () => ({ status, games, session, view, picked, chosen }),
  };
}
