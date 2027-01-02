/* Homeframe game packages: the game API, version 1 (docs/GAME-PACKAGES.md).
 *
 * Runs in the game's worker after the tile API (tiles/assets/worker.js), which
 * draws the shared screen (`homeframe.render`, `homeframe.on`), and before the
 * package's own screen.js and phone.js. It gives them `game`. Everything here
 * is a convenience over messages that are checked again outside the worker, so
 * nothing in this file is a boundary. */
(function () {
  'use strict';
  var FLUSH_MS = 200;
  var scope = self;
  var send = scope.postMessage.bind(scope);
  var draw = null;
  var startFn = null;
  var seatFns = [];
  var inputFns = [];
  var context = null;
  var seats = [];
  var states = {};
  var scores = {};
  var waiting = null;
  var timer = null;
  var last = 0;
  var over = false;

  function run(fn, a, b, c) {
    try { return fn(a, b, c); } catch (error) { setTimeout(function () { throw error; }, 0); return undefined; }
  }

  function flush() {
    timer = null;
    last = Date.now();
    var message = { v: 2, type: 'game' };
    for (var key in waiting) message[key] = waiting[key];
    waiting = null;
    send(message);
  }

  /** Everything said within a moment goes out as one message, the latest of each. */
  function later() {
    waiting = waiting || {};
    if (!timer) timer = setTimeout(flush, Math.max(0, FLUSH_MS - (Date.now() - last)));
    return waiting;
  }

  function sitting(seat) {
    for (var i = 0; i < seats.length; i += 1) if (seats[i].id === seat) return true;
    return false;
  }

  /** Whoever left is let go of: a message names at most a table of seats. */
  function forget() {
    [states, scores, waiting && waiting.phones].forEach(function (kept) {
      for (var seat in kept) if (!sitting(seat)) delete kept[seat];
    });
  }

  function phone(seat) {
    if (!draw || !sitting(seat)) return;
    var tree = run(draw, seat, Object.prototype.hasOwnProperty.call(states, seat) ? states[seat] : null);
    var out = later();
    out.phones = out.phones || {};
    out.phones[seat] = tree || null;
  }

  function start() {
    if (!context || !startFn) return;
    var fn = startFn;
    startFn = null;
    run(fn, { seats: seats.slice(), locale: context.locale, saved: context.saved });
  }

  scope.addEventListener('message', function (event) {
    var m = event.data;
    if (!m || typeof m !== 'object') return;
    if (m.type === 'init') {
      seats = m.seats || [];
      context = { locale: m.locale, saved: m.saved === undefined ? null : m.saved };
      // The two scripts have run: a start() in either is known by now.
      setTimeout(start, 0);
    } else if (m.type === 'seats') {
      seats = m.seats || [];
      forget();
      for (var i = 0; i < seatFns.length; i += 1) run(seatFns[i], seats.slice());
    } else if (m.type === 'input' && sitting(m.seat)) {
      for (var k = 0; k < inputFns.length; k += 1) run(inputFns[k], m.seat, m.id, m.value);
    }
  });

  var game = {
    api: 1,
    /** Run `fn({ seats, locale, saved })` once, when the round begins. */
    start: function (fn) { if (typeof fn === 'function') { startFn = fn; start(); } },
    /** The seats taken now: `[{ id: 'p1', here: true }]`. */
    seats: function () { return seats.slice(); },
    /** Run `fn(seats)` when somebody joins, leaves, sleeps or comes back. */
    onSeats: function (fn) { if (typeof fn === 'function') seatFns.push(fn); },
    /** phone.js: `fn(seat, state)` answers the tree that seat's phone shows. */
    phone: function (fn) { if (typeof fn === 'function') draw = fn; },
    /** What one seat may know. Its phone is drawn from it, and no other phone is. */
    tell: function (seat, state) { states[seat] = state; phone(seat); },
    /** Run `fn(seat, id, value)` when a control on a phone is pressed or changed. */
    onInput: function (fn) { if (typeof fn === 'function') inputFns.push(fn); },
    /** A seat's score: a whole number, shown when the game is over. */
    score: function (seat, points) {
      if (sitting(seat)) { scores[seat] = points; later().scores = scores; }
    },
    /** A little plain data, handed back as `saved` if the screen starts again mid-round. */
    save: function (data) { later().save = data; },
    /** The round is over: Homeframe shows the scores. */
    over: function () { if (!over) { over = true; later().over = true; } }
  };
  Object.freeze(game);
  Object.defineProperty(scope, 'game', { value: game, writable: false, configurable: false });
})();
