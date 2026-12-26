/**
 * Household → Sports (#306): the teams the household follows, each with where
 * its games come from now (TeamTracker in Home Assistant, else ESPN's public
 * scores) and what its tile says now. A team is picked from its league's list,
 * found by a search over that list: never an id typed in.
 *
 * Following a first team turns the feature on; the Sports tile is then offered
 * under Rooms → a room's tiles (backend api/window.py).
 */

import { useEffect, useMemo, useState } from 'react';

import { sportsApi } from '../api/sports';
import type { Followed, FollowedTeam, League, ListedTeam } from '../api/sports';
import { formatLocale, t } from '../../src/core/i18n.js';
import { useAction, StatusLine } from './action';
import { Section } from './Shell';
import { Button, Chip, Empty, Field, Input, Note, RowForm, Select } from './ui/ad';

/**
 * "Sun, Dec 27, 10:00 AM" in the admin's language, on the house's clock (`zone`,
 * the server's: a game at 1 PM in New York is 10 AM at home, wherever the admin
 * is opened from); the day alone when the hour is not set.
 */
export function when(start: string, timeKnown: boolean, zone: string | null = null): string {
  const date = new Date(start);
  const day: Intl.DateTimeFormatOptions = { weekday: 'short', month: 'short', day: 'numeric' };
  const options = timeKnown ? { ...day, hour: 'numeric' as const, minute: '2-digit' as const } : day;
  try {
    return date.toLocaleString(formatLocale(), { ...options, timeZone: zone || undefined });
  } catch {
    // A zone this browser doesn't know: its own clock.
    return date.toLocaleString(formatLocale(), options);
  }
}

/** The line under a team: what its tile says now, in the admin's words, on the house's clock. */
export function nowWords(team: FollowedTeam, zone: string | null = null): string {
  if (team.error && !team.game && !team.next) return t('admin.sports.now.error', { error: team.error });
  const game = team.game;
  const score = game?.score ? `${game.score.team}–${game.score.opponent}` : '—';
  if (team.show === 'live' && game) return t('admin.sports.now.live', { score, status: game.status ?? '' });
  if (team.show === 'final' && game) return t('admin.sports.now.final', { score });
  if (team.show === 'next' && game) {
    const other = game.opponent.short || game.opponent.name;
    const against = t(game.home ? 'admin.sports.vs' : 'admin.sports.at', { team: other });
    const at = when(game.start, game.time_known, zone);
    return t('admin.sports.now.next', {
      when: game.network ? t('admin.sports.on', { when: at, network: game.network }) : at,
      against,
    });
  }
  if (team.next) return t('admin.sports.now.later', { when: when(team.next.start, team.next.time_known, zone) });
  return t('admin.sports.now.none');
}

/** The league's teams whose name, city or short name has every word searched for. */
export function matching(teams: ListedTeam[], query: string): ListedTeam[] {
  const words = query.toLocaleLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return teams;
  return teams.filter((team) => {
    const said = `${team.name} ${team.short} ${team.abbr}`.toLocaleLowerCase();
    return words.every((word) => said.includes(word));
  });
}

/**
 * What the list shows before a search: a college league's AP Top 25 (#316;
 * the server puts them first, by rank) rather than every school, a few
 * hundred; any other league, or a search, every team that matches.
 */
export function shortlist(teams: ListedTeam[], query: string): { teams: ListedTeam[]; top: boolean } {
  const found = matching(teams, query);
  const ranked = query.trim() ? [] : found.filter((team) => team.rank);
  return ranked.length ? { teams: ranked, top: true } : { teams: found, top: false };
}

