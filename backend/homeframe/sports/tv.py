"""Sports on the TV app's home screen (#311): the followed teams that are on
now or play today, for the quiet line in its info card.

The same answer the boards' tile draws (service.py `view`), cut to today in the
house's zone and to what one line says: our team, theirs, the score and the
clock while it is on, else the start time and the network. The TV words it
(tv-app Sports.kt) in its own language.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _zone(name: str | None) -> Any:
    try:
        return ZoneInfo(name) if name else UTC
    except (ZoneInfoNotFoundError, ValueError):
        return UTC


def _day(iso: str, zone: Any) -> Any:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(zone).date()


def today(
    view: dict[str, Any], zone_name: str | None, now: datetime | None = None
) -> list[dict[str, Any]]:
    """Per team on now or playing today, its line's facts: on now, then to come, then over."""
    zone = _zone(zone_name)
    day = (now or datetime.now(UTC)).astimezone(zone).date()
    out: list[dict[str, Any]] = []
    for team in view.get("teams") or []:
        game = team.get("game")
        if not game or not game.get("start"):
            continue
        if team.get("show") != "live" and _day(game["start"], zone) != day:
            continue
        opponent = game.get("opponent") or {}
        out.append(
            {
                "key": team["key"],
                "team": team.get("short") or team.get("name") or "",
                "opponent": opponent.get("abbr")
                or opponent.get("short")
                or opponent.get("name")
                or "",
                "home": bool(game.get("home")),
                "state": game["state"],
                "score": game.get("score"),
                "status": game.get("status"),
                "start": game["start"],
                "time_known": game.get("time_known") is not False,
                "network": game.get("network"),
                "round": game.get("round"),
            }
        )
    order = {"in": 0, "pre": 1, "post": 2}
    return sorted(out, key=lambda t: (order.get(t["state"], 3), t["start"]))
