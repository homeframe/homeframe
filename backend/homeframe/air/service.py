"""The house's air, pollen and UV sensors, read from Home Assistant (#350).

**Finding the sensors.** From Home Assistant's entity registry, with nothing to
set up: a sensor of device class `aqi` (AirNow, WAQI, Google Air Quality,
AirVisual) or `pm25` (PurpleAir, an IKEA Vindstyrka, an ESPHome sensor) is
air; `carbon_dioxide` is a room's CO2, `humidity` in a room its humidity
(one outdoors, or in no room, is left out: the weather says that); one named
for pollen is pollen
(Google Pollen, Tomorrow.io, Pollen.com); one named for the UV index is UV
(OpenUV, OpenWeatherMap), and so is the house's weather entity's `uv_index`
when its service gives one. An air sensor in a Home Assistant area is that
room's air, unless the area is outdoors (a porch, the garden) or the
integration only ever measures outside; one in no area is the air outside.
The household can place any sensor the other way, leave one out, or add one
Homeframe did not find (Settings → Calendars & weather → Air, pollen and UV).

**Holding their states.** Home Assistant streams only what is asked for
(ha/states.py): while the feature is on, the sensors (and `sun.sun`, for
daylight) are held here; off, they are let go.

**What is said** is air/levels.py's `notices`: the wall's line
(`GET /api/air/now`), the morning brief's (brief/service.py), and the alert,
which is opt-in on top of the feature: raised once when the air outside or in
a room reaches the alert's AQI, cleared when it is back under it by a margin,
and not raised again until then if somebody dismissed it. A room's alert goes
to that room's screens and TVs only; outside's, and one from a sensor in no
room, to every room (#371). A room is damp once its humidity has stayed past
the line for DAMP_HOLD_SECONDS, so a shower is not one.

**The line elsewhere** (#371): the TVs' info card, the e-ink faces, the basic
view and the ESP32 screens say the most pressing line in their language
(`line`, air/words.py); the spoken brief says the day's (`brief_words`). A
kid's screen gets one "outside today" hint in place of the outside lines
(`outside_today`).
"""

from __future__ import annotations

import asyncio
import contextlib
import re
from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any

from homeframe.air import levels, words
from homeframe.air import settings as air_settings
from homeframe.air.levels import Reading, Sensor
from homeframe.core.logging import get_logger

log = get_logger(__name__)

FEATURE = "air_quality"
TICK_SECONDS = 60.0
SUN = "sun.sun"
#: The alert's keys (alerts/house.py): one for outside, and one for each room
#: (`air-indoor-<area>`; `air-indoor` for the air inside a sensor in no room).
ALERT_OUTDOOR = "air-outdoor"
ALERT_INDOOR = "air-indoor"
#: An alert clears once the air is this far under its AQI, so a reading that
#: wobbles around the line does not raise it again and again.
ALERT_MARGIN = 10
#: A room is damp once it has stayed past the damp line this long: a bathroom
#: after a shower is damp for half an hour, and the fan is already on (#371).
DAMP_HOLD_SECONDS = 45 * 60

#: Integrations that only ever measure the air outside, wherever their device is.
OUTDOOR_PLATFORMS = frozenset(
    {
        "airnow",
        "waqi",
        "airvisual",
        "purpleair",
        "google_air_quality",
        "openweathermap",
        "tomorrowio",
        "accuweather",
        "pirateweather",
        "gios",
        "luftdaten",
        "sensor_community",
        "nam",
        "airly",
        "iqvia",
        "openuv",
        "met",
        "nws",
        "pollenlevels",
        "google_pollen",
    }
)
#: An area whose name says it is outdoors.
_OUTDOOR_AREA = re.compile(
    r"\b(outdoors?|outside|garden|yard|backyard|patio|porch|balcony|deck|terrace|roof)\b", re.I
)
_UV = re.compile(r"(^|[._])uv(_index)?($|_)")
_AQI = re.compile(r"(^|[._])(aqi|air_quality_index)($|_)")
_PEAK = re.compile(r"(^|[._])max(imum)?_")


