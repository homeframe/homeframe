// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';

import { KEEP, giveUpOrder, installGlance } from './window-glance.js';

// The day's lines on a short glass (#262): an 800 x 480 panel holds one line at
// rest, so what leads matters. Made-up house throughout.
const STORM = [{ event: 'Winter Storm Warning', severity: 'severe', until: new Date(Date.now() + 5 * 3600_000).toISOString() }];
const WATCH = [{ event: 'Frost Advisory', severity: 'minor', until: new Date(Date.now() + 5 * 3600_000).toISOString() }];

function lines({ height, alerts = [], trash = null, weather = 'weather.home' }) {
  const states = { 'weather.home': { state: 'cloudy', attributes: { temperature: 12, alerts } } };
  const mk = () => document.createElement('div');
  const w = {
    config: { morning: false, weather },
    root: { classList: { toggle() {} }, clientHeight: height },
    timeNode: mk(), ampmNode: mk(), dateNode: mk(), linesNode: mk(), hoursNode: mk(), quietNode: mk(),
    live: { states, dashboard: {} }, alerts: [], hourly: [], daily: [], events: [], countdowns: [], trash,
    roomy: () => false, nowPlaying: () => null, changed: () => true,
  };
  installGlance(w);
  w.paintLines(states);
  return [...w.linesNode.children].map((node) => node.textContent);
}

describe('the lines on a short glass lead with what matters', () => {
  const trash = { when: 'today', recycling: false };

  it('a Severe weather alert takes the first line, then trash day, then the usual lead', () => {
    expect(lines({ height: 480, alerts: STORM, trash })[0]).toMatch(/^Winter Storm Warning · Severe/);
    expect(lines({ height: 480, alerts: WATCH, trash })[0]).toBe('Trash day today');
    expect(lines({ height: 480, trash })[0]).toBe('Trash day today');
    expect(lines({ height: 480 })[0]).toBe('12°, cloudy');
  });

  it('a minor alert with nothing else due keeps the usual order', () => {
    expect(lines({ height: 480, alerts: WATCH })).toEqual(['12°, cloudy', expect.stringMatching(/^Frost Advisory/)]);
  });

  it('a tall glass keeps the usual order, weather first', () => {
    expect(lines({ height: 800, alerts: STORM, trash }).slice(0, 2)).toEqual(['12°, cloudy', expect.stringMatching(/^Winter Storm/)]);
    expect(lines({ height: 800, trash }).at(-1)).toBe('Trash day today');
  });

  it('a board with weather.line false drops the weather line but keeps its alerts', () => {
    const off = { entity: 'weather.home', line: false };
    expect(lines({ height: 800, weather: off, trash })).not.toContain('12°, cloudy');
    expect(lines({ height: 800, weather: off, trash })).toContain('Trash day today');
    expect(lines({ height: 800, weather: off, alerts: STORM })[0]).toMatch(/^Winter Storm Warning · Severe/);
    expect(lines({ height: 800, weather: false })[0]).toBeUndefined();
  });
});

// When the glance has no room for every line (#388): the song goes first, then
// the day's extras, and today's reminders stay. Layout is stood in for: each line
// 40 px tall in a column, the lines' box `room` px tall.
describe('the lines that go when they do not all fit', () => {
  it('gives up the song first, then the extras last first, then the reminders, keeping one', () => {
    const { song, extra, reminder, weather, urgent } = KEEP;
    expect(giveUpOrder([song, weather, extra, reminder, extra, reminder])).toEqual([0, 4, 2, 5, 3]);
    expect(giveUpOrder([urgent, weather])).toEqual([1]);
    expect(giveUpOrder([weather])).toEqual([]);
  });

  function fitted(room, { playing = true } = {}) {
    const mk = () => document.createElement('div');
    const linesNode = mk();
    const box = (top, height) => ({ left: 0, right: 400, top, bottom: top + height, width: 400, height });
    linesNode.getBoundingClientRect = () => box(0, room);
    const states = { 'weather.home': { state: 'cloudy', attributes: { temperature: 12 } } };
    const w = {
      config: { morning: false, weather: 'weather.home' },
      root: { classList: { toggle() {} }, clientHeight: 800 },
      timeNode: mk(), ampmNode: mk(), dateNode: mk(), linesNode, hoursNode: mk(), quietNode: mk(),
      live: { states, dashboard: {} }, alerts: [], hourly: [], daily: [], events: [], trash: { when: 'today', recycling: false },
      countdowns: [{ title: "Mia's birthday", days: 4 }],
      roomy: () => false, nowPlaying: () => (playing ? { title: 'A song', artist: 'A band' } : null), changed: () => true,
    };
    // A line shown is laid out in the column, one under another; a hidden one is not.
    const realAppend = linesNode.replaceChildren.bind(linesNode);
    const layout = () => {
      let top = 0;
      for (const node of linesNode.children) {
        const at = top;
        node.getBoundingClientRect = () => (node.hidden ? box(0, 0) : box(at, 40));
        if (!node.hidden) top += 40;
      }
    };
    linesNode.replaceChildren = (...nodes) => { realAppend(...nodes); layout(); };
    const append = linesNode.append.bind(linesNode);
    linesNode.append = (...nodes) => { append(...nodes); layout(); };
    installGlance(w);
    w.paintLines(states);
    layout();
    return [...linesNode.children].filter((node) => !node.hidden).map((node) => node.textContent);
  }

  it('drops the song before trash day, and keeps every line while they fit', () => {
    const all = fitted(1000);
    expect(all[0]).toBe('A song · A band');
    expect(all).toContain('Trash day today');
    const two = fitted(80);
    expect(two).toEqual(['12°, cloudy', 'Trash day today']);
    expect(fitted(80, { playing: false })).toEqual(['12°, cloudy', 'Trash day today']);
  });
});

