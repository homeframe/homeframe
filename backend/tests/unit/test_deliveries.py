"""Packages (#348): the sensors found in Home Assistant, what they say, and
what the screens, the TVs, the alerts and the morning brief are told."""

from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest

from homeframe.brief import words as brief_words
from homeframe.deliveries import sources as src
from homeframe.deliveries import words
from homeframe.deliveries.service import DELIVERED_KEY, PORCH_KEY, DeliveriesService, clean_settings


def entity(entity_id: str, platform: str = "", **kw: Any) -> SimpleNamespace:
    base = {"entity_id": entity_id, "domain": entity_id.split(".")[0], "name": kw.pop("name", ""),
            "platform": platform, "device_id": None, "device_name": None, "area_name": None,
            "device_class": None, "disabled": False}
    return SimpleNamespace(**{**base, **kw})


def state(entity_id: str, value: Any, changed: float = 1000.0, **attributes: Any) -> dict[str, Any]:
    return {"entity_id": entity_id, "state": str(value), "attributes": attributes,
            "last_changed": changed}


MAIL = [
    entity("sensor.mail_usps_delivering", "mail_and_packages"),
    entity("sensor.mail_usps_delivered", "mail_and_packages"),
    entity("sensor.mail_ups_delivering", "mail_and_packages"),
    entity("sensor.mail_ups_delivered", "mail_and_packages"),
    entity("sensor.mail_amazon_packages", "mail_and_packages"),
    entity("sensor.mail_amazon_packages_delivered", "mail_and_packages"),
    entity("sensor.mail_packages_in_transit", "mail_and_packages"),
    entity("sensor.mail_packages_delivered", "mail_and_packages"),
    entity("sensor.mail_usps_mail", "mail_and_packages"),
    entity("binary_sensor.mail_updated", "mail_and_packages"),
]
TRACK = [
    entity("sensor.17track_in_transit", "seventeentrack"),
    entity("sensor.17track_delivered", "seventeentrack"),
    entity("sensor.17track_not_found", "seventeentrack"),
]
PORCH = [
    entity("binary_sensor.front_door_package_occupancy", "frigate", device_class="occupancy"),
    entity("binary_sensor.porch_package_detected", "unifiprotect", device_id="dev1",
           device_name="Porch"),
    entity("camera.porch_high", "unifiprotect", device_id="dev1"),
    entity("binary_sensor.front_door_person_occupancy", "frigate"),
    entity("binary_sensor.package_box_battery", "zha", device_class="battery"),
]


# --- finding them -----------------------------------------------------------------


def test_mail_and_packages_carriers_and_totals_are_found_and_mail_is_not() -> None:
    found = {s.entity_id: s for s in src.discover(MAIL)}
    assert found["sensor.mail_usps_delivering"].role == src.COMING
    assert found["sensor.mail_usps_delivering"].name == "USPS"
    assert found["sensor.mail_ups_delivered"].role == src.DELIVERED
    assert found["sensor.mail_amazon_packages"].role == src.COMING
    assert found["sensor.mail_amazon_packages"].name == "Amazon"
    assert found["sensor.mail_amazon_packages_delivered"].role == src.DELIVERED
    assert found["sensor.mail_packages_in_transit"].total
    assert found["sensor.mail_packages_delivered"].total
    assert "sensor.mail_usps_mail" not in found
    assert "binary_sensor.mail_updated" not in found


def test_seventeentrack_by_status() -> None:
    found = {s.entity_id: s.role for s in src.discover(TRACK)}
    assert found == {"sensor.17track_in_transit": src.ON_THE_WAY,
                     "sensor.17track_delivered": src.DELIVERED}


def test_a_cameras_package_sensor_is_the_door_with_its_camera() -> None:
    found = {s.entity_id: s for s in src.discover(PORCH, frigate=["front_door"])}
    assert set(found) == {"binary_sensor.front_door_package_occupancy",
                          "binary_sensor.porch_package_detected"}
    assert found["binary_sensor.front_door_package_occupancy"].camera == "front_door"
    # Not a Frigate camera: Home Assistant's, on the same device.
    assert found["binary_sensor.porch_package_detected"].camera == "camera.porch_high"
    assert found["binary_sensor.porch_package_detected"].name == "Porch"


