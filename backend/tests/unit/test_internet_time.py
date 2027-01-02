"""Internet time (#345, internet/): a kid's devices counted against their
internet minutes, the heads-up on their phone, and the devices paused at the
router (through Home Assistant's service calls, a stand-in here) when the
time is up, at bedtime, while chores come first, or when a grown-up pauses
them. A made-up family: Robin and Sam (kid profiles). Both clocks are
injected; nothing waits, and no real device is ever switched.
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
from homeframe.features.gates import RECORD_ID
from homeframe.ha.config import CONFIG_COLLECTION, HA_SCHEMA_VERSION
from homeframe.internet import routers
from homeframe.internet.model import InternetSetup, NetDevice
from homeframe.internet.service import (
    BLOCKED_ID,
    GRACE_SECONDS,
    RETRY_SECONDS,
    InternetError,
    InternetTime,
)
from homeframe.models.person import Person
from homeframe.storage.json_store import JsonStore
from homeframe.storage.people import PeopleStore

# Robin is a Home Assistant person with the app (their phone gets the heads-up).
ROBIN = "person_robin"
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


class FakeServices:
    """Home Assistant's service calls, recorded: nothing reaches a router."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.fail = False

    async def call(self, domain, service, *, service_data=None, target=None, caller=""):
        self.calls.append((domain, service, (target or {}).get("entity_id"), service_data or {},
                           caller))
        return SimpleNamespace(ok=not self.fail, error="unreachable" if self.fail else None)


class FakeMessages:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    def has_phone(self, entity_id: str) -> bool:
        return True

    def send(self, **kw):
        self.sent.append(kw)


def switch_on(ctx, on: bool = True) -> None:
    ctx.store.collection(CONFIG_COLLECTION, current_version=HA_SCHEMA_VERSION).put(
        RECORD_ID, {"enabled": {"internet_time": on}, "migrated": "test"})


@pytest.fixture
def house(tmp_path: Path, monkeypatch):
    store = JsonStore(tmp_path / "store")
    people = PeopleStore(store, tmp_path / "people")
    people.save(Person(id=ROBIN, entity_id="person.robin", display_name="Robin", kid=True))
    people.save(Person(id=SAM, entity_id="", display_name="Sam", kid=True))
    ctx = SimpleNamespace(
        store=store, people=people,
        registry=SimpleNamespace(snapshot=SimpleNamespace(entities={
            "person.robin": SimpleNamespace(domain="person", disabled=False, name="Robin")})),
        states=FakeStates(), ha=SimpleNamespace(is_connected=False), mqtt=None,
        services=FakeServices(), audit=None,
    )
    messages = FakeMessages()
    monkeypatch.setattr("homeframe.messages.service.messages_of", lambda _ctx: messages)
    # Wednesday 4 November 2026, 16:00.
    clock = Clock(datetime(2026, 11, 4, 16, 0).astimezone())
    chores = ChoreService(ctx, clock=clock)
    chores._fire = lambda event, data: None  # noqa: SLF001
    ledger = AllowanceService(ctx, clock=clock)
    ctx._chores, ctx._allowance = chores, ledger  # noqa: SLF001
    tick = Tick()
    internet = InternetTime(ctx, clock=tick)
    ctx._internet_time = internet  # noqa: SLF001
    switch_on(ctx)
    return SimpleNamespace(ctx=ctx, chores=chores, ledger=ledger, internet=internet, tick=tick,
                           clock=clock, states=ctx.states, services=ctx.services,
                           messages=messages)


def tablet(**kw) -> NetDevice:
    return NetDevice(**{"id": "tablet", "name": "Tablet", "person": ROBIN,
                        "online_entity": "device_tracker.kid_tablet",
                        "block_entity": "switch.kid_tablet", "router": "unifi", **kw})


def minutes(person: str = ROBIN, daily: int = 30, **kw) -> Allowance:
    return Allowance(person=person, kind="internet", daily_minutes=daily, **kw)


def online(house, seconds: float) -> None:
    house.tick.at += seconds
    house.internet.look()


