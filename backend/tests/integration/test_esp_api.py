"""Small ESP32 touchscreens end to end (#58): the admin adds one and gets its
config, the screen asks for its state with its key, and it shows up in the
house's status with the other screens."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
import yaml

from tests.conftest import AdminClient, without_session
from tests.doubles.boards import window_board
from tests.unit.test_esp_config import Loader

SERVER = "http://192.0.2.10:8080"


def carried(config: dict) -> dict:
    """The document a config brings (esp/slots.py)."""
    load = next(s for s in config["script"] if s["id"] == "load_slots")["then"][0]["lambda"]
    return json.loads(re.search(r'R"HF\((.*)\)HF"', load).group(1))


@pytest.fixture
def house(app, monkeypatch) -> dict[str, Any]:
    """A Home Assistant with a kitchen: two lights, a scene, a thermostat, the weather."""
    states = [
        {"entity_id": "weather.home", "state": "rainy",
         "attributes": {"temperature": 11.0, "friendly_name": "Home"}},
        {"entity_id": "light.kitchen_ceiling", "state": "on",
         "attributes": {"friendly_name": "Kitchen ceiling", "brightness": 200}},
        {"entity_id": "light.kitchen_counter", "state": "off",
         "attributes": {"friendly_name": "Kitchen counter"}},
        {"entity_id": "scene.kitchen_cooking", "state": "unknown",
         "attributes": {"friendly_name": "Kitchen cooking"}},
        {"entity_id": "climate.kitchen", "state": "heat",
         "attributes": {"friendly_name": "Kitchen", "temperature": 20.5, "min_temp": 7,
                        "max_temp": 30, "target_temp_step": 0.5}},
    ]
    down = {"is": False}
    calls: list[dict[str, Any]] = []

    async def send_command(command: str, **payload: Any):
        if down["is"]:
            raise ConnectionError("Home Assistant is away")
        if command == "get_states":
            return states
        if command == "call_service" and payload["domain"] == "weather":
            return {"response": {"weather.home": {"forecast": [
                {"temperature": 14.0, "templow": 6.0}]}}}
        if command == "call_service":
            calls.append(payload)
            return {"response": {}}
        raise AssertionError(command)

    monkeypatch.setattr(app.state.ctx.ha, "send_command", send_command)
    monkeypatch.setattr("homeframe.api.esp_screens.with_home_assistant", lambda ctx: True)
    return {"states": states, "down": down, "calls": calls}


@pytest.fixture
def standalone(monkeypatch) -> None:
    monkeypatch.setattr("homeframe.api.esp_screens.with_home_assistant", lambda ctx: False)


def _kitchen(admin: AdminClient) -> None:
    board = window_board(
        "kitchen-window",
        tiles=[
            {"kind": "light", "entity": "light.kitchen_ceiling", "label": "Lights",
             "entities": ["light.kitchen_ceiling", "light.kitchen_counter"]},
            {"kind": "climate", "entity": "climate.kitchen", "label": "Heat"},
        ],
        config={"weather": {"entity": "weather.home"},
                "scenes": [{"entity": "scene.kitchen_cooking", "label": "Cooking"}]},
    )
    assert admin.put("/api/dashboards/kitchen-window", json=board).status_code == 200
    assert admin.post("/api/dashboards/kitchen-window/publish",
                      params={"force": True}).status_code == 200
    saved = admin.put("/api/rooms/kitchen", json={
        "id": "kitchen", "name": "Kitchen", "occupancy_sources": [], "board_id": "kitchen-window",
    })
    assert saved.status_code == 200, saved.text


def _add(admin: AdminClient, **over) -> dict:
    body = {"name": "Kitchen remote", "model": "guition_4848s040", "server": SERVER, **over}
    response = admin.post("/api/esp/screens", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_a_screen_is_added_with_its_rooms_controls_and_its_keys(admin_client, house) -> None:
    _kitchen(admin_client)
    listing = admin_client.get("/api/esp/screens").json()
    assert {b["id"] for b in listing["boards"]} == {
        "guition_4848s040", "sunton_8048s043c", "cyd_2432s028r", "cyd_2432s028r_st7789",
        "cyd_2432s028r_ili9342", "m5stack_tab5", "lcdwiki_es3c28p"}
    assert all(b["sources"] for b in listing["boards"])
    assert listing["home_assistant"] is True and listing["screens"] == []

    added = _add(admin_client, room_id="kitchen")
    screen, key = added["screen"], added["key"]
    assert screen["id"] == "kitchen-remote" and screen["kind"] == "esp"
    assert (screen["width"], screen["height"]) == (480, 480)
    assert "token_hash" not in screen and screen["has_key"] is True
    # The keys are in the secrets lines, once, and never in the config.
    assert key.startswith("hfs_") and key in added["secrets"]
    assert "homeframe_screen_api_kitchen_remote" in added["secrets"]
    assert key not in added["yaml"]
    assert added["summary"] == {
        "home_assistant": True, "controls": True, "lights": 2,
        "light_tiles": ["Ceiling", "Counter"], "scenes": ["Cooking"], "climate": "Heat",
        "media": None,
    }
    config = yaml.load(added["yaml"], Loader=Loader)  # noqa: S506 - a SafeLoader subclass
    assert config["substitutions"]["homeframe_url"] == SERVER
    assert carried(config)["lights"]["ids"] == ["light.kitchen_ceiling", "light.kitchen_counter"]
    assert "scene.kitchen_cooking" in added["yaml"] and "climate.kitchen" in added["yaml"]

    # The config again later: the same, its keys still secrets.
    again = admin_client.get(f"/api/esp/screens/{screen['id']}/config.yaml",
                             params={"server": SERVER})
    assert again.status_code == 200 and again.text == added["yaml"]
    assert "homeframe-kitchen-remote.yaml" in again.headers["content-disposition"]


def test_the_screen_asks_for_its_state_and_shows_up_with_its_health(admin_client, house) -> None:
    _kitchen(admin_client)
    added = _add(admin_client, room_id="kitchen")
    screen_id, key = added["screen"]["id"], added["key"]

    def status() -> dict:
        screens = admin_client.get("/api/status").json()["screens"]
        return next(s for s in screens if s["source"] == "esp")

    waiting = status()
    assert (waiting["id"], waiting["kind"], waiting["room_id"]) == (screen_id, "touch", "kitchen")
    assert waiting["href"] == f"#/screens/esp/{screen_id}"
    assert waiting["status"]["state"] == "setup"

    with without_session(admin_client) as device:
        url = f"/api/esp/device/{screen_id}/state"
        headers = {"X-Homeframe-Key": key, "X-RSSI": "-58", "X-Firmware": "ESPHome 2026.12.2"}
        answer = device.get(url, headers=headers)
        assert answer.status_code == 200, answer.text
        state = answer.json()
        assert set(state) == {"date", "weather", "alert", "critical", "night", "poll"}
        assert state["weather"] == "Rain 11° • 14° / 6°"
        assert state["date"] and state["alert"] == "" and state["critical"] is False
        assert state["poll"] == 60 and isinstance(state["night"], bool)
        # No key, a wrong key, another screen's id, an id that is not one.
        assert device.get(url).status_code == 401
        assert device.get(url, headers={"X-Homeframe-Key": "hfs_no"}).status_code == 401
        assert device.get("/api/esp/device/other/state", headers=headers).status_code == 401
        assert device.get("/api/esp/device/..%2Fx/state", headers=headers).status_code in (401, 404)
        # The admin's pages are not the screen's.
        assert device.get("/api/esp/screens").status_code in (401, 403)

    record = admin_client.get("/api/esp/screens").json()["screens"][0]
    assert record["rssi"] == -58 and record["firmware"] == "ESPHome 2026.12.2"
    assert record["last_seen"]
    assert status()["status"]["state"] == "working"
    health = admin_client.get("/api/device-health").json()["screens"]
    mine = next(s for s in health if s["source"] == "esp")
    assert mine["vitals"]["wifi_rssi_dbm"] == -58
    assert mine["software"]["version"] == "ESPHome 2026.12.2"


def test_home_assistant_away_still_answers_the_screen_but_writes_no_config(
        admin_client, house) -> None:
    _kitchen(admin_client)
    added = _add(admin_client, room_id="kitchen")
    house["down"]["is"] = True
    with without_session(admin_client) as device:
        answer = device.get(f"/api/esp/device/{added['screen']['id']}/state",
                            headers={"X-Homeframe-Key": added["key"]})
    assert answer.status_code == 200
    assert answer.json()["weather"] == "" and answer.json()["date"]
    # A config without the room's lights would be a wrong config: say so instead.
    refused = admin_client.post("/api/esp/screens", json={
        "name": "Second", "model": "sunton_8048s043c", "server": SERVER, "room_id": "kitchen"})
    assert refused.status_code == 503 and "Home Assistant" in refused.json()["detail"]
    assert len(admin_client.get("/api/esp/screens").json()["screens"]) == 1


def test_a_house_without_home_assistant_gets_a_clock_with_weather(
        admin_client, standalone) -> None:
    added = _add(admin_client, model="sunton_8048s043c")
    assert added["summary"]["home_assistant"] is False and added["summary"]["controls"] is False
    assert "homeframe_screen_api" not in added["secrets"]
    config = yaml.load(added["yaml"], Loader=Loader)  # noqa: S506 - a SafeLoader subclass
    assert "api" not in config and config["time"][0]["platform"] == "sntp"
    with without_session(admin_client) as device:
        answer = device.get(f"/api/esp/device/{added['screen']['id']}/state",
                            headers={"X-Homeframe-Key": added["key"]})
    assert answer.status_code == 200 and answer.json()["date"]


def test_an_arabic_house_gets_the_screens_words_in_arabic(admin_client, house) -> None:
    _kitchen(admin_client)
    added = _add(admin_client, room_id="kitchen", locale="ar-EG")
    config = yaml.load(added["yaml"], Loader=Loader)  # noqa: S506 - a SafeLoader subclass
    assert carried(config)["rtl"] is True
    assert "-DLV_USE_BIDI=1" in config["esphome"]["build_flags"]
    assert carried(config)["lights"]["text"] == "الأضواء"
    with without_session(admin_client) as device:
        state = device.get(f"/api/esp/device/{added['screen']['id']}/state",
                           headers={"X-Homeframe-Key": added["key"]}).json()
    # Egypt writes Arabic-Indic digits (#270): the screen gets them, each
    # number back to front for LVGL's bidi, and the high and the low in words.
    from homeframe.esp.text import lv_order

    weather = lv_order(state["weather"])
    assert weather.startswith("مطر ١١")
    assert "العظمى ١٤" in weather and "الصغرى ٦" in weather
    assert "،" in state["date"]
    assert not any("0" <= ch <= "9" for ch in state["date"] + state["weather"])


def test_a_new_key_retires_the_old_one_and_removing_ends_it(admin_client, house) -> None:
    added = _add(admin_client)
    screen_id = added["screen"]["id"]
    rotated = admin_client.post(f"/api/esp/screens/{screen_id}/key", params={"server": SERVER})
    assert rotated.status_code == 200
    assert "homeframe_screen_api" not in rotated.json()["secrets"]
    with without_session(admin_client) as device:
        url = f"/api/esp/device/{screen_id}/state"
        assert device.get(url, headers={"X-Homeframe-Key": added["key"]}).status_code == 401
        new = {"X-Homeframe-Key": rotated.json()["key"]}
        assert device.get(url, headers=new).status_code == 200
    assert admin_client.delete(f"/api/esp/screens/{screen_id}").status_code == 200
    with without_session(admin_client) as device:
        assert device.get(url, headers=new).status_code == 401
    assert admin_client.get("/api/esp/screens").json()["screens"] == []
    assert admin_client.delete(f"/api/esp/screens/{screen_id}").status_code == 404


def test_bad_requests_are_refused(admin_client, house) -> None:
    def post(**over):
        return admin_client.post("/api/esp/screens", json={
            "name": "Den", "model": "guition_4848s040", "server": SERVER, **over})

    assert post(model="cheap_yellow_display").status_code == 422
    assert post(server="http://192.0.2.10:8080/path").status_code == 422
    assert post(room_id="nowhere").status_code == 422
    assert post(name="").status_code == 422
    added = _add(admin_client, name="Den")
    patched = admin_client.patch(f"/api/esp/screens/{added['screen']['id']}",
                                 json={"name": "Study"})
    assert patched.status_code == 200 and patched.json()["screen"]["name"] == "Study"
    assert admin_client.patch(f"/api/esp/screens/{added['screen']['id']}",
                              json={"room_id": "nowhere"}).status_code == 422
    # A second screen of the same name gets its own id.
    assert _add(admin_client, name="Den")["screen"]["id"] == "den-2"


def test_its_room_and_language_change_afterwards(admin_client, house) -> None:
    _kitchen(admin_client)
    added = _add(admin_client)
    url = f"/api/esp/screens/{added['screen']['id']}"
    assert "Ceiling" not in added["yaml"]
    moved = admin_client.patch(url, json={"room_id": "kitchen", "locale": "en-GB"})
    assert moved.status_code == 200, moved.text
    screen = moved.json()["screen"]
    assert (screen["room_id"], screen["locale"]) == ("kitchen", "en-GB")
    # The buttons are the room's: the config written now has them.
    config = admin_client.get(f"{url}/config.yaml", params={"server": SERVER})
    assert config.status_code == 200 and "Ceiling" in config.text
    # Back to no room and the house's language, as the admin sends it.
    back = admin_client.patch(url, json={"clear_room": True, "locale": ""}).json()["screen"]
    assert (back["room_id"], back["locale"]) == (None, None)
    assert admin_client.patch(url, json={"room_id": "no-such-room"}).status_code == 422


# --- a running screen (#398) ------------------------------------------------------------


class Device:
    """A screen with a config installed: what it says with every request, and
    what it does with the answer."""

    def __init__(self, admin: AdminClient, added: dict) -> None:
        self.admin, self.id, self.key = admin, added["screen"]["id"], added["key"]
        self.install(added["yaml"])

    def install(self, text: str) -> None:
        config = yaml.load(text, Loader=Loader)  # noqa: S506 - a SafeLoader subclass
        self.tag = config["substitutions"]["config_tag"]
        self.slots = carried(config)

    def poll(self) -> dict:
        with without_session(self.admin) as http:
            answer = http.get(f"/api/esp/device/{self.id}/state", headers={
                "X-Homeframe-Key": self.key, "X-Homeframe-Config": self.tag,
                "X-Homeframe-Slots": self.slots["rev"], "X-Firmware": "ESPHome 2026.12.2"})
        assert answer.status_code == 200, answer.text
        body = answer.json()
        self.slots = body.get("slots", self.slots)
        return body

    def press(self, what: str, act: str, value: float = 0, key: str | None = None):
        with without_session(self.admin) as http:
            return http.post(f"/api/esp/device/{self.id}/press",
                             json={"what": what, "act": act, "value": value},
                             headers={"X-Homeframe-Key": key or self.key})

    def record(self) -> dict:
        screens = self.admin.get("/api/esp/screens").json()["screens"]
        return next(s for s in screens if s["id"] == self.id)


def _settings(admin: AdminClient, screen_id: str, **settings) -> dict:
    answer = admin.patch(f"/api/esp/screens/{screen_id}", json=settings)
    assert answer.status_code == 200, answer.text
    return answer.json()["screen"]


def test_a_running_screen_takes_the_changes(admin_client, house) -> None:
    _kitchen(admin_client)
    added = _add(admin_client, room_id="kitchen")
    assert (added["screen"]["config"], added["screen"]["needs_install"]) == ("none", [])
    device = Device(admin_client, added)
    # It has what the config brought: nothing to send.
    assert "slots" not in device.poll()
    assert (device.record()["config"], device.record()["needs_install"]) == ("current", [])

    # A name in Home Assistant, the brightness, the rest time and the language.
    house["states"][1]["attributes"]["friendly_name"] = "Kitchen island"
    assert device.poll()["slots"]["tiles"][0]["text"] == "Island"
    _settings(admin_client, device.id, light_day=60, light_idle=10, light_night=5,
              idle_seconds=120)
    assert device.poll()["slots"]["light"] == [60, 10, 5] and device.slots["idle"] == 120
    _settings(admin_client, device.id, locale="ar-EG")
    assert device.poll()["slots"]["lights"]["text"] == "الأضواء" and device.slots["rtl"] is True
    _settings(admin_client, device.id, locale="en-GB")
    assert device.poll()["slots"]["clock"] == {"h12": False}
    # No room: the clock alone; and back.
    _settings(admin_client, device.id, clear_room=True)
    assert "lights" not in device.poll()["slots"]
    _settings(admin_client, device.id, room_id="kitchen")
    assert device.poll()["target"] == 20.5
    assert "slots" not in device.poll()
    assert device.record()["needs_install"] == []


def test_home_assistant_away_leaves_the_page_as_it_is(admin_client, house) -> None:
    _kitchen(admin_client)
    device = Device(admin_client, _add(admin_client, room_id="kitchen"))
    _settings(admin_client, device.id, light_day=50)
    house["down"]["is"] = True
    assert "slots" not in device.poll()
    house["down"]["is"] = False
    assert device.poll()["slots"]["light"][0] == 50


def test_what_needs_an_install_is_said_and_an_older_config_says_it_is(
        admin_client, house) -> None:
    _kitchen(admin_client)
    added = _add(admin_client, room_id="kitchen")
    device = Device(admin_client, added)
    device.poll()
    assert _settings(admin_client, device.id, rotation=180)["needs_install"] == ["mounted"]
    _settings(admin_client, device.id, rotation=0)
    # Chinese needs its characters: said at once, and the screen speaks English meanwhile.
    assert _settings(admin_client, device.id, locale="zh-CN")["needs_install"] == ["letters"]
    body = device.poll()
    assert body["weather"].startswith("Rain") and device.slots["lights"]["text"] == "Lights"
    device.install(admin_client.get(f"/api/esp/screens/{device.id}/config.yaml",
                                    params={"server": SERVER}).text)
    body = device.poll()
    assert body["weather"].startswith("雨") and device.record()["needs_install"] == []
    assert device.slots["lights"]["text"] == "灯光"

    # A name with characters the firmware has not: said plainly until it has them.
    _settings(admin_client, device.id, locale="")
    device.install(admin_client.get(f"/api/esp/screens/{device.id}/config.yaml",
                                    params={"server": SERVER}).text)
    device.poll()
    house["states"][1]["attributes"]["friendly_name"] = "客厅吊灯"
    assert device.poll()["slots"]["tiles"][0]["text"] == "Light 1"
    assert device.record()["needs_install"] == ["letters"]

    # A config from before says nothing, and is answered as it always was.
    with without_session(admin_client) as http:
        old = http.get(f"/api/esp/device/{device.id}/state",
                       headers={"X-Homeframe-Key": device.key}).json()
    assert set(old) == {"date", "weather", "alert", "critical", "night", "poll"}
    assert (device.record()["config"], device.record()["needs_install"]) == ("older", ["old"])


def test_a_press_is_checked_against_the_rooms_controls(admin_client, house) -> None:
    _kitchen(admin_client)
    device = Device(admin_client, _add(admin_client, room_id="kitchen"))
    both = ["light.kitchen_ceiling", "light.kitchen_counter"]

    def called(answer) -> tuple:
        assert answer.status_code == 200, answer.text
        call = house["calls"].pop()
        assert not house["calls"]
        return (f"{call['domain']}.{call['service']}", call["target"]["entity_id"],
                call["service_data"])

    assert called(device.press("lights", "off")) == ("light.turn_off", both, {})
    assert called(device.press("lights", "dim", 41.7)) == (
        "light.turn_on", both, {"brightness_pct": 42})
    assert called(device.press("light.kitchen_counter", "on")) == (
        "light.turn_on", both[1:], {})
    assert called(device.press("scene.kitchen_cooking", "run")) == (
        "scene.turn_on", ["scene.kitchen_cooking"], {})
    # The thermostat's own range holds, whatever was asked.
    assert called(device.press("climate.kitchen", "set", 21.5))[2] == {"temperature": 21.5}
    assert called(device.press("climate.kitchen", "set", 90))[2] == {"temperature": 30}

    for what, act in (
        ("light.bedroom", "on"),                # another room's
        ("lock.front_door", "on"), ("cover.garage", "toggle"), ("alarm_control_panel.home", "off"),
        ("light.kitchen_counter", "run"),       # not an action for its kind
        ("climate.kitchen", "off"), ("media_player.kitchen", "play"), ("all", "off"),
    ):
        assert device.press(what, act).status_code == 403, (what, act)
    assert device.press("lights", "unlock").status_code == 422
    assert device.press("lights", "on", key="hfs_no").status_code == 401
    assert house["calls"] == []

    # The link to Home Assistant is down: the screen is told to ask it itself.
    house["down"]["is"] = True
    assert device.press("climate.kitchen", "set", 20).status_code == 503


def test_a_standalone_screen_has_nothing_to_press(admin_client, standalone) -> None:
    device = Device(admin_client, _add(admin_client))
    assert "slots" not in device.poll()
    assert device.press("lights", "on").status_code == 403


def test_brightness_and_rest_time_have_limits(admin_client, house) -> None:
    added = _add(admin_client)
    url = f"/api/esp/screens/{added['screen']['id']}"
    assert (added["screen"]["light_day"], added["screen"]["idle_seconds"]) == (85, 30)
    for bad in ({"light_day": 0}, {"light_day": 101}, {"light_night": 0}, {"idle_seconds": 1}):
        assert admin_client.patch(url, json=bad).status_code == 422, bad
