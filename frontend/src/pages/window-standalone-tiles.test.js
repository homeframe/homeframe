// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';

import { tileValue } from './window-tiles.js';
import { tileNeedsHouse } from './window-away.js';

/* A first board for a house without Home Assistant (backend core/starter.py
 * `standalone_tiles`): the shopping list, the messages, and a tile for each
 * thing not set up yet. None of them needs Home Assistant. */

describe('a house without Home Assistant: its own tiles', () => {
  it('say what they are', () => {
    expect(tileValue({ kind: 'open', path: 'shopping', label: 'Shopping list' }, {})).toEqual({ value: 'Open' });
    expect(tileValue({ kind: 'messages', label: 'Messages' }, {}, { messages: 0 })).toEqual({ value: 'None' });
    expect(tileValue({ kind: 'messages', label: 'Messages' }, {}, { messages: 2 })).toEqual({ value: '2' });
    expect(tileValue({ kind: 'setup', what: 'weather', label: 'Weather' }, {})).toEqual({ value: 'Not set up' });
  });

  it('never wait for Home Assistant', () => {
    for (const kind of ['open', 'messages', 'setup']) expect(tileNeedsHouse({ kind })).toBe(false);
  });
});

describe('a list as a tile on any board (#398)', () => {
  const states = {
    'todo.homeframe_shopping': { state: '3', attributes: { friendly_name: 'Shopping' } },
    'todo.groceries': { state: '0', attributes: { friendly_name: 'Groceries' } },
  };

  it('says how much is still to do', () => {
    expect(tileValue({ kind: 'list', entity: 'todo.homeframe_shopping' }, states)).toEqual({ value: '3 open' });
    expect(tileValue({ kind: 'list', entity: 'todo.groceries' }, states)).toEqual({ value: 'Empty' });
    expect(tileValue({ kind: 'list', entity: 'todo.gone' }, states)).toEqual({ value: '—' });
  });

  it("needs Home Assistant only for Home Assistant's lists", () => {
    expect(tileNeedsHouse({ kind: 'list', entity: 'todo.homeframe_shopping' })).toBe(false);
    expect(tileNeedsHouse({ kind: 'list', entity: 'todo.groceries' })).toBe(true);
  });
});
