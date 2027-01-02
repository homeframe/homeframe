"""TV time for kids on the TV's side (#344, tv/kid_time.py): which TVs ask
"Who's watching?", what each is told, picking a kid or a grown-up with their
PIN, time reported, and a grown-up adding time or opening "chores first".
A made-up family: Alex (a grown-up), Robin and Sky (kid profiles).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from homeframe.allowance.model import Allowance
from homeframe.allowance.service import AllowanceService
from homeframe.chores import household
from homeframe.chores.model import Chore, ChoreSetup
from homeframe.chores.service import ChoreService
from homeframe.models.person import Person
from homeframe.storage.json_store import JsonStore
from homeframe.storage.people import PeopleStore
from homeframe.tv import kid_time
from homeframe.tv import store as tv_store

ROBIN, SKY = "local_robin", "local_sky"
PIN = "4826"
DEN = {"id": "den", "room": "den", "name": "Den"}


class Clock:
    def __init__(self, at: datetime) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at


class FakeHub:
    def __init__(self) -> None:
        self.sent: list[tuple[str, dict]] = []

    async def send(self, tv_id: str, message: dict) -> bool:
        self.sent.append((tv_id, message))
        return True


class FakeStates:
    subscribed_entities: list[str] = []

    def get(self, entity_id: str):
        return None

    def get_many(self, ids):
        return {}


@pytest.fixture
def house(tmp_path: Path, monkeypatch):
    tv_store.configure(tmp_path / "tv")
    (tmp_path / "tv").mkdir()
    store = JsonStore(tmp_path / "store")
    people = PeopleStore(store, tmp_path / "people")
    people.save(Person(id=ROBIN, entity_id="", display_name="Robin", kid=True, colour="#3366ff"))
    people.save(Person(id=SKY, entity_id="", display_name="Sky", kid=True))
    alex = SimpleNamespace(id="alex")
    audit: list[tuple] = []
    ctx = SimpleNamespace(
        store=store, people=people,
        registry=SimpleNamespace(snapshot=SimpleNamespace(entities={
            "person.alex": SimpleNamespace(domain="person", disabled=False, name="Alex")})),
        states=FakeStates(), ha=SimpleNamespace(is_connected=False), mqtt=None,
        audit=SimpleNamespace(record=lambda **kw: audit.append(kw)),
    )
    clock = Clock(datetime(2026, 11, 4, 16, 0).astimezone())
    ctx._chores = ChoreService(ctx, clock=clock)  # noqa: SLF001
    ctx._chores._fire = lambda event, data: None  # noqa: SLF001
    ctx._allowance = AllowanceService(ctx, clock=clock)  # noqa: SLF001
    monkeypatch.setattr(household, "adult_by_pin", lambda _ctx, pin: alex if pin == PIN else None)
    monkeypatch.setattr(household, "wall_pin_set", lambda _ctx: True)
    hub = FakeHub()
    monkeypatch.setattr(kid_time, "hub", hub)
    service = kid_time.KidTime(ctx)
    service.save(kid_time.TvTimeSetup(tvs=["den"], apps={
        ROBIN: kid_time.KidApps(blocked=["com.example.chat"], free=["org.example.reading"])}))
    ctx._allowance.save_rule(Allowance(person=ROBIN, kind="tv", daily_minutes=30))  # noqa: SLF001
    return SimpleNamespace(ctx=ctx, service=service, hub=hub, clock=clock, audit=audit)


def ask(house, **msg) -> dict:
    return asyncio.run(house.service._answer(DEN, {"type": "kid_time", **msg}))  # noqa: SLF001


def kid(block: dict, person: str) -> dict:
    return next(p for p in block["people"] if p["id"] == person)


def test_only_a_tv_set_to_ask_is_told_anything(house) -> None:
    assert house.service.block_for("bedroom") is None
    block = house.service.block_for("den")
    assert (block["on"], block["viewer"], block["warn_minutes"], block["pin"]) == (
        True, "", 5, True)
    robin = kid(block, ROBIN)
    assert (robin["limited"], robin["left_s"], robin["blocked"], robin["free"]) == (
        True, 1800, ["com.example.chat"], ["org.example.reading"])
    # A kid with no allowance is on the list, unlimited.
    assert kid(block, SKY)["limited"] is False
    # Grown-ups are never on the list: they use their PIN.
    assert {p["id"] for p in block["people"]} == {ROBIN, SKY}


def test_a_tv_that_does_not_ask_is_refused(house) -> None:
    answer = asyncio.run(house.service._answer({"id": "bedroom"}, {"op": "ask"}))  # noqa: SLF001
    assert (answer["ok"], answer["code"]) == (False, "off")


def test_a_kid_is_picked_without_a_pin_and_a_grown_up_with_one(house) -> None:
    assert ask(house, op="viewer", person=ROBIN)["ok"] is True
    assert house.service.viewer("den") == ROBIN
    # The TV is told at once.
    assert house.hub.sent[-1][1]["type"] == "kid_time"
    assert house.hub.sent[-1][1]["viewer"] == ROBIN
    assert ask(house, op="viewer", person="person_alex")["code"] == "not_a_kid"
    assert ask(house, op="viewer", person="adult")["code"] == "pin_required"
    assert ask(house, op="viewer", person="adult", pin="1111")["code"] == "pin_wrong"
    assert ask(house, op="viewer", person="adult", pin=PIN)["ok"] is True
    assert house.service.viewer("den") == "adult"
    assert house.audit[-1]["action"] == "tv_time.adult"


def test_wrong_pins_pause_the_tv(house) -> None:
    for _ in range(4):
        assert ask(house, op="viewer", person="adult", pin="0000")["code"] == "pin_wrong"
    # The fifth locks the TV; then even the right PIN is not checked.
    assert ask(house, op="viewer", person="adult", pin="0000")["code"] == "rate_limited"
    assert ask(house, op="viewer", person="adult", pin=PIN)["code"] == "rate_limited"
    assert house.service.viewer("den") != "adult"


def test_the_day_starts_with_the_question_again(house) -> None:
    ask(house, op="viewer", person=ROBIN)
    house.clock.at += timedelta(days=1)
    assert house.service.viewer("den") == ""
    ask(house, op="viewer", person=ROBIN)
    assert ask(house, op="ask")["ok"] is True
    assert house.service.viewer("den") == ""


def test_time_reported_counts_and_a_grown_up_adds_more(house) -> None:
    assert ask(house, op="used", person=ROBIN, seconds=1800)["ok"] is True
    assert kid(house.service.block_for("den"), ROBIN)["open"] is False
    assert ask(house, op="used", person=ROBIN, seconds=0)["code"] == "bad_seconds"
    assert ask(house, op="more", person=ROBIN, minutes=15)["code"] == "pin_required"
    assert ask(house, op="more", person=ROBIN, minutes=999, pin=PIN)["code"] == "bad_minutes"
    assert ask(house, op="more", person=ROBIN, minutes=15, pin=PIN)["ok"] is True
    robin = kid(house.service.block_for("den"), ROBIN)
    assert (robin["open"], robin["left_s"], robin["allowed"]) == (True, 900, 45)
    entry = house.ctx._allowance.ledger(person=ROBIN)[0]  # noqa: SLF001
    assert (entry["source"], entry["approved_by"], entry["by"]) == ("override", "alex", "tv:den")


def test_a_grown_up_opens_chores_first_with_their_pin(house) -> None:
    house.ctx._allowance.save_rule(Allowance(  # noqa: SLF001
        person=ROBIN, kind="tv", daily_minutes=30, chores_first=True))
    house.ctx._chores.save_setup(ChoreSetup(chores=[  # noqa: SLF001
        Chore(id="dishes", name="Dishes", assignee=ROBIN)]))
    robin = kid(house.service.block_for("den"), ROBIN)
    assert (robin["gate_open"], robin["chores_left"], robin["open"]) == (False, 1, False)
    assert ask(house, op="gate", person=ROBIN, pin="1111")["code"] == "pin_wrong"
    assert ask(house, op="gate", person=ROBIN, pin=PIN)["ok"] is True
    assert kid(house.service.block_for("den"), ROBIN)["open"] is True


def test_the_same_block_is_not_sent_twice(house) -> None:
    house.hub.sent.clear()
    assert asyncio.run(house.service.send("den")) is True
    assert asyncio.run(house.service.send("den")) is False
    assert asyncio.run(house.service.send("den", force=True)) is True


def test_apps_are_named_by_their_package(house) -> None:
    with pytest.raises(ValueError):
        kid_time.KidApps(blocked=["not a package"])
    assert kid_time.KidApps(free=["a.b", "a.b"]).free == ["a.b"]


def test_a_burst_of_changes_is_one_send_to_each_tv(house, monkeypatch) -> None:
    monkeypatch.setattr(kid_time, "COALESCE_SECONDS", 0.01)

    async def burst() -> None:
        house.service.start(asyncio.get_running_loop())
        house.hub.sent.clear()
        # The ledger tells its listener of each change; a ticked chore tells it once a kid.
        house.ctx._allowance.use(ROBIN, "tv", 60)  # noqa: SLF001
        house.service.push(ROBIN, None)
        house.service.push(SKY, "console")
        await asyncio.sleep(0.2)

    asyncio.run(burst())
    sent = [m for _tv, m in house.hub.sent if m["type"] == "kid_time"]
    assert len(sent) == 1
    assert kid(sent[0], ROBIN)["used_s"] == 60


# --- the leftovers (#364) -------------------------------------------------------------


def test_a_kid_with_a_pin_is_picked_with_it_or_a_grown_ups(house, monkeypatch) -> None:
    monkeypatch.setattr(household, "household_pin_holder", lambda _ctx: None)
    house.service.set_kid_pin(ROBIN, "7391")
    # Never anybody else's PIN: a grown-up's, or a sibling's.
    with pytest.raises(kid_time.KidTimeError) as refused:
        house.service.set_kid_pin(SKY, PIN)
    assert refused.value.code == "pin_taken"
    with pytest.raises(kid_time.KidTimeError):
        house.service.set_kid_pin(SKY, "7391")
    with pytest.raises(kid_time.KidTimeError):
        house.service.set_kid_pin(SKY, "12")
    block = house.service.block_for("den")
    assert (kid(block, ROBIN)["pin"], kid(block, SKY)["pin"]) == (True, False)
    # The hash is never in what a TV is told.
    assert "argon2" not in str(block)
    assert ask(house, op="viewer", person=ROBIN)["code"] == "pin_required"
    assert ask(house, op="viewer", person=ROBIN, pin="0000")["code"] == "pin_wrong"
    assert ask(house, op="viewer", person=ROBIN, pin="7391")["ok"] is True
    assert ask(house, op="viewer", person=ROBIN, pin=PIN)["ok"] is True
    # A kid with none is still a tap.
    assert ask(house, op="viewer", person=SKY)["ok"] is True
    house.service.set_kid_pin(ROBIN, None)
    assert ask(house, op="viewer", person=ROBIN)["ok"] is True


def test_a_kids_face_is_their_photo_for_a_tv_that_asks(house) -> None:
    robin = house.ctx.people.get(ROBIN)
    house.ctx.people.set_photo(robin, b"\x89PNG\r\n\x1a\nface", "image/png")
    face = kid(house.service.block_for("den"), ROBIN)
    assert face["photo"].startswith(f"/api/tv/kid-time/photo/{ROBIN}?v=")
    assert face["crop"]["zoom"] == 1.0
    assert kid(house.service.block_for("den"), SKY)["photo"] == ""
    assert house.service.photo(ROBIN) == (b"\x89PNG\r\n\x1a\nface", "image/png")
    # Never a grown-up's, nor anybody's without a photo.
    assert house.service.photo("person_alex") is None
    assert house.service.photo(SKY) is None


def test_time_counted_offline_over_midnight_goes_to_its_own_day(house) -> None:
    # 12:05 AM: the TV comes back with 10 minutes from before midnight, 5 after.
    house.clock.at = datetime(2026, 11, 5, 0, 5).astimezone()
    assert ask(house, op="used", person=ROBIN, seconds=600, day="2026-11-04")["ok"] is True
    assert ask(house, op="used", person=ROBIN, seconds=300, day="2026-11-05")["ok"] is True
    assert kid(house.service.block_for("den"), ROBIN)["used_s"] == 300
    days = house.ctx._allowance.store.days()  # noqa: SLF001
    assert days["2026-11-04"][ROBIN]["tv"]["used"] == 600
    # A day long gone counts for nothing; a TV clock ahead counts today.
    assert ask(house, op="used", person=ROBIN, seconds=60, day="2026-11-01")["ok"] is True
    assert "2026-11-01" not in house.ctx._allowance.store.days()  # noqa: SLF001
    assert ask(house, op="used", person=ROBIN, seconds=60, day="2026-11-09")["ok"] is True
    assert kid(house.service.block_for("den"), ROBIN)["used_s"] == 360
    assert ask(house, op="used", person=ROBIN, seconds=60, day="yesterday")["code"] == "bad_day"


def test_a_report_sent_again_is_counted_once(house) -> None:
    """#364: a TV that lost its connection before the answer sends the minute again."""
    for _ in range(3):
        assert ask(house, op="used", id="r1", person=ROBIN, seconds=60)["ok"] is True
    assert kid(house.service.block_for("den"), ROBIN)["used_s"] == 60
    assert ask(house, op="used", id="r2", person=ROBIN, seconds=60)["id"] == "r2"
    assert kid(house.service.block_for("den"), ROBIN)["used_s"] == 120
    # An older app gives no id: each counts.
    ask(house, op="used", person=ROBIN, seconds=60)
    ask(house, op="used", person=ROBIN, seconds=60)
    assert kid(house.service.block_for("den"), ROBIN)["used_s"] == 240


