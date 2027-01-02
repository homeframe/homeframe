"""What a sensor's reading means: the US AQI bands, the UV index bands, pollen
levels, and the few lines worth saying (#350).

Everything here is pure: readings in, notices out. The service (air/service.py)
finds the sensors and holds their states; the screens say the notices in their
own language (frontend pages/window-air.js), the server in the house's
(air/words.py).

- **Outdoor and indoor air** is the US Air Quality Index (AirNow's scale,
  0 to 500). A sensor that gives the index (device class `aqi`: AirNow, WAQI,
  Google Air Quality, AirVisual) is read as it is; a PM2.5 sensor (device class
  `pm25`, µg/m³: PurpleAir, an IKEA Vindstyrka, an ESPHome sensor) is turned
  into the index with the EPA's breakpoints (the 2024 revision).
- **UV** is the WHO's UV index: low under 3, moderate 3 to 5, high 6 and 7,
  very high 8 to 10, extreme 11 and up.
- **Pollen** is one scale of six steps, none to very high: Google's Universal
  Pollen Index (0 to 5) as it is, Tomorrow.io's and others' words, and
  Pollen.com's 0-to-12 index (the `iqvia` integration) by its own bands.
- **Indoor CO2** in ppm: past about 1,000 a room feels stuffy, and a window
  helps (unless the air outside is bad).
- **Indoor humidity** in %: under about 30 the air is dry (a humidifier helps),
  past about 60 a room is damp, and mold likes it (a window or the fan helps,
  unless the air outside is bad) (#371).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

# --- the US AQI ------------------------------------------------------------------------

#: (upper bound, band) for the US AQI; above the last is hazardous.
AQI_BANDS: tuple[tuple[int, str], ...] = (
    (50, "good"),
    (100, "moderate"),
    (150, "sensitive"),
    (200, "unhealthy"),
    (300, "very_unhealthy"),
)
#: PM2.5 (µg/m³, 24-hour) breakpoints to the AQI, EPA 2024: (lo, hi, aqi lo, aqi hi).
PM25_BREAKPOINTS: tuple[tuple[float, float, int, int], ...] = (
    (0.0, 9.0, 0, 50),
    (9.1, 35.4, 51, 100),
    (35.5, 55.4, 101, 150),
    (55.5, 125.4, 151, 200),
    (125.5, 225.4, 201, 300),
    (225.5, 325.4, 301, 500),
)


def aqi_band(aqi: float) -> str:
    for top, band in AQI_BANDS:
        if aqi <= top:
            return band
    return "hazardous"


def pm25_to_aqi(value: float) -> int:
    """The US AQI for a PM2.5 reading; 500 past the scale."""
    if value <= 0:
        return 0
    # Readings come with one decimal at most on the EPA's table; a sensor's
    # 9.05 falls between two rows, so it is truncated to the table's step.
    concentration = int(value * 10) / 10
    for lo, hi, aqi_lo, aqi_hi in PM25_BREAKPOINTS:
        if concentration <= hi:
            return round((aqi_hi - aqi_lo) / (hi - lo) * (max(concentration, lo) - lo) + aqi_lo)
    return 500


# --- UV ------------------------------------------------------------------------------------

UV_BANDS: tuple[tuple[float, str], ...] = (
    (3, "low"),
    (6, "moderate"),
    (8, "high"),
    (11, "very_high"),
)


def uv_band(uv: float) -> str:
    for below, band in UV_BANDS:
        if uv < below:
            return band
    return "extreme"


# --- pollen --------------------------------------------------------------------------------

POLLEN_LEVELS: tuple[str, ...] = ("none", "very_low", "low", "moderate", "high", "very_high")
_POLLEN_WORDS = {
    "none": 0,
    "no": 0,
    "very_low": 1,
    "very low": 1,
    "low": 2,
    "low_medium": 2,
    "low-medium": 2,
    "moderate": 3,
    "medium": 3,
    "medium_high": 4,
    "medium-high": 4,
    "high": 4,
    "very_high": 5,
    "very high": 5,
    "extreme": 5,
}
#: Pollen.com's 0-12 index (the `iqvia` integration): (upper bound, level).
_IQVIA = ((2.4, 2), (4.8, 2), (7.2, 3), (9.6, 4))
_POLLEN_KINDS = (
    (
        "tree",
        (
            "tree",
            "birch",
            "oak",
            "alder",
            "olive",
            "hazel",
            "ash",
            "pine",
            "cedar",
            "juniper",
            "maple",
            "elm",
            "cottonwood",
            "cypress",
            "mulberry",
            "poplar",
        ),
    ),
    ("grass", ("grass",)),
    ("weed", ("weed", "ragweed", "mugwort", "plantain", "nettle", "sorrel")),
)


def pollen_level(
    state: Any, attributes: Mapping[str, Any] | None = None, *, platform: str = ""
) -> int | None:
    """0 (none) to 5 (very high), or None when the reading says nothing we know."""
    attributes = attributes or {}
    for said in (state, attributes.get("category"), attributes.get("level")):
        if isinstance(said, str):
            word = said.strip().lower().replace("_", " ")
            key = word.replace(" ", "_")
            if key in _POLLEN_WORDS:
                return _POLLEN_WORDS[key]
            if word in _POLLEN_WORDS:
                return _POLLEN_WORDS[word]
    number = _number(state)
    if number is None or number < 0:
        return None
    if platform == "iqvia":
        if number == 0:
            return 0
        for top, level in _IQVIA:
            if number <= top:
                return level
        return 5
    if number <= 5:
        return round(number)
    return None


def pollen_kind(*names: str) -> str:
    """ "tree", "grass", "weed", or "" (several, or unnamed) from an entity's id and name."""
    text = " ".join(n.lower() for n in names if n)
    found = [kind for kind, words in _POLLEN_KINDS if any(w in text for w in words)]
    return found[0] if len(found) == 1 else ""


