"""Air quality, pollen and UV (air/, #350): what a reading means, which
sensors are found, what is worth saying, and the alert."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pytest

from homeframe.air import levels, service, words
from homeframe.air.levels import Limits, Reading, Sensor
from homeframe.air.settings import AirSettings

# --- the scales ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("pm25", "aqi"),
    [
        (0, 0),
        (9.0, 50),
        (9.05, 50),
        (12.0, 56),
        (35.4, 100),
        (35.5, 101),
        (55.4, 150),
        (55.5, 151),
        (125.4, 200),
        (150.0, 225),
        (225.5, 301),
        (400, 500),
    ],
)
def test_pm25_becomes_the_us_aqi_by_the_epa_table(pm25: float, aqi: int) -> None:
    assert levels.pm25_to_aqi(pm25) == aqi


@pytest.mark.parametrize(
    ("aqi", "band"),
    [
        (0, "good"),
        (50, "good"),
        (51, "moderate"),
        (101, "sensitive"),
        (151, "unhealthy"),
        (201, "very_unhealthy"),
        (301, "hazardous"),
    ],
)
def test_the_aqi_bands(aqi: int, band: str) -> None:
    assert levels.aqi_band(aqi) == band


@pytest.mark.parametrize(
    ("uv", "band"),
    [
        (0, "low"),
        (2.9, "low"),
        (3, "moderate"),
        (6, "high"),
        (8, "very_high"),
        (11, "extreme"),
    ],
)
def test_the_uv_bands(uv: float, band: str) -> None:
    assert levels.uv_band(uv) == band


@pytest.mark.parametrize(
    ("state", "attributes", "platform", "level"),
    [
        ("4", {}, "", 4),  # Google's Universal Pollen Index
        ("very_high", {}, "", 5),  # Tomorrow.io's words
        ("Very High", {}, "", 5),
        ("medium", {}, "", 3),
        ("2", {"category": "HIGH"}, "", 4),  # a category beside the number wins
        ("8.1", {}, "iqvia", 4),  # Pollen.com's 0-12: medium-high
        ("10.2", {}, "iqvia", 5),
        ("0", {}, "iqvia", 0),
        ("8.1", {}, "", None),  # a number on no scale we know
        ("lots", {}, "", None),
    ],
)
def test_pollen_levels_from_each_kind_of_sensor(
    state: str, attributes: dict, platform: str, level: int | None
) -> None:
    assert levels.pollen_level(state, attributes, platform=platform) == level


def test_which_pollen_from_the_name() -> None:
    assert levels.pollen_kind("sensor.home_grass_pollen") == "grass"
    assert levels.pollen_kind("sensor.birch", "Birch") == "tree"
    assert levels.pollen_kind("sensor.ragweed_index") == "weed"
    assert levels.pollen_kind("sensor.pollen_index") == ""


def test_a_reading_is_left_out_when_the_sensor_says_nothing() -> None:
    pm = Sensor("sensor.porch_pm25", "pm25", True)
    assert levels.read(pm, {"state": "unavailable"}) is None
    assert levels.read(pm, {"state": "12", "attributes": {"unit_of_measurement": "ppm"}}) is None
    assert (
        levels.read(pm, {"state": "12", "attributes": {"unit_of_measurement": "µg/m³"}}).value == 56
    )
    uv = Sensor("weather.home", "uv", True, attribute="uv_index")
    assert levels.read(uv, {"state": "sunny", "attributes": {}}) is None
    assert levels.read(uv, {"state": "sunny", "attributes": {"uv_index": 7.2}}).value == 7.2


# --- what is said ----------------------------------------------------------------------------


def _r(entity: str, measure: str, value: float, *, outdoor: bool = True, room: str = "") -> Reading:
    return Reading(Sensor(entity, measure, outdoor, room=room), value)


def test_a_good_day_says_nothing() -> None:
    readings = [
        _r("sensor.aqi", "aqi", 42),
        _r("sensor.grass_pollen", "pollen", 2),
        _r("sensor.uv_index", "uv", 4),
        _r("sensor.co2", "co2", 700, outdoor=False, room="Kitchen"),
    ]
    assert levels.notices(readings, Limits()) == []


def test_the_worst_of_each_is_said_most_pressing_first() -> None:
    readings = [
        _r("sensor.airnow_aqi", "aqi", 162),
        _r("sensor.purpleair_pm25", "pm25", 120),
        _r("sensor.kitchen_pm25", "pm25", 130, outdoor=False, room="Kitchen"),
        _r("sensor.tree_pollen", "pollen", 3),
        _r("sensor.grass_pollen", "pollen", 5),
        _r("sensor.uv_index", "uv", 7.4),
    ]
    assert levels.notices(readings, Limits()) == [
        {"kind": "outdoor", "band": "unhealthy", "aqi": 162},
        {"kind": "indoor", "band": "sensitive", "aqi": 130, "room": "Kitchen"},
        {"kind": "pollen", "band": "very_high", "pollen": "grass"},
        {"kind": "uv", "band": "high", "uv": 7},
    ]


def test_a_stuffy_room_is_told_to_open_a_window_only_while_the_air_outside_is_fine() -> None:
    stuffy = _r("sensor.bedroom_co2", "co2", 1400, outdoor=False, room="Bedroom")
    assert levels.notices([stuffy, _r("sensor.aqi", "aqi", 30)], Limits()) == [
        {"kind": "stuffy", "ppm": 1400, "room": "Bedroom"}
    ]
    assert [
        n["kind"] for n in levels.notices([stuffy, _r("sensor.aqi", "aqi", 180)], Limits())
    ] == ["outdoor"]


def test_the_limits_move_each_line() -> None:
    readings = [
        _r("sensor.aqi", "aqi", 60),
        _r("sensor.pollen", "pollen", 3),
        _r("sensor.uv_index", "uv", 4),
    ]
    asthma = AirSettings(outdoor_from=51, pollen_from="moderate", uv_from=3).limits()
    assert [n["kind"] for n in levels.notices(readings, asthma)] == ["outdoor", "pollen", "uv"]
    assert levels.notices(readings, AirSettings().limits()) == []


def test_no_sun_no_sunscreen_but_the_brief_says_the_days_peak() -> None:
    readings = [_r("sensor.uv_index", "uv", 9)]
    assert levels.notices(readings, Limits(), daylight=False) == []
    assert levels.notices([], Limits(), daylight=False, uv_today=8) == [
        {"kind": "uv", "band": "very_high", "uv": 8}
    ]
    room = _r("sensor.kitchen_pm25", "pm25", 200, outdoor=False, room="Kitchen")
    assert levels.notices([room], Limits(), indoor=False) == []


# --- finding the sensors ------------------------------------------------------------------


@dataclass
class Info:
    entity_id: str
    name: str = ""
    device_class: str | None = None
    unit_of_measurement: str | None = None
    area_name: str | None = None
    platform: str = ""
    entity_category: str | None = None
    disabled: bool = False

    @property
    def domain(self) -> str:
        return self.entity_id.split(".", 1)[0]


HOUSE = [
    Info("sensor.airnow_aqi", "AirNow AQI", "aqi", platform="airnow"),
    Info("sensor.vindstyrka_pm25", "Kitchen PM2.5", "pm25", "µg/m³", area_name="Kitchen"),
    Info("sensor.porch_pm25", "Porch PM2.5", "pm25", "µg/m³", area_name="Front porch"),
    Info("sensor.bedroom_co2", "Bedroom CO2", "carbon_dioxide", "ppm", area_name="Bedroom"),
    Info("sensor.home_grass_pollen", "Grass pollen"),
    Info("sensor.pollen_sensor_battery", "Pollen sensor battery", "battery", "%"),
    Info(
        "sensor.current_uv_index",
        "Current UV index",
        unit_of_measurement="UV index",
        platform="openuv",
    ),
    Info("sensor.max_uv_index", "Max UV index", unit_of_measurement="UV index", platform="openuv"),
    Info("sensor.uv_lamp_power", "UV lamp power", "power", "W"),
    Info("sensor.kitchen_pm25_diag", "PM2.5 raw", "pm25", entity_category="diagnostic"),
    Info(
        "sensor.kitchen_temperature",
        "Kitchen temperature",
        "temperature",
        "°F",
        area_name="Kitchen",
    ),
    Info("weather.forecast_home", "Home"),
]


def test_the_sensors_are_found_and_placed_from_the_registry() -> None:
    found = {s.entity_id: s for s in service.discover(HOUSE, weather="weather.forecast_home")}
    assert set(found) == {
        "sensor.airnow_aqi",
        "sensor.vindstyrka_pm25",
        "sensor.porch_pm25",
        "sensor.bedroom_co2",
        "sensor.home_grass_pollen",
        "sensor.current_uv_index",
        "sensor.max_uv_index",
        "weather.forecast_home",
    }
    assert (found["sensor.airnow_aqi"].measure, found["sensor.airnow_aqi"].outdoor) == ("aqi", True)
    kitchen = found["sensor.vindstyrka_pm25"]
    assert (kitchen.measure, kitchen.outdoor, kitchen.room) == ("pm25", False, "Kitchen")
    assert found["sensor.porch_pm25"].outdoor  # an outdoors area
    assert (found["sensor.bedroom_co2"].measure, found["sensor.bedroom_co2"].room) == (
        "co2",
        "Bedroom",
    )
    assert found["weather.forecast_home"].attribute == "uv_index"
    assert service.is_peak(found["sensor.max_uv_index"])
    assert not service.is_peak(found["sensor.current_uv_index"])


def test_the_household_places_leaves_out_and_adds_sensors() -> None:
    placed = {
        "sensor.vindstyrka_pm25": "outdoor",
        "sensor.airnow_aqi": "off",
        "sensor.garage_air": "indoor",
        "sensor.unknown_thing": "indoor",
        "sensor.balcony_air": "outdoor",
    }
    states = {
        "sensor.garage_air": {
            "state": "14",
            "attributes": {"device_class": "pm25", "friendly_name": "Garage air"},
        },
        "sensor.unknown_thing": {"state": "on", "attributes": {}},
        "sensor.balcony_air": {"state": "48", "attributes": {"unit_of_measurement": "µg/m³"}},
    }
    found = {s.entity_id: s for s in service.discover(HOUSE, placed=placed, states=states.get)}
    assert found["sensor.vindstyrka_pm25"].outdoor
    assert "sensor.airnow_aqi" not in found
    assert (found["sensor.garage_air"].measure, found["sensor.garage_air"].outdoor) == (
        "pm25",
        False,
    )
    assert "sensor.unknown_thing" not in found
    assert (found["sensor.balcony_air"].measure, found["sensor.balcony_air"].outdoor) == (
        "pm25",
        True,
    )


# --- the service ------------------------------------------------------------------------------


class States:
    def __init__(self, states: dict[str, dict[str, Any]]) -> None:
        self.states = states
        self.held: set[str] = set()

    def get(self, entity_id: str) -> dict[str, Any] | None:
        return self.states.get(entity_id)

    async def acquire(self, ids: Any) -> None:
        self.held |= set(ids)

    async def release(self, ids: Any) -> None:
        self.held -= set(ids)


class House:
    def __init__(self) -> None:
        self.alerts: dict[str, dict[str, Any]] = {}
        self.raised: list[dict[str, Any]] = []

    def raise_alert(self, **alert: Any) -> None:
        self.alerts[alert["key"]] = alert
        self.raised.append(alert)

    async def dismiss(self, key: str, *, caller: str) -> bool:
        return self.alerts.pop(key, None) is not None


class Ctx:
    def __init__(self, states: dict[str, dict[str, Any]], settings: AirSettings) -> None:
        self.states = States(states)
        self.house = House()
        self.settings = settings


def _service(
    monkeypatch: pytest.MonkeyPatch,
    states: dict,
    settings: AirSettings | None = None,
    *,
    on: bool = True,
) -> tuple[service.AirService, Ctx]:
    ctx = Ctx(states, settings or AirSettings())
    air = service.AirService(ctx, clock=lambda: datetime(2026, 6, 1, 12, 0).astimezone())
    monkeypatch.setattr(air, "on", lambda: on)
    monkeypatch.setattr(air, "settings", lambda: ctx.settings)
    monkeypatch.setattr(
        air,
        "find",
        lambda: [
            Sensor("sensor.airnow_aqi", "aqi", True),
            Sensor("sensor.kitchen_pm25", "pm25", False, room="Kitchen"),
            Sensor("sensor.current_uv_index", "uv", True),
            Sensor("sensor.max_uv_index", "uv", True),
        ],
    )
    return air, ctx


def test_the_wall_hears_the_air_now_and_the_brief_the_day(monkeypatch: pytest.MonkeyPatch) -> None:
    states = {
        "sensor.airnow_aqi": {"state": "40"},
        "sensor.kitchen_pm25": {"state": "60", "attributes": {"unit_of_measurement": "µg/m³"}},
        "sensor.current_uv_index": {"state": "1"},
        "sensor.max_uv_index": {"state": "8.6"},
        "sun.sun": {"state": "above_horizon"},
    }
    air, ctx = _service(monkeypatch, states)
    now = asyncio.run(air.now())
    assert now == [{"kind": "indoor", "band": "unhealthy", "aqi": 154, "room": "Kitchen"}]
    assert ctx.states.held == {
        "sensor.airnow_aqi",
        "sensor.kitchen_pm25",
        "sensor.current_uv_index",
        "sensor.max_uv_index",
        "sun.sun",
    }
    # The day's: no rooms, today's peak UV (the sensor's or the forecast's).
    assert asyncio.run(air.for_brief()) == [{"kind": "uv", "band": "very_high", "uv": 9}]
    assert asyncio.run(air.for_brief(uv_today=11.2)) == [
        {"kind": "uv", "band": "extreme", "uv": 11}
    ]
    ctx.settings = AirSettings(brief=False)
    assert asyncio.run(air.for_brief()) == []


def test_the_screen_shows_the_four_groups_or_which_one_is_missing() -> None:
    readings = [
        Reading(Sensor("sensor.airnow_aqi", "aqi", True), 162.0),
        Reading(Sensor("sensor.kitchen_pm25", "pm25", False, room="Kitchen"), 154.0),
        Reading(Sensor("sensor.grass_pollen", "pollen", True, name="Grass pollen"), 4.0),
        Reading(Sensor("sensor.current_uv_index", "uv", True), 6.5),
    ]
    view = levels.screen_readings(readings, Limits())
    assert view == {
        "outdoor": {"aqi": 162, "band": "unhealthy"},
        "indoor": {"aqi": 154, "band": "unhealthy", "room": "Kitchen"},
        "pollen": {"value": 4, "band": "high", "pollen": "grass"},
        "uv": {"value": 6.5, "band": "high"},
        "notices": [
            {"kind": "outdoor", "band": "unhealthy", "aqi": 162},
            {"kind": "indoor", "band": "unhealthy", "aqi": 154, "room": "Kitchen"},
            {"kind": "pollen", "band": "high", "pollen": "grass"},
            {"kind": "uv", "band": "high", "uv": 6},
        ],
    }
    # One reading: the other groups are missing, not an error.
    only_pollen = levels.screen_readings(
        [Reading(Sensor("sensor.pollen", "pollen", True), 2.0)], Limits()
    )
    assert only_pollen == {
        "outdoor": None,
        "indoor": None,
        "pollen": {"value": 2, "band": "low", "pollen": ""},
        "uv": None,
        "notices": [],
    }
    # The household's limits decide the notices, and daylight keeps UV out at night.
    view = levels.screen_readings(
        [Reading(Sensor("sensor.outdoor_aqi", "aqi", True), 120.0)],
        Limits(outdoor_aqi=151),
    )
    assert view["outdoor"] == {"aqi": 120, "band": "sensitive"}
    assert view["notices"] == []
    assert levels.screen_readings(
        [Reading(Sensor("sensor.current_uv_index", "uv", True), 9.0)],
        Limits(),
        daylight=False,
    )["notices"] == []


def test_the_service_serves_the_screen_and_is_off_with_the_feature(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    states = {
        "sensor.airnow_aqi": {"state": "40"},
        "sensor.kitchen_pm25": {"state": "60", "attributes": {"unit_of_measurement": "µg/m³"}},
        "sensor.current_uv_index": {"state": "1"},
        "sun.sun": {"state": "above_horizon"},
    }
    air, _ = _service(monkeypatch, states)
    view = asyncio.run(air.screen())
    assert view["on"] is True
    assert view["outdoor"] == {"aqi": 40, "band": "good"}
    assert view["indoor"] == {"aqi": 154, "band": "unhealthy", "room": "Kitchen"}
    assert view["uv"] == {"value": 1.0, "band": "low"}
    assert view["pollen"] is None
    assert [n["kind"] for n in view["notices"]] == ["indoor"]
    off, _ = _service(monkeypatch, states, on=False)
    assert asyncio.run(off.screen()) == {
        "on": False,
        "outdoor": None,
        "pollen": None,
        "uv": None,
        "indoor": None,
        "notices": [],
    }


def test_off_says_nothing_and_holds_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    air, ctx = _service(monkeypatch, {"sensor.airnow_aqi": {"state": "250"}}, on=False)
    assert asyncio.run(air.now()) == []
    asyncio.run(air.refresh())
    assert ctx.states.held == set()


def test_the_alert_comes_once_clears_with_a_margin_and_waits_after_a_dismiss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    states = {"sensor.airnow_aqi": {"state": "120"}, "sensor.kitchen_pm25": {"state": "5"}}
    air, ctx = _service(monkeypatch, states, AirSettings(alert=True))
    asyncio.run(air.refresh())

    def tick() -> None:
        asyncio.run(air.tick())

    tick()
    assert ctx.house.raised == []
    states["sensor.airnow_aqi"]["state"] = "165"
    tick()
    tick()
    assert [a["key"] for a in ctx.house.raised] == ["air-outdoor"]
    assert ctx.house.raised[0]["title"] == "The air outside is unhealthy"
    assert "Close the windows" in ctx.house.raised[0]["message"]
    # Just under the line: still up. Well under it: cleared.
    states["sensor.airnow_aqi"]["state"] = "148"
    tick()
    assert "air-outdoor" in ctx.house.alerts
    states["sensor.airnow_aqi"]["state"] = "90"
    tick()
    assert "air-outdoor" not in ctx.house.alerts
    # Bad again, dismissed on a wall: not raised again until it has been better.
    states["sensor.airnow_aqi"]["state"] = "170"
    tick()
    asyncio.run(ctx.house.dismiss("air-outdoor", caller="wall"))
    tick()
    assert len(ctx.house.raised) == 2
    # A room's air while the air outside is bad too: keep the windows shut.
    states["sensor.kitchen_pm25"]["state"] = "80"
    tick()
    indoor = ctx.house.raised[-1]
    assert (indoor["key"], indoor["title"]) == ("air-indoor", "Kitchen: the air is poor")
    assert "keep the windows shut" in indoor["message"]


def test_no_alert_unless_it_is_turned_on(monkeypatch: pytest.MonkeyPatch) -> None:
    air, ctx = _service(monkeypatch, {"sensor.airnow_aqi": {"state": "300"}})
    asyncio.run(air.refresh())
    asyncio.run(air.tick())
    assert ctx.house.raised == []


def test_the_alert_words_in_each_language() -> None:
    for tag in ("en-US", "de-DE", "ar", "sv-SE"):
        for key in words.WORDS["en"]:
            assert words.WORDS[tag.split("-")[0]][key]
    assert words.word("de-AT", "outdoor_message", aqi=160).startswith("Luftqualitätsindex 160")
    assert words.word("fr-FR", "indoor_title", room="Cuisine") == "Cuisine: the air is poor"
    assert (set(words.WORDS["de"]) == set(words.WORDS["en"])
            == set(words.WORDS["ar"]) == set(words.WORDS["sv"]))


# --- the leftovers (#371) ---------------------------------------------------------------------


def test_the_words_have_every_key_in_every_language() -> None:
    for lang in ("de", "ar", "ja", "zh", "zh-Hant", "sv"):
        assert set(words.WORDS[lang]) == set(words.WORDS["en"]), lang
        assert all(words.WORDS[lang].values()), lang
    assert words.word("zh-TW", "indoor_title_house") == "室內空氣差"
    assert words.word("zh-CN", "indoor_title_house") == "室内空气差"
    assert words.word("ja-JP", "outdoor_title") == "外の空気が不健康です"


def test_a_damp_or_dry_room_is_nudged_and_the_limits_move_it() -> None:
    readings = [
        _r("sensor.bath_humidity", "humidity", 72, outdoor=False, room="Bathroom"),
        _r("sensor.office_humidity", "humidity", 44, outdoor=False, room="Office"),
        _r("sensor.bedroom_humidity", "humidity", 24, outdoor=False, room="Bedroom"),
    ]
    assert levels.notices(readings, Limits()) == [
        {"kind": "damp", "humidity": 72, "room": "Bathroom"},
        {"kind": "dry", "humidity": 24, "room": "Bedroom"},
    ]
    assert levels.notices(readings, Limits(dry=20, damp=75)) == []
    assert levels.notices(readings, AirSettings(humidity=False).limits()) == []
    # No window while the air outside is bad; the humidifier still helps.
    bad = [*readings, _r("sensor.aqi", "aqi", 160)]
    assert [n["kind"] for n in levels.notices(bad, Limits())] == ["outdoor", "dry"]
    # The brief is for the day: no rooms.
    assert levels.notices(readings, Limits(), indoor=False) == []
    assert levels.read(Sensor("sensor.h", "humidity", False), {"state": "140"}) is None


def test_a_shower_is_not_a_damp_room(monkeypatch: pytest.MonkeyPatch) -> None:
    # A real house (#371): a bathroom at 90% for half an hour after each shower
    # is not a line on every wall; one that stays damp is.
    states = {"sensor.bath_humidity": {"state": "91"}, "sun.sun": {"state": "above_horizon"}}
    air, _ctx = _service(monkeypatch, states)
    clock = {"now": datetime(2026, 12, 1, 7, 0).astimezone()}
    air._clock = lambda: clock["now"]
    monkeypatch.setattr(
        air, "find", lambda: [Sensor("sensor.bath_humidity", "humidity", False, room="Bath")]
    )
    asyncio.run(air.refresh())
    assert air.lines_now() == []
    clock["now"] = clock["now"].replace(minute=30)
    assert air.lines_now() == [], "half an hour on: still the shower"
    states["sensor.bath_humidity"] = {"state": "55"}
    assert air.lines_now() == []
    states["sensor.bath_humidity"] = {"state": "70"}
    clock["now"] = clock["now"].replace(hour=8, minute=0)
    assert air.lines_now() == [], "damp again: counted from now"
    clock["now"] = clock["now"].replace(minute=44)
    assert air.lines_now() == []
    clock["now"] = clock["now"].replace(minute=45)
    assert air.lines_now() == [{"kind": "damp", "humidity": 70, "room": "Bath"}]


def test_humidity_is_found_only_in_a_room() -> None:
    house = [
        Info("sensor.bath_humidity", "Bathroom humidity", "humidity", "%", area_name="Bathroom"),
        Info("sensor.yard_humidity", "Yard humidity", "humidity", "%", area_name="Back yard"),
        Info("sensor.station_humidity", "Weather station humidity", "humidity", "%"),
        Info("sensor.met_humidity", "Humidity", "humidity", "%", platform="met", area_name="Hall"),
    ]
    found = {s.entity_id: s for s in service.discover(house)}
    assert set(found) == {"sensor.bath_humidity"}
    assert (found["sensor.bath_humidity"].measure, found["sensor.bath_humidity"].room) == (
        "humidity",
        "Bathroom",
    )
    # Placed in a room by hand, one in no area counts there.
    placed = service.discover(house, placed={"sensor.station_humidity": "indoor"})
    assert "sensor.station_humidity" in {s.entity_id for s in placed}


@pytest.mark.parametrize(
    ("notices", "hint"),
    [
        ([], ""),
        ([{"kind": "indoor", "aqi": 160}, {"kind": "stuffy"}], ""),
        ([{"kind": "uv", "band": "high"}, {"kind": "pollen", "band": "high"}], "sun"),
        ([{"kind": "pollen", "band": "high"}], "pollen"),
        ([{"kind": "outdoor", "aqi": 120}, {"kind": "uv", "band": "high"}], "inside"),
    ],
)
def test_a_kids_outside_today_hint(notices: list[dict[str, Any]], hint: str) -> None:
    assert levels.outside_hint(notices) == hint


@pytest.mark.parametrize(
    ("tag", "notice", "text"),
    [
        ("en-US", {"kind": "outdoor", "band": "unhealthy", "aqi": 162},
         "Air unhealthy, keep windows shut · AQI 162"),
        ("en-US", {"kind": "indoor", "aqi": 154, "room": "Kitchen"}, "Kitchen: air poor · AQI 154"),
        ("en-US", {"kind": "stuffy", "room": ""}, "Stuffy inside, open a window"),
        ("en-US", {"kind": "damp", "humidity": 68, "room": "Bathroom"},
         "Bathroom: damp (68%), open a window"),
        ("en-US", {"kind": "dry", "humidity": 24}, "Dry air inside (24%), run a humidifier"),
        ("en-US", {"kind": "pollen", "band": "high", "pollen": "grass"}, "Grass pollen high today"),
        ("en-US", {"kind": "pollen", "band": "very_high", "pollen": ""}, "Pollen very high today"),
        ("en-US", {"kind": "uv", "band": "high", "uv": 7}, "UV high (7), wear sunscreen"),
        ("en-US", {"kind": "uv", "band": "low", "uv": 1}, ""),
        ("en-US", {"kind": "smoke"}, ""),
        ("de-DE", {"kind": "pollen", "band": "high", "pollen": "grass"},
         "Gräserpollen heute stark"),
        ("de-DE", {"kind": "uv", "band": "very_high", "uv": 9},
         "UV sehr hoch (9), denk an Sonnencreme"),
        ("ja-JP", {"kind": "pollen", "band": "high", "pollen": "tree"}, "今日は樹木の花粉が多い"),
        ("zh-CN", {"kind": "uv", "band": "high", "uv": 7}, "紫外线强（7），请涂防晒"),
        ("zh-TW", {"kind": "stuffy", "room": "書房"}, "書房：悶，請開窗"),
        ("sv-SE", {"kind": "pollen", "band": "high", "pollen": "grass"},
         "Gräspollen hög i dag"),
        ("sv-SE", {"kind": "outdoor", "band": "unhealthy", "aqi": 162},
         "Luften är ohälsosam, håll fönstren stängda · AQI 162"),
    ],
)
def test_the_line_in_each_language(tag: str, notice: dict[str, Any], text: str) -> None:
    assert words.line(tag, notice) == text


def test_the_spoken_brief_says_it_without_the_numbers() -> None:
    day = [
        {"kind": "pollen", "band": "high", "pollen": "tree"},
        {"kind": "uv", "band": "high", "uv": 7},
    ]
    assert words.spoken("en-US", day) == "Tree pollen high today. UV high, wear sunscreen."
    assert words.spoken("ja", day) == "今日は樹木の花粉が多い。紫外線強い、日焼け止めを。"
    assert words.spoken("en-US", []) == ""
    outside = [{"kind": "outdoor", "band": "unhealthy", "aqi": 160}]
    assert words.spoken("de-DE", outside) == "Luft ungesund, Fenster zu lassen."
    assert words.spoken("sv-SE", outside) == "Luften är ohälsosam, håll fönstren stängda."


def test_a_rooms_alert_goes_to_its_room_only(monkeypatch: pytest.MonkeyPatch) -> None:
    states = {
        "sensor.airnow_aqi": {"state": "40"},
        "sensor.kitchen_pm25": {"state": "80", "attributes": {"unit_of_measurement": "µg/m³"}},
        "sensor.office_pm25": {"state": "90", "attributes": {"unit_of_measurement": "µg/m³"}},
        "sensor.hall_pm25": {"state": "5"},
    }
    air, ctx = _service(monkeypatch, states, AirSettings(alert=True))
    monkeypatch.setattr(
        air,
        "find",
        lambda: [
            Sensor("sensor.airnow_aqi", "aqi", True),
            Sensor("sensor.kitchen_pm25", "pm25", False, room="Kitchen", area="kitchen"),
            Sensor("sensor.office_pm25", "pm25", False, room="Office", area="office"),
            Sensor("sensor.hall_pm25", "pm25", False),
        ],
    )
    asyncio.run(air.refresh())
    asyncio.run(air.tick())
    raised = {a["key"]: a for a in ctx.house.raised}
    assert set(raised) == {"air-indoor-kitchen", "air-indoor-office"}
    assert raised["air-indoor-kitchen"]["rooms"] == ["kitchen"]
    assert raised["air-indoor-kitchen"]["title"] == "Kitchen: the air is poor"
    assert raised["air-indoor-office"]["rooms"] == ["office"]
    # The kitchen clears; the office stays; a sensor in no room alerts every room.
    states["sensor.kitchen_pm25"]["state"] = "5"
    states["sensor.hall_pm25"]["state"] = "100"
    asyncio.run(air.tick())
    assert set(ctx.house.alerts) == {"air-indoor-office", "air-indoor"}
    assert ctx.house.alerts["air-indoor"]["rooms"] == ["all"]
    assert ctx.house.alerts["air-indoor"]["title"] == "The air inside is poor"
    # Outside: every room.
    states["sensor.airnow_aqi"]["state"] = "200"
    asyncio.run(air.tick())
    assert ctx.house.alerts["air-outdoor"]["rooms"] == ["all"]


def test_the_area_of_a_rooms_sensor_is_kept() -> None:
    @dataclass
    class Placed(Info):
        area_id: str | None = None

    house = [
        Placed("sensor.kitchen_pm25", "PM2.5", "pm25", "µg/m³", area_name="Kitchen",
               area_id="kitchen"),
        Placed("sensor.porch_pm25", "PM2.5", "pm25", "µg/m³", area_name="Porch", area_id="porch"),
    ]
    found = {s.entity_id: s for s in service.discover(house)}
    assert found["sensor.kitchen_pm25"].area == "kitchen"
    assert found["sensor.porch_pm25"].area == ""  # outdoors: every room


def test_the_line_elsewhere_and_the_tvs_told_when_it_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    states = {
        "sensor.airnow_aqi": {"state": "40"},
        "sensor.kitchen_pm25": {"state": "5"},
        "sensor.current_uv_index": {"state": "7"},
        "sensor.max_uv_index": {"state": "8"},
        "sun.sun": {"state": "above_horizon"},
    }
    air, _ctx = _service(monkeypatch, states)
    told: list[int] = []

    async def tell() -> None:
        told.append(1)

    air.on_change(tell)
    asyncio.run(air.refresh())
    assert air.line("en-US") == {"text": "UV high (7), wear sunscreen", "kind": "uv"}
    assert air.line("de-DE")["text"] == "UV hoch (7), denk an Sonnencreme"
    asyncio.run(air.tick())
    assert told == []  # the first look is no change
    states["sensor.current_uv_index"]["state"] = "7.4"
    asyncio.run(air.tick())
    assert told == []  # the same line, another number
    states["sensor.airnow_aqi"]["state"] = "170"
    asyncio.run(air.tick())
    assert told == [1]
    assert air.line("en-US")["kind"] == "outdoor"
    monkeypatch.setattr(air, "on", lambda: False)
    assert air.line("en-US") is None


def test_a_kids_hint_uses_the_days_peak_uv(monkeypatch: pytest.MonkeyPatch) -> None:
    states = {
        "sensor.airnow_aqi": {"state": "40"},
        "sensor.kitchen_pm25": {"state": "5"},
        "sensor.current_uv_index": {"state": "0.5"},
        "sensor.max_uv_index": {"state": "2"},
        "sun.sun": {"state": "above_horizon"},
    }
    air, _ctx = _service(monkeypatch, states)
    asyncio.run(air.refresh())
    assert air.outside_today() == ""
    # The morning brief read the forecast's peak: the kid hears it too.
    asyncio.run(air.for_brief(uv_today=8.0))
    assert air.outside_today() == "sun"
    states["sensor.airnow_aqi"]["state"] = "130"
    assert air.outside_today() == "inside"


def test_a_kids_screen_gets_the_hint_in_place_of_the_outside_lines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from homeframe.api import air as air_api

    states = {
        "sensor.airnow_aqi": {"state": "40"},
        "sensor.kitchen_pm25": {"state": "60", "attributes": {"unit_of_measurement": "µg/m³"}},
        "sensor.current_uv_index": {"state": "7"},
        "sensor.max_uv_index": {"state": "8"},
        "sun.sun": {"state": "above_horizon"},
    }
    air, ctx = _service(monkeypatch, states)
    monkeypatch.setattr(air_api, "air_of", lambda _ctx: air)
    profiles = {"panel:kids-room": "kid", "panel:kitchen": "adult"}

    class Permissions:
        def policies_for(self, caller: str) -> list[Any]:
            if caller == "panel:broken":
                raise RuntimeError("unreadable")
            return [SimpleNamespace(profile=profiles[caller])] if caller in profiles else []

    ctx.permissions = Permissions()  # type: ignore[attr-defined]

    def said(panel: str) -> list[dict[str, Any]]:
        return asyncio.run(air_api.air_now(ctx=ctx, viewer=SimpleNamespace(id=panel)))["air"]

    grown_up = said("kitchen")
    assert [n["kind"] for n in grown_up] == ["indoor", "uv"]
    kid = said("kids-room")
    assert kid == [
        {"kind": "outside", "hint": "sun"},
        {"kind": "indoor", "band": "unhealthy", "aqi": 154, "room": "Kitchen"},
    ]
    assert [n["kind"] for n in said("broken")] == ["indoor", "uv"]
    # Nothing to say outside: the hint is there, empty, so the brief's lines stay out too.
    states["sensor.current_uv_index"]["state"] = "1"
    states["sensor.max_uv_index"]["state"] = "2"
    assert said("kids-room")[0] == {"kind": "outside", "hint": ""}
    monkeypatch.setattr(air, "on", lambda: False)
    assert said("kids-room") == []


def test_the_spoken_brief_says_the_air_after_the_weather() -> None:
    from homeframe.brief import words as brief_words

    brief = {
        "weather": {"temperature": 18, "condition": "sunny"},
        "events": [{"title": "Dentist", "start": "2026-06-01T09:30:00"}],
        "air": [
            {"kind": "pollen", "band": "high", "pollen": "tree"},
            {"kind": "uv", "band": "high", "uv": 7},
        ],
    }
    assert brief_words.facts(brief, ["weather", "events"]) == [
        "18° and sunny.",
        "Tree pollen high today. UV high, wear sunscreen.",
        "Dentist at 9:30.",
    ]
    # In the house's language, as the server said it.
    said = {**brief, "air_said": "Baumpollen heute stark. UV hoch, denk an Sonnencreme."}
    assert brief_words.facts(said, ["weather"])[1].startswith("Baumpollen")
    # Not without the weather, and the short voice only for bad air outside.
    assert brief_words.facts(brief, ["events"]) == ["Dentist at 9:30."]
    assert brief_words.facts(brief, ["weather"], short=True) == ["18° and sunny."]
    bad = {**brief, "air": [{"kind": "outdoor", "band": "unhealthy", "aqi": 170}]}
    assert brief_words.facts(bad, ["weather"], short=True) == [
        "18° and sunny.",
        "Air unhealthy, keep windows shut.",
    ]


def test_the_servers_lines_say_the_wall_screens_words() -> None:
    """The TVs, e-ink and the ESP32 screens say what the walls say (screens.json `air.*`)."""
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[3] / "frontend" / "src" / "i18n"
    if not root.is_dir():
        pytest.skip("only the backend is here (an installed package)")
    plain = {
        "air.stuffy": {"kind": "stuffy"},
        "air.stuffy.room": {"kind": "stuffy", "room": "{room}"},
    }
    for lang, tag in (("en", "en-US"), ("de", "de-DE"), ("ar", "ar"), ("ja", "ja"),
                      ("zh", "zh-CN"), ("zh-Hant", "zh-TW")):
        catalog = json.loads((root / lang / "screens.json").read_text())
        for key, notice in plain.items():
            assert words.line(tag, notice) == catalog[key], (lang, key)
        damp = catalog["air.damp.room"].replace("{humidity, number}", "68")
        assert words.line(tag, {"kind": "damp", "humidity": 68, "room": "{room}"}) == damp, lang
        indoor = catalog["air.indoor"].replace("{aqi, number}", "154")
        assert words.line(tag, {"kind": "indoor", "aqi": 154}) == indoor, lang
