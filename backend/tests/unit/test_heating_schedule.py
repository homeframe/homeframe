"""The heating schedule (#398): which temperature is asked for when, what is
sent to a thermostat, and that a change made by hand holds until the next one.
A made-up house with one thermostat."""

from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest

from homeframe.heating import plan, service
from homeframe.heating.model import (
    Change,
    HeatingSettings,
    Schedule,
    default_schedule,
    to_unit,
)
from homeframe.heating.service import HeatingService, ha_unit_of, service_data

HALL = "climate.hallway"
# Wednesday 2026-12-30 and the weekend after it.
WED_7AM = datetime(2026, 12, 30, 7, 0)


def settings(**extra: Any) -> HeatingSettings:
    return HeatingSettings(schedules=[default_schedule(HALL, "F")], **extra)


def test_the_change_in_force_and_the_next_one_by_weekday_and_weekend() -> None:
    schedule = default_schedule(HALL, "F")
    started, change = plan.current(schedule, WED_7AM)
    assert (started, change.temp) == (datetime(2026, 12, 30, 6, 30), 68.0)
    at, nxt = plan.upcoming(schedule, WED_7AM)
    assert (at, nxt.temp) == (datetime(2026, 12, 30, 8, 30), 62.0)
    # Before Wednesday's first change, Tuesday's last one is in force.
    started, change = plan.current(schedule, datetime(2026, 12, 30, 5, 0))
    assert (started, change.temp) == (datetime(2026, 12, 29, 22, 0), 62.0)
    # Friday night's next change is Saturday's, from the weekend's plan.
    at, nxt = plan.upcoming(schedule, datetime(2027, 1, 1, 23, 0))
    assert (at, nxt.temp) == (datetime(2027, 1, 2, 8, 0), 68.0)


def test_a_plan_for_each_day() -> None:
    schedule = Schedule(entity_id=HALL, by_day=True, days={
        "mon": [Change(at="07:00", temp=70)], "thu": [Change(at="09:15", temp=64)]})
    # Wednesday has nothing: Monday's change still holds.
    started, change = plan.current(schedule, WED_7AM)
    assert (started, change.temp) == (datetime(2026, 12, 28, 7, 0), 70.0)
    at, _ = plan.upcoming(schedule, WED_7AM)
    assert at == datetime(2026, 12, 31, 9, 15)
    assert plan.current(Schedule(entity_id=HALL), WED_7AM) is None


def test_away_skips_or_sets_the_away_temperature_and_off_asks_nothing() -> None:
    schedule = default_schedule(HALL, "F")
    assert plan.wanted(schedule, settings(), WED_7AM, away=True).temp == 68.0
    assert plan.wanted(schedule, settings(away="skip"), WED_7AM, away=True) is None
    want = plan.wanted(schedule, settings(away="temp", away_temp=58), WED_7AM, away=True)
    assert (want.key, want.temp, want.why) == ("away", 58.0, "away")
    schedule.on = False
    assert plan.wanted(schedule, settings(), WED_7AM, away=False) is None


def test_a_bad_schedule_is_refused() -> None:
    with pytest.raises(ValueError):
        Change(at="25:00", temp=68)
    with pytest.raises(ValueError):
        Schedule(entity_id="light.kitchen")
    with pytest.raises(ValueError):
        Schedule(entity_id=HALL, days={"monday": []})
    with pytest.raises(ValueError):
        Schedule(entity_id=HALL, days={"weekdays": [Change(at="06:00", temp=68)] * 2})
    with pytest.raises(ValueError, match="45"):
        HeatingSettings(schedules=[Schedule(entity_id=HALL, days={
            "weekdays": [Change(at="06:00", temp=120)]})])


def test_units_follow_the_house() -> None:
    assert to_unit(68, "F", "C") == 20.0
    assert to_unit(20, "C", "F") == 68.0
    metric = settings().in_unit("C")
    assert metric.unit == "C" and metric.schedules[0].days["weekdays"][0].temp == 20.0
    assert ha_unit_of({"unit_system": {"temperature": "°C"}}) == "C"
    assert ha_unit_of(None, {"max_temp": 35}) == "C"
    assert ha_unit_of(None, {"max_temp": 95}) == "F"


def test_what_is_sent_keeps_the_thermostats_range_and_step() -> None:
    attrs = {"temperature": 66, "min_temp": 50, "max_temp": 90, "target_temp_step": 1}
    assert service_data(attrs, 68.4, "F") == {"temperature": 68.0}
    assert service_data(attrs, 95, "F") == {"temperature": 90.0}
    assert service_data({**attrs, "temperature": 68}, 68, "F") is None
    ranged = {"temperature": None, "target_temp_low": 64, "target_temp_high": 70, "max_temp": 90}
    assert service_data(ranged, 68, "F") == {"target_temp_low": 68.0, "target_temp_high": 72.0}
    assert service_data(ranged, 62, "F") == {"target_temp_low": 62.0, "target_temp_high": 70.0}


