/* Only one: the shared screen, and the rules. This script runs on the screen
 * that hosts the game, and nowhere else (docs/GAME-PACKAGES.md).
 *
 * Everybody picks a number in secret. A number only one player picked scores
 * its points; a number two or more picked scores nothing. */
var ROUNDS = 5;
var SHOW_MS = 8000;

var WORDS = {
  en: { round: 'Round {n} of {of}', pick: 'Pick a number on your phone', picked: 'Picked', waiting: 'Thinking…', next: 'Next round', ask: 'Pick a number nobody else will', yours: 'You picked {n}', wait: 'Waiting for the others…', won: 'Only you picked {n}!', lost: 'Someone else picked {n} too', none: 'You sat this one out' },
  de: { round: 'Runde {n} von {of}', pick: 'Wählt eine Zahl auf dem Handy', picked: 'Gewählt', waiting: 'Überlegt …', next: 'Nächste Runde', ask: 'Wähle eine Zahl, die sonst niemand nimmt', yours: 'Deine Zahl: {n}', wait: 'Warten auf die anderen …', won: 'Nur du hast {n} gewählt!', lost: 'Noch jemand hat {n} gewählt', none: 'Diese Runde ohne dich' }
};
var words = WORDS.en;

function say(key, values) {
  return words[key].replace(/\{(\w+)\}/g, function (all, name) { return String(values[name]); });
}

// Everything the round needs to go on, in one plain object: it is what game.save keeps.
var table = { round: 1, shown: false, picks: {}, scores: {} };
var timer = null;

/** The seats whose phone is awake, or that have picked: nobody waits for a phone put away. */
function playing() {
  return game.seats().filter(function (seat) { return seat.here || table.picks[seat.id]; });
}

/** Whether this seat is the only one that picked its number. */
function alone(id) {
  var mine = table.picks[id];
  return Boolean(mine) && game.seats().filter(function (seat) { return table.picks[seat.id] === mine; }).length === 1;
}

function drawScreen() {
  var rows = game.seats().map(function (seat) {
    var pick = table.picks[seat.id];
    var said = table.shown ? (pick ? String(pick) : '–') : (pick ? words.picked : words.waiting);
    return {
      type: 'row', gap: 'm', justify: 'between', children: [
        // Homeframe writes the player's name here: the game only knows "p1".
        { type: 'text', text: '{{' + seat.id + '}}', size: 'l', grow: true },
        { type: 'text', text: said, size: 'l', tone: table.shown && alone(seat.id) ? 'good' : 'muted' },
        { type: 'text', text: String(table.scores[seat.id] || 0), size: 'l', weight: 'bold' }
      ]
    };
  });
  homeframe.render({
    type: 'column', gap: 'm', children: [
      { type: 'text', text: say('round', { n: table.round, of: ROUNDS }), tone: 'muted' },
      { type: 'text', text: words.pick, size: 'xl', weight: 'bold' },
      { type: 'column', gap: 's', children: rows },
      { type: 'button', id: 'next', label: words.next, variant: 'filled', disabled: !table.shown }
    ]
  });
}

/** Each seat is told its own pick and how it went, and never another's. */
function tellAll() {
  game.seats().forEach(function (seat) {
    game.tell(seat.id, { pick: table.picks[seat.id] || null, shown: table.shown, won: table.shown && alone(seat.id) });
  });
}

function draw() {
  drawScreen();
  tellAll();
  game.save(table);
}

function show() {
  table.shown = true;
  game.seats().forEach(function (seat) {
    if (alone(seat.id)) table.scores[seat.id] = (table.scores[seat.id] || 0) + table.picks[seat.id];
    game.score(seat.id, table.scores[seat.id] || 0);
  });
  draw();
  timer = setTimeout(next, SHOW_MS);
}

function next() {
  clearTimeout(timer);
  if (!table.shown) return;
  if (table.round >= ROUNDS) {
    game.over();
    return;
  }
  table.round += 1;
  table.shown = false;
  table.picks = {};
  draw();
}

/** Everybody here has picked: show what they picked. */
function check() {
  var seats = playing();
  var all = seats.length > 0 && seats.every(function (seat) { return table.picks[seat.id]; });
  if (!table.shown && all) show();
  else draw();
}

game.onInput(function (seat, id) {
  var pick = /^pick-([1-5])$/.exec(id);
  if (!pick || table.shown || table.picks[seat]) return;
  table.picks[seat] = Number(pick[1]);
  check();
});
game.onSeats(check);
homeframe.on('next', next);

game.start(function (context) {
  words = WORDS[context.locale.split('-')[0]] || WORDS.en;
  // The screen started again in the middle of a round: on from where it was.
  if (context.saved) table = context.saved;
  if (table.shown) timer = setTimeout(next, SHOW_MS);
  draw();
});