def test_a_frigate_zones_package_sensor_is_the_cameras_with_the_zone() -> None:
    # A real house (#372): Frigate makes `<zone>_package_occupancy` for each zone too.
    zone = entity("binary_sensor.porch_area_package_occupancy", "frigate",
                  device_class="occupancy", name="Porch Area Package occupancy")
    found = {s.entity_id: s for s in src.discover(
        [*PORCH, zone], frigate=["front_door"], zones={"porch_area": "front_door"})}
    assert found["binary_sensor.porch_area_package_occupancy"].camera == "front_door"
    assert found["binary_sensor.porch_area_package_occupancy"].name == "Porch Area"
    # A zone Frigate does not list for any camera: no camera, not a guess.
    stray = entity("binary_sensor.gate_package_occupancy", "frigate", device_class="occupancy")
    assert src.discover([stray], frigate=["front_door"])[0].camera == ""


def test_ignored_ones_are_left_out_and_a_pick_wins() -> None:
    picked = [{"entity_id": "sensor.ups_today", "role": "coming", "name": "UPS"},
              {"entity_id": "sensor.17track_in_transit", "role": "coming", "name": ""},
              {"entity_id": "sensor.bad", "role": "nonsense"}]
    found = {s.entity_id: s for s in src.discover(
        [*TRACK, entity("sensor.ups_today")], picked=picked, ignored=["sensor.17track_delivered"])}
    assert "sensor.17track_delivered" not in found
    assert found["sensor.ups_today"].kind == "picked" and found["sensor.ups_today"].name == "UPS"
    assert found["sensor.17track_in_transit"].role == src.COMING
    assert "sensor.bad" not in found


def test_disabled_entities_are_never_found() -> None:
    assert src.discover([entity("sensor.mail_ups_delivering", "mail_and_packages",
                                disabled=True)]) == []


# --- reading them -------------------------------------------------------------------


def mail_states(**counts: int) -> dict[str, Any]:
    return {f"sensor.{k}": state(f"sensor.{k}", v) for k, v in counts.items()}


def test_the_days_total_is_the_count_and_the_carriers_name_the_delivered() -> None:
    sources = src.discover(MAIL)
    states = mail_states(mail_usps_delivering=1, mail_ups_delivering=0, mail_ups_delivered=1,
                         mail_amazon_packages=1, mail_amazon_packages_delivered=0,
                         mail_packages_in_transit=2, mail_packages_delivered=1)
    reading = src.read(sources, states)
    assert reading.coming == 2
    assert reading.delivered == {"UPS": 1}
    assert reading.delivered_total == 1


def test_carriers_alone_are_summed_and_unknown_is_nothing() -> None:
    sources = src.discover(MAIL[:6])
    states = mail_states(mail_usps_delivering=2, mail_ups_delivering="unknown",
                         mail_amazon_packages=1)
    assert src.read(sources, states).coming == 3
    assert src.read(sources, {}).coming is None


def test_a_door_sensor_that_is_on_is_a_package_there_since_it_changed() -> None:
    sources = src.discover(PORCH, frigate=["front_door"])
    states = {"binary_sensor.front_door_package_occupancy":
              state("binary_sensor.front_door_package_occupancy", "on", 1234.0)}
    (source, since), = src.read(sources, states).porch
    assert source.camera == "front_door" and since == 1234.0
    iso = {"binary_sensor.x": {"state": "on", "last_changed": "2026-12-28T10:00:00+00:00"}}
    assert src.changed_at(iso["binary_sensor.x"]) == datetime.fromisoformat(
        "2026-12-28T10:00:00+00:00").timestamp()


# --- the words ----------------------------------------------------------------------------