def test_a_report_that_failed_is_counted_when_it_comes_again(house, monkeypatch) -> None:
    ledger = house.service.ledger
    with monkeypatch.context() as broken:
        broken.setattr(ledger, "use", lambda *a, **k: 1 / 0)
        assert ask(house, op="used", id="r1", person=ROBIN, seconds=60)["code"] == "failed"
    assert ask(house, op="used", id="r1", person=ROBIN, seconds=60)["ok"] is True
    assert kid(house.service.block_for("den"), ROBIN)["used_s"] == 60


def test_the_block_says_when_the_houses_day_ends(house) -> None:
    """#364: so a TV keeps the house's days, not its own calendar's."""
    block = house.service.block_for("den")
    assert block["day"] == "2026-11-04"
    assert datetime.fromtimestamp(block["day_ends_ms"] / 1000) == datetime(2026, 11, 5)


def test_bedtime_and_console_time_come_in_the_block(house) -> None:
    """#367: when the TV's time ends at bedtime, and a grown-up's console minutes here."""
    house.ctx._allowance.save_rule(Allowance(  # noqa: SLF001
        person=ROBIN, kind="tv", daily_minutes=30, bedtime="16:10"))
    house.ctx._allowance.save_rule(Allowance(  # noqa: SLF001
        person=ROBIN, kind="console", daily_minutes=20))
    robin = kid(house.service.block_for("den"), ROBIN)
    assert robin["left_s"] == 600
    assert robin["ends_ms"] == int(house.clock.at.replace(minute=10).timestamp() * 1000)
    assert (robin["bedtime_up"], robin["console"]) == (False, {"open": True})
    sky = kid(house.service.block_for("den"), SKY)
    assert (sky["ends_ms"], "console" in sky) == (0, False)
    assert ask(house, op="more", person=ROBIN, minutes=15, kind="console", pin=PIN)["ok"] is True
    day = house.ctx._allowance.state(ROBIN, "console")  # noqa: SLF001
    assert day["allowed"] == 35
    assert house.audit[-1]["detail"]["kind"] == "console"
    # Only a kind the TV knows, and one the kid has.
    assert ask(house, op="more", person=ROBIN, minutes=15, kind="internet", pin=PIN)["code"] == (
        "bad_kind")
    assert ask(house, op="more", person=SKY, minutes=15, kind="console", pin=PIN)["code"] == (
        "no_allowance")
