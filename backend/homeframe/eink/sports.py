"""The household's teams on an e-ink face and an ESP32 screen (#316).

What the Sports tile says on a wall (frontend pages/window-sports.js), as
lines of the house list: black and white, one line a team, the team that
matters most first. From `SportsService.view()` (sports/service.py), which
decides what each team shows now; this only words it. Pure: no clock of its
own, no store, no network.

    live    "Kraken vs PHI"     "2–1 · 12:34 - 2nd"   inverted: it reads across a room
    final   "Kraken vs SJ"      "2–5 · Final"
    next    "Patriots at NYJ"   "Sun 10 am"           the display's own clock

A quiet team (nothing this week) is left out: an e-ink face has few lines.
The score and the status are ESPN's (or TeamTracker's), as the walls show them.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from homeframe.eink.face import State, clock
from homeframe.eink.words import digits, weekday, word

#: The most teams a face lists.
MAX_LINES = 3
_ORDER = {"live": 0, "final": 1, "next": 2}


def has_sports_tile(config: dict[str, Any] | None) -> bool:
    return any(
        isinstance(t, dict) and t.get("kind") == "sports" for t in (config or {}).get("tiles") or []
    )


def _local(iso: str) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is not None:
        moment = moment.astimezone().replace(tzinfo=None)
    return moment


def _when(game: dict[str, Any], now: datetime, hour12: bool, locale: str) -> str:
    """"7 pm" today, "Tomorrow 7 pm", "Sun 1:25 pm"; the day alone when the
    time is not set yet."""
    moment = _local(game.get("start") or "")
    if moment is None:
        return ""
    today: date = now.date()
    if moment.date() == today:
        day = "" if game.get("time_known", True) else word(locale, "today")
    elif moment.date() == today + timedelta(days=1):
        day = word(locale, "tomorrow")
    else:
        day = weekday(moment, locale)
    if not game.get("time_known", True):
        return day
    return f"{day} {clock(moment, hour12, locale)}".strip()


def ordered(teams: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The teams worth a line, the one that matters most first (a game on,
    a final, the soonest game), as the wall's tile orders them."""
    shown = [t for t in teams if isinstance(t, dict) and t.get("show") in _ORDER and t.get("game")]
    return sorted(shown, key=lambda t: (_ORDER[t["show"]], str(t["game"].get("start") or "")))


def line(team: dict[str, Any], now: datetime, hour12: bool, locale: str) -> State | None:
    game = team.get("game") or {}
    show = team.get("show")
    if show not in _ORDER or not game:
        return None
    ours = str(team.get("short") or team.get("name") or "").strip()
    opponent = game.get("opponent") or {}
    theirs = str(opponent.get("abbr") or opponent.get("short") or opponent.get("name") or "")
    label = word(locale, "sports_vs" if game.get("home") else "sports_at",
                 team=ours, other=theirs.strip())
    if show == "next":
        return State(label, _when(game, now, hour12, locale))
    score = game.get("score") or {}
    said = ""
    if score.get("team") is not None and score.get("opponent") is not None:
        said = digits(f"{score['team']}–{score['opponent']}", locale)
    status = str(game.get("status") or "").strip()
    value = " · ".join(part for part in (said, status) if part)
    return State(label, value, attention=show == "live")


def lines(view: dict[str, Any] | None, now: datetime, hour12: bool, locale: str) -> list[State]:
    """The face's lines for the household's teams: up to MAX_LINES."""
    out = []
    for team in ordered(list((view or {}).get("teams") or [])):
        said = line(team, now, hour12, locale)
        if said is not None:
            out.append(said)
        if len(out) >= MAX_LINES:
            break
    return out


def one_line(view: dict[str, Any] | None, now: datetime, hour12: bool, locale: str) -> str:
    """The one line a small screen has room for (an ESP32 screen's sports
    line): the team that matters most, "Kraken vs PHI  2–1 · 2nd"; empty
    when no team plays this week."""
    found = lines(view, now, hour12, locale)
    if not found:
        return ""
    return f"{found[0].label}  {found[0].value}".strip()
