/**
 * A game somebody else wrote (#355, docs/GAME-PACKAGES.md), on the shared
 * screen that runs it (`packagedScreen`) and on a phone (`packagedPhone`).
 *
 * Its code runs in one place, the shared screen, inside the custom tiles'
 * sandbox (core/sandbox-frame.js). A phone draws the tree it was sent in the
 * same sandboxed frame with nothing of the game's in it, so it plays on phones
 * whose browser runs no custom tile (an iPhone), too. Everything both frames
 * say is checked in core/game-frame.js and again on the server.
 *
 * Players' names are written in by the frame's own page; the game knows its
 * players as "p1", "p2".
 */

import { createBridge, API } from '../../core/custom-tiles.js';
import { MOST, checkGame, checkPress, namesOf, seatsOf } from '../../core/game-frame.js';
import { getLocale, t } from '../../core/i18n.js';
import { sandboxFrame } from '../../core/sandbox-frame.js';
import * as hg from './parts.js';

/** Where a phone's frame comes from: the same page for every game and every phone. */
export const DRAW = '/api/games/packages/draw';
/** Nothing to show yet: a card with nothing on it. */
const EMPTY = { type: 'column', children: [] };

/** The author's words for a game, in this screen's language where they gave them. */
function wordsOf(about, tag = getLocale()) {
  const all = about?.translations ?? {};
  const own = Object.hasOwn(all, tag) ? all[tag] : all[tag.split('-')[0]];
  return { name: own?.name || about?.name || '', description: own?.description || about?.description || '' };
}

/** What a game is called: a package by its author's name for it, any other by ours. */
export function gameName(game) {
  return game?.package ? wordsOf(game.package).name : t(`games.${game?.game ?? game?.id}.name`);
}

/** What a game is, under its name in the list: a package says it is not Homeframe's. */
export function gameAbout(game) {
  if (!game.package) return t(`games.${game.id}.about`);
  const by = game.package.author ? t('games.package.by', { author: game.package.author }) : t('games.package.other');
  return [wordsOf(game.package).description, by].filter(Boolean).join(' ');
}

/** The screen's own colors, for the frame to draw in. */
function themeOf(node) {
  try {
    const style = getComputedStyle(node);
    return { text: style.color, muted: style.getPropertyValue('--hd-text-dim').trim(), accent: style.getPropertyValue('--hd-accent').trim() };
  } catch {
    return {};
  }
}

/** One frame and its bridge. `tell(type, value)` sends a value down when it changed. */
function framed({ src, title, kind, check, receive, init, ready, onStop, mount }) {
  let sent = {};
  const box = mount({
    src,
    title,
    className: `hd-games__frame is-${kind}`,
    onStop,
    connect: (port) => {
      sent = {};
      return createBridge({
        placement: { api: API, slots: {}, tile: 'game' },
        port,
        callService: () => Promise.reject(new Error('not_allowed')),
        most: MOST[kind],
        onStop,
        attached: () => box.frame.isConnected && !document.hidden,
        context: () => ({ size: 'm', locale: document.documentElement.lang || 'en', theme: themeOf(box.frame) }),
        extra: { check, receive, init, ready },
      });
    },
  });
  return {
    node: box.frame,
    close: () => box.close(),
    send: (message) => box.bridge?.send(message),
    tell(type, key, value) {
      const text = JSON.stringify(value);
      if (!box.bridge?.greeted || sent[type] === text) return;
      sent[type] = text;
      box.bridge.send({ type, [key]: value });
    },
  };
}

/**
 * The shared screen's half. `take(msg)` gets what the server sends this screen
 * alone (`run`: the round is this screen's, with what was saved; `input`: a
 * press), `nodes(...)` what the screen shows while it is played.
 *
 * What the game last said is kept for the round: a line that dropped loses
 * what was said meanwhile, and the server hands the round over again (`run`)
 * when the screen is back, so it is said again then.
 *
 * @param {object} deps `send` (to the game socket), `mount` (tests)
 */
