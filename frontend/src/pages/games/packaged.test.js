/**
 * A game somebody else wrote (#355) on the shared screen and on a phone:
 * which frame is asked for, what goes down it, and what comes back. The frame
 * is a stand-in here; the sandbox itself is held to account in a browser
 * (frontend/e2e/game-packages-sandbox.spec.mjs). A made-up household.
 */

import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it, vi } from 'vitest';

import './io.js'; // brings the games' words
import { DRAW, gameAbout, gameName, packagedPhone, packagedScreen } from './packaged.js';

/** core/sandbox-frame.js without a browser's frame: `say(raw)` is what the frame would say. */
function fakeFrames() {
  const made = [];
  const mount = (options) => {
    const channel = { down: [], port: { postMessage: (message) => channel.down.push(message), close() {} } };
    const box = { frame: document.createElement('iframe'), bridge: null, close: vi.fn(() => box.bridge?.close()) };
    const it = {
      options, box, down: channel.down,
      boot() { box.bridge = options.connect(channel.port); box.bridge.receive({ v: 2, type: 'hello', api: 2 }); },
      say: (message) => box.bridge.receive({ v: 2, ...message }),
      of: (type) => channel.down.filter((m) => m.type === type),
    };
    made.push(it);
    return box;
  };
  return { made, mount, last: () => made.at(-1) };
}

const PACKAGE = { name: 'Only one', author: 'Alex', description: 'Pick a number.', translations: { de: { name: 'Nur einer' } } };
const session = (more = {}) => ({
  id: 's1', game: 'pkg:only-one', package: PACKAGE, phase: 'playing', round: 1, frame: '/api/games/packages/run/s1?k=key&r=1',
  players: [{ id: 'aa', name: 'Sam', here: true }, { id: 'bb', name: 'Robin', here: true }], ...more,
});
const view = { seats: { aa: 'p1', bb: 'p2' } };
const TREE = { type: 'button', id: 'go', label: 'Go' };

describe('its words', () => {
  it('are its author\'s, and say so', () => {
    expect(gameName({ id: 'pkg:x', package: PACKAGE })).toBe('Only one');
    expect(gameAbout({ id: 'pkg:x', package: PACKAGE })).toMatch(/Pick a number\. .*Alex/);
    expect(gameName({ id: 'quiz' })).not.toBe('');
  });
});

describe('the shared screen', () => {
  function screen() {
    const frames = fakeFrames();
    const sent = [];
    const p = packagedScreen({ send: (m) => sent.push(m), mount: frames.mount });
    return { p, sent, frames };
  }

  it('runs it only where the server says, hands on what was saved, and no name', () => {
    const { p, sent, frames } = screen();
    expect(p.nodes(session(), view, false)[0].textContent).not.toBe('');
    expect(frames.made).toHaveLength(0);
    p.take({ type: 'run', round: 1, saved: { turn: 3 } });
    const [node] = p.nodes(session(), view, true);
    const frame = frames.last();
    expect(node).toBe(frame.box.frame);
    expect(frame.options.src).toBe('/api/games/packages/run/s1?k=key&r=1');
    frame.boot();
    const init = frame.of('init')[0];
    expect(init).toMatchObject({ seats: [{ id: 'p1', here: true }, { id: 'p2', here: true }], saved: { turn: 3 } });
    expect(JSON.stringify(init)).not.toMatch(/Sam|Robin/);
    expect(frame.of('names')[0].names).toEqual({ p1: 'Sam', p2: 'Robin' });
    frame.say({ type: 'game', phones: { p1: TREE }, scores: { p1: 2 } });
    expect(sent).toEqual([{ type: 'game', round: 1, phones: { p1: TREE }, scores: { p1: 2 } }]);
  });

  it('keeps the same frame while it is played, and a new one for a new round', () => {
    const { p, frames } = screen();
    const first = p.nodes(session(), view, true)[0];
    expect(p.nodes(session({ players: [] }), view, true)[0]).toBe(first);
    p.nodes(session({ round: 2 }), view, true);
    expect(frames.made).toHaveLength(2);
    expect(frames.made[0].box.close).toHaveBeenCalled();
  });

  it('hands on a press of this round only', () => {
    const { p, frames } = screen();
    p.nodes(session(), view, true);
    frames.last().boot();
    p.take({ type: 'input', round: 1, seat: 'p2', id: 'go', value: true, name: 'Robin' });
    p.take({ type: 'input', round: 9, seat: 'p2', id: 'go' });
    expect(frames.last().of('input')).toEqual([expect.objectContaining({ seat: 'p2', id: 'go', value: true })]);
    expect(JSON.stringify(frames.last().of('input'))).not.toContain('Robin');
  });

  it('says it all again when the line was lost, without the seats that left', () => {
    const { p, sent, frames } = screen();
    p.nodes(session(), view, true);
    frames.last().boot();
    frames.last().say({ type: 'game', phones: { p1: TREE, p2: TREE }, scores: { p1: 1, p2: 2 } });
    frames.last().say({ type: 'game', scores: { p1: 5 } });
    p.nodes(session({ players: [{ id: 'aa', name: 'Sam', here: true }] }), { seats: { aa: 'p1' } }, true);
    p.take({ type: 'run', round: 1, saved: null });
    expect(sent.at(-1)).toEqual({ type: 'game', round: 1, phones: { p1: TREE }, scores: { p1: 5 } });
  });

  it('reports one that was stopped, once, and takes its frame away', () => {
    const { p, sent, frames } = screen();
    p.nodes(session(), view, true);
    frames.last().options.onStop('flood');
    frames.last().options.onStop('flood');
    expect(sent).toEqual([{ type: 'stopped', round: 1, reason: 'flood' }]);
    expect(frames.last().box.close).toHaveBeenCalled();
  });
});

describe('a phone', () => {
  it('draws what its seat was sent, in the frame with no game in it, and sends its presses', () => {
    const frames = fakeFrames();
    const sent = [];
    const p = packagedPhone({ send: (m) => sent.push(m), mount: frames.mount });
    p.nodes(session({ frame: undefined }), { ...view, tree: null });
    expect(frames.last().options.src).toBe(DRAW);
    frames.last().boot();
    p.nodes(session(), { ...view, tree: TREE });
    p.nodes(session(), { ...view, tree: TREE });
    expect(frames.last().of('render').map((m) => m.tree)).toEqual([{ type: 'column', children: [] }, TREE]);
    frames.last().say({ type: 'event', id: 'go' });
    // A phone's frame has no game to speak for.
    frames.last().say({ type: 'game', scores: { p1: 99 } });
    expect(sent).toEqual([{ id: 'go' }]);
  });

  it('says so when its frame fails, and tries again in the next round', () => {
    const frames = fakeFrames();
    const p = packagedPhone({ send: vi.fn(), mount: frames.mount });
    document.body.replaceChildren(...p.nodes(session(), { ...view, tree: TREE }));
    frames.last().options.onStop('load');
    expect(document.querySelector('[role="alert"]')).not.toBe(null);
    expect(p.nodes(session(), view)[0].getAttribute('role')).toBe('alert');
    p.close();
    p.nodes(session(), view);
    expect(frames.made).toHaveLength(2);
  });
});

describe('the frame on a dark screen', () => {
  it('has the scheme of the page inside it, or a browser puts a white sheet behind the game', () => {
    const css = readFileSync(join(dirname(fileURLToPath(import.meta.url)), 'games.css'), 'utf8');
    const rule = /\.hd-games__frame \{([^}]*)\}/.exec(css)[1];
    expect(rule).toMatch(/background: transparent/);
    expect(rule).toMatch(/color-scheme: light;/);
  });
});
