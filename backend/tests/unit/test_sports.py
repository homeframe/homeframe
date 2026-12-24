"""Sports (#306): ESPN's answers read into one shape, TeamTracker's sensors into
the same, what a team's tile shows, and how little the poller asks of ESPN.

The ESPN fixtures (tests/fixtures/sports) were recorded from its public site
API on 2026-12-23 and trimmed to what these tests read: an MLS club in its
off-season, the New England Patriots (NFL, a game on Sunday) and an NHL team
with a final last night. Those two teams' city and club names are replaced in
the fixtures ("Cascadia", "Sound FC"). The `-live` scoreboards are shaped by
hand from a recorded scheduled game; nothing was live when they were recorded.
"""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from homeframe.sports import espn, leagues, service, teamtracker
from homeframe.sports.service import SportsService, Team, pick
from homeframe.storage.json_store import JsonStore

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sports"
RECORDED = datetime(2026, 12, 23, 16, 20, tzinfo=UTC)
SOUND, PATRIOTS, JETS, KRAKEN = "9726", "17", "20", "124292"


def load(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.json").read_text())


# --- ESPN, read ----------------------------------------------------------------------


def test_a_leagues_teams_are_listed_by_name() -> None:
    nfl = espn.teams(load("nfl-teams"))
    assert len(nfl) == 32
    assert {
        "id": PATRIOTS,
        "name": "New England Patriots",
        "short": "Patriots",
        "abbr": "NE",
    } in nfl
    assert [t["name"] for t in nfl] == sorted(t["name"] for t in nfl)
    assert any(
        t["id"] == SOUND and t["name"] == "Cascadia Sound FC" for t in espn.teams(load("mls-teams"))
    )
    assert any(t["id"] == KRAKEN and t["short"] == "Kraken" for t in espn.teams(load("nhl-teams")))
    # A soccer club by its own name, not its city's.
    mls = {t["id"]: t["short"] for t in espn.teams(load("mls-teams"))}
    assert mls[SOUND] == "Sound"
    atlanta = {"displayName": "Atlanta United FC", "shortDisplayName": "Atlanta"}
    assert espn.team_of(atlanta)["short"] == "Atlanta United"


def test_a_schedule_reads_into_games_by_start() -> None:
    games = espn.games(load("nfl-schedule"), PATRIOTS)
    assert [g["state"] for g in games] == ["post", "post", "pre", "pre", "pre"]
    jets = games[2]
    assert jets["start"] == "2026-12-27T18:00:00Z"
    assert jets["home"] is False
    assert jets["opponent"] == {"name": "New York Jets", "short": "Jets", "abbr": "NYJ"}
    assert jets["score"] is None and jets["winner"] is None
    assert jets["network"] == "CBS"
    assert jets["broadcasts"] == [{"name": "CBS", "type": "tv", "market": "national"}]
    assert jets["venue"] == "MetLife Stadium"
    # ESPN has the day of week 18's game but not the hour yet.
    assert games[4]["time_known"] is False and games[4]["broadcasts"] == []


def test_a_final_from_a_schedule_has_the_score_as_strings() -> None:
    last = espn.games(load("nhl-schedule"), KRAKEN)[1]
    assert (last["state"], last["status"]) == ("post", "Final")
    assert last["score"] == {"team": "2", "opponent": "5"}
    assert last["winner"] is False
    assert last["home"] is True and last["opponent"]["abbr"] == "SJ"
    # National streaming is listed nearly every night; the home channel is what to say.
    assert last["network"] == "KONG"
    assert {"name": "ESPN+", "type": "streaming", "market": "national"} in last["broadcasts"]


def test_soccer_lists_newest_first_and_the_games_come_out_by_start() -> None:
    games = espn.games(load("mls-schedule"), SOUND)
    assert [g["start"] for g in games] == sorted(g["start"] for g in games)
    assert all(g["state"] == "post" for g in games)


def test_a_live_scoreboard_game() -> None:
    [live] = espn.games(load("nfl-scoreboard-live"), PATRIOTS)
    assert (live["state"], live["status"], live["clock"], live["period"]) == (
        "in",
        "8:12 - 3rd",
        "8:12",
        3,
    )
    assert live["score"] == {"team": "17", "opponent": "10"}
    assert live["network"] == "CBS"
    [theirs] = espn.games(load("nfl-scoreboard-live"), JETS)
    assert theirs["score"] == {"team": "10", "opponent": "17"} and theirs["home"] is True


def test_a_scoreboard_without_geo_broadcasts_still_says_where() -> None:
    body = copy.deepcopy(load("nfl-scoreboard-live"))
    body["events"][0]["competitions"][0].pop("geoBroadcasts")
    [live] = espn.games(body, PATRIOTS)
    assert live["broadcasts"] == [{"name": "CBS", "type": "", "market": "national"}]
    assert live["network"] == "CBS"


def test_what_cannot_be_read_is_left_out() -> None:
    assert espn.games({"events": [None, {}, {"competitions": [{}]}]}, PATRIOTS) == []
    assert espn.games({}, PATRIOTS) == []
    assert espn.teams({"sports": None}) == []


# --- TeamTracker --------------------------------------------------------------------


def tt_sensor(state: str = "IN", **attrs: Any) -> dict[str, Any]:
    base = {
        "sport_path": "hockey",
        "league_path": "nhl",
        "league": "NHL",
        "team_id": KRAKEN,
        "team_abbr": "SEA",
        "team_name": "Kraken",
        "team_long_name": "Cascadia Kraken",
        "opponent_abbr": "PHI",
        "opponent_name": "Flyers",
        "opponent_long_name": "Philadelphia Flyers",
        "date": "2026-12-30T02:40Z",
        "kickoff_in": "in 7 days",
        "team_homeaway": "home",
        "team_score": 2,
        "opponent_score": 1,
        "clock": "12:34 - 2nd",
        "quarter": 2,
        "tv_network": "KONG",
        "venue": "Climate Pledge Arena",
        "last_play": "Goal! Cascadia",
        "team_winner": None,
    }
    return {"entity_id": "sensor.kraken", "state": state, "attributes": {**base, **attrs}}


def test_a_teamtracker_sensor_reads_into_the_same_shape() -> None:
    g = teamtracker.game(tt_sensor())
    assert g is not None
    assert (g["state"], g["start"], g["home"], g["status"], g["period"]) == (
        "in",
        "2026-12-30T02:40:00Z",
        True,
        "12:34 - 2nd",
        2,
    )
    assert g["score"] == {"team": "2", "opponent": "1"}
    assert g["opponent"] == {"name": "Philadelphia Flyers", "short": "Flyers", "abbr": "PHI"}
    assert (g["network"], g["broadcasts"]) == ("KONG", [{"name": "KONG", "type": "", "market": ""}])
    assert g["last_play"] == "Goal! Cascadia"
    pre = teamtracker.game(tt_sensor("PRE", team_score=None, opponent_score=None))
    assert pre is not None and pre["score"] is None
    assert teamtracker.game(tt_sensor("NOT_FOUND")) is None
    assert teamtracker.game(tt_sensor("BYE")) is None
    assert teamtracker.team_key(tt_sensor()["attributes"]) == ("hockey", "nhl", KRAKEN)
    assert teamtracker.is_teamtracker(tt_sensor())
    assert not teamtracker.is_teamtracker(
        {"entity_id": "sensor.x", "attributes": {"team_abbr": "SEA"}}
    )


def test_a_league_is_found_by_its_espn_paths() -> None:
    assert leagues.by_path("soccer", "usa.1").id == "mls"
    assert leagues.by_path("Hockey", "NHL").id == "nhl"
    assert leagues.by_path("cricket", "ipl") is None


# --- what the tile shows --------------------------------------------------------------


def test_the_test_set_on_the_day_it_was_recorded() -> None:
    nfl = pick(espn.games(load("nfl-schedule"), PATRIOTS), RECORDED)
    assert nfl["show"] == "next" and nfl["game"]["opponent"]["abbr"] == "NYJ"
    nhl = pick(espn.games(load("nhl-schedule"), KRAKEN), RECORDED)
    assert nhl["show"] == "final" and nhl["game"]["score"] == {"team": "2", "opponent": "5"}
    assert nhl["next"]["opponent"]["abbr"] == "PHI"
    mls = pick(espn.games(load("mls-schedule"), SOUND), RECORDED)
    assert mls == {"show": "quiet", "game": None, "next": None}


def test_a_final_lasts_about_a_day_and_a_game_soon_wins_over_it() -> None:
    games = espn.games(load("nhl-schedule"), KRAKEN)
    final_start = datetime(2026, 12, 23, 2, 40, tzinfo=UTC)
    assert pick(games, final_start + timedelta(hours=26))["show"] == "final"
    later = pick(games, final_start + timedelta(hours=28))
    # The next game is Dec 30: within the week.
    assert (later["show"], later["game"]["opponent"]["abbr"]) == ("next", "PHI")
    soon = [
        {**g, "start": "2026-12-23T20:00:00Z"} if g["opponent"]["abbr"] == "PHI" else g
        for g in games
    ]
    assert pick(soon, RECORDED)["show"] == "next"


def test_nothing_this_week_is_quiet_with_the_next_game() -> None:
    games = espn.games(load("nfl-schedule"), PATRIOTS)
    far = [g for g in games if g["start"] >= "2027-01-01"]
    quiet = pick(far, RECORDED)
    assert quiet["show"] == "quiet" and quiet["game"] is None
    assert quiet["next"]["start"] == "2027-01-04T01:20:00Z"
    assert quiet["next"]["opponent"]["abbr"] == "DEN"


# --- the poller ------------------------------------------------------------------------


class Clock:
    def __init__(self, at: datetime) -> None:
        self.at = at
        self.mono = 1000.0

    def now(self) -> datetime:
        return self.at

    def tick(self, seconds: float) -> None:
        self.at += timedelta(seconds=seconds)
        self.mono += seconds


class FakeEspn:
    """ESPN, played from the fixtures, counting each URL it is asked for."""

    def __init__(self, **bodies: dict[str, Any]) -> None:
        self.bodies = {
            "nfl/teams/17/schedule": load("nfl-schedule"),
            "nfl/teams/20/schedule": load("nfl-schedule"),
            "nhl/teams/124292/schedule": load("nhl-schedule"),
            "usa.1/teams/9726/schedule": load("mls-schedule"),
            "nfl/scoreboard": load("nfl-scoreboard"),
            "nhl/scoreboard": load("nhl-scoreboard"),
            "nfl/teams": load("nfl-teams"),
            "nhl/teams": load("nhl-teams"),
            "usa.1/teams": load("mls-teams"),
            **bodies,
        }
        self.asked: list[str] = []
        self.fail: Exception | None = None

    async def __call__(self, url: str) -> dict[str, Any]:
        self.asked.append(url)
        if self.fail is not None:
            raise self.fail
        tail = url.split("/sports/", 1)[1].split("/", 1)[1]
        return copy.deepcopy(self.bodies[tail])


def make(
    tmp_path: Path,
    clock: Clock,
    fake: FakeEspn,
    states: list[dict[str, Any]] | None = None,
    teams: tuple[Team, ...] = (),
) -> SportsService:
    ctx = SimpleNamespace(store=JsonStore(tmp_path / "data"))

    async def ha() -> list[dict[str, Any]]:
        if states is None:
            raise ConnectionError("no Home Assistant")
        return states

    s = SportsService(ctx, fetch=fake, states=ha, now=clock.now, clock=lambda: clock.mono)
    s._switch = lambda on: None  # type: ignore[method-assign]
    if teams:
        s._save(list(teams))
    return s


PATS = Team("nfl-17", "nfl", PATRIOTS, "New England Patriots", "Patriots", "NE")
NYJ = Team("nfl-20", "nfl", JETS, "New York Jets", "Jets", "NYJ")
SEA = Team("nhl-124292", "nhl", KRAKEN, "Cascadia Kraken", "Kraken", "SEA")
SFC = Team("mls-9726", "mls", SOUND, "Cascadia Sound FC", "Sound", "SEA")


async def test_with_no_game_on_a_schedule_is_read_every_six_hours_and_no_scoreboard(
    tmp_path: Path,
) -> None:
    clock, fake = Clock(RECORDED), FakeEspn()
    s = make(tmp_path, clock, fake, teams=(PATS, SEA, SFC))
    view = await s.view()
    assert [(t["key"], t["show"], t["source"]) for t in view["teams"]] == [
        ("nfl-17", "next", "espn"),
        ("nhl-124292", "final", "espn"),
        ("mls-9726", "quiet", "espn"),
    ]
    assert (view["live"], view["ask_again"]) == (False, service.HA_SECONDS)
    assert s.reads["schedule"] == 3 and s.reads["scoreboard"] == 0
    for _ in range(20):  # twenty screens, or one screen for an hour and a half
        clock.tick(5 * 60 - 1)
        await s.view()
    assert s.reads["schedule"] == 3
    clock.tick(service.SCHEDULE_SECONDS)
    await s.view()
    assert s.reads["schedule"] == 6 and s.reads["scoreboard"] == 0


async def test_while_a_game_is_on_the_scoreboard_is_read_every_30_seconds_once_per_league(
    tmp_path: Path,
) -> None:
    kickoff = datetime(2026, 12, 27, 18, 0, tzinfo=UTC)
    clock = Clock(kickoff + timedelta(minutes=90))
    fake = FakeEspn(**{"nfl/scoreboard": load("nfl-scoreboard-live")})
    s = make(tmp_path, clock, fake, teams=(PATS, NYJ))
    view = await s.view()
    pats, jets = view["teams"]
    assert (pats["show"], pats["game"]["score"], pats["game"]["status"]) == (
        "live",
        {"team": "17", "opponent": "10"},
        "8:12 - 3rd",
    )
    assert jets["game"]["score"] == {"team": "10", "opponent": "17"}
    assert (view["live"], view["ask_again"]) == (True, 30)
    # Two teams, one league: one scoreboard read.
    assert (s.reads["schedule"], s.reads["scoreboard"]) == (2, 1)
    clock.tick(10)
    await s.view()
    assert s.reads["scoreboard"] == 1
    clock.tick(21)
    await s.view()
    assert (s.reads["schedule"], s.reads["scoreboard"]) == (2, 2)
    clock.tick(service.HOT_SCHEDULE_SECONDS)
    await s.view()
    assert (s.reads["schedule"], s.reads["scoreboard"]) == (4, 3)


async def test_the_scoreboard_starts_15_minutes_before_the_game(tmp_path: Path) -> None:
    kickoff = datetime(2026, 12, 27, 18, 0, tzinfo=UTC)
    clock, fake = Clock(kickoff - timedelta(minutes=16)), FakeEspn()
    s = make(tmp_path, clock, fake, teams=(PATS,))
    await s.view()
    assert s.reads["scoreboard"] == 0
    clock.tick(120)
    await s.view()
    assert s.reads["scoreboard"] == 1


async def test_a_final_on_the_scoreboard_stays_after_the_scoreboard_moves_on(
    tmp_path: Path,
) -> None:
    kickoff = datetime(2026, 12, 27, 18, 0, tzinfo=UTC)
    final = copy.deepcopy(load("nfl-scoreboard-live"))
    status = final["events"][0]["competitions"][0]["status"]
    status["type"] = {**status["type"], "state": "post", "completed": True, "shortDetail": "Final"}
    clock = Clock(kickoff + timedelta(hours=3, minutes=10))
    fake = FakeEspn(**{"nfl/scoreboard": final})
    s = make(tmp_path, clock, fake, teams=(PATS,))
    first = (await s.view())["teams"][0]
    assert (first["show"], first["game"]["status"]) == ("final", "Final")
    # The next day's slate; the schedule still says the game is to come.
    fake.bodies["nfl/scoreboard"] = {"events": []}
    clock.tick(60)
    again = (await s.view())["teams"][0]
    assert (again["show"], again["game"]["score"]) == ("final", {"team": "17", "opponent": "10"})
    # And it is not watched any more: no scoreboard reads for it.
    reads = s.reads["scoreboard"]
    clock.tick(60)
    await s.view()
    assert s.reads["scoreboard"] == reads


async def test_a_failed_read_waits_longer_each_time_and_keeps_the_last_answer(
    tmp_path: Path,
) -> None:
    clock, fake = Clock(RECORDED), FakeEspn()
    s = make(tmp_path, clock, fake, teams=(SEA,))
    assert (await s.view())["teams"][0]["show"] == "final"
    fake.fail = espn.SourceError("ESPN did not answer (ConnectError)")
    clock.tick(service.SCHEDULE_SECONDS)
    kept = (await s.view())["teams"][0]
    assert kept["show"] == "final" and kept["error"] is None  # the last good schedule answers
    asked = len(fake.asked)
    for wait in (60, 120, 240):
        clock.tick(wait - 1)
        await s.view()
        assert len(fake.asked) == asked, f"asked again before {wait}s"
        clock.tick(1)
        await s.view()
        asked += 1
        assert len(fake.asked) == asked


async def test_a_busy_espn_is_given_the_time_it_asks_for(tmp_path: Path) -> None:
    clock, fake = Clock(RECORDED), FakeEspn()
    fake.fail = espn.SourceError("ESPN is busy (429)", retry_after=900)
    s = make(tmp_path, clock, fake, teams=(SEA,))
    team = (await s.view())["teams"][0]
    assert team["error"] == "ESPN is busy (429)" and team["show"] == "quiet"
    fake.fail = None
    clock.tick(899)
    await s.view()
    assert len(fake.asked) == 1
    clock.tick(1)
    assert (await s.view())["teams"][0]["show"] == "final"


async def test_a_team_teamtracker_follows_asks_nothing_of_espn(tmp_path: Path) -> None:
    clock, fake = Clock(RECORDED), FakeEspn()
    s = make(
        tmp_path,
        clock,
        fake,
        states=[tt_sensor(), {"entity_id": "light.x", "state": "on"}],
        teams=(SEA, PATS),
    )
    view = await s.view()
    kraken, pats = view["teams"]
    assert (kraken["source"], kraken["show"], kraken["game"]["score"]) == (
        "teamtracker",
        "live",
        {"team": "2", "opponent": "1"},
    )
    assert pats["source"] == "espn"
    assert all("124292" not in url for url in fake.asked)
    # Live: Home Assistant is read again after 30 s, not 5 min.
    clock.tick(31)
    await s.view()
    assert s.reads["ha"] == 2


async def test_without_home_assistant_espn_answers(tmp_path: Path) -> None:
    clock, fake = Clock(RECORDED), FakeEspn()
    s = make(tmp_path, clock, fake, states=None, teams=(SEA,))
    assert (await s.view())["teams"][0]["source"] == "espn"


async def test_no_teams_reads_nothing(tmp_path: Path) -> None:
    clock, fake = Clock(RECORDED), FakeEspn()
    s = make(tmp_path, clock, fake, states=[])
    assert (await s.view())["teams"] == []
    assert fake.asked == [] and s.reads["ha"] == 0


async def test_teams_are_added_only_from_the_leagues_list(tmp_path: Path) -> None:
    clock, fake = Clock(RECORDED), FakeEspn()
    s = make(tmp_path, clock, fake, states=[tt_sensor()])
    nhl = await s.catalog("nhl")
    kraken = next(t for t in nhl["teams"] if t["id"] == KRAKEN)
    assert kraken["from_home_assistant"] is True
    assert sum(1 for t in nhl["teams"] if t.get("from_home_assistant")) == 1
    await s.add("nhl", KRAKEN)
    await s.add("nhl", KRAKEN)  # twice is once
    await s.add("mls", SOUND)
    assert [t.key for t in s.teams()] == ["nhl-124292", "mls-9726"]
    with pytest.raises(ValueError):
        await s.add("nhl", "999999")
    with pytest.raises(ValueError):
        await s.add("cricket", "1")
    # The list is read once a day, not per pick.
    assert s.reads["teams"] == 2
    assert s.remove("nhl-124292") and not s.remove("nhl-124292")
    assert [t.key for t in s.teams()] == ["mls-9726"]