export function packagedScreen({ send, mount = sandboxFrame }) {
  let live = null; // { key, frame }
  let handed = { round: null, saved: null };
  let latest = { session: null, view: null };
  let said = {}; // the round so far: { phones, scores, save, over }

  const say = (message) => send({ type: 'game', round: latest.session.round, ...message });

  /** Everything the round says now, for the seats still in it. */
  function sayAgain() {
    const here = new Set(seatsOf(latest.view, latest.session.players).map((seat) => seat.id));
    const still = (bySeat) => Object.fromEntries(Object.entries(bySeat ?? {}).filter(([seat]) => here.has(seat)));
    say({ ...said, phones: still(said.phones), scores: still(said.scores) });
  }

  const update = () => {
    const { session, view } = latest;
    live.frame.tell('names', 'names', namesOf(view, session.players));
    live.frame.tell('seats', 'seats', seatsOf(view, session.players));
  };

  function close() {
    live?.frame.close();
    live = null;
  }

  function open(session) {
    const { round } = session;
    const key = `${session.id}:${round}`;
    const mine = () => live?.key === key;
    said = {};
    live = { key, frame: null };
    live.frame = framed({
      src: session.frame,
      title: gameName(session),
      kind: 'run',
      mount,
      check: checkGame,
      receive: (message) => {
        if (!mine()) return;
        said = { ...said, ...message, phones: { ...said.phones, ...message.phones }, scores: { ...said.scores, ...message.scores } };
        if (message.save !== undefined) handed = { round, saved: message.save };
        say(message);
      },
      init: () => ({
        seats: seatsOf(latest.view, latest.session.players),
        saved: handed.round === round ? handed.saved : null,
      }),
      ready: () => { if (mine() && live.frame) update(); },
      onStop: (reason) => {
        if (!mine()) return;
        close();
        send({ type: 'stopped', round, reason });
      },
    });
  }

  return {
    take(msg) {
      if (msg.type === 'run') {
        if (live && live.key === `${latest.session.id}:${msg.round}`) sayAgain();
        else handed = { round: msg.round, saved: msg.saved ?? null };
      }
      else if (msg.type === 'input' && live && msg.round === latest.session?.round) {
        const input = { type: 'input', seat: msg.seat, id: msg.id };
        if (msg.value !== undefined) input.value = msg.value;
        live.frame.send(input);
      }
    },
    nodes(session, view, runs) {
      latest = { session, view };
      if (!runs) {
        close();
        return [hg.note('p', { attrs: { role: 'status' }, text: t('games.package.elsewhere') })];
      }
      if (live?.key !== `${session.id}:${session.round}`) {
        close();
        open(session);
      } else update();
      return live ? [live.frame.node] : [];
    },
    close,
  };
}

/** A phone's half: what this seat was sent, drawn; a press, sent back. */
export function packagedPhone({ send, mount = sandboxFrame }) {
  let live = null;
  let failed = null;
  let latest = null;

  const update = () => {
    live.frame.tell('names', 'names', namesOf(latest.view, latest.session.players));
    live.frame.tell('render', 'tree', latest.view?.tree ?? EMPTY);
  };

  function close() {
    live?.frame.close();
    live = null;
  }

  return {
    nodes(session, view) {
      latest = { session, view };
      if (failed === session.id) return [hg.note('p', { attrs: { role: 'alert' }, text: t('games.package.phoneFailed') })];
      if (live?.key !== session.id) {
        close();
        const mine = { key: session.id, frame: null };
        live = mine;
        mine.frame = framed({
          src: DRAW,
          title: gameName(session),
          kind: 'draw',
          mount,
          check: checkPress,
          receive: (press) => { if (live === mine) send(press); },
          ready: () => { if (live === mine && mine.frame) update(); },
          onStop: () => {
            if (live !== mine) return;
            failed = session.id;
            const old = mine.frame?.node;
            const said = hg.note('p', { attrs: { role: 'alert' }, text: t('games.package.phoneFailed') });
            old?.replaceWith(said);
            close();
          },
        });
      } else update();
      return [
        view?.tree ? null : hg.sub('p', { attrs: { role: 'status' }, text: t('games.package.wait') }),
        live.frame.node,
      ].filter(Boolean);
    },
    /** Another round, or another game: a fresh start. */
    close() {
      failed = null;
      close();
    },
  };
}
