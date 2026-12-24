"""#307's server side: a tile's icon changed on a screen, and the car's remote start.

Pinned:

- a screen sets its own tile icons (never another screen's), served in its
  hello as the board's `tile_icons`; "on every screen" is the board's, for
  every screen showing it, and a screen's own wins over it; a kid's screen is
  refused, and only the listed icons are taken;
- a car's remote start on a window board is always behind an adult's PIN on
  the server, whatever the board's actions say: no PIN set, nothing starts;
  the right PIN, the button is pressed; a kid's screen is never sent it and is
  refused it. Everything is the test double's house: no real car.
"""

from __future__ import annotations

import pytest

from tests.conftest import AdminClient, without_session
from tests.doubles.boards import window_pages
from tests.doubles.mock_ha import VALID_TOKEN, MockHA
from tests.integration.test_alarms_api import as_panel
from tests.integration.test_permissions_enforcement import (
    assign,
    ha,  # noqa: F401 - the fixture
    hello_of,
    wait_for_registry,
)

START = "button.rover_remote_start"
CAR = {"name": "Rover", "battery": "sensor.rover_battery_level", "remote_start": START}


def board() -> dict:
    tiles = [{"kind": "light", "entity": "light.kitchen_main"},
             {"kind": "appliance", "entity": "sensor.dryer_status", "label": "Dryer"}]
    return {"id": "kitchen", "name": "Kitchen", "profile_id": "pi-15in-1080p",
            "pages": window_pages(tiles, {"car": CAR})}


@pytest.fixture
def house(admin_client: AdminClient, ha: MockHA) -> tuple[AdminClient, str, str]:  # noqa: F811
    """The kitchen board on two screens: the kitchen's and the hall's."""
    admin_client.post("/api/setup/ha", json={"base_url": ha.http_url, "token": VALID_TOKEN})
    assert admin_client.put("/api/dashboards/kitchen", json=board()).status_code in (200, 201)
    published = admin_client.post("/api/dashboards/kitchen/publish", params={"force": True})
    assert published.status_code == 200, published.text
    tokens = []
    for panel_id in ("kitchen", "hall"):
        made = admin_client.post("/api/panels", json={
            "id": panel_id, "name": panel_id.title(), "dashboard_id": "kitchen"})
        assert made.status_code == 201, made.text
        tokens.append(made.json()["token"])
    wait_for_registry(admin_client)
    return admin_client, tokens[0], tokens[1]


def served(admin: AdminClient, token: str) -> dict:
    with without_session(admin) as anon, anon.websocket_connect(
            f"/ws/panel?dashboard_id=kitchen&token={token}") as ws:
        return hello_of(ws)


ICON = "/api/panels/{}/tile-icon"


# --- a tile's icon ------------------------------------------------------------------


def test_a_screen_changes_a_tile_s_icon_for_itself(house) -> None:
    admin, kitchen, hall = house
    with without_session(admin) as anon:
        put = anon.put(ICON.format("kitchen"), headers=as_panel(anon, kitchen),
                       json={"board": "kitchen", "key": "light", "icon": "fire"})
        assert put.status_code == 200, put.text
        assert put.json() == {"icons": {"light": "fire"}}
        # Another screen's, never.
        theirs = anon.put(ICON.format("hall"), headers=as_panel(anon, kitchen),
                          json={"board": "kitchen", "key": "light", "icon": "fan"})
        assert theirs.status_code == 403
        # Only the listed icons, and only a board there is.
        rocket = anon.put(ICON.format("kitchen"), headers=as_panel(anon, kitchen),
                          json={"board": "kitchen", "key": "light", "icon": "rocket"})
        assert rocket.status_code == 422
        assert anon.put(ICON.format("kitchen"), headers=as_panel(anon, kitchen),
                        json={"board": "nowhere", "key": "light", "icon": "fan"}).status_code == 404
    assert served(admin, kitchen)["dashboard"]["tile_icons"] == {"light": "fire"}
    # This screen only: the hall's board is as it was.
    assert "tile_icons" not in served(admin, hall)["dashboard"]