def test_the_line_in_english_german_arabic_and_swedish() -> None:
    view = {"on": True, "today": 2, "delivered": ["UPS", "Amazon"], "delivered_count": 2}
    assert words.line("en-US", view) == "2 packages today · Delivered: UPS and Amazon"
    assert words.line("de-DE", view) == "Heute 2 Pakete · Zugestellt: UPS und Amazon"
    assert words.line("sv-SE", view) == "2 paket i dag · Levererat: UPS och Amazon"
    assert words.line("ar", {"on": True, "today": 2}) == "طردان اليوم"
    assert words.line("ar-EG", {"on": True, "today": 5}) == "٥ طرود اليوم"
    assert words.line("en", {"on": True, "today": 1}) == "1 package today"
    assert words.line("en", {"on": True, "today": 0, "porch": {"since": 1}}) == (
        "A package is at the door")
    assert words.line("en", {"on": True, "today": 0}) == ""
    assert words.line("en", {"on": False, "today": 3}) == ""
    # A language with no words of its own: English.
    assert words.line("ko", {"on": True, "today": 3}) == "3 packages today"
    assert words.line("ja", {"on": True, "today": 3}) == "今日の荷物：3個"


def test_the_brief_says_it_when_its_part_is_on() -> None:
    facts = {"packages": {"today": 2, "delivered": ["UPS"], "porch": False}}
    said = brief_words.facts(facts, ["packages"])
    assert said == ["2 packages come today. Delivered: UPS."]
    assert brief_words.facts({}, ["packages"]) == []


def test_settings_are_cleaned() -> None:
    clean = clean_settings({"picked": [{"entity_id": "sensor.a", "role": "porch"},
                                       {"entity_id": "nope", "role": "coming"}],
                            "remind_after_minutes": 99999, "alert_porch": 1})
    assert clean["picked"] == [{"entity_id": "sensor.a", "role": "porch", "name": ""}]
    assert clean["remind_after_minutes"] == 24 * 60
    assert clean["alert_porch"] is True and clean["alert_delivered"] is False


# --- the service ------------------------------------------------------------------------


class States:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.held: set[str] = set()

    def get(self, entity_id: str) -> Any:
        return self.data.get(entity_id)

    async def acquire(self, ids: Any) -> None:
        self.held |= set(ids)

    async def release(self, ids: Any) -> None:
        self.held -= set(ids)

    def listen(self, _cb: Any) -> Any:
        return lambda: None


class House:
    def __init__(self) -> None:
        self.alerts: dict[str, dict[str, Any]] = {}

    def raise_alert(self, **kw: Any) -> None:
        self.alerts[kw["key"]] = kw

    async def dismiss(self, key: str, *, caller: str) -> bool:
        return self.alerts.pop(key, None) is not None


class Collection:
    def __init__(self) -> None:
        self.records: dict[str, Any] = {}

    def get(self, key: str) -> Any:
        if key not in self.records:
            raise KeyError(key)
        return self.records[key]

    def put(self, key: str, value: Any) -> None:
        self.records[key] = value


class Directives:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send_all(self, directive: dict[str, Any]) -> int:
        self.sent.append(directive)
        return 1


@pytest.fixture
def made(monkeypatch: pytest.MonkeyPatch):
    entities = {e.entity_id: e for e in [*MAIL, *TRACK, *PORCH, entity("weather.forecast_home")]}
    collection = Collection()
    ctx = SimpleNamespace(
        states=States(), house=House(), directives=Directives(),
        registry=SimpleNamespace(snapshot=SimpleNamespace(entities=entities)),
        store=SimpleNamespace(collection=lambda *_a, **_k: collection),
        appearance=SimpleNamespace(get=lambda: SimpleNamespace(locale="en-US")),
    )
    clock = {"now": 10_000.0}
    service = DeliveriesService(ctx, clock=lambda: clock["now"],
                                now=lambda: datetime(2026, 12, 28, 12, 0))
    monkeypatch.setattr(DeliveriesService, "on", lambda self: True)
    monkeypatch.setattr(DeliveriesService, "_frigate_names", lambda self: ["front_door"])
    monkeypatch.setattr(DeliveriesService, "_tag", lambda self: "en-US")
    return service, ctx, clock


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def put(ctx: Any, entity_id: str, value: Any, changed: float = 10_000.0, **attrs: Any) -> None:
    ctx.states.data[entity_id] = state(entity_id, value, changed, **attrs)


