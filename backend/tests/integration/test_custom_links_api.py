"""Custom links on a board (#339): saved, published and rolled back with it,
only http and https, handed to a screen only while the feature is on, left
off Kid and Guest screens unless ticked for them, kept when the room's tiles
are made again, and the two routes beside them (framing, Home Assistant's
sidebar pages)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from homeframe.api import custom_links
from tests.conftest import AdminClient, without_session
from tests.doubles.boards import window_board
from tests.doubles.mock_ha import VALID_TOKEN, MockHA, build_house_state, threaded_mock_ha

TILES = [{"kind": "light", "entity": "light.kitchen_main", "label": "Lights"}]
LINKS = [
    {"id": "darts", "label": "  Darts  ", "url": "http://homeassistant.local:8123/dartnest"},
    {
        "id": "upkeep",
        "label": "Upkeep",
        "url": "https://example.com/upkeep",
        "icon": "list",
        "kids": True,
    },
    {"id": "guests", "label": "For guests", "url": "https://example.com/welcome", "guests": True},
]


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


def _switch(admin: AdminClient, on: bool = True) -> None:
    done = admin.put("/api/features/custom_links", json={"enabled": on})
    assert done.status_code == 200, done.text


def _allow(admin: AdminClient, hosts: str) -> None:
    saved = admin.put("/api/setup/network", json={"allowed_embed_hosts": hosts})
    assert saved.status_code == 200, saved.text


@pytest.fixture(autouse=True)
def _fresh_answers() -> Iterator[None]:
    custom_links._kept.clear()
    yield
    custom_links._kept.clear()


def test_a_board_has_no_links_and_stores_none(admin_client: AdminClient, app) -> None:
    saved = _save(admin_client)
    # Stored and served as it was before there were links: no field at all.
    assert "links" not in saved
    assert "links" not in app.state.ctx.dashboards.get_draft("kitchen").to_record()


def test_links_are_saved_published_and_rolled_back(admin_client: AdminClient, app) -> None:
    _save(admin_client)
    first = _publish(admin_client)
    saved = _save(admin_client, links=LINKS)
    assert [link["id"] for link in saved["links"]] == ["darts", "upkeep", "guests"]
    # The name tidied; Kid and Guest screens off unless ticked.
    assert saved["links"][0]["label"] == "Darts"
    assert saved["links"][0]["kids"] is False and saved["links"][0]["guests"] is False
    _publish(admin_client)
    assert len(app.state.ctx.dashboards.get_published("kitchen").links) == 3
    rolled = admin_client.post(f"/api/dashboards/kitchen/rollback/{first}")
    assert rolled.status_code == 200, rolled.text
    assert app.state.ctx.dashboards.get_published("kitchen").links == []


@pytest.mark.parametrize(
    "link",
    [
        {"id": "a", "label": "A", "url": "javascript:alert(1)"},
        {"id": "a", "label": "A", "url": "JavaScript:alert(1)"},
        {"id": "a", "label": "A", "url": "data:text/html,<p>hi</p>"},
        {"id": "a", "label": "A", "url": "file:///etc/passwd"},
        {"id": "a", "label": "A", "url": "ftp://example.com/"},
        {"id": "a", "label": "A", "url": "//example.com/"},
        {"id": "a", "label": "A", "url": "http:///no-site"},
        {"id": "a", "label": "A", "url": "http://exa mple.com/"},
        {"id": "a", "label": "A", "url": "http://example.com:99999/"},
        {"id": "a", "label": "A", "url": "http://user:secret@example.com/"},
        {"id": "a", "label": "A", "url": "http://homeassistant.local:8123/?access_token=abc"},
        {"id": "a", "label": "A", "url": "http://example.com/#auth=abc"},
        {"id": "a", "label": "A", "url": "https://example.com/" + "a" * 2048},
        {"id": "a", "label": "", "url": "https://example.com/"},
        {"id": "a", "label": "   ", "url": "https://example.com/"},
        {"id": "a", "label": "A" * 33, "url": "https://example.com/"},
        {"id": "Not An Id", "label": "A", "url": "https://example.com/"},
        {"id": "a", "label": "A", "url": "https://example.com/", "icon": "rocket"},
    ],
)
def test_bad_links_are_refused(admin_client: AdminClient, link: dict) -> None:
    body = window_board("kitchen", tiles=TILES)
    body["links"] = [link]
    refused = admin_client.put("/api/dashboards/kitchen", json=body)
    assert refused.status_code == 422, refused.text


def test_two_links_with_one_id_and_too_many_links_are_refused(admin_client: AdminClient) -> None:
    body = window_board("kitchen", tiles=TILES)
    body["links"] = [LINKS[0], {**LINKS[1], "id": "darts"}]
    assert admin_client.put("/api/dashboards/kitchen", json=body).status_code == 422
    body["links"] = [
        {"id": f"l{n}", "label": f"L{n}", "url": "https://example.com/"} for n in range(13)
    ]
    assert admin_client.put("/api/dashboards/kitchen", json=body).status_code == 422


def test_duplicating_a_board_takes_its_links(admin_client: AdminClient) -> None:
    _save(admin_client, links=LINKS)
    copy = admin_client.post("/api/dashboards/kitchen/duplicate", json={})
    assert copy.status_code == 200, copy.text
    assert [link["id"] for link in copy.json()["links"]] == ["darts", "upkeep", "guests"]


@pytest.fixture
def house() -> Iterator[MockHA]:
    with threaded_mock_ha(state=build_house_state()) as runner:
        yield runner.mock


@pytest.fixture
def connected(admin_client: AdminClient, house: MockHA) -> AdminClient:
    r = admin_client.post("/api/setup/ha", json={"base_url": house.http_url, "token": VALID_TOKEN})
    assert r.status_code == 200, r.text
    return admin_client


def _hello(client, query: str) -> dict:
    with client.websocket_connect(f"/ws/panel?{query}") as ws:
        hello = ws.receive_json()
    assert hello["type"] == "hello"
    return hello


def test_a_screen_is_handed_the_links_only_while_the_feature_is_on(connected: AdminClient) -> None:
    _save(connected, links=LINKS)
    _publish(connected)
    # Off by default: an opt-in feature.
    assert _hello(connected.raw, "dashboard_id=kitchen")["dashboard"].get("links") == []
    _switch(connected)
    links = _hello(connected.raw, "dashboard_id=kitchen")["dashboard"]["links"]
    assert [link["id"] for link in links] == ["darts", "upkeep", "guests"]
    _switch(connected, False)
    assert _hello(connected.raw, "dashboard_id=kitchen")["dashboard"].get("links") == []


def _wall(admin: AdminClient) -> str:
    made = admin.post(
        "/api/panels", json={"id": "kitchen", "name": "Kitchen", "dashboard_id": "kitchen"}
    )
    assert made.status_code == 201, made.text
    return made.json()["token"]


def _assign(admin: AdminClient, **body) -> None:
    current = admin.get("/api/permissions").json()["config"]
    response = admin.put("/api/permissions", json={**current, **body})
    assert response.status_code == 200, response.text


@pytest.mark.parametrize(
    ("profile", "shown"), [("kid", ["upkeep"]), ("guest", ["guests"]), ("adult", None)]
)
def test_kid_and_guest_screens_show_only_the_links_ticked_for_them(
    connected: AdminClient, profile: str, shown: list[str] | None
) -> None:
    _save(connected, links=LINKS)
    _publish(connected)
    _switch(connected)
    token = _wall(connected)
    _assign(connected, screens={"panel:kitchen": {"profile": profile}})
    with without_session(connected) as anon:
        links = _hello(anon, f"dashboard_id=kitchen&token={token}")["dashboard"]["links"]
    assert [link["id"] for link in links] == (shown or ["darts", "upkeep", "guests"])


def test_framing_reads_the_pages_own_headers(admin_client: AdminClient, monkeypatch) -> None:
    _save(admin_client, links=LINKS)
    _publish(admin_client)
    asked: list[str] = []

    async def headers_of(url: str):
        asked.append(url)
        # Home Assistant's own default.
        return url, [], ["SAMEORIGIN"]

    monkeypatch.setattr(custom_links, "_headers_of", headers_of)
    query = {"board": "kitchen", "link": "darts"}
    # Off: no such route for a screen.
    assert admin_client.get("/api/links/framing", params=query).status_code == 404
    _switch(admin_client)
    other = admin_client.get(
        "/api/links/framing", params={**query, "origin": "http://homeframe.local:8080"}
    )
    assert other.status_code == 200, other.text
    assert other.json() == {"frames": False}
    same = admin_client.get(
        "/api/links/framing", params={**query, "origin": "http://homeassistant.local:8123"}
    )
    assert same.json() == {"frames": True}
    # Kept: the page is read once per screen origin.
    admin_client.get(
        "/api/links/framing", params={**query, "origin": "http://homeframe.local:8080"}
    )
    assert asked == ["http://homeassistant.local:8123/dartnest"] * 2
    # Only a board's own link is ever read: never an address the caller names.
    assert (
        admin_client.get(
            "/api/links/framing", params={"board": "kitchen", "link": "nope"}
        ).status_code
        == 404
    )
    assert (
        admin_client.get(
            "/api/links/framing", params={"board": "nope", "link": "darts"}
        ).status_code
        == 404
    )
    bad = admin_client.get("/api/links/framing", params={**query, "origin": "javascript:alert(1)"})
    assert bad.status_code == 422


def test_framing_reads_an_open_tiles_url_without_a_custom_link(
    admin_client: AdminClient, monkeypatch
) -> None:
    url = "https://weather.example/dashboard"
    body = window_board(
        "kitchen", tiles=[{"kind": "open", "label": "Weather", "url": url}]
    )
    assert admin_client.put("/api/dashboards/kitchen", json=body).status_code == 200
    _publish(admin_client)

    async def headers_of(asked: str):
        assert asked == url
        return asked, [], ["SAMEORIGIN"]

    monkeypatch.setattr(custom_links, "_headers_of", headers_of)
    # Off: the framing route is closed, as it is for a custom link.
    assert admin_client.get(
        "/api/links/framing", params={"board": "kitchen", "url": url}
    ).status_code == 404
    _switch(admin_client)
    _allow(admin_client, "weather.example")
    other = admin_client.get(
        "/api/links/framing",
        params={"board": "kitchen", "url": url, "origin": "http://homeframe.local:8080"},
    )
    assert other.status_code == 200, other.text
    assert other.json() == {"allowed": True, "frames": False}
    same = admin_client.get(
        "/api/links/framing",
        params={"board": "kitchen", "url": url, "origin": "https://weather.example"},
    )
    assert same.status_code == 200, same.text
    assert same.json() == {"allowed": True, "frames": True}
    # Only an address one of the board's own open tiles names is ever read.
    assert (
        admin_client.get(
            "/api/links/framing",
            params={"board": "kitchen", "url": "https://other.example/"},
        ).status_code
        == 404
    )
    assert (
        admin_client.get(
            "/api/links/framing", params={"board": "kitchen", "link": "darts", "url": url}
        ).status_code
        == 422
    )
    assert (
        admin_client.get("/api/links/framing", params={"board": "kitchen"}).json()["detail"]
        == "Give a link or a url"
    )


def test_framing_matches_open_tile_urls_in_canonical_form_and_checks_handheld_tiles(
    admin_client: AdminClient, monkeypatch
) -> None:
    body = window_board(
        "kitchen",
        tiles=[{"kind": "open", "label": "Weather", "url": "HTTPS://Weather.Example:443"}],
        config={
            "handheld": {
                "entity": "binary_sensor.example_tablet_plug",
                "tiles": [
                    {"kind": "open", "label": "Pollen", "url": "https://Pollen.Example:443"},
                ],
            }
        },
    )
    saved = admin_client.put("/api/dashboards/kitchen", json=body)
    assert saved.status_code == 200, saved.text
    config = saved.json()["pages"][0]["widgets"][0]["config"]
    assert config["tiles"][0]["url"] == "https://weather.example/"
    assert config["handheld"]["tiles"][0]["url"] == "https://pollen.example/"
    _publish(admin_client)
    _switch(admin_client)
    _allow(admin_client, "weather.example,pollen.example")
    asked: list[str] = []

    async def headers_of(url: str):
        asked.append(url)
        return url, [], ["SAMEORIGIN"]

    monkeypatch.setattr(custom_links, "_headers_of", headers_of)
    for url in ("https://weather.example/", "https://pollen.example/"):
        answer = admin_client.get(
            "/api/links/framing",
            params={"board": "kitchen", "url": url, "origin": "http://homeframe.local:8080"},
        )
        assert answer.status_code == 200, answer.text
        assert answer.json() == {"allowed": True, "frames": False}
    assert asked == ["https://weather.example/", "https://pollen.example/"]


@pytest.mark.parametrize(
    ("raw", "browser"),
    [
        ("https://example.com/café", "https://example.com/caf%C3%A9"),
        ("https://münchen.de/", "https://xn--mnchen-3ya.de/"),
        ("https://example.com/?q=å", "https://example.com/?q=%C3%A5"),
        ("https://example.com/a/%2e%2e/b", "https://example.com/b"),
        ("https://example.com/a\\b", "https://example.com/a/b"),
    ],
)
def test_framing_checks_open_tile_urls_in_the_browser_form_the_frame_opens(
    admin_client: AdminClient, monkeypatch, raw: str, browser: str
) -> None:
    body = window_board("kitchen", tiles=[{"kind": "open", "label": "Page", "url": raw}])
    saved = admin_client.put("/api/dashboards/kitchen", json=body)
    assert saved.status_code == 200, saved.text
    stored = saved.json()["pages"][0]["widgets"][0]["config"]["tiles"][0]["url"]
    assert stored == browser
    _publish(admin_client)
    _switch(admin_client)
    _allow(admin_client, browser.split("/")[2])
    asked: list[str] = []

    async def headers_of(url: str):
        asked.append(url)
        return url, [], ["SAMEORIGIN"]

    monkeypatch.setattr(custom_links, "_headers_of", headers_of)
    answer = admin_client.get(
        "/api/links/framing",
        params={"board": "kitchen", "url": browser, "origin": "http://homeframe.local:8080"},
    )
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"allowed": True, "frames": False}
    assert asked == [browser]


def test_switching_custom_links_reloads_screens(
    admin_client: AdminClient, app, monkeypatch
) -> None:
    reloads: list[bool] = []
    monkeypatch.setattr(
        app.state.ctx.directives, "reload_all", lambda **_: reloads.append(True) or 0
    )
    _switch(admin_client, True)
    _switch(admin_client, False)
    assert reloads == [True, True]


def test_open_tile_urls_are_not_served_while_custom_links_are_off(
    connected: AdminClient,
) -> None:
    body = window_board(
        "kitchen",
        tiles=[
            {
                "kind": "open",
                "label": "Weather",
                "url": "https://weather.example/",
                "path": "weather",
            }
        ],
        config={
            "handheld": {
                "entity": "binary_sensor.example_tablet_plug",
                "tiles": [
                    {"kind": "open", "label": "Pollen", "url": "https://pollen.example/"}
                ],
            }
        },
    )
    assert connected.put("/api/dashboards/kitchen", json=body).status_code == 200
    _publish(connected)
    off = _hello(connected.raw, "dashboard_id=kitchen")["dashboard"]
    config = off["pages"][0]["widgets"][0]["config"]
    assert "url" not in config["tiles"][0]
    assert config["tiles"][0]["path"] == "weather"
    assert "url" not in config["handheld"]["tiles"][0]
    _switch(connected)
    on = _hello(connected.raw, "dashboard_id=kitchen")["dashboard"]
    config = on["pages"][0]["widgets"][0]["config"]
    assert config["tiles"][0]["url"] == "https://weather.example/"
    assert config["handheld"]["tiles"][0]["url"] == "https://pollen.example/"


def test_framing_says_null_when_the_page_does_not_answer(
    admin_client: AdminClient, monkeypatch
) -> None:
    _save(admin_client, links=LINKS)
    _publish(admin_client)
    _switch(admin_client)

    async def headers_of(url: str):
        return None

    monkeypatch.setattr(custom_links, "_headers_of", headers_of)
    answer = admin_client.get(
        "/api/links/framing",
        params={"board": "kitchen", "link": "upkeep", "origin": "http://homeframe.local:8080"},
    )
    assert answer.json() == {"frames": None}


def test_a_kid_and_guest_screen_may_not_ask_about_an_open_tile_url(
    connected: AdminClient, monkeypatch
) -> None:
    url = "https://weather.example/dashboard"
    body = window_board("kitchen", tiles=[{"kind": "open", "label": "Weather", "url": url}])
    assert connected.put("/api/dashboards/kitchen", json=body).status_code == 200
    _publish(connected)
    _switch(connected)
    token = _wall(connected)

    async def headers_of(url: str):
        return url, [], []

    monkeypatch.setattr(custom_links, "_headers_of", headers_of)
    headers = {"X-Panel-Token": token}
    for profile in ("kid", "guest"):
        _assign(connected, screens={"panel:kitchen": {"profile": profile}})
        with without_session(connected) as anon:
            hidden = anon.get(
                "/api/links/framing",
                params={"board": "kitchen", "url": url},
                headers=headers,
            )
        assert hidden.status_code == 404, hidden.text
    _assign(connected, screens={"panel:kitchen": {"profile": "adult"}})
    with without_session(connected) as anon:
        allowed = anon.get(
            "/api/links/framing", params={"board": "kitchen", "url": url}, headers=headers
        )
    assert allowed.status_code == 200, allowed.text


@pytest.mark.parametrize(
    ("profile", "dropped"), [("kid", True), ("guest", True), ("adult", False)]
)
def test_kid_and_guest_screens_drop_open_tile_urls(
    connected: AdminClient, profile: str, dropped: bool
) -> None:
    body = window_board(
        "kitchen",
        tiles=[{"kind": "open", "label": "Weather", "url": "https://weather.example/"}],
        config={
            "handheld": {
                "entity": "binary_sensor.example_tablet_plug",
                "tiles": [
                    {"kind": "open", "label": "Pollen", "url": "https://pollen.example/"},
                ],
            }
        },
    )
    assert connected.put("/api/dashboards/kitchen", json=body).status_code == 200
    _publish(connected)
    _switch(connected)
    token = _wall(connected)
    _assign(connected, screens={"panel:kitchen": {"profile": profile}})
    with without_session(connected) as anon:
        dashboard = _hello(anon, f"dashboard_id=kitchen&token={token}")["dashboard"]
    config = dashboard["pages"][0]["widgets"][0]["config"]
    assert ("url" not in config["tiles"][0]) is dropped
    assert ("url" not in config["handheld"]["tiles"][0]) is dropped
    if not dropped:
        assert config["tiles"][0]["url"] == "https://weather.example/"
        assert config["handheld"]["tiles"][0]["url"] == "https://pollen.example/"


def test_a_kid_screen_may_not_ask_about_a_link_it_does_not_show(
    connected: AdminClient, monkeypatch
) -> None:
    _save(connected, links=LINKS)
    _publish(connected)
    _switch(connected)
    token = _wall(connected)
    _assign(connected, screens={"panel:kitchen": {"profile": "kid"}})

    async def headers_of(url: str):
        return url, [], []

    monkeypatch.setattr(custom_links, "_headers_of", headers_of)
    headers = {"X-Panel-Token": token}
    with without_session(connected) as anon:
        hidden = anon.get(
            "/api/links/framing", params={"board": "kitchen", "link": "darts"}, headers=headers
        )
        shown = anon.get(
            "/api/links/framing", params={"board": "kitchen", "link": "upkeep"}, headers=headers
        )
    assert hidden.status_code == 404, hidden.text
    assert shown.status_code == 200, shown.text


def test_home_assistants_sidebar_pages_are_offered(
    connected: AdminClient, app, monkeypatch
) -> None:
    ha = app.state.ctx.ha
    real = ha.send_command

    async def send(command: str, **payload):
        if command == "get_panels":
            return {
                "lovelace": {"component_name": "lovelace", "title": None},
                "config": {"component_name": "config", "title": "Settings"},
                "a0d7b954_dartnest": {"component_name": "custom", "title": "DartNest"},
                "dashboard-garden": {"component_name": "lovelace", "title": "Garden"},
                "untitled": {"component_name": "custom", "title": ""},
            }
        if command == "get_config":
            return {"internal_url": "http://homeassistant.local:8123/", "external_url": None}
        return await real(command, **payload)

    monkeypatch.setattr(ha, "send_command", send)
    listed = connected.get("/api/links/ha-panels")
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["base"] == "http://homeassistant.local:8123"
    assert body["panels"] == [
        {
            "title": "DartNest",
            "url": "http://homeassistant.local:8123/a0d7b954_dartnest",
            "path": "a0d7b954_dartnest",
        },
        {
            "title": "Garden",
            "url": "http://homeassistant.local:8123/dashboard-garden",
            "path": "dashboard-garden",
        },
    ]


def test_a_starter_with_links_stays_a_starter_and_keeps_them(connected: AdminClient, app) -> None:
    made = connected.post("/api/starter/rooms/kitchen", json={"choice": "starter"}).json()
    board_id = made["board_id"]
    body = connected.get(f"/api/dashboards/{board_id}").json()
    body["links"] = LINKS
    assert connected.put(f"/api/dashboards/{board_id}", json=body).status_code == 200
    _publish(connected, board_id)
    assert connected.get("/api/starter/rooms/kitchen").json()["state"] == "starter"
    edit = connected.put(
        "/api/window/rooms/kitchen",
        json={"tiles": [{"key": "lights"}], "scenes": [], "assign": True},
    )
    assert edit.status_code == 200, edit.text
    published = app.state.ctx.dashboards.get_published(board_id)
    assert [link.id for link in published.links] == ["darts", "upkeep", "guests"]


# --- a link on the board itself (#398): a tile or a page ---------------------


def test_a_link_shows_as_a_tile_or_a_page_and_a_menu_link_is_stored_as_before(
    admin_client: AdminClient, app
) -> None:
    links = [
        {**LINKS[0], "show": "tile", "refresh": 15},
        {**LINKS[1], "show": "page"},
        LINKS[2],
    ]
    saved = _save(admin_client, links=links)
    assert [(one.get("show"), one.get("refresh")) for one in saved["links"]][:2] == [
        ("tile", 15),
        ("page", None),
    ]
    record = app.state.ctx.dashboards.get_draft("kitchen").to_record()
    stored = {one["id"]: one for one in record["links"]}
    assert stored["darts"]["show"] == "tile" and stored["darts"]["refresh"] == 15
    assert stored["upkeep"]["show"] == "page" and "refresh" not in stored["upkeep"]
    # Only in the menu: no new field, as a link was stored before #398.
    assert "show" not in stored["guests"] and "refresh" not in stored["guests"]


@pytest.mark.parametrize(
    "extra",
    [
        {"show": "window"},
        {"refresh": 7},
        {"refresh": -5},
    ],
)
def test_a_link_shown_some_other_way_is_refused(admin_client: AdminClient, extra: dict) -> None:
    body = window_board("kitchen", tiles=TILES)
    body["links"] = [{**LINKS[0], **extra}]
    assert admin_client.put("/api/dashboards/kitchen", json=body).status_code == 422


def test_a_board_frames_at_most_three_links(admin_client: AdminClient) -> None:
    body = window_board("kitchen", tiles=TILES)
    body["links"] = [
        {"id": f"l{n}", "label": f"L{n}", "url": f"https://example.com/{n}", "show": "tile"}
        for n in range(4)
    ]
    assert admin_client.put("/api/dashboards/kitchen", json=body).status_code == 422
    body["links"][3]["show"] = "menu"
    assert admin_client.put("/api/dashboards/kitchen", json=body).status_code == 200


def test_the_editor_asks_whether_a_site_may_be_framed(
    admin_client: AdminClient, monkeypatch
) -> None:
    asked: list[str] = []

    async def headers_of(url: str):
        asked.append(url)
        if "radar" in url:
            return url, ["default-src 'self'; frame-ancestors 'none'"], []
        if "nobody" in url:
            return None
        return url, [], []

    monkeypatch.setattr(custom_links, "_headers_of", headers_of)
    body = {"url": "https://radar.example.com/loop", "origin": "http://homeframe.local:8080"}
    # Off: there is nothing to ask about.
    assert admin_client.post("/api/links/check", json=body).status_code == 404
    _switch(admin_client)
    refused = admin_client.post("/api/links/check", json=body)
    assert refused.status_code == 200, refused.text
    assert refused.json() == {"frames": False}
    shown = admin_client.post(
        "/api/links/check", json={**body, "url": "https://lunch.example.com/menu"}
    )
    assert shown.json() == {"frames": True}
    unsure = admin_client.post(
        "/api/links/check", json={**body, "url": "https://nobody.example.com/"}
    )
    assert unsure.json() == {"frames": None}
    # Only an address a link may hold is ever read.
    for url in (
        "javascript:alert(1)",
        "file:///etc/passwd",
        "https://user:pw@example.com/",
        "https://example.com/?access_token=x",
    ):
        assert admin_client.post("/api/links/check", json={**body, "url": url}).status_code == 422
    bad_origin = admin_client.post("/api/links/check", json={**body, "origin": "data:x"})
    assert bad_origin.status_code == 422
    assert asked == [
        "https://radar.example.com/loop",
        "https://lunch.example.com/menu",
        "https://nobody.example.com/",
    ]
    # Admins only: a screen or a visitor may not make the server read an address.
    with without_session(admin_client) as anon:
        assert anon.post("/api/links/check", json=body).status_code in (401, 403)


def test_a_tile_page_is_gated_by_the_embed_hosts_list(
    admin_client: AdminClient, monkeypatch
) -> None:
    url = "https://weather.example/page"
    body = window_board("kitchen", tiles=[{"kind": "open", "label": "Weather", "url": url}])
    assert admin_client.put("/api/dashboards/kitchen", json=body).status_code == 200
    _publish(admin_client)
    _switch(admin_client)
    asked: list[str] = []

    async def headers_of(asked_url: str):
        asked.append(asked_url)
        return asked_url, [], ["SAMEORIGIN"]

    monkeypatch.setattr(custom_links, "_headers_of", headers_of)
    params = {"board": "kitchen", "url": url, "origin": "http://homeframe.local:8080"}
    # An empty list refuses every outside page from a tile and reads nothing.
    refused = admin_client.get("/api/links/framing", params=params)
    assert refused.status_code == 200, refused.text
    assert refused.json() == {"allowed": False}
    assert asked == []
    # Adding the host applies on the next tap; the page still refuses framing.
    _allow(admin_client, "WEATHER.EXAMPLE")
    allowed = admin_client.get("/api/links/framing", params=params)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json() == {"allowed": True, "frames": False}
    assert asked == [url]
    # Removing it blocks the next tap again, without a screen reload.
    _allow(admin_client, "")
    assert admin_client.get("/api/links/framing", params=params).json() == {"allowed": False}


def test_a_tile_page_host_checks_the_port_and_case(
    admin_client: AdminClient, monkeypatch
) -> None:
    url = "https://weather.example:8443/page"
    body = window_board("kitchen", tiles=[{"kind": "open", "label": "Weather", "url": url}])
    assert admin_client.put("/api/dashboards/kitchen", json=body).status_code == 200
    _publish(admin_client)
    _switch(admin_client)

    async def headers_of(asked_url: str):
        return asked_url, [], []

    monkeypatch.setattr(custom_links, "_headers_of", headers_of)
    params = {"board": "kitchen", "url": url, "origin": "http://homeframe.local:8080"}
    _allow(admin_client, "weather.example")
    assert admin_client.get("/api/links/framing", params=params).json() == {"allowed": False}
    _allow(admin_client, "Weather.Example:8443")
    answer = admin_client.get("/api/links/framing", params=params)
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"allowed": True, "frames": True}


def test_an_allowed_tile_page_that_does_not_answer_has_no_frames(
    admin_client: AdminClient, monkeypatch
) -> None:
    url = "https://weather.example/page"
    body = window_board("kitchen", tiles=[{"kind": "open", "label": "Weather", "url": url}])
    assert admin_client.put("/api/dashboards/kitchen", json=body).status_code == 200
    _publish(admin_client)
    _switch(admin_client)
    _allow(admin_client, "weather.example")

    async def headers_of(asked_url: str):
        return None

    monkeypatch.setattr(custom_links, "_headers_of", headers_of)
    answer = admin_client.get(
        "/api/links/framing",
        params={"board": "kitchen", "url": url, "origin": "http://homeframe.local:8080"},
    )
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"allowed": True, "frames": None}


def test_a_board_link_opened_from_a_tile_is_gated_and_a_menu_link_is_not(
    admin_client: AdminClient, monkeypatch
) -> None:
    body = window_board(
        "kitchen",
        tiles=[{"kind": "open", "label": "Weather", "path": "link:weather"}],
        links=[{"id": "weather", "label": "Weather", "url": "https://weather.example/"}],
    )
    assert admin_client.put("/api/dashboards/kitchen", json=body).status_code == 200
    _publish(admin_client)
    _switch(admin_client)
    asked: list[str] = []

    async def headers_of(asked_url: str):
        asked.append(asked_url)
        return asked_url, [], []

    monkeypatch.setattr(custom_links, "_headers_of", headers_of)
    # A menu custom link keeps its accepted behavior: no address list check.
    menu = admin_client.get(
        "/api/links/framing", params={"board": "kitchen", "link": "weather"}
    )
    assert menu.status_code == 200, menu.text
    assert menu.json() == {"frames": True}
    assert asked == ["https://weather.example/"]
    # The same board link opened from an open tile is gated by the list.
    tile = admin_client.get(
        "/api/links/framing", params={"board": "kitchen", "link": "weather", "tile": 1}
    )
    assert tile.json() == {"allowed": False}
    _allow(admin_client, "weather.example")
    tile_allowed = admin_client.get(
        "/api/links/framing", params={"board": "kitchen", "link": "weather", "tile": 1}
    )
    assert tile_allowed.status_code == 200, tile_allowed.text
    assert tile_allowed.json() == {"allowed": True, "frames": True}
