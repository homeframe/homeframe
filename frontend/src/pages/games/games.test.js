/**
 * Games (#355): the shared screen (pick, lobby with its join code, the game,
 * the scores), a phone's controller (join, a name for a guest, rejoin with
 * the kept token, the private views), the socket's reconnects, and the TV
 * page's ticket and remote arrows. A made-up household.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import { gameSocket, joinUrl, shortAddress } from './io.js';
import { createGameScreen, ranked } from './screen.js';
import { createPlayPage, makeSpeaker } from './phone.js';
import { forgetPass, gamesSheet, wallPass } from './sheet.js';
import { nextInDirection, tvPass } from './tv.js';
import * as quiz from './quiz.js';
import * as trivia from './trivia.js';

const flush = async () => { for (let i = 0; i < 10; i += 1) await Promise.resolve(); };

/** A stand-in for ./io.js gameSocket: what it was asked, and what it sent. */
function fakeSocket() {
  const made = [];
  const socket = (options) => {
    const conn = { options, sent: [], send: (msg) => conn.sent.push(msg), close: vi.fn() };
    made.push(conn);
    return conn;
  };
  return { socket, made, last: () => made[made.length - 1] };
}

const QR = () => Promise.resolve({ default: { create: () => ({ modules: { size: 1, get: () => true } }) } });

const lobby = (players = []) => ({
  type: 'state', role: 'screen',
  session: { id: 's1', game: 'quiz', phase: 'lobby', options: { subject: 'both', count: 5, level: 2 }, code: 'ACDEF', join: 'secret-1', players, paid: {} },
  view: null,
});

const SAM = { id: 'p1', name: 'Sam', guest: true, kid: false, here: true, score: 0 };
const ROBIN = { id: 'p2', name: 'Robin', guest: false, kid: true, here: true, score: 0, colour: '#3366cc', photo: '/api/games/faces/s1/p2?k=key' };

beforeEach(() => {
  document.body.replaceChildren();
  forgetPass();
  localStorage.clear();
});