def test_the_view_and_its_push(made) -> None:
    service, ctx, _ = made
    put(ctx, "sensor.mail_packages_in_transit", 2)
    put(ctx, "sensor.mail_packages_delivered", 1)
    put(ctx, "sensor.mail_ups_delivered", 1)
    put(ctx, "sensor.17track_in_transit", 4)
    run(service.refresh())
    assert "sensor.mail_ups_delivered" in ctx.states.held and "sun.sun" in ctx.states.held
    view = service.view()
    assert view["today"] == 3 and view["delivered"] == ["UPS"] and view["on_the_way"] == 4
    assert ctx.directives.sent[-1] == {"type": "packages", "packages": view}
    pushes = len(ctx.directives.sent)
    run(service.evaluate())
    assert len(ctx.directives.sent) == pushes, "nothing new: nothing sent"
    assert service.tv_line("en") == {"text": "3 packages today · Delivered: UPS", "porch": False}
    assert service.brief_facts() == {"today": 3, "delivered": ["UPS"], "porch": False,
                                     "said": "3 packages come today. Delivered: UPS."}


def test_a_delivery_is_an_alert_only_when_asked_and_not_at_the_first_look(made) -> None:
    service, ctx, _ = made
    put(ctx, "sensor.mail_ups_delivered", 1)
    run(service.refresh())
    assert not ctx.house.alerts, "the first look is the baseline"
    put(ctx, "sensor.mail_ups_delivered", 2)
    run(service.evaluate())
    assert DELIVERED_KEY not in ctx.house.alerts, "off until switched on"
    run(service.save_settings({"alert_delivered": True}))
    put(ctx, "sensor.mail_amazon_packages_delivered", 1)
    run(service.evaluate())
    alert = ctx.house.alerts[DELIVERED_KEY]
    assert alert["title"] == "Package delivered" and alert["message"] == "Amazon"
    assert alert["kind"] == "package" and alert["seconds"] == 1800


def test_seventeentrack_deliveries_are_remembered_for_the_day(made) -> None:
    service, ctx, _ = made
    put(ctx, "sensor.17track_delivered", 3, packages=[{"friendly_name": "Old"}])
    run(service.save_settings({"alert_delivered": True}))
    assert service.view()["delivered"] == []
    put(ctx, "sensor.17track_delivered", 4,
        packages=[{"friendly_name": "Old"}, {"friendly_name": "Shoes"}])
    run(service.evaluate())
    assert service.view()["delivered"] == ["Shoes"]
    assert ctx.house.alerts[DELIVERED_KEY]["message"] == "Shoes"
    # Taken off the account: still delivered today.
    put(ctx, "sensor.17track_delivered", 0, packages=[])
    run(service.evaluate())
    assert service.view()["delivered"] == ["Shoes"]


def test_a_package_at_the_door_is_said_cleared_and_reminded_once(made) -> None:
    service, ctx, clock = made
    run(service.save_settings({"alert_porch": True, "remind": True,
                               "remind_after_minutes": 60}))
    door = "binary_sensor.front_door_package_occupancy"
    put(ctx, door, "off")
    put(ctx, "sun.sun", "above_horizon")
    run(service.evaluate())
    put(ctx, door, "on", changed=clock["now"])
    run(service.evaluate())
    alert = ctx.house.alerts[PORCH_KEY]
    assert alert["title"] == "A package is at the door" and alert["camera"] == "front_door"
    porch = service.view()["porch"]
    assert porch["snapshot"] == "/api/frigate/snapshot/front_door"
    assert service.tv_line("en") == {"text": "A package is at the door", "porch": True}
    # An hour on: the reminder, once.
    clock["now"] += 3600
    run(service.evaluate())
    assert ctx.house.alerts[PORCH_KEY]["title"] == "A package is still at the door"
    assert ctx.house.alerts[PORCH_KEY]["message"] == "It's been there an hour."
    said = len(service.raised)
    run(service.evaluate())
    assert len(service.raised) == said
    # Dusk: one more.
    put(ctx, "sun.sun", "below_horizon")
    run(service.evaluate())
    assert service.raised[-1][2] == "It's getting dark. Time to bring it in."
    # Brought in: the alert goes.

    async def gone() -> None:
        put(ctx, door, "off")
        await service.evaluate()
        await asyncio.sleep(0)

    run(gone())
    assert PORCH_KEY not in ctx.house.alerts
    assert service.view()["porch"] is None