// A theme's header strip in larger text at 1024 x 600 (#406): the clock, the
// date and the day's lines on one row, and the long date left the lines' box
// 0 px wide. Layout is stood in for: `row` px for the date and the lines side
// by side, 30 px of each line for its icon, the date's widths by its words, the
// long one giving way (an ellipsis) and the short one whole.
describe('the date gives the day its first line in a strip', () => {
  function strip(row) {
    const mk = () => document.createElement('div');
    const dateNode = mk();
    const linesNode = mk();
    const wants = (text) => text.length * 13;
    const dateWidth = () => {
      if (dateNode.hidden) return 0;
      return dateNode.classList.contains('is-short') ? wants(dateNode.textContent) : Math.min(wants(dateNode.textContent), row);
    };
    const rect = (left, width) => ({ left, right: left + width, top: 0, bottom: 39, width, height: 39 });
    dateNode.getBoundingClientRect = () => rect(0, dateWidth());
    Object.defineProperty(dateNode, 'scrollWidth', { get: () => wants(dateNode.textContent) });
    Object.defineProperty(dateNode, 'clientWidth', { get: dateWidth });
    linesNode.getBoundingClientRect = () => rect(dateWidth(), Math.max(0, row - dateWidth()));
    const states = { 'weather.home': { state: 'partlycloudy', attributes: { temperature: 54 } } };
    const w = {
      config: { morning: false, weather: 'weather.home' },
      root: Object.defineProperty(mk(), 'clientHeight', { value: 600 }),
      timeNode: mk(), ampmNode: mk(), dateNode, linesNode, hoursNode: mk(), quietNode: mk(),
      live: { states, dashboard: {} }, alerts: [], hourly: [], daily: [], events: [],
      roomy: () => false, nowPlaying: () => null, changed: () => true,
    };
    const layout = () => {
      for (const node of linesNode.children) {
        const words = node.querySelector(':scope > span');
        const width = () => Math.max(0, linesNode.getBoundingClientRect().width - 30);
        Object.defineProperty(words, 'scrollWidth', { configurable: true, get: () => words.textContent.length * 13 });
        Object.defineProperty(words, 'clientWidth', { configurable: true, get: width });
        words.getBoundingClientRect = () => rect(0, width());
        node.getBoundingClientRect = () => rect(dateWidth(), node.hidden ? 0 : linesNode.getBoundingClientRect().width);
      }
    };
    const replace = linesNode.replaceChildren.bind(linesNode);
    linesNode.replaceChildren = (...nodes) => { replace(...nodes); layout(); };
    installGlance(w);
    w.paintLines(states);
    w.paintClock();
    const words = linesNode.querySelector('.hd-win__line > span');
    return { date: dateNode.hidden ? null : dateNode.textContent, short: dateNode.classList.contains('is-short'), room: words.clientWidth };
  }

  it('keeps the long date where both fit, then the short one whole, then none, and the line always has room', () => {
    const wide = strip(900);
    expect(wide.short).toBe(false);
    expect(wide.date).toMatch(/day, /);
    expect(wide.room).toBeGreaterThan(200);
    // The long date took the row: the short one, the line beside it.
    const narrow = strip(320);
    expect(narrow.short).toBe(true);
    expect(narrow.date).not.toMatch(/day, /);
    expect(narrow.room).toBeGreaterThanOrEqual(48);
    // Not even the short date leaves the line three letters: no date.
    const tiny = strip(190);
    expect(tiny.date).toBeNull();
    expect(tiny.room).toBeGreaterThan(48);
  });
});
