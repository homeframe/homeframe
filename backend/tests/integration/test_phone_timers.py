"""The house's timers on someone's own phone (#400, panels/timers.py).

Pinned down here: one list, the server's; a phone is told which timers it
started itself; the buttons under a countdown do what the walls' do; Home
Assistant's timers only as far as the person may see and press them; and a
guest whose stay is over sees none.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tests.conftest import AdminClient, without_session
from tests.integration.test_personal_app import _sam
from tests.integration.test_phone_where import _alex, _phone

URL = "/api/agent/personal/timers"
CSRF = {"X-CSRF-Token": "t" * 32, "Cookie": "hadash_csrf=" + "t" * 32}


@pytest.fixture
def phones(admin_client: AdminClient) -> tuple[dict[str, str], dict[str, str]]:
    _sam(admin_client)
    _alex(admin_client)
    return _phone(admin_client, "sams-phone", "sam"), _phone(admin_client, "alexs-phone", "alex")


def _start(raw: Any, headers: dict[str, str], seconds: int = 600) -> dict[str, Any]:
    made = raw.post("/api/cook/timers", headers={**headers, **CSRF}, json={
        "slug": "timer", "recipe": "", "step": 0, "key": "10m", "label": "10 min",
        "seconds": seconds})
    assert made.status_code == 200, made.text
    return made.json()["timers"][-1]


def _press(raw: Any, headers: dict[str, str], timer_id: str, action: str) -> Any:
    return raw.post(URL, headers=headers, json={"id": timer_id, "action": action})


def test_every_phone_has_the_timer_and_only_its_own_is_mine(
    admin_client: AdminClient, phones
) -> None:
    sam, alex = phones
    with without_session(admin_client) as raw:
        started = _start(raw, sam)
        assert "by" not in started, "who started it is not for the screens"
        (here,) = raw.get(URL, headers=sam).json()["timers"]
        assert here["id"] == started["id"]
        assert here["ends_at"] == started["ends_at"]
        assert (here["mine"], here["add"], here["pause"], here["stop"]) == (True,) * 4
        (there,) = raw.get(URL, headers=alex).json()["timers"]
        assert there["mine"] is False
        # The phone's own check and the app's page say the same.
        checked = raw.get("/api/agent/personal", headers=alex).json()["timers"]
        assert checked["timers"][0]["id"] == started["id"]
        assert checked["now"] > 0
        assert raw.get("/api/app/timers", headers=alex).json()["timers"][0]["id"] == started["id"]


def test_a_minute_more_a_pause_and_a_stop_reach_every_screen(
    admin_client: AdminClient, phones
) -> None:
    sam, alex = phones
    with without_session(admin_client) as raw:
        started = _start(raw, sam)
        (longer,) = _press(raw, alex, started["id"], "add").json()["timers"]
        assert longer["ends_at"] == pytest.approx(started["ends_at"] + 60)
        assert longer["seconds"] == 660
        (paused,) = _press(raw, sam, started["id"], "pause").json()["timers"]
        assert (paused["state"], paused["ends_at"]) == ("paused", None)
        more = _press(raw, sam, started["id"], "add").json()["timers"][0]
        assert more["remaining"] == pytest.approx(paused["remaining"] + 60, abs=1)
        assert _press(raw, sam, started["id"], "resume").json()["timers"][0]["state"] == "running"
        assert _press(raw, alex, started["id"], "cancel").json()["timers"] == []
        # Gone at home: the phone hears so, and lets go of its countdown.
        assert _press(raw, sam, started["id"], "add").status_code == 404
        assert raw.get(URL, headers=sam).json()["timers"] == []
        assert _press(raw, sam, started["id"], "explode").status_code == 422


def test_only_an_app_of_someones_own_asks(admin_client: AdminClient, phones) -> None:
    with without_session(admin_client) as raw:
        assert raw.get(URL).status_code == 401
        assert raw.get(URL, headers={"X-Panel-Token": "nobody"}).status_code == 401


def test_a_guest_whose_stay_is_over_sees_none(
    admin_client: AdminClient, app, phones, monkeypatch
) -> None:
    sam, _ = phones

    class Over:
        profile = "guest"
        ended = True

    with without_session(admin_client) as raw:
        started = _start(raw, sam)
        permissions = app.state.ctx.permissions
        monkeypatch.setattr(permissions, "policies_for", lambda caller: [Over()])
        assert raw.get(URL, headers=sam).json()["timers"] == []
        assert _press(raw, sam, started["id"], "cancel").status_code == 403


class _States:
    """`ctx.states` with one timer of Home Assistant's in it."""

    def __init__(self, real: Any, held: dict[str, Any]) -> None:
        self._real, self._held = real, held

    def get(self, entity_id: str) -> Any:
        return self._held.get(entity_id) or self._real.get(entity_id)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


def test_home_assistants_timer_on_a_tile_is_listed_as_far_as_they_may(
    admin_client: AdminClient, app, phones, monkeypatch
) -> None:
    from homeframe.panels import timers

    sam, _ = phones
    ctx = app.state.ctx
    ends = datetime.now(UTC) + timedelta(minutes=5)
    held = {
        "timer.oven": {"state": "active", "attributes": {
            "friendly_name": "Oven", "duration": "0:10:00", "finishes_at": ends.isoformat()}},
        "timer.lights_off": {"state": "active", "attributes": {
            "friendly_name": "Lights off", "duration": "0:10:00",
            "finishes_at": ends.isoformat()}},
    }
    monkeypatch.setattr(ctx, "states", _States(ctx.states, held))
    monkeypatch.setattr("homeframe.alerts.ha_timers.tile_timers", lambda boards: {"timer.oven"})
    monkeypatch.setattr(timers, "_may", lambda ctx, caller, entity, action: True)
    with without_session(admin_client) as raw:
        # The tile's, and not the one that drives an automation.
        (oven,) = raw.get(URL, headers=sam).json()["timers"]
        assert (oven["id"], oven["label"], oven["seconds"]) == ("timer.oven", "Oven", 600)
        assert oven["ends_at"] == pytest.approx(ends.timestamp())
        # Home Assistant can't make a timer longer than it was set for.
        assert (oven["add"], oven["pause"], oven["mine"]) == (False, True, False)
        assert _press(raw, sam, "timer.oven", "add").status_code == 422
        assert _press(raw, sam, "timer.lights_off", "cancel").status_code == 404
        held["timer.oven"] = {"state": "paused", "attributes": {
            "friendly_name": "Oven", "duration": "0:10:00", "remaining": "0:04:30"}}
        (oven,) = raw.get(URL, headers=sam).json()["timers"]
        assert (oven["state"], oven["remaining"]) == ("paused", 270)
        # A child's profile may not press it, and sees only its own boards'.
        monkeypatch.setattr(timers, "_may", lambda ctx, caller, entity, action: False)
        (oven,) = raw.get(URL, headers=sam).json()["timers"]
        assert (oven["pause"], oven["stop"]) == (False, False)
        monkeypatch.setattr(
            "homeframe.permissions.boards.entity_scope_for_user", lambda ctx, user: set())
        assert raw.get(URL, headers=sam).json()["timers"] == []
