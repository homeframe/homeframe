"""A Guest's or a Kid's account opens its own boards and the guest board, and
a Guest is never shown a lock, the alarm, a garage door or a gate
(permissions/boards.py). No real lock is touched: the house is the mock Home
Assistant."""

from __future__ import annotations

import json

import pytest
from starlette.websockets import WebSocketDisconnect

from homeframe.auth.csrf import CSRF_HEADER_NAME
from homeframe.models.access import ViewerAccess
from tests.conftest import without_session
from tests.integration import test_permissions_enforcement as enforcement
from tests.integration.test_permissions_enforcement import assign, board, ctx_of, hello_of

ha = enforcement.ha
house = enforcement.house

DOORS = ("lock.front_door", "alarm_control_panel.home", "cover.garage_door")
PASSWORD = "a-long-enough-password"


@pytest.fixture
def office(house):
    """A second board, nobody's: the one a guest must not reach by its address."""
    admin, _ = house
    other = {**board(), "id": "office", "name": "Office"}
    assert admin.put("/api/dashboards/office", json=other).status_code in (200, 201)
    assert admin.post("/api/dashboards/office/publish",
                      params={"force": True}).status_code == 200
    return admin


def sign_in(raw) -> None:
    assert raw.post("/api/auth/login", json={"username": "sam", "password": PASSWORD}
                    ).status_code == 200


@pytest.mark.adversarial
@pytest.mark.parametrize("profile", ["guest", "kid"])
def test_another_board_by_its_address_is_a_plain_refusal(office, profile) -> None:
    admin = office
    assign(admin, people={"person_sam": {"profile": profile}})
    with without_session(admin) as raw:
        sign_in(raw)
        page = raw.get("/dashboards/office", headers={"accept": "text/html"})
        assert page.status_code == 403
        assert page.headers["content-type"].startswith("text/html")
        assert "This board isn't yours to open" in page.text
        assert "Office" not in page.text and "lock." not in page.text
        # Their own board is theirs.
        assert raw.get("/dashboards/kitchen", headers={"accept": "text/html"}
                       ).status_code != 403
        with pytest.raises(WebSocketDisconnect), raw.websocket_connect(
                "/ws/panel?dashboard_id=office") as ws:
            ws.receive_json()


@pytest.mark.adversarial
def test_the_guest_board_and_an_admins_session_still_open(office) -> None:
    admin = office
    assign(admin, people={"person_sam": {"profile": "guest"}})
    assert admin.raw.get("/dashboards/office", headers={"accept": "text/html"}
                         ).status_code != 403
    ctx_of(admin).access.save(ViewerAccess(guest_dashboard_id="office"))
    with without_session(admin) as raw:
        sign_in(raw)
        assert raw.get("/dashboards/office", headers={"accept": "text/html"}
                       ).status_code != 403


@pytest.mark.adversarial
def test_a_guest_is_sent_no_door_lock_alarm_or_garage(house, ha) -> None:
    admin, _ = house
    assign(admin, people={"person_sam": {"profile": "guest"}})
    with without_session(admin) as raw:
        sign_in(raw)
        with raw.websocket_connect("/ws/panel?dashboard_id=kitchen") as ws:
            hello = ws.receive_json()
            states = ws.receive_json()
        for entity in DOORS:
            assert entity not in json.dumps(hello["dashboard"]), entity
            assert entity not in (states.get("states") or {}), entity
        assert hello["dashboard"]["id"] == "kitchen"
        # Nor from the read routes.
        for entity in DOORS:
            assert raw.get("/api/ha/state", params={"entity_id": entity}).status_code in (403, 404)
        assert raw.get("/api/ha/state", params={"entity_id": "light.kitchen_main"}
                       ).status_code == 200


def test_an_adult_still_sees_the_doors(house, ha) -> None:
    admin, _ = house
    with without_session(admin) as raw:
        sign_in(raw)
        with raw.websocket_connect("/ws/panel?dashboard_id=kitchen") as ws:
            hello = hello_of(ws)
        assert "lock.front_door" in json.dumps(hello["dashboard"])
        assert raw.get("/api/ha/state", params={"entity_id": "lock.front_door"}
                       ).status_code == 200


@pytest.mark.adversarial
def test_a_guest_screen_is_sent_no_door_either(house, ha) -> None:
    admin, token = house
    assign(admin, screens={"panel:kitchen": {"profile": "guest"}})
    with without_session(admin) as anon, anon.websocket_connect(
            f"/ws/panel?dashboard_id=kitchen&token={token}") as ws:
        hello = ws.receive_json()
        states = ws.receive_json()
    for entity in DOORS:
        assert entity not in json.dumps(hello["dashboard"]), entity
        assert entity not in (states.get("states") or {}), entity


@pytest.mark.adversarial
@pytest.mark.parametrize("profile", ["guest", "kid"])
def test_their_app_layout_opens_nothing_of_another_board(office, profile) -> None:
    """The app's layout (api/app_layout.py) grants nothing: a Guest's or a Kid's
    account gets a kid's tabs, no doors or cameras, and keeps no favorite from a
    board that is not theirs (or a door, for a Guest)."""
    admin = office
    assign(admin, people={"person_sam": {"profile": profile}})
    with without_session(admin) as raw:
        login = raw.post("/api/auth/login", json={"username": "sam", "password": PASSWORD})
        assert login.status_code == 200
        csrf = {CSRF_HEADER_NAME: login.json()["csrf_token"]}
        got = raw.get("/api/app/layout").json()
        assert got["person"]["kid"] is True
        assert not {"security", "cameras"} & set(got["sections"])
        assert not {"security", "cameras"} & set(got["tab_kinds"])
        layout = {**got["layout"], "favorites": ["light.nowhere_on_any_board", *DOORS]}
        layout["tabs"] = [*layout["tabs"][:2],
                          {"id": "cams", "kind": "cameras", "sections": ["cameras"]}]
        kept = raw.put("/api/app/layout", json={"layout": layout}, headers=csrf)
        assert kept.status_code == 200
        body = kept.json()
        kept_favorites = set(body["layout"]["favorites"])
        assert "light.nowhere_on_any_board" not in kept_favorites
        assert not {"lock.front_door", "alarm_control_panel.home"} & kept_favorites
        if profile == "guest":
            assert kept_favorites == set()
        assert all(tab["kind"] != "cameras" for tab in body["layout"]["tabs"])
        # Nothing of a board is in the answer: no board id, no entity of the office's.
        assert "office" not in json.dumps(body).lower()
        # Someone else's app layouts are the admin's to see, never theirs.
        assert raw.get("/api/app/layouts").status_code in (401, 403)
        assert raw.delete("/api/app/layouts/person_alex", headers=csrf).status_code in (401, 403)