describe('the shared screen', () => {
  async function screen() {
    const fake = fakeSocket();
    const s = createGameScreen({ pass: () => Promise.resolve('pass-1'), socket: fake.socket, origin: 'http://homeframe.local:8080', loadQr: QR });
    document.body.append(s.node);
    await s.start();
    return { s, fake, conn: fake.last() };
  }

  it('says hello with its pass and offers the games it can draw', async () => {
    const { s, conn } = await screen();
    expect(conn.options.hello).toEqual({ screen: 'pass-1', packages: expect.any(Boolean) });
    conn.options.onStatus('open');
    conn.options.onMessage({ type: 'idle', games: [
      { id: 'quiz', offered: true, options: { count: [10, 5, 15] } },
      { id: 'trivia', offered: false, options: {} },
      { id: 'someday', offered: true, options: {} },
    ] });
    const cards = [...s.node.querySelectorAll('.hd-games__card')];
    expect(cards.map((c) => c.dataset.key)).toEqual(['game-quiz', 'game-trivia']);
    expect(cards[1].disabled).toBe(true);
    expect(cards[1].textContent).toContain('Not on a guest screen');
    cards[0].click();
    // Its choices, then Open with what was picked.
    const five = s.node.querySelector('[data-key="opt-count-5"]');
    five.click();
    expect(s.node.querySelector('[data-key="opt-count-5"]').getAttribute('aria-pressed')).toBe('true');
    s.node.querySelector('[data-key="open"]').click();
    expect(conn.sent.at(-1)).toEqual({ type: 'open', game: 'quiz', options: { count: 5 } });
  });

  it('shows the join code, the short code and who has joined, then starts', async () => {
    const { s, conn } = await screen();
    conn.options.onStatus('open');
    conn.options.onMessage(lobby([SAM, { ...ROBIN, here: false }]));
    await flush();
    expect(s.node.querySelector('.hd-games__qr')).not.toBeNull();
    expect(s.node.textContent).toContain('homeframe.local:8080/play');
    expect(s.node.querySelector('.hd-games__typed').textContent).toBe('ACDEF');
    const chips = [...s.node.querySelectorAll('.hd-games__players li')];
    expect(chips.map((c) => c.textContent)).toEqual(['SSamGuest', 'RobinPhone asleep']);
    expect(chips[1].querySelector('img').getAttribute('src')).toBe(ROBIN.photo);
    s.node.querySelector('[data-key="start"]').click();
    expect(conn.sent.at(-1)).toEqual({ type: 'start' });
  });

  it('keeps the focused button focused through a redraw (a TV remote\'s highlight)', async () => {
    const { s, conn } = await screen();
    conn.options.onStatus('open');
    conn.options.onMessage(lobby([SAM]));
    s.node.querySelector('[data-key="start"]').focus();
    conn.options.onMessage(lobby([SAM, ROBIN]));
    expect(document.activeElement.dataset.key).toBe('start');
  });

  it('draws the quiz as each child\'s progress, never a question', async () => {
    const { s, conn } = await screen();
    conn.options.onStatus('open');
    conn.options.onMessage({
      ...lobby([SAM, ROBIN]),
      session: { ...lobby([SAM, ROBIN]).session, phase: 'playing' },
      view: { subject: 'both', count: 5, players: { p1: { done: false, asked: 2, right: 1, level: 2 }, p2: { done: true, asked: 5, right: 5, level: 3 } } },
    });
    const rows = [...s.node.querySelectorAll('.hd-games__row')];
    expect(rows).toHaveLength(2);
    expect(rows[0].textContent).toContain('2 of 5');
    expect(rows[1].classList.contains('is-done')).toBe(true);
    s.node.querySelector('[data-key="finish"]').click();
    expect(conn.sent.at(-1)).toEqual({ type: 'next' });
  });

  it('ranks the scores and says what a kid earned', async () => {
    const { s, conn } = await screen();
    conn.options.onStatus('open');
    conn.options.onMessage({
      ...lobby(),
      session: { ...lobby().session, phase: 'results', players: [{ ...SAM, score: 2 }, { ...ROBIN, score: 5 }], paid: { p2: { points: 6, minutes: 15 } } },
    });
    expect([...s.node.querySelectorAll('.hd-games__row .hd-games__name')].map((n) => n.textContent)).toEqual(['Robin', 'Sam']);
    expect(s.node.textContent).toContain('Robin earned 6 chore points');
    expect(s.node.textContent).toContain('Robin earned 15 minutes of TV');
  });

  it('says a refusal in its own words, and when the pass is refused', async () => {
    const { s, conn } = await screen();
    conn.options.onStatus('open');
    conn.options.onMessage({ ...lobby([SAM]), session: { ...lobby([SAM]).session, error: 'members_only' } });
    expect(s.node.querySelector('[role="alert"]').textContent).toContain('Household trivia is for the family');
    conn.options.onStatus('ended');
    expect(s.node.querySelector('[role="alert"]').textContent).toContain("Games didn't answer");
  });

  it('ranks a tie in the order the players joined', () => {
    expect(ranked([{ id: 'a', score: 1 }, { id: 'b', score: 3 }, { id: 'c', score: 1 }]).map((p) => p.id)).toEqual(['b', 'a', 'c']);
  });
});

describe('a wall\'s sheet', () => {
  it('keeps its pass for an hour and is the board\'s wide sheet', async () => {
    const post = vi.fn(() => Promise.resolve({ token: 't1' }));
    let now = 0;
    expect(await wallPass({ post, now: () => now })).toBe('t1');
    now = 30 * 60_000;
    expect(await wallPass({ post, now: () => now })).toBe('t1');
    now = 61 * 60_000;
    await wallPass({ post, now: () => now });
    expect(post).toHaveBeenCalledTimes(2);
    expect(post).toHaveBeenCalledWith('/api/games/screens', {});
    const sheet = gamesSheet({ pass: () => Promise.resolve('t') });
    expect(sheet).toMatchObject({ title: 'Games', icon: 'gamepad', wide: true });
    expect(sheet.sections[0].classList.contains('hd-games')).toBe(true);
  });
});

