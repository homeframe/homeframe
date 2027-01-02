"""A person's favorites outside the iPhone app (#400, panels/favorites.py):
widgets, controls, Siri.

Pinned down here: the phone is told only of favorites it may use with no
question asked, and a press is judged again by the server, whatever the phone
says: never a door, never what the board guards with a PIN, never what the
board does not hold, never what the person's profile refuses.
"""

from __future__ import annotations

import time
from typing import Any

import pytest

from tests.conftest import AdminClient, without_session
from tests.doubles.boards import seed_legacy
from tests.doubles.mock_ha import VALID_TOKEN, MockHA, threaded_mock_ha
from tests.integration.test_personal_app import _pair, _sam


@pytest.fixture
def ha() -> MockHA:
    with threaded_mock_ha() as runner:
        for entity_id, state, name, extra in (
            ("light.kitchen", "off", "Kitchen", {}),
            ("light.porch", "off", "Porch", {}),
            ("switch.heater", "off", "Heater", {}),
            ("cover.blind", "closed", "Blind", {"device_class": "blind"}),
            ("cover.side", "closed", "Side", {"device_class": "gate"}),
            ("switch.garage_opener", "off", "Opener", {}),
            ("scene.movie", "unknown", "Movie", {"entity_id": ["light.kitchen"]}),
            ("scene.leave", "unknown", "Leave", {"entity_id": ["lock.front"]}),
            ("climate.hall", "heat", "Hall", {}),
        ):
            runner.mock.state.states[entity_id] = {
                "entity_id": entity_id, "state": state,
                "attributes": {"friendly_name": name, **extra},
            }
        yield runner.mock


#: On the board: everything but the porch light; the heater asks for the PIN.
ON_BOARD = ["light.kitchen", "switch.heater", "cover.blind", "cover.side",
            "switch.garage_opener", "scene.movie", "scene.leave", "climate.hall"]


@pytest.fixture
def phone(admin_client: AdminClient, app, ha: MockHA) -> dict[str, str]:
    admin_client.post("/api/setup/ha", json={"base_url": ha.http_url, "token": VALID_TOKEN})
    for _ in range(100):
        if admin_client.get("/api/ha/status").json().get("registry_synced"):
            break
        time.sleep(0.05)
    _sam(admin_client)
    widgets = [
        {"id": f"w{i}", "type": "button", "config": {"entity_id": entity_id},
         "x": 0, "y": i, "w": 2, "h": 1,
         "actions": {"tap": {"action": "toggle", "entity_id": entity_id,
                             "require_pin": entity_id == "switch.heater"}}}
        for i, entity_id in enumerate(ON_BOARD)
    ]
    seed_legacy(app.state.ctx, {
        "id": "sams-phone", "name": "Sam's", "profile_id": "pi-15in-1080p",
        "pages": [{"id": "home", "name": "Home", "widgets": widgets}]})
    token = _pair(admin_client, "personal", {
        "id": "sams-iphone", "name": "Sam's iPhone", "use": "personal", "user_id": "sam",
    })["delivered"]["token"]
    return {"X-Panel-Token": token}


def _pin(raw: Any, headers: dict[str, str], favorites: list[str]) -> None:
    layout = raw.get("/api/app/layout", headers=headers).json()["layout"]
    # The server's double submit, as a page of the app sends it.
    csrf = {"X-CSRF-Token": "t" * 32, "Cookie": "hadash_csrf=" + "t" * 32}
    kept = raw.put("/api/app/layout", headers={**headers, **csrf},
                   json={"layout": {**layout, "favorites": favorites}})
    assert kept.status_code == 200, kept.text


def _listed(raw: Any, headers: dict[str, str]) -> list[dict[str, Any]]:
    answer = raw.get("/api/agent/personal?widgets=favorites", headers=headers)
    assert answer.status_code == 200, answer.text
    return answer.json()["favorites"]


def _press(raw: Any, headers: dict[str, str], entity_id: str, action: str = "toggle") -> Any:
    return raw.post("/api/agent/personal/favorite", headers=headers,
                    json={"entity_id": entity_id, "action": action})


