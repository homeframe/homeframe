/**
 * Household → Sports (#306): a team is found by a search over its league's
 * list and followed with a press (never an id typed in); each followed team
 * says where its games come from and what its tile shows now.
 */

import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../api/sports', () => ({
  sportsApi: {
    leagues: vi.fn(),
    teamsOf: vi.fn(),
    followed: vi.fn(),
    follow: vi.fn(),
    unfollow: vi.fn(),
  },
}));

import { sportsApi } from '../api/sports';
import type { FollowedTeam } from '../api/sports';
import { matching, nowWords, shortlist, Sports, when } from './Sports';

const mocked = sportsApi as unknown as Record<string, ReturnType<typeof vi.fn>>;

const LEAGUES = [
  { id: 'nfl', name: 'NFL', sport: 'football' },
  { id: 'nhl', name: 'NHL', sport: 'hockey' },
  { id: 'mls', name: 'MLS', sport: 'soccer' },
];
const NHL = [
  { id: '25', name: 'Anaheim Ducks', short: 'Ducks', abbr: 'ANA' },
  { id: '124292', name: 'Cascadia Kraken', short: 'Kraken', abbr: 'SEA', from_home_assistant: true },
  { id: '18', name: 'San Jose Sharks', short: 'Sharks', abbr: 'SJ' },
];
const KRAKEN: FollowedTeam = {
  key: 'nhl-124292', league: 'nhl', name: 'Cascadia Kraken', short: 'Kraken', source: 'teamtracker', error: null, show: 'final',
  game: { state: 'post', start: '2026-12-23T02:40:00Z', time_known: true, home: true, opponent: { name: 'San Jose Sharks', short: 'Sharks', abbr: 'SJ' }, score: { team: '2', opponent: '5' }, status: 'Final', network: 'KONG' },
  next: null,
};
const PATRIOTS: FollowedTeam = {
  key: 'nfl-17', league: 'nfl', name: 'New England Patriots', short: 'Patriots', source: 'espn', error: null, show: 'next',
  game: { state: 'pre', start: '2026-12-27T18:00:00Z', time_known: true, home: false, opponent: { name: 'New York Jets', short: 'Jets', abbr: 'NYJ' }, score: null, status: null, network: 'CBS' },
  next: null,
};

beforeEach(() => {
  mocked.leagues?.mockResolvedValue({ leagues: LEAGUES });
  mocked.teamsOf?.mockImplementation(async (league: string) => ({ teams: league === 'nhl' ? NHL : [], error: null }));
  mocked.followed?.mockResolvedValue({ teams: [PATRIOTS], on: true });
  mocked.follow?.mockResolvedValue({ teams: [PATRIOTS, KRAKEN], on: true });
  mocked.unfollow?.mockResolvedValue({ teams: [], on: false });
});

afterEach(() => {
  vi.clearAllMocks();
});