def measure_of(
    entity_id: str, name: str = "", device_class: str | None = None, unit: str | None = None
) -> str | None:
    """What a sensor measures (air/levels.py MEASURES), or None."""
    domain = entity_id.split(".", 1)[0]
    if domain != "sensor":
        return None
    device_class = (device_class or "").lower()
    unit = (unit or "").strip().lower()
    text = f"{entity_id} {name}".lower()
    if device_class == "aqi":
        return "aqi"
    if device_class == "pm25":
        return "pm25"
    if device_class == "carbon_dioxide" or (unit == "ppm" and "co2" in text):
        return "co2"
    if device_class == "humidity":
        return "humidity"
    if device_class:
        # A temperature or a battery named for its pollen sensor is not pollen.
        return None
    if "pollen" in text:
        return "pollen"
    object_id = entity_id.split(".", 1)[1]
    if _UV.search(object_id) and unit in ("", "uv index", "index", "uvi"):
        return "uv"
    if _AQI.search(object_id) and unit in ("", "aqi"):
        return "aqi"
    return None


def _outdoors(measure: str, platform: str, area: str) -> bool:
    if measure in ("pollen", "uv"):
        return True
    if measure == "co2":
        return False
    if platform in OUTDOOR_PLATFORMS or _OUTDOOR_AREA.search(area or ""):
        return True
    return not area


def discover(
    entities: Iterable[Any],
    *,
    placed: dict[str, str] | None = None,
    weather: str | None = None,
    states: Callable[[str], Any] | None = None,
) -> list[Sensor]:
    """The sensors to read: those found in the registry's `entities`, placed as
    the household said (`placed`: entity id -> outdoor | indoor | off), its
    own additions, and the `weather` entity's UV when it has one."""
    placed = dict(placed or {})
    found: dict[str, Sensor] = {}
    infos = {getattr(e, "entity_id", ""): e for e in entities}
    for entity_id, info in infos.items():
        if getattr(info, "disabled", False) or getattr(info, "entity_category", None):
            continue
        measure = measure_of(
            entity_id,
            getattr(info, "name", "") or "",
            getattr(info, "device_class", None),
            getattr(info, "unit_of_measurement", None),
        )
        if measure is None:
            continue
        found[entity_id] = _sensor(entity_id, measure, info, placed.get(entity_id))
    # Added by hand: what it measures from what its state says.
    for entity_id, role in placed.items():
        if entity_id in found or role == "off":
            continue
        info = infos.get(entity_id)
        state = states(entity_id) if states is not None else None
        attributes = (state or {}).get("attributes") or {}
        measure = measure_of(
            entity_id,
            str(attributes.get("friendly_name") or getattr(info, "name", "") or ""),
            attributes.get("device_class") or getattr(info, "device_class", None),
            attributes.get("unit_of_measurement") or getattr(info, "unit_of_measurement", None),
        )
        if measure is None and levels._number((state or {}).get("state")) is not None:
            # Placed as air by the household: a reading in µg/m³ is PM2.5, one
            # with no unit the index itself.
            unit = str(attributes.get("unit_of_measurement") or "").replace(" ", "").lower()
            measure = (
                "pm25"
                if unit in ("µg/m³", "μg/m³", "ug/m3")
                else "aqi"
                if unit in ("", "aqi")
                else None
            )
        if measure is not None:
            found[entity_id] = _sensor(
                entity_id, measure, info, role, name=str(attributes.get("friendly_name") or "")
            )
    out = [
        s
        for s in found.values()
        if s is not None
        and placed.get(s.entity_id) != "off"
        # The humidity outside is the weather's: only a room's is a nudge.
        and not (s.measure == "humidity" and s.outdoor)
    ]
    if weather and placed.get(weather) != "off":
        # Read whether or not its service gives a UV index: one that does not
        # simply has no reading (and the admin lists it only with one).
        out.append(Sensor(weather, "uv", True, attribute="uv_index"))
    return sorted(out, key=lambda s: s.entity_id)


def _sensor(entity_id: str, measure: str, info: Any, role: str | None, *, name: str = "") -> Sensor:
    platform = str(getattr(info, "platform", "") or "")
    area = str(getattr(info, "area_name", "") or "")
    if role in ("outdoor", "indoor") and measure in ("aqi", "pm25", "humidity"):
        outdoor = role == "outdoor"
    else:
        outdoor = _outdoors(measure, platform, area)
    return Sensor(
        entity_id=entity_id,
        measure=measure,
        outdoor=outdoor,
        name=str(getattr(info, "name", "") or name or ""),
        room="" if outdoor else area,
        platform=platform,
        area="" if outdoor else str(getattr(info, "area_id", "") or ""),
    )


