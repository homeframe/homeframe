"""TV time for kids on Homeframe for TV (#344): who's watching, and the TV's rules.

The minutes themselves are the shared allowance ledger's (allowance/, kind
"tv"): a kid's daily TV minutes, what rewards and grown-ups add, the seconds
used, "chores first". This module is only what is the TV's own:

- **Which TVs ask "Who's watching?"** (`TvTimeSetup.tvs`): a kid's bedroom
  and the living room, not the parents' bedroom.
- **Which apps a kid may not open, or may open without it counting**, per kid
  (`apps`). Everything else counts, Homeframe's own Live TV included
  (`LIVE_TV`); Homeframe's home screen, its screensaver and its other pages
  never do.
- **Who is watching each TV**: a kid picked on the TV (no PIN, unless the
  parents gave that kid one: `set_kid_pin`, so a kid can't pick a sibling who
  has time left), a grown-up (their PIN), or nobody yet. Kept here, so a TV
  that restarts knows.
- **Each kid's face on the picker**: their People photo, through the TV's own
  address (`photo`: a TV token, not a panel's), with their color as fallback.

The TV app enforces it (it is the launcher and knows the app in front:
KidTimeLogic.kt): it counts the seconds a counting app is in front, reports
them (`used`), shows a heads-up `warn_minutes` before the end, and at the end
goes back to its home screen with the kid's apps locked. It counts on its own
clock between reports, so a TV off the network still stops at zero.

The socket (tv_api.py), a TV to the server:

    {type: kid_time, op: viewer, person, pin?}   pick who's watching ("adult", or a
                                                 kid with a PIN: PIN)
    {type: kid_time, op: ask}                    nobody yet (the TV woke up)
    {type: kid_time, op: used, person, seconds, day?}  time counted since the last
                                                 report, on that local day (a TV
                                                 offline over midnight splits it).
                                                 Its `id` stays the same when a TV
                                                 sends it again after losing its
                                                 connection: counted once (#364)
    {type: kid_time, op: more, person, minutes, pin, kind?}  a grown-up adds time
                                                 now: TV time, or with kind
                                                 "console" console time (#367)
    {type: kid_time, op: gate, person, pin}      a grown-up opens "chores first" today

and back: {type: kid_time_result, op, ok, code?} for each, and
{type: kid_time, ...} (`block_for`) whenever any of it changes. The same block
is in the TV's config (`kid_time`), absent for a TV that does not ask.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import time
from collections import deque
from datetime import datetime, timedelta
from datetime import time as clock_time
from typing import Any

from pydantic import BaseModel, Field, field_validator

from homeframe.allowance.service import AllowanceError, allowance_of
from homeframe.auth.pin_guard import guard_of
from homeframe.chores.model import PERSON_REF_PATTERN
from homeframe.core.logging import get_logger
from homeframe.ha.config import CONFIG_COLLECTION, HA_SCHEMA_VERSION
from homeframe.storage.json_store import RecordNotFound, StorageError
from homeframe.tv import store as db
from homeframe.tv.pubsub import hub

log = get_logger(__name__)

KIND = "tv"
#: Console time (#341): a grown-up can add it on a TV too (#367).
CONSOLE = "console"
MORE_KINDS = (KIND, CONSOLE)
SETUP_ID = "tv_time"
#: The kids' picker PINs, hashed (Argon2, as an account's PIN): a record of its
#: own, so the admin's TV setup never reads or writes them.
PINS_ID = "tv_time_pins"
#: What the TV calls Homeframe's own Live TV (#310) among the apps.
LIVE_TV = "homeframe.live_tv"
#: The viewer who is a grown-up: nothing counts, nothing is locked.
ADULT = "adult"
#: How long a change waits for the ones right behind it before the TVs are told.
COALESCE_SECONDS = 0.2
#: Reports of time used remembered per TV, by their id: one sent again after a
#: lost connection is not counted again. An hour of them, a minute each, and then some.
REPORTS_KEPT = 200
#: The most a grown-up adds in one go, from the TV.
MOST_MORE = 180
PACKAGE_PATTERN = r"^[A-Za-z0-9_.]{1,150}$"



#: A local day as the TV sends it.
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _epoch_ms(moment: Any) -> int:
    """An ISO time as milliseconds since 1970, or 0."""
    if not moment:
        return 0
    try:
        return int(datetime.fromisoformat(str(moment)).timestamp() * 1000)
    except ValueError:
        return 0


def _day_ends_ms(now: datetime) -> int:
    """The midnight that ends `now`'s day, as milliseconds since 1970: the house's
    own. Without `now`'s offset, which is not the next day's when the clocks change."""
    return int(datetime.combine(now.date() + timedelta(days=1), clock_time()).timestamp() * 1000)


def _photo_path(kid: Any) -> str:
    """The TV's address for a kid's photo, with its revision so a new one is a
    new address (People's own, api/people.py, takes a panel or an account)."""
    if not kid.photo_url:
        return ""
    revision = kid.photo_url.rsplit("?v=", 1)[-1] if "?v=" in kid.photo_url else "0"
    return f"/api/tv/kid-time/photo/{kid.id}?v={revision}"


class KidApps(BaseModel):
    """One kid's apps on the TVs: never open (`blocked`), or open without counting (`free`)."""

    blocked: list[str] = Field(default_factory=list, max_length=200)
    free: list[str] = Field(default_factory=list, max_length=200)

    @field_validator("blocked", "free")
    @classmethod
    def _packages(cls, value: list[str]) -> list[str]:
        if any(not re.fullmatch(PACKAGE_PATTERN, pkg) for pkg in value):
            raise ValueError("an app is named by its package")
        return list(dict.fromkeys(value))


class TvTimeSetup(BaseModel):
    """What the admin writes for TV time: the TVs that ask, and each kid's apps."""

    tvs: list[str] = Field(default_factory=list, max_length=64)
    apps: dict[str, KidApps] = Field(default_factory=dict)

    @field_validator("apps")
    @classmethod
    def _people(cls, value: dict[str, KidApps]) -> dict[str, KidApps]:
        if len(value) > 64 or any(not re.fullmatch(PERSON_REF_PATTERN, p) for p in value):
            raise ValueError("apps are kept by a person's id")
        return value


def kid_pins_in(collection: Any) -> dict[str, str]:
    """The kids' picker PINs (kid id -> hash) kept in the config `collection`."""
    try:
        record = collection.get(PINS_ID)
    except (RecordNotFound, StorageError):
        return {}
    pins = record.get("pins") if isinstance(record, dict) else None
    return {str(k): str(v) for k, v in pins.items()} if isinstance(pins, dict) else {}


def kid_pin_taken(collection: Any, pin: str) -> bool:
    """Whether `pin` is a kid's picker PIN: a grown-up's account PIN may not be
    one (auth/users.py `pin_guards`), or the kid's would pass as a grown-up's."""
    from homeframe.auth.passwords import verify_password

    if not isinstance(pin, str) or not pin.isdigit():
        return False
    return any(verify_password(hashed, pin) for hashed in kid_pins_in(collection).values())


class KidTimeError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


class KidTime:
    """Bound to the app's context by tv/server.py (`bind`)."""

    def __init__(self, ctx: Any) -> None:
        self._ctx = ctx
        self._col = ctx.store.collection(CONFIG_COLLECTION, current_version=HA_SCHEMA_VERSION)
        self._lock = threading.Lock()
        self._viewers: dict[str, dict[str, Any]] | None = None
        self._sent: dict[str, str] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._tasks: set[asyncio.Task] = set()
        self._pending = False
        self._reports: dict[str, deque[str]] = {}
        self.ledger = allowance_of(ctx)

    # --- the setup ----------------------------------------------------------

    def setup(self) -> TvTimeSetup:
        try:
            record = self._col.get(SETUP_ID)
        except RecordNotFound:
            return TvTimeSetup()
        except StorageError as exc:
            log.error("tv_time_unreadable", error=str(exc))
            return TvTimeSetup()
        try:
            return TvTimeSetup.model_validate(
                {k: record[k] for k in TvTimeSetup.model_fields if k in record})
        except ValueError as exc:
            log.error("tv_time_invalid", error=str(exc))
            return TvTimeSetup()

    def save(self, setup: TvTimeSetup) -> TvTimeSetup:
        before = set(self.setup().tvs)
        self._col.put(SETUP_ID, setup.model_dump(mode="json"))
        # A TV that stopped asking is sent its config again, without the block.
        for tv_id in before - set(setup.tvs):
            self._viewer_set(tv_id, None)
            self._schedule(self._push_config(tv_id))
        self.push()
        return setup

    # --- who is watching ----------------------------------------------------

    def _viewers_file(self) -> str:
        return db.path("kid-viewers.json")

    def _viewer_map(self) -> dict[str, dict[str, Any]]:
        if self._viewers is None:
            try:
                with open(self._viewers_file()) as fh:
                    loaded = json.load(fh)
                self._viewers = loaded if isinstance(loaded, dict) else {}
            except (OSError, ValueError):
                self._viewers = {}
        return self._viewers

    def viewer(self, tv_id: str) -> str:
        """Who is watching `tv_id`: a kid's id, `ADULT`, or "" for nobody yet.
        A kid picked yesterday is nobody today: the day starts with the question."""
        with self._lock:
            seen = self._viewer_map().get(tv_id) or {}
        if seen.get("day") != self.ledger.now().date().isoformat():
            return ""
        return str(seen.get("person") or "")

    def _viewer_set(self, tv_id: str, person: str | None, by: str | None = None) -> None:
        with self._lock:
            viewers = self._viewer_map()
            if person:
                viewers[tv_id] = {"person": person, "day": self.ledger.now().date().isoformat(),
                                  "at": time.time(), **({"by": by} if by else {})}
            else:
                viewers.pop(tv_id, None)
            try:
                tmp = self._viewers_file() + ".tmp"
                with open(tmp, "w") as fh:
                    json.dump(viewers, fh)
                os.replace(tmp, self._viewers_file())
            except OSError as exc:
                log.warning("tv_time_viewers_unsaved", error=str(exc))

    # --- the kids' picker PINs ---------------------------------------------

    def kid_pins(self) -> dict[str, str]:
        """Kid id -> their PIN's hash. Never sent anywhere: who has one is."""
        return kid_pins_in(self._col)

    def set_kid_pin(self, person: str, pin: str | None) -> None:
        """A kid's picker PIN (4-12 digits), or none (None). Refused when it is
        a grown-up's or another kid's: then it would open more than their face."""
        from homeframe.auth.passwords import hash_secret, verify_password
        from homeframe.chores.household import pin_owner

        pins = self.kid_pins()
        if pin is None:
            if pins.pop(person, None) is None:
                return
        else:
            if not isinstance(pin, str) or not pin.isdigit() or not 4 <= len(pin) <= 12:
                raise KidTimeError("pin_bad", "A PIN is 4 to 12 digits")
            if pin_owner(self._ctx)(pin) is not None or any(
                    verify_password(hashed, pin) for other, hashed in pins.items()
                    if other != person):
                # Never whose: the refusal says only "choose another".
                raise KidTimeError("pin_taken", "Choose a different PIN")
            pins[person] = hash_secret(pin)
        self._col.put(PINS_ID, {"pins": pins})
        self.push()

    def _kid_pin_ok(self, person: str, pin: str) -> bool:
        from homeframe.auth.passwords import verify_password

        hashed = self.kid_pins().get(person)
        return bool(hashed) and pin.isdigit() and 4 <= len(pin) <= 12 and verify_password(
            hashed, pin)

    # --- their faces --------------------------------------------------------

    def photo(self, person: str) -> tuple[bytes, str] | None:
        """A kid's People photo and its type, for a TV that asks; None else."""
        kid = next((k for k in self._kids() if k.id == person), None)
        record = self._ctx.people.get(person) if kid is not None else None
        if record is None or record.photo is None:
            return None
        data = self._ctx.people.read_photo(record)
        return (data, record.photo.content_type) if data else None

    # --- what a TV is told --------------------------------------------------

    def _kids(self) -> list[Any]:
        from homeframe.chores.household import household

        return [m for m in household(self._ctx) if m.kid]

    def block_for(self, tv_id: str) -> dict[str, Any] | None:
        """The TV's `kid_time`: who's watching, each kid's day and apps. None
        for a TV that does not ask."""
        setup = self.setup()
        if tv_id not in setup.tvs:
            return None
        from homeframe.chores.household import wall_pin_set

        people = []
        pins = self.kid_pins()
        consoles = set(self.ledger.people_of(CONSOLE))
        for kid in self._kids():
            day = self.ledger.state(kid.id, KIND)
            apps = setup.apps.get(kid.id) or KidApps()
            people.append({
                "id": kid.id, "name": kid.name, "colour": kid.colour or "",
                # Their face on the picker (the TV's own address: `photo`), and
                # where in it the face is; "" draws their color instead.
                "photo": _photo_path(kid), "crop": kid.crop,
                # Picking them takes their PIN (or a grown-up's).
                "pin": kid.id in pins,
                "limited": bool(day.get("limited")),
                "open": bool(day.get("open", True)),
                "gate_open": bool(day.get("gate_open", True)),
                "chores_left": int(day.get("chores_left") or 0),
                "allowed": int(day.get("allowed") or 0),
                "used_s": int(day.get("used_s") or 0),
                "left_s": int(day.get("left_s") or 0),
                # Bedtime (#367): when today's TV time ends whatever is left, on
                # the server's clock (0: no bedtime). The TV stops there on its own.
                "ends_ms": _epoch_ms(day.get("ends_at")),
                "bedtime_up": bool(day.get("bedtime_up")),
                "blocked": apps.blocked, "free": apps.free,
                # Their console time (#341), for a grown-up's "+15" here (#367).
                **({"console": self._console_day(kid.id)} if kid.id in consoles else {}),
            })
        now = self.ledger.now()
        return {
            "on": True,
            "viewer": self.viewer(tv_id),
            "people": people,
            "warn_minutes": self.ledger.setup().warn_minutes,
            # Whether a grown-up's PIN can be taken at all (else "Grown-up" can't be picked).
            "pin": bool(wall_pin_set(self._ctx)),
            "day": now.date().isoformat(),
            # When that day ends: a TV off the network keeps the house's days by
            # this, never by its own calendar, which a kid can change (#364).
            "day_ends_ms": _day_ends_ms(now),
            # When this was worked out, on the server's clock: the TV counts from it.
            "at_ms": int(time.time() * 1000),
        }

    # --- the socket ---------------------------------------------------------

    def handle(self, tv: dict[str, Any], msg: dict[str, Any]) -> None:
        """In a task: a PIN takes Argon2's time, and the socket loop must not wait."""
        task = asyncio.get_running_loop().create_task(self._answer(tv, msg))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _answer(self, tv: dict[str, Any], msg: dict[str, Any]) -> dict[str, Any]:
        op = str(msg.get("op") or "")
        reply: dict[str, Any] = {"type": "kid_time_result", "op": op, "id": msg.get("id")}
        try:
            await self.run(tv, op, msg)
            reply["ok"] = True
        except KidTimeError as exc:
            reply.update(ok=False, code=exc.code)
        except AllowanceError as exc:
            reply.update(ok=False, code=exc.code)
        except Exception:  # noqa: BLE001 - one TV's request is not the server's problem
            log.exception("tv_time_failed", tv=tv["id"], op=op)
            reply.update(ok=False, code="failed")
        await hub.send(tv["id"], reply)
        if op != "used" or not reply["ok"]:
            await self.send(tv["id"], force=True)
        return reply

    def _kid(self, person: Any) -> str:
        person = str(person or "")
        if person not in {k.id for k in self._kids()}:
            raise KidTimeError("not_a_kid")
        return person

    async def _adult(self, tv_id: str, pin: Any) -> str:
        """The grown-up whose PIN this is (their user id), or a refusal."""
        from homeframe.chores.household import adult_by_pin

        if not pin:
            raise KidTimeError("pin_required")
        key = f"tv:{tv_id}"
        # A wall's own count, and the house's (auth/pin_guard.py).
        tries = guard_of(self._ctx)
        if tries.locked_for(key):
            raise KidTimeError("rate_limited")
        adult = await asyncio.to_thread(adult_by_pin, self._ctx, str(pin))
        if adult is None:
            wait = tries.failed(key)
            log.warning("tv_time_pin_rejected", tv=tv_id)
            raise KidTimeError("rate_limited" if wait else "pin_wrong")
        tries.reset(key)
        return adult.id

    async def _kid_or_adult(self, tv_id: str, kid: str, pin: Any) -> None:
        """Picking a kid who has a PIN: theirs, or a grown-up's. Wrong ones count
        against the TV as a grown-up's do."""
        from homeframe.chores.household import adult_by_pin

        if not pin:
            raise KidTimeError("pin_required")
        key = f"tv:{tv_id}"
        tries = guard_of(self._ctx)
        if tries.locked_for(key):
            raise KidTimeError("rate_limited")
        pin = str(pin)
        if (await asyncio.to_thread(self._kid_pin_ok, kid, pin)
                or await asyncio.to_thread(adult_by_pin, self._ctx, pin) is not None):
            tries.reset(key)
            return
        wait = tries.failed(key)
        log.warning("tv_time_kid_pin_rejected", tv=tv_id)
        raise KidTimeError("rate_limited" if wait else "pin_wrong")

    async def run(self, tv: dict[str, Any], op: str, msg: dict[str, Any]) -> None:
        tv_id = tv["id"]
        if tv_id not in self.setup().tvs:
            raise KidTimeError("off")
        by = f"tv:{tv_id}"
        if op == "ask":
            self._viewer_set(tv_id, None)
        elif op == "viewer":
            person = str(msg.get("person") or "")
            if person == ADULT:
                adult = await self._adult(tv_id, msg.get("pin"))
                self._viewer_set(tv_id, ADULT, by=adult)
                self._audit(adult, "tv_time.adult", tv_id, {})
            else:
                kid = self._kid(person)
                if kid in self.kid_pins():
                    await self._kid_or_adult(tv_id, kid, msg.get("pin"))
                self._viewer_set(tv_id, kid)
        elif op == "used":
            seconds = msg.get("seconds")
            if not isinstance(seconds, int | float) or seconds <= 0:
                raise KidTimeError("bad_seconds")
            day = msg.get("day")
            if day is not None and not (isinstance(day, str) and DAY.fullmatch(day)):
                raise KidTimeError("bad_day")
            kid = self._kid(msg.get("person"))
            # Noted before it is counted: two of the same on the way are one.
            report = str(msg.get("id") or "")[:64]
            counted = self._reports.setdefault(tv_id, deque(maxlen=REPORTS_KEPT))
            if report and report in counted:
                return
            if report:
                counted.append(report)
            try:
                await asyncio.to_thread(self.ledger.use, kid, KIND, int(seconds), by=by, day=day)
            except Exception:
                if report in counted:       # not counted after all: the TV sends it again
                    counted.remove(report)
                raise
        elif op == "more":
            person = self._kid(msg.get("person"))
            minutes = msg.get("minutes")
            if not isinstance(minutes, int) or not 1 <= minutes <= MOST_MORE:
                raise KidTimeError("bad_minutes")
            kind = str(msg.get("kind") or KIND)
            if kind not in MORE_KINDS:
                raise KidTimeError("bad_kind")
            if kind != KIND and self.ledger.setup().rule(person, kind) is None:
                raise KidTimeError("no_allowance")
            adult = await self._adult(tv_id, msg.get("pin"))
            label = "More TV time" if kind == KIND else "More console time"
            await asyncio.to_thread(self.ledger.grant, person, kind, minutes, source="override",
                                    by=by, approved_by=adult, label=label)
            self._audit(adult, "tv_time.more", person,
                        {"minutes": minutes, "tv": tv_id, "kind": kind})
        elif op == "gate":
            person = self._kid(msg.get("person"))
            adult = await self._adult(tv_id, msg.get("pin"))
            await asyncio.to_thread(self.ledger.open_gate, person, KIND, approver=adult)
            self._audit(adult, "tv_time.gate", person, {"tv": tv_id})
        else:
            raise KidTimeError("unknown_op")

    def _console_day(self, person: str) -> dict[str, Any]:
        """Only what changes now and then, never the seconds: a console's
        counting must not send every TV a block every few seconds."""
        day = self.ledger.state(person, CONSOLE)
        return {"open": bool(day.get("open", True))}

    def _audit(self, actor: str, action: str, target: str, detail: dict[str, Any]) -> None:
        audit = getattr(self._ctx, "audit", None)
        if audit is None:
            return
        try:
            audit.record(actor=actor, action=action, target=target, detail=detail)
        except Exception:  # noqa: BLE001 - the audit never stops the TV
            log.exception("tv_time_audit_failed", action=action)

    # --- telling the TVs ----------------------------------------------------

    async def send(self, tv_id: str, *, force: bool = False) -> bool:
        block = await asyncio.to_thread(self.block_for, tv_id)
        if block is None:
            return False
        # The same day as last sent is not sent again (the clock stamp aside).
        same = json.dumps({k: v for k, v in block.items() if k != "at_ms"}, sort_keys=True)
        if not force and self._sent.get(tv_id) == same:
            return False
        sent = await hub.send(tv_id, {"type": "kid_time", **block})
        if sent:
            self._sent[tv_id] = same
        return sent

    async def _send_all(self) -> None:
        # A burst of changes (a chore ticked tells every "chores first" kid) is one send.
        await asyncio.sleep(COALESCE_SECONDS)
        self._pending = False
        for tv_id in self.setup().tvs:
            try:
                await self.send(tv_id)
            except Exception:  # noqa: BLE001 - one TV's block never stops the rest
                log.exception("tv_time_send_failed", tv=tv_id)

    async def _push_config(self, tv_id: str) -> None:
        from homeframe.tv import tvs

        await tvs.push_config(tv_id)

    def push(self, _person: str | None = None, kind: str | None = None) -> None:
        """The ledger's listener: a TV or console kind changed (or a gate may
        have moved). Console time is in the block for the "+15" (#367), without
        its seconds, so a console counting sends nothing: `send` skips a
        block that is the same."""
        if kind not in (None, *MORE_KINDS) or self._pending:
            return
        self._pending = True
        self._schedule(self._send_all())

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self.ledger.on_change(self.push)

    def _schedule(self, coro) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            coro.close()
            self._pending = False
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            task = loop.create_task(coro)
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        else:
            asyncio.run_coroutine_threadsafe(coro, loop)


_service: KidTime | None = None


def bind(ctx: Any, loop: asyncio.AbstractEventLoop | None = None) -> KidTime:
    global _service
    _service = KidTime(ctx)
    if loop is not None:
        _service.start(loop)
    return _service


def service() -> KidTime | None:
    return _service