async def started(house) -> None:
    house.internet._loop = asyncio.get_running_loop()  # noqa: SLF001
    house.internet._wake = asyncio.Event()  # noqa: SLF001


async def settle() -> None:
    for _ in range(3):
        await asyncio.sleep(0)


def switches(house) -> list[tuple[str, str | None]]:
    return [(service, entity) for _domain, service, entity, _data, _caller in house.services.calls]


# --- the model -----------------------------------------------------------------


def test_what_online_and_blocked_mean_for_each_kind_of_entity() -> None:
    device = tablet()
    assert [device.online(s) for s in ("home", "not_home", "away", "unavailable", "")] == [
        True, False, False, False, False]
    rate = tablet(online_entity="sensor.kid_tablet_rx")
    assert [rate.online(s) for s in ("0.05", "0.1", "12", "unknown")] == [False, True, True,
                                                                          False]
    assert tablet(online_entity="sensor.kid_tablet_rx", rate=5).online("4") is False
    assert tablet(online_entity="").online("home") is False
    # UniFi's client switch is on while allowed; a firewall rule's is on while it blocks.
    assert (tablet().blocked_by("off"), tablet().blocked_by("on")) == (True, False)
    rule = tablet(block="on", block_entity="switch.block_kid_tablet")
    assert (rule.blocked_by("on"), rule.blocked_by("unavailable")) == (True, None)


def test_a_device_names_how_it_is_blocked() -> None:
    with pytest.raises(ValueError, match="switch that blocks"):
        tablet(block_entity="")
    with pytest.raises(ValueError, match="script"):
        tablet(block="script", block_entity="switch.kid_tablet")
    with pytest.raises(ValueError, match="device tracker"):
        tablet(online_entity="light.lamp")
    assert tablet(block="none").block_entity == ""
    with pytest.raises(ValueError, match="one device"):
        InternetSetup(devices=[tablet(), tablet(id="laptop", name="Laptop")])


# --- counting --------------------------------------------------------------------


def test_time_online_counts_once_for_all_of_a_kids_devices(house) -> None:
    house.ledger.save_rule(minutes())
    house.internet.save(InternetSetup(devices=[
        tablet(), tablet(id="laptop", name="Laptop", online_entity="device_tracker.kid_laptop",
                         block_entity="switch.kid_laptop")]))
    house.states.values.update({"device_tracker.kid_tablet": "home",
                                "device_tracker.kid_laptop": "home"})
    online(house, 0)
    online(house, 300)
    assert house.ledger.state(ROBIN, "internet")["used_s"] == 300
    assert house.internet.row(ROBIN)["counting"] == ["Tablet", "Laptop"]
    house.states.values.update({"device_tracker.kid_tablet": "not_home",
                                "device_tracker.kid_laptop": "not_home"})
    online(house, 60)
    online(house, 600)
    # Offline time is not counted.
    assert house.ledger.state(ROBIN, "internet")["used_s"] == 360
    assert house.internet.row(ROBIN)["counting"] == []


def test_nothing_is_counted_or_blocked_while_the_feature_is_off(house) -> None:
    switch_on(house.ctx, False)
    house.ledger.save_rule(minutes(daily=0))
    house.internet.save(InternetSetup(devices=[tablet()]))
    house.states.values["device_tracker.kid_tablet"] = "home"
    online(house, 0)
    online(house, GRACE_SECONDS * 3)
    assert house.ledger.state(ROBIN, "internet")["used_s"] == 0
    assert house.services.calls == [] and house.internet.chart() == {}
    with pytest.raises(InternetError):
        house.internet.pause(ROBIN, by="user:admin")


# --- the end ------------------------------------------------------------------------