def test_rain_reminds_of_a_package_that_has_settled(made) -> None:
    service, ctx, clock = made
    run(service.save_settings({"remind": True, "remind_after_minutes": 0}))
    door = "binary_sensor.front_door_package_occupancy"
    put(ctx, door, "on", changed=clock["now"])
    put(ctx, "sun.sun", "above_horizon")
    put(ctx, "weather.forecast_home", "rainy")
    run(service.evaluate())
    assert PORCH_KEY not in ctx.house.alerts, "no porch alert asked for, too soon to remind"
    clock["now"] += 400
    run(service.evaluate())
    assert ctx.house.alerts[PORCH_KEY]["message"] == "It's raining. Time to bring it in."


def test_off_says_nothing_and_holds_nothing(made, monkeypatch: pytest.MonkeyPatch) -> None:
    service, ctx, _ = made
    put(ctx, "sensor.mail_packages_in_transit", 2)
    run(service.refresh())
    assert ctx.states.held
    monkeypatch.setattr(DeliveriesService, "on", lambda self: False)
    run(service.refresh())
    assert ctx.states.held == set()
    assert service.view() == {"on": False}
    assert service.tv_line("en") is None and service.brief_facts() is None


def test_no_sources_is_on_with_nothing_to_say(made) -> None:
    service, ctx, _ = made
    ctx.registry.snapshot.entities = {}
    run(service.refresh())
    view = service.view()
    assert view["on"] is True and view["sources"] == 0 and view["today"] is None
    assert service.tv_line("en") is None


# --- #372: the cameras, the brief's language, the day kept, the phones, the picture ----------


class Permissions:
    """A house with a Guest screen (`guest`) and a phone (`viewer:sam`) that may see the cameras."""

    def get(self) -> Any:
        return SimpleNamespace(restricts_anything=True)

    def sees_cameras(self, caller: str | None) -> bool:
        return caller != "panel:guest"

    def screen_sees_cameras(self, key: str) -> bool:
        return self.sees_cameras(f"panel:{key}" if not key.startswith("viewer:") else "user:x")


class EachDirectives(Directives):
    keys = ("kitchen", "guest", "viewer:sam")

    def __init__(self) -> None:
        super().__init__()
        self.each: dict[str, list[dict[str, Any]]] = {}

    def send_each(self, shape: Any) -> int:
        for key in self.keys:
            self.each.setdefault(key, []).append(shape(key))
        return len(self.keys)


def test_a_screen_that_may_not_see_the_cameras_is_never_told_the_camera(made) -> None:
    service, ctx, clock = made
    ctx.permissions = Permissions()
    ctx.directives = EachDirectives()
    door = "binary_sensor.front_door_package_occupancy"
    put(ctx, door, "on", changed=clock["now"])
    run(service.refresh())
    assert service.view_for("panel:kitchen")["porch"]["camera"] == "front_door"
    plain = service.view_for("panel:guest")["porch"]
    assert plain["camera"] is None and plain["snapshot"] is None and plain["since"] == clock["now"]
    pushed = {key: sent[-1]["packages"]["porch"] for key, sent in ctx.directives.each.items()}
    assert pushed["kitchen"]["camera"] == "front_door"
    assert pushed["viewer:sam"]["snapshot"] == "/api/frigate/snapshot/front_door"
    assert pushed["guest"]["camera"] is None and pushed["guest"]["snapshot"] is None
    # Nothing at the door: nothing to keep from anybody, one push for all.
    put(ctx, door, "off")
    put(ctx, "sensor.mail_packages_in_transit", 2)
    run(service.evaluate())
    assert ctx.directives.sent[-1]["packages"]["today"] == 2


