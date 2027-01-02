"""The heating schedule's routes (#398), against a mock Home Assistant: off
until a person turns it on, a schedule set up in the admin and changed on a
wall, the thermostat set through Home Assistant at once for the change in
force, the PIN lock, a thermostat the wall does not show, and a Kid screen."""

from __future__ import annotations

import time
from collections.abc import Callable

import pytest

from tests.conftest import AdminClient, without_session
from tests.doubles.boards import window_board
from tests.doubles.mock_ha import VALID_TOKEN, MockHA, threaded_mock_ha

HALL = "climate.hallway"
PIN = "4826"
# One change at midnight every day: whatever the clock says, it is in force.
ALL_DAY = {"weekdays": [{"at": "00:00", "temp": 66}], "weekend": [{"at": "00:00", "temp": 66}]}


def until(check: Callable[[], object], what: str, seconds: float = 10.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        found = check()
        if found:
            return found
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


@pytest.fixture
def ha() -> MockHA:
    with threaded_mock_ha() as runner:
        yield runner.mock


@pytest.fixture
def connected(admin_client: AdminClient, ha: MockHA) -> AdminClient:
    admin_client.post("/api/setup/ha", json={"base_url": ha.http_url, "token": VALID_TOKEN})
    until(lambda: admin_client.get("/api/ha/status").json().get("registry_synced"), "sync")
    return admin_client


@pytest.fixture
def wall(connected: AdminClient, app) -> str:
    """The kitchen's screen, showing the hallway thermostat; the admin has a PIN."""
    ctx = app.state.ctx
    ctx.users.set_pin(ctx.users.get("admin"), PIN)
    board = window_board("kitchen", tiles=[{"kind": "climate", "entity": HALL}])
    assert connected.put("/api/dashboards/kitchen", json=board).status_code == 200
    assert connected.post("/api/dashboards/kitchen/publish",
                          params={"force": True}).status_code == 200
    connected.post("/api/panels", json={"id": "kitchen", "name": "Kitchen",
                                        "dashboard_id": "kitchen"})
    return connected.post("/api/panels/kitchen/token").json()["token"]


def _as_wall(raw, token: str) -> dict[str, str]:
    from homeframe.auth.csrf import CSRF_COOKIE_NAME, CSRF_HEADER_NAME

    raw.cookies.set(CSRF_COOKIE_NAME, "wall-csrf")
    return {"X-Panel-Token": token, CSRF_HEADER_NAME: "wall-csrf"}


def _sets(ha: MockHA) -> list:
    return [c for c in ha.service_calls if c.service == "set_temperature"]


def _settings(admin: AdminClient, **extra) -> dict:
    body = {"away_temp": 60, "schedules": [{"entity_id": HALL}], **extra}
    saved = admin.put("/api/heating/settings", json=body)
    assert saved.status_code == 200, saved.text
    return saved.json()


def test_off_until_a_thermostat_is_added_and_nothing_is_set_before(
    connected: AdminClient, ha: MockHA, wall: str
) -> None:
    with without_session(connected) as raw:
        headers = _as_wall(raw, wall)
        assert raw.get(f"/api/heating/thermostats/{HALL}", headers=headers).json() == {
            "enabled": False}
        refused = raw.put(f"/api/heating/thermostats/{HALL}", headers=headers,
                          json={"days": ALL_DAY})
        assert refused.status_code == 403 and refused.json()["detail"]["code"] == "off"
    features = {f["id"]: f for f in connected.get("/api/features").json()["features"]}
    assert features["heating_schedule"]["enabled"] is False
    view = _settings(connected)
    assert view["feature_on"] is True and view["unit"] == "F"
    assert view["schedules"][0]["days"]["weekdays"][0] == {"at": "06:30", "temp": 68.0}
    assert view["names"][HALL] == "Hallway Thermostat"
    features = {f["id"]: f for f in connected.get("/api/features").json()["features"]}
    assert features["heating_schedule"]["enabled"] is True
    assert [e for e in connected.raw.app.state.ctx.audit.tail(20)
            if e["action"] == "heating.settings"]


def test_a_wall_changes_the_schedule_and_the_change_in_force_is_set(
    connected: AdminClient, ha: MockHA, wall: str
) -> None:
    # Set up with the schedule off: nothing is set until the wall turns it on.
    _settings(connected, schedules=[{"entity_id": HALL, "on": False}])
    assert _sets(ha) == []
    with without_session(connected) as raw:
        headers = _as_wall(raw, wall)
        view = raw.get(f"/api/heating/thermostats/{HALL}", headers=headers).json()
        assert view["visible"] is True and view["can_edit"] is True
        assert view["needs_pin"] is False and view["step"] == 1.0
        saved = raw.put(f"/api/heating/thermostats/{HALL}", headers=headers,
                        json={"days": ALL_DAY})
        assert saved.status_code == 200, saved.text
        assert saved.json()["status"]["now"] == {"temp": 66.0, "why": "schedule"}
        assert saved.json()["schedule"]["days"] == ALL_DAY
    (sent,) = until(lambda: _sets(ha), "the thermostat set")
    assert sent.service_data == {"temperature": 66.0}
    # Saved again with nothing new: nothing is sent again.
    with without_session(connected) as raw:
        raw.put(f"/api/heating/thermostats/{HALL}", headers=_as_wall(raw, wall),
                json={"days": ALL_DAY})
    assert len(_sets(ha)) == 1
    bad = connected.put(f"/api/heating/thermostats/{HALL}",
                        json={"days": {"weekdays": [{"at": "07:00", "temp": 200}]}})
    assert bad.status_code == 422 and "45" in bad.json()["detail"]["error"]


def test_the_pin_lock_asks_a_wall_for_a_grown_ups_pin(
    connected: AdminClient, ha: MockHA, wall: str
) -> None:
    _settings(connected, lock="pin")
    with without_session(connected) as raw:
        headers = _as_wall(raw, wall)
        assert raw.get(f"/api/heating/thermostats/{HALL}",
                       headers=headers).json()["needs_pin"] is True
        url = f"/api/heating/thermostats/{HALL}"
        asked = raw.put(url, headers=headers, json={"days": ALL_DAY})
        assert asked.status_code == 403 and asked.json()["detail"]["code"] == "pin_required"
        wrong = raw.put(url, headers=headers, json={"days": ALL_DAY, "pin": "0000"})
        assert wrong.status_code == 403 and wrong.json()["detail"]["code"] == "pin_wrong"
        assert raw.put(url, headers=headers,
                       json={"days": ALL_DAY, "pin": PIN}).status_code == 200
    entry = [e for e in connected.raw.app.state.ctx.audit.tail(20)
             if e["action"] == "heating.schedule"][-1]
    assert entry["actor"] == "user:admin" and entry["detail"]["by"] == "panel:kitchen"
    # The admin, signed in, is never asked.
    assert connected.get(f"/api/heating/thermostats/{HALL}").json()["needs_pin"] is False


def test_a_wall_sees_only_its_own_thermostats(connected: AdminClient, wall: str) -> None:
    _settings(connected)
    with without_session(connected) as raw:
        gone = raw.get("/api/heating/thermostats/climate.upstairs", headers=_as_wall(raw, wall))
        assert gone.status_code == 404


def test_a_kid_screen_is_not_shown_the_schedule(connected: AdminClient, wall: str) -> None:
    _settings(connected)
    current = connected.get("/api/permissions").json()["config"]
    saved = connected.put("/api/permissions", json={
        **current, "screens": {"panel:kitchen": {"profile": "kid"}}})
    assert saved.status_code == 200, saved.text
    with without_session(connected) as raw:
        headers = _as_wall(raw, wall)
        assert raw.get(f"/api/heating/thermostats/{HALL}", headers=headers).json() == {
            "enabled": True, "visible": False}
        refused = raw.put(f"/api/heating/thermostats/{HALL}", headers=headers,
                          json={"days": ALL_DAY})
        assert refused.status_code == 403
    _settings(connected, hide_from_kids=False)
    with without_session(connected) as raw:
        view = raw.get(f"/api/heating/thermostats/{HALL}", headers=_as_wall(raw, wall)).json()
        # Shown, but a Kid profile may not set the heating unless the admin allowed it.
        assert view["visible"] is True and view["can_edit"] is False
        assert view["refusal"] == "ask_adult"