def test_on_every_screen_is_the_board_s_and_a_screen_s_own_wins(house) -> None:
    admin, kitchen, hall = house
    with without_session(admin) as anon:
        hall_own = anon.put(ICON.format("hall"), headers=as_panel(anon, hall),
                            json={"board": "kitchen", "key": "appliance:sensor.dryer_status",
                                  "icon": "autorenew"})
        assert hall_own.status_code == 200
        every = anon.put(ICON.format("kitchen"), headers=as_panel(anon, kitchen),
                         json={"board": "kitchen", "key": "light", "icon": "sleep",
                               "everywhere": True})
        assert every.status_code == 200, every.text
    assert served(admin, kitchen)["dashboard"]["tile_icons"] == {"light": "sleep"}
    assert served(admin, hall)["dashboard"]["tile_icons"] == {
        "light": "sleep", "appliance:sensor.dryer_status": "autorenew"}
    # The board itself, its draft and what it publishes, are not touched.
    assert "tile_icons" not in admin.get("/api/dashboards/kitchen").json()
    # The usual icon again, everywhere.
    with without_session(admin) as anon:
        back = anon.put(ICON.format("kitchen"), headers=as_panel(anon, kitchen),
                        json={"board": "kitchen", "key": "light", "icon": None, "everywhere": True})
        assert back.json() == {"icons": {}}
    assert "tile_icons" not in served(admin, kitchen)["dashboard"]


def test_a_kid_s_screen_may_not_change_an_icon(house) -> None:
    admin, kitchen, _ = house
    assign(admin, screens={"panel:kitchen": {"profile": "kid"}})
    with without_session(admin) as anon:
        refused = anon.put(ICON.format("kitchen"), headers=as_panel(anon, kitchen),
                           json={"board": "kitchen", "key": "light", "icon": "fire"})
    assert refused.status_code == 403
    assert served(admin, kitchen)["access"]["settings"] is False


# --- the car's remote start -----------------------------------------------------------


def press(admin: AdminClient, token: str, pin: str | None = None) -> dict:
    with without_session(admin) as anon, anon.websocket_connect(
            f"/ws/panel?dashboard_id=kitchen&token={token}") as ws:
        hello_of(ws)
        frame = {"type": "call_service", "id": 1, "domain": "button", "service": "press",
                 "target": {"entity_id": START}, "service_data": {}}
        if pin is not None:
            frame["pin"] = pin
        ws.send_json(frame)
        for _ in range(20):
            message = ws.receive_json()
            if message.get("type") == "result" and message.get("id") == 1:
                return message
    raise AssertionError("no result frame")


def test_remote_start_needs_an_adult_s_pin_whatever_the_board_says(
        house, ha, monkeypatch) -> None:  # noqa: F811
    admin, kitchen, _ = house
    # The adult screen is sent the car's start ...
    car = served(admin, kitchen)["dashboard"]["pages"][0]["widgets"][0]["config"]["car"]
    assert car["remote_start"] == START
    # ... and with no PIN in the house, nothing starts.
    assert press(admin, kitchen)["code"] == "pin_not_configured"
    from homeframe.chores import household

    monkeypatch.setattr(household, "wall_pin_set", lambda ctx: True)
    monkeypatch.setattr(household, "pin_owner",
                        lambda ctx: (lambda pin: "alex" if pin == "4826" else None))
    assert press(admin, kitchen)["code"] == "pin_required"
    assert press(admin, kitchen, "0000")["code"] == "pin_required"
    assert ha.service_calls == []
    assert press(admin, kitchen, "4826")["success"] is True
    assert [(c.domain, c.service) for c in ha.service_calls] == [("button", "press")]


def test_a_kid_s_screen_is_never_sent_the_car_s_start_and_is_refused_it(house, ha) -> None:  # noqa: F811
    admin, kitchen, _ = house
    assign(admin, screens={"panel:kitchen": {"profile": "kid"}})
    hello = served(admin, kitchen)
    car = hello["dashboard"]["pages"][0]["widgets"][0]["config"]["car"]
    assert "remote_start" not in car and car["battery"] == "sensor.rover_battery_level"
    refused = press(admin, kitchen, "4826")
    assert refused["code"] == "not_permitted", refused
    assert ha.service_calls == []
