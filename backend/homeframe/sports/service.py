"""The household's teams, and the one poller every screen asks (#306).

The teams are one record (`sports/teams`): each a league (leagues.py) and
ESPN's id for the team, picked in the admin from a list, never typed.

Where a team's games come from, in order:

1. **TeamTracker** (teamtracker.py): a sensor in Home Assistant that follows
   the team. Home Assistant already polls, so this adds no request outside the
   house; its states are read again every 30 seconds while a game is on and
   every few minutes otherwise.
2. **ESPN** (espn.py), unofficial, so read as little as will do:
   - the team's schedule, every six hours;
   - while a game is on (from 15 minutes before it starts until it is final),
     the league's scoreboard every 30 seconds, one read for every team in that
     league;
   - nothing at all while nobody asks: the reads happen when a screen or the
     admin asks (`view`), and an answer younger than its interval is the one
     every screen gets, so ten screens cost what one does;
   - after a failed read, the next waits longer each time (a minute, doubling,
     to half an hour, or what ESPN asked for), and the last good answer stays.

`view()` is what the board's tile draws: per team, what to show now (`live`,
`final` for about a day, `next` within the week, else `quiet` with the next
game if one is known) and the game itself.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from homeframe.core.logging import get_logger
from homeframe.sports import espn, leagues, teamtracker, watch

log = get_logger(__name__)

COLLECTION = "sports"
RECORD = "teams"
#: The most teams a household follows.
MAX_TEAMS = 12

#: A team's schedule is read again after this long.
SCHEDULE_SECONDS = 6 * 3600
#: While a game is on, the league's scoreboard is read again after this long.
LIVE_SECONDS = 30
#: While a game is on, the team's schedule is read again after this long.
HOT_SCHEDULE_SECONDS = 10 * 60
#: TeamTracker's sensors are read from Home Assistant again after this long
#: (LIVE_SECONDS while one of them is in a game).
HA_SECONDS = 5 * 60
#: A league's list of teams, for the picker.
TEAMS_SECONDS = 24 * 3600
#: The first wait after a failed read, doubled each time, up to the most.
BACKOFF_FIRST = 60.0
BACKOFF_MOST = 30 * 60.0

#: A game is watched live from this long before it starts...
LIVE_BEFORE = timedelta(minutes=15)
#: ...until it is final, or this long after it started, whichever is first.
LIVE_AFTER = timedelta(hours=6)
#: A final score stays on the tile this long after the game started.
FINAL_FOR = timedelta(hours=27)
#: A game this soon wins over last night's final.
NEXT_SOON = timedelta(hours=6)
#: Further ahead than this, the tile is quiet ("Next: Jan 10").
WEEK = timedelta(days=7)

Fetch = Callable[[str], Awaitable[dict[str, Any]]]
States = Callable[[], Awaitable[list[dict[str, Any]]]]


@dataclass
class _Read:
    """One cached answer from outside, with its retry rule."""

    at: float = 0.0  # monotonic; 0 = never
    body: Any = None
    failures: int = 0
    next_try: float = 0.0
    error: str | None = None

    def fresh(self, now: float, ttl: float) -> bool:
        return self.at > 0 and now - self.at < ttl

    def may_try(self, now: float) -> bool:
        return now >= self.next_try

    def ok(self, now: float, body: Any) -> None:
        self.at, self.body, self.failures, self.next_try, self.error = now, body, 0, 0.0, None

    def failed(self, now: float, exc: BaseException) -> None:
        self.failures += 1
        wait = min(BACKOFF_MOST, BACKOFF_FIRST * 2 ** (self.failures - 1))
        after = getattr(exc, "retry_after", None)
        if isinstance(after, (int, float)) and after > 0:
            wait = min(BACKOFF_MOST, max(wait, float(after)))
        self.next_try = now + wait
        self.error = str(exc) if isinstance(exc, espn.SourceError) else "The read failed"


@dataclass
class Team:
    key: str
    league: str
    team_id: str
    name: str
    short: str = ""
    abbr: str = ""

    def public(self) -> dict[str, str]:
        return {
            "key": self.key,
            "league": self.league,
            "team_id": self.team_id,
            "name": self.name,
            "short": self.short or self.name,
            "abbr": self.abbr,
        }


def key_of(league_id: str, team_id: str) -> str:
    return f"{league_id}-{team_id}"


@dataclass
class _State:
    schedules: dict[str, _Read] = field(default_factory=dict)  # team key
    boards: dict[str, _Read] = field(default_factory=dict)  # league id
    catalog: dict[str, _Read] = field(default_factory=dict)  # league id
    rankings: dict[str, _Read] = field(default_factory=dict)  # league id (college)
    ha: _Read = field(default_factory=_Read)


class SportsService:
    def __init__(
        self,
        ctx: Any,
        *,
        fetch: Fetch | None = None,
        states: States | None = None,
        now: Callable[[], datetime] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._ctx = ctx
        self._fetch = fetch or espn.get_json
        self._states = states or self._ha_states
        self._now = now or (lambda: datetime.now(UTC))
        self._clock = clock or time.monotonic
        self._s = _State()
        self._lock = asyncio.Lock()
        #: The last answer's teams: whether one was live sets how soon HA is read.
        self._last: list[dict[str, Any]] = []
        #: Finals the scoreboard showed before the schedule did, by team and game.
        self._finals: dict[str, dict[str, dict[str, Any]]] = {}
        #: How many reads went out, by kind: for the tests and the admin.
        self.reads: dict[str, int] = {
            "schedule": 0, "fixtures": 0, "scoreboard": 0, "teams": 0, "rankings": 0, "ha": 0,
        }

    # --- the household's teams ---------------------------------------------------

    def _col(self):
        return self._ctx.store.collection(COLLECTION, revisions=False)

    def teams(self) -> list[Team]:
        try:
            record = self._col().get(RECORD)
        except Exception:  # noqa: BLE001 - never set up is no teams
            return []
        found: list[Team] = []
        for raw in record.get("teams") or []:
            if not isinstance(raw, dict) or leagues.get(str(raw.get("league") or "")) is None:
                continue
            try:
                found.append(Team(**{k: str(raw.get(k) or "") for k in Team.__dataclass_fields__}))
            except TypeError:
                continue
        return found

    def _save(self, teams: list[Team]) -> None:
        self._col().put(RECORD, {"teams": [t.public() for t in teams]})

    async def add(self, league_id: str, team_id: str) -> Team:
        """Add a team from the league's list (`catalog`); ValueError when it is not on it."""
        league = leagues.get(league_id)
        if league is None:
            raise ValueError("Pick a league from the list.")
        teams = self.teams()
        key = key_of(league_id, team_id)
        existing = next((t for t in teams if t.key == key), None)
        if existing is not None:
            return existing
        if len(teams) >= MAX_TEAMS:
            raise ValueError(f"A household follows up to {MAX_TEAMS} teams.")
        listed = await self.catalog(league_id)
        found = next((t for t in listed["teams"] if t["id"] == team_id), None)
        if found is None:
            raise ValueError("That team is not in the league's list. Pick it again.")
        team = Team(
            key, league_id, team_id, found["name"], found.get("short", ""), found.get("abbr", "")
        )
        self._save([*teams, team])
        self._switch(True)
        log.info("sports_team_added", league=league_id, team=team_id)
        return team

    def remove(self, key: str) -> bool:
        teams = self.teams()
        kept = [t for t in teams if t.key != key]
        if len(kept) == len(teams):
            return False
        self._save(kept)
        self._s.schedules.pop(key, None)
        if not kept:
            self._switch(False)
        return True

    def _switch(self, on: bool) -> None:
        """Following a team is turning the feature on; following none, off."""
        from homeframe.features.gates import switch_on_use

        switch_on_use(self._ctx, "sports", on)

    # --- Home Assistant (TeamTracker) --------------------------------------------

    async def _ha_states(self) -> list[dict[str, Any]]:
        raw = await asyncio.wait_for(self._ctx.ha.send_command("get_states"), espn.TIMEOUT)
        return [s for s in raw or [] if isinstance(s, dict)]

    async def _sensors(self, live: bool) -> list[dict[str, Any]]:
        """TeamTracker's sensors, from the last read of Home Assistant's states
        when it is young enough. Home Assistant away: none (ESPN answers)."""
        now = self._clock()
        read = self._s.ha
        ttl = LIVE_SECONDS if live else HA_SECONDS
        if not read.fresh(now, ttl) and read.may_try(now):
            self.reads["ha"] += 1
            try:
                read.ok(now, teamtracker.sensors(await self._states()))
            except Exception as exc:  # noqa: BLE001 - no Home Assistant is no TeamTracker
                read.failed(now, exc)
                read.next_try = now + LIVE_SECONDS
        return list(read.body or [])

    def _sensor_for(self, team: Team, sensors: list[dict[str, Any]]) -> dict[str, Any] | None:
        league = leagues.get(team.league)
        if league is None:
            return None
        want = (league.sport, league.path, team.team_id)
        for sensor in sensors:
            if str(sensor.get("state")) in ("unavailable", "unknown"):
                continue
            if teamtracker.team_key(sensor.get("attributes") or {}) == want:
                return sensor
        return None

    # --- ESPN ----------------------------------------------------------------------

    async def _read(self, read: _Read, url: str, kind: str, ttl: float) -> None:
        now = self._clock()
        if read.fresh(now, ttl) or not read.may_try(now):
            return
        self.reads[kind] += 1
        try:
            read.ok(now, await self._fetch(url))
        except Exception as exc:  # noqa: BLE001 - the last good answer stays
            read.failed(now, exc)
            log.info("sports_read_failed", kind=kind, error=read.error)

    async def catalog(self, league_id: str) -> dict[str, Any]:
        """The league's teams for the picker: ESPN's list, and the teams a
        TeamTracker sensor in Home Assistant follows (`from_home_assistant`).
        A college league's top 25 (`rank`) come first, by rank (#316)."""
        league = leagues.get(league_id)
        if league is None:
            raise ValueError("Pick a league from the list.")
        read = self._s.catalog.setdefault(league_id, _Read())
        polls = self._s.rankings.setdefault(league_id, _Read())
        async with self._lock:
            await self._read(read, espn.teams_url(league), "teams", TEAMS_SECONDS)
            if league.college:
                # The polls come out weekly; a day old is this week's.
                await self._read(polls, espn.rankings_url(league), "rankings", TEAMS_SECONDS)
            sensors = await self._sensors(live=False)
        listed = {t["id"]: dict(t) for t in espn.teams(read.body or {})}
        for team_id, rank in espn.ranks(polls.body or {}).items():
            if team_id in listed:
                listed[team_id]["rank"] = rank
        for sensor in sensors:
            sport, path, team_id = teamtracker.team_key(sensor.get("attributes") or {})
            if (sport, path) != (league.sport, league.path) or not team_id:
                continue
            entry = listed.setdefault(team_id, teamtracker.team_of(sensor))
            entry["from_home_assistant"] = True
        teams = sorted(listed.values(), key=lambda t: (t.get("rank") or 99, t["name"].lower()))
        return {"teams": teams, "error": read.error if not read.body else None}

    def _hot(self, games: list[dict[str, Any]], now: datetime) -> bool:
        """Whether a game is on or about to be: the scoreboard is read every 30 s."""
        for g in games:
            start = _at(g["start"])
            if g["state"] == "in":
                return True
            if g["state"] == "pre" and start - LIVE_BEFORE <= now <= start + LIVE_AFTER:
                return True
        return False

    async def _schedule(
        self, team: Team, league: leagues.League, ttl: float
    ) -> list[dict[str, Any]]:
        """The team's games from its schedule, and from the next part of the
        season too once the schedule's own part has none still to come (espn.py
        `follow_on`: the regular season after the preseason, the postseason
        after the regular season). The next part's schedule is its own cached
        read, read no more often than the first."""
        schedule = self._s.schedules.setdefault(team.key, _Read())
        await self._read(schedule, espn.schedule_url(league, team.team_id), "schedule", ttl)
        body = schedule.body or {}
        games = espn.games(body, team.team_id)
        then = espn.follow_on(body, league, games) if schedule.body is not None else None
        if then is not None:
            more = self._s.schedules.setdefault(f"{team.key}#{then}", _Read())
            url = espn.schedule_url(league, team.team_id, then)
            await self._read(more, url, "schedule", ttl)
            seen = {g["id"] for g in games if g["id"]}
            games += [g for g in espn.games(more.body or {}, team.team_id) if g["id"] not in seen]
        if league.sport == "soccer":
            # A soccer schedule has the games played; the ones to come are its fixtures.
            fixtures = self._s.schedules.setdefault(f"{team.key}#fixtures", _Read())
            await self._read(fixtures, espn.fixtures_url(league, team.team_id), "fixtures", ttl)
            seen = {g["id"] for g in games if g["id"]}
            games += [
                g for g in espn.games(fixtures.body or {}, team.team_id) if g["id"] not in seen
            ]
        return self._with_finals(team, sorted(games, key=lambda g: g["start"]))

    async def _espn_games(
        self, team: Team, now: datetime
    ) -> tuple[list[dict[str, Any]], str | None]:
        league = leagues.get(team.league)
        assert league is not None
        games = await self._schedule(team, league, SCHEDULE_SECONDS)
        if self._hot(games, now):
            # While a game is on, the schedule is read every few minutes too: a
            # game the scoreboard has moved past still ends in the schedule.
            await self._schedule(team, league, HOT_SCHEDULE_SECONDS)
            board = self._s.boards.setdefault(team.league, _Read())
            await self._read(board, espn.scoreboard_url(league), "scoreboard", LIVE_SECONDS)
            live = {g["id"]: g for g in espn.games(board.body or {}, team.team_id) if g["id"]}
            # A final the scoreboard showed is kept until the schedule says so
            # too: the scoreboard moves on to the next day before the schedule does.
            self._finals.setdefault(team.key, {}).update(
                {k: g for k, g in live.items() if g["state"] == "post"}
            )
            games = await self._schedule(team, league, HOT_SCHEDULE_SECONDS)
            games = [_newer(g, live.get(g["id"])) if g["state"] != "post" else g for g in games]
        schedule = self._s.schedules[team.key]
        return games, schedule.error if schedule.body is None else None

    def _with_finals(self, team: Team, games: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen = self._finals.get(team.key)
        if not seen:
            return games
        for g in games:
            if g["state"] == "post":
                seen.pop(g["id"], None)  # the schedule has it now
        return [seen.get(g["id"], g) for g in games]

    # --- what the screens draw -------------------------------------------------------

    async def view(self) -> dict[str, Any]:
        """Every team, what its tile says now, and when to ask again."""
        teams = self.teams()
        now = self._now()
        out: list[dict[str, Any]] = []
        async with self._lock:
            # TeamTracker's sensors are read quickly while one of its teams plays.
            was_live = any(t.get("show") == "live" for t in self._last)
            sensors = await self._sensors(live=was_live) if teams else []
            for team in teams:
                sensor = self._sensor_for(team, sensors)
                if sensor is not None:
                    one = teamtracker.game(sensor)
                    games, source, error = ([one] if one else []), "teamtracker", None
                else:
                    games, error = await self._espn_games(team, now)
                    source = "espn"
                shown = pick(games, now)
                out.append(
                    {
                        **team.public(),
                        "source": source,
                        "error": error,
                        **shown,
                        # "Watch on <TV>" (watch.py): the apps that carry the game while it is on.
                        "watch": watch.summary(shown["game"], now),
                    }
                )
        self._last = out
        live = any(t["show"] == "live" for t in out)
        return {"teams": out, "live": live, "ask_again": LIVE_SECONDS if live else HA_SECONDS}

    def now(self) -> datetime:
        """The service's clock (the tests set it)."""
        return self._now()

    async def team_view(self, key: str) -> dict[str, Any] | None:
        """One team as `view` gives it, or None when it is not followed."""
        return next((t for t in (await self.view())["teams"] if t["key"] == key), None)


def _at(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _newer(schedule: dict[str, Any], board: dict[str, Any] | None) -> dict[str, Any]:
    """The scoreboard's game over the schedule's, keeping what only the schedule
    says (a postseason game's round: a scoreboard's week has a number only)."""
    if board is None:
        return schedule
    return {**board, "round": board.get("round") or schedule.get("round")}


def _next_of(g: dict[str, Any] | None) -> dict[str, Any] | None:
    if g is None:
        return None
    return {
        "start": g["start"],
        "time_known": g["time_known"],
        "home": g["home"],
        "opponent": g["opponent"],
        "stage": g.get("stage"),
        "round": g.get("round"),
        "network": g.get("network"),
    }


def pick(games: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """What a team's tile shows now, from its games (any order):

    - `live`: a game is on;
    - `next`: one starts within NEXT_SOON (even over last night's final);
    - `final`: one finished, and started within FINAL_FOR;
    - `next`: one starts within the WEEK;
    - `quiet`: nothing this week; `next` is the next game if one is known.
    """
    games = sorted(games, key=lambda g: g["start"])
    live = [g for g in games if g["state"] == "in"]
    upcoming = [g for g in games if g["state"] == "pre" and _at(g["start"]) + LIVE_AFTER > now]
    finals = [g for g in games if g["state"] == "post" and now - _at(g["start"]) <= FINAL_FOR]
    nxt = upcoming[0] if upcoming else None
    if live:
        return {"show": "live", "game": live[-1], "next": _next_of(nxt)}
    if nxt and _at(nxt["start"]) - now <= NEXT_SOON:
        return {"show": "next", "game": nxt, "next": None}
    if finals:
        return {"show": "final", "game": finals[-1], "next": _next_of(nxt)}
    if nxt and _at(nxt["start"]) - now <= WEEK:
        return {"show": "next", "game": nxt, "next": None}
    return {"show": "quiet", "game": None, "next": _next_of(nxt)}


def sports_of(ctx: Any) -> SportsService:
    """The one service per context, made on first use (no wiring in AppContext)."""
    service = getattr(ctx, "_sports", None)
    if service is None:
        service = SportsService(ctx)
        ctx._sports = service  # noqa: SLF001
    return service
