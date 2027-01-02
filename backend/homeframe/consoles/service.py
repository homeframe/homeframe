"""Console time (#341): a console's play counted against a kid's console
minutes, a heads-up before the end, and, if the admin wants it, a plug
turned off at the end.

The minutes are the shared allowance ledger's (allowance/, kind "console"):
a kid's daily console minutes, what rewards and grown-ups add, "chores
first". This module is only what is the console's own:

- **Is it on?** Read from the Home Assistant entity the admin picked
  (model.py `Console.in_use`): a PlayStation or Xbox media player, a smart
  plug's switch, or its power sensor at or above a number of watts. Nothing
  here talks to a console: stock consoles, the house's own integrations.
- **Who is playing?** The console's default player, unless someone picked
  another on the chore chart. That pick lasts until the console goes off;
  the next game starts with the default again. A grown-up picks themself
  with their PIN, and then nothing counts. The pick is kept in the config
  collection (`PICKS_ID`), so a restart mid-game keeps it, for that day only.
- **Counting.** While it is on, the seconds go to the player's day
  (`use`), every `TICK_SECONDS` and when it goes off. A kid on two consoles
  at once is counted once (`_credited`): the time is theirs, not the
  consoles'. Two kids on two consoles are each counted. A game over midnight
  splits: the part before it is the day before's.
- **No news** (#367): an entity that goes "unavailable" or "unknown" while
  the console is on (the PS5 bridge drops for a minute or three) keeps it on
  for `LOST_GRACE_SECONDS`: the counting, the chart's pick and the heads-up
  carry on. Still no news after that: it went off when the news stopped,
  and only the time up to then counts.
- **The heads-up.** `warn_minutes` before the end (the ledger's setting,
  shared with the TV): an alert on the walls and TVs of the console's room
  (alerts/house.py `raise_alert`, which is the TV's chip too) and a note on
  the kid's phone, if they have one. At the end, the same again saying the
  time is up, or that chores come first.
- **Bedtime** (the ledger's, allowance/): the time left stops at it, so the
  same heads-up comes before it and "bedtime" at it, then the action.
- **The action, off by default.** A minute after "time is up", turn off a
  switch (the console's smart plug), its media player or remote, run a
  script, or set its own parental controls' limit for today to 0 (a
  Nintendo Switch through Nintendo Switch Parental Controls: `limit`). Time
  added afterward puts that limit back as it was.
  Cutting a plug's power mid-game can lose unsaved progress: the admin says
  so before turning it on. Done once each time the time runs out; time added
  (a reward, a grown-up) arms it again.

What is in memory only: what each console was told.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeframe.allowance.service import allowance_of
from homeframe.consoles.model import KIND, LOST_GRACE_SECONDS, Console, ConsoleSetup
from homeframe.core.logging import get_logger
from homeframe.ha.config import CONFIG_COLLECTION, HA_SCHEMA_VERSION
from homeframe.storage.json_store import RecordNotFound, StorageError

log = get_logger(__name__)

SETUP_ID = "console_time"
#: Who was picked on the chart, by console, and the day they were picked.
PICKS_ID = "console_time_picks"
#: Each console's own limit before "limit" set it to 0, and that day.
LIMITS_ID = "console_time_limits"
#: How often a console that is on is counted and looked at.
TICK_SECONDS = 15.0
#: How long "time is up" shows before the admin's action is taken.
GRACE_SECONDS = 60.0
#: Who calls Home Assistant, as the audit and the permissions see it.
CALLER = "console_time"
ALERT_PREFIX = "console-time-"


class ConsoleError(Exception):
    def __init__(self, code: str, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


@dataclass
class _Told:
    """What one console has said about one player's day."""

    key: tuple[str, str]
    warned: bool = False
    up_at: float | None = None
    up_phone: bool = False
    acted: bool = False
    shown: str = ""  # the alert up now: "warn", "up", "" none


