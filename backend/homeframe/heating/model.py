"""The heating schedules and their settings (#398), and where they are kept.

One record in the config collection holds every thermostat's schedule and the
house's choices about them:

- **schedules**: one per thermostat (a `climate.*` entity). Each is either a
  weekday plan and a weekend plan (`by_day` false: keys `weekdays` and
  `weekend`) or a plan for each day (`by_day` true: `mon` to `sun`). A plan is
  up to `CHANGES_MAX` changes, each a time of day and the temperature from then.
- **lock**: who may change a schedule on a screen. `anyone` is whoever may set
  that thermostat already (a Kid profile may not, docs/PERMISSIONS.md);
  `pin` asks a shared screen for a grown-up's PIN as well. An adult signed in
  on their own phone is never asked.
- **hide_from_kids**: a Kid screen or a Kid's own app is not shown the
  schedule at all (on by default).
- **away**: what happens while everyone is out (every person Homeframe keeps
  is away from home) or the away switch is on: `keep` the schedule, `skip` it
  (the thermostat is left alone until someone is back), or set `away_temp`.

Every temperature here is in `unit`, the house's own (core/locale.py
`temperature_unit`: °F for US English unless the house chose). When the house's
unit changes, the stored numbers are converted on the next read
(`in_unit`). Home Assistant's own unit can differ; the service converts at
the call (service.py).

The feature (`heating_schedule`, features/registry.yaml) is opt-in: until a
person turns it on, nothing here is read and no thermostat is touched.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from homeframe.ha.config import CONFIG_COLLECTION, HA_SCHEMA_VERSION
from homeframe.storage.json_store import RecordNotFound

FEATURE = "heating_schedule"
RECORD_ID = "heating_schedule"
#: What was last set, per thermostat (service.py): a manual change holds until the next one.
APPLIED_ID = "heating_schedule_applied"
SCHEDULES_MAX = 12
CHANGES_MAX = 6
WEEKDAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
PAIR_KEYS = ("weekdays", "weekend")
_TIME = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
_CLIMATE = re.compile(r"^climate\.[a-z0-9_]+$")

Unit = Literal["F", "C"]
#: What a schedule may ask for, by unit: wide enough for any room, never a frozen pipe.
BOUNDS: dict[str, tuple[float, float]] = {"F": (45.0, 90.0), "C": (7.0, 32.0)}
#: One press of − or + on a screen.
STEP: dict[str, float] = {"F": 1.0, "C": 0.5}


def to_unit(value: float, source: str, target: str) -> float:
    """`value` in °`source`, said in °`target`, rounded to the target's step."""
    if source == target:
        return value
    converted = value * 9 / 5 + 32 if target == "F" else (value - 32) * 5 / 9
    step = STEP[target]
    return round(round(converted / step) * step, 1)


class Change(BaseModel):
    """From `at` (a local wall time, "06:30"), the thermostat is set to `temp`."""

    at: str
    temp: float

    @field_validator("at")
    @classmethod
    def _at(cls, value: str) -> str:
        value = value.strip()
        if not _TIME.match(value):
            raise ValueError("A time is like 06:30")
        return value


class Schedule(BaseModel):
    entity_id: str
    #: Off keeps the plan and sets nothing.
    on: bool = True
    by_day: bool = False
    days: dict[str, list[Change]] = Field(default_factory=dict)

    @field_validator("entity_id")
    @classmethod
    def _entity(cls, value: str) -> str:
        if not _CLIMATE.match(value):
            raise ValueError(f"{value!r} is not a thermostat (climate.…)")
        return value

    @model_validator(mode="after")
    def _keys(self) -> Schedule:
        keys = WEEKDAY_KEYS if self.by_day else PAIR_KEYS
        unknown = set(self.days) - set(keys)
        if unknown:
            raise ValueError(f"Unknown days: {', '.join(sorted(unknown))}")
        for key in keys:
            plan = sorted(self.days.get(key) or [], key=lambda change: change.at)
            if len(plan) > CHANGES_MAX:
                raise ValueError(f"At most {CHANGES_MAX} changes a day")
            if len({change.at for change in plan}) != len(plan):
                raise ValueError("Two changes at the same time")
            self.days[key] = plan
        return self


