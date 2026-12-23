"""The house's time zone, from Home Assistant, when nobody set one.

Night windows ("dark from 22:00 to 07:00"), clocks and the morning screen are
all local time. The container's clock is UTC unless `TZ` is set, and asking a
newcomer to know their zone's tz-database name is a setup step that need not
exist: Home Assistant already has it (Settings → System → General). So when
`TZ` is unset or still the compose default (UTC), the server adopts HA's on
every connect. An explicit `TZ` always wins.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from homeframe.core.logging import get_logger

log = get_logger(__name__)

# What counts as "nobody chose": unset, or the compose file's default.
UNCHOSEN = {"", "UTC", "Etc/UTC"}
_set_by_env = os.environ.get("TZ", "") not in UNCHOSEN
#: The zone this server started in (its `TZ`), before any adopted from Home Assistant.
_started_in = os.environ.get("TZ", "").lstrip(":")


def adopt(zone: str | None) -> bool:
    """Use `zone` as local time if no time zone was chosen; whether it changed."""
    if _set_by_env or not zone or os.environ.get("TZ") == zone:
        return False
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        log.warning("timezone_unknown", zone=zone)
        return False
    os.environ["TZ"] = zone
    time.tzset()
    log.info("timezone_from_home_assistant", zone=zone)
    return True


def settled() -> bool:
    """Whether the server knows its local time: `TZ` was chosen, or Home Assistant's
    zone (or the weather town's) has been adopted. Until then a server with no `TZ`
    is on UTC, whose date can be a day ahead of the house's in the evening."""
    return _set_by_env or bool(_ha_zone) or os.environ.get("TZ", "").lstrip(":") not in UNCHOSEN


def house_zone_name() -> str | None:
    """The house's zone by its tz-database name (`America/Chicago`), for a
    screen to set its own clock by (api/agent.py `timezone`); None when nobody
    chose one (`TZ` unset or the compose default, and no Home Assistant to
    ask), so a screen keeps the zone it has."""
    zone = os.environ.get("TZ", "").lstrip(":")
    if zone in UNCHOSEN:
        return None
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        return None
    return zone


#: Home Assistant's country (its config's `country`, ISO 3166), read with its zone;
#: "" until it has been read or when it is not set.
_country = ""


def ha_country() -> str:
    return _country


#: Home Assistant's longitude, degrees east, read with its zone; None until it
#: has been read or when it is not set.
_longitude: float | None = None


def ha_longitude() -> float | None:
    return _longitude


#: Japan's mains is 50 Hz in the east and 60 Hz in the west, split along a
#: line from Itoigawa to Shizuoka; this is that line's longitude, near enough
#: for a camera's anti-flicker setting (a house on the line can set it by hand).
JAPAN_SPLIT_LONGITUDE = 138.2


def japan_mains_hz() -> int | None:
    """50 or 60 for a house in Japan, by Home Assistant's longitude; None
    anywhere else, or when the longitude is not known (the agent then uses the
    region's single answer by the time zone)."""
    if house_zone_name() != "Asia/Tokyo":
        return None
    if _longitude is None or not 122.0 <= _longitude <= 154.0:
        return None
    return 50 if _longitude >= JAPAN_SPLIT_LONGITUDE else 60


#: Home Assistant's own zone and place as last read ("" / None until read).
_ha_zone = ""
_ha_place: tuple[float, float] | None = None

#: What Home Assistant's onboarding leaves when nobody changes it: UTC, or
#: Amsterdam's zone, and the house pinned in central Amsterdam.
HA_DEFAULT_ZONES = {"UTC", "Etc/UTC", "Europe/Amsterdam"}
HA_DEFAULT_PLACE = (52.3731339, 4.8903147)


def ha_place() -> dict[str, Any]:
    """Home Assistant's time zone and whether it and its location look left
    at onboarding's defaults, with the zone this server started in, for the
    admin's "looks unset" row (#296). The admin decides with the browser's
    own zone too: a house really in Amsterdam, or on UTC, is left alone."""
    place = _ha_place
    default_place = place is not None and all(
        abs(have - default) < 0.01 for have, default in zip(place, HA_DEFAULT_PLACE, strict=True))
    started = _started_in if _started_in not in UNCHOSEN else None
    return {
        "ha_time_zone": _ha_zone or None,
        "default_zone": _ha_zone in HA_DEFAULT_ZONES,
        "default_location": default_place,
        "server_time_zone": started,
    }


def _number(raw: Any) -> float | None:
    return float(raw) if isinstance(raw, (int, float)) and not isinstance(raw, bool) else None


def follower(ha: Any):
    """An on-connect hook: read HA's configuration and adopt its time zone."""

    async def follow() -> None:
        try:
            config = await ha.send_command("get_config")
        except Exception as exc:  # noqa: BLE001 - HA config is advisory here
            log.info("timezone_not_read", error=str(exc))
            return
        global _country, _longitude, _ha_zone, _ha_place
        adopt((config or {}).get("time_zone"))
        _ha_zone = str((config or {}).get("time_zone") or "").strip()
        _country = str((config or {}).get("country") or "").strip().upper()
        _longitude = _number((config or {}).get("longitude"))
        latitude = _number((config or {}).get("latitude"))
        _ha_place = (latitude, _longitude) if latitude is not None and _longitude is not None \
            else None

    return follow


def start_of_day(now: datetime, days: int = 0) -> datetime:
    """Midnight starting `now`'s day (plus `days`), with the UTC offset that midnight has.

    `now.replace(hour=0)` keeps now's offset, which is an hour off on a daylight-saving
    change day (2026-11-01: the overnight TV report started at "1:00 AM"). A zone-aware
    `now` keeps its zone; a fixed offset that is the local one (`datetime.now().astimezone()`)
    follows local time; any other fixed offset stays as it is; a naive `now` stays naive.
    """
    d = now.date() + timedelta(days=days)
    if now.tzinfo is None:
        return datetime(d.year, d.month, d.day)
    if not isinstance(now.tzinfo, timezone):
        return datetime(d.year, d.month, d.day, tzinfo=now.tzinfo)
    if now.astimezone().utcoffset() == now.utcoffset():
        # A fixed offset that is local time now: midnight takes the offset it had then.
        return datetime(d.year, d.month, d.day).astimezone()
    # Some other fixed offset: no zone rules to follow, so midnight in that offset.
    return datetime(d.year, d.month, d.day, tzinfo=now.tzinfo)