# --- readings ------------------------------------------------------------------------------

#: What a sensor measures.
MEASURES = ("aqi", "pm25", "co2", "pollen", "uv", "humidity")
_GONE = {"", "unknown", "unavailable", "none"}


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


@dataclass(frozen=True)
class Sensor:
    """One sensor Homeframe reads: what it measures, and whether it is
    outdoors or in a room (pollen and UV are always outdoors, CO2 indoors)."""

    entity_id: str
    measure: str
    outdoor: bool
    name: str = ""
    room: str = ""
    platform: str = ""
    # A weather entity's `uv_index` attribute, not its state.
    attribute: str = ""
    # The Home Assistant area it is in (a room's id), for a room's sensor:
    # the alert goes to that room's screens only (#371).
    area: str = ""


@dataclass(frozen=True)
class Reading:
    sensor: Sensor
    # The AQI for aqi and pm25; ppm for co2; the level 0-5 for pollen; the
    # index for uv; % for humidity.
    value: float

    def to_dict(self) -> dict[str, Any]:
        s = self.sensor
        out: dict[str, Any] = {
            "entity_id": s.entity_id,
            "measure": s.measure,
            "outdoor": s.outdoor,
            "name": s.name,
            "room": s.room,
            "value": round(self.value, 1),
        }
        if s.measure in ("aqi", "pm25"):
            out["aqi"] = round(self.value)
            out["band"] = aqi_band(self.value)
        elif s.measure == "uv":
            out["band"] = uv_band(self.value)
        elif s.measure == "pollen":
            out["band"] = POLLEN_LEVELS[int(self.value)]
            out["pollen"] = pollen_kind(s.entity_id, s.name)
        return out


def read(sensor: Sensor, state: Mapping[str, Any] | None) -> Reading | None:
    """The sensor's reading now, or None (gone, unknown, not a number we read)."""
    if not state:
        return None
    attributes = state.get("attributes") or {}
    if sensor.attribute:
        raw = attributes.get(sensor.attribute)
    else:
        raw = state.get("state")
        if str(raw or "").strip().lower() in _GONE:
            return None
    if sensor.measure == "pollen":
        level = pollen_level(raw, attributes, platform=sensor.platform)
        return Reading(sensor, float(level)) if level is not None else None
    number = _number(raw)
    if number is None or number < 0:
        return None
    if sensor.measure == "pm25":
        unit = str(attributes.get("unit_of_measurement") or "").replace(" ", "").lower()
        if unit and unit not in ("µg/m³", "μg/m³", "ug/m3", "µg/m3", "μg/m3"):
            return None
        return Reading(sensor, float(pm25_to_aqi(number)))
    if sensor.measure == "humidity" and number > 100:
        return None
    return Reading(sensor, number)


# --- what is worth saying ------------------------------------------------------------------


@dataclass(frozen=True)
class Limits:
    """From when each line is said (air/settings.py holds the household's)."""

    outdoor_aqi: int = 101
    indoor_aqi: int = 101
    pollen: int = 4
    uv: float = 6
    co2: int = 1000
    #: A room's humidity, under this % (dry) and from this % (damp); None: not said.
    dry: int | None = 30
    damp: int | None = 60