describe('a phone', () => {
  function page({ search = '', post = vi.fn() } = {}) {
    const fake = fakeSocket();
    const clearAddress = vi.fn();
    const p = createPlayPage({ search, post, socket: fake.socket, speak: vi.fn(() => true), clearAddress });
    document.body.append(p.node);
    p.start();
    return { p, fake, post, clearAddress };
  }

  it('joins from the QR code\'s link, takes it out of the address, and keeps its seat', async () => {
    const post = vi.fn(() => Promise.resolve({ token: 'tok', session: 's1', player: 'p1', name: 'Robin', guest: false }));
    const { fake, clearAddress } = page({ search: '?j=secret-1', post });
    await flush();
    expect(clearAddress).toHaveBeenCalled();
    expect(post).toHaveBeenCalledWith('/api/games/join', { secret: 'secret-1' });
    expect(JSON.parse(localStorage.getItem('hd.games.player'))).toEqual({ token: 'tok', session: 's1' });
    expect(fake.last().options.hello).toEqual({ player: 'tok' });
  });

  it('asks a guest for a name, then joins with it', async () => {
    const post = vi.fn()
      .mockRejectedValueOnce(Object.assign(new Error('x'), { code: 'name_needed' }))
      .mockResolvedValueOnce({ token: 'tok2', session: 's1' });
    const { p } = page({ search: '?j=secret-1', post });
    await flush();
    expect(p.node.querySelector('[role="alert"]').textContent).toBe('Type your name to join.');
    const name = p.node.querySelector('input[autocomplete="nickname"]');
    expect(p.node.querySelector('input[autocapitalize]')).toBeNull(); // the link was the code
    name.value = 'Sam';
    p.node.querySelector('form').dispatchEvent(new Event('submit', { cancelable: true }));
    await flush();
    expect(post).toHaveBeenLastCalledWith('/api/games/join', { secret: 'secret-1', name: 'Sam' });
  });

  it('joins with a typed code, and says a wrong one', async () => {
    const post = vi.fn(() => Promise.reject(Object.assign(new Error('x'), { code: 'no_game' })));
    const { p } = page({ post });
    const [code, name] = p.node.querySelectorAll('input');
    code.value = 'acdef';
    name.value = 'Sam';
    p.node.querySelector('form').dispatchEvent(new Event('submit', { cancelable: true }));
    await flush();
    expect(post).toHaveBeenCalledWith('/api/games/join', { code: 'ACDEF', name: 'Sam' });
    expect(p.node.textContent).toContain('No game with that code');
  });

  it('comes back to its seat after sleeping, and forgets it when the game ends', async () => {
    localStorage.setItem('hd.games.player', JSON.stringify({ token: 'kept', session: 's1' }));
    const { p, fake } = page();
    const conn = fake.last();
    expect(conn.options.hello).toEqual({ player: 'kept' });
    conn.options.onMessage({ type: 'state', you: { id: 'p1', name: 'Sam', guest: true }, view: null,
      session: { id: 's1', game: 'quiz', phase: 'lobby', players: [SAM], may_start: false } });
    expect(p.node.textContent).toContain("You're in, Sam!");
    expect(p.node.textContent).toContain('Waiting for the game to start');
    conn.options.onStatus('ended');
    expect(localStorage.getItem('hd.games.player')).toBeNull();
    expect(p.node.textContent).toContain('The game has ended.');
  });

  it('plays its own quiz question and says the spelling word aloud', async () => {
    localStorage.setItem('hd.games.player', JSON.stringify({ token: 'kept', session: 's1' }));
    const { p, fake } = page();
    const conn = fake.last();
    conn.options.onMessage({ type: 'state', you: { id: 'p1', name: 'Robin' },
      session: { id: 's1', game: 'quiz', phase: 'playing', players: [ROBIN], may_start: true },
      view: { count: 5, right: 0, asked: 0, last: null, q: { kind: 'spell', options: ['frog', 'frogg', 'forg', 'froog'], say: 'frog', lang: 'en', n: 1 } } });
    expect(p.node.textContent).toContain('Which is spelled right?');
    const options = [...p.node.querySelectorAll('.hd-games__option')];
    options[0].click();
    expect(conn.sent.at(-1)).toEqual({ type: 'move', move: { choice: 0, n: 1 } });
  });

  it('says a word once a question, and nothing without speech', () => {
    const speak = vi.fn();
    class Utterance { constructor(text) { this.text = text; } }
    const say = makeSpeaker({ speechSynthesis: { speak, cancel: vi.fn() }, SpeechSynthesisUtterance: Utterance });
    expect(say('frog', 'en', 'q1')).toBe(true);
    say('frog', 'en', 'q1');
    expect(speak).toHaveBeenCalledTimes(1);
    expect(speak.mock.calls[0][0]).toMatchObject({ text: 'frog', lang: 'en' });
    expect(makeSpeaker({})('frog', 'en')).toBe(false);
  });
});