class HeatingSettings(BaseModel):
    unit: Unit = "F"
    schedules: list[Schedule] = Field(default_factory=list, max_length=SCHEDULES_MAX)
    lock: Literal["anyone", "pin"] = "anyone"
    hide_from_kids: bool = True
    away: Literal["keep", "skip", "temp"] = "keep"
    away_temp: float = 60.0
    #: An optional switch that means "we're away" (an input_boolean for a trip).
    away_entity: str = Field(default="", max_length=255,
                             pattern=r"^(|(input_boolean|switch|binary_sensor)\.[a-z0-9_]+)$")

    @model_validator(mode="after")
    def _bounds(self) -> HeatingSettings:
        low, high = BOUNDS[self.unit]
        temps = [self.away_temp] + [c.temp for s in self.schedules
                                    for plan in s.days.values() for c in plan]
        if any(not low <= temp <= high for temp in temps):
            raise ValueError(f"Temperatures are from {low:g}° to {high:g}°{self.unit}")
        ids = [s.entity_id for s in self.schedules]
        if len(set(ids)) != len(ids):
            raise ValueError("One schedule per thermostat")
        return self

    def schedule(self, entity_id: str) -> Schedule | None:
        return next((s for s in self.schedules if s.entity_id == entity_id), None)

    def in_unit(self, unit: str) -> HeatingSettings:
        """The same settings with every temperature in °`unit`."""
        if unit == self.unit:
            return self
        data = self.model_dump()
        data["unit"] = unit
        data["away_temp"] = to_unit(self.away_temp, self.unit, unit)
        for schedule in data["schedules"]:
            for plan in schedule["days"].values():
                for change in plan:
                    change["temp"] = to_unit(change["temp"], self.unit, unit)
        return HeatingSettings.model_validate(data)


def default_schedule(entity_id: str, unit: str, *, by_day: bool = False) -> Schedule:
    """A plain start: warm when the house is up, cooler at night and while out."""
    warm, cool = (68.0, 62.0) if unit == "F" else (20.0, 17.0)
    weekdays = [Change(at="06:30", temp=warm), Change(at="08:30", temp=cool),
                Change(at="17:00", temp=warm), Change(at="22:00", temp=cool)]
    weekend = [Change(at="08:00", temp=warm), Change(at="22:30", temp=cool)]
    if by_day:
        days = {key: [c.model_copy() for c in (weekend if key in ("sat", "sun") else weekdays)]
                for key in WEEKDAY_KEYS}
    else:
        days = {"weekdays": weekdays, "weekend": weekend}
    return Schedule(entity_id=entity_id, by_day=by_day, days=days)


def blank(unit: str) -> HeatingSettings:
    """No schedules yet, in °`unit`."""
    return HeatingSettings(unit=unit, away_temp=60.0 if unit == "F" else 15.5)


def house_unit(ctx: Any) -> str:
    """The house's own temperature unit: °F for US English unless it chose."""
    from homeframe.core.locale import temperature_unit

    try:
        return temperature_unit(ctx.appearance.get())
    except Exception:  # noqa: BLE001 - no appearance yet: the US default
        return "F"


class HeatingStore:
    def __init__(self, ctx: Any) -> None:
        self._ctx = ctx
        self._col = ctx.store.collection(CONFIG_COLLECTION, current_version=HA_SCHEMA_VERSION)

    def get(self) -> HeatingSettings:
        """The settings, in the house's unit now."""
        unit = house_unit(self._ctx)
        try:
            record = self._col.get(RECORD_ID)
        except RecordNotFound:
            return blank(unit)
        record = {k: v for k, v in record.items() if k in HeatingSettings.model_fields}
        try:
            return HeatingSettings.model_validate(record).in_unit(unit)
        except ValueError:
            return blank(unit)

    def save(self, settings: HeatingSettings) -> HeatingSettings:
        self._col.put(RECORD_ID, settings.model_dump())
        return settings

    def applied(self) -> dict[str, Any]:
        try:
            record = self._col.get(APPLIED_ID)
        except RecordNotFound:
            return {}
        held = record.get("applied")
        return held if isinstance(held, dict) else {}

    def save_applied(self, applied: dict[str, Any]) -> None:
        self._col.put(APPLIED_ID, {"applied": applied})


def store_of(ctx: Any) -> HeatingStore:
    held = getattr(ctx, "_heating_store", None)
    if held is None:
        held = HeatingStore(ctx)
        ctx._heating_store = held  # noqa: SLF001
    return held
