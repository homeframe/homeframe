"""Hand gestures in front of a tablet (#241; models/panel.py `TabletGestures`,
panels/tablet_gestures.py).

Pinned:

- gestures are per tablet, off by default, only for a tablet running the
  Android app, and reach it as `gestures: {enabled}` in its agent config;
- a change is kept, audited and pushed; a bad gesture, action or media player
  is refused in words;
- a gesture from the tablet runs its mapped action on the picked media player
  as the screen, always fires `homeframe_gesture`, and is dropped while off,
  unknown, or said again at once;
- the last one heard reaches the admin as `gesture_status` while on.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from homeframe.panels import tablet_gestures
from tests.conftest import AdminClient, without_session

ANDROID = {"platform": "android", "screen_state": "on", "agent_version": "0.3.0", "plugged": True}
URL = "/api/panels/hall/android/gestures"


def _tablet(admin: AdminClient, panel_id: str = "hall", *, android: bool = True) -> str:
    assert (
        admin.post("/api/panels", json={"id": panel_id, "name": "Hall tablet"}).status_code == 201
    )
    token = admin.post(f"/api/panels/{panel_id}/token").json()["token"]
    if android:
        _post(admin, token, "/api/agent/report", ANDROID)
    return token


def _post(admin: AdminClient, token: str, url: str, body: dict) -> dict:
    with without_session(admin) as anon:
        response = anon.post(url, json=body, headers={"X-Panel-Token": token})
    assert response.status_code == 200, response.text
    return response.json()


def _config(admin: AdminClient, token: str) -> dict:
    with without_session(admin) as anon:
        response = anon.get("/api/agent/config", headers={"X-Panel-Token": token})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture(autouse=True)
def _forget() -> None:
    tablet_gestures._last.clear()


def test_off_by_default_with_the_usual_mapping(admin_client: AdminClient) -> None:
    token = _tablet(admin_client)
    panel = admin_client.get("/api/panels/hall").json()
    assert panel["tablet_gestures"] == {
        "enabled": False, "media_player": None,
        "actions": {"open_palm": "play_pause", "thumb_up": "next", "thumb_down": "previous",
                    "swipe_left": "next", "swipe_right": "previous"},
    }
    assert panel["gesture_status"] is None
    assert _config(admin_client, token)["gestures"] == {"enabled": False}


def test_a_change_is_kept_audited_and_pushed(app, admin_client: AdminClient) -> None:
    token = _tablet(admin_client)
    sent = []
    app.state.ctx.directives.subscribe("hall", sent.append, kind="agent")
    answer = admin_client.put(URL, json={
        "enabled": True, "media_player": "media_player.kitchen",
        "actions": {"open_palm": "play_pause", "victory": "volume_up", "thumb_up": "none"},
    })
    assert answer.status_code == 200, answer.text
    # "none" is the same as left out: the event only.
    assert answer.json()["actions"] == {"open_palm": "play_pause", "victory": "volume_up"}
    assert _config(admin_client, token)["gestures"] == {"enabled": True}
    # Absent fields keep what is set.
    assert admin_client.put(URL, json={}).json()["media_player"] == "media_player.kitchen"
    assert sent == [{"type": "agent_config"}] * 2
    actions = [row.get("action") for row in app.state.ctx.audit.tail()]
    assert actions.count("panel.android.gestures") == 2


@pytest.mark.parametrize(("body", "words"), [
    ({"actions": {"wave": "play_pause"}}, "Unknown gesture"),
    ({"actions": {"open_palm": "lock_the_door"}}, "Unknown gesture action"),
    ({"media_player": "light.kitchen"}, "Pick a media player"),
])
def test_bad_settings_are_refused_in_words(admin_client: AdminClient, body, words) -> None:
    _tablet(admin_client)
    refused = admin_client.put(URL, json=body)
    assert refused.status_code == 422
    assert words in refused.text


def test_only_a_tablet_sees_gestures(admin_client: AdminClient) -> None:
    token = _tablet(admin_client, android=False)
    refused = admin_client.put(URL, json={"enabled": True})
    assert refused.status_code == 422
    assert "hand gestures" in refused.text
    pi = {"screen_state": "on", "agent_version": "0.2.4"}
    _post(admin_client, token, "/api/agent/report", pi)
    assert "gestures" not in _config(admin_client, token)
    assert admin_client.put("/api/panels/nobody/android/gestures", json={}).status_code == 404


class _Ha:
    is_connected = True

    def __init__(self) -> None:
        self.commands: list[tuple] = []

    async def send_command(self, kind, **data):
        self.commands.append((kind, data))

    async def stop(self) -> None:  # the app's shutdown stops its client
        return None


class _Services:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    async def call(self, domain, service, *, service_data=None, target=None, caller=""):
        self.calls.append((domain, service, target, caller))
        return SimpleNamespace(ok=True, error=None)


def test_a_gesture_runs_its_action_and_tells_home_assistant(
    app, admin_client: AdminClient, monkeypatch
) -> None:
    token = _tablet(admin_client)
    ctx = app.state.ctx
    ha, services = _Ha(), _Services()
    monkeypatch.setattr(ctx, "ha", ha, raising=False)
    monkeypatch.setattr(ctx, "services", services, raising=False)
    gesture = "/api/agent/gesture"
    # Off: taken and dropped.
    assert _post(admin_client, token, gesture, {"gesture": "open_palm"}) == {"ignored": "off"}
    admin_client.put(URL, json={"enabled": True, "media_player": "media_player.kitchen"})
    answer = _post(admin_client, token, gesture, {"gesture": "open_palm"})
    assert answer == {"action": "play_pause", "home_assistant": True}
    assert services.calls == [
        ("media_player", "media_play_pause", {"entity_id": "media_player.kitchen"}, "panel:hall"),
    ]
    kind, data = ha.commands[-1]
    assert kind == "fire_event"
    assert data["event_type"] == "homeframe_gesture"
    assert {k: data["event_data"][k] for k in ("panel", "gesture", "action", "media_player")} == {
        "panel": "hall", "gesture": "open_palm", "action": "play_pause",
        "media_player": "media_player.kitchen",
    }
    # The same at once: the same gesture, dropped.
    assert _post(admin_client, token, gesture, {"gesture": "open_palm"}) == {"ignored": "repeat"}
    # Unmapped: the event only.
    assert _post(admin_client, token, gesture, {"gesture": "victory"})["action"] == "none"
    assert len(services.calls) == 1
    assert ha.commands[-1][1]["event_data"]["gesture"] == "victory"
    assert _post(admin_client, token, gesture, {"gesture": "wave"}) == {"ignored": "unknown"}
    status = admin_client.get("/api/panels/hall").json()["gesture_status"]
    assert (status["gesture"], status["action"]) == ("victory", "none")


async def test_without_a_media_player_the_actions_are_events_only() -> None:
    panel = SimpleNamespace(id="hall", name="Hall", platform="android",
                            tablet_gestures={"enabled": True})
    ha, services = _Ha(), _Services()
    ctx = SimpleNamespace(av={}, ha=ha, services=services, api_tokens=None)
    answer = await tablet_gestures.heard(ctx, panel, "open_palm", now=0.0)
    assert answer["action"] == "none"
    assert services.calls == []
    assert ha.commands[0][1]["event_data"]["action"] == "none"
    # Again after the repeat window: told again.
    assert "ignored" not in await tablet_gestures.heard(ctx, panel, "open_palm", now=2.0)
