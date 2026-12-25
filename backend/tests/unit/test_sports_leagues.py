"""More leagues (#316): college football and men's basketball (their AP Top 25
first in the picker), the Champions League and Europe's big leagues, Liga MX
and the PWHL.

The fixtures were recorded from ESPN's public site API on 2026-12-25 and
trimmed (each file's `_note` says what was asked); games against one city's
teams were left out, as #306's fixtures replace its name.
"""

from __future__ import annotations

from datetime import UTC, datetime

from homeframe.sports import espn, leagues
from homeframe.sports.service import Team, pick
from tests.unit.test_sports import Clock, FakeEspn, load, make

AT = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
GEORGIA, UTAH, ILLINOIS, MADRID, FLEET = "61", "254", "356", "86", "135279"


def test_the_new_leagues_are_espns_paths() -> None:
    paths = {league.id: (league.sport, league.path) for league in leagues.LEAGUES}
    assert paths["ncaaf"] == ("football", "college-football")
    assert paths["ncaam"] == ("basketball", "mens-college-basketball")
    assert paths["ucl"] == ("soccer", "uefa.champions")
    assert (paths["laliga"], paths["bundesliga"], paths["seriea"], paths["ligamx"]) == (
        ("soccer", "esp.1"), ("soccer", "ger.1"), ("soccer", "ita.1"), ("soccer", "mex.1"),
    )
    assert paths["pwhl"] == ("hockey", "pwhl")
    # ESPN has listed no CFL game since 2023: not offered.
    assert "cfl" not in paths
    assert leagues.by_path("football", "college-football").college
    assert not leagues.get("nfl").college


def test_a_college_league_asks_for_every_school() -> None:
    assert espn.teams_url(leagues.get("ncaaf")).endswith("/college-football/teams?limit=1000")
    assert espn.teams_url(leagues.get("nfl")).endswith("/nfl/teams")


def test_the_ap_poll_ranks_the_schools() -> None:
    ranked = espn.ranks(load("ncaaf-rankings"))
    assert (ranked[GEORGIA], ranked[UTAH]) == (1, 2)
    assert len(ranked) == 6  # the fixture keeps each poll's first six
    assert espn.ranks({}) == {} and espn.ranks({"rankings": [{"type": "ap"}]}) == {}


async def test_the_picker_starts_with_the_top_25(tmp_path) -> None:
    fake = FakeEspn(**{
        "college-football/teams?limit=1000": load("ncaaf-teams"),
        "college-football/rankings": load("ncaaf-rankings"),
    })
    s = make(tmp_path, Clock(AT), fake)
    listed = (await s.catalog("ncaaf"))["teams"]
    assert [(t["short"], t.get("rank")) for t in listed] == [
        ("Georgia", 1), ("Utah", 2),
        ("Alabama", None), ("Auburn", None), ("BYU", None), ("Florida", None),
    ]
    # The polls are read once a day, as the list is.
    await s.catalog("ncaaf")
    assert (s.reads["teams"], s.reads["rankings"]) == (1, 1)
    # A league without polls never asks for them.
    await s.catalog("nfl")
    assert s.reads["rankings"] == 1


async def test_with_no_polls_the_list_is_by_name(tmp_path) -> None:
    fake = FakeEspn(**{"college-football/teams?limit=1000": load("ncaaf-teams")})
    s = make(tmp_path, Clock(AT), fake)
    listed = (await s.catalog("ncaaf"))["teams"]
    assert [t["short"] for t in listed][:2] == ["Alabama", "Auburn"]
    assert not any("rank" in t for t in listed)


def test_a_bowl_game_is_a_postseason_game() -> None:
    games = espn.games(load("ncaaf-schedule"), GEORGIA)
    assert len(games) == 1
    assert (games[0]["opponent"]["abbr"], games[0]["home"]) == ("BYU", True)
    assert (games[0]["stage"], games[0]["round"], games[0]["network"]) == (
        "postseason", "Bowls", "ABC",
    )
    # More than a week away: quiet, and the bowl game is next.
    shown = pick(games, AT)
    assert (shown["show"], shown["next"]["round"]) == ("quiet", "Bowls")


def test_college_basketball_reads_as_the_nba_does() -> None:
    games = espn.games(load("ncaam-schedule"), ILLINOIS)
    assert [g["state"] for g in games] == ["post", "post", "pre", "pre"]
    assert games[0]["score"] is not None
    # The last game was four days ago, the next one more than a week away.
    shown = pick(games, AT)
    assert (shown["show"], shown["next"]["opponent"]["abbr"]) == ("quiet", "WIS")


def test_the_pwhl_reads_as_the_nhl_does() -> None:
    games = espn.games(load("pwhl-schedule"), FLEET)
    shown = pick(games, AT)
    assert shown["show"] == "next"
    assert shown["game"]["opponent"]["short"] == "Vanguards"
    assert shown["game"]["start"] == "2026-12-27T00:00:00Z"


MADRID_UCL = Team("ucl-86", "ucl", MADRID, "Real Madrid", "Real Madrid", "RMA")


async def test_a_soccer_teams_games_to_come_are_read_beside_its_results(tmp_path) -> None:
    fake = FakeEspn(**{
        "uefa.champions/teams/86/schedule": load("ucl-schedule"),
        "uefa.champions/teams/86/schedule?fixture=true": load("ucl-fixtures"),
    })
    s = make(tmp_path, Clock(AT), fake, teams=(MADRID_UCL,))
    team = (await s.view())["teams"][0]
    # Its schedule alone has the games played only: quiet with nothing next.
    assert team["show"] == "quiet"
    assert team["next"]["start"] == "2027-01-19T20:00:00Z"
    assert team["next"]["home"] is True
    assert (s.reads["schedule"], s.reads["fixtures"]) == (1, 1)
    # Cached as the schedule is.
    await s.view()
    assert s.reads["fixtures"] == 1


async def test_soccer_without_its_fixtures_still_shows_its_results(tmp_path) -> None:
    fake = FakeEspn(**{"uefa.champions/teams/86/schedule": load("ucl-schedule")})
    s = make(tmp_path, Clock(datetime(2026, 10, 15, 8, 0, tzinfo=UTC)), fake,
             teams=(MADRID_UCL,))
    team = (await s.view())["teams"][0]
    assert team["show"] == "final"
    assert team["game"]["opponent"]["name"] == "AS Roma"