export function Sports() {
  const [followed, setFollowed] = useState<Followed | null>(null);
  const [leagues, setLeagues] = useState<League[]>([]);
  const [adding, setAdding] = useState(false);
  const [league, setLeague] = useState('');
  const [listed, setListed] = useState<{ league: string; teams: ListedTeam[]; error: boolean } | null>(null);
  const [query, setQuery] = useState('');
  const { status, run } = useAction();

  const load = async () => {
    try {
      setFollowed(await sportsApi.followed());
    } catch {
      setFollowed({ teams: [], on: false });
    }
  };
  useEffect(() => {
    void load();
    sportsApi.leagues().then((answer) => {
      setLeagues(answer.leagues);
      setLeague((current) => current || answer.leagues[0]?.id || '');
    }, () => setLeagues([]));
  }, []);
  useEffect(() => {
    if (!adding || !league) return undefined;
    let gone = false;
    setListed(null);
    sportsApi.teamsOf(league).then(
      (answer) => { if (!gone) setListed({ league, teams: answer.teams, error: Boolean(answer.error) && !answer.teams.length }); },
      () => { if (!gone) setListed({ league, teams: [], error: true }); },
    );
    return () => { gone = true; };
  }, [adding, league]);
  const { teams: found, top } = useMemo(() => shortlist(listed?.teams ?? [], query), [listed, query]);
  if (followed === null) return null;

  const leagueName = leagues.find((entry) => entry.id === league)?.name ?? '';
  const isFollowed = (team: ListedTeam) => followed.teams.some((entry) => entry.key === `${league}-${team.id}`);
  const follow = (team: ListedTeam) => run(t('admin.sports.saving'), async () => {
    setFollowed(await sportsApi.follow(league, team.id));
    return t('admin.sports.followed', { name: team.name });
  });
  const unfollow = (team: FollowedTeam) => run(t('admin.sports.saving'), async () => {
    setFollowed(await sportsApi.unfollow(team.key));
    return t('admin.sports.removed', { name: team.name });
  });

  return (
    <Section id="sports" title={t('admin.sports.title')} hint={t('admin.sports.hint')}>
      {followed.teams.length ? (
        <ul className="hda-rows" aria-label={t('admin.sports.title')}>
          {followed.teams.map((team) => (
            <li key={team.key} className="hda-rowitem">
              <span>
                <strong className="hda-rowitem__title" dir="auto">{team.name}</strong>
                <span className="hda-rowitem__meta">
                  {leagues.find((entry) => entry.id === team.league)?.name ?? ''} · {team.source === 'teamtracker' ? t('admin.sports.source.teamtracker') : t('admin.sports.source.espn')}
                </span>
                <span className="hda-rowitem__meta" data-sports-now={team.show}>{nowWords(team, followed.zone ?? null)}</span>
              </span>
              <span className="hda-rowitem__actions">
                <Button variant="quiet" aria-label={t('admin.sports.remove.name', { name: team.name })} onClick={() => unfollow(team)}>
                  {t('admin.sports.remove')}
                </Button>
              </span>
            </li>
          ))}
        </ul>
      ) : <Empty nothingToDo>{t('admin.sports.empty')}</Empty>}
      {adding ? (
        <RowForm title={t('admin.sports.form.title')} hint={t('admin.sports.form.hint')}>
          <div className="hda-fields hda-fields--pair">
            <Field label={t('admin.sports.league')}>
              <Select value={league} onChange={(event) => { setLeague(event.target.value); setQuery(''); }}>
                {leagues.map((entry) => <option key={entry.id} value={entry.id}>{entry.name}</option>)}
              </Select>
            </Field>
            <Field label={t('admin.sports.search')}>
              <Input type="search" value={query} maxLength={40} placeholder={t('admin.sports.search.placeholder')}
                onChange={(event) => setQuery(event.target.value)} />
            </Field>
          </div>
          {listed === null || listed.league !== league ? (
            <p className="hda-dim" role="status">{t('admin.sports.results.loading')}</p>
          ) : listed.error ? (
            <Note tone="alert">{t('admin.sports.results.error')}</Note>
          ) : found.length ? (
            <>
              {top ? <p className="hda-dim">{t('admin.sports.results.top')}</p> : null}
              <ul className="hda-rows" aria-label={t('admin.sports.results', { league: leagueName })}>
                {found.map((team) => (
                  <li key={team.id} className="hda-rowitem">
                    <span className="hda-rowitem__lead">
                      <strong dir="auto">{team.name}</strong>
                      {team.rank ? <Chip>{t('admin.sports.rank', { rank: team.rank })}</Chip> : null}
                      {team.from_home_assistant ? <Chip tone="ok">{t('admin.sports.inHa')}</Chip> : null}
                    </span>
                    <span className="hda-rowitem__actions">
                      {isFollowed(team) ? (
                        <span className="hda-dim">{t('admin.sports.following')}</span>
                      ) : (
                        <Button variant="quiet" aria-label={t('admin.sports.follow.name', { name: team.name })} onClick={() => follow(team)}>
                          {t('admin.sports.follow')}
                        </Button>
                      )}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="hda-dim" role="status">{t('admin.sports.results.none', { league: leagueName, query })}</p>
          )}
          <div className="hda-actions">
            <Button variant="quiet" onClick={() => { setAdding(false); setQuery(''); }}>{t('admin.sports.done')}</Button>
          </div>
        </RowForm>
      ) : (
        <div className="hda-actions">
          <Button variant="primary" disabled={!leagues.length} onClick={() => setAdding(true)}>{t('admin.sports.add')}</Button>
        </div>
      )}
      <p className="hda-dim">{t('admin.sports.tile')}</p>
      <p className="hda-dim">{t('admin.sports.sources')}</p>
      <StatusLine status={status} />
    </Section>
  );
}