describe('the games\' own views', () => {
  const ctx = (extra = {}) => ({ session: { id: 's1', players: [SAM, ROBIN] }, send: vi.fn(), speak: vi.fn(() => false), ...extra });

  it('a math question in the screen\'s numbers, and the hint without speech', () => {
    const c = ctx();
    const node = quiz.phone({ count: 5, last: { right: false, answer: 12 }, q: { kind: 'math', a: 7, op: '+', b: 5, options: [11, 12, 13, 10], n: 2 } }, c);
    expect(node.textContent).toContain('What is 7 + 5?');
    expect(node.textContent).toContain('Not quite. It was 12.');
    const spell = quiz.phone({ count: 5, q: { kind: 'spell', options: ['frog', 'frogg'], say: 'frog', lang: 'en', n: 1 } }, c);
    expect(spell.textContent).toContain('It starts with f and has 4 letters.');
    expect(spell.textContent).not.toContain('frog has');
  });

  it('trivia says its question, the months by name, and the answer when it is out', () => {
    const q = { n: 1, of: 5, kind: 'birthdayMonth', params: { title: "Bo's birthday" }, options: [3, 7, 1, 11], months: true, left: 12 };
    const shared = trivia.shared({ phase: 'question', q, answered: ['p1'], gained: {} }, ctx());
    expect(shared.textContent).toContain("Which month is Bo's birthday?");
    expect(shared.textContent).toContain('March');
    expect(shared.textContent).toContain('1 of 2 answered');
    expect(shared.textContent).toContain('12 seconds');
    const out = trivia.shared({ phase: 'reveal', q: { ...q, answer: 0 }, answered: ['p1'], gained: { p2: 900 } }, ctx());
    expect(out.querySelector('.is-right').textContent).toContain('March');
    expect(out.textContent).toContain('+900');
    const c = ctx();
    const mine = trivia.phone({ phase: 'question', q, mine: null }, c);
    mine.querySelectorAll('button')[2].click();
    expect(c.send).toHaveBeenCalledWith({ choice: 2, n: 1 });
    const locked = trivia.phone({ phase: 'question', q, mine: 2 }, c);
    expect([...locked.querySelectorAll('button')].every((b) => b.disabled)).toBe(true);
    expect(locked.textContent).toContain('Waiting for the others');
    expect(trivia.questionText({ kind: 'unknown' })).toBe('');
  });

  it('trivia asks about one person\'s chores and whose birthday is next', () => {
    expect(trivia.questionText({ kind: 'choresBy', params: { name: 'Ann' } })).toBe('How many chores did Ann do this week?');
    expect(trivia.questionText({ kind: 'nextBirthday', params: {} })).toBe('Whose birthday comes next?');
  });

  it('the trivia clock says the seconds and empties a bar, on the screen and the phone, low at the end', () => {
    const q = { n: 1, of: 5, kind: 'roomCount', params: {}, options: [3, 4, 5, 6], left: 15, total: 30 };
    const shared = trivia.shared({ phase: 'question', q, answered: [], gained: {} }, ctx());
    const clock = shared.querySelector('[role="timer"]');
    expect(clock.textContent).toBe('15 seconds');
    expect(clock.querySelector('.hd-games__fill').style.width).toBe('50%');
    expect(clock.classList.contains('is-low')).toBe(false);
    const phone = trivia.phone({ phase: 'question', q: { ...q, left: 4 }, mine: null }, ctx());
    const low = phone.querySelector('[role="timer"]');
    expect(low.classList.contains('is-low')).toBe(true);
    expect(low.querySelector('.hd-games__fill').style.width).toBe('13%');
    // The answer is out: no clock.
    const out = trivia.shared({ phase: 'reveal', q: { ...q, answer: 0 }, answered: [], gained: {} }, ctx());
    expect(out.querySelector('[role="timer"]')).toBeNull();
    // A server without `total` (an older one): out of 20.
    const old = trivia.shared({ phase: 'question', q: { ...q, total: undefined, left: 10 }, answered: [], gained: {} }, ctx());
    expect(old.querySelector('.hd-games__fill').style.width).toBe('50%');
  });

  it('a general trivia question shows its own text, in its language, credited under it', () => {
    const q = {
      n: 2, of: 8, kind: 'general', params: {}, text: 'How many legs do butterflies have?', lang: 'en',
      options: ['4', '6', '8', '2'], months: false, left: 9,
      credit: { source: 'Open Trivia Database', url: 'https://opentdb.com', license: 'CC BY-SA 4.0' },
    };
    const shared = trivia.shared({ phase: 'question', q, answered: [], gained: {} }, ctx());
    const ask = shared.querySelector('.hd-games__ask');
    expect(ask.textContent).toBe('How many legs do butterflies have?');
    expect(ask.getAttribute('lang')).toBe('en');
    expect(shared.querySelector('.hd-games__answer').getAttribute('lang')).toBe('en');
    expect(shared.querySelector('.hd-games__credit').textContent)
      .toBe('Question from the Open Trivia Database (opentdb.com), CC BY-SA 4.0');
    const phone = trivia.phone({ phase: 'question', q, mine: null }, ctx());
    expect(phone.querySelector('.hd-games__ask').textContent).toBe('How many legs do butterflies have?');
    // A household question has no credit and no language of its own.
    const house = trivia.shared({ phase: 'question', q: { ...q, kind: 'roomCount', text: undefined, credit: undefined }, answered: [], gained: {} }, ctx());
    expect(house.querySelector('.hd-games__credit')).toBeNull();
    expect(house.querySelector('.hd-games__ask').hasAttribute('lang')).toBe(false);
  });

  it('trivia setup words: where the questions come from and who the general ones are for', async () => {
    const { optionWords, optionLabel } = await import('./catalog.js');
    expect(optionLabel('mix')).toBe('Questions from');
    expect(optionWords('mix', 'general')).toBe('General knowledge');
    expect(optionWords('ages', 'kids')).toBe('Kids');
  });
});

