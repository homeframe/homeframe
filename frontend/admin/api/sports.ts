/**
 * Sports (#306, backend api/sports.py): the household's teams, picked from a
 * league's list, and what each one's tile shows now.
 */

import { request } from './http';

export interface League {
  id: string;
  name: string;
  sport: string;
}

/** A team in a league's list: ESPN's, and the ones TeamTracker follows in Home Assistant. */
export interface ListedTeam {
  id: string;
  name: string;
  short: string;
  abbr: string;
  from_home_assistant?: boolean;
  /** This week's AP Top 25 rank, in a college league (#316); such teams come first. */
  rank?: number;
}

export interface Opponent {
  name: string;
  short: string;
  abbr: string;
}

export interface Game {
  state: 'pre' | 'in' | 'post';
  start: string;
  time_known: boolean;
  home: boolean;
  opponent: Opponent;
  score: { team: string; opponent: string } | null;
  status: string | null;
  network: string | null;
  /** The part of the season (#311): `null` in the regular season. */
  stage?: 'preseason' | 'postseason' | null;
  /** A postseason game's round as ESPN names it ("Wild Card"). */
  round?: string | null;
}

export interface FollowedTeam {
  key: string;
  league: string;
  name: string;
  short: string;
  /** Where its games come from now. */
  source: 'teamtracker' | 'espn';
  /** ESPN could not be read and nothing was read before. */
  error: string | null;
  show: 'live' | 'final' | 'next' | 'quiet';
  game: Game | null;
  next: { start: string; time_known: boolean; home: boolean; opponent: Opponent } | null;
}

export interface Followed {
  teams: FollowedTeam[];
  on: boolean;
  /** The house's time zone (tz-database name), for game times on its clock; null: not chosen. */
  zone?: string | null;
}

export const sportsApi = {
  leagues: () => request<{ leagues: League[] }>('GET', '/api/sports/leagues'),
  teamsOf: (league: string) =>
    request<{ teams: ListedTeam[]; error: string | null }>('GET', `/api/sports/leagues/${encodeURIComponent(league)}/teams`),
  followed: () => request<Followed>('GET', '/api/sports/teams'),
  follow: (league: string, teamId: string) => request<Followed>('POST', '/api/sports/teams', { league, team_id: teamId }),
  unfollow: (key: string) => request<Followed>('DELETE', `/api/sports/teams/${encodeURIComponent(key)}`),
};
