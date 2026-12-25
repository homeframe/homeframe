"""The built-in source: ESPN's public site API.

    https://site.api.espn.com/apis/site/v2/sports/<sport>/<league>/teams
    https://site.api.espn.com/apis/site/v2/sports/<sport>/<league>/teams/<id>/schedule
    https://site.api.espn.com/apis/site/v2/sports/<sport>/<league>/scoreboard
    https://site.api.espn.com/apis/site/v2/sports/<sport>/<league>/rankings

A soccer team's schedule lists the games played only; its games still to come
are the same URL with `?fixture=true` (`fixtures_url`), read beside it. The
rankings (college leagues only) are the week's polls: the AP Top 25 is the one
the picker shows (`ranks`).

No key and no account, and also no documentation and no promise: ESPN can
change or close it at any time. So everything here reads defensively (a field
missing is a field unsaid, never an error), the poller (service.py) caches and
backs off, and the help article says plainly that the source is unofficial.

The two endpoints describe a game in two slightly different shapes (a
schedule's score is `{"value", "displayValue"}`, a scoreboard's a string; a
schedule's broadcasts are `[{type, market, media}]`, a scoreboard's
`[{market, names}]` beside `geoBroadcasts` in the schedule's shape). `game()`
reads either into one shape, the one TeamTracker's sensors are read into too
(teamtracker.py) and the screens draw:

    {"id", "state": "pre" | "in" | "post", "start" (ISO, UTC), "time_known",
     "home" (our team at home), "opponent": {"name", "short", "abbr"},
     "score": {"team", "opponent"} | None, "status" (ESPN's short line: "Final",
     "12:34 - 2nd", "63'"), "period", "clock", "winner", "venue",
     "broadcasts": [{"name", "type": "tv" | "streaming" | "radio" | "",
                     "market": "national" | "home" | "away" | ""}],
     "network" (the one to show), "last_play",
     "stage": "preseason" | "postseason" | None, "round" (a postseason game's
     round as ESPN names it: "Wild Card", "Super Bowl"; else None)}

A team's schedule answers for one part of the season only (`season.type`:
1 preseason, 2 regular season, 3 postseason, 4 off-season), so once the part
it answers for has nothing still to come, the poller reads the next part as
well (`follow_on`): the regular season's opener after the preseason, a
playoff game after week 18.

The broadcasts are kept as given, every one of them, for the "put it on the
TV" step that follows (#306).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import httpx

from homeframe.core.logging import get_logger
from homeframe.sports.leagues import League

log = get_logger(__name__)

BASE = "https://site.api.espn.com/apis/site/v2/sports"
#: One request's limit: a screen's ask never waits longer on ESPN than this.
TIMEOUT = 8.0
#: The most a response may be (a season's schedule is about half a megabyte).
MAX_BYTES = 4 * 1024 * 1024


class SourceError(Exception):
    """ESPN did not answer with something readable. `retry_after`: seconds it asked for."""

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


#: How many teams a college league's list is asked for: every school (ESPN
#: answers 50 without it). College football lists about 760.
COLLEGE_LIMIT = 1000


def teams_url(league: League) -> str:
    url = f"{BASE}/{league.sport}/{league.path}/teams"
    return f"{url}?limit={COLLEGE_LIMIT}" if league.college else url


def fixtures_url(league: League, team_id: str) -> str:
    """A soccer team's games still to come (its schedule has the ones played)."""
    return f"{BASE}/{league.sport}/{league.path}/teams/{team_id}/schedule?fixture=true"


def rankings_url(league: League) -> str:
    return f"{BASE}/{league.sport}/{league.path}/rankings"


def schedule_url(league: League, team_id: str, season_type: int | None = None) -> str:
    url = f"{BASE}/{league.sport}/{league.path}/teams/{team_id}/schedule"
    return f"{url}?seasontype={season_type}" if season_type else url


def scoreboard_url(league: League) -> str:
    return f"{BASE}/{league.sport}/{league.path}/scoreboard"


async def get_json(url: str) -> dict[str, Any]:
    """GET one of the URLs above. Raises SourceError."""
    try:
        async with httpx.AsyncClient(
            timeout=TIMEOUT, follow_redirects=False, headers={"Accept": "application/json"}
        ) as client:
            response = await client.get(url)
    except httpx.HTTPError as exc:
        raise SourceError(f"ESPN did not answer ({exc.__class__.__name__})") from exc
    if response.status_code == 429 or response.status_code >= 500:
        after = response.headers.get("retry-after")
        try:
            wait = float(after) if after else None
        except ValueError:
            wait = None
        raise SourceError(f"ESPN is busy ({response.status_code})", retry_after=wait)
    if response.status_code != 200:
        raise SourceError(f"ESPN answered {response.status_code}")
    if len(response.content) > MAX_BYTES:
        raise SourceError("ESPN's answer was too large")
    try:
        body = response.json()
    except ValueError as exc:
        raise SourceError("ESPN's answer was not JSON") from exc
    if not isinstance(body, dict):
        raise SourceError("ESPN's answer was not an object")
    return body


