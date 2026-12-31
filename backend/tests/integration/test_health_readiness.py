"""/healthz is liveness, /readyz is readiness (docs/MONITORING.md).

An outside review (2026-12-30) found /healthz saying "ok" with Home Assistant
down and listing no screens while a browser screen was working. /healthz stays
200 for Docker; it and /readyz now say what is wrong, and /readyz answers 503.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from tests.conftest import AdminClient, without_session
from tests.doubles.boards import lights, window_board
from tests.doubles.mock_ha import VALID_TOKEN, MockHA, threaded_mock_ha


@pytest.fixture
def ha() -> MockHA:
    with threaded_mock_ha() as runner:
        yield runner.mock


@pytest.fixture
def house(admin_client: AdminClient, ha: MockHA) -> AdminClient:
    assert admin_client.post(
        "/api/setup/ha", json={"base_url": ha.http_url, "token": VALID_TOKEN}).status_code == 200
    kitchen = window_board("kitchen", name="Kitchen", tiles=lights("light.kitchen_main"))
    admin_client.put("/api/dashboards/kitchen", json=kitchen)
    admin_client.post("/api/dashboards/kitchen/publish")
    return admin_client


def browser_screen(admin: AdminClient) -> None:
    """A screen paired in a browser: no agent, only its page's hello."""
    created = admin.post("/api/panels", json={
        "id": "hall-browser", "name": "Hall browser", "dashboard_id": "kitchen"})
    assert created.status_code == 201, created.text
    with without_session(admin) as page:
        assert page.post("/api/panels/hall-browser/heartbeat", json={"screen_state": "on"},
                         headers={"X-Panel-Token": created.json()["token"]}).status_code == 200


def ha_down(admin: AdminClient, monkeypatch) -> None:
    ha_client = admin.raw.app.state.ctx.ha
    monkeypatch.setattr(type(ha_client), "is_connected", property(lambda _self: False))


def test_ready_house_is_200_on_both(house: AdminClient) -> None:
    health = house.raw.get("/healthz")
    ready = house.raw.get("/readyz")
    assert health.status_code == 200 and ready.status_code == 200, ready.text
    assert health.json()["ready"] is True and health.json()["problems"] == []
    assert ready.json()["status"] == "ready" and ready.json()["problems"] == []


def test_ha_down_keeps_liveness_and_fails_readiness(house: AdminClient, monkeypatch) -> None:
    ha_down(house, monkeypatch)
    health = house.raw.get("/healthz")
    # Docker's check (curl -f /healthz) still passes: a restart would not bring HA back.
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["ready"] is False
    assert health.json()["problems"] == ["ha_disconnected"]
    ready = house.raw.get("/readyz")
    assert ready.status_code == 503
    assert ready.json()["status"] == "not_ready"
    assert ready.json()["problems"] == ["ha_disconnected"]
    assert ready.json()["ha"] == {"configured": True, "connected": False, "standalone": False}


def test_before_setup_is_not_ready(app) -> None:
    with TestClient(app) as client:
        ready = client.get("/readyz")
        assert ready.status_code == 503
        assert ready.json()["problems"] == ["setup_incomplete", "ha_not_configured"]
        assert client.get("/healthz").status_code == 200


def test_a_working_browser_screen_is_listed_on_both(house: AdminClient) -> None:
    browser_screen(house)
    health = house.raw.get("/healthz").json()
    assert "hall-browser" in health["panels"] and health["panels"]["hall-browser"] < 60
    screens = house.raw.get("/readyz").json()["screens"]
    [item] = [s for s in screens["items"] if s["id"] == "hall-browser"]
    assert (item["source"], item["kind"], item["state"]) == ("panel", "browser", "working")
    assert screens["counts"]["total"] >= 1 and screens["counts"]["working"] >= 1
    # And the API says so (#395): it said `online: false` for that screen.
    panel = house.get("/api/panels/hall-browser").json()
    assert panel["online"] is True


def test_readiness_says_no_names_or_secrets(house: AdminClient, ha: MockHA) -> None:
    browser_screen(house)
    body = house.raw.get("/readyz").text
    assert "Hall browser" not in body
    assert VALID_TOKEN not in body
    assert ha.http_url not in body
    item = json.loads(body)["screens"]["items"][0]
    assert set(item) == {"id", "source", "kind", "state", "seen"}
