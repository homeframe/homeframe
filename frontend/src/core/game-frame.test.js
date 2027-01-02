/**
 * What a sandboxed game (#355) may say to the page around it
 * (core/game-frame.js), through the custom tiles' bridge: each part of its own
 * kind, nothing else, and never more than the limits.
 */

import { describe, expect, it, vi } from 'vitest';

import { createBridge } from './custom-tiles.js';
import { LIMITS, checkGame, checkPress, namesOf, runsGames, seatsOf } from './game-frame.js';

const TREE = { type: 'text', text: 'hi' };

describe('a game\'s message', () => {
  it('goes on with its known parts only', () => {
    expect(checkGame({ v: 2, type: 'game', phones: { p1: TREE, p2: null }, scores: { p1: 3 }, save: { a: 1 }, over: true, points: 50, pay: { p1: 9 } }))
      .toEqual({ ok: true, message: { phones: { p1: TREE, p2: null }, scores: { p1: 3 }, save: { a: 1 }, over: true } });
  });

  it('is somebody else\'s business when it is not one', () => {
    for (const raw of [null, 'game', [], { type: 'call' }, { type: 'event', id: 'go' }]) expect(checkGame(raw)).toBe(null);
  });

  it('is refused whole for a part that is not what it should be', () => {
    const loop = {};
    loop.loop = loop;
    const bad = [
      { phones: [] }, { phones: { you: TREE } }, { phones: { p0: TREE } }, { phones: { p1: 'x' } },
      { phones: Object.fromEntries(Array.from({ length: 9 }, (_, i) => [`p${i + 1}`, TREE])) },
      { scores: { p1: 1.5 } }, { scores: { p1: '5' } }, { scores: { p1: LIMITS.score + 1 } }, { scores: { p1: NaN } },
      { scores: JSON.parse('{"__proto__": 1}') },
      { over: 1 }, { over: false }, { save: 'x'.repeat(LIMITS.bytes) }, { save: loop }, { save: 1n },
    ];
    for (const part of bad) expect(checkGame({ type: 'game', ...part })).toEqual({ ok: false });
  });
});

describe('a phone\'s press', () => {
  it('is a control\'s id and, for some, its value', () => {
    expect(checkPress({ type: 'event', id: 'go', seat: 'p2', player: 'x' })).toEqual({ ok: true, message: { id: 'go' } });
    expect(checkPress({ type: 'event', id: 'bet', value: 5 }).message).toEqual({ id: 'bet', value: 5 });
    expect(checkPress({ type: 'event', id: 'flip', value: false }).message).toEqual({ id: 'flip', value: false });
    expect(checkPress({ type: 'game', phones: {} })).toBe(null);
    for (const raw of [{}, { id: 7 }, { id: '../x' }, { id: 'x'.repeat(40) }, { id: 'go', value: 'text' }, { id: 'go', value: {} }, { id: 'go', value: Infinity }, { id: 'go', value: null }]) {
      expect(checkPress({ type: 'event', ...raw })).toEqual({ ok: false });
    }
  });
});

describe('who sits where', () => {
  const view = { seats: { a: 'p1', b: 'p2', c: '__proto__' } };
  const players = [{ id: 'a', name: 'Sam', here: true, photo: '/face' }, { id: 'b', name: 'Alex', here: false }, { id: 'c', name: 'X' }, { id: 'd', name: 'Late' }];

  it('is told to the game as numbers, and to the frame\'s page as names', () => {
    expect(seatsOf(view, players)).toEqual([{ id: 'p1', here: true }, { id: 'p2', here: false }]);
    expect(namesOf(view, players)).toEqual({ p1: 'Sam', p2: 'Alex' });
    expect(seatsOf(null, null)).toEqual([]);
    expect(namesOf(undefined, players)).toEqual({});
  });
});

describe('where one runs', () => {
  const win = (userAgent, tier) => ({
    Worker: function Worker() {}, MessageChannel: function MessageChannel() {},
    HTMLIFrameElement: { prototype: { sandbox: '' } }, CSS: { supports: () => true }, document: { documentElement: { dataset: { tier } }, createElement: () => ({ sandbox: {} }) },
    navigator: { userAgent, vendor: userAgent.includes('Version/18') ? 'Apple Computer, Inc.' : 'Google Inc.' },
  });

  it('is not Safari, an app\'s WebView, or a low-tier screen', () => {
    const chrome = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36';
    expect(runsGames(win('Mozilla/5.0 (Linux; Android 14; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/140.0.0.0 Safari/537.36', 'standard'))).toBe(false);
    expect(runsGames(win('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1', 'standard'))).toBe(false);
    expect(runsGames(win(chrome, 'low'))).toBe(false);
  });
});

describe('the bridge with a game\'s messages on top', () => {
  function bridge(most) {
    const port = { postMessage: vi.fn(), close: vi.fn() };
    const o = { receive: vi.fn(), ready: vi.fn(), stop: vi.fn(), call: vi.fn(() => Promise.resolve()) };
    const b = createBridge({
      placement: { api: 2, slots: {}, tile: 'game' }, port, callService: o.call, onStop: o.stop, most,
      extra: { check: checkGame, receive: o.receive, init: () => ({ seats: [{ id: 'p1', here: true }], saved: null }), ready: o.ready },
      setTimer: () => 0, clearTimer: () => {},
    });
    return { b, port, ...o };
  }
  const hello = { v: 2, type: 'hello', api: 2 };

  it('tells a game its seats first, and nothing before its hello', () => {
    const { b, port, ready, receive } = bridge(200);
    b.send({ type: 'names', names: {} });
    b.receive({ v: 2, type: 'game', scores: { p1: 1 } });
    expect(receive).not.toHaveBeenCalled();
    expect(port.postMessage).not.toHaveBeenCalled();
    b.receive(hello);
    expect(port.postMessage.mock.calls[0][0]).toMatchObject({ type: 'init', seats: [{ id: 'p1', here: true }], saved: null, entities: {} });
    expect(ready).toHaveBeenCalledOnce();
    b.receive({ v: 2, type: 'game', scores: { p1: 1 } });
    expect(receive).toHaveBeenCalledWith({ scores: { p1: 1 } });
  });

  it('stops a game that keeps breaking the rules, one that floods, and lets none call the house', () => {
    const wrong = bridge(200);
    wrong.b.receive(hello);
    for (let i = 0; i < 3; i += 1) wrong.b.receive({ v: 2, type: 'game', over: 'yes' });
    expect(wrong.stop).toHaveBeenCalledWith('protocol');
    const loud = bridge(20);
    loud.b.receive(hello);
    for (let i = 0; i < 40; i += 1) loud.b.receive({ v: 2, type: 'game', scores: { p1: i } });
    expect(loud.stop).toHaveBeenCalledWith('flood');
    expect(loud.receive.mock.calls.length).toBeLessThan(20);
    const caller = bridge(200);
    caller.b.receive(hello);
    caller.b.receive({ v: 2, type: 'call', id: 1, slot: 'lamp', action: 'light.turn_on', data: {} });
    expect(caller.call).not.toHaveBeenCalled();
  });
});
