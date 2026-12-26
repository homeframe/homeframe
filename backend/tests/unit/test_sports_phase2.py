"""Sports, phase 2 (#311): the parts of an NFL season (preseason, postseason),
which TV app carries a game ("Watch on <TV>"), and the TV app's line for today.

The fixtures added here were recorded from ESPN's public site API on
2026-12-24 (tests/fixtures/sports, each file's `_note` says what was asked) and
trimmed: the Patriots' 2025 postseason and its AFC championship's scoreboard,
the end of their 2025 regular season, and their 2026 preseason. One city's
name is replaced (Cascadia), as in #306's fixtures. Where a test needs a game
still to come in a season that is over, it is shaped by hand from a recorded
one, and says so.
"""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from homeframe.sports import espn, leagues, watch
from homeframe.sports.service import pick
from homeframe.sports.tv import today
from tests.unit.test_sports import PATRIOTS, PATS, SEA, Clock, FakeEspn, load, make

NFL = leagues.get("nfl")
MLS = leagues.get("mls")


# --- the parts of a season ---------------------------------------------------------------


def test_a_postseason_schedule_says_its_rounds() -> None:
    games = espn.games(load("nfl-schedule-postseason"), PATRIOTS)
    assert [g["round"] for g in games] == [
        "Wild Card",
        "Divisional Round",
        "Conference Championships",
        "Super Bowl",
    ]
    assert {g["stage"] for g in games} == {"postseason"}
    afc = games[2]
    assert (afc["home"], afc["opponent"]["abbr"], afc["network"]) == (False, "DEN", "CBS")
    assert espn.season_type(load("nfl-schedule-postseason")) == espn.POSTSEASON


def test_a_postseason_scoreboard_says_its_stage_but_no_round() -> None:
    game = espn.games(load("nfl-scoreboard-postseason"), PATRIOTS)[0]
    assert (game["stage"], game["round"], game["state"]) == ("postseason", None, "post")
    assert [b["name"] for b in game["broadcasts"]] == ["CBS", "Paramount+"]


def test_preseason_and_regular_season_games() -> None:
    pre = espn.games(load("nfl-schedule-preseason"), PATRIOTS)
    assert len(pre) == 3 and {(g["stage"], g["round"]) for g in pre} == {("preseason", None)}
    regular = espn.games(load("nfl-schedule"), PATRIOTS)
    assert {(g["stage"], g["round"]) for g in regular} == {(None, None)}


def test_the_next_part_of_the_season_is_read_once_this_one_is_over() -> None:
    over = load("nfl-schedule-regular-over")
    assert espn.follow_on(over, NFL, espn.games(over, PATRIOTS)) == espn.POSTSEASON
    pre = load("nfl-schedule-preseason")
    assert espn.follow_on(pre, NFL, espn.games(pre, PATRIOTS)) == espn.REGULAR
    # A game still to come: nothing more to read.
    now = {**load("nfl-schedule"), "season": {"type": 2}}
    assert espn.follow_on(now, NFL, espn.games(now, PATRIOTS)) is None
    # After the postseason, nothing; and soccer numbers its own parts.
    post = load("nfl-schedule-postseason")
    assert espn.follow_on(post, NFL, espn.games(post, PATRIOTS)) is None
    assert espn.follow_on({"season": {"type": 2}, "events": []}, MLS, []) is None
    # A schedule that doesn't say (the #306 fixtures): nothing either.
    assert espn.follow_on({"events": []}, NFL, []) is None
    assert espn.schedule_url(NFL, "17", 3).endswith("/football/nfl/teams/17/schedule?seasontype=3")


def _wild_card_still_to_come() -> dict[str, Any]:
    """The recorded postseason as it stood before its first game: the Wild Card game
    set back to "scheduled" by hand, and the rounds not yet known left out."""
    body = load("nfl-schedule-postseason")
    body["events"] = body["events"][:1]
    first = body["events"][0]["competitions"][0]
    first["status"]["type"].update(state="pre", completed=False, shortDetail="1/11 - 8:15 PM EST")
    for c in first["competitors"]:
        c.pop("score", None)
        c.pop("winner", None)
    return body


async def test_after_week_18_the_playoff_game_is_next(tmp_path) -> None:
    clock = Clock(datetime(2026, 1, 8, 18, 0, tzinfo=UTC))
    fake = FakeEspn(
        **{
            "nfl/teams/17/schedule": load("nfl-schedule-regular-over"),
            "nfl/teams/17/schedule?seasontype=3": _wild_card_still_to_come(),
        }
    )
    s = make(tmp_path, clock, fake, teams=(PATS,))
    team = (await s.view())["teams"][0]
    assert (team["show"], team["game"]["round"], team["game"]["opponent"]["abbr"]) == (
        "next",
        "Wild Card",
        "LAC",
    )
    assert [u.rsplit("/", 1)[1] for u in fake.asked] == ["schedule", "schedule?seasontype=3"]
    # The second part is cached as the first is: six hours, not every look.
    clock.tick(5 * 60)
    await s.view()
    assert s.reads["schedule"] == 2