def is_peak(sensor: Sensor) -> bool:
    """OpenUV's `max_uv_index`: today's peak, said in the morning, not as the sun now."""
    return sensor.measure == "uv" and bool(_PEAK.search(sensor.entity_id.split(".", 1)[-1]))


class AirService:
    def __init__(self, ctx: Any, *, clock: Callable[[], datetime] | None = None) -> None:
        self._ctx = ctx
        self._clock = clock or (lambda: datetime.now().astimezone())
        self.sensors: list[Sensor] = []
        self._held: set[str] = set()
        self._task: asyncio.Task | None = None
        # The alerts raised and not yet back under their AQI, by key.
        self._alerted: set[str] = set()
        # Told when the lines change (the TVs' configs, tv/server.py).
        self._listeners: list[Callable[[], Any]] = []
        self._said: str | None = None
        # The day's forecast peak UV, as the morning brief last read it: (date, index).
        self._uv_today: tuple[Any, float] | None = None
        # When each room's humidity went past the damp line, by entity.
        self._damp_since: dict[str, datetime] = {}

    # --- lifecycle ------------------------------------------------------------------

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        states = getattr(self._ctx, "states", None)
        if states is not None and self._held:
            with contextlib.suppress(Exception):
                await states.release(self._held)
        self._held = set()

    async def _run(self) -> None:
        while True:
            try:
                await self.refresh()
                await self.tick()
            except Exception:  # noqa: BLE001 - the loop must not die
                log.exception("air_tick_failed")
            await asyncio.sleep(TICK_SECONDS)

    # --- the sensors ----------------------------------------------------------------

    def on(self) -> bool:
        from homeframe.features.gates import feature_on

        try:
            return feature_on(self._ctx, FEATURE)
        except Exception:  # noqa: BLE001 - unreadable switches: off
            return False

    def settings(self) -> air_settings.AirSettings:
        return air_settings.load(self._ctx)

    def _weather(self, entities: list[Any]) -> str | None:
        ids = sorted(
            getattr(e, "entity_id", "")
            for e in entities
            if getattr(e, "domain", "") == "weather" and not getattr(e, "disabled", False)
        )
        return (
            "weather.forecast_home" if "weather.forecast_home" in ids else (ids[0] if ids else None)
        )

    def find(self) -> list[Sensor]:
        snapshot = getattr(getattr(self._ctx, "registry", None), "snapshot", None)
        entities = list((getattr(snapshot, "entities", None) or {}).values())
        states = getattr(self._ctx, "states", None)
        return discover(
            entities,
            placed=self.settings().sensors,
            weather=self._weather(entities),
            states=states.get if states is not None else None,
        )

    async def refresh(self) -> None:
        """Find the sensors again and hold their states while the feature is on."""
        on = self.on()
        try:
            self.sensors = self.find() if on else []
        except Exception:  # noqa: BLE001 - keep the sensors we had
            log.exception("air_discover_failed")
            return
        wanted = {s.entity_id for s in self.sensors}
        if on:
            # Added by hand and not read yet: held, so its state says what it measures.
            wanted |= {e for e, role in self.settings().sensors.items() if role != "off"}
        if wanted:
            wanted.add(SUN)
        states = getattr(self._ctx, "states", None)
        if states is None:
            return
        try:
            if wanted - self._held:
                await states.acquire(wanted - self._held)
            if self._held - wanted:
                await states.release(self._held - wanted)
        except Exception as exc:  # noqa: BLE001 - no Home Assistant yet: again on the next tick
            log.debug("air_acquire_failed", error=str(exc))
            return
        if wanted != self._held:
            log.info(
                "air_sensors",
                sensors=[
                    (s.entity_id, s.measure, "out" if s.outdoor else "in") for s in self.sensors
                ],
            )
        self._held = wanted

    def readings(self, *, peak: bool = False) -> list[Reading]:
        states = getattr(self._ctx, "states", None)
        if states is None:
            return []
        out = []
        for sensor in self.sensors:
            if is_peak(sensor) and not peak:
                continue
            reading = levels.read(sensor, states.get(sensor.entity_id))
            if reading is not None:
                out.append(reading)
        return self._settled(out)

    def _settled(self, readings: list[Reading]) -> list[Reading]:
        """Less a room's humidity that went past the damp line under
        DAMP_HOLD_SECONDS ago: a shower is not a damp room."""
        try:
            damp = self.settings().limits().damp
        except Exception:  # noqa: BLE001 - no settings: as they are
            return readings
        now = self._clock()
        out, high = [], set()
        for reading in readings:
            s = reading.sensor
            if s.measure != "humidity" or s.outdoor or damp is None or reading.value < damp:
                out.append(reading)
                continue
            high.add(s.entity_id)
            since = self._damp_since.setdefault(s.entity_id, now)
            if (now - since).total_seconds() >= DAMP_HOLD_SECONDS:
                out.append(reading)
        for entity_id in set(self._damp_since) - high:
            del self._damp_since[entity_id]
        return out

    def daylight(self) -> bool:
        states = getattr(self._ctx, "states", None)
        sun = states.get(SUN) if states is not None else None
        if sun and sun.get("state") in ("above_horizon", "below_horizon"):
            return sun["state"] == "above_horizon"
        return 8 <= self._clock().hour < 19

    # --- what is said ---------------------------------------------------------------

    async def now(self) -> list[dict[str, Any]]:
        """The wall's lines now; [] with the feature off or nothing worth saying."""
        if not self.on():
            return []
        if not self._held:
            await self.refresh()
        return levels.notices(self.readings(), self.settings().limits(), daylight=self.daylight())

    async def for_brief(self, uv_today: float | None = None) -> list[dict[str, Any]]:
        """The morning brief's: the day's, outdoors (the rooms change by the hour)."""
        if not self.on():
            return []
        settings = self.settings()
        if not settings.brief:
            return []
        if uv_today is not None:
            self._uv_today = (self._clock().date(), float(uv_today))
        if not self._held:
            await self.refresh()
        return levels.notices(
            self.readings(peak=True), settings.limits(), uv_today=uv_today, indoor=False
        )

    def brief_words(self, notices: list[dict[str, Any]]) -> str:
        """The brief's air in a sentence or two, in the house's language, for
        its spoken words (brief/words.py `_air`)."""
        return words.spoken(self._language(), notices)

    def outside_today(self) -> str:
        """A kid's screen's "outside today" hint (air/levels.py `outside_hint`):
        the day's, outdoors: the air now, today's pollen, and the day's peak
        UV (the brief's forecast, today's, or a peak sensor) or the sun now.
        "" with the feature off or nothing to say."""
        if not self.on():
            return ""
        uv_today = None
        if self._uv_today is not None and self._uv_today[0] == self._clock().date():
            uv_today = self._uv_today[1]
        said = levels.notices(
            self.readings(peak=True),
            self.settings().limits(),
            daylight=self.daylight(),
            uv_today=uv_today,
            indoor=False,
        )
        return levels.outside_hint(said)

    async def screen(self) -> dict[str, Any]:
        """The air quality screen's readings: outdoor air, pollen, UV and indoor
        air, each with its value and band or null when missing, and the notices
        now from the household's limits. `on: false` with the feature off."""
        if not self.on():
            return {
                "on": False,
                "outdoor": None,
                "pollen": None,
                "uv": None,
                "indoor": None,
                "notices": [],
            }
        if not self._held:
            await self.refresh()
        readings = self.readings()
        settings = self.settings()
        return {
            "on": True,
            **levels.screen_readings(readings, settings.limits(), daylight=self.daylight()),
        }

    def lines_now(self) -> list[dict[str, Any]]:
        """The lines now from the sensors as held (no refresh): [] with the feature off."""
        if not self.on():
            return []
        return levels.notices(self.readings(), self.settings().limits(), daylight=self.daylight())

    def line(self, tag: str | None) -> dict[str, Any] | None:
        """The most pressing line now, in `tag`'s language (air/words.py
        `line`): `{"text", "kind"}` for a TV's info card, an e-ink face, the
        basic view and an ESP32 screen; None with nothing to say."""
        for notice in self.lines_now():
            text = words.line(tag, notice)
            if text:
                return {"text": text, "kind": notice["kind"]}
        return None

    def on_change(self, listener: Callable[[], Any]) -> None:
        """`listener()` when the lines change (checked each tick)."""
        self._listeners.append(listener)

    async def _tell(self) -> None:
        # By what the lines say, not their numbers: a PM2.5 sensor moves every
        # minute, and every TV is sent its config again on a change.
        said = repr([(n.get("kind"), n.get("band"), n.get("room")) for n in self.lines_now()])
        if said == self._said:
            return
        first = self._said is None
        self._said = said
        if first:
            return
        for listener in list(self._listeners):
            try:
                result = listener()
                if asyncio.iscoroutine(result):
                    await result
            except Exception:  # noqa: BLE001 - one listener must not stop the rest
                log.exception("air_listener_failed")

    def overview(self) -> dict[str, Any]:
        """The admin's page: the settings, every sensor with its reading, and the lines now."""
        states = getattr(self._ctx, "states", None)
        on = self.on()
        # Off: what turning it on would read (their readings only where a board holds them).
        try:
            found = self.sensors if on else self.find()
        except Exception:  # noqa: BLE001 - no registry yet: nothing found
            found = []
        sensors = []
        for sensor in found:
            reading = levels.read(
                sensor, states.get(sensor.entity_id) if states is not None else None
            )
            row: dict[str, Any] = {
                "entity_id": sensor.entity_id,
                "measure": sensor.measure,
                "outdoor": sensor.outdoor,
                "name": sensor.name,
                "room": sensor.room,
                "peak": is_peak(sensor),
                "weather": bool(sensor.attribute),
            }
            if reading is None and sensor.attribute:
                continue
            if reading is not None:
                row.update(
                    {
                        k: v
                        for k, v in reading.to_dict().items()
                        if k in ("value", "aqi", "band", "pollen")
                    }
                )
            sensors.append(row)
        settings = self.settings()
        return {
            "on": on,
            "settings": settings.model_dump(mode="json"),
            "sensors": sensors,
            "notices": levels.notices(self.readings(), settings.limits(), daylight=self.daylight()),
        }

    # --- the alert ------------------------------------------------------------------

    def _language(self) -> str:
        try:
            from homeframe.core.locale import house_locale

            return house_locale(self._ctx.appearance.get())
        except Exception:  # noqa: BLE001 - English, never a lost alert
            return "en-US"

    async def tick(self) -> None:
        await self._tell()
        house = getattr(self._ctx, "house", None)
        if house is None:
            return
        settings = self.settings()
        armed = settings.alert and self.on()
        readings = [
            r for r in (self.readings() if armed else []) if r.sensor.measure in ("aqi", "pm25")
        ]
        # The worst reading outside, and in each room (by its area; "" for a
        # sensor in no room, which is the house's).
        worst: dict[str, Reading] = {}
        for reading in readings:
            key = (
                ALERT_OUTDOOR
                if reading.sensor.outdoor
                else f"{ALERT_INDOOR}-{reading.sensor.area}"
                if reading.sensor.area
                else ALERT_INDOOR
            )
            if key not in worst or reading.value > worst[key].value:
                worst[key] = reading
        tag = self._language()
        outside = worst.get(ALERT_OUTDOOR)
        bad_outside = outside is not None and outside.value >= settings.alert_from
        for key in sorted(self._alerted | set(worst)):
            reading = worst.get(key)
            value = reading.value if reading is not None else None
            if key in self._alerted:
                if value is None or value < settings.alert_from - ALERT_MARGIN:
                    self._alerted.discard(key)
                    if key in getattr(house, "alerts", {}):
                        await house.dismiss(key, caller="air")
                continue
            if reading is None or value is None or value < settings.alert_from:
                continue
            aqi = round(value)
            rooms: list[str] = ["all"]
            if key == ALERT_OUTDOOR:
                title = words.word(tag, "outdoor_title")
                message = words.word(tag, "outdoor_message", aqi=aqi)
            else:
                room = reading.sensor.room
                title = (
                    words.word(tag, "indoor_title", room=room)
                    if room
                    else words.word(tag, "indoor_title_house")
                )
                message = words.word(tag, "indoor_shut" if bad_outside else "indoor_open", aqi=aqi)
                if reading.sensor.area:
                    # The room's own screens and TVs, not the whole house's.
                    rooms = [reading.sensor.area.lower()]
            house.raise_alert(
                key=key, title=title, message=message, kind="info", severity="warn", rooms=rooms
            )
            self._alerted.add(key)
            log.info("air_alert_raised", key=key, aqi=aqi, rooms=rooms)


def air_of(ctx: Any) -> AirService:
    """The one service per context, made on first use (no wiring in AppContext)."""
    service = getattr(ctx, "_air", None)
    if service is None:
        service = AirService(ctx)
        ctx._air = service  # noqa: SLF001
    return service
