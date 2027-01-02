"""The heating schedules' clock (#398): each thermostat set at each change.

**Only when on.** The feature (`heating_schedule`) is opt-in. While it is off,
or no schedule is on, the loop holds no entity, reads nothing from Home
Assistant and only looks at its own settings again every `TICK_MAX`.

**When it acts.** At each scheduled change, once: what was set is written
down per thermostat (`model.APPLIED_ID`, kept across restarts) with the moment
it was asked for (plan.py `Want.key`). A person who turns the thermostat up by
hand is never fought: nothing is sent again until the next change. Editing
the change in force (a new temperature for "now") sets it at once, and so does
turning a schedule on.

**Away.** Everyone out (every person Homeframe keeps is known to be away;
rules/camera.py `house_empty`), or the away switch on: `skip` leaves the
thermostat alone, `temp` sets the away temperature once. Coming home sets the
change in force.

**What is sent.** `climate.set_temperature` through the service funnel
(ha/service.py) as the server's own caller `heating:schedule`, in Home
Assistant's unit (its `get_config`, read once an hour), rounded to the
thermostat's step and kept inside its own range. A heat/cool unit is given
the schedule's temperature as its heat-to, with its cool-to moved up when it
would be too close. A thermostat that is off or cooling (`SKIP_MODES`) is
left alone for that change: a heating schedule never turns on the heat, and
never sets an air conditioner to a heating number.

**No polling.** It sleeps until the next change (at most `TICK_MAX`) and is
woken early by a saved schedule and by a person or the away switch changing.
A call that fails (Home Assistant away, the thermostat unavailable) is tried
again after `RETRY_SECONDS`.
"""

from __future__ import annotations

import asyncio
import contextlib
import time as _time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from homeframe.core.logging import get_logger
from homeframe.heating import plan
from homeframe.heating.model import FEATURE, HeatingSettings, store_of, to_unit

log = get_logger(__name__)

CALLER = "heating:schedule"
TICK_MAX = 900.0
RETRY_SECONDS = 60.0
HA_UNIT_FRESH_SECONDS = 3600.0
SKIP_MODES = frozenset({"off", "cool", "dry", "fan_only"})
SILENT = frozenset({"unavailable", "unknown", ""})
#: A heat/cool unit's cool-to is kept at least this far above its heat-to.
GAP = {"F": 4.0, "C": 2.0}


def _local_now() -> datetime:
    return datetime.now().astimezone().replace(tzinfo=None)


def ha_unit_of(config: Any, attributes: dict[str, Any] | None = None) -> str:
    """°F or °C as Home Assistant speaks: its config's unit, else a guess from
    the thermostat's own range (45-95 is Fahrenheit, 7-35 Celsius)."""
    label = ""
    if isinstance(config, dict):
        label = str((config.get("unit_system") or {}).get("temperature") or "")
    if label.endswith("C"):
        return "C"
    if label.endswith("F"):
        return "F"
    top = (attributes or {}).get("max_temp")
    if isinstance(top, (int, float)) and top < 50:
        return "C"
    return "F"


def service_data(attributes: dict[str, Any], temp: float, unit: str) -> dict[str, Any] | None:
    """What `set_temperature` is sent for `temp` (in Home Assistant's `unit`),
    or None when the thermostat already says so."""
    step = attributes.get("target_temp_step")
    if not isinstance(step, (int, float)) or step <= 0:
        step = 1.0 if unit == "F" else 0.5
    value = round(round(temp / step) * step, 1)
    low_bound, high_bound = attributes.get("min_temp"), attributes.get("max_temp")
    if isinstance(low_bound, (int, float)):
        value = max(value, float(low_bound))
    if isinstance(high_bound, (int, float)):
        value = min(value, float(high_bound))
    low, high = attributes.get("target_temp_low"), attributes.get("target_temp_high")
    if attributes.get("temperature") is None and isinstance(low, (int, float)) \
            and isinstance(high, (int, float)):
        new_high = float(high)
        if new_high < value + GAP[unit]:
            new_high = value + GAP[unit]
            if isinstance(high_bound, (int, float)):
                new_high = min(new_high, float(high_bound))
        if float(low) == value and float(high) == new_high:
            return None
        return {"target_temp_low": value, "target_temp_high": new_high}
    if attributes.get("temperature") == value:
        return None
    return {"temperature": value}