async def test_after_the_preseason_the_opener_is_next(tmp_path) -> None:
    clock = Clock(datetime(2026, 9, 1, 18, 0, tzinfo=UTC))
    opener = load("nfl-schedule")
    # One recorded game, moved by hand to the opener's date.
    event = copy.deepcopy(opener["events"][2])
    event["date"] = event["competitions"][0]["date"] = "2026-09-06T17:00Z"
    regular = {"season": {"type": 2}, "events": [event]}
    fake = FakeEspn(
        **{
            "nfl/teams/17/schedule": load("nfl-schedule-preseason"),
            "nfl/teams/17/schedule?seasontype=2": regular,
        }
    )
    team = (await make(tmp_path, clock, fake, teams=(PATS,)).view())["teams"][0]
    assert (team["show"], team["game"]["start"], team["game"]["stage"]) == (
        "next",
        "2026-09-06T17:00:00Z",
        None,
    )


async def test_a_live_playoff_game_keeps_its_round_from_the_schedule(tmp_path) -> None:
    body = _wild_card_still_to_come()
    start = datetime(2026, 1, 12, 1, 15, tzinfo=UTC)
    board = load("nfl-scoreboard-postseason")
    live = copy.deepcopy(board["events"][0])
    live["id"] = live["competitions"][0]["id"] = body["events"][0]["id"]
    live["competitions"][0]["status"]["type"].update(state="in", shortDetail="2:00 - 2nd")
    clock = Clock(start + timedelta(minutes=50))
    fake = FakeEspn(
        **{
            "nfl/teams/17/schedule": {**body, "requestedSeason": {"type": 3}},
            "nfl/scoreboard": {"events": [live]},
        }
    )
    team = (await make(tmp_path, clock, fake, teams=(PATS,)).view())["teams"][0]
    assert (team["show"], team["game"]["round"], team["game"]["status"]) == (
        "live",
        "Wild Card",
        "2:00 - 2nd",
    )


# --- which app carries it ------------------------------------------------------------------


def test_networks_as_espn_names_them_map_to_the_apps_that_carry_them() -> None:
    assert watch.services_for("CBS")[0] == "paramount"
    assert watch.services_for("Fox")[0] == "fox"
    assert watch.services_for("NBC")[0] == "peacock"
    assert watch.services_for("ESPN+") == ("espn",)
    assert watch.services_for("ABC")[0] == "espn"
    assert watch.services_for("TNT")[0] == "max"
    assert watch.services_for("Prime Video") == ("prime",)
    assert watch.services_for("Netflix") == ("netflix",)
    assert watch.services_for("Apple TV") == ("apple_tv",)
    assert watch.services_for("NFL Net")[0] == "nfl"
    assert watch.services_for("Paramount+") == ("paramount",)
    assert "youtube_tv" in watch.services_for("CBS")
    # A local station or a regional network: no app.
    for local in ("KONG", "NBC Sports BA", "Scripps Sports", "NESN", "", "ERADM"):
        assert watch.services_for(local) == ()


def _game(
    *broadcasts: tuple[str, str, str], state: str = "in", start: str = "2026-12-27T18:00:00Z"
):
    found = [{"name": n, "type": t, "market": m} for n, t, m in broadcasts]
    return {
        "state": state,
        "start": start,
        "time_known": True,
        "broadcasts": found,
        "network": espn.network(found, False),
    }


def test_the_carriers_follow_the_network_the_tile_names_first() -> None:
    nhl = _game(
        ("ESPN+", "streaming", "national"),
        ("KONG", "tv", "away"),
        ("ERADM", "radio", "national"),
    )
    assert watch.carriers(nhl) == ["espn"]
    nfl = load("nfl-scoreboard-postseason")
    game = espn.games(nfl, PATRIOTS)[0]
    assert watch.carriers(game)[:2] == ["paramount", "youtube_tv"]
    assert watch.carriers(_game(("KONG", "tv", "home"))) == []
    assert watch.carriers(None) == []


def test_a_game_is_watchable_while_on_and_from_half_an_hour_before() -> None:
    start = datetime(2026, 12, 27, 18, 0, tzinfo=UTC)
    pre = _game(("CBS", "tv", "national"), state="pre")
    assert not watch.watchable(pre, start - timedelta(minutes=31))
    assert watch.watchable(pre, start - timedelta(minutes=29))
    assert watch.watchable(_game(("CBS", "tv", "national")), start + timedelta(hours=2))
    assert not watch.watchable(_game(("CBS", "tv", "national"), state="post"), start)
    assert not watch.watchable({**pre, "time_known": False}, start)
    assert watch.summary(pre, start) == {
        "services": ["Paramount+", "YouTube TV", "Fubo", "DIRECTV"]
    }
    assert watch.summary(pre, start - timedelta(hours=1)) is None


def _tv(tv_id: str, *apps: tuple[str, str], apple: bool = False, online: bool = True):
    return {
        "id": tv_id,
        "name": tv_id.title() + " TV",
        "room": tv_id,
        "apple": apple,
        "online": online,
        "apps": json.dumps([{"package": p, "label": label} for p, label in apps]),
    }