class FakeStore:
    def __init__(self, saved: HeatingSettings) -> None:
        self.saved = saved
        self.held: dict[str, Any] = {}

    def get(self) -> HeatingSettings:
        return self.saved

    def applied(self) -> dict[str, Any]:
        return dict(self.held)

    def save_applied(self, applied: dict[str, Any]) -> None:
        self.held = dict(applied)


class FakeStates:
    def __init__(self, states: dict[str, Any]) -> None:
        self.states = states

    def get(self, entity_id: str) -> Any:
        return self.states.get(entity_id)


class House:
    def __init__(self, saved: HeatingSettings, mode: str = "heat", temp: float = 65) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.thermostat = {"state": mode, "attributes": {
            "temperature": temp, "min_temp": 45, "max_temp": 95, "target_temp_step": 1}}
        self.states = FakeStates({HALL: self.thermostat})
        self.store = FakeStore(saved)
        self.ctx = SimpleNamespace(states=self.states, ha=None, services=self, people=None)

    async def call(self, domain: str, svc: str, *, service_data: dict, target: dict,
                   caller: str) -> Any:
        assert (domain, svc, target, caller) == (
            "climate", "set_temperature", {"entity_id": HALL}, "heating:schedule")
        self.calls.append((svc, service_data))
        self.thermostat["attributes"].update(service_data)
        return SimpleNamespace(ok=True, error=None)


@pytest.fixture
def house(monkeypatch: pytest.MonkeyPatch):
    def make(saved: HeatingSettings | None = None, **kw: Any) -> tuple[House, HeatingService, list]:
        home = House(saved or settings(), **kw)
        monkeypatch.setattr(service, "store_of", lambda ctx: home.store)
        clock = [WED_7AM]
        heater = HeatingService(home.ctx, clock=lambda: clock[0])
        monkeypatch.setattr(heater, "on", lambda: True)
        return home, heater, clock
    return make


def test_each_change_is_set_once_and_a_hand_on_the_thermostat_holds(house) -> None:
    home, heater, clock = house()
    delay = asyncio.run(heater.tick())
    assert home.calls == [("set_temperature", {"temperature": 68.0})]
    # It sleeps until 8:30, never longer than a quarter of an hour.
    assert delay == service.TICK_MAX
    # Someone turns it up by hand: the next look sends nothing, and says it is held.
    home.thermostat["attributes"]["temperature"] = 72
    asyncio.run(heater.tick())
    assert len(home.calls) == 1
    assert heater.status(HALL, home.store.saved)["held"] is True
    # At 8:30 the schedule's next change is set.
    clock[0] = datetime(2026, 12, 30, 8, 30)
    asyncio.run(heater.tick())
    assert home.calls[-1] == ("set_temperature", {"temperature": 62.0})
    status = heater.status(HALL, home.store.saved)
    assert status["held"] is False and status["next"] == {
        "at": "2026-12-30T17:00", "temp": 68.0, "in_days": 0}


def test_a_new_temperature_for_now_is_set_at_once(house) -> None:
    home, heater, _ = house()
    asyncio.run(heater.tick())
    home.store.saved.schedules[0].days["weekdays"][0].temp = 70
    asyncio.run(heater.tick())
    assert home.calls[-1] == ("set_temperature", {"temperature": 70.0})


def test_a_thermostat_that_is_off_or_cooling_is_left_alone(house) -> None:
    for mode in ("off", "cool"):
        home, heater, _ = house(mode=mode)
        asyncio.run(heater.tick())
        assert home.calls == []
        assert home.store.held[HALL]["skipped"] == mode


def test_an_unavailable_thermostat_is_tried_again_soon(house) -> None:
    home, heater, _ = house()
    home.thermostat["state"] = "unavailable"
    assert asyncio.run(heater.tick()) == service.RETRY_SECONDS
    assert home.calls == [] and home.store.held == {}


def test_away_sets_the_away_temperature_and_home_sets_the_schedule(house, monkeypatch) -> None:
    home, heater, _ = house(settings(away="temp", away_temp=58))
    away = [True]
    monkeypatch.setattr(heater, "away", lambda s: away[0])
    asyncio.run(heater.tick())
    assert home.calls == [("set_temperature", {"temperature": 58.0})]
    away[0] = False
    asyncio.run(heater.tick())
    assert home.calls[-1] == ("set_temperature", {"temperature": 68.0})


def test_off_holds_nothing_and_sets_nothing(house, monkeypatch) -> None:
    home, heater, _ = house()
    monkeypatch.setattr(heater, "on", lambda: False)
    assert asyncio.run(heater.tick()) == service.TICK_MAX
    assert home.calls == []


def test_a_house_in_celsius_with_home_assistant_in_fahrenheit_is_converted(house) -> None:
    home, heater, _ = house(settings().in_unit("C"))
    asyncio.run(heater.tick())
    # 20 °C, said in Home Assistant's °F (guessed from the thermostat's range).
    assert home.calls == [("set_temperature", {"temperature": 68.0})]
