// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setFeaturesOff } from '../core/features.js';
import { dayWords, ordered, sportsValue } from './window-sports.js';
import { installTiles, tileValue } from './window-tiles.js';

// The Sports tile (#306): what it says from the server's answer
// (backend/homeframe/sports/service.py `view`), in the house's own time zone.
// The games are the test set's, as recorded from ESPN on 2026-12-23
// (backend/tests/fixtures/sports): the Patriots at the Jets on Sunday, the
// Kraken's final last night, Sound FC in their off-season.
const NOW = Date.parse('2026-12-23T16:20:00Z'); // 8:20 AM on the Pacific coast
const opp = (abbr, name) => ({ name, short: name, abbr });
const PATRIOTS = {
  key: 'nfl-17', league: 'nfl', name: 'New England Patriots', short: 'Patriots', abbr: 'NE', source: 'espn', show: 'next',
  game: { state: 'pre', start: '2026-12-27T18:00:00Z', time_known: true, home: false, opponent: opp('NYJ', 'Jets'), score: null, status: 'Scheduled', network: 'CBS', broadcasts: [{ name: 'CBS', type: 'tv', market: 'national' }] },
  next: null,
};
const KRAKEN_FINAL = {
  key: 'nhl-124292', league: 'nhl', name: 'Cascadia Kraken', short: 'Kraken', abbr: 'SEA', source: 'espn', show: 'final',
  game: { state: 'post', start: '2026-12-23T02:40:00Z', time_known: true, home: true, opponent: opp('SJ', 'Sharks'), score: { team: '2', opponent: '5' }, status: 'Final', network: 'KONG' },
  next: { start: '2026-12-30T02:40:00Z', time_known: true, home: true, opponent: opp('PHI', 'Flyers') },
};
const KRAKEN_LIVE = {
  ...KRAKEN_FINAL, source: 'teamtracker', show: 'live',
  game: { ...KRAKEN_FINAL.game, state: 'in', start: '2026-12-23T15:40:00Z', opponent: opp('PHI', 'Flyers'), score: { team: '2', opponent: '1' }, status: '12:34 - 2nd' },
};
/** A time's spaces as plain spaces (ICU puts a narrow one before AM). */
const plain = (text) => text?.replace(/\s/g, ' ');
const SOUND = { key: 'mls-9726', league: 'mls', name: 'Cascadia Sound FC', short: 'Sound', abbr: 'SEA', source: 'espn', show: 'quiet', game: null, next: null };

const LA = 'America/Los_Angeles';
/** The server's answer: the teams, and the house's zone. */
const view = (...teams) => ({ teams, zone: LA });

describe('what the Sports tile says', () => {
  it('before the game: who, the day and time on the house’s clock, and where it is on', () => {
    const v = sportsValue(view(PATRIOTS), 0, NOW);
    expect({ ...v, unit: plain(v.unit) }).toEqual({
      label: 'Patriots at NYJ', value: 'Sun', unit: ' 10:00 AM · CBS', team: 'nfl-17',
    });
    const tbd = { ...PATRIOTS, game: { ...PATRIOTS.game, time_known: false, network: null } };
    expect(sportsValue(view(tbd), 0, NOW).unit).toBe(' time TBD');
  });

  it('on an antenna channel: the network and its channel (#314)', () => {
    const on = { ...PATRIOTS, game: { ...PATRIOTS.game, antenna: { id: 'antenna:7.1', number: '7.1', name: 'KCCC' } } };
    expect(plain(sportsValue(view(on), 0, NOW).unit)).toBe(' 10:00 AM · CBS 7.1');
  });

  it('while it is on: the score and the clock, lit and marked live', () => {
    expect(sportsValue(view(KRAKEN_LIVE), 0, NOW)).toEqual({
      label: 'Kraken vs PHI', value: '2–1', unit: ' 12:34 - 2nd', on: true, live: true, team: 'nhl-124292',
    });
  });

  it('after: the final, not lit', () => {
    const v = sportsValue(view(KRAKEN_FINAL), 0, NOW);
    expect(v).toEqual({ label: 'Kraken vs SJ', value: '2–5', unit: ' Final', team: 'nhl-124292' });
  });

  it('nothing this week: a small line, the next game’s day when there is one', () => {
    expect(sportsValue(view(SOUND), 0, NOW)).toEqual({ label: 'Sound', value: '', unit: 'No games soon', team: 'mls-9726' });
    const later = { ...SOUND, next: { start: '2027-02-21T03:30:00Z', time_known: true, home: true, opponent: opp('LAFC', 'LAFC') } };
    expect(sportsValue(view(later), 0, NOW).unit).toBe('Next: Feb 20');
  });

  it('waits for the first read, and says when no team is followed', () => {
    expect(sportsValue(null)).toEqual({ value: '—' });
    expect(tileValue({ kind: 'sports', label: 'Sports' }, {}, {})).toEqual({ value: '—' });
    expect(sportsValue({ teams: [] })).toEqual({ value: '', unit: 'No teams yet' });
  });

  it('shows a game on first, then a final, then the soonest game; a tap is the next team', () => {
    const all = { teams: [SOUND, PATRIOTS, KRAKEN_FINAL] };
    expect(ordered(all).map((t) => t.key)).toEqual(['nhl-124292', 'nfl-17', 'mls-9726']);
    expect(ordered({ teams: [KRAKEN_FINAL, { ...PATRIOTS, show: 'live' }] }).map((t) => t.key)).toEqual(['nfl-17', 'nhl-124292']);
    expect([0, 1, 2, 3].map((i) => sportsValue(all, i, NOW).team)).toEqual(['nhl-124292', 'nfl-17', 'mls-9726', 'nhl-124292']);
  });

  it('says today and tomorrow in the house’s zone, not the device’s', () => {
    // 3:00 UTC on the 24th is 7 PM on the 23rd on the Pacific coast.
    expect(dayWords('2026-12-24T03:00:00Z', NOW, LA)).toBe('Today');
    expect(dayWords('2026-12-25T03:00:00Z', NOW, LA)).toBe('Tomorrow');
    expect(dayWords('2026-12-27T18:00:00Z', NOW, LA)).toBe('Sun');
    expect(dayWords('2027-01-10T18:00:00Z', NOW, LA)).toBe('Jan 10');
    // 10:00 UTC on the 24th: tomorrow on the Pacific coast, already today in Tokyo.
    expect(dayWords('2026-12-24T10:00:00Z', NOW, LA)).toBe('Tomorrow');
    expect(dayWords('2026-12-24T10:00:00Z', NOW, 'Asia/Tokyo')).toBe('Today');
  });
});

