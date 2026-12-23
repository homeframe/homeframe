"""Hand gestures in front of a tablet (#241; models/panel.py `TabletGestures`,
panels/tablet_gestures.py).

Pinned:

- gestures are per screen, off by default, only for a tablet running the
  Android app or a wall screen (a Pi or a PC), and reach it as
  `gestures: {enabled}` in its agent config;
- a wall's page says what it saw with its own token and CSRF
  (`/api/screen/gestures/heard`), and turns them off itself when a look is
  too slow there (`too-slow`), which the admin sees as `stopped` and which
  turning them on again clears;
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
#: A wall screen's agent (no platform: a Pi).
WALL = {"screen_state": "on", "agent_version": "0.7.30"}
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
        "stopped": None,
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


def test_only_a_tablet_or_a_wall_sees_gestures(app, admin_client: AdminClient) -> None:
    app.state.ctx.panels.create("fully", "Fully tablet", kind="fully", fully_host="192.0.2.9")
    refused = admin_client.put("/api/panels/fully/gestures", json={"enabled": True})
    assert refused.status_code == 422, refused.text
    assert "hand gestures" in refused.text
    # A wall (a Pi's agent): its agent config carries them, off.
    token = _tablet(admin_client, android=False)
    _post(admin_client, token, "/api/agent/report", WALL)
    assert _config(admin_client, token)["gestures"] == {"enabled": False}
    assert admin_client.put("/api/panels/nobody/android/gestures", json={}).status_code == 404
    assert admin_client.put("/api/panels/nobody/gestures", json={}).status_code == 404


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


def _page(admin: AdminClient, token: str | None, url: str, body: dict,
          csrf: bool = True) -> tuple[int, dict]:
    with without_session(admin) as anon:
        headers = {"X-Panel-Token": token} if token else {}
        if csrf:
            anon.cookies.set("hadash_csrf", "csrf-test")
            headers["X-CSRF-Token"] = "csrf-test"
        response = anon.post(url, json=body, headers=headers)
    return response.status_code, (response.json() if response.content else {})


def test_a_walls_page_tells_its_gestures_and_stops_when_too_slow(
    app, admin_client: AdminClient, monkeypatch
) -> None:
    token = _tablet(admin_client, "kitchen", android=False)
    _post(admin_client, token, "/api/agent/report", WALL)
    ctx = app.state.ctx
    ha, services = _Ha(), _Services()
    monkeypatch.setattr(ctx, "ha", ha, raising=False)
    monkeypatch.setattr(ctx, "services", services, raising=False)
    heard = "/api/screen/gestures/heard"
    assert _page(admin_client, token, heard, {"gesture": "open_palm"}) == (200, {"ignored": "off"})
    answer = admin_client.put("/api/panels/kitchen/gestures",
                              json={"enabled": True, "media_player": "media_player.kitchen"})
    assert answer.status_code == 200, answer.text
    assert _config(admin_client, token)["gestures"] == {"enabled": True}
    assert _page(admin_client, token, heard, {"gesture": "open_palm"}) == (
        200, {"action": "play_pause", "home_assistant": True})
    assert services.calls[-1][1:] == ("media_play_pause", {"entity_id": "media_player.kitchen"},
                                      "panel:kitchen")
    assert ha.commands[-1][1]["event_data"]["panel"] == "kitchen"
    status = admin_client.get("/api/panels/kitchen").json()["gesture_status"]
    assert status["gesture"] == "open_palm"
    # No token, no CSRF: refused, and nothing done.
    assert _page(admin_client, None, heard, {"gesture": "victory"})[0] == 401
    assert _page(admin_client, token, heard, {"gesture": "victory"}, csrf=False)[0] == 403
    assert len(ha.commands) == 1

    # Too slow there: off, and why, for the admin; the agent is told.
    sent = []
    ctx.directives.subscribe("kitchen", sent.append, kind="agent")
    code, body = _page(admin_client, token, "/api/screen/gestures/too-slow", {"ms": 180})
    assert code == 200 and body["stopped"]["ms"] == 180
    saved = admin_client.get("/api/panels/kitchen").json()["tablet_gestures"]
    assert saved["enabled"] is False
    assert saved["stopped"]["why"] == "too_slow"
    assert {"type": "agent_config"} in sent
    assert _config(admin_client, token)["gestures"] == {"enabled": False}
    # Turned on again: the stop is forgotten; the mapping stayed.
    again = admin_client.put("/api/panels/kitchen/gestures", json={"enabled": True}).json()
    assert again["stopped"] is None and again["media_player"] == "media_player.kitchen"


def test_a_tablets_token_cannot_speak_as_a_walls_page(admin_client: AdminClient) -> None:
    token = _tablet(admin_client)
    admin_client.put(URL, json={"enabled": True})
    heard, slow = "/api/screen/gestures/heard", "/api/screen/gestures/too-slow"
    assert _page(admin_client, token, heard, {"gesture": "open_palm"})[0] == 409
    assert _page(admin_client, token, slow, {"ms": 500})[0] == 409