describe('the socket', () => {
  class FakeWs {
    static made = [];
    constructor(url) { this.url = url; this.sent = []; this.readyState = 0; FakeWs.made.push(this); }
    send(text) { this.sent.push(JSON.parse(text)); }
    close() {}
    open() { this.readyState = 1; this.onopen(); }
  }
  const win = { location: { protocol: 'http:', host: 'homeframe.local:8080' }, document: { visibilityState: 'visible', addEventListener: vi.fn(), removeEventListener: vi.fn() } };

  beforeEach(() => { FakeWs.made = []; });

  it('says who it is first, and tries again after a drop with the same token', () => {
    const timers = { set: vi.fn((fn) => { timers.fn = fn; return 1; }), clear: vi.fn() };
    const status = [];
    gameSocket({ hello: { player: 'tok' }, onMessage: vi.fn(), onStatus: (s) => status.push(s), WebSocketImpl: FakeWs, win, timers });
    const first = FakeWs.made[0];
    expect(first.url).toBe('ws://homeframe.local:8080/api/games/ws');
    first.open();
    expect(first.sent[0]).toEqual({ type: 'hello', player: 'tok' });
    first.onclose({ code: 1006 });
    expect(status).toEqual(['open', 'lost']);
    timers.fn();
    FakeWs.made[1].open();
    expect(FakeWs.made[1].sent[0]).toEqual({ type: 'hello', player: 'tok' });
  });

  it('uses the browser’s own timers the way a browser allows: never as another object’s methods', () => {
    const strict = (out) => function timer() {
      if (this !== undefined && this !== globalThis) throw new TypeError('Illegal invocation');
      return out;
    };
    vi.stubGlobal('setTimeout', strict(1));
    vi.stubGlobal('clearTimeout', strict(undefined));
    try {
      gameSocket({ hello: { player: 'tok' }, onMessage: vi.fn(), WebSocketImpl: FakeWs, win });
      FakeWs.made[0].open();
      FakeWs.made[0].onclose({ code: 1006 });
    } finally {
      vi.unstubAllGlobals();
    }
    expect(FakeWs.made).toHaveLength(1);
  });

  it('stops for good when the game is gone', () => {
    const timers = { set: vi.fn(), clear: vi.fn() };
    const status = [];
    gameSocket({ hello: { player: 'tok' }, onMessage: vi.fn(), onStatus: (s) => status.push(s), WebSocketImpl: FakeWs, win, timers });
    FakeWs.made[0].onclose({ code: 4410 });
    expect(status).toEqual(['ended']);
    expect(timers.set).not.toHaveBeenCalled();
  });

  it('builds the join link and the address to type', () => {
    expect(joinUrl('http://homeframe.local:8080/', 'a b')).toBe('http://homeframe.local:8080/play?j=a%20b');
    expect(shortAddress('https://home.example.com')).toBe('home.example.com/play');
  });
});