describe('Household → Sports', () => {
  it('lists the followed teams with where their games come from and what the tile says', async () => {
    render(<Sports />);
    const list = await screen.findByRole('list', { name: 'Sports' });
    expect(within(list).getByText('New England Patriots')).toBeTruthy();
    expect(list.textContent).toContain("NFL · From ESPN's public scores (unofficial)");
    expect(list.textContent).toMatch(/Next: \w+, \w+ \d+, \d+:\d\d\s?[AP]M on CBS, at Jets/);
    expect(screen.getByText(/ESPN's public scores: free and with no account, but unofficial/)).toBeTruthy();
  });

  it('finds a team by searching its league’s list and follows it with a press', async () => {
    render(<Sports />);
    fireEvent.click(await screen.findByRole('button', { name: 'Add a team' }));
    fireEvent.change(screen.getByLabelText('League'), { target: { value: 'nhl' } });
    const search = screen.getByLabelText('Find a team');
    fireEvent.change(search, { target: { value: 'cascadia' } });
    const results = await screen.findByRole('list', { name: 'Teams in NHL' });
    expect(within(results).getAllByRole('listitem')).toHaveLength(1);
    expect(within(results).getByText('In Home Assistant')).toBeTruthy();
    fireEvent.click(within(results).getByRole('button', { name: 'Follow Cascadia Kraken' }));
    await waitFor(() => expect(mocked.follow).toHaveBeenCalledWith('nhl', '124292'));
    expect(await screen.findByText('Following Cascadia Kraken.')).toBeTruthy();
    expect(screen.getByText('Final: 2–5')).toBeTruthy();
    expect(screen.getByText(/From TeamTracker in Home Assistant/)).toBeTruthy();
    // Followed now: no second press for it.
    expect(within(screen.getByRole('list', { name: 'Teams in NHL' })).getByText('Following')).toBeTruthy();
    fireEvent.change(search, { target: { value: 'nowhere' } });
    expect(await screen.findByText('No team in NHL matches “nowhere”.')).toBeTruthy();
  });

  it('removes a team', async () => {
    render(<Sports />);
    fireEvent.click(await screen.findByRole('button', { name: 'Remove New England Patriots' }));
    await waitFor(() => expect(mocked.unfollow).toHaveBeenCalledWith('nfl-17'));
    expect(await screen.findByText(/No teams yet/)).toBeTruthy();
  });

  it('says so when the list cannot be read', async () => {
    mocked.teamsOf?.mockResolvedValue({ teams: [], error: 'ESPN did not answer (ConnectError)' });
    render(<Sports />);
    fireEvent.click(await screen.findByRole('button', { name: 'Add a team' }));
    expect(await screen.findByText(/Couldn't read the list of teams from ESPN/)).toBeTruthy();
  });
});

describe('the words', () => {
  it('matches every word searched for in the name, the short name or the abbreviation', () => {
    expect(matching(NHL, '').map((t) => t.id)).toEqual(['25', '124292', '18']);
    expect(matching(NHL, 'SJ').map((t) => t.id)).toEqual(['18']);
    expect(matching(NHL, 'san sharks').map((t) => t.id)).toEqual(['18']);
  });

  it('says each state of a team', () => {
    expect(nowWords({ ...KRAKEN, show: 'live', game: { ...KRAKEN.game!, state: 'in', score: { team: '2', opponent: '1' }, status: '12:34 - 2nd' } }))
      .toBe('On now: 2–1 · 12:34 - 2nd');
    expect(nowWords({ ...KRAKEN, show: 'quiet', game: null })).toBe('No games scheduled');
    expect(nowWords({ ...KRAKEN, show: 'quiet', game: null, next: { start: '2027-03-01T03:00:00Z', time_known: false, home: true, opponent: { name: 'x', short: 'x', abbr: 'X' } } }))
      .toMatch(/^Nothing this week\. Next game \w+, \w+ \d+$/);
    expect(nowWords({ ...KRAKEN, show: 'quiet', game: null, error: 'ESPN is busy (429)' })).toBe("Couldn't read its games yet: ESPN is busy (429)");
  });

  it('says game times on the house’s clock, whatever zone the browser is in (#311)', () => {
    const plain = (text: string) => text.replace(/\s/g, ' ');
    // 1 PM in New York is 10 AM on the Pacific coast, and the next day already in Tokyo at 3 AM.
    expect(plain(when('2026-12-27T18:00:00Z', true, 'America/Los_Angeles'))).toBe('Sun, Dec 27, 10:00 AM');
    expect(plain(when('2026-12-27T18:00:00Z', true, 'America/New_York'))).toBe('Sun, Dec 27, 1:00 PM');
    expect(plain(when('2026-12-27T18:00:00Z', false, 'Asia/Tokyo'))).toBe('Mon, Dec 28');
    // A zone the browser doesn't know: its own clock, not an error.
    expect(when('2026-12-27T18:00:00Z', true, 'Nowhere/Else')).toMatch(/Dec 2[78]/);
    const next = { ...KRAKEN, show: 'next' as const, game: { ...KRAKEN.game!, state: 'pre' as const, start: '2026-12-27T18:00:00Z', time_known: true, network: 'CBS' } };
    expect(plain(nowWords(next, 'America/Los_Angeles'))).toContain('Sun, Dec 27, 10:00 AM');
  });
});

describe('a college league (#316)', () => {
  const SCHOOLS = [
    { id: '61', name: 'Georgia Bulldogs', short: 'Georgia', abbr: 'UGA', rank: 1 },
    { id: '254', name: 'Utah Utes', short: 'Utah', abbr: 'UTAH', rank: 2 },
    { id: '333', name: 'Alabama Crimson Tide', short: 'Alabama', abbr: 'ALA' },
  ];

  it('shows the Top 25 before a search, and every school that matches one', () => {
    expect(shortlist(SCHOOLS, '')).toEqual({ teams: SCHOOLS.slice(0, 2), top: true });
    expect(shortlist(SCHOOLS, 'alabama')).toEqual({ teams: [SCHOOLS[2]], top: false });
    expect(shortlist(NHL, '')).toEqual({ teams: NHL, top: false });
  });
});