async def test_time_up_warns_then_blocks_a_minute_later_and_a_reward_lets_it_go(house) -> None:
    await started(house)
    house.ledger.save_rule(minutes(daily=10))
    house.internet.save(InternetSetup(devices=[tablet()]))
    house.states.values.update({"device_tracker.kid_tablet": "home",
                                "switch.kid_tablet": "on"})
    online(house, 0)
    online(house, 6 * 60)
    # Five minutes left: the heads-up on Robin's phone, once.
    assert [m["text"] for m in house.messages.sent] == [
        "Robin: 4 min of internet time left. Wrap up soon. Your internet time ends in 4 min."]
    assert house.messages.sent[0]["sender"] == "Internet time"
    online(house, 4 * 60)
    assert house.messages.sent[-1]["text"] == (
        "Robin: internet time is up. Wrap up now. The internet goes off in a minute.")
    await settle()
    assert house.services.calls == []
    online(house, GRACE_SECONDS)
    await settle()
    # UniFi's client switch off blocks the tablet.
    assert switches(house) == [("turn_off", "switch.kid_tablet")]
    assert house.services.calls[0][4] == "internet_time"
    assert house.internet.row(ROBIN)["blocked"] is True
    house.states.values["switch.kid_tablet"] = "off"
    online(house, 60)
    await settle()
    assert len(house.services.calls) == 1
    # A reward of 20 internet minutes opens it again: the same switch back on.
    reward = Reward(id="online", name="Online time", cost=1,
                    grants=RewardGrant(kind="internet", minutes=20))
    house.ledger.grant(ROBIN, "internet", reward.grants.minutes, source="reward", by="t",
                       ref=reward.id, label=reward.name)
    online(house, 1)
    await settle()
    assert switches(house)[-1] == ("turn_on", "switch.kid_tablet")
    assert house.internet.row(ROBIN)["blocked"] is False


async def test_chores_first_keeps_the_devices_paused_until_they_are_done(house) -> None:
    await started(house)
    house.ledger.save_rule(minutes(chores_first=True))
    house.internet.save(InternetSetup(devices=[tablet(block="on",
                                                      block_entity="switch.block_tablet")]))
    house.ledger._chores_left = lambda person: 2  # noqa: SLF001
    online(house, 0)
    assert house.messages.sent[-1]["text"].startswith("Robin: chores first, then the internet")
    online(house, GRACE_SECONDS)
    await settle()
    # A firewall rule's switch on blocks.
    assert switches(house) == [("turn_on", "switch.block_tablet")]
    house.ledger._chores_left = lambda person: 0  # noqa: SLF001
    online(house, 15)
    await settle()
    assert switches(house)[-1] == ("turn_off", "switch.block_tablet")


async def test_bedtime_lasts_until_the_morning(house) -> None:
    await started(house)
    house.ledger.save_rule(minutes(daily=600, bedtime="20:30", morning="07:00"))
    house.internet.save(InternetSetup(devices=[tablet()]))
    house.clock.at = house.clock.at.replace(hour=20, minute=31)
    online(house, 0)
    online(house, GRACE_SECONDS)
    await settle()
    assert switches(house) == [("turn_off", "switch.kid_tablet")]
    assert "bedtime" in house.messages.sent[-1]["text"]
    # Past midnight it is still bedtime: nothing is let go at 00:00.
    house.clock.at = house.clock.at.replace(hour=0, minute=5) + timedelta(days=1)
    day = house.ledger.state(ROBIN, "internet")
    assert (day["open"], day["bedtime_up"], day["morning"]) == (False, True, "07:00")
    online(house, 15)
    await settle()
    assert len(house.services.calls) == 1
    house.clock.at = house.clock.at.replace(hour=7, minute=0)
    online(house, 15)
    await settle()
    assert switches(house)[-1] == ("turn_on", "switch.kid_tablet")


def test_a_grown_up_s_minutes_after_midnight_open_the_morning(house) -> None:
    house.ledger.save_rule(minutes(daily=60, bedtime="20:30", morning="07:00"))
    house.clock.at = house.clock.at.replace(hour=1, minute=0) + timedelta(days=1)
    assert house.ledger.state(ROBIN, "internet")["open"] is False
    house.ledger.grant(ROBIN, "internet", 15, source="override", by="test")
    day = house.ledger.state(ROBIN, "internet")
    assert day["open"] is True and day["left_s"] == 15 * 60
    # Without a morning, the new day's time opens at midnight, as before (#367).
    house.ledger.save_rule(minutes(person=SAM, daily=60, bedtime="20:30"))
    assert house.ledger.state(SAM, "internet")["open"] is True
    assert Allowance(person=SAM, kind="tv", morning="07:00").morning is None


