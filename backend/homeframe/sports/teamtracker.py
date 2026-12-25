"""The first source: Home Assistant's TeamTracker sensors (HACS, `teamtracker`).

A TeamTracker sensor follows one team. Its state is where the game is:

    PRE        the next game is known       IN   it is being played
    POST       it has finished              BYE  (no longer used)
    NOT_FOUND  no game is listed (the off-season, or a wrong team id)

and its attributes say the rest (github.com/vasqued2/ha-teamtracker): `date`,
`kickoff_in`, `team_*` and `opponent_*` (name, abbr, score, homeaway, winner),
`clock` (the status line: "Final", "12:34 - 2nd"), `quarter` (the period),
`tv_network`, `venue`, `last_play`, and `sport_path` / `league_path` /
`team_id`, the same ESPN paths and id a picked team has (leagues.py), which is
how a team the household picked is matched to the sensor that follows it.

A house with TeamTracker set up gets its games from Home Assistant, which
already polls; Homeframe adds no request of its own for that team.
"""

from __future__ import annotations

from typing import Any

from homeframe.sports import espn

STATES = {"PRE": "pre", "IN": "in", "POST": "post"}


def is_teamtracker(state: Any) -> bool:
    """A sensor TeamTracker made (its attributes, since the platform is not in a state)."""
    if not isinstance(state, dict) or not str(state.get("entity_id", "")).startswith("sensor."):
        return False
    attrs = state.get("attributes") or {}
    return bool(attrs.get("sport_path") and attrs.get("league_path") and "team_abbr" in attrs)


def team_key(attrs: dict[str, Any]) -> tuple[str, str, str]:
    """(sport, league path, ESPN team id): what a picked team is matched on."""
    return (
        str(attrs.get("sport_path") or "").lower(),
        str(attrs.get("league_path") or "").lower(),
        str(attrs.get("team_id") or ""),
    )


def sensors(states: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [s for s in states if is_teamtracker(s)]


def _names(attrs: dict[str, Any], side: str) -> dict[str, str]:
    long_name = str(attrs.get(f"{side}_long_name") or attrs.get(f"{side}_name") or "").strip()
    return {
        "name": long_name,
        "short": str(attrs.get(f"{side}_name") or long_name).strip(),
        "abbr": str(attrs.get(f"{side}_abbr") or "").strip(),
    }


def game(state: dict[str, Any]) -> dict[str, Any] | None:
    """The sensor's game in the shape espn.game gives; None with no game (NOT_FOUND, BYE)."""
    phase = STATES.get(str(state.get("state") or "").upper())
    attrs = state.get("attributes") or {}
    start = espn._when(attrs.get("date"))  # noqa: SLF001 - one reading of ESPN's dates
    if phase is None or start is None:
        return None
    home = str(attrs.get("team_homeaway") or "").lower() == "home"
    networks = [n.strip() for n in str(attrs.get("tv_network") or "").split(",") if n.strip()]
    found = [{"name": n, "type": "", "market": ""} for n in networks]
    score = None
    if (
        phase != "pre"
        and attrs.get("team_score") is not None
        and attrs.get("opponent_score") is not None
    ):
        score = {"team": str(attrs["team_score"]), "opponent": str(attrs["opponent_score"])}
    winner = attrs.get("team_winner") if phase == "post" else None
    period = attrs.get("quarter")
    return {
        "id": "",
        "state": phase,
        "start": start,
        "time_known": True,
        "home": home,
        "opponent": _names(attrs, "opponent"),
        "score": score,
        "status": str(attrs.get("clock") or "").strip() or None,
        "period": period if isinstance(period, int) else None,
        "clock": None,
        "winner": winner if isinstance(winner, bool) else None,
        "venue": str(attrs.get("venue") or "").strip() or None,
        "broadcasts": found,
        "network": networks[0] if networks else None,
        "last_play": str(attrs.get("last_play") or "").strip() or None,
        # TeamTracker does not say which part of the season a game is in.
        "stage": None,
        "round": None,
    }


def team_of(state: dict[str, Any]) -> dict[str, str]:
    """The team a sensor follows, as the picker lists it."""
    attrs = state.get("attributes") or {}
    names = _names(attrs, "team")
    return {"id": str(attrs.get("team_id") or ""), **names}