def test_the_brief_says_packages_in_the_houses_language(made, monkeypatch) -> None:
    service, ctx, _ = made
    monkeypatch.setattr(DeliveriesService, "_tag", lambda self: "de-DE")
    put(ctx, "sensor.mail_packages_in_transit", 2)
    run(service.refresh())
    facts = service.brief_facts()
    assert facts["said"] == "Heute kommen 2 Pakete."
    assert brief_words.facts({"packages": facts}, ["packages"]) == ["Heute kommen 2 Pakete."]
    monkeypatch.setattr(DeliveriesService, "_tag", lambda self: "ar-EG")
    put(ctx, "sensor.mail_packages_in_transit", 3)
    run(service.evaluate())
    assert service.brief_facts()["said"] == "تصل ٣ طرود اليوم."


def test_seventeentracks_day_is_kept_across_a_restart_and_starts_again_at_midnight(made) -> None:
    service, ctx, clock = made
    run(service.save_settings({"alert_delivered": True}))
    put(ctx, "sensor.17track_delivered", 3, packages=[{"friendly_name": "Old"}])
    run(service.evaluate())
    put(ctx, "sensor.17track_delivered", 4,
        packages=[{"friendly_name": "Old"}, {"friendly_name": "Shoes"}])
    run(service.evaluate())
    assert service.view()["delivered"] == ["Shoes"]
    # A restart: the day is read back, and nothing is said again.
    day = {"now": datetime(2026, 12, 28, 18, 0)}
    again = DeliveriesService(ctx, clock=lambda: clock["now"], now=lambda: day["now"])
    ctx.house.alerts.clear()
    run(again.refresh())
    assert again.view()["delivered"] == ["Shoes"]
    assert DELIVERED_KEY not in ctx.house.alerts
    # One more delivered while it was down: today's, on the screens, not alerted.
    third = DeliveriesService(ctx, clock=lambda: clock["now"], now=lambda: day["now"])
    put(ctx, "sensor.17track_delivered", 5, packages=[
        {"friendly_name": "Old"}, {"friendly_name": "Shoes"}, {"friendly_name": "Book"}])
    run(third.refresh())
    assert third.view()["delivered"] == ["Shoes", "Book"]
    assert DELIVERED_KEY not in ctx.house.alerts
    # After that, a delivery is an alert again.
    put(ctx, "sensor.17track_delivered", 6, packages=[
        {"friendly_name": "Old"}, {"friendly_name": "Shoes"}, {"friendly_name": "Book"},
        {"friendly_name": "Lamp"}])
    run(third.evaluate())
    assert ctx.house.alerts[DELIVERED_KEY]["message"] == "Lamp"
    # Midnight: a new day starts empty, and a restart the next day does not bring it back.
    day["now"] = datetime(2026, 12, 29, 0, 1)
    run(third.evaluate())
    assert third.view()["delivered"] == []
    fourth = DeliveriesService(ctx, clock=lambda: clock["now"], now=lambda: day["now"])
    run(fourth.refresh())
    assert fourth.view()["delivered"] == []


class Messages:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.canceled: list[str] = []

    def send(self, **kw: Any) -> Any:
        self.sent.append(kw)
        return SimpleNamespace(id=f"m{len(self.sent)}")

    def cancel(self, message_id: str) -> None:
        self.canceled.append(message_id)


def test_the_alerts_go_to_the_phones_only_when_asked(made, monkeypatch) -> None:
    service, ctx, clock = made
    messages = Messages()
    monkeypatch.setattr(DeliveriesService, "_messages", lambda self: messages)
    monkeypatch.setattr(DeliveriesService, "_phone_people", lambda self: ["person.sam"])
    door = "binary_sensor.front_door_package_occupancy"
    run(service.save_settings({"alert_porch": True, "alert_delivered": True}))
    put(ctx, door, "off")
    put(ctx, "sensor.mail_ups_delivered", 0)
    run(service.evaluate())
    put(ctx, door, "on", changed=clock["now"])
    run(service.evaluate())
    assert PORCH_KEY in ctx.house.alerts and messages.sent == [], "off until switched on"
    put(ctx, door, "off")
    run(service.evaluate())
    run(service.save_settings({"phones": True}))
    put(ctx, door, "on", changed=clock["now"])
    put(ctx, "sensor.mail_ups_delivered", 1)
    run(service.evaluate())
    said = {m["text"] for m in messages.sent}
    assert said == {"Package delivered · UPS", "A package is at the door"}
    assert all(m["person"] == "person.sam" and m["deliver"] == "phone" for m in messages.sent)
    assert messages.sent[0]["sender"] == "Packages"

    async def gone() -> None:
        put(ctx, door, "off")
        await service.evaluate()
        await asyncio.sleep(0)

    run(gone())
    porch_id = f"m{[m['text'] for m in messages.sent].index('A package is at the door') + 1}"
    assert messages.canceled == [porch_id], "brought in: taken off the phones"


