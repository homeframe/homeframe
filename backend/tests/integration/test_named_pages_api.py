"""Named pages of a board's tiles (#305): saved, published, rolled back, served
to a screen, kept when the room's tiles are made again, and off by default."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.conftest import AdminClient
from tests.doubles.boards import window_board
from tests.doubles.mock_ha import VALID_TOKEN, MockHA, build_house_state, threaded_mock_ha

TILES = [
    {"kind": "light", "entity": "light.kitchen_main", "label": "Lights"},
    {"kind": "camera", "camera": "front_door", "label": "Front door"},
    {"kind": "camera", "camera": "driveway", "label": "Driveway"},
]
NAMED = {
    "nav": "rail",
    "pages": [
        {"id": "home", "name": "Home", "icon": "home", "tiles": []},
        {
            "id": "cameras",
            "name": "  Cameras  ",
            "icon": "camera",
            "tiles": ["camera:front_door", "camera:driveway", "camera:front_door"],
        },
    ],
}


def _save(admin: AdminClient, board_id: str = "kitchen", **extra) -> dict:
    current = admin.get(f"/api/dashboards/{board_id}")
    body = current.json() if current.status_code == 200 else window_board(board_id, tiles=TILES)
    body.update(extra)
    saved = admin.put(f"/api/dashboards/{board_id}", json=body)
    assert saved.status_code == 200, saved.text
    return saved.json()


def _publish(admin: AdminClient, board_id: str = "kitchen") -> int:
    published = admin.post(f"/api/dashboards/{board_id}/publish", params={"force": True})
    assert published.status_code == 200, published.text
    return published.json()["version"]


def test_a_board_has_no_named_pages_and_stores_none(admin_client: AdminClient, app) -> None:
    saved = _save(admin_client)
    assert saved.get("named_pages") is None
    # Stored as it was before there were named pages: no field at all.
    assert "named_pages" not in app.state.ctx.dashboards.get_draft("kitchen").to_record()


def test_named_pages_are_saved_published_and_rolled_back(admin_client: AdminClient, app) -> None:
    _save(admin_client)
    first = _publish(admin_client)
    saved = _save(admin_client, named_pages=NAMED)
    cameras = saved["named_pages"]["pages"][1]
    # The name tidied, a key named twice kept once.
    assert cameras["name"] == "Cameras"
    assert cameras["tiles"] == ["camera:front_door", "camera:driveway"]
    assert saved["named_pages"]["nav"] == "rail"
    _publish(admin_client)
    published = app.state.ctx.dashboards.get_published("kitchen")
    assert published.named_pages is not None and len(published.named_pages.pages) == 2
    rolled = admin_client.post(f"/api/dashboards/kitchen/rollback/{first}")
    assert rolled.status_code == 200, rolled.text
    assert app.state.ctx.dashboards.get_published("kitchen").named_pages is None


@pytest.mark.parametrize(
    "named",
    [
        {"nav": "drawer", "pages": []},
        {"pages": [{"id": "home", "name": "", "tiles": []}]},
        {"pages": [{"id": "home", "name": "   ", "tiles": []}]},
        {"pages": [{"id": "Home Page", "name": "Home", "tiles": []}]},
        {"pages": [{"id": "home", "name": "Home", "icon": "rocket", "tiles": []}]},
        {"pages": [{"id": "home", "name": "A" * 25, "tiles": []}]},
        {"pages": [{"id": "a", "name": "A"}, {"id": "a", "name": "B"}]},
        {"pages": [{"id": f"p{n}", "name": f"P{n}"} for n in range(7)]},
        {"pages": [{"id": "home", "name": "Home", "tiles": ["bad\nkey"]}]},
    ],
)
def test_bad_named_pages_are_refused(admin_client: AdminClient, named: dict) -> None:
    body = window_board("kitchen", tiles=TILES)
    body["named_pages"] = named
    refused = admin_client.put("/api/dashboards/kitchen", json=body)
    assert refused.status_code == 422, refused.text


def test_duplicating_a_board_takes_its_named_pages(admin_client: AdminClient) -> None:
    _save(admin_client, named_pages=NAMED)
    copy = admin_client.post("/api/dashboards/kitchen/duplicate", json={})
    assert copy.status_code == 200, copy.text
    assert copy.json()["named_pages"]["pages"][1]["id"] == "cameras"


@pytest.fixture
def house() -> Iterator[MockHA]:
    with threaded_mock_ha(state=build_house_state()) as runner:
        yield runner.mock


@pytest.fixture
def connected(admin_client: AdminClient, house: MockHA) -> AdminClient:
    r = admin_client.post("/api/setup/ha", json={"base_url": house.http_url, "token": VALID_TOKEN})
    assert r.status_code == 200, r.text
    return admin_client


def _named_published(admin: AdminClient, board_id: str) -> None:
    body = admin.get(f"/api/dashboards/{board_id}").json()
    body["named_pages"] = NAMED
    saved = admin.put(f"/api/dashboards/{board_id}", json=body)
    assert saved.status_code == 200, saved.text
    _publish(admin, board_id)


def test_a_screen_is_handed_the_named_pages(connected: AdminClient) -> None:
    made = connected.post("/api/starter/rooms/kitchen", json={"choice": "starter"}).json()
    board_id = made["board_id"]
    _named_published(connected, board_id)
    with connected.raw.websocket_connect(f"/ws/panel?dashboard_id={board_id}") as ws:
        hello = ws.receive_json()
    assert hello["type"] == "hello"
    named = hello["dashboard"]["named_pages"]
    assert named["nav"] == "rail" and [p["id"] for p in named["pages"]] == ["home", "cameras"]


def test_a_starter_with_named_pages_stays_a_starter_and_keeps_them(
    connected: AdminClient, app
) -> None:
    made = connected.post("/api/starter/rooms/kitchen", json={"choice": "starter"}).json()
    board_id = made["board_id"]
    _named_published(connected, board_id)
    preview = connected.get("/api/starter/rooms/kitchen").json()
    assert preview["state"] == "starter"
    again = connected.post("/api/starter/rooms/kitchen", json={"choice": "blank"})
    assert again.status_code == 200, again.text
    for board in (
        app.state.ctx.dashboards.get_draft(board_id),
        app.state.ctx.dashboards.get_published(board_id),
    ):
        assert board.named_pages is not None and board.named_pages.pages[1].id == "cameras"


def test_republishing_the_rooms_tiles_keeps_the_named_pages(connected: AdminClient, app) -> None:
    made = connected.post("/api/starter/rooms/kitchen", json={"choice": "starter"}).json()
    board_id = made["board_id"]
    _named_published(connected, board_id)
    edit = connected.put(
        "/api/window/rooms/kitchen",
        json={"tiles": [{"key": "lights"}], "scenes": [], "assign": True},
    )
    assert edit.status_code == 200, edit.text
    published = app.state.ctx.dashboards.get_published(board_id)
    assert published.named_pages is not None and published.named_pages.nav == "rail"