/** A face's shared state, as far as the tiles need it. */
function face(tiles, sportsIo) {
  const w = {
    config: { tiles },
    root: document.body.appendChild(document.createElement('div')),
    tilesNode: document.createElement('div'),
    live: { states: {}, frigate: null },
    speakers: () => [],
    changed: () => true,
    snapTick: 0,
    showNote: vi.fn(),
    openPath: vi.fn(),
    activate: vi.fn(),
    sportsIo,
  };
  installTiles(w);
  return w;
}
const settle = async () => {
  await import('./window-sports.js');
  for (let i = 0; i < 20; i += 1) await new Promise((done) => setTimeout(done, 0));
};

describe('the Sports tile on a board', () => {
  beforeEach(() => setFeaturesOff([]));
  afterEach(() => setFeaturesOff(null));

  it('a board without the tile asks nothing', async () => {
    const io = { games: vi.fn(async () => ({ teams: [] })) };
    const w = face([{ kind: 'light', label: 'Lights' }], io);
    await settle();
    expect(io.games).not.toHaveBeenCalled();
    w.stopPower();
  });

  it('reads the teams, draws the one that matters, and a press shows the next', async () => {
    const io = { games: vi.fn(async () => ({ teams: [PATRIOTS, KRAKEN_LIVE], live: true, ask_again: 30 })) };
    const w = face([{ kind: 'sports', label: 'Sports' }], io);
    await settle();
    expect(io.games).toHaveBeenCalledTimes(1);
    w.paintTiles(w.live.states);
    const [t] = w.roomTiles;
    expect(t.label.textContent).toBe('Kraken vs PHI');
    expect(t.value.textContent).toBe('2–1 12:34 - 2nd');
    expect(t.node.classList.contains('is-live')).toBe(true);
    expect(t.node.classList.contains('is-on')).toBe(true);
    expect(t.node.getAttribute('aria-description')).toBe('Live now');
    // Its own glyph, which the start-up icons do not carry.
    expect(t.label.querySelector('svg path').getAttribute('d')).toMatch(/^M8 4h8/);
    // A press is the next team; a second paint keeps what it says.
    t.node.click();
    w.paintTiles(w.live.states);
    expect(t.label.textContent).toBe('Patriots at NYJ');
    expect(t.node.classList.contains('is-live')).toBe(false);
    w.stopPower();
  });

  it('comes back when the server says, and keeps the last answer when a read fails', async () => {
    vi.useFakeTimers();
    try {
      let calls = 0;
      const io = {
        games: vi.fn(async () => {
          calls += 1;
          if (calls === 2) throw new Error('offline');
          return { teams: [KRAKEN_LIVE], live: true, ask_again: 30 };
        }),
      };
      const w = face([{ kind: 'sports', label: 'Sports' }], io);
      await vi.waitFor(() => expect(io.games).toHaveBeenCalledTimes(1));
      await vi.advanceTimersByTimeAsync(29_000);
      expect(io.games).toHaveBeenCalledTimes(1);
      await vi.advanceTimersByTimeAsync(1_000);
      expect(io.games).toHaveBeenCalledTimes(2);
      expect(w.sports.teams[0].key).toBe('nhl-124292');
      // After a failure: a minute.
      await vi.advanceTimersByTimeAsync(58_000);
      expect(io.games).toHaveBeenCalledTimes(2);
      await vi.advanceTimersByTimeAsync(2_000);
      expect(io.games).toHaveBeenCalledTimes(3);
      w.stopPower();
      await vi.advanceTimersByTimeAsync(120_000);
      expect(io.games).toHaveBeenCalledTimes(3);
    } finally {
      vi.useRealTimers();
    }
  });

  it('a window gone before the part arrives reads once, then never again', async () => {
    vi.useFakeTimers();
    try {
      const io = { games: vi.fn(async () => ({ teams: [], ask_again: 30 })) };
      const w = face([{ kind: 'sports', label: 'Sports' }], io);
      w.stopPower();
      w.root.remove();
      for (let i = 0; i < 20; i += 1) await vi.advanceTimersByTimeAsync(0);
      await vi.advanceTimersByTimeAsync(10 * 60_000);
      expect(io.games.mock.calls.length).toBeLessThanOrEqual(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it('is not drawn when the feature is off', () => {
    setFeaturesOff(['sports']);
    const w = face([{ kind: 'sports', label: 'Sports' }], { games: vi.fn() });
    expect(w.roomTiles).toEqual([]);
    w.stopPower();
  });
});
