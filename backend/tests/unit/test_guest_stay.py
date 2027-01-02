"""A guest staying over (#410, guest_stay/): a room's stay, its end, and every
automatic light it holds back (guest_stay/hold.py), through the one service
funnel (ha/service.py) and the room-at-a-time moments."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from homeframe.features import gates
from homeframe.guest_stay import hold
from homeframe.guest_stay.service import GuestStays, StayError, default_until
from homeframe.storage.json_store import JsonStore

ZONE = ZoneInfo("America/Los_Angeles")
NOW = datetime(2026, 12, 31, 22, 0, tzinfo=ZONE)

AREAS = {
    "light.office_desk": "office", "light.office_ceiling": "office",
    "light.office_wall": "office", "light.hall": "hall", "light.kitchen": "kitchen",
}


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class Directives:
    def __init__(self, keys: list[str]) -> None:
        self.keys = keys
        self.sent: list[tuple[str, dict]] = []

    def send_each(self, shape):
        for key in self.keys:
            directive = shape(key)
            if directive is not None:
                self.sent.append((key, directive))


class Panels:
    def __init__(self) -> None:
        self.rooms = [SimpleNamespace(id="office", name="Office"),
                      SimpleNamespace(id="hall", name="Hall"),
                      SimpleNamespace(id="kitchen", name="Kitchen")]
        self.screens = {
            "office-wall": SimpleNamespace(id="office-wall", room_id="office", personal=False),
            "kitchen-wall": SimpleNamespace(id="kitchen-wall", room_id="kitchen", personal=False),
            "sam-app": SimpleNamespace(id="sam-app", room_id=None, personal=True),
        }

    def list_rooms(self):
        return list(self.rooms)

    def get(self, panel_id):
        return self.screens.get(panel_id)


class States:
    def __init__(self, states: dict) -> None:
        self.states = states

    def get(self, entity_id):
        return self.states.get(entity_id)


@pytest.fixture
def house(tmp_path, monkeypatch):
    feature = {"on": True}
    monkeypatch.setattr(gates, "feature_on", lambda ctx, fid: feature["on"]
                        if fid == "guest_staying" else False)
    entities = {e: SimpleNamespace(entity_id=e, area_id=a) for e, a in AREAS.items()}
    entities["light.house"] = SimpleNamespace(entity_id="light.house", area_id=None)
    ctx = SimpleNamespace(
        store=JsonStore(tmp_path), panels=Panels(),
        directives=Directives(["office-wall", "kitchen-wall", "sam-app", "viewer:sam"]),
        registry=SimpleNamespace(snapshot=SimpleNamespace(entities=entities)),
        states=States({"light.house": {"state": "off", "attributes": {
            "entity_id": ["light.office_desk", "light.hall", "light.kitchen"]}},
            "scene.movie": {"state": "scening", "attributes": {
                "entity_id": ["light.office_ceiling", "light.hall"]}},
            "scene.hall": {"state": "scening", "attributes": {"entity_id": ["light.hall"]}},
            "light.office_wall": {"state": "on"}}),
    )
    clock = Clock(NOW)
    stays = GuestStays(ctx, now=clock)
    ctx._guest_stays = stays  # noqa: SLF001
    stays.set_offered(["office", "hall"], by="user:admin")
    ctx.directives.sent.clear()
    return SimpleNamespace(ctx=ctx, stays=stays, clock=clock, feature=feature)


def test_the_default_end_is_the_next_morning_at_eleven() -> None:
    assert default_until(NOW) == datetime(2027, 1, 1, 11, 0, tzinfo=ZONE)
    # In the small hours "the next morning" is this one.
    small = datetime(2027, 1, 1, 1, 30, tzinfo=ZONE)
    assert default_until(small) == datetime(2027, 1, 1, 11, 0, tzinfo=ZONE)


def test_a_stay_starts_ends_on_time_and_is_kept(house, tmp_path) -> None:
    view = house.stays.start("office", by="panel:office-wall")
    assert view["on"] is True
    assert datetime.fromisoformat(view["until"]) == datetime(2027, 1, 1, 11, 0, tzinfo=ZONE)
    assert house.stays.held_rooms() == {"office"}
    # Kept: a server started again finds it.
    again = GuestStays(house.ctx, now=house.clock)
    assert again.held_rooms() == {"office"}
    # 11 AM passes (with the server down, too): the stay is over, and the screens are told.
    house.clock.now = datetime(2027, 1, 1, 11, 0, 1, tzinfo=ZONE)
    house.ctx.directives.sent.clear()
    assert again.held_rooms() == set()
    told = dict(house.ctx.directives.sent)
    assert told["office-wall"] == {"type": "guest_stay", "rooms": [
        {"id": "office", "name": "Office", "on": False, "until": None}]}


def test_what_each_screen_is_told(house) -> None:
    house.stays.start("office", by="user:sam")
    told = dict(house.ctx.directives.sent)
    # A room's wall its own room; another room's wall nothing; a phone and an app every room.
    assert [r["id"] for r in told["office-wall"]["rooms"]] == ["office"]
    assert told["kitchen-wall"]["rooms"] == []
    assert [r["id"] for r in told["viewer:sam"]["rooms"]] == ["office", "hall"]
    assert [r["id"] for r in told["sam-app"]["rooms"]] == ["office", "hall"]


def test_who_may_switch_which_room(house) -> None:
    wall = house.ctx.panels.screens["kitchen-wall"]
    assert not house.stays.may_change("office", panel=wall)
    assert house.stays.may_change("kitchen", panel=wall)
    assert house.stays.may_change("office", panel=house.ctx.panels.screens["sam-app"])
    assert house.stays.may_change("office", panel=None)


def test_an_end_that_is_moved_or_none(house) -> None:
    later = NOW + timedelta(days=2)
    assert house.stays.start("office", by="x", until=later)["until"] == later.isoformat()
    assert house.stays.start("office", by="x", open_ended=True)["until"] is None
    with pytest.raises(StayError):
        house.stays.start("office", by="x", until=NOW - timedelta(minutes=1))
    with pytest.raises(StayError):
        house.stays.start("office", by="x", until=NOW + timedelta(days=31))
    with pytest.raises(StayError):
        house.stays.start("kitchen", by="x")  # not offered


def test_a_room_no_longer_offered_loses_its_stay_and_the_feature_off_holds_nothing(house):
    house.stays.start("office", by="x")
    house.feature["on"] = False
    assert house.stays.held_rooms() == set()
    assert house.stays.view() == []
    house.feature["on"] = True
    assert house.stays.held_rooms() == {"office"}
    house.stays.set_offered(["hall"], by="admin")
    assert house.stays.held_rooms() == set()


def test_the_timer_ends_the_stay_at_its_time(house) -> None:
    async def run() -> None:
        await house.stays.start_timer()
        house.clock.now = datetime.now().astimezone()
        house.stays.start("office", by="x", until=house.clock.now + timedelta(milliseconds=50))
        house.clock.now += timedelta(seconds=5)
        timer = house.stays._timer  # noqa: SLF001
        assert timer is not None
        assert timer.when() - asyncio.get_running_loop().time() <= 2.0
        house.stays._ring()  # noqa: SLF001 - as the loop would, a second later
        assert house.stays.held_rooms() == set()
        await house.stays.stop()

    asyncio.run(run())


# --- what is held back ---------------------------------------------------------


def test_automatic_lights_leave_the_guests_room_out(house) -> None:
    ctx = house.ctx
    house.stays.start("office", by="x")
    on = hold.hold_call(ctx, "moments:morning", "light", "turn_on", {"brightness_pct": 60},
                        {"entity_id": ["light.office_desk", "light.hall"]})
    assert on == ({"brightness_pct": 60}, {"entity_id": ["light.hall"]})
    # Only the guest's lights: nothing is called at all.
    assert hold.hold_call(ctx, "alarms", "light", "turn_on", {},
                          {"entity_id": "light.office_ceiling"}) is None
    # A rule names its entities in the data.
    assert hold.hold_call(ctx, "rule:r1", "light", "turn_on",
                          {"entity_id": "light.office_wall"}, {}) is None
    # An area target: the guest's area comes out.
    assert hold.hold_call(ctx, "rule:r1", "light", "turn_on", {},
                          {"area_id": ["office", "hall"]}) == ({}, {"area_id": ["hall"]})
    # A light group with the guest's light in it: its other lights instead.
    assert hold.hold_call(ctx, "okwake:kid", "light", "turn_on", {},
                          {"entity_id": "light.house"}) == (
        {}, {"entity_id": ["light.hall", "light.kitchen"]})
    # A scene with one of the guest's lights waits; one without goes.
    assert hold.hold_call(ctx, "rule:r2", "scene", "turn_on", {},
                          {"entity_id": "scene.movie"}) is None
    assert hold.hold_call(ctx, "rule:r2", "scene", "turn_on", {},
                          {"entity_id": "scene.hall"}) == ({}, {"entity_id": "scene.hall"})
    # A toggle of the guest's light that is on turns it off: that may go.
    assert hold.hold_call(ctx, "rule:r3", "light", "toggle", {},
                          {"entity_id": ["light.office_wall"]}) == (
        {}, {"entity_id": ["light.office_wall"]})
    # Off is never held.
    assert hold.hold_call(ctx, "moments:morning", "light", "turn_off", {},
                          {"entity_id": "light.office_desk"}) == (
        {}, {"entity_id": "light.office_desk"})


def test_a_person_asking_for_the_room_still_works_but_all_lights_on_leaves_it_out(house):
    ctx = house.ctx
    house.stays.start("office", by="x")
    asked = ({}, {"entity_id": ["light.office_desk", "light.office_ceiling"]})
    assert hold.hold_call(ctx, "panel:office-wall", "light", "turn_on", *asked) == asked
    assert hold.hold_call(ctx, "user:sam", "light", "turn_on", {},
                          {"entity_id": ["light.office_desk", "light.kitchen"]}) == (
        {}, {"entity_id": ["light.kitchen"]})
    assert hold.hold_call(ctx, "panel:kitchen-wall", "light", "turn_on", {},
                          {"entity_id": "light.house"}) == (
        {}, {"entity_id": ["light.hall", "light.kitchen"]})
    assert hold.hold_call(ctx, "user:sam", "light", "turn_on", {},
                          {"entity_id": "all"}) == (
        {}, {"entity_id": ["light.hall", "light.kitchen"]})
    # All off is never held.
    assert hold.hold_call(ctx, "panel:kitchen-wall", "light", "turn_off", {},
                          {"entity_id": "light.house"}) == ({}, {"entity_id": "light.house"})


def test_nothing_is_held_without_a_stay(house) -> None:
    call = ({}, {"entity_id": ["light.office_desk"]})
    assert hold.hold_call(house.ctx, "alarms", "light", "turn_on", *call) == call
    assert hold.lights_left_on(house.ctx, ["light.office_desk"], why="t") == ["light.office_desk"]


def test_the_service_funnel_asks_the_hold(house) -> None:
    from homeframe.ha.service import ServiceCaller

    sent: list[dict] = []

    class Client:
        async def send_command(self, kind, **payload):
            sent.append(payload)

    caller = ServiceCaller(Client())
    caller.hold = hold.holder(house.ctx)
    house.stays.start("office", by="x")

    async def run():
        held = await caller.call("light", "turn_on", target={"entity_id": "light.office_desk"},
                                 caller="moments:morning")
        lit = await caller.call("light", "turn_on",
                                target={"entity_id": ["light.office_desk", "light.hall"]},
                                caller="game_mode")
        asked = await caller.call("light", "turn_on", target={"entity_id": "light.office_desk"},
                                  caller="panel:office-wall")
        return held, lit, asked

    held, lit, asked = asyncio.run(run())
    assert (held.ok, held.code) == (False, "guest_staying")
    assert lit.ok and asked.ok
    assert [p["target"]["entity_id"] for p in sent] == [["light.hall"], "light.office_desk"]