def test_only_the_apps_a_tv_has_are_offered_and_otherwise_which_would_carry_it() -> None:
    game = _game(("CBS", "tv", "national"), ("Paramount+", "streaming", "national"))
    den = _tv("den", ("com.cbs.ott", "Paramount+"), ("com.plexapp.android", "Plex"))
    # A build whose package differs, known by the name the TV lists it by.
    office = _tv("office", ("tv.youtube.unplugged.fire", "YouTube TV"))
    bad = _tv("kids", ("bad;rm -rf /", "Paramount+"))
    apple = _tv("bedroom", ("com.cbs.ott", "Paramount+"), apple=True)
    offered = watch.offers(game, [den, office, bad, apple])
    assert [(t["tv"], [a["package"] for a in t["apps"]]) for t in offered["tvs"]] == [
        ("den", ["com.cbs.ott"]),
        ("office", ["tv.youtube.unplugged.fire"]),
    ]
    assert offered["tvs"][0]["apps"][0]["name"] == "Paramount+"
    assert offered["missing"] == []
    none = watch.offers(game, [_tv("den", ("com.plexapp.android", "Plex"))])
    assert none["tvs"] == [] and none["missing"] == ["Paramount+", "YouTube TV", "Fubo"]
    local = watch.offers(_game(("KONG", "tv", "home")), [den])
    assert local == {"tvs": [], "services": [], "missing": []}
    assert watch.allowed(game, den, "com.cbs.ott")
    assert not watch.allowed(game, den, "com.plexapp.android")
    assert not watch.allowed(game, apple, "com.cbs.ott")


async def test_the_tile_is_told_when_a_game_can_be_put_on(tmp_path) -> None:
    kickoff = datetime(2026, 12, 27, 18, 0, tzinfo=UTC)
    clock = Clock(kickoff - timedelta(minutes=10))
    s = make(tmp_path, clock, FakeEspn(), teams=(PATS,))
    team = (await s.view())["teams"][0]
    assert team["watch"]["services"][0] == "Paramount+"
    clock.tick(-3 * 3600)
    team = (await s.view())["teams"][0]
    assert team["show"] == "next" and team["watch"] is None


# --- the TV app's line ---------------------------------------------------------------------


def test_the_tv_gets_the_teams_on_now_or_playing_today_in_the_houses_zone() -> None:
    nfl = pick(espn.games(load("nfl-schedule"), PATRIOTS), datetime(2026, 12, 27, 15, tzinfo=UTC))
    nhl = {
        "show": "live",
        "game": espn.games(load("nhl-scoreboard-live"), "124292")[0],
        "next": None,
    }
    view = {
        "teams": [
            {**PATS.public(), **nfl},
            {**SEA.public(), **nhl},
        ]
    }
    # 7 AM in Los Angeles on the day of the 10 AM kickoff.
    morning = datetime(2026, 12, 27, 15, tzinfo=UTC)
    lines = today(view, "America/Los_Angeles", morning)
    assert [(t["key"], t["state"]) for t in lines] == [("nhl-124292", "in"), ("nfl-17", "pre")]
    pats = lines[1]
    assert (pats["team"], pats["opponent"], pats["home"], pats["network"]) == (
        "Patriots",
        "NYJ",
        False,
        "CBS",
    )
    # The evening before in Los Angeles is already the day of the game in UTC.
    evening = datetime(2026, 12, 27, 4, tzinfo=UTC)
    assert [t["key"] for t in today(view, "America/Los_Angeles", evening)] == ["nhl-124292"]
    assert [t["key"] for t in today(view, "UTC", evening)] == ["nhl-124292", "nfl-17"]


def test_last_nights_final_on_the_tile_and_tonights_game_on_the_tv() -> None:
    games = espn.games(load("nhl-schedule"), "124292")
    # The day after the recorded final, with the next game moved to that evening (by hand).
    games = [
        {**g, "start": "2026-12-24T03:00:00Z"} if g["opponent"]["abbr"] == "PHI" else g
        for g in games
    ]
    morning = datetime(2026, 12, 23, 18, tzinfo=UTC)  # 10 AM in Los Angeles
    shown = pick(games, morning)
    assert shown["show"] == "final"
    team = {**SEA.public(), **shown}
    lines = today({"teams": [team]}, "America/Los_Angeles", morning)
    assert [(t["state"], t["opponent"], t["start"]) for t in lines] == [
        ("pre", "PHI", "2026-12-24T03:00:00Z")
    ]


def test_package_ids_are_the_play_store_ones():
    # Checked against play.google.com listings (#316): FOX One's id was missing, and
    # the ids below were not listed there at all.
    assert watch.SERVICES["fox"].packages == ("com.fox.foxone",)
    for service in watch.SERVICES.values():
        assert not {"com.fubotv.android", "com.att.tv.openvideo", "com.hbo.hbonow"} & set(
            service.packages
        )
