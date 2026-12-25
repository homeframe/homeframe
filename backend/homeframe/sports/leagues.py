"""The leagues a household picks a team from.

Each is ESPN's sport and league path (site.api.espn.com/apis/site/v2/sports/
<sport>/<league>/...), which is also what a TeamTracker sensor says it reads
(`sport_path`, `league_path`), so one team is the same team from either source.
Tested against recorded data: MLS, the NFL and the NHL (backend/tests/fixtures/
sports), and one recorded answer each for the college leagues, the Champions
League and the PWHL (#316). The others use the same endpoints and the same
shapes. No CFL: ESPN has listed no CFL game since 2023.

College leagues (`college`) list every school, a few hundred, so their teams
are asked for with a limit; and their picker puts this week's AP Top 25
first, by rank (espn.py `ranks`).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class League:
    id: str
    name: str
    sport: str
    path: str
    #: A college league: hundreds of schools, and a weekly top 25.
    college: bool = False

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
    League("ncaaf", "College football (NCAA)", "football", "college-football", college=True),
    League("ncaam", "Men's college basketball (NCAA)", "basketball", "mens-college-basketball",
           college=True),
    League("ucl", "UEFA Champions League", "soccer", "uefa.champions"),
    League("laliga", "La Liga", "soccer", "esp.1"),
    League("bundesliga", "Bundesliga", "soccer", "ger.1"),
    League("seriea", "Serie A", "soccer", "ita.1"),
    League("ligamx", "Liga MX", "soccer", "mex.1"),
    League("pwhl", "PWHL", "hockey", "pwhl"),
)

_BY_ID = {league.id: league for league in LEAGUES}
_BY_PATH = {(league.sport, league.path): league for league in LEAGUES}


def get(league_id: str) -> League | None:
    return _BY_ID.get(league_id)


def by_path(sport: str, path: str) -> League | None:
    """The league ESPN (or a TeamTracker sensor) calls `<sport>/<path>`."""
    return _BY_PATH.get((str(sport or "").lower(), str(path or "").lower()))
