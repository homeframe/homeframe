"""Internet time (#345): a kid's devices counted against their internet
minutes, a heads-up before the end, and the devices paused at the router
when the time is up, at bedtime, while chores come first, or when a grown-up
pauses them.

The minutes are the shared allowance ledger's (allowance/, kind "internet"):
a kid's daily internet minutes, what rewards and grown-ups add, "chores
first", bedtime, and until when bedtime lasts in the morning. This module is
only what is the network's own:

- **Is it online?** Read from the entity the admin picked for each device
  (model.py `NetDevice.online`): a router's device tracker (home), or a
  data-rate sensor at or above a number. A kid on two devices at once is
  counted once: the time is theirs, not the devices'. A device with nothing
  to say it is online is never counted, only blocked.
- **The heads-up.** `warn_minutes` before the end (the ledger's setting,
  shared with the TV and the consoles), a note on the kid's phone, while it
  still has the internet. At the end the same again, saying the time is up,
  that chores come first, or that it is bedtime.
- **Blocking.** A minute after that (`GRACE_SECONDS`), each of the kid's
  devices is blocked the way the admin said: its router switch turned off
  (UniFi Network, FRITZ!Box Tools) or on (a firewall rule), or the house's
  script run with `blocked: true`. When the time opens again (a reward, a
  grown-up's minutes, the chores done, the morning), each is let go the
  same way. Only what this module blocked is let go: a device the parents
  blocked in the router's own app stays blocked. What it blocked is kept
  (`BLOCKED_ID`), so a restart neither forgets to let a device go nor
  blocks it twice; a switch that reads as let go while it should be blocked
  (somebody flipped it in the router's app, the router restarted) is
  blocked again, at most once every `RETRY_SECONDS`.
- **Pausing.** A grown-up pauses a kid's internet from the chart (their PIN
  on a wall) or by voice, until a time or until resumed (`PAUSES_ID`). A
  pause blocks at once, with no minute's grace; resuming lifts only the
  pause, never a day that is over.
- **Off.** With the feature switched off (`internet_time`), nothing is
  counted or blocked, and whatever this module blocked is let go.

All of it runs on the event loop, as consoles/service.py does.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeframe.allowance.service import allowance_of
from homeframe.core.logging import get_logger
from homeframe.ha.config import CONFIG_COLLECTION, HA_SCHEMA_VERSION
from homeframe.internet.model import FEATURE, KIND, InternetSetup, NetDevice
from homeframe.storage.json_store import RecordNotFound, StorageError

log = get_logger(__name__)

SETUP_ID = "internet_time"
#: The devices this module blocked, and how (so they are let go the same way).
BLOCKED_ID = "internet_time_blocked"
#: The kids a grown-up paused, and until when.
PAUSES_ID = "internet_time_pauses"
#: How often the devices are counted and looked at.
TICK_SECONDS = 15.0
#: How long "time is up" shows on the phone before the devices are blocked.
GRACE_SECONDS = 60.0
#: A failed call to the router, or a switch somebody flipped back, is tried
#: again after this long.
RETRY_SECONDS = 120.0
#: The longest pause with an end; longer is "until resumed".
MOST_PAUSE = timedelta(days=1)
#: Who calls Home Assistant, as the audit and the permissions see it.
CALLER = "internet_time"


class InternetError(Exception):
    def __init__(self, code: str, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


@dataclass
class _Told:
    """What one kid has been told about one day."""

    key: tuple[str, str]
    warned: bool = False
    up_at: float | None = None


class InternetTime:
    def __init__(self, ctx: Any, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._ctx = ctx
        self._col = ctx.store.collection(CONFIG_COLLECTION, current_version=HA_SCHEMA_VERSION)
        self._clock = clock
        self.ledger = allowance_of(ctx)
        # Person -> when their seconds were last counted, while a device of theirs is online.
        self._since: dict[str, float] = {}
        # Device id -> how it was blocked (kept: `BLOCKED_ID`).
        self._blocked: dict[str, dict[str, Any]] = self._read(BLOCKED_ID, "devices")
        # Person -> their pause (kept: `PAUSES_ID`).
        self._pauses: dict[str, dict[str, Any]] = self._read(PAUSES_ID, "pauses")
        # Device id -> not before when (on `clock`) it is called again.
        self._retry: dict[str, float] = {}
        # Device id -> not before when (on `clock`) a switch flipped back is blocked again.
        self._reassert: dict[str, float] = {}
        self._told: dict[str, _Told] = {}
        self._interest: set[str] = set()
        self._unlisten: Callable[[], None] | None = None
        self._task: asyncio.Task | None = None
        self._wake: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._calls: set[asyncio.Task] = set()

    # --- what is kept ---------------------------------------------------------

    def _read(self, record_id: str, field: str) -> dict[str, dict[str, Any]]:
        try:
            record = self._col.get(record_id)
        except RecordNotFound:
            return {}
        except StorageError as exc:
            log.error("internet_time_unreadable", record=record_id, error=str(exc))
            return {}
        values = record.get(field)
        if not isinstance(values, dict):
            return {}
        return {str(k): dict(v) for k, v in values.items() if isinstance(v, dict)}

    def _keep(self, record_id: str, field: str, values: dict[str, dict[str, Any]]) -> None:
        try:
            self._col.put(record_id, {field: dict(values)})
        except StorageError as exc:
            log.error("internet_time_unsaved", record=record_id, error=str(exc))

    def setup(self) -> InternetSetup:
        try:
            record = self._col.get(SETUP_ID)
        except RecordNotFound:
            return InternetSetup()
        except StorageError as exc:
            log.error("internet_time_unreadable", error=str(exc))
            return InternetSetup()
        try:
            return InternetSetup.model_validate(
                {k: record[k] for k in InternetSetup.model_fields if k in record})
        except ValueError as exc:
            log.error("internet_time_invalid", error=str(exc))
            return InternetSetup()

    def save(self, setup: InternetSetup) -> InternetSetup:
        self._col.put(SETUP_ID, setup.model_dump(mode="json"))
        self._spawn(self._follow())
        self.poke()
        return setup

    def enabled(self) -> bool:
        from homeframe.features.gates import feature_on

        try:
            return feature_on(self._ctx, FEATURE)
        except Exception:  # noqa: BLE001 - unreadable switches: off, nothing blocked
            log.exception("internet_time_feature_unread")
            return False

    # --- reading Home Assistant --------------------------------------------

    def _state(self, entity_id: str) -> str:
        if not entity_id:
            return ""
        states = getattr(self._ctx, "states", None)
        got = states.get(entity_id) if states is not None else None
        return str((got or {}).get("state") or "")

    def _on_states(self, changes: dict[str, Any]) -> None:
        if not self._interest.isdisjoint(changes):
            self.poke()

    # --- pausing ------------------------------------------------------------

    def pause_of(self, person: str) -> dict[str, Any] | None:
        """Their pause while it lasts; one whose time has passed is dropped."""
        pause = self._pauses.get(person)
        if pause is None:
            return None
        until = pause.get("until")
        if until:
            try:
                ends = datetime.fromisoformat(str(until))
            except ValueError:
                ends = None
            if ends is None or ends <= self.ledger.now():
                self._pauses.pop(person, None)
                self._keep(PAUSES_ID, "pauses", self._pauses)
                log.info("internet_pause_ended", person=person)
                return None
        return pause

    def _devices_of(self, person: str) -> list[NetDevice]:
        devices = self.setup().of(person)
        if not devices:
            raise InternetError("no_devices", "They have no devices for internet time",
                                status=404)
        return devices

    def pause(self, person: str, *, by: str, minutes: int | None = None) -> dict[str, Any]:
        """`person`'s internet paused now: for `minutes`, or until resumed."""
        if not self.enabled():
            raise InternetError("off", "Internet time is switched off")
        self._devices_of(person)
        until = None
        if minutes:
            length = min(timedelta(minutes=minutes), MOST_PAUSE)
            until = (self.ledger.now() + length).isoformat(timespec="seconds")
        self._pauses[person] = {"until": until, "by": by,
                                "at": self.ledger.now().isoformat(timespec="seconds")}
        self._keep(PAUSES_ID, "pauses", self._pauses)
        log.info("internet_paused", person=person, until=until, by=by)
        self._say(person, "paused")
        self.look()
        return self.row(person) or {}

    def resume(self, person: str, *, by: str) -> dict[str, Any]:
        """`person`'s pause lifted. A day that is over stays over."""
        if not self.enabled():
            raise InternetError("off", "Internet time is switched off")
        self._devices_of(person)
        if self._pauses.pop(person, None) is not None:
            self._keep(PAUSES_ID, "pauses", self._pauses)
            log.info("internet_resumed", person=person, by=by)
        self.look()
        row = self.row(person) or {}
        if not row.get("blocked"):
            self._say(person, "back")
        return row

    # --- what the chart shows -------------------------------------------------

    def row(self, person: str, setup: InternetSetup | None = None) -> dict[str, Any] | None:
        """`person`'s internet now, for the chart and the phone: their devices,
        which are counting, whether it is paused (and until when) or blocked."""
        setup = setup or self.setup()
        devices = setup.of(person)
        if not devices:
            return None
        pause = self.pause_of(person)
        blocked = any(d.id in self._blocked for d in devices)
        counting = person in self._since and not blocked
        row: dict[str, Any] = {
            "devices": len(devices),
            "paused": pause is not None,
            "blocked": blocked,
            # "Counting now: Tablet" (#367's line), while their time is being counted.
            "counting": [d.name for d in devices if counting and d.online(self._state(
                d.online_entity))],
            # Whether pausing reaches the router at all (a device only counted doesn't).
            "blocks": any(d.block != "none" for d in devices),
        }
        if pause is not None and pause.get("until"):
            row["until"] = pause["until"]
        return row

    def chart(self) -> dict[str, dict[str, Any]]:
        """Every kid with devices, by person: the chart's internet lines. Empty
        while the feature is off."""
        if not self.enabled():
            return {}
        setup = self.setup()
        rows = {person: self.row(person, setup) for person in setup.people()}
        return {person: row for person, row in rows.items() if row is not None}

    # --- counting -------------------------------------------------------------

    def _count(self, person: str, devices: list[NetDevice]) -> None:
        blocked = any(d.id in self._blocked for d in devices)
        online = not blocked and any(d.online(self._state(d.online_entity)) for d in devices)
        now = self._clock()
        since = self._since.get(person)
        if since is None:
            if online:
                self._since[person] = now
                log.info("internet_online", person=person)
            return
        seconds = int(now - since)
        if seconds > 0:
            try:
                self._use(person, seconds)
                self._since[person] = since + seconds
            except Exception:  # noqa: BLE001 - the next count tries again
                log.exception("internet_time_unsaved", person=person)
        if not online:
            self._since.pop(person, None)
            log.info("internet_offline", person=person)

    def _use(self, person: str, seconds: int) -> None:
        """`seconds` online: the part before midnight, if it began yesterday, on yesterday."""
        by = "internet"
        now = self.ledger.now()
        began = now - timedelta(seconds=seconds)
        if began.date() < now.date():
            midnight = datetime.combine(now.date(), datetime.min.time(), tzinfo=now.tzinfo)
            before = min(seconds, int((midnight - began).total_seconds()))
            if before > 0:
                self.ledger.use(person, KIND, before, by=by, day=began.date().isoformat())
            seconds -= before
        if seconds > 0:
            self.ledger.use(person, KIND, seconds, by=by)

    # --- the heads-up and the end ---------------------------------------------

    def _why(self, person: str, devices: list[NetDevice]) -> str:
        """Why `person`'s devices are to be blocked now ("paused", "up",
        "chores", "bedtime"), or "" when they are not. The heads-up is said
        on the way."""
        if self.pause_of(person) is not None:
            return "paused"
        day = self.ledger.state(person, KIND)
        if not day.get("limited"):
            self._told.pop(person, None)
            return ""
        key = (person, str(day.get("day") or ""))
        told = self._told.get(person)
        if told is None or told.key != key:
            told = self._told[person] = _Told(key=key)
        warn_s = int(day.get("warn_minutes") or 5) * 60
        left_s = int(day.get("left_s") or 0)
        if day.get("open"):
            told.up_at = None
            if left_s > warn_s:
                told.warned = False
            elif not told.warned:
                told.warned = True
                self._say(person, "warn", minutes=(left_s + 59) // 60)
            return ""
        what = ("chores" if not day.get("gate_open", True)
                else "bedtime" if day.get("bedtime_up") else "up")
        if any(d.id in self._blocked for d in devices):
            # Blocked already (before a restart, or a pause just lifted): no new minute's grace.
            return what
        now = self._clock()
        if told.up_at is None:
            told.up_at = now
            self._say(person, what)
            return ""
        return what if now - told.up_at >= GRACE_SECONDS else ""

    def _tag(self) -> str:
        from homeframe.core.locale import house_locale

        try:
            return house_locale(self._ctx.appearance.get())
        except Exception:  # noqa: BLE001 - no appearance (a bare app): US English
            return "en-US"

    def _names(self) -> dict[str, str]:
        from homeframe.chores.household import household

        return {m.id: m.name for m in household(self._ctx)}

    def words(self, person: str, what: str, minutes: int = 0,
              tag: str | None = None) -> tuple[str, str]:
        """The heads-up's title and message, in `tag`'s language, else the house's."""
        from homeframe.eink.words import digits, phrase

        tag = tag or self._tag()
        values = {"person": self._names().get(person, person), "minutes": digits(str(minutes), tag)}
        blocks = any(d.block != "none" for d in self.setup().of(person))
        say = {
            "warn": "internet_warn_say",
            "up": "internet_up_off" if blocks else "internet_up_say",
            "chores": "internet_chores_off" if blocks else "internet_chores_say",
            "bedtime": "internet_bedtime_off" if blocks else "internet_bedtime_say",
            "paused": "internet_paused_say",
            "back": "internet_back_say",
        }[what]
        return phrase(tag, f"internet_{what}", **values), phrase(tag, say, **values)

    def _say(self, person: str, what: str, *, minutes: int = 0) -> None:
        log.info("internet_time_said", person=person, what=what)
        self._phone(person, what, minutes)

    def _phone(self, person: str, what: str, minutes: int) -> None:
        from homeframe.chores.household import household
        from homeframe.core.errors import ServiceError
        from homeframe.messages import words
        from homeframe.messages.service import messages_of

        member = next((m for m in household(self._ctx) if m.id == person), None)
        if member is None or not member.entity_id:
            return
        try:
            service = messages_of(self._ctx)
            if not service.has_phone(member.entity_id):
                return
            tag = words.person_tag(self._ctx, member.entity_id)
            title, message = self.words(person, what, minutes, tag)
            service.send(text=f"{title}. {message}", person=member.entity_id, deliver="phone",
                         hours=1, sender=words.say(tag, "internet_time"))
        except ServiceError as exc:
            log.warning("internet_time_phone_failed", person=person, error=exc.detail)
        except Exception:  # noqa: BLE001 - the chart still says it
            log.exception("internet_time_phone_failed", person=person)

    # --- blocking ---------------------------------------------------------------

    def _enforce(self, person: str, devices: list[NetDevice], why: str) -> None:
        now = self._clock()
        changed = False
        for device in devices:
            if device.block == "none":
                continue
            mine = self._blocked.get(device.id)
            due = now >= self._retry.get(device.id, 0.0)
            if why:
                if mine is not None and mine.get("how") != device.changes:
                    # Its switch was changed in the admin: the old one lets it go first.
                    self._call(mine, False, device.id)
                    mine = None
                if mine is None:
                    self._blocked[device.id] = {
                        "person": person, "block": device.block, "entity": device.block_entity,
                        "how": device.changes, "why": why, "ok": None}
                    changed = True
                    self._call(self._blocked[device.id], True, device.id)
                elif due and mine.get("ok") is False:
                    # A failed call: once more.
                    self._call(mine, True, device.id)
                elif (mine.get("ok") and now >= self._reassert.get(device.id, 0.0)
                      and device.blocked_by(self._state(device.block_entity)) is False):
                    # A switch somebody flipped back in the router's app: blocked again,
                    # at most once every RETRY_SECONDS.
                    self._reassert[device.id] = now + RETRY_SECONDS
                    self._call(mine, True, device.id)
            elif mine is not None and due:
                self._blocked.pop(device.id, None)
                changed = True
                self._call(mine, False, device.id)
        if changed:
            self._keep(BLOCKED_ID, "devices", self._blocked)

    def _release(self, keep: set[str]) -> None:
        """Every device this module blocked that is not in `keep` let go: one
        removed from the setup, or all of them with the feature off."""
        gone = [d for d in self._blocked if d not in keep]
        if not gone:
            return
        now = self._clock()
        for device_id in gone:
            if now < self._retry.get(device_id, 0.0):
                continue
            self._call(self._blocked.pop(device_id), False, device_id)
        self._keep(BLOCKED_ID, "devices", self._blocked)

    def _call(self, record: dict[str, Any], blocked: bool, device_id: str) -> None:
        """Block (or let go) one device, the way `record` says, through Home
        Assistant's service calls. A failure is tried again later."""
        services = getattr(self._ctx, "services", None)
        if services is None:
            return
        how, entity = str(record.get("block") or ""), str(record.get("entity") or "")
        person = str(record.get("person") or "")
        if how == "script":
            call = services.call("script", entity.split(".", 1)[1], service_data={
                "device": device_id, "person": person, "blocked": blocked}, caller=CALLER)
        elif how in ("off", "on"):
            turn_on = (how == "on") == blocked
            call = services.call("switch", "turn_on" if turn_on else "turn_off",
                                 target={"entity_id": entity}, caller=CALLER)
        else:
            return

        async def run() -> None:
            ok = False
            error = ""
            try:
                result = await call
                ok = bool(getattr(result, "ok", True))
                error = str(getattr(result, "error", "") or "")
            except Exception as exc:  # noqa: BLE001 - tried again later
                error = str(exc)
            self._done(device_id, record, blocked, ok, error)

        self._spawn(run())

    def _done(self, device_id: str, record: dict[str, Any], blocked: bool, ok: bool,
              error: str) -> None:
        person = str(record.get("person") or "")
        if not ok:
            log.warning("internet_time_call_failed", device=device_id, blocked=blocked,
                        error=error[:200])
            self._retry[device_id] = self._clock() + RETRY_SECONDS
            if blocked:
                if device_id in self._blocked:
                    self._blocked[device_id]["ok"] = False
            elif device_id not in self._blocked:
                # Not let go: kept, so the next look tries again.
                self._blocked[device_id] = {**record, "ok": False}
            self._keep(BLOCKED_ID, "devices", self._blocked)
            return
        self._retry.pop(device_id, None)
        if blocked and device_id in self._blocked:
            self._blocked[device_id]["ok"] = True
            self._keep(BLOCKED_ID, "devices", self._blocked)
        log.info("internet_time_blocked" if blocked else "internet_time_let_go",
                 device=device_id, person=person)
        audit = getattr(self._ctx, "audit", None)
        if audit is not None:
            try:
                audit.record(actor=CALLER, action="internet_time.block" if blocked
                             else "internet_time.unblock", target=device_id,
                             detail={"person": person, "entity": record.get("entity"),
                                     "why": record.get("why", "")})
            except Exception:  # noqa: BLE001 - the audit never stops it
                log.exception("internet_time_audit_failed")

    # --- the tick ---------------------------------------------------------------

    def look(self) -> None:
        """Count every kid's devices, say what their day says, and block or let
        go each device as it says."""
        if not self.enabled():
            self._since.clear()
            self._release(set())
            return
        setup = self.setup()
        keep: set[str] = set()
        for person in setup.people():
            devices = setup.of(person)
            keep.update(d.id for d in devices if d.block != "none")
            self._count(person, devices)
            self._enforce(person, devices, self._why(person, devices))
        self._release(keep)
        for person in list(self._since):
            if not setup.of(person):
                self._since.pop(person, None)

    # --- running ------------------------------------------------------------

    def _spawn(self, coro) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            coro.close()
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            task = loop.create_task(coro)
            self._calls.add(task)
            task.add_done_callback(self._calls.discard)
        else:
            asyncio.run_coroutine_threadsafe(coro, loop)

    def poke(self, _person: str | None = None, kind: str | None = None) -> None:
        """Look again soon: a device came online, or (the ledger's listener)
        somebody's internet minutes moved."""
        if kind not in (None, KIND) or self._loop is None or self._wake is None:
            return
        try:
            self._loop.call_soon_threadsafe(self._wake.set)
        except RuntimeError:
            pass  # the loop is closing

    async def _follow(self) -> None:
        states = getattr(self._ctx, "states", None)
        if states is None or not hasattr(states, "acquire"):
            return
        wanted = {e for d in self.setup().devices if d.active
                  for e in (d.online_entity, d.block_entity) if e}
        add, drop = wanted - self._interest, self._interest - wanted
        self._interest = wanted
        try:
            if add:
                await states.acquire(add)
            if drop:
                await states.release(drop)
        except Exception as exc:  # noqa: BLE001 - the tick reads what it can
            log.warning("internet_time_follow_failed", error=str(exc))

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._wake = asyncio.Event()
        listen = getattr(getattr(self._ctx, "states", None), "listen", None)
        if listen is not None and self._unlisten is None:
            self._unlisten = listen(self._on_states)
        self.ledger.on_change(self.poke)
        await self._follow()
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._unlisten is not None:
            self._unlisten()
            self._unlisten = None
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run(self) -> None:
        while True:
            wake = self._wake
            if wake is not None:
                wake.clear()
            try:
                self.look()
            except Exception:  # noqa: BLE001 - a tick must not die
                log.exception("internet_time_tick_failed")
            if wake is None:
                await asyncio.sleep(TICK_SECONDS)
                continue
            try:
                await asyncio.wait_for(wake.wait(), timeout=TICK_SECONDS)
            except TimeoutError:
                pass


def internet_time_of(ctx: Any) -> InternetTime:
    """The one service per context, made on first use."""
    service = getattr(ctx, "_internet_time", None)
    if service is None:
        service = InternetTime(ctx)
        ctx._internet_time = service  # noqa: SLF001
    return service


__all__ = ["CALLER", "InternetError", "InternetTime", "internet_time_of"]
