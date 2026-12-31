"""Energy on the screens (#347): Home Assistant's energy settings and the
house's power sensors, read while the feature is on.

**What it reads.** `energy/get_prefs` names the grid's, the solar's and the
battery's statistics and, where the house set them, their power sensors
(energy/read.py `parse_prefs`). The home battery's charge is the battery
sensor on the device of a battery the energy settings name; the car is the
one car Home Assistant has (ha/vehicles.py `house_car`). Anything can be
picked by hand instead (Household → Energy, energy/settings.py).

**Holding their states.** Home Assistant streams only what is asked for
(ha/states.py): while the feature is on, the sensors are held here; off,
they are let go, and nothing is read from Home Assistant at all.

**What is said** (`now`): the house's power now, solar and what goes to the
grid, the battery's charge, today against a normal day, a good time to run
the dishwasher or laundry, and the car done charging; each only when it is
known. The morning brief gets yesterday against a normal day (`for_brief`),
and a TV's home screen one line (`tv_line`), told again when it changes.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from homeframe.core.logging import get_logger
from homeframe.energy import read, words
from homeframe.energy import settings as energy_settings

log = get_logger(__name__)

FEATURE = "energy_screens"
TICK_SECONDS = 60.0
#: The energy settings are read again this often; the hourly statistics too.
PREFS_EVERY = timedelta(minutes=10)
STATS_EVERY = timedelta(minutes=15)
#: A pathological energy config must not become an unbounded statistics query.
MAX_STATS = 25


class EnergyService:
    def __init__(self, ctx: Any, *, clock: Callable[[], datetime] | None = None) -> None:
        self._ctx = ctx
        self._clock = clock or (lambda: datetime.now().astimezone())
        self.prefs = read.Prefs()
        self.roles = read.Roles()
        self.prefs_error: str | None = None
        self._prefs_at: datetime | None = None
        self._hours: dict[datetime, float] = {}
        self._solar_hours: dict[datetime, float] = {}
        self._stats_at: datetime | None = None
        self._held: set[str] = set()
        self._task: asyncio.Task | None = None
        # The car was seen charging since it was plugged in (a charging on/off sensor).
        self._was_charging = False
        self._listeners: list[Callable[[], Awaitable[Any]]] = []
        self._tv_sent: tuple | None = None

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
        await self._hold(set())

    async def _run(self) -> None:
        while True:
            try:
                await self.refresh()
                await self.tick()
            except Exception:  # noqa: BLE001 - the loop must not die
                log.exception("energy_tick_failed")
            await asyncio.sleep(TICK_SECONDS)

    def on_change(self, listener: Callable[[], Awaitable[Any]]) -> None:
        """Called when the TVs' line changes (tv/server.py pushes every TV)."""
        self._listeners.append(listener)

    # --- reading ----------------------------------------------------------------------

    def on(self) -> bool:
        from homeframe.features.gates import feature_on

        try:
            return feature_on(self._ctx, FEATURE)
        except Exception:  # noqa: BLE001 - unreadable switches: off
            return False

    def settings(self) -> energy_settings.EnergySettings:
        return energy_settings.load(self._ctx)

    def _state(self, entity_id: str) -> dict[str, Any] | None:
        states = getattr(self._ctx, "states", None)
        if states is None or not entity_id:
            return None
        try:
            return states.get(entity_id)
        except Exception:  # noqa: BLE001
            return None

    async def _read_prefs(self) -> None:
        ha = getattr(self._ctx, "ha", None)
        if ha is None:
            return
        try:
            raw = await ha.send_command("energy/get_prefs")
        except Exception as exc:  # noqa: BLE001 - no energy dashboard: overrides only
            # The reason goes to the log only: the page needs to know it failed, not why.
            self.prefs_error = "unavailable"
            log.info("energy_prefs_unavailable", error=str(exc)[:200])
            self.prefs = read.Prefs()
            return
        self.prefs = read.parse_prefs(raw if isinstance(raw, dict) else {})
        self.prefs_error = None

    def _resolve(self) -> read.Roles:
        from homeframe.ha import vehicles

        settings = self.settings()
        registry = getattr(self._ctx, "registry", None)
        snapshot = getattr(registry, "snapshot", None)
        entities = list((getattr(snapshot, "entities", None) or {}).values())
        try:
            car = vehicles.house_car(registry) if registry is not None else {}
        except Exception:  # noqa: BLE001 - no registry yet: no car found
            car = {}
        roles = read.resolve(
            self.prefs,
            settings.entities,
            battery_level=read.battery_level_of(self.prefs, entities),
            car=car,
        )
        if settings.car_name:
            roles.car_name = settings.car_name
        return roles

    async def refresh(self, *, force: bool = False) -> None:
        """Read the energy settings and hold the sensors while the feature is on."""
        if not self.on():
            self.roles = read.Roles()
            await self._hold(set())
            return
        now = self._clock()
        if force or self._prefs_at is None or now - self._prefs_at >= PREFS_EVERY:
            await self._read_prefs()
            self._prefs_at = now
        self.roles = self._resolve()
        await self._hold(self.roles.entities())
        if force or self._stats_at is None or now - self._stats_at >= STATS_EVERY:
            await self._read_statistics(now)

    async def _hold(self, wanted: set[str]) -> None:
        states = getattr(self._ctx, "states", None)
        if states is None or wanted == self._held:
            return
        try:
            if wanted - self._held:
                await states.acquire(wanted - self._held, wait_timeout=0.5)
            if self._held - wanted:
                await states.release(self._held - wanted)
        except Exception as exc:  # noqa: BLE001 - no Home Assistant yet: again on the next tick
            log.debug("energy_acquire_failed", error=str(exc))
            return
        self._held = set(wanted)

    async def _read_statistics(self, now: datetime) -> None:
        prefs = self.prefs
        ids = list(
            dict.fromkeys(
                [
                    *prefs.imports,
                    *prefs.exports,
                    *prefs.solar,
                    *prefs.battery_out,
                    *prefs.battery_in,
                ]
            )
        )[:MAX_STATS]
        ha = getattr(self._ctx, "ha", None)
        if not ids or ha is None:
            self._hours, self._solar_hours = {}, {}
            self._stats_at = now
            return
        start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
            days=read.DAYS_BACK + 1
        )
        try:
            rows = await ha.send_command(
                "recorder/statistics_during_period",
                start_time=start.isoformat(),
                end_time=now.isoformat(),
                statistic_ids=ids,
                period="hour",
                types=["change", "sum"],
            )
        except Exception as exc:  # noqa: BLE001 - no recorder: no comparison, the rest still shows
            log.info("energy_statistics_unavailable", error=str(exc)[:200])
            self._stats_at = now
            return
        rows = rows if isinstance(rows, dict) else {}
        self._hours = read.hourly_use(prefs, rows)
        self._solar_hours = read.hourly_of(prefs.solar, rows)
        self._stats_at = now

    # --- what is said --------------------------------------------------------------------

    def _car(self) -> dict[str, Any] | None:
        roles = self.roles
        if not roles.car_charging:
            return None
        charging = self._state(roles.car_charging)
        done = read.car_done(
            charging,
            battery=self._state(roles.car_battery),
            cable=self._state(roles.car_cable) if roles.car_cable else None,
            was_charging=self._was_charging,
            now=self._clock(),
        )
        if not done:
            return None
        out: dict[str, Any] = {"done": True}
        if roles.car_name:
            out["name"] = roles.car_name
        level = read.percent(self._state(roles.car_battery)) if roles.car_battery else None
        if level is not None:
            out["battery"] = level
        return out

    def snapshot(self) -> dict[str, Any]:
        """What the screens may say now (`GET /api/energy/now`)."""
        if not self.on():
            return {"on": False}
        roles = self.roles
        out: dict[str, Any] = {"on": True}
        power = read.power_now(roles, self._state)
        if power:
            out["power"] = power
        if roles.battery_level:
            level = read.percent(self._state(roles.battery_level))
            if level is not None:
                out["battery"] = {"percent": level}
        today = read.today_against_normal(self._hours, self._clock())
        if today is not None:
            out["today"] = today
        price_state = self._state(roles.price) if roles.price else None
        cheap = read.cheap_now(price_state, self.settings().cheap_below) if price_state else None
        unit = str(((price_state or {}).get("attributes") or {}).get("unit_of_measurement") or "")
        hint = read.good_time(
            power,
            spare_w=self.settings().solar_spare_w,
            cheap=cheap,
            price=read.number(price_state),
            unit=unit,
        )
        if hint is not None:
            out["hint"] = hint
        car = self._car()
        if car is not None:
            out["car"] = car
        return out

    async def now(self) -> dict[str, Any]:
        if self.on() and self._prefs_at is None:
            # The first ask after the feature was switched on: read before answering.
            await self.refresh()
        return self.snapshot()

    async def for_brief(self) -> dict[str, Any] | None:
        """Yesterday's use against a normal day, and the solar made, for the
        morning brief; None with the feature off or nothing known."""
        if not self.on():
            return None
        if self._prefs_at is None:
            await self.refresh()
        return read.yesterday_against_normal(self._hours, self._clock(), self._solar_hours)

    def tv_line(self, tag: str | None) -> dict[str, Any] | None:
        """The TV home screen's line in `tag`'s language, or None."""
        if not self.on():
            return None
        text = words.tv_line(tag, self.snapshot())
        return {"text": text} if text else None

    def _tv_key(self) -> tuple:
        now = self.snapshot()
        today = now.get("today") or {}
        more = today.get("band") == "more"
        return (
            bool((now.get("car") or {}).get("done")),
            (now.get("hint") or {}).get("kind"),
            # In fives, so a TV is not told again every hour for a point.
            round(today.get("percent", 0) / 5) * 5 if more else None,
        )

    async def tick(self) -> None:
        """Watch the car's charging, and tell the TVs when their line changes."""
        roles = self.roles
        if roles.car_charging:
            charging = self._state(roles.car_charging)
            cable = self._state(roles.car_cable) if roles.car_cable else None
            if read.is_charging(charging):
                self._was_charging = True
            elif cable is not None and read.unplugged(cable):
                # Unplugged: the next charge starts over.
                self._was_charging = False
        key = self._tv_key()
        if self._tv_sent is None or key == self._tv_sent:
            # The first look is a baseline: every config sent from now carries it.
            self._tv_sent = key
            return
        self._tv_sent = key
        for listener in list(self._listeners):
            try:
                await listener()
            except Exception:  # noqa: BLE001 - a TV that cannot be told now is told when it asks
                log.exception("energy_tv_push_failed")

    def overview(self) -> dict[str, Any]:
        """The admin's page: the settings, what was found and from where, and the lines now."""
        settings = self.settings()
        roles = self.roles
        found: dict[str, dict[str, Any]] = {}
        for role in energy_settings.ROLES:
            entity_id = getattr(roles, role, "")
            if not entity_id:
                continue
            state = self._state(entity_id)
            found[role] = {
                "entity_id": entity_id,
                "source": "picked" if role in roles.picked else "found",
                "name": ((state or {}).get("attributes") or {}).get("friendly_name") or "",
                "state": (state or {}).get("state"),
                "unit": ((state or {}).get("attributes") or {}).get("unit_of_measurement") or "",
            }
        # The energy settings' own power sensors, which no role names.
        from_energy = sorted(
            {r.signed or r.into or r.out for r in roles.grid_rates}
            | set(roles.solar_rates)
            | set(roles.battery_rates)
        )
        return {
            "on": self.on(),
            "settings": settings.model_dump(mode="json"),
            "energy_dashboard": {
                "configured": self.prefs.configured,
                "solar": self.prefs.has_solar,
                "battery": self.prefs.has_battery,
                "power_sensors": [e for e in from_energy if e],
                "error": self.prefs_error,
            },
            "found": found,
            "now": self.snapshot(),
        }


def energy_of(ctx: Any) -> EnergyService:
    """The one service per context, made on first use (no wiring in AppContext)."""
    service = getattr(ctx, "_energy", None)
    if service is None:
        service = EnergyService(ctx)
        ctx._energy = service  # noqa: SLF001
    return service