def notices(
    readings: Iterable[Reading],
    limits: Limits,
    *,
    daylight: bool = True,
    uv_today: float | None = None,
    indoor: bool = True,
) -> list[dict[str, Any]]:
    """The lines worth saying now, most pressing first: bad air outdoors, then
    in a room, a stuffy room, a damp room, a dry room, high pollen, high UV.
    One of each at most, the worst. `daylight` False drops UV (no sun, no
    sunscreen); `uv_today` is the day's forecast peak, for the morning brief,
    said as well as the reading now; `indoor` False leaves the rooms out (the
    brief is for the day)."""
    readings = list(readings)
    out: list[dict[str, Any]] = []

    def worst(measures: tuple[str, ...], outdoor: bool) -> Reading | None:
        found = [
            r for r in readings if r.sensor.measure in measures and r.sensor.outdoor == outdoor
        ]
        return max(found, key=lambda r: r.value, default=None)

    outside = worst(("aqi", "pm25"), True)
    bad_outside = outside is not None and outside.value >= limits.outdoor_aqi
    if outside is not None and bad_outside:
        out.append(
            {"kind": "outdoor", "band": aqi_band(outside.value), "aqi": round(outside.value)}
        )
    if indoor:
        inside = worst(("aqi", "pm25"), False)
        if inside is not None and inside.value >= limits.indoor_aqi:
            out.append(
                {
                    "kind": "indoor",
                    "band": aqi_band(inside.value),
                    "aqi": round(inside.value),
                    "room": inside.sensor.room,
                }
            )
        stuffy = max(
            (r for r in readings if r.sensor.measure == "co2"), key=lambda r: r.value, default=None
        )
        # Opening a window is no advice while the air outside is bad.
        if stuffy is not None and stuffy.value >= limits.co2 and not bad_outside:
            out.append({"kind": "stuffy", "ppm": round(stuffy.value), "room": stuffy.sensor.room})
        rooms = [r for r in readings if r.sensor.measure == "humidity" and not r.sensor.outdoor]
        damp = max(rooms, key=lambda r: r.value, default=None)
        # A window or the fan for a damp room; neither while the air outside is bad.
        if (
            damp is not None
            and limits.damp is not None
            and damp.value >= limits.damp
            and not bad_outside
        ):
            out.append({"kind": "damp", "humidity": round(damp.value), "room": damp.sensor.room})
        dry = min(rooms, key=lambda r: r.value, default=None)
        if dry is not None and limits.dry is not None and dry.value < limits.dry:
            out.append({"kind": "dry", "humidity": round(dry.value), "room": dry.sensor.room})
    pollen = [r for r in readings if r.sensor.measure == "pollen"]
    top = max((r.value for r in pollen), default=None)
    if top is not None and top >= limits.pollen:
        kinds = sorted(
            {pollen_kind(r.sensor.entity_id, r.sensor.name) for r in pollen if r.value == top}
            - {""}
        )
        out.append(
            {
                "kind": "pollen",
                "band": POLLEN_LEVELS[int(top)],
                "pollen": kinds[0] if len(kinds) == 1 else "",
            }
        )
    uv_now = (
        max((r.value for r in readings if r.sensor.measure == "uv"), default=None)
        if daylight
        else None
    )
    uv = max((v for v in (uv_now, uv_today) if v is not None), default=None)
    if uv is not None and uv >= limits.uv:
        out.append({"kind": "uv", "band": uv_band(uv), "uv": round(uv)})
    return out


def screen_readings(
    readings: Iterable[Reading], limits: Limits, *, daylight: bool = True
) -> dict[str, Any]:
    """The current reading for each group of the air quality screen: outdoor
    air, pollen, UV and indoor air, each with its value and band, or None when
    the house has no reading for it; and the notices now from the household's
    limits (`notices`)."""
    readings = list(readings)

    def worst(measures: tuple[str, ...], outdoor: bool) -> Reading | None:
        found = [
            r for r in readings if r.sensor.measure in measures and r.sensor.outdoor == outdoor
        ]
        return max(found, key=lambda r: r.value, default=None)

    def aqi_group(reading: Reading | None) -> dict[str, Any] | None:
        if reading is None:
            return None
        out: dict[str, Any] = {"aqi": round(reading.value), "band": aqi_band(reading.value)}
        if not reading.sensor.outdoor and reading.sensor.room:
            out["room"] = reading.sensor.room
        return out

    pollen = max(
        (r for r in readings if r.sensor.measure == "pollen"), key=lambda r: r.value, default=None
    )
    uv = max((r for r in readings if r.sensor.measure == "uv"), key=lambda r: r.value, default=None)
    return {
        "outdoor": aqi_group(worst(("aqi", "pm25"), True)),
        "indoor": aqi_group(worst(("aqi", "pm25"), False)),
        "pollen": (
            None
            if pollen is None
            else {
                "value": int(pollen.value),
                "band": POLLEN_LEVELS[int(pollen.value)],
                "pollen": pollen_kind(pollen.sensor.entity_id, pollen.sensor.name),
            }
        ),
        "uv": None
        if uv is None
        else {"value": round(uv.value, 1), "band": uv_band(uv.value)},
        "notices": notices(readings, limits, daylight=daylight),
    }


#: A kid's screen's "outside today" (#371), from the day's lines: play inside
#: (bad air outside), a hat and sunscreen (strong sun), or lots of pollen.
OUTSIDE_HINTS = (("outdoor", "inside"), ("uv", "sun"), ("pollen", "pollen"))


def outside_hint(said: Iterable[Mapping[str, Any]]) -> str:
    """The one "outside today" hint for a kid's screen from `notices`' lines,
    most pressing first; "" with nothing to say about outside. Children are
    one of the AQI's sensitive groups, so the air outside past the household's
    line is already a reason to play inside."""
    kinds = {str(n.get("kind")) for n in said}
    return next((hint for kind, hint in OUTSIDE_HINTS if kind in kinds), "")