def _calls(ha: MockHA) -> list[tuple[str, str]]:
    return [(c.domain, c.service) for c in ha.service_calls]


def test_only_favorites_that_ask_nothing_leave_the_app(
    admin_client: AdminClient, phone: dict[str, str], ha: MockHA
) -> None:
    with without_session(admin_client) as raw:
        assert _listed(raw, phone) == []
        _pin(raw, phone, ["scene.movie", "light.kitchen", *ON_BOARD, "light.porch"])
        listed = _listed(raw, phone)
        # In their order: no gate, no garage, no PIN, no scene with a lock,
        # no light the board does not hold, no thermostat to press.
        assert [f["id"] for f in listed] == ["scene.movie", "light.kitchen", "cover.blind"]
        assert listed[1] == {"id": "light.kitchen", "name": "Kitchen", "domain": "light",
                             "kind": "toggle", "on": False, "available": True}
        assert listed[0]["kind"] == "run"
        # Not asked for, not sent.
        assert "favorites" not in raw.get("/api/agent/personal", headers=phone).json()


def test_a_press_is_judged_again_by_the_server(
    admin_client: AdminClient, phone: dict[str, str], ha: MockHA
) -> None:
    with without_session(admin_client) as raw:
        _pin(raw, phone, [*ON_BOARD, "light.porch"])
        ha.service_calls.clear()
        for entity_id in ("cover.side", "switch.garage_opener", "switch.heater", "scene.leave",
                          "light.porch", "climate.hall", "lock.front", "light.nobody"):
            refused = _press(raw, phone, entity_id)
            assert refused.status_code == 422, entity_id
            assert refused.json()["detail"], entity_id
        assert _calls(ha) == []
        done = _press(raw, phone, "light.kitchen")
        assert done.status_code == 200, done.text
        assert done.json()["favorite"]["on"] is True
        assert _press(raw, phone, "light.kitchen", "off").json()["favorite"]["on"] is False
        assert _press(raw, phone, "cover.blind", "on").status_code == 200
        assert _press(raw, phone, "scene.movie", "run").status_code == 200
        assert _calls(ha) == [("light", "turn_on"), ("light", "turn_off"),
                              ("cover", "open_cover"), ("scene", "turn_on")]
        # Unpinned in the app: a widget still on the phone cannot press it.
        _pin(raw, phone, ["scene.movie"])
        assert _press(raw, phone, "light.kitchen").status_code == 422
        assert _press(raw, {}, "scene.movie").status_code == 401


def test_a_profile_that_refuses_it_takes_it_off_the_phone(
    admin_client: AdminClient, app, phone: dict[str, str], ha: MockHA, monkeypatch
) -> None:
    from homeframe.ha.service import NotPermitted

    services = app.state.ctx.services
    with without_session(admin_client) as raw:
        _pin(raw, phone, ["light.kitchen", "scene.movie"])
        was = services.check

        def check(caller, domain, service, data, target):
            if domain == "light":
                assert caller == "panel:sams-iphone"
                raise NotPermitted("Ask an adult.", "ask_adult")
            return was(caller, domain, service, data, target)

        monkeypatch.setattr(services, "check", check)
        assert [f["id"] for f in _listed(raw, phone)] == ["scene.movie"]


def test_home_assistant_away_keeps_what_the_phone_had(
    admin_client: AdminClient, app, phone: dict[str, str], monkeypatch
) -> None:
    with without_session(admin_client) as raw:
        _pin(raw, phone, ["light.kitchen"])

        async def gone(*_a, **_k):
            raise RuntimeError("away")

        monkeypatch.setattr(app.state.ctx.ha, "send_command", gone)
        assert "favorites" not in raw.get(
            "/api/agent/personal?widgets=favorites", headers=phone).json()
        assert _press(raw, phone, "light.kitchen").status_code == 503


def test_a_rooms_screen_has_none(admin_client: AdminClient, phone: dict[str, str]) -> None:
    admin_client.patch("/api/panels/sams-iphone", json={"use": "room"})
    with without_session(admin_client) as raw:
        assert "favorites" not in raw.get(
            "/api/agent/personal?widgets=favorites", headers=phone).json()
        assert _press(raw, phone, "light.kitchen").status_code == 409