# --- pausing ----------------------------------------------------------------------


async def test_a_pause_blocks_at_once_and_resuming_lets_it_go(house) -> None:
    await started(house)
    house.internet.save(InternetSetup(devices=[tablet(block="script",
                                                      block_entity="script.kid_internet")]))
    row = house.internet.pause(ROBIN, by="user:admin", minutes=30)
    await settle()
    assert row["paused"] is True and row["until"].startswith("2026-11-04T16:30")
    # A script gets blocked, the device and the kid.
    assert house.services.calls == [("script", "kid_internet", None, {
        "device": "tablet", "person": ROBIN, "blocked": True}, "internet_time")]
    assert house.messages.sent[-1]["text"] == (
        "Robin: the internet is paused. A grown-up paused your internet.")
    row = house.internet.resume(ROBIN, by="user:admin")
    await settle()
    assert row["paused"] is False and row["blocked"] is False
    assert house.services.calls[-1][3]["blocked"] is False
    assert house.messages.sent[-1]["text"].startswith("Robin: the internet is back on")


async def test_a_pause_ends_by_itself_and_survives_a_restart(house) -> None:
    await started(house)
    house.internet.save(InternetSetup(devices=[tablet()]))
    house.internet.pause(ROBIN, by="user:admin", minutes=30)
    await settle()
    again = InternetTime(house.ctx, clock=house.tick)
    assert again.pause_of(ROBIN) is not None and "tablet" in again._blocked  # noqa: SLF001
    house.clock.at += timedelta(minutes=31)
    online(house, 15)
    await settle()
    assert switches(house) == [("turn_off", "switch.kid_tablet"), ("turn_on", "switch.kid_tablet")]


async def test_resuming_lifts_only_the_pause_never_a_day_that_is_over(house) -> None:
    await started(house)
    house.ledger.save_rule(minutes(daily=0))
    house.internet.save(InternetSetup(devices=[tablet()]))
    house.internet.pause(ROBIN, by="user:admin")
    await settle()
    row = house.internet.resume(ROBIN, by="user:admin")
    await settle()
    # Already blocked: no new minute's grace, and nothing let go.
    assert row["blocked"] is True and switches(house) == [("turn_off", "switch.kid_tablet")]
    with pytest.raises(InternetError):
        house.internet.pause(SAM, by="user:admin")


# --- letting go ---------------------------------------------------------------------


async def test_only_what_it_blocked_is_let_go_and_a_flipped_switch_is_blocked_again(
        house) -> None:
    await started(house)
    house.internet.save(InternetSetup(devices=[tablet()]))
    # A device the parents blocked in the router's own app: never let go by Homeframe.
    house.states.values["switch.kid_tablet"] = "off"
    online(house, 15)
    await settle()
    assert house.services.calls == []
    house.internet.pause(ROBIN, by="user:admin")
    await settle()
    # Somebody turned the switch back on in the router's app.
    house.states.values["switch.kid_tablet"] = "on"
    online(house, 15)
    await settle()
    assert len(house.services.calls) == 2
    assert switches(house)[-1] == ("turn_off", "switch.kid_tablet")
    # Not again before the retry time.
    online(house, 15)
    await settle()
    assert len(house.services.calls) == 2


async def test_a_failed_call_is_tried_again_later(house) -> None:
    await started(house)
    house.internet.save(InternetSetup(devices=[tablet()]))
    house.services.fail = True
    house.internet.pause(ROBIN, by="user:admin")
    await settle()
    online(house, 15)
    await settle()
    assert len(house.services.calls) == 1
    house.services.fail = False
    online(house, RETRY_SECONDS)
    await settle()
    assert len(house.services.calls) == 2
    kept = house.ctx.store.collection(CONFIG_COLLECTION, current_version=HA_SCHEMA_VERSION).get(
        BLOCKED_ID)
    assert kept["devices"]["tablet"]["ok"] is True


