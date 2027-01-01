"""Game mode and playing now (#342, consoles/playing.py, consoles/game_mode.py):
sessions from console time's consoles, the game's name, the rule triggers,
a TV's scene made and put back as it was, alerts held off the TV, and who
may see what. A made-up family: Robin and Sam (kid profiles). Home Assistant,
the TVs and the hub are stand-ins; both clocks are injected; nothing waits.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from homeframe.consoles import game_mode
from homeframe.consoles.model import LOST_GRACE_SECONDS, Console, ConsoleSetup, game_of
from homeframe.consoles.playing import (
    GAME_WAIT_SECONDS,
    SCENES_ID,
    STOP_GRACE_SECONDS,
    GamePlay,
)
from homeframe.consoles.service import ConsoleTime
from homeframe.core.errors import Invalid
from homeframe.models.person import Person
from homeframe.models.rules import ContextRule
from homeframe.rules.engine import RuleEngine
from homeframe.storage.json_store import JsonStore
from homeframe.storage.people import PeopleStore

ROBIN = "local_robin"
SAM = "local_sam"


class Tick:
    def __init__(self) -> None:
        self.at = 1000.0

    def __call__(self) -> float:
        return self.at


class FakeStates:
    def __init__(self) -> None:
        self.values: dict[str, dict] = {}

    def set(self, entity_id: str, state: str, **attributes) -> None:
        self.values[entity_id] = {"entity_id": entity_id, "state": state,
                                  "attributes": attributes}

    def get(self, entity_id: str):
        return self.values.get(entity_id)

    subscribed_entities: frozenset[str] = frozenset()

    def get_many(self, ids):
        return {}


class FakeServices:
    def __init__(self, states: FakeStates) -> None:
        self.calls: list[tuple] = []
        self.states = states

    async def call(self, domain, service, *, service_data=None, target=None, caller=""):
        self.calls.append((domain, service, dict(service_data or {}),
                           (target or {}).get("entity_id"), caller))
        return SimpleNamespace(ok=True, error=None)


class FakeEngine:
    def __init__(self) -> None:
        self.events: list[tuple] = []

    def game_event(self, kind, **fields):
        self.events.append((kind, fields["console"], fields["game"], fields["person"]))
        return 1


class FakePermissions:
    def __init__(self) -> None:
        self.profiles: dict[str, str] = {}

    def policies_for(self, caller: str):
        profile = self.profiles.get(caller)
        return [SimpleNamespace(profile=profile, ended=False)] if profile else []


class FakeDirectives:
    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.keys = ["hall", "viewer:u1"]

    def send_each(self, shape):
        for key in self.keys:
            self.sent.append({"key": key, **shape(key)})
        return len(self.keys)


def tv(tv_id: str = "den-tv", room: str = "den", **setting) -> dict:
    return {"id": tv_id, "room": room, "config": {"game_mode": {
        **game_mode.DEFAULT, "enabled": True, **setting}}}


@pytest.fixture
def house(tmp_path: Path):
    store = JsonStore(tmp_path / "store")
    people = PeopleStore(store, tmp_path / "people")
    people.save(Person(id=ROBIN, entity_id="", display_name="Robin", kid=True))
    people.save(Person(id=SAM, entity_id="", display_name="Sam", kid=True))
    states = FakeStates()
    ctx = SimpleNamespace(
        store=store, people=people,
        registry=SimpleNamespace(snapshot=SimpleNamespace(entities={})),
        states=states, ha=SimpleNamespace(is_connected=False), mqtt=None,
        house=SimpleNamespace(alerts={}), services=FakeServices(states), audit=None,
        engine=FakeEngine(), permissions=FakePermissions(), directives=FakeDirectives(),
        users=None,
    )
    ctx._console_time = ConsoleTime(ctx)  # noqa: SLF001
    ctx._console_time.save(ConsoleSetup(consoles=[  # noqa: SLF001
        Console(id="ps5", name="PS5", entity_id="media_player.ps5", room="den", player=ROBIN),
        Console(id="pc", name="Gaming PC", entity_id="sensor.pc_plug_power", room="office",
                player=SAM, game_entity="sensor.steam_sam"),
    ]))
    tick = Tick()
    tvs = [tv()]
    sent: list[tuple[str, dict]] = []

    async def send_tv(tv_id, message):
        sent.append((tv_id, message))
        return True

    switch = {"on": True}
    play = GamePlay(ctx, clock=tick, wall=lambda: 1_767_000_000.0, tvs=lambda: tvs,
                    send_tv=send_tv, feature=lambda: switch["on"])
    return SimpleNamespace(ctx=ctx, play=play, tick=tick, states=states, tvs=tvs, sent=sent,
                           switch=switch, engine=ctx.engine, calls=ctx.services.calls)


async def settle() -> None:
    for _ in range(4):
        await asyncio.sleep(0)


def later(house, seconds: float) -> None:
    house.tick.at += seconds
    house.play.look()


# --- the game's name -------------------------------------------------------------------


def test_the_game_is_read_where_each_integration_says_it() -> None:
    assert game_of({"entity_id": "media_player.xbox", "state": "playing",
                    "attributes": {"media_title": "Forza Horizon 5"}}) == "Forza Horizon 5"
    assert game_of({"entity_id": "sensor.steam_sam", "state": "online",
                    "attributes": {"game": "Stardew Valley"}}) == "Stardew Valley"
    assert game_of({"entity_id": "sensor.ps5_activity", "state": "playing",
                    "attributes": {"title_name": "Astro Bot"}}) == "Astro Bot"
    # A sensor whose state is the game; a console's own words and numbers are not games.
    assert game_of({"entity_id": "sensor.switch_game", "state": "Mario Kart 8"}) == "Mario Kart 8"
    for state in ("on", "idle", "standby", "unavailable", "42.5", "online"):
        assert game_of({"entity_id": "sensor.x", "state": state}) == ""
    assert game_of({"entity_id": "media_player.ps5", "state": "playing"}) == ""
    assert game_of(None) == ""


def test_a_console_names_where_its_game_is_read() -> None:
    assert Console(id="pc", name="PC", entity_id="switch.pc", game_entity="sensor.steam_sam"
                   ).game_entity == "sensor.steam_sam"
    with pytest.raises(ValueError):
        Console(id="pc", name="PC", entity_id="switch.pc", game_entity="not an entity")


# --- the setting -----------------------------------------------------------------------


def test_the_tv_setting_is_off_until_turned_on_and_checked() -> None:
    assert game_mode.setting_of({}) is None
    assert game_mode.setting_of({"game_mode": {"enabled": False}}) is None
    cleaned = game_mode.clean({"enabled": True, "lights": ["light.den", "light.den"],
                               "brightness": 15.4, "input": "select.hdmi_switch",
                               "input_option": "HDMI 3"})
    assert cleaned == {"enabled": True, "consoles": [], "lights": ["light.den"],
                       "brightness": 15, "input": "select.hdmi_switch",
                       "input_option": "HDMI 3", "hold_alerts": True}
    assert game_mode.clean(None) is None
    for bad in ({"lights": ["switch.den"]}, {"brightness": 120}, {"enabled": "yes"},
                {"input": "light.den", "input_option": "x"}, {"input": "select.hdmi"},
                {"consoles": "ps5"}, "on"):
        with pytest.raises(Invalid):
            game_mode.clean(bad)


def test_the_tv_config_keeps_its_game_mode() -> None:
    from homeframe.tv.config import merge

    out = merge({"layout": "frame", "theme": "night"},
                {"game_mode": {"enabled": True, "lights": ["light.den"]}})
    assert out["game_mode"]["lights"] == ["light.den"] and out["game_mode"]["enabled"] is True
    assert "game_mode" not in merge(out, {"game_mode": None})
    with pytest.raises(Invalid):
        merge(out, {"game_mode": {"brightness": -1}})


# --- sessions and the rule triggers ---------------------------------------------------


def test_a_game_started_waits_for_its_name_then_stops_after_the_grace(house) -> None:
    house.states.set("media_player.ps5", "on")
    house.play.look()
    assert house.engine.events == []  # no name yet
    house.states.set("media_player.ps5", "playing", media_title="Astro Bot")
    later(house, 3)
    assert house.engine.events == [("game_started", "ps5", "Astro Bot", "Robin")]
    # Another game in the same session: that one stopped, this one started.
    house.states.set("media_player.ps5", "playing", media_title="Gran Turismo 7")
    later(house, 60)
    assert house.engine.events[1:] == [("game_stopped", "ps5", "Astro Bot", "Robin"),
                                       ("game_started", "ps5", "Gran Turismo 7", "Robin")]
    # Off for a moment is the same session; off for the grace ends it.
    house.states.set("media_player.ps5", "standby")
    later(house, 10)
    house.states.set("media_player.ps5", "playing", media_title="Gran Turismo 7")
    later(house, 10)
    assert len(house.engine.events) == 3
    house.states.set("media_player.ps5", "off")
    later(house, 1)
    later(house, STOP_GRACE_SECONDS)
    assert house.engine.events[-1] == ("game_stopped", "ps5", "Gran Turismo 7", "Robin")


def test_a_bridge_that_drops_for_minutes_keeps_the_session(house) -> None:
    # #367: Home Assistant losing the PS5's integration for a few minutes is not a
    # game stopped (nor the room's scene put back); much longer, it is.
    house.states.set("media_player.ps5", "playing", media_title="Astro Bot")
    house.play.look()
    house.states.set("media_player.ps5", "unavailable")
    later(house, 5)
    later(house, 170)
    assert [e[0] for e in house.engine.events] == ["game_started"]
    assert house.play.rows()[0]["game"] == "Astro Bot"
    house.states.set("media_player.ps5", "playing", media_title="Astro Bot")
    later(house, 5)
    house.states.set("media_player.ps5", "unknown")
    later(house, 5)
    later(house, LOST_GRACE_SECONDS)
    assert house.engine.events[-1] == ("game_stopped", "ps5", "Astro Bot", "Robin")
    assert house.play.rows() == []


def test_a_console_with_no_game_name_starts_after_the_wait(house) -> None:
    house.states.set("sensor.pc_plug_power", "140")
    house.play.look()
    assert house.engine.events == []
    later(house, GAME_WAIT_SECONDS)
    assert house.engine.events == [("game_started", "pc", "", "Sam")]
    # Steam names it later: the same session, nothing said twice.
    house.states.set("sensor.steam_sam", "online", game="Stardew Valley")
    later(house, 5)
    assert len(house.engine.events) == 1
    assert house.play.rows()[0]["game"] == "Stardew Valley"


def test_nothing_happens_with_the_feature_off(house) -> None:
    house.switch["on"] = False
    house.states.set("media_player.ps5", "playing", media_title="Astro Bot")
    house.play.look()
    assert house.engine.events == [] and house.play.rows() == []
    assert house.play.view_for("panel:hall") == {"on": False}


# --- playing now, and who may see it ----------------------------------------------------


def test_playing_now_and_who_may_see_it(house) -> None:
    house.states.set("media_player.ps5", "playing", media_title="Astro Bot")
    house.states.set("sensor.pc_plug_power", "150")
    house.states.set("sensor.steam_sam", "online", game="Stardew Valley")
    house.play.look()
    rows = house.play.view_for("panel:hall")["playing"]
    assert [(r["name"], r["game"], r["person_name"]) for r in rows] == [
        ("PS5", "Astro Bot", "Robin"), ("Gaming PC", "Stardew Valley", "Sam")]
    assert rows[0]["since"].endswith("Z")
    perms = house.ctx.permissions
    perms.profiles["panel:hall"] = "guest"
    assert house.play.view_for("panel:hall") == {"on": True, "playing": []}
    perms.profiles["panel:hall"] = "kid"
    kid = house.play.view_for("panel:hall")["playing"]
    assert [r["game"] for r in kid] == ["Astro Bot", "Stardew Valley"]
    assert all(r["person"] == "" and r["person_name"] == "" for r in kid)
    # A kid on their own phone: their own play only.
    own = house.play.view_for("user:u2", only=SAM)["playing"]
    assert [r["person_name"] for r in own] == ["Sam"]


def test_the_screens_are_told_when_playing_now_changes(house) -> None:
    house.ctx.permissions.profiles["panel:hall"] = "guest"
    house.states.set("media_player.ps5", "playing", media_title="Astro Bot")
    house.play.look()
    sent = house.ctx.directives.sent
    assert {d["key"]: d["playing"] for d in sent} == {
        "hall": {"on": True, "playing": []},
        "viewer:u1": {"on": True, "playing": house.play.rows()},
    }
    house.play.look()
    assert len(sent) == 2  # nothing changed: nothing sent


# --- game mode on a TV ------------------------------------------------------------------


def _den(house) -> None:
    house.tvs[0] = tv(lights=["light.den_lamp", "light.den_ceiling", "light.den_strip"],
                      brightness=20, input="select.hdmi_switch", input_option="HDMI 3")
    house.states.set("light.den_lamp", "on", brightness=200, color_mode="color_temp",
                     color_temp_kelvin=2700)
    house.states.set("light.den_ceiling", "off")
    house.states.set("light.den_strip", "on", brightness=128, color_mode="hs",
                     hs_color=[30, 80])
    house.states.set("select.hdmi_switch", "HDMI 1")


async def test_the_scene_comes_on_and_is_put_back_as_it_was(house) -> None:
    _den(house)
    house.states.set("media_player.ps5", "playing", media_title="Astro Bot")
    house.play.look()
    await settle()
    made = {(c[0], c[1], c[3]): c[2] for c in house.calls}
    assert made == {
        ("light", "turn_on", "light.den_lamp"): {"brightness_pct": 20},
        ("light", "turn_on", "light.den_strip"): {"brightness_pct": 20},
        ("select", "select_option", "select.hdmi_switch"): {"option": "HDMI 3"},
    }  # the ceiling was off: left off
    assert all(c[4] == "game_mode" for c in house.calls)
    assert house.play.tv_view(house.tvs[0])["game_mode"]["lights"] == [
        "light.den_lamp", "light.den_strip"]
    # What Home Assistant says after: dimmed, the switch on the console.
    house.states.set("light.den_lamp", "on", brightness=51, color_mode="color_temp",
                     color_temp_kelvin=2700)
    house.states.set("light.den_strip", "on", brightness=51, color_mode="hs", hs_color=[30, 80])
    house.states.set("select.hdmi_switch", "HDMI 3")
    house.calls.clear()
    house.states.set("media_player.ps5", "off")
    later(house, 1)
    later(house, STOP_GRACE_SECONDS)
    await settle()
    back = {(c[0], c[1], c[3]): c[2] for c in house.calls}
    assert back == {
        ("light", "turn_on", "light.den_lamp"): {"brightness": 200, "color_temp_kelvin": 2700},
        ("light", "turn_on", "light.den_strip"): {"brightness": 128, "hs_color": [30, 80]},
        ("select", "select_option", "select.hdmi_switch"): {"option": "HDMI 1"},
    }
    assert house.play.active("den-tv") is None


async def test_what_somebody_changed_mid_game_is_left_as_they_set_it(house) -> None:
    _den(house)
    house.states.set("media_player.ps5", "playing")
    house.play.look()
    await settle()
    house.states.set("light.den_lamp", "on", brightness=255, color_mode="color_temp",
                     color_temp_kelvin=4000)  # turned up by hand
    house.states.set("light.den_strip", "on", brightness=52, color_mode="hs", hs_color=[30, 80])
    house.states.set("select.hdmi_switch", "HDMI 2")  # moved to the cable box
    house.calls.clear()
    house.states.set("media_player.ps5", "off")
    later(house, 1)
    later(house, STOP_GRACE_SECONDS)
    await settle()
    assert [(c[1], c[3]) for c in house.calls] == [("turn_on", "light.den_strip")]


async def test_a_scene_kept_across_a_restart_is_still_put_back(house) -> None:
    _den(house)
    house.states.set("media_player.ps5", "playing")
    house.play.look()
    await settle()
    assert "den-tv" in house.play._col.get(SCENES_ID)["scenes"]  # noqa: SLF001
    house.states.set("light.den_lamp", "on", brightness=51)
    house.states.set("light.den_strip", "on", brightness=51)
    house.states.set("select.hdmi_switch", "HDMI 3")
    house.states.set("media_player.ps5", "off")
    # A new server: the console is off now. Not undone before its consoles were read...
    again = GamePlay(house.ctx, clock=house.tick, wall=lambda: 1_767_000_100.0,
                     tvs=lambda: house.tvs, feature=lambda: True)
    house.calls.clear()
    again.look()
    await settle()
    assert house.calls == [] and again.active("den-tv") is not None
    # ...and then put back from what the old one kept.
    house.tick.at += STOP_GRACE_SECONDS
    again.look()
    await settle()
    assert ("select", "select_option", {"option": "HDMI 1"}, "select.hdmi_switch",
            "game_mode") in house.calls
    assert again.active("den-tv") is None


async def test_a_tv_s_game_mode_is_for_its_room_or_the_consoles_it_names(house) -> None:
    house.tvs[0] = tv(lights=["light.den_lamp"])
    house.tvs.append(tv("office-tv", "office", lights=["light.office"], consoles=["ps5"]))
    house.states.set("light.den_lamp", "on", brightness=200)
    house.states.set("light.office", "on", brightness=200)
    house.states.set("sensor.pc_plug_power", "150")  # the office's own console
    house.play.look()
    await settle()
    assert house.calls == []  # the office TV is for the PS5 only
    house.states.set("media_player.ps5", "on")
    later(house, 1)
    await settle()
    assert {c[3] for c in house.calls} == {"light.den_lamp", "light.office"}
    assert house.play.active("office-tv") is not None


async def test_switching_the_feature_off_undoes_the_scene(house) -> None:
    _den(house)
    house.states.set("media_player.ps5", "playing")
    house.play.look()
    await settle()
    house.states.set("light.den_lamp", "on", brightness=51)
    house.switch["on"] = False
    house.calls.clear()
    house.play.look()
    await settle()
    assert ("light", "turn_on", {"brightness": 200, "color_temp_kelvin": 2700},
            "light.den_lamp", "game_mode") in house.calls
    assert house.play.active("den-tv") is None


# --- alerts held off the TV --------------------------------------------------------------


def _chip(key: str, **data) -> dict:
    return {"type": "command", "id": key, "action": "show_alert",
            "data": {"key": key, "kind": "info", "title": key, **data}}


async def test_alerts_that_can_wait_are_held_until_the_game_stops(house) -> None:
    house.tvs[0] = tv()
    assert house.play.hold("den-tv", _chip("laundry")) is False  # no game yet
    house.states.set("media_player.ps5", "playing")
    house.play.look()
    assert house.play.hold("den-tv", _chip("laundry", kind="laundry")) is True
    assert house.play.hold("den-tv", _chip("timer", seconds=30)) is True
    assert house.play.hold("den-tv", _chip("dryer")) is True
    assert house.play.hold("den-tv", _chip("door", kind="doorbell")) is False
    assert house.play.hold("den-tv", _chip("leak", severity="critical")) is False
    # Console time's "5 min left, save the game soon" is about this very game (#367).
    assert house.play.hold("den-tv", _chip("console-time-ps5", kind="console_time",
                                           severity="warn")) is False
    assert house.play.hold("other-tv", _chip("laundry")) is False
    clear = {"type": "command", "action": "clear_alert", "data": {"key": "dryer"}}
    assert house.play.hold("den-tv", clear) is False
    assert house.play.held("den-tv") == 2
    house.states.set("media_player.ps5", "off")
    later(house, 1)
    later(house, STOP_GRACE_SECONDS)  # the timer's 30 seconds are long gone
    await settle()
    assert [m["data"]["key"] for _, m in house.sent] == ["laundry"]
    assert house.play.held("den-tv") == 0


async def test_holding_can_be_turned_off_for_a_tv(house) -> None:
    house.tvs[0] = tv(hold_alerts=False)
    house.states.set("media_player.ps5", "playing")
    house.play.look()
    assert house.play.hold("den-tv", _chip("laundry")) is False


async def test_the_hub_keeps_back_what_it_is_told_to_hold(monkeypatch) -> None:
    from homeframe.tv import store as db
    from homeframe.tv.pubsub import Hub

    hub = Hub()
    monkeypatch.setattr(db, "q", lambda sql, *a: [{"id": "den-tv", "room": "den"},
                                                   {"id": "hall-tv", "room": "hall"}])
    sent: list[str] = []

    async def send(tv_id, message):
        sent.append(tv_id)
        return True

    hub.send = send  # type: ignore[method-assign]
    told: list[tuple] = []
    hub.after_command = lambda tv_id, message, delivered: told.append((tv_id, delivered))
    hub.hold = lambda tv_id, message: tv_id == "den-tv"
    assert await hub.broadcast(_chip("laundry")) == ["hall-tv"]
    assert sent == ["hall-tv"] and told == [("hall-tv", True)]


# --- the rules engine ------------------------------------------------------------------


class _Panels:
    def list_rooms(self):
        return []

    def get(self, _id):
        return None

    def get_room(self, _id):
        return None

    def list(self):
        return [SimpleNamespace(id="hall")]


class _Outputs:
    def __init__(self) -> None:
        self.alerts: list[dict] = []

    def alert(self, key, **kw):
        self.alerts.append({"key": key, **kw})
        return ["all"]

    def note(self, message, rooms, hours):
        self.alerts.append({"note": message})


def _rule(rule_id: str, trigger: dict, action: dict) -> ContextRule:
    return ContextRule.model_validate({"id": rule_id, "name": rule_id, "trigger": trigger,
                                       "action": action, "cooldown": 0})


async def test_game_rules_fire_on_their_console_and_game_with_its_words() -> None:
    states = FakeStates()
    services = FakeServices(states)
    engine = RuleEngine(states, _Panels(), SimpleNamespace(), service_caller=services)
    outputs = _Outputs()
    engine.attach_outputs(outputs)
    engine._rules = [  # noqa: SLF001
        _rule("any", {"type": "game_started"},
              {"type": "house_alert", "title": "{person} is playing {game} on the {console}"}),
        _rule("minecraft", {"type": "game_started", "console": "ps5", "game": "minecraft"},
              {"type": "call_service", "service": "script.minecraft_lights",
               "service_data": {"level": 3}}),
        _rule("stop", {"type": "game_stopped", "console": "xbox"},
              {"type": "note", "message": "{console} is free"}),
    ]
    fired = engine.game_event("game_started", console="ps5", console_name="PS5",
                              game="Minecraft Legends", person="Robin", room="den")
    await settle()
    assert fired == 2
    assert outputs.alerts[0]["title"] == "Robin is playing Minecraft Legends on the PS5"
    assert services.calls == [("script", "minecraft_lights", {
        "console": "PS5", "console_id": "ps5", "game": "Minecraft Legends", "person": "Robin",
        "room": "den", "level": 3}, None, "rule:minecraft")]
    assert engine.game_event("game_started", console="xbox", game="Halo") == 1
    assert engine.game_event("game_stopped", console="ps5", game="Halo") == 0
    assert engine.game_event("game_paused", console="ps5") == 0
    # A game trigger is no entity trigger: it watches nothing.
    assert all(not r.watched_entities for r in engine._rules)  # noqa: SLF001
