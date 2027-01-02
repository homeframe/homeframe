/* Homeframe game packages: a game's own messages (docs/GAME-PACKAGES.md).
 *
 * This is Homeframe's code, not the game's. It runs twice, each time after the
 * tree's rules (tiles/assets/tree.js): in the keeper (tiles/assets/keeper.js),
 * where a game's message is checked on a thread of its own, and in the frame's
 * page (tiles/assets/host.js), where it is checked again before it goes up to
 * the screen. The server checks the same message once more
 * (games/packages/rules.py) before a phone hears any of it.
 *
 * A game says one thing besides its card: `{ type: 'game', phones, scores,
 * save, over }`, each part optional:
 *
 * - `phones`: what a phone shows, by seat: a tree like the screen's, or null;
 * - `scores`: whole numbers, by seat;
 * - `save`: a little plain data, handed back if the screen has to start again;
 * - `over`: true, once.
 *
 * A seat is "p1", "p2": all a game ever knows of a player. `{{p1}}` in its
 * text becomes that player's name here, in the page, after the text has left
 * the game for good.
 *
 * Written for old browsers: no arrow functions, no let. */
var HomeframeGame = (function () {
  'use strict';
  var LIMITS = { seats: 8, tree: 8000, save: 8000, depth: 6, values: 1000, score: 1000000, name: 40 };
  var SEAT = /^p[1-9][0-9]?$/;
  var KEY = /^[A-Za-z][A-Za-z0-9_-]{0,39}$/;
  var PARTS = ['v', 'type', 'phones', 'scores', 'save', 'over'];
  var MARK = /\{\{(p[1-9][0-9]?)\}\}/g;
  var has = Object.prototype.hasOwnProperty;
  var named = {};

  function Refused(why) { this.why = why; }

  function plain(value) {
    if (value === null || typeof value !== 'object') return false;
    var proto = Object.getPrototypeOf(value);
    return proto === Object.prototype || proto === null;
  }

  /** A copy of `{ seat: value }`, each seat well-formed and at most a table of them. */
  function bySeat(raw, name, each) {
    if (!plain(raw)) throw new Refused(name + ' is not an object');
    var seats = Object.keys(raw);
    if (seats.length > LIMITS.seats) throw new Refused(name + ' names more than ' + LIMITS.seats + ' seats');
    var out = {};
    for (var i = 0; i < seats.length; i += 1) {
      if (!SEAT.test(seats[i])) throw new Refused(name + ' names what is not a seat');
      out[seats[i]] = each(raw[seats[i]], seats[i]);
    }
    return out;
  }

  function phone(raw, seat) {
    if (raw === null) return null;
    var checked = HomeframeTree.check(raw);
    if (!checked.ok) throw new Refused('the phone of ' + seat + ': ' + checked.why);
    if (JSON.stringify(checked.tree).length > LIMITS.tree) throw new Refused('the phone of ' + seat + ' is more than ' + LIMITS.tree + ' characters');
    return checked.tree;
  }

  function score(raw, seat) {
    if (typeof raw !== 'number' || Math.floor(raw) !== raw || Math.abs(raw) > LIMITS.score) throw new Refused('the score of ' + seat + ' is not a whole number');
    return raw;
  }

  /** Plain data: null, true/false, numbers, text, lists and objects with simple keys. */
  function data(raw, depth, count) {
    count.n += 1;
    if (count.n > LIMITS.values) throw new Refused('save holds too many values');
    if (raw === null || raw === true || raw === false) return raw;
    if (typeof raw === 'number') {
      if (!isFinite(raw) || Math.abs(raw) > 1e15) throw new Refused('save holds a number that is too big');
      return raw;
    }
    if (typeof raw === 'string') {
      if (raw.length > LIMITS.save) throw new Refused('save is too big');
      return raw;
    }
    if (depth >= LIMITS.depth) throw new Refused('save is too deep');
    var out;
    var i;
    if (Array.isArray(raw)) {
      if (raw.length > LIMITS.values) throw new Refused('save holds too many values');
      out = [];
      for (i = 0; i < raw.length; i += 1) out.push(data(raw[i], depth + 1, count));
      return out;
    }
    if (!plain(raw)) throw new Refused('save is not plain data');
    var keys = Object.keys(raw);
    if (keys.length > LIMITS.values) throw new Refused('save holds too many values');
    out = {};
    for (i = 0; i < keys.length; i += 1) {
      if (!KEY.test(keys[i])) throw new Refused('save has a key that is not a simple name');
      out[keys[i]] = data(raw[keys[i]], depth + 1, count);
    }
    return out;
  }

  /** `{ ok: true, message }` with a copy of known parts only, or `{ ok: false, why }`. Never throws. */
  function check(raw) {
    try {
      if (!plain(raw) || raw.type !== 'game') throw new Refused('not a game message');
      var keys = Object.keys(raw);
      for (var i = 0; i < keys.length; i += 1) {
        if (PARTS.indexOf(keys[i]) === -1) throw new Refused('a game has no ' + String(keys[i]).slice(0, 24));
      }
      var out = { type: 'game' };
      if (has.call(raw, 'phones')) out.phones = bySeat(raw.phones, 'phones', phone);
      if (has.call(raw, 'scores')) out.scores = bySeat(raw.scores, 'scores', score);
      if (has.call(raw, 'save')) {
        out.save = data(raw.save, 0, { n: 0 });
        if (JSON.stringify(out.save).length > LIMITS.save) throw new Refused('save is more than ' + LIMITS.save + ' characters');
      }
      if (has.call(raw, 'over')) {
        if (raw.over !== true) throw new Refused('over is not true');
        out.over = true;
      }
      return { ok: true, message: out };
    } catch (error) {
      return { ok: false, why: error instanceof Refused ? error.why : 'not a game message' };
    }
  }

  /** Who sits where (from the page around the frame): kept here, never passed on. */
  function names(raw) {
    named = {};
    if (!plain(raw)) return;
    for (var seat in raw) {
      if (has.call(raw, seat) && SEAT.test(seat) && typeof raw[seat] === 'string') named[seat] = raw[seat].slice(0, LIMITS.name);
    }
  }

  /** Text with each `{{p1}}` as that player's name, set apart so its direction stays its own. */
  function words(text) {
    return text.replace(MARK, function (mark, seat) {
      return has.call(named, seat) ? '\u2068' + named[seat] + '\u2069' : '?';
    });
  }

  return {
    LIMITS: LIMITS, check: check, names: names, words: words,
    // What the page around the frame may pass down to a game besides what it passes to a tile.
    DOWN: ['seats', 'input']
  };
})();