describe('the TV page', () => {
  it('trades its ticket for a pass and takes the ticket out of the address', async () => {
    const replaceState = vi.fn();
    const store = new Map();
    const win = {
      location: { search: '?ticket=abc', pathname: '/games/screen' },
      history: { replaceState },
      sessionStorage: { setItem: (k, v) => store.set(k, v), getItem: (k) => store.get(k) ?? null },
    };
    const post = vi.fn(() => Promise.resolve({ token: 'pass' }));
    expect(await tvPass({ win, post })).toBe('pass');
    expect(replaceState).toHaveBeenCalledWith(null, '', '/games/screen');
    expect(post).toHaveBeenCalledWith('/api/games/screens', { ticket: 'abc' });
    // A reload, the ticket gone: the pass kept for this tab.
    win.location.search = '';
    expect(await tvPass({ win, post })).toBe('pass');
    expect(post).toHaveBeenCalledTimes(1);
  });

  it('moves the remote\'s highlight to the nearest button that way', () => {
    const root = document.createElement('div');
    const at = (x, y) => {
      const b = document.createElement('button');
      b.getBoundingClientRect = () => ({ left: x, top: y, width: 10, height: 10 });
      root.append(b);
      return b;
    };
    const a = at(0, 0);
    const right = at(100, 0);
    const below = at(0, 100);
    at(100, 300);
    expect(nextInDirection(root, a, 'ArrowRight')).toBe(right);
    expect(nextInDirection(root, a, 'ArrowDown')).toBe(below);
    expect(nextInDirection(root, a, 'ArrowLeft')).toBeNull();
  });
});
