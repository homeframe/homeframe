"""Sports (#306) over the API: teams picked from a league's list, the feature
switching with them, TeamTracker read through Home Assistant, ESPN otherwise,
and the room's Sports tile offered once a team is followed."""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import AdminClient, without_session
from tests.doubles.mock_ha import VALID_TOKEN, MockHA, threaded_mock_ha

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sports"
RECORDED = datetime(2026, 12, 23, 16, 20, tzinfo=UTC)


def load(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.json").read_text())


BODIES = {
    "hockey/nhl/teams": "nhl-teams",
    "football/nfl/teams": "nfl-teams",
    "soccer/usa.1/teams": "mls-teams",
    "football/nfl/teams/17/schedule": "nfl-schedule",
    "hockey/nhl/teams/124292/schedule": "nhl-schedule",
    "soccer/usa.1/teams/9726/schedule": "mls-schedule",
}


@pytest.fixture
def ha() -> MockHA:
    with threaded_mock_ha() as runner:
        server = runner.mock
        server.state.entity_registry.extend(
            [{"entity_id": "light.kitchen_main", "original_name": "Kitchen", "area_id": "kitchen"}]
        )
        server.state.states.update(
            {
                "light.kitchen_main": {
                    "entity_id": "light.kitchen_main",
                    "state": "on",
                    "attributes": {"friendly_name": "Kitchen"},
                    "last_changed": "2026-12-23T00:00:00+00:00",
                    "last_updated": "2026-12-23T00:00:00+00:00",
                    "context": {"id": "01", "parent_id": None, "user_id": None},
                },
                # A TeamTracker sensor following the Kraken, mid-game.
                "sensor.kraken": {
                    "entity_id": "sensor.kraken",
                    "state": "IN",
                    "attributes": {
                        "sport_path": "hockey",
                        "league_path": "nhl",
                        "league": "NHL",
                        "team_id": "124292",
                        "team_abbr": "SEA",
                        "team_name": "Kraken",
                        "team_long_name": "Cascadia Kraken",
                        "opponent_abbr": "PHI",
                        "opponent_name": "Flyers",
                        "opponent_long_name": "Philadelphia Flyers",
                        "date": "2026-12-23T15:40Z",
                        "team_homeaway": "home",
                        "team_score": 2,
                        "opponent_score": 1,
                        "clock": "12:34 - 2nd",
                        "quarter": 2,
                        "tv_network": "KONG",
                    },
                    "last_changed": "2026-12-23T00:00:00+00:00",
                    "last_updated": "2026-12-23T00:00:00+00:00",
                    "context": {"id": "02", "parent_id": None, "user_id": None},
                },
            }
        )
        yield server


@pytest.fixture
def house(admin_client: AdminClient, ha: MockHA) -> tuple[AdminClient, list[str]]:
    """Home Assistant connected, and ESPN played from the recorded fixtures."""
    admin_client.post("/api/setup/ha", json={"base_url": ha.http_url, "token": VALID_TOKEN})
    from homeframe.sports.service import sports_of

    service = sports_of(admin_client.raw.app.state.ctx)
    asked: list[str] = []

    async def fetch(url: str) -> dict[str, Any]:
        asked.append(url)
        return copy.deepcopy(load(BODIES[url.split("/sports/", 1)[1]]))

    service._fetch = fetch
    service._now = lambda: RECORDED
    return admin_client, asked


def test_teams_are_picked_from_the_list_and_switch_the_feature(house) -> None:
    client, asked = house
    leagues = client.get("/api/sports/leagues").json()["leagues"]
    assert {"id": "mls", "name": "MLS", "sport": "soccer"} in leagues
    assert client.get("/api/sports/teams").json() == {"teams": [], "on": False}
    off = client.get("/api/sports").json()
    assert off["teams"] == [] and off["on"] is False and "zone" in off

    nhl = client.get("/api/sports/leagues/nhl/teams").json()
    kraken = next(t for t in nhl["teams"] if t["id"] == "124292")
    assert kraken["name"] == "Cascadia Kraken" and kraken["from_home_assistant"] is True
    assert client.get("/api/sports/leagues/cricket/teams").status_code == 404

    for league, team in (("nhl", "124292"), ("nfl", "17"), ("mls", "9726")):
        added = client.post("/api/sports/teams", json={"league": league, "team_id": team})
        assert added.status_code == 200, added.text
    listed = added.json()
    assert listed["on"] is True
    assert [(t["key"], t["source"], t["show"]) for t in listed["teams"]] == [
        ("nhl-124292", "teamtracker", "live"),
        ("nfl-17", "espn", "next"),
        ("mls-9726", "espn", "quiet"),
    ]
    bad = client.post("/api/sports/teams", json={"league": "nfl", "team_id": "4242"})
    assert bad.status_code == 422
    typed = client.post("/api/sports/teams", json={"league": "nfl", "team_id": "../../x"})
    assert typed.status_code == 422

    screens = client.get("/api/sports").json()
    assert screens["live"] is True and screens["ask_again"] == 30 and screens["on"] is True
    kraken_now = screens["teams"][0]
    assert kraken_now["game"]["score"] == {"team": "2", "opponent": "1"}
    assert kraken_now["game"]["network"] == "KONG"
    # The Kraken came from Home Assistant: ESPN was never asked for its games.
    assert not any("124292/schedule" in url for url in asked)

    for key in ("nhl-124292", "nfl-17", "mls-9726"):
        assert client.delete(f"/api/sports/teams/{key}").status_code == 200
    assert client.get("/api/sports/teams").json() == {"teams": [], "on": False}
    assert client.delete("/api/sports/teams/nfl-17").status_code == 404


def test_a_followed_team_offers_the_room_a_sports_tile(house) -> None:
    client, _ = house
    before = client.get("/api/window/rooms/kitchen").json()
    assert not any(c["kind"] == "sports" for c in before["candidates"])
    client.post("/api/sports/teams", json={"league": "nfl", "team_id": "17"})
    after = client.get("/api/window/rooms/kitchen").json()
    sports = next(c for c in after["candidates"] if c["kind"] == "sports")
    assert sports["key"] == "sports" and sports.get("default") is False
    made = client.put(
        "/api/window/rooms/kitchen", json={"tiles": [{"key": "sports"}], "scenes": []}
    )
    assert made.status_code == 200, made.text


def test_the_teams_are_for_admins_and_the_scores_for_screens(house) -> None:
    client, _ = house
    with without_session(client) as anonymous:
        assert anonymous.get("/api/sports/teams").status_code in (401, 403)
        assert anonymous.post(
            "/api/sports/teams", json={"league": "nfl", "team_id": "17"}
        ).status_code in (401, 403)
        assert anonymous.get("/api/sports").status_code in (401, 403)