async def test_switching_the_feature_off_or_removing_a_device_lets_it_go(house) -> None:
    await started(house)
    house.internet.save(InternetSetup(devices=[
        tablet(), tablet(id="laptop", name="Laptop", block_entity="switch.kid_laptop")]))
    house.internet.pause(ROBIN, by="user:admin")
    await settle()
    house.internet.save(InternetSetup(devices=[tablet()]))
    online(house, 15)
    await settle()
    assert switches(house)[-1] == ("turn_on", "switch.kid_laptop")
    switch_on(house.ctx, False)
    online(house, 15)
    await settle()
    assert switches(house)[-1] == ("turn_on", "switch.kid_tablet")
    assert house.internet._blocked == {}  # noqa: SLF001


# --- the chart and the router's devices -----------------------------------------------


def test_the_chart_shows_a_kid_s_internet(house) -> None:
    house.ledger.save_rule(minutes())
    house.internet.save(InternetSetup(devices=[tablet()]))
    house.internet.pause(ROBIN, by="user:admin", minutes=10)
    robin = next(p for p in house.chores.today()["people"] if p["id"] == ROBIN)
    assert robin["internet"]["paused"] is True and robin["internet"]["blocks"] is True
    assert robin["allowances"]["internet"]["paused"] is True


def test_the_router_s_own_devices_are_offered_with_their_switch() -> None:
    def entity(entity_id, platform, device, name="", disabled=False):
        return SimpleNamespace(entity_id=entity_id, domain=entity_id.split(".")[0],
                               platform=platform, device_id=device, device_name=name,
                               name=name, disabled=disabled)

    entities = [
        entity("device_tracker.kid_tablet", "unifi", "d1", "Kid tablet"),
        entity("switch.kid_tablet", "unifi", "d1", "Kid tablet"),
        entity("device_tracker.laptop", "fritz", "d2", "Laptop"),
        entity("switch.laptop_wifi", "fritz", "d2", "Laptop"),
        entity("switch.laptop_internet_access", "fritz", "d2", "Laptop"),
        entity("device_tracker.game_box", "opnsense", "d3", "Game box"),
        # A phone's own GPS tracker is not the router's.
        entity("device_tracker.phone", "mobile_app", "d4", "Phone"),
        entity("switch.adguard_protection", "adguard", "d5", "AdGuard"),
    ]
    ctx = SimpleNamespace(registry=SimpleNamespace(snapshot=SimpleNamespace(
        entities={e.entity_id: e for e in entities})))
    found = routers.found(ctx)
    assert [(f["online_entity"], f["block_entity"], f["block"], f["router"]) for f in found] == [
        ("device_tracker.game_box", "", "none", "opnsense"),
        ("device_tracker.kid_tablet", "switch.kid_tablet", "off", "unifi"),
        ("device_tracker.laptop", "switch.laptop_internet_access", "off", "fritz"),
    ]
    assert routers.router_for(ctx, "switch.adguard_protection") == "adguard"
    assert routers.router_for(ctx, "switch.nothing") == "other"


async def test_the_heads_up_is_in_the_language_the_kid_chose(house) -> None:
    await started(house)
    account = SimpleNamespace(person_entity_id="person.robin", locale="de")
    house.ctx.users = SimpleNamespace(list_ids=lambda: ["robin"], get=lambda _id: account)
    house.ledger.save_rule(minutes(daily=10))
    house.internet.save(InternetSetup(devices=[tablet()]))
    house.states.values.update({"device_tracker.kid_tablet": "home",
                                "switch.kid_tablet": "on"})
    online(house, 0)
    online(house, 6 * 60)
    [sent] = house.messages.sent
    assert sent["sender"] == "Internetzeit" and sent["text"].startswith("Robin: ")
    assert "Internetzeit" in sent["text"]