class ConsoleTime:
    def __init__(self, ctx: Any, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._ctx = ctx
        self._col = ctx.store.collection(CONFIG_COLLECTION, current_version=HA_SCHEMA_VERSION)
        self._clock = clock
        self.ledger = allowance_of(ctx)
        # Console id -> when its seconds were last counted, while it is on.
        self._since: dict[str, float] = {}
        # Console id -> who was picked on the chart, until it goes off (kept: `PICKS_ID`).
        self._picked: dict[str, str] = self._read_picks()
        # Console id -> its own limit before "limit" set it to 0 (kept: `LIMITS_ID`).
        self._limits_day, self._limits = self._read_limits()
        # Player -> up to when (on `clock`) their play is counted: one kid on two
        # consoles at once is counted once.
        self._credited: dict[str, float] = {}
        self._told: dict[str, _Told] = {}
        # Console id -> since when (on `clock`) its entity has said nothing, while it was on.
        self._lost: dict[str, float] = {}
        self._interest: set[str] = set()
        self._unlisten: Callable[[], None] | None = None
        self._task: asyncio.Task | None = None
        self._wake: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._calls: set[asyncio.Task] = set()

    # --- the setup ----------------------------------------------------------

    def setup(self) -> ConsoleSetup:
        try:
            record = self._col.get(SETUP_ID)
        except RecordNotFound:
            return ConsoleSetup()
        except StorageError as exc:
            log.error("console_time_unreadable", error=str(exc))
            return ConsoleSetup()
        try:
            return ConsoleSetup.model_validate(
                {k: record[k] for k in ConsoleSetup.model_fields if k in record})
        except ValueError as exc:
            log.error("console_time_invalid", error=str(exc))
            return ConsoleSetup()

    def save(self, setup: ConsoleSetup) -> ConsoleSetup:
        before = {c.id for c in self.setup().consoles}
        self._col.put(SETUP_ID, setup.model_dump(mode="json"))
        kept = {c.id for c in setup.consoles if c.active}
        for gone in before - kept:
            self._stop_counting(gone)
        self._spawn(self._follow())
        self.poke()
        return setup

    def _console(self, console_id: str) -> Console:
        found = next((c for c in self.setup().consoles if c.id == console_id and c.active), None)
        if found is None:
            raise ConsoleError("no_console", "No such console", status=404)
        return found

    # --- who is playing -----------------------------------------------------

    def player_of(self, console: Console) -> str:
        return self._picked.get(console.id) or console.player

    def _today(self) -> str:
        return self.ledger.now().date().isoformat()

    def _read_picks(self) -> dict[str, str]:
        """The chart's picks as last kept: today's only (a pick lasts one game)."""
        try:
            record = self._col.get(PICKS_ID)
        except RecordNotFound:
            return {}
        except StorageError as exc:
            log.error("console_picks_unreadable", error=str(exc))
            return {}
        picks = record.get("picks")
        if record.get("day") != self._today() or not isinstance(picks, dict):
            return {}
        return {str(k): str(v) for k, v in picks.items() if isinstance(v, str) and v}

    def _read_limits(self) -> tuple[str, dict[str, str]]:
        """The limits to put back, today's only: Nintendo's own day starts
        over with the parents' own setting."""
        today = self._today()
        try:
            record = self._col.get(LIMITS_ID)
        except RecordNotFound:
            return today, {}
        except StorageError as exc:
            log.error("console_limits_unreadable", error=str(exc))
            return today, {}
        values = record.get("values")
        if record.get("day") != today or not isinstance(values, dict):
            return today, {}
        return today, {str(k): str(v) for k, v in values.items()
                       if isinstance(v, str | int | float)}

    def _fresh_limits(self) -> bool:
        """False, with them dropped, when the kept limits are another day's."""
        if self._limits_day == self._today():
            return True
        if self._limits:
            self._limits.clear()
            self._keep_limits()
        self._limits_day = self._today()
        return False

    def _keep_limits(self) -> None:
        self._limits_day = self._today()
        try:
            self._col.put(LIMITS_ID, {"day": self._limits_day, "values": dict(self._limits)})
        except StorageError as exc:
            log.error("console_limits_unsaved", error=str(exc))

    def _keep_picks(self) -> None:
        try:
            self._col.put(PICKS_ID, {"day": self._today(), "picks": dict(self._picked)})
        except StorageError as exc:
            log.error("console_picks_unsaved", error=str(exc))

    def set_player(self, console_id: str, person: str) -> dict[str, Any]:
        """`person` plays `console_id` now (until it goes off). The time so
        far goes to whoever was playing until now."""
        console = self._console(console_id)
        self._count(console)
        if person == console.player:
            self._picked.pop(console.id, None)
        else:
            self._picked[console.id] = person
        self._keep_picks()
        log.info("console_player_set", console=console.id, person=person)
        self.poke()
        return self.chart_row(console)

    # --- what the chart shows -------------------------------------------------

    def _names(self) -> dict[str, str]:
        from homeframe.chores.household import household

        return {m.id: m.name for m in household(self._ctx)}

    def chart_row(self, console: Console, names: dict[str, str] | None = None) -> dict[str, Any]:
        names = names if names is not None else self._names()
        player = self.player_of(console)
        return {"id": console.id, "name": console.name, "on": console.id in self._since
                or console.in_use(self._state_of(console)),
                "player": player, "player_name": names.get(player, "")}

    def chart(self) -> list[dict[str, Any]]:
        """Each console, who is playing it and whether it is on: the chart's
        "Who's playing?" line."""
        consoles = [c for c in self.setup().consoles if c.active]
        if not consoles:
            return []
        names = self._names()
        return [self.chart_row(c, names) for c in consoles]

    # --- reading Home Assistant --------------------------------------------

    def _state_of(self, console: Console) -> str:
        return self._state_of_entity(console.entity_id)

    def _state_of_entity(self, entity_id: str) -> str:
        states = getattr(self._ctx, "states", None)
        got = states.get(entity_id) if states is not None else None
        return str((got or {}).get("state") or "")

    def _on_states(self, changes: dict[str, Any]) -> None:
        if self._interest.isdisjoint(changes):
            return
        try:
            for console in self.setup().consoles:
                if console.active and console.entity_id in changes:
                    state = changes[console.entity_id]
                    self.note(console, str((state or {}).get("state") or ""))
        except Exception:  # noqa: BLE001 - a listener must not take the store down
            log.exception("console_time_state_failed")

    def note(self, console: Console, state: str) -> None:
        """What the console's entity says now: on, it starts counting; off, the
        time so far is counted and the chart's pick ends."""
        was = console.id in self._since
        if console.lost(state):
            if not was:
                return
            lost_at = self._lost.setdefault(console.id, self._clock())
            if self._clock() - lost_at < LOST_GRACE_SECONDS:
                return
            # No news for too long: it went off when the news stopped.
            self._count(console, until=lost_at)
            self._stop_counting(console.id)
            log.info("console_off", console=console.id, lost=True)
            return
        self._lost.pop(console.id, None)
        on = console.in_use(state)
        if on and not was:
            self._since[console.id] = self._clock()
            log.info("console_on", console=console.id, player=self.player_of(console))
            self.poke()
        elif not on and was:
            self._count(console)
            self._stop_counting(console.id)
            log.info("console_off", console=console.id)

    def _count(self, console: Console, *, until: float | None = None) -> None:
        since = self._since.get(console.id)
        if since is None:
            return
        now = self._clock() if until is None else until
        seconds = int(now - since)
        if seconds <= 0:
            return
        end = since + seconds
        self._since[console.id] = end
        player = self.player_of(console)
        if not player:
            return
        # What another console of theirs already counted is not counted again.
        was = self._credited.get(player)
        start = max(since, was) if was is not None else since
        credit = int(end - start)
        if credit <= 0:
            return
        self._credited[player] = start + credit
        try:
            self._use(player, credit, console)
        except Exception:  # noqa: BLE001 - the next count tries again
            log.exception("console_time_unsaved", console=console.id)
            self._since[console.id] = since
            if was is None:
                self._credited.pop(player, None)
            else:
                self._credited[player] = was

    def _use(self, player: str, seconds: int, console: Console) -> None:
        """`seconds` just played by `player`: the part before midnight, if the
        game began yesterday, on yesterday."""
        by = f"console:{console.id}"
        now = self.ledger.now()
        began = now - timedelta(seconds=seconds)
        if began.date() < now.date():
            midnight = datetime.combine(now.date(), datetime.min.time(), tzinfo=now.tzinfo)
            before = min(seconds, int((midnight - began).total_seconds()))
            if before > 0:
                self.ledger.use(player, KIND, before, by=by, day=began.date().isoformat())
            seconds -= before
        if seconds > 0:
            self.ledger.use(player, KIND, seconds, by=by)

    def _stop_counting(self, console_id: str) -> None:
        self._since.pop(console_id, None)
        self._lost.pop(console_id, None)
        if self._picked.pop(console_id, None) is not None:
            self._keep_picks()
        told = self._told.get(console_id)
        if told is not None:
            # Off: the next time it goes on with no time left says so again.
            told.up_at = None
            told.acted = False
            if told.shown:
                told.shown = ""
                self._clear_alert(console_id)

    # --- the heads-up and the end ---------------------------------------------

    def look(self) -> None:
        """Count every console that is on, then say what its player's time says."""
        for console in self.setup().consoles:
            if not console.active:
                continue
            # What the listener may have missed (a restart, a dropped link). An
            # entity Home Assistant no longer has reads as off: better to count
            # too little than to count a console that isn't there.
            self.note(console, self._state_of(console))
            if console.id not in self._since:
                continue
            # No news: counted once it comes (on: all of it; never: up to when it stopped).
            if console.id not in self._lost:
                self._count(console)
            self._judge(console)

    def _judge(self, console: Console) -> None:
        player = self.player_of(console)
        day = self.ledger.state(player, KIND) if player else {"limited": False}
        if not day.get("limited"):
            told = self._told.pop(console.id, None)
            if told is not None and told.shown:
                self._clear_alert(console.id)
            return
        key = (player, str(day.get("day") or ""))
        told = self._told.get(console.id)
        if told is None or told.key != key:
            if told is not None and told.shown:
                self._clear_alert(console.id)
            told = self._told[console.id] = _Told(key=key)
        warn_s = int(day.get("warn_minutes") or 5) * 60
        left_s = int(day.get("left_s") or 0)
        if day.get("open") and left_s > warn_s:
            # Time enough (or time added since): nothing to say.
            if told.shown:
                told.shown = ""
                self._clear_alert(console.id)
            self._unlimit(console)
            told.warned = False
            told.up_at = None
            told.acted = False
            return
        if day.get("open"):
            self._unlimit(console)
            told.up_at = None
            told.acted = False
            if not told.warned:
                told.warned = True
                self._say(console, player, "warn", minutes=(left_s + 59) // 60)
            return
        now = self._clock()
        if told.up_at is None:
            told.up_at = now
            what = ("chores" if not day.get("gate_open", True)
                    else "bedtime" if day.get("bedtime_up") else "up")
            self._say(console, player, what, phone=not told.up_phone)
            told.up_phone = True
            return
        if console.action != "none" and not told.acted and now - told.up_at >= GRACE_SECONDS:
            told.acted = True
            self._fresh_limits()
            if console.action == "limit" and console.id not in self._limits:
                # Kept, so a restart still puts it back; a second time up
                # today (the limit at 0 already) keeps the first value.
                was = self._state_of_entity(console.action_entity)
                if was:
                    self._limits[console.id] = was
                    self._keep_limits()
            self._act(console, player)

    def _tag(self) -> str:
        from homeframe.core.locale import house_locale

        try:
            return house_locale(self._ctx.appearance.get())
        except Exception:  # noqa: BLE001 - no appearance (a bare app): US English
            return "en-US"

    def _words(self, console: Console, player: str, what: str, minutes: int,
               tag: str | None = None) -> tuple[str, str]:
        from homeframe.eink.words import digits, phrase

        tag = tag or self._tag()
        values = {"person": self._names().get(player, player), "console": console.name,
                  "minutes": digits(str(minutes), tag)}
        if what == "warn":
            return phrase(tag, "console_warn", **values), phrase(tag, "console_warn_say", **values)
        if what == "chores":
            return (phrase(tag, "console_chores", **values),
                    phrase(tag, "console_chores_say", **values))
        if what == "bedtime":
            say = "console_up_off" if console.action != "none" else "console_bedtime_say"
            return phrase(tag, "console_bedtime", **values), phrase(tag, say, **values)
        say = "console_up_off" if console.action != "none" else "console_up_say"
        return phrase(tag, "console_up", **values), phrase(tag, say, **values)

    def _say(self, console: Console, player: str, what: str, *, minutes: int = 0,
             phone: bool = True) -> None:
        title, message = self._words(console, player, what, minutes)
        told = self._told.get(console.id)
        if told is not None:
            told.shown = what if console.room else ""
        log.info("console_time_said", console=console.id, person=player, what=what)
        house = getattr(self._ctx, "house", None)
        if console.room and house is not None:
            try:
                house.raise_alert(key=ALERT_PREFIX + console.id, title=title, message=message,
                                  kind="console_time", rooms=[console.room],
                                  severity="warn" if what == "warn" else "alert",
                                  seconds=int(GRACE_SECONDS * 30))
            except Exception:  # noqa: BLE001 - the phone may still hear it
                log.exception("console_time_alert_failed", console=console.id)
        if phone:
            self._phone(console, player, what, minutes)

    def _phone(self, console: Console, player: str, what: str, minutes: int) -> None:
        """The same on the kid's phone, in the language their account chose."""
        from homeframe.chores.household import household
        from homeframe.core.errors import ServiceError
        from homeframe.messages import words
        from homeframe.messages.service import messages_of

        member = next((m for m in household(self._ctx) if m.id == player), None)
        if member is None or not member.entity_id:
            return
        try:
            service = messages_of(self._ctx)
            if not service.has_phone(member.entity_id):
                return
            tag = words.person_tag(self._ctx, member.entity_id)
            title, message = self._words(console, player, what, minutes, tag)
            service.send(text=f"{title}. {message}", person=member.entity_id, deliver="phone",
                         hours=1, sender=words.say(tag, "console_time"))
        except ServiceError as exc:
            log.warning("console_time_phone_failed", person=player, error=exc.detail)
        except Exception:  # noqa: BLE001 - the walls still have it
            log.exception("console_time_phone_failed", person=player)

    def _clear_alert(self, console_id: str) -> None:
        house = getattr(self._ctx, "house", None)
        if house is None:
            return
        self._spawn(house.dismiss(ALERT_PREFIX + console_id, caller=CALLER))

    def _act(self, console: Console, player: str) -> None:
        """The admin's end-of-time action: turn off the plug or the player, or
        run their script."""
        services = getattr(self._ctx, "services", None)
        if services is None:
            return
        entity = console.action_entity
        if console.action == "script":
            call = services.call("script", entity.split(".", 1)[1], service_data={
                "console": console.id, "person": player}, caller=CALLER)
        elif console.action == "limit":
            # The console's own "Max screentime today" at 0: its parental
            # controls put the game to rest (with their "Suspend software" on).
            call = services.call("number", "set_value", service_data={"value": 0},
                                 target={"entity_id": entity}, caller=CALLER)
        else:
            call = services.call(entity.split(".", 1)[0], "turn_off",
                                 target={"entity_id": entity}, caller=CALLER)

        async def run() -> None:
            try:
                result = await call
                if not getattr(result, "ok", True):
                    log.warning("console_time_action_failed", console=console.id,
                                error=getattr(result, "error", ""))
                    return
                log.info("console_time_action", console=console.id, action=console.action,
                         entity=entity, person=player)
            except Exception as exc:  # noqa: BLE001 - the heads-up went out either way
                log.warning("console_time_action_failed", console=console.id, error=str(exc))
                return
            audit = getattr(self._ctx, "audit", None)
            if audit is not None:
                try:
                    audit.record(actor=CALLER, action="console_time.action", target=console.id,
                                 detail={"action": console.action, "entity": entity,
                                         "person": player})
                except Exception:  # noqa: BLE001 - the audit never stops it
                    log.exception("console_time_audit_failed")

        self._spawn(run())

    def _unlimit(self, console: Console) -> None:
        """Time was added after "limit" set the console's own limit to 0: its
        limit as it was before (kept in `LIMITS_ID`, so a restart in between
        still knows it), so the game can go on. Nothing to put back when it
        wasn't known, or was another day's."""
        if console.id not in self._limits or not self._fresh_limits():
            return
        was = self._limits.pop(console.id)
        self._keep_limits()
        if console.action != "limit":
            return
        try:
            value = float(was)
        except ValueError:
            return
        services = getattr(self._ctx, "services", None)
        if services is None:
            return
        call = services.call("number", "set_value", service_data={"value": value},
                             target={"entity_id": console.action_entity}, caller=CALLER)

        async def run() -> None:
            try:
                await call
                log.info("console_time_limit_back", console=console.id, value=value)
            except Exception as exc:  # noqa: BLE001 - the parents can set it on the console
                log.warning("console_time_limit_back_failed", console=console.id, error=str(exc))

        self._spawn(run())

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
        """Look again soon: a console went on, a player changed, or (the
        ledger's listener) somebody's console minutes moved."""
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
        wanted = {c.entity_id for c in self.setup().consoles if c.active}
        add, drop = wanted - self._interest, self._interest - wanted
        self._interest = wanted
        try:
            if add:
                await states.acquire(add)
            if drop:
                await states.release(drop)
        except Exception as exc:  # noqa: BLE001 - the tick reads what it can
            log.warning("console_time_follow_failed", error=str(exc))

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
                # On the loop, as the state listener is: one thread touches what
                # is counted and said (the API's writes are async for the same reason).
                self.look()
            except Exception:  # noqa: BLE001 - a tick must not die
                log.exception("console_time_tick_failed")
            if wake is None:
                await asyncio.sleep(TICK_SECONDS)
                continue
            try:
                await asyncio.wait_for(wake.wait(), timeout=TICK_SECONDS)
            except TimeoutError:
                pass


def console_time_of(ctx: Any) -> ConsoleTime:
    """The one service per context, made on first use."""
    service = getattr(ctx, "_console_time", None)
    if service is None:
        service = ConsoleTime(ctx)
        ctx._console_time = service  # noqa: SLF001
    return service


__all__ = ["CALLER", "ConsoleError", "ConsoleTime", "console_time_of"]
