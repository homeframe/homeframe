"""Which temperature a heating schedule asks for, and when it next changes (#398).

Pure functions of a schedule and the house's wall clock. Times are local wall
times as the household typed them ("06:30" is half past six by the kitchen
clock, on the morning the clocks change as on any other), so everything here
works in naive local datetimes. The service never sleeps longer than a
quarter of an hour (service.py `TICK_MAX`), so a clock change costs at most
that much lateness, never a missed change.

Which plan a day uses: with `by_day`, that day's own; else the weekend's on
Saturday and Sunday and the weekdays' on the rest. A change holds until the
next one, across midnight and across days: Monday's 06:30 follows Sunday's
22:30.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from homeframe.heating.model import WEEKDAY_KEYS, Change, HeatingSettings, Schedule

#: How far back and ahead a plan is looked for: a week and a day covers every shape.
SPAN_DAYS = 8


def day_key(schedule: Schedule, day: date) -> str:
    if schedule.by_day:
        return WEEKDAY_KEYS[day.weekday()]
    return "weekend" if day.weekday() >= 5 else "weekdays"


def plan_for(schedule: Schedule, day: date) -> list[Change]:
    return schedule.days.get(day_key(schedule, day)) or []


def _when(day: date, change: Change) -> datetime:
    hour, minute = change.at.split(":")
    return datetime.combine(day, time(int(hour), int(minute)))


def current(schedule: Schedule, now: datetime) -> tuple[datetime, Change] | None:
    """The change in force at `now` (naive local) and when it began, or None
    for a schedule with no changes at all."""
    for back in range(SPAN_DAYS):
        day = now.date() - timedelta(days=back)
        started = [(at, c) for c in plan_for(schedule, day) if (at := _when(day, c)) <= now]
        if started:
            return started[-1]
    return None


def upcoming(schedule: Schedule, now: datetime) -> tuple[datetime, Change] | None:
    """The next change after `now`, or None for an empty schedule."""
    for ahead in range(SPAN_DAYS):
        day = now.date() + timedelta(days=ahead)
        for change in plan_for(schedule, day):
            at = _when(day, change)
            if at > now:
                return at, change
    return None


@dataclass(frozen=True)
class Want:
    """What a thermostat should be set to now. `key` names the moment it was
    asked for: the same key is never set twice, so a hand on the thermostat
    holds until the key changes."""

    key: str
    temp: float
    why: str  # "schedule" | "away"


def wanted(schedule: Schedule, settings: HeatingSettings, now: datetime, *,
           away: bool) -> Want | None:
    """None: leave the thermostat alone (off, empty, or away with "skip")."""
    if not schedule.on:
        return None
    if away and settings.away == "skip":
        return None
    if away and settings.away == "temp":
        return Want(key="away", temp=settings.away_temp, why="away")
    found = current(schedule, now)
    if found is None:
        return None
    started, change = found
    return Want(key=started.isoformat(timespec="minutes"), temp=change.temp, why="schedule")
