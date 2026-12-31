"""Guest staying over (#410): which rooms offer it, and each room's stay.

Someone sleeps in the office or the spare room. Its "Guest staying" switch is
on that room's walls, on the phones (app mode and the room sheet), by voice
("guest mode on in the office") and in Home Assistant (a switch per room, from
the integration). While it is on, nothing Homeframe does by itself turns that
room's lights on (hold.py); a tap, a voice request or the wall switch still
does, and "all lights off" still reaches it.

A stay has an end time, by default the next morning at 11 (`default_until`),
and ends by itself then: one timer, armed for the earliest end, never a poll.
A stay with no end lasts until somebody turns it off. Kept in the config
collection (`RECORD_ID`), so a restart keeps it; an end that passed while the
server was down ends the stay when it is next read.

Which rooms offer it is the admin's choice (`set_offered`). A room that stops
being offered loses its stay. The feature off (features/registry.yaml
`guest_staying`): no room is held and nothing is shown, the stays are kept for
when it is back on.

Who may switch it: a room's own screen its own room only; a signed-in person
or someone's own app any room that offers it (`may_change`).
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeframe.core.logging import get_logger
from homeframe.ha.config import CONFIG_COLLECTION, HA_SCHEMA_VERSION
from homeframe.storage.json_store import RecordNotFound, StorageError

log = get_logger(__name__)

#: The feature that has to be on (features/registry.yaml).
FEATURE = "guest_staying"
RECORD_ID = "guest_stay"
#: The end a stay gets when none is said: the next morning at this hour.
DEFAULT_END_HOUR = 11
#: Before this hour, "the next morning" is this one: a stay begun at 1 AM ends at 11 AM.
SMALL_HOURS = 5
#: The longest a stay can be set for.
MAX_STAY = timedelta(days=30)
#: How many rooms can offer it.
MAX_ROOMS = 64
#: The directive the screens and phones get (frontend core/guest-stay.js).
DIRECTIVE = "guest_stay"


def _now() -> datetime:
    return datetime.now().astimezone()


def default_until(now: datetime) -> datetime:
    """The next morning at 11 in the house's time: tomorrow's, or today's when
    it is still the small hours."""
    local = now if now.tzinfo is not None else now.astimezone()
    day = local if local.hour < SMALL_HOURS else local + timedelta(days=1)
    return day.replace(hour=DEFAULT_END_HOUR, minute=0, second=0, microsecond=0)


def _parse(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.astimezone()


class StayError(Exception):
    def __init__(self, code: str, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


class GuestStays:
    def __init__(self, ctx: Any, *, now: Callable[[], datetime] = _now) -> None:
        self._ctx = ctx
        self._now = now
        self._col = ctx.store.collection(CONFIG_COLLECTION, current_version=HA_SCHEMA_VERSION)
        self._lock = threading.RLock()
        record = self._record()
        rooms = record.get("rooms")
        self._offered: list[str] = [str(r) for r in rooms if isinstance(r, str)] \
            if isinstance(rooms, list) else []
        stays = record.get("stays")
        self._stays: dict[str, dict[str, Any]] = {
            str(k): dict(v) for k, v in stays.items() if isinstance(v, dict)
        } if isinstance(stays, dict) else {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._timer: asyncio.TimerHandle | None = None
        # Told to whoever listens (the integration's poll reads; the screens are pushed).
        self._listeners: list[Callable[[], None]] = []

    # --- what is kept ---------------------------------------------------------

    def _record(self) -> dict[str, Any]:
        try:
            return dict(self._col.get(RECORD_ID))
        except RecordNotFound:
            return {}
        except StorageError as exc:
            log.error("guest_stay_unreadable", error=str(exc))
            return {}

    def _keep(self) -> None:
        try:
            self._col.put(RECORD_ID, {"rooms": list(self._offered), "stays": dict(self._stays)})
        except StorageError as exc:
            log.error("guest_stay_unsaved", error=str(exc))

    # --- the feature and the rooms --------------------------------------------

    def on(self) -> bool:
        from homeframe.features.gates import feature_on

        try:
            return feature_on(self._ctx, FEATURE)
        except Exception:  # noqa: BLE001 - an unreadable switch is off
            log.exception("guest_stay_feature_unknown")
            return False

    def _rooms(self) -> dict[str, str]:
        panels = getattr(self._ctx, "panels", None)
        try:
            return {room.id: room.name for room in panels.list_rooms()} if panels else {}
        except Exception:  # noqa: BLE001 - no rooms is no rooms
            return {}

    def offered(self) -> list[str]:
        """The rooms that offer it, as the admin picked them (rooms that still exist)."""
        rooms = self._rooms()
        return [r for r in self._offered if r in rooms]

    def set_offered(self, rooms: list[str], *, by: str) -> list[str]:
        known = self._rooms()
        unknown = [r for r in rooms if r not in known]
        if unknown:
            raise StayError("unknown_room", f"No such room: {unknown[0]}", 404)
        with self._lock:
            self._offered = list(dict.fromkeys(rooms))[:MAX_ROOMS]
            for room in [r for r in self._stays if r not in self._offered]:
                self._stays.pop(room, None)
                log.info("guest_stay_ended", room=room, by=by, why="not_offered")
            self._keep()
        self._changed()
        return list(self._offered)

    # --- the stays ------------------------------------------------------------

    def _expire(self) -> list[str]:
        """End every stay whose end has passed; returns their rooms."""
        now = self._now()
        ended = []
        with self._lock:
            for room, stay in list(self._stays.items()):
                until = _parse(stay.get("until"))
                if until is not None and until <= now:
                    self._stays.pop(room, None)
                    ended.append(room)
            if ended:
                self._keep()
        for room in ended:
            log.info("guest_stay_ended", room=room, by="clock", why="until")
        return ended

    def _live(self) -> dict[str, dict[str, Any]]:
        if self._expire():
            self._changed()
        offered = set(self.offered())
        return {r: s for r, s in self._stays.items() if r in offered}

    def held_rooms(self) -> set[str]:
        """The rooms whose lights nothing automatic turns on now. None with the
        feature off."""
        if not self._stays or not self.on():
            return set()
        return set(self._live())

    def stay(self, room: str) -> dict[str, Any] | None:
        if not self.on():
            return None
        return self._live().get(room)

    def start(self, room: str, *, by: str, until: datetime | None = None,
              open_ended: bool = False) -> dict[str, Any]:
        """Turn the stay on (or move its end). `until` None: the next morning
        at 11 (`default_until`), unless `open_ended`: until turned off."""
        self._check(room)
        now = self._now()
        if open_ended:
            end = None
        else:
            if until is None:
                end = default_until(now)
            else:
                end = until if until.tzinfo is not None else until.astimezone()
            if end <= now:
                raise StayError("past", "That time has already passed.", 422)
            if end - now > MAX_STAY:
                raise StayError("too_long", "A stay can be set for up to 30 days.", 422)
        with self._lock:
            was = self._stays.get(room)
            self._stays[room] = {
                "until": end.isoformat() if end is not None else None,
                "since": (was or {}).get("since") or now.isoformat(),
                "by": by,
            }
            self._keep()
        log.info("guest_stay_started" if was is None else "guest_stay_moved", room=room, by=by,
                 until=self._stays[room]["until"])
        self._changed()
        return self.room_view(room)

    def end(self, room: str, *, by: str) -> dict[str, Any]:
        self._check(room)
        with self._lock:
            was = self._stays.pop(room, None)
            if was is not None:
                self._keep()
        if was is not None:
            log.info("guest_stay_ended", room=room, by=by, why="asked")
            self._changed()
        return self.room_view(room)

    def _check(self, room: str) -> None:
        if not self.on():
            raise StayError("off", "Guest staying is off in this house.", 409)
        if room not in self.offered():
            raise StayError("not_offered", "That room doesn't offer Guest staying.", 404)

    # --- what is shown --------------------------------------------------------

    def room_view(self, room: str) -> dict[str, Any]:
        stay = self._live().get(room) if self.on() else None
        return {"id": room, "name": self._rooms().get(room, room), "on": stay is not None,
                "until": (stay or {}).get("until")}

    def view(self) -> list[dict[str, Any]]:
        """Every room that offers it, with its stay; empty with the feature off."""
        if not self.on():
            return []
        live = self._live()
        names = self._rooms()
        return [{"id": r, "name": names.get(r, r), "on": r in live,
                 "until": (live.get(r) or {}).get("until")} for r in self.offered()]

    def view_for(self, key: str) -> list[dict[str, Any]]:
        """What one connected screen or phone is shown (its directive-bus key):
        a room's screen its own room, a signed-in phone or someone's own app
        every room that offers it."""
        rooms = self.view()
        if not rooms:
            return []
        from homeframe.rules.presence import VIEWER_KEY_PREFIX

        if key.startswith(VIEWER_KEY_PREFIX):
            return rooms
        panel = self._panel(key)
        if panel is None:
            return []
        if getattr(panel, "personal", False):
            return rooms
        return [r for r in rooms if r["id"] == getattr(panel, "room_id", None)]

    def _panel(self, panel_id: str | None) -> Any:
        panels = getattr(self._ctx, "panels", None)
        if not panel_id or panels is None:
            return None
        try:
            return panels.get(panel_id)
        except Exception:  # noqa: BLE001 - an unknown screen is no screen
            return None

    def may_change(self, room: str, *, panel: Any = None) -> bool:
        """A room's screen its own room; anyone else (a signed-in person, an
        app of someone's own) any room that offers it."""
        if panel is None or getattr(panel, "personal", False):
            return True
        return getattr(panel, "room_id", None) == room

    # --- telling -------------------------------------------------------------

    def listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener) if listener in self._listeners else None

    def _changed(self) -> None:
        self._arm()
        directives = getattr(self._ctx, "directives", None)
        if directives is not None and hasattr(directives, "send_each"):
            try:
                directives.send_each(lambda key: {"type": DIRECTIVE, "rooms": self.view_for(key)})
            except Exception:  # noqa: BLE001 - a screen reads it again on connect
                log.exception("guest_stay_push_failed")
        for listener in list(self._listeners):
            try:
                listener()
            except Exception:  # noqa: BLE001
                log.exception("guest_stay_listener_failed")

    # --- the one timer --------------------------------------------------------

    async def start_timer(self) -> None:
        """At start-up: arm the timer for a stay that is kept (nothing when none is)."""
        self._loop = asyncio.get_running_loop()
        if self._expire():
            self._changed()
        else:
            self._arm()

    async def stop(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _arm(self) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        ends = [u for u in (_parse(s.get("until")) for s in self._stays.values()) if u is not None]

        def arm() -> None:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if ends:
                wait = max(0.0, (min(ends) - self._now()).total_seconds())
                # Never more than a day at a time: a clock change is caught up on.
                self._timer = loop.call_later(min(wait, 86400.0) + 1.0, self._ring)

        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            arm()
        else:
            loop.call_soon_threadsafe(arm)

    def _ring(self) -> None:
        self._timer = None
        if self._expire():
            self._changed()
        else:
            self._arm()


def guest_stays_of(ctx: Any) -> GuestStays:
    """The one service per context, made on first use."""
    service = getattr(ctx, "_guest_stays", None)
    if service is None:
        service = GuestStays(ctx)
        ctx._guest_stays = service  # noqa: SLF001
    return service


__all__ = ["DIRECTIVE", "FEATURE", "GuestStays", "StayError", "default_until",
           "guest_stays_of"]