# --- reading ----------------------------------------------------------------------


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


_CLUB_SUFFIX = re.compile(r"\s+(?:FC|SC|CF)$")


def team_of(raw: Any) -> dict[str, str]:
    """A team as the picker and the tile name it."""
    t = raw if isinstance(raw, dict) else {}
    name = _text(t.get("displayName")) or _text(t.get("name"))
    short = _text(t.get("shortDisplayName"))
    if not short or (name != short and name.startswith(short + " ")):
        # A soccer club's short name is its city ("Atlanta" for Atlanta United
        # FC): the club's own name says which team, as the other leagues' do.
        short = _text(t.get("nickname")) or _CLUB_SUFFIX.sub("", name) or short
    return {
        "id": _text(str(t.get("id") or "")),
        "name": name,
        "short": short or _text(t.get("name")),
        "abbr": _text(t.get("abbreviation")),
    }


def teams(body: dict[str, Any]) -> list[dict[str, str]]:
    """The league's teams from its `/teams` answer, by name."""
    found: list[dict[str, str]] = []
    for sport in body.get("sports") or []:
        for league in (sport or {}).get("leagues") or []:
            for entry in (league or {}).get("teams") or []:
                team = team_of((entry or {}).get("team"))
                if team["id"] and team["name"]:
                    found.append(team)
    return sorted(found, key=lambda t: t["name"].lower())


#: The poll the picker ranks by, first that the answer has; else its first poll.
_POLLS = ("ap", "cfp")


def ranks(body: dict[str, Any]) -> dict[str, int]:
    """Team id -> this week's rank, from a `/rankings` answer: the AP Top 25
    where there is one (college football's playoff committee ranks only part
    of the season)."""
    polls = [p for p in body.get("rankings") or [] if isinstance(p, dict) and p.get("ranks")]
    if not polls:
        return {}
    poll = next((p for kind in _POLLS for p in polls if p.get("type") == kind), polls[0])
    found: dict[str, int] = {}
    for entry in poll.get("ranks") or []:
        if not isinstance(entry, dict):
            continue
        rank = _int(entry.get("current"))
        team = entry.get("team") if isinstance(entry.get("team"), dict) else {}
        team_id = _text(str(team.get("id") or ""))
        if team_id and rank and 0 < rank <= 25:
            found.setdefault(team_id, rank)
    return found


def _score(value: Any) -> str | None:
    if isinstance(value, dict):
        value = value.get("displayValue", value.get("value"))
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if value is None or value == "":
        return None
    return str(value)


def _when(value: Any) -> str | None:
    """ESPN's "2026-12-27T18:00Z" as an ISO instant in UTC, or None."""
    text = _text(value)
    if not text:
        return None
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return when.astimezone(UTC).isoformat().replace("+00:00", "Z")


_TYPES = {"tv": "tv", "streaming": "streaming", "radio": "radio", "web": "streaming"}


def broadcasts(competition: dict[str, Any]) -> list[dict[str, str]]:
    """Every broadcast ESPN lists for a game, as given: name, kind, market."""
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, str]] = []

    def add(name: str, kind: str, market: str) -> None:
        name = name.strip()
        if not name or (name, market) in seen:
            return
        seen.add((name, market))
        out.append({"name": name, "type": kind, "market": market})

    detailed = competition.get("geoBroadcasts") or []
    if not detailed and any(
        isinstance(b, dict) and "media" in b for b in competition.get("broadcasts") or []
    ):
        detailed = competition.get("broadcasts") or []
    for b in detailed:
        if not isinstance(b, dict):
            continue
        kind = _TYPES.get(_text((b.get("type") or {}).get("shortName")).lower(), "")
        market = _text((b.get("market") or {}).get("type")).lower()
        add(_text((b.get("media") or {}).get("shortName")), kind, market)
    if not out:
        # The scoreboard's own shape: names by market, no kind.
        for b in competition.get("broadcasts") or []:
            if not isinstance(b, dict):
                continue
            market = _text(b.get("market")).lower()
            for name in b.get("names") or []:
                add(_text(name), "", market)
    return out


def network(found: list[dict[str, str]], home: bool | None) -> str | None:
    """The one place to say it is on: national TV first, then our team's own
    local channel, then national streaming, then whatever there is. (An NHL
    game lists ESPN+ nationally nearly every night; the local channel is what
    a household at home turns on.)"""
    ours = "home" if home else "away"

    def first(**want: str) -> str | None:
        for b in found:
            if all(b.get(k) == v for k, v in want.items()):
                return b["name"]
        return None

    return (
        first(market="national", type="tv")
        or first(market=ours, type="tv")
        or first(market="national", type="streaming")
        or first(market="national")
        or first(market=ours)
        or (found[0]["name"] if found else None)
    )