class HeatingService:
    def __init__(self, ctx: Any, *, clock: Callable[[], datetime] | None = None) -> None:
        self._ctx = ctx
        self._clock = clock or _local_now
        self._task: asyncio.Task | None = None
        self._wake: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._unlisten: Callable[[], None] | None = None
        self._held: set[str] = set()
        self._watch: set[str] = set()
        self._ha_unit: tuple[float, str] | None = None
        # The loop and a screen's save never set one thermostat twice at once.
        self._ticking = asyncio.Lock()

    # --- lifecycle --------------------------------------------------------------

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._wake = asyncio.Event()
        listen = getattr(getattr(self._ctx, "states", None), "listen", None)
        if listen is not None and self._unlisten is None:
            self._unlisten = listen(self._on_states)
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._unlisten is not None:
            self._unlisten()
            self._unlisten = None
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        await self._hold(set())

    def poke(self) -> None:
        """Look again now (a schedule or a setting was saved)."""
        if self._loop is None or self._wake is None:
            return
        with contextlib.suppress(RuntimeError):
            self._loop.call_soon_threadsafe(self._wake.set)

    def _on_states(self, changes: dict[str, Any]) -> None:
        if not self._watch.isdisjoint(changes):
            self.poke()

    async def _run(self) -> None:
        while True:
            wake = self._wake
            if wake is not None:
                wake.clear()
            try:
                delay = await self.tick()
            except Exception:  # noqa: BLE001 - the loop must not die
                log.exception("heating_tick_failed")
                delay = RETRY_SECONDS
            if wake is None:
                await asyncio.sleep(delay)
                continue
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(wake.wait(), timeout=delay)

    # --- reading ----------------------------------------------------------------

    def on(self) -> bool:
        from homeframe.features.gates import feature_on

        try:
            return feature_on(self._ctx, FEATURE)
        except Exception:  # noqa: BLE001 - unreadable switches: off
            return False

    def settings(self) -> HeatingSettings:
        return store_of(self._ctx).get()

    def _state(self, entity_id: str) -> dict[str, Any] | None:
        states = getattr(self._ctx, "states", None)
        if states is None or not entity_id:
            return None
        try:
            return states.get(entity_id)
        except Exception:  # noqa: BLE001
            return None

    def away(self, settings: HeatingSettings) -> bool:
        """Everyone out, or the away switch on. Unknown is not away."""
        if settings.away == "keep":
            return False
        if settings.away_entity:
            state = self._state(settings.away_entity)
            if state and state.get("state") == "on":
                return True
        from homeframe.rules.camera import house_empty

        try:
            return house_empty(self._ctx) is True
        except Exception:  # noqa: BLE001 - no people: nobody is away
            return False

    def _people(self) -> set[str]:
        from homeframe.rules.camera import household_entities

        try:
            return set(household_entities(self._ctx))
        except Exception:  # noqa: BLE001
            return set()

    async def _hold(self, wanted: set[str]) -> None:
        states = getattr(self._ctx, "states", None)
        if states is None or not hasattr(states, "acquire"):
            self._held = set()
            return
        add, drop = wanted - self._held, self._held - wanted
        self._held = set(wanted)
        try:
            if add:
                await states.acquire(add)
            if drop:
                await states.release(drop)
        except Exception as exc:  # noqa: BLE001 - the tick reads what it can
            log.warning("heating_hold_failed", error=str(exc))

    async def _ha_unit_for(self, attributes: dict[str, Any]) -> str:
        now = _time.monotonic()
        if self._ha_unit is not None and now - self._ha_unit[0] < HA_UNIT_FRESH_SECONDS:
            return self._ha_unit[1]
        config = None
        ha = getattr(self._ctx, "ha", None)
        if ha is not None:
            try:
                config = await ha.send_command("get_config")
            except Exception as exc:  # noqa: BLE001 - guessed from the range instead
                log.info("heating_ha_unit_unread", error=str(exc)[:200])
        unit = ha_unit_of(config, attributes)
        if config is not None:
            self._ha_unit = (now, unit)
        return unit

    # --- the tick ---------------------------------------------------------------

    async def tick(self) -> float:
        """Set what is due; the seconds until it should look again."""
        async with self._ticking:
            return await self._tick()

    async def _tick(self) -> float:
        if not self.on():
            await self._hold(set())
            self._watch = set()
            return TICK_MAX
        settings = self.settings()
        schedules = [s for s in settings.schedules if s.on]
        watch: set[str] = set()
        if settings.away != "keep" and schedules:
            watch = self._people() | ({settings.away_entity} if settings.away_entity else set())
        self._watch = watch
        await self._hold({s.entity_id for s in schedules} | watch)
        if not schedules:
            return TICK_MAX

        now = self._clock()
        away = self.away(settings)
        store = store_of(self._ctx)
        applied = dict(store.applied())
        changed = False
        delay = TICK_MAX
        for schedule in schedules:
            want = plan.wanted(schedule, settings, now, away=away)
            nxt = plan.upcoming(schedule, now)
            if nxt is not None:
                delay = min(delay, max(1.0, (nxt[0] - now).total_seconds()))
            if want is None:
                continue
            last = applied.get(schedule.entity_id) or {}
            if last.get("key") == want.key and last.get("temp") == want.temp:
                continue
            sent = await self._apply(schedule.entity_id, want.temp, settings.unit)
            if sent is None:
                delay = min(delay, RETRY_SECONDS)
                continue
            applied[schedule.entity_id] = {"key": want.key, "temp": want.temp, **sent}
            changed = True
        # A thermostat whose schedule went away is forgotten.
        kept = {s.entity_id for s in settings.schedules}
        for entity_id in [e for e in applied if e not in kept]:
            del applied[entity_id]
            changed = True
        if changed:
            store.save_applied(applied)
        return delay

    async def _apply(self, entity_id: str, temp: float, unit: str) -> dict[str, Any] | None:
        """Set `entity_id` for `temp` (°`unit`). What was done, or None to try again."""
        state = self._state(entity_id)
        if not state or str(state.get("state") or "") in SILENT:
            return None
        mode = str(state.get("state"))
        if mode in SKIP_MODES:
            log.info("heating_change_skipped", entity=entity_id, mode=mode)
            return {"skipped": mode}
        attributes = state.get("attributes") or {}
        ha_unit = await self._ha_unit_for(attributes)
        data = service_data(attributes, to_unit(temp, unit, ha_unit), ha_unit)
        if data is None:
            return {"sent": None}
        result = await self._ctx.services.call(
            "climate", "set_temperature", service_data=data,
            target={"entity_id": entity_id}, caller=CALLER,
        )
        if not result.ok:
            log.warning("heating_change_failed", entity=entity_id, error=result.error)
            return None
        log.info("heating_change_set", entity=entity_id, **data)
        return {"sent": data}

    # --- what a screen is told --------------------------------------------------

    def status(self, entity_id: str, settings: HeatingSettings | None = None) -> dict[str, Any]:
        """Now, next, and whether a hand on the thermostat holds it."""
        settings = settings or self.settings()
        schedule = settings.schedule(entity_id)
        if schedule is None:
            return {}
        now = self._clock()
        away = self.away(settings)
        want = plan.wanted(schedule, settings, now, away=away)
        nxt = plan.upcoming(schedule, now) if schedule.on else None
        held = False
        last = store_of(self._ctx).applied().get(entity_id) or {}
        sent = last.get("sent")
        state = self._state(entity_id)
        if want is not None and last.get("key") == want.key and isinstance(sent, dict) and state:
            attributes = state.get("attributes") or {}
            held = any(attributes.get(k) != v for k, v in sent.items())
        return {
            "away": away and settings.away != "keep",
            "now": {"temp": want.temp, "why": want.why} if want else None,
            "next": {"at": nxt[0].isoformat(timespec="minutes"), "temp": nxt[1].temp,
                     "in_days": (nxt[0].date() - now.date()).days}
            if nxt and not (away and settings.away != "keep") else None,
            "held": held,
        }


def heating_of(ctx: Any) -> HeatingService:
    held = getattr(ctx, "_heating_service", None)
    if held is None:
        held = HeatingService(ctx)
        ctx._heating_service = held  # noqa: SLF001
    return held
