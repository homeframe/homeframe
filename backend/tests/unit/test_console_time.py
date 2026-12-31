"""Console time (#341, consoles/): a console's play counted against a kid's
console minutes, the heads-up in its room, and the optional plug turned off
at the end. A made-up family: Alex (a grown-up), Robin and Sam (kid
profiles). Both clocks are injected; nothing waits.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from homeframe.allowance.model import Allowance
from homeframe.allowance.service import AllowanceService
from homeframe.chores.model import Reward, RewardGrant
from homeframe.chores.service import ChoreService
from homeframe.consoles.model import LOST_GRACE_SECONDS, Console, ConsoleSetup
from homeframe.consoles.service import ALERT_PREFIX, GRACE_SECONDS, ConsoleTime
from homeframe.models.person import Person
from homeframe.storage.json_store import JsonStore
from homeframe.storage.people import PeopleStore

ROBIN = "local_robin"
SAM = "local_sam"


class Clock:
    def __init__(self, at: datetime) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at


class Tick:
    def __init__(self) -> None:
        self.at = 1000.0

    def __call__(self) -> float:
        return self.at


class FakeStates:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, entity_id: str):
        value = self.values.get(entity_id)
        return {"entity_id": entity_id, "state": value} if value is not None else None

    def get_many(self, ids):
        return {}


class FakeHouse:
    def __init__(self) -> None:
        self.alerts: dict[str, dict] = {}
        self.raised: list[dict] = []

    def raise_alert(self, **kw):
        self.alerts[kw["key"]] = kw
        self.raised.append(kw)

    async def dismiss(self, key: str, *, caller: str) -> bool:
        return self.alerts.pop(key, None) is not None


class FakeServices:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    async def call(self, domain, service, *, service_data=None, target=None, caller=""):
        self.calls.append((domain, service, target or {}, service_data or {}, caller))
        return SimpleNamespace(ok=True, error=None)


@pytest.fixture
def house(tmp_path: Path):
    store = JsonStore(tmp_path / "store")
    people = PeopleStore(store, tmp_path / "people")
    people.save(Person(id=ROBIN, entity_id="", display_name="Robin", kid=True))
    people.save(Person(id=SAM, entity_id="", display_name="Sam", kid=True))
    ctx = SimpleNamespace(
        store=store, people=people,
        registry=SimpleNamespace(snapshot=SimpleNamespace(entities={
            "person.alex": SimpleNamespace(domain="person", disabled=False, name="Alex")})),
        states=FakeStates(), ha=SimpleNamespace(is_connected=False), mqtt=None,
        house=FakeHouse(), services=FakeServices(), audit=None,
    )
    # Wednesday 4 November 2026, 16:00.
    clock = Clock(datetime(2026, 11, 4, 16, 0).astimezone())
    chores = ChoreService(ctx, clock=clock)
    chores._fire = lambda event, data: None  # noqa: SLF001
    ledger = AllowanceService(ctx, clock=clock)
    ctx._chores, ctx._allowance = chores, ledger  # noqa: SLF001
    tick = Tick()
    consoles = ConsoleTime(ctx, clock=tick)
    ctx._console_time = consoles  # noqa: SLF001
    return SimpleNamespace(ctx=ctx, chores=chores, ledger=ledger, consoles=consoles, tick=tick,
                           states=ctx.states, alerts=ctx.house, services=ctx.services)


def ps5(**kw) -> Console:
    return Console(**{"id": "ps5", "name": "PS5", "entity_id": "media_player.ps5",
                      "room": "den", "player": ROBIN, **kw})


def minutes(person: str = ROBIN, daily: int = 30, **kw) -> Allowance:
    return Allowance(person=person, kind="console", daily_minutes=daily, **kw)


def play(house, seconds: float) -> None:
    house.tick.at += seconds
    house.consoles.look()


async def settle() -> None:
    for _ in range(3):
        await asyncio.sleep(0)


# --- the model -----------------------------------------------------------------


def test_what_on_means_for_each_kind_of_entity() -> None:
    player = ps5()
    assert [player.in_use(s) for s in ("playing", "on", "idle", "standby", "off",
                                       "unavailable", "")] == [True, True, True, False, False,
                                                               False, False]
    plug = ps5(entity_id="sensor.ps5_plug_power")
    # A console in rest mode draws a few watts: 20 W and up is playing, unless set.
    assert [plug.in_use(s) for s in ("3.1", "19.9", "20", "180", "unknown")] == [
        False, False, True, True, False]
    assert ps5(entity_id="sensor.ps5_plug_power", watts=60).in_use("45") is False
    switch = ps5(entity_id="switch.xbox_plug")
    assert (switch.in_use("on"), switch.in_use("off")) == (True, False)


def test_what_each_consoles_integration_says_at_rest_and_awake() -> None:
    # #367, from the integrations' own code: PlayStation Network says "off" at rest,
    # "on" at the menu, "playing" in a game; Xbox "off" asleep or updating,
    # "unknown" when it can't tell, "on", "playing" or "paused" awake.
    psn, xbox = ps5(), ps5(entity_id="media_player.xbox")
    assert [psn.in_use(s) for s in ("off", "on", "playing")] == [False, True, True]
    assert [xbox.in_use(s) for s in ("off", "unknown", "on", "playing", "paused")] == [
        False, False, True, True, True]
    # The PS5 MQTT bridge, as the house's PS5 said it in December 2026: its activity
    # sensor "none" in rest mode, "idle" at the menu, "playing" in a game; its power
    # switch "off" and "on".
    activity = ps5(entity_id="sensor.ps5_activity")
    assert [activity.in_use(s) for s in ("none", "idle", "playing", "unavailable", "")] == [
        False, True, True, False, False]
    power = ps5(entity_id="switch.ps5_power")
    assert (power.in_use("off"), power.in_use("on")) == (False, True)
    # Home Assistant losing the bridge is no news, not rest.
    assert [activity.lost(s) for s in ("unavailable", "unknown", "none", "")] == [
        True, True, False, False]


def test_the_action_names_a_plug_a_player_or_a_script() -> None:
    assert ps5(action="none", action_entity="switch.x").action_entity == ""
    assert ps5(action="turn_off", action_entity="switch.ps5_plug").action == "turn_off"
    assert ps5(action="turn_off", action_entity="media_player.xbox").action == "turn_off"
    assert ps5(action="script", action_entity="script.console_bedtime").action == "script"
    for bad in ({"action": "turn_off", "action_entity": "light.den"},
                {"action": "turn_off", "action_entity": ""},
                {"action": "script", "action_entity": "switch.ps5_plug"}):
        with pytest.raises(ValueError):
            ps5(**bad)
    with pytest.raises(ValueError):
        ps5(entity_id="light.den")
    with pytest.raises(ValueError):
        ConsoleSetup(consoles=[ps5(), ps5()])


# --- counting --------------------------------------------------------------------


def test_play_counts_against_the_default_player_while_it_is_on(house) -> None:
    house.ledger.save_rule(minutes(daily=60))
    house.consoles.save(ConsoleSetup(consoles=[ps5()]))
    house.states.values["media_player.ps5"] = "standby"
    play(house, 600)
    assert house.ledger.state(ROBIN, "console")["used_s"] == 0
    house.states.values["media_player.ps5"] = "playing"
    house.consoles.look()
    play(house, 600)
    assert house.ledger.state(ROBIN, "console")["used_s"] == 600
    assert house.consoles.chart()[0] == {"id": "ps5", "name": "PS5", "on": True,
                                         "player": ROBIN, "player_name": "Robin"}
    # Off: what was played up to then counts, and nothing after.
    house.tick.at += 90
    house.states.values["media_player.ps5"] = "standby"
    house.consoles.note(ps5(), "standby")
    play(house, 600)
    assert house.ledger.state(ROBIN, "console")["used_s"] == 690


def test_a_bridge_that_drops_for_minutes_is_no_news(house) -> None:
    # #367: the house's PS5 bridge went "unavailable" for 1.5 to 3 minutes at a
    # time, four times in a quarter of an hour, with the PS5 on all along.
    house.ledger.save_rule(minutes(daily=60))
    house.ledger.save_rule(minutes(SAM, daily=60))
    house.consoles.save(ConsoleSetup(consoles=[ps5()]))
    house.states.values["media_player.ps5"] = "playing"
    house.consoles.look()
    house.consoles.set_player("ps5", SAM)
    play(house, 300)
    house.states.values["media_player.ps5"] = "unavailable"
    play(house, 15)
    play(house, 150)
    house.states.values["media_player.ps5"] = "playing"
    play(house, 15)
    # All of it counted, for Sam, who is still the one playing.
    assert house.ledger.state(SAM, "console")["used_s"] == 480
    assert house.consoles.chart()[0]["player"] == SAM
    # Too long without news: off since it stopped, the time after not counted.
    house.states.values["media_player.ps5"] = "unknown"
    play(house, 15)
    play(house, LOST_GRACE_SECONDS)
    assert house.ledger.state(SAM, "console")["used_s"] == 495
    assert house.consoles.chart()[0] == {"id": "ps5", "name": "PS5", "on": False,
                                         "player": ROBIN, "player_name": "Robin"}
    house.states.values["media_player.ps5"] = "playing"
    play(house, 15)
    play(house, 60)
    assert house.ledger.state(ROBIN, "console")["used_s"] == 60


def test_a_kid_picked_on_the_chart_plays_until_it_goes_off(house) -> None:
    house.ledger.save_rule(minutes(daily=60))
    house.ledger.save_rule(minutes(SAM, daily=60))
    house.consoles.save(ConsoleSetup(consoles=[ps5()]))
    house.states.values["media_player.ps5"] = "on"
    house.consoles.look()
    house.tick.at += 300
    # Robin's five minutes are counted before Sam takes over.
    assert house.consoles.set_player("ps5", SAM)["player_name"] == "Sam"
    play(house, 120)
    assert house.ledger.state(ROBIN, "console")["used_s"] == 300
    assert house.ledger.state(SAM, "console")["used_s"] == 120
    house.states.values["media_player.ps5"] = "off"
    house.consoles.look()
    # The next game starts with the default player again.
    assert house.consoles.chart()[0]["player"] == ROBIN


def test_a_grown_up_or_nobody_playing_counts_nothing(house) -> None:
    house.ledger.save_rule(minutes(daily=60))
    house.consoles.save(ConsoleSetup(consoles=[ps5(player="")]))
    house.states.values["media_player.ps5"] = "on"
    house.consoles.look()
    play(house, 600)
    house.consoles.set_player("ps5", "person_alex")
    play(house, 600)
    assert house.ledger.state(ROBIN, "console")["used_s"] == 0
    assert house.alerts.raised == []


# --- the heads-up and the end -------------------------------------------------


async def test_heads_up_then_time_up_in_the_room_and_nothing_turned_off(house) -> None:
    house.consoles._loop = asyncio.get_running_loop()  # noqa: SLF001
    house.ledger.save_rule(minutes(daily=30))
    house.consoles.save(ConsoleSetup(consoles=[ps5()]))
    house.states.values["media_player.ps5"] = "playing"
    house.consoles.look()
    play(house, 24 * 60)
    assert house.alerts.raised == []
    play(house, 60)  # 5 min left: the heads-up, once
    play(house, 30)
    warn = house.alerts.alerts[ALERT_PREFIX + "ps5"]
    assert (warn["title"], warn["rooms"], warn["severity"]) == (
        "Robin: 5 min of console time left", ["den"], "warn")
    assert "Save the game soon" in warn["message"]
    assert len(house.alerts.raised) == 1
    play(house, 5 * 60)
    up = house.alerts.alerts[ALERT_PREFIX + "ps5"]
    assert up["title"] == "Robin: console time is up"
    assert up["message"] == "Time to save and stop playing the PS5."
    play(house, GRACE_SECONDS * 3)
    await settle()
    # Off by default: no plug, no player, no script.
    assert house.services.calls == []


async def test_the_plug_goes_off_a_minute_after_time_is_up_and_once(house) -> None:
    house.consoles._loop = asyncio.get_running_loop()  # noqa: SLF001
    house.ledger.save_rule(minutes(daily=10))
    console = ps5(entity_id="sensor.ps5_plug_power", action="turn_off",
                  action_entity="switch.ps5_plug")
    house.consoles.save(ConsoleSetup(consoles=[console]))
    house.states.values["sensor.ps5_plug_power"] = "140"
    house.consoles.look()
    play(house, 10 * 60)
    assert house.alerts.alerts[ALERT_PREFIX + "ps5"]["message"] == (
        "Save now. The PS5 turns off in a minute.")
    play(house, 30)
    await settle()
    assert house.services.calls == []
    play(house, 31)
    play(house, 60)
    await settle()
    assert house.services.calls == [
        ("switch", "turn_off", {"entity_id": "switch.ps5_plug"}, {}, "console_time")]


async def test_a_reward_s_minutes_take_the_alert_down_and_arm_it_again(house) -> None:
    house.consoles._loop = asyncio.get_running_loop()  # noqa: SLF001
    house.ledger.save_rule(minutes(daily=10))
    house.consoles.save(ConsoleSetup(consoles=[ps5(action="script",
                                                   action_entity="script.console_off")]))
    house.states.values["media_player.ps5"] = "playing"
    house.consoles.look()
    play(house, 10 * 60)
    assert ALERT_PREFIX + "ps5" in house.alerts.alerts
    house.ledger.grant(ROBIN, "console", 20, source="reward", by="panel:hall", ref="r1",
                       label="20 min of console")
    house.consoles.look()
    await settle()
    assert house.alerts.alerts == {}
    play(house, 20 * 60)
    play(house, GRACE_SECONDS + 1)
    await settle()
    assert house.services.calls == [
        ("script", "console_off", {}, {"console": "ps5", "person": ROBIN}, "console_time")]


def test_chores_first_says_so_when_the_console_goes_on(house) -> None:
    from homeframe.chores.model import Chore, ChoreSetup

    house.chores.save_setup(ChoreSetup(chores=[Chore(id="bed", name="Make the bed",
                                                     assignee=ROBIN)]))
    house.ledger.save_rule(minutes(daily=60, chores_first=True))
    house.consoles.save(ConsoleSetup(consoles=[ps5()]))
    house.states.values["media_player.ps5"] = "on"
    house.consoles.look()
    assert house.alerts.alerts[ALERT_PREFIX + "ps5"]["title"] == (
        "Robin: chores first, then the PS5")


def test_a_reward_can_grant_console_minutes(house) -> None:
    house.ledger.save_rule(minutes(daily=30))
    reward = Reward(id="extra", name="20 min on the PS5", cost=5,
                    grants=RewardGrant(kind="console", minutes=20))
    assert reward.grants.kind == "console"
    house.ledger.grant(ROBIN, "console", reward.grants.minutes, source="reward", by="t",
                       ref=reward.id, label=reward.name)
    assert house.ledger.state(ROBIN, "console")["allowed"] == 50


def test_the_chart_lists_the_consoles(house) -> None:
    house.consoles.save(ConsoleSetup(consoles=[ps5()]))
    assert house.chores.today()["consoles"][0]["name"] == "PS5"


# --- #367: bedtime, the console's own limit, picks kept, midnight, two at once --------


def xbox(**kw) -> Console:
    return Console(**{"id": "xbox", "name": "Xbox", "entity_id": "media_player.xbox",
                      "room": "den", "player": ROBIN, **kw})


async def test_bedtime_gives_the_heads_up_then_bedtime_then_the_plug(house) -> None:
    house.consoles._loop = asyncio.get_running_loop()  # noqa: SLF001
    house.ledger.save_rule(minutes(daily=120, bedtime="16:20"))
    house.consoles.save(ConsoleSetup(consoles=[ps5(action="turn_off",
                                                   action_entity="switch.ps5_plug")]))
    house.states.values["media_player.ps5"] = "playing"
    clock = house.ledger._clock  # noqa: SLF001
    house.consoles.look()
    clock.at = clock.at.replace(minute=15)
    play(house, 30)
    assert house.alerts.alerts[ALERT_PREFIX + "ps5"]["title"] == (
        "Robin: 5 min of console time left")
    clock.at = clock.at.replace(minute=20)
    play(house, 30)
    up = house.alerts.alerts[ALERT_PREFIX + "ps5"]
    assert up["title"] == "Robin: bedtime, console time is over"
    assert up["message"] == "Save now. The PS5 turns off in a minute."
    play(house, GRACE_SECONDS + 1)
    await settle()
    assert house.services.calls == [
        ("switch", "turn_off", {"entity_id": "switch.ps5_plug"}, {}, "console_time")]


def test_bedtime_is_said_in_each_language() -> None:
    from homeframe.eink.words import WORDS, phrase

    assert phrase("de-DE", "console_bedtime", person="Robin") == (
        "Robin: Schlafenszeit, die Konsolenzeit ist um")
    for table in WORDS.values():
        assert "{console}" in table["console_bedtime_say"]


def test_the_action_may_be_a_remote_or_the_consoles_own_limit() -> None:
    assert ps5(action="turn_off", action_entity="remote.xbox").action == "turn_off"
    assert ps5(action="limit", action_entity="number.switch_max_screentime_today").action == (
        "limit")
    with pytest.raises(ValueError):
        ps5(action="limit", action_entity="switch.switch_suspend_software")


async def test_the_switchs_own_limit_goes_to_0_and_back_when_time_is_added(house) -> None:
    house.consoles._loop = asyncio.get_running_loop()  # noqa: SLF001
    limit = "number.switch_max_screentime_today"
    house.ledger.save_rule(minutes(daily=10))
    house.consoles.save(ConsoleSetup(consoles=[ps5(
        id="switch", name="Switch", entity_id="switch.switch_plug", action="limit",
        action_entity=limit)]))
    house.states.values["switch.switch_plug"] = "on"
    house.states.values[limit] = "120"
    house.consoles.look()
    play(house, 10 * 60)
    play(house, GRACE_SECONDS + 1)
    await settle()
    assert house.services.calls == [
        ("number", "set_value", {"entity_id": limit}, {"value": 0}, "console_time")]
    house.states.values[limit] = "0"
    house.ledger.grant(ROBIN, "console", 15, source="override", by="panel:hall",
                       approved_by="alex")
    house.consoles.look()
    await settle()
    assert house.services.calls[-1] == (
        "number", "set_value", {"entity_id": limit}, {"value": 120.0}, "console_time")


def test_a_pick_is_kept_over_a_restart_for_that_day(house) -> None:
    house.ledger.save_rule(minutes(SAM, daily=60))
    house.consoles.save(ConsoleSetup(consoles=[ps5()]))
    house.consoles.set_player("ps5", SAM)
    again = ConsoleTime(house.ctx, clock=house.tick)
    assert again.chart()[0]["player"] == SAM
    # Another day: the pick was the day before's game.
    house.ledger._clock.at += timedelta(days=1)  # noqa: SLF001
    assert ConsoleTime(house.ctx, clock=house.tick).chart()[0]["player"] == ROBIN
    # Off: the pick ends, and a restart doesn't bring it back.
    house.ledger._clock.at -= timedelta(days=1)  # noqa: SLF001
    house.states.values["media_player.ps5"] = "on"
    again.look()
    house.states.values["media_player.ps5"] = "off"
    again.look()
    assert ConsoleTime(house.ctx, clock=house.tick).chart()[0]["player"] == ROBIN


def test_a_game_over_midnight_splits_between_the_days(house) -> None:
    clock = house.ledger._clock  # noqa: SLF001
    clock.at = clock.at.replace(hour=23, minute=55)
    house.ledger.save_rule(minutes(daily=60))
    house.consoles.save(ConsoleSetup(consoles=[ps5()]))
    house.states.values["media_player.ps5"] = "on"
    house.consoles.look()
    clock.at += timedelta(minutes=10)
    play(house, 600)
    days = house.ledger.store.days()
    assert days["2026-11-04"][ROBIN]["console"]["used"] == 300
    assert days["2026-11-05"][ROBIN]["console"]["used"] == 300


def test_one_kid_on_two_consoles_counts_once_two_kids_each(house) -> None:
    house.ledger.save_rule(minutes(daily=60))
    house.ledger.save_rule(minutes(SAM, daily=60))
    house.consoles.save(ConsoleSetup(consoles=[ps5(), xbox()]))
    house.states.values["media_player.ps5"] = "on"
    house.consoles.look()
    play(house, 120)
    house.states.values["media_player.xbox"] = "on"
    house.consoles.look()
    play(house, 300)
    # Robin played 7 minutes, two of them on one console and five on both.
    assert house.ledger.state(ROBIN, "console")["used_s"] == 420
    house.consoles.set_player("xbox", SAM)
    play(house, 300)
    assert house.ledger.state(ROBIN, "console")["used_s"] == 720
    assert house.ledger.state(SAM, "console")["used_s"] == 300


async def test_the_switchs_own_limit_comes_back_after_a_restart(house) -> None:
    house.consoles._loop = asyncio.get_running_loop()  # noqa: SLF001
    limit = "number.switch_max_screentime_today"
    house.ledger.save_rule(minutes(daily=10))
    setup = ConsoleSetup(consoles=[ps5(id="switch", name="Switch", entity_id="switch.switch_plug",
                                       action="limit", action_entity=limit)])
    house.consoles.save(setup)
    house.states.values["switch.switch_plug"] = "on"
    house.states.values[limit] = "90"
    house.consoles.look()
    play(house, 10 * 60)
    play(house, GRACE_SECONDS + 1)
    await settle()
    house.states.values[limit] = "0"
    # A restart: the new service still knows the 90, and a second time up keeps it.
    again = ConsoleTime(house.ctx, clock=house.tick)
    again._loop = asyncio.get_running_loop()  # noqa: SLF001
    house.ctx._console_time = again  # noqa: SLF001
    again.look()
    house.tick.at += GRACE_SECONDS + 1
    again.look()
    await settle()
    house.ledger.grant(ROBIN, "console", 15, source="override", by="panel:hall",
                       approved_by="alex")
    again.look()
    await settle()
    assert house.services.calls[-1] == (
        "number", "set_value", {"entity_id": limit}, {"value": 90.0}, "console_time")
    # Once put back, it's gone from the store.
    assert ConsoleTime(house.ctx, clock=house.tick)._limits == {}  # noqa: SLF001


def test_another_days_kept_limit_is_dropped(house) -> None:
    from homeframe.consoles.service import LIMITS_ID

    house.consoles._col.put(LIMITS_ID, {"day": "2026-11-03", "values": {"switch": "90"}})  # noqa: SLF001
    assert ConsoleTime(house.ctx, clock=house.tick)._limits == {}  # noqa: SLF001
    house.consoles._col.put(LIMITS_ID, {"day": "2026-11-04", "values": {"switch": "90"}})  # noqa: SLF001
    kept = ConsoleTime(house.ctx, clock=house.tick)
    assert kept._limits == {"switch": "90"}  # noqa: SLF001
    house.ledger._clock.at += timedelta(days=1)  # noqa: SLF001
    assert kept._fresh_limits() is False  # noqa: SLF001
    assert kept._limits == {}  # noqa: SLF001