def game(event: Any, team_id: str) -> dict[str, Any] | None:
    """One event of a schedule or a scoreboard, seen from `team_id`'s side;
    None when the team is not in it or it cannot be read."""
    if not isinstance(event, dict):
        return None
    competitions = event.get("competitions") or []
    competition = competitions[0] if competitions and isinstance(competitions[0], dict) else {}
    competitors = [c for c in competition.get("competitors") or [] if isinstance(c, dict)]
    ours = next(
        (
            c
            for c in competitors
            if str((c.get("team") or {}).get("id") or c.get("id")) == str(team_id)
        ),
        None,
    )
    if ours is None:
        return None
    theirs = next((c for c in competitors if c is not ours), {})
    status = competition.get("status") or event.get("status") or {}
    kind = status.get("type") or {}
    state = _text(kind.get("state")).lower()
    if state not in ("pre", "in", "post"):
        return None
    start = _when(competition.get("date") or event.get("date"))
    if start is None:
        return None
    home = _text(ours.get("homeAway")).lower() == "home"
    found = broadcasts(competition)
    score = None
    if state != "pre":
        mine, other = _score(ours.get("score")), _score(theirs.get("score"))
        if mine is not None and other is not None:
            score = {"team": mine, "opponent": other}
    winner = (
        ours.get("winner") if state == "post" and isinstance(ours.get("winner"), bool) else None
    )
    period = status.get("period")
    stage, round_ = _stage(event)
    return {
        "id": _text(str(event.get("id") or competition.get("id") or "")),
        "state": state,
        "start": start,
        # "TBD": ESPN has the day but not the hour (an NFL week's flexed game).
        "time_known": competition.get("timeValid", event.get("timeValid", True)) is not False,
        "home": home,
        "opponent": {k: v for k, v in team_of(theirs.get("team")).items() if k != "id"},
        "score": score,
        "status": _text(kind.get("shortDetail")) or _text(kind.get("detail")) or None,
        "period": period if isinstance(period, int) else None,
        "clock": _text(status.get("displayClock")) or None,
        "winner": winner,
        "venue": _text((competition.get("venue") or {}).get("fullName")) or None,
        "broadcasts": found,
        "network": network(found, home),
        "last_play": _last_play(competition),
        "stage": stage,
        "round": round_,
    }


#: ESPN's season types (the US leagues'; soccer numbers its own differently).
PRESEASON, REGULAR, POSTSEASON, OFFSEASON = 1, 2, 3, 4
_STAGES = {PRESEASON: "preseason", POSTSEASON: "postseason"}
#: The part of the season that comes after the one a schedule answered for.
_NEXT_PART = {PRESEASON: REGULAR, REGULAR: POSTSEASON, OFFSEASON: PRESEASON}


def _int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    return None


def season_type(body: dict[str, Any]) -> int | None:
    """The part of the season a schedule answered for: what was asked, else the current."""
    for key in ("requestedSeason", "season"):
        part = body.get(key)
        if isinstance(part, dict) and _int(part.get("type")) is not None:
            return _int(part.get("type"))
    return None


def follow_on(body: dict[str, Any], league: League, games: list[dict[str, Any]]) -> int | None:
    """The part of the season to read as well, or None: the next one, once the
    schedule's own part has no game still to come. Never for soccer, whose
    leagues number their seasons' parts their own way."""
    if league.sport == "soccer":
        return None
    if any(g["state"] != "post" for g in games):
        return None
    return _NEXT_PART.get(season_type(body) or 0)


def _stage(event: dict[str, Any]) -> tuple[str | None, str | None]:
    """(stage, round): a schedule's event says `seasonType`, a scoreboard's `season`."""
    kind = event.get("seasonType") or event.get("season") or {}
    stage = _STAGES.get(_int(kind.get("type")) or 0) if isinstance(kind, dict) else None
    week = event.get("week")
    round_ = _text(week.get("text")) if stage == "postseason" and isinstance(week, dict) else ""
    return stage, round_ or None


def _last_play(competition: dict[str, Any]) -> str | None:
    """The scoreboard's line on the last play, during a game (football, mostly)."""
    situation = competition.get("situation")
    last = situation.get("lastPlay") if isinstance(situation, dict) else None
    return (_text(last.get("text")) or None) if isinstance(last, dict) else None


def games(body: dict[str, Any], team_id: str) -> list[dict[str, Any]]:
    """The team's games in a schedule or scoreboard answer, by start."""
    found = [g for g in (game(e, team_id) for e in body.get("events") or []) if g]
    return sorted(found, key=lambda g: g["start"])