class Frigate:
    def __init__(self, events: list[dict[str, Any]]) -> None:
        self.events_ = events
        self.asked: list[dict[str, Any]] = []

    async def events(self, **kw: Any) -> list[dict[str, Any]]:
        self.asked.append(kw)
        return self.events_


def test_the_tiles_picture_is_frigates_package_event_once_found(made) -> None:
    service, ctx, clock = made
    ctx.frigate = Frigate([
        {"id": "1735.old", "start_time": clock["now"] - 86_400, "end_time": clock["now"] - 80_000,
         "has_snapshot": True},
        {"id": "1736.pkg", "start_time": clock["now"] - 30, "end_time": None, "has_snapshot": True},
    ])
    ctx.frigate.events_.reverse()  # newest first, as Frigate answers
    door = "binary_sensor.front_door_package_occupancy"

    async def look() -> None:
        put(ctx, door, "on", changed=clock["now"])
        await service.refresh()
        for _ in range(5):
            await asyncio.sleep(0)

    run(look())
    assert ctx.frigate.asked[0] == {"camera": "front_door", "label": "package", "limit": 5}
    assert service.view()["porch"]["snapshot"] == "/api/frigate/events/1736.pkg/snapshot"

    async def gone() -> None:
        put(ctx, door, "off")
        await service.evaluate()
        put(ctx, door, "on", changed=clock["now"])
        await service.evaluate()

    ctx.frigate.events_ = []
    run(gone())
    assert service.view()["porch"]["snapshot"] == "/api/frigate/snapshot/front_door", (
        "a new visit: the camera's latest until Frigate has its event")


def test_a_home_assistant_cameras_package_is_its_snapshot(made) -> None:
    service, ctx, clock = made
    ctx.frigate = Frigate([])
    put(ctx, "binary_sensor.porch_package_detected", "on", changed=clock["now"])
    run(service.refresh())
    assert service.view()["porch"]["snapshot"] == "/api/ha-camera/snapshot/camera.porch_high"
    assert ctx.frigate.asked == [], "Frigate is not asked of Home Assistant's camera"


def test_a_second_camera_seeing_the_same_package_is_not_a_second_alert(made, monkeypatch) -> None:
    # A real house (#372): two cameras and two zones on one porch, which turn on
    # a tick apart; the door is told once a visit, and the phones once.
    service, ctx, clock = made
    messages = Messages()
    monkeypatch.setattr(DeliveriesService, "_messages", lambda self: messages)
    monkeypatch.setattr(DeliveriesService, "_phone_people", lambda self: ["person.sam"])
    run(service.save_settings({"alert_porch": True, "phones": True}))
    door = "binary_sensor.front_door_package_occupancy"
    porch = "binary_sensor.porch_package_detected"
    put(ctx, door, "off")
    put(ctx, porch, "off")
    run(service.evaluate())
    put(ctx, door, "on", changed=clock["now"])
    run(service.evaluate())
    clock["now"] += 5
    put(ctx, porch, "on", changed=clock["now"])
    run(service.evaluate())
    told = [r for r in service.raised if r[0] == PORCH_KEY]
    assert len(told) == 1
    assert [m["text"] for m in messages.sent] == ["A package is at the door"]
    # Brought in, then a new one: told again.
    put(ctx, door, "off")
    put(ctx, porch, "off")
    run(service.evaluate())
    put(ctx, porch, "on", changed=clock["now"])
    run(service.evaluate())
    assert len([r for r in service.raised if r[0] == PORCH_KEY]) == 2
