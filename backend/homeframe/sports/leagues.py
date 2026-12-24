"""The leagues a household picks a team from.

Each is ESPN's sport and league path (site.api.espn.com/apis/site/v2/sports/
<sport>/<league>/...), which is also what a TeamTracker sensor says it reads
(`sport_path`, `league_path`), so one team is the same team from either source.
Tested against recorded data: MLS, the NFL and the NHL (backend/tests/fixtures/
sports). The others use the same endpoints and the same shapes.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class League:
    id: str
    name: str
    sport: str
    path: str

    def public(self) -> dict[str, str]:
        return {"id": self.id, "name": self.name, "sport": self.sport}


LEAGUES: tuple[League, ...] = (
    League("nfl", "NFL", "football", "nfl"),
    League("nba", "NBA", "basketball", "nba"),
    League("mlb", "MLB", "baseball", "mlb"),
    League("nhl", "NHL", "hockey", "nhl"),
    League("mls", "MLS", "soccer", "usa.1"),
    League("wnba", "WNBA", "basketball", "wnba"),
    League("nwsl", "NWSL", "soccer", "usa.nwsl"),
    League("epl", "Premier League", "soccer", "eng.1"),
)

_BY_ID = {league.id: league for league in LEAGUES}
_BY_PATH = {(league.sport, league.path): league for league in LEAGUES}


def get(league_id: str) -> League | None:
    return _BY_ID.get(league_id)


def by_path(sport: str, path: str) -> League | None:
    """The league ESPN (or a TeamTracker sensor) calls `<sport>/<path>`."""
    return _BY_PATH.get((str(sport or "").lower(), str(path or "").lower()))
