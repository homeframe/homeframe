"""The clock that changes a Frame TV's Art Mode picture (#398).

**When it may act.** Only while the TV itself says it is in Art Mode, asked
just before the picture is sent and again just before it is chosen. Homeframe
never turns the TV on, never brings Art Mode up, never presses a key and never
changes its input, its slideshow or any Art Mode setting. In detail:

- The TV says "standby" (its REST description): left alone, and the art
  channel is not even opened. A 2022 Frame's art service answers "in Art Mode"
  while the TV is off, so that answer alone is not believed.
- A 2025 or later Frame says "standby" in Art Mode too, so off and Art Mode
  look the same. It is left alone as well, unless an admin chose to believe
  the art service for that TV (`ArtTv.trust_standby`).
- Somebody is watching (Art Mode is off), the TV's own slideshow is running,
  or it is turned to portrait: left alone.
- A different TV answers at the address: left alone.

**When it stops itself** until a person starts it again (`ArtState.stopped`):
the TV no longer knows Homeframe (asking again would put a prompt on the
screen); the TV left Art Mode right after a change (some Frames have been
reported to switch to their last input when a picture is chosen, and that must
happen once at most); or Homeframe's own pictures pile up because the TV does
not delete them, or does not list them as they were sent.

**What it leaves on the TV.** The new picture is added, chosen, and only then
are Homeframe's earlier ones deleted. Nothing else on the TV is ever deleted
(model.py says how a picture is known to be ours), and there are never more
than `OURS_MOST` of Homeframe's.

**Cost.** One look per TV when a picture is due; while the TV is off or being
watched, another every `RETRY_SECONDS`. With the feature off, or no TV due,
nothing is sent to any TV.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeframe.art_tv import picture
from homeframe.art_tv.client import About, ArtChannel, FrameTv, FrameTvError
from homeframe.art_tv.model import FEATURE, ArtState, ArtTv, Ours, same_photos, store_of
from homeframe.core.logging import get_logger
from homeframe.pictures import shown

log = get_logger(__name__)

TICK_MAX = 900.0
RETRY_SECONDS = 600.0
#: A day's picture changes at this hour, as the day itself does for a household.
DAY_STARTS = 4
#: The most of its own pictures left on a TV that will not delete them.
OURS_MOST = 6
#: How long the TV is given to settle after a picture is chosen, each of
#: `SETTLE_TRIES` times it is asked what it shows.
SETTLE_SECONDS = 2.0
SETTLE_TRIES = 3
#: The oldest Frame whose Art Mode this knows (art service 2 and later).
ART_VERSION_LEAST = 2
#: From this model year a Frame says "standby" while in Art Mode.
STANDBY_IN_ART_FROM = 2025

#: What a look came to; the admin words each (`admin.artTvs.outcome.*`).
OUTCOMES = frozenset({
    "changed", "off", "unsure", "watching", "slideshow", "upright", "no_photos",
    "other_tv", "too_old", "left_art", "not_shown", "cannot_delete",
    "not_paired", "no_answer", "storage_full", "busy", "terms", "failed",
})
#: The change was made, or tried as far as it goes: next time is the next one.
_DONE = frozenset({"changed", "not_shown"})
#: Only a person starts it again after these.
_STOPS = frozenset({"not_paired", "left_art", "cannot_delete"})

#: Makes the client for a TV; a test puts its stand-in here.
connect: Callable[[str, str], FrameTv] = FrameTv


def is_due(tv: ArtTv, state: ArtState, now: float) -> bool:
    return tv.on and not state.stopped and now >= due_at(tv, state)


def due_at(tv: ArtTv, state: ArtState) -> float:
    """When this TV's next picture is due (0: now)."""
    if state.changed_at is None:
        return 0.0
    if tv.every < 24:
        return state.changed_at + tv.every * 3600
    last = datetime.fromtimestamp(state.changed_at).astimezone()
    day = (last - timedelta(hours=DAY_STARTS)).date() + timedelta(days=1)
    return datetime(day.year, day.month, day.day, DAY_STARTS).astimezone().timestamp()


class _Leave(Exception):
    """Nothing to do on this TV now, and why (one of `OUTCOMES`)."""

    def __init__(self, outcome: str) -> None:
        super().__init__(outcome)
        self.outcome = outcome


class ArtTvService:
    def __init__(self, ctx: Any, *, clock: Callable[[], float] = time.time) -> None:
        self._ctx = ctx
        self._clock = clock
        self._task: asyncio.Task | None = None
        self._wake: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        #: One TV at a time, and never one TV twice at once.
        self._busy = asyncio.Lock()
        self._retry: dict[str, float] = {}

    # --- lifecycle --------------------------------------------------------------

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._wake = asyncio.Event()
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    def poke(self, tv_id: str = "") -> None:
        """Look again now (a TV or its settings were saved)."""
        self._retry.pop(tv_id, None)
        if self._loop is not None and self._wake is not None:
            with contextlib.suppress(RuntimeError):
                self._loop.call_soon_threadsafe(self._wake.set)

    async def _run(self) -> None:
        assert self._wake is not None
        while True:
            self._wake.clear()
            try:
                delay = await self.tick()
            except Exception:  # noqa: BLE001 - the loop must not die
                log.exception("art_tv_tick_failed")
                delay = RETRY_SECONDS
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=delay)

    def on(self) -> bool:
        from homeframe.features.gates import feature_on

        try:
            return feature_on(self._ctx, FEATURE)
        except Exception:  # noqa: BLE001 - unreadable switches: off
            return False

    async def tick(self) -> float:
        """Change what is due; the seconds until it should look again."""
        if not self.on():
            return TICK_MAX
        store = store_of(self._ctx)
        delay = TICK_MAX
        for tv in store.tvs():
            now = self._clock()
            if is_due(tv, store.state(tv.id), now) and now >= self._retry.get(tv.id, 0.0):
                outcome = await self.change(tv.id)
                if outcome not in _DONE:
                    self._retry[tv.id] = self._clock() + RETRY_SECONDS
            state = store.state(tv.id)
            if tv.on and not state.stopped:
                at = max(due_at(tv, state), self._retry.get(tv.id, 0.0))
                delay = min(delay, max(1.0, at - self._clock()))
        return delay

    # --- one TV -----------------------------------------------------------------

    async def change(self, tv_id: str) -> str:
        """Put the next photo on this TV if it may be; what came of it."""
        async with self._busy:
            store = store_of(self._ctx)
            tv = store.get(tv_id)
            if tv is None:
                return "failed"
            state = store.state(tv_id)
            client = connect(tv.host, store.token(tv_id))

            def keep() -> None:
                store.save_state(tv_id, state)

            try:
                outcome = await self._change(tv, state, client, keep)
            except _Leave as leave:
                outcome = leave.outcome
            except FrameTvError as exc:
                outcome = "off" if exc.code == "unreachable" else exc.code
            except Exception as exc:  # noqa: BLE001 - one TV never stops the others
                # Its kind only: an error's own words could hold the channel's address.
                log.warning("art_tv_change_failed", tv=tv_id, error=type(exc).__name__)
                outcome = "failed"
            if client.token:
                store.save_token(tv_id, client.token)
            state.outcome = outcome
            state.checked_at = self._clock()
            if outcome in _DONE or outcome == "left_art":
                state.changed_at = state.checked_at
                now_set = store.get(tv_id)
                if now_set is not None and not same_photos(now_set, tv):
                    state.changed_at = None  # chosen from the settings before this save
            state.stopped = outcome if outcome in _STOPS else ""
            keep()
            log.info("art_tv_looked", tv=tv_id, outcome=outcome)
            return outcome

    @staticmethod
    def _may_look(tv: ArtTv, about: About) -> None:
        """Whether the TV's own description leaves it open that this is the
        right TV, in Art Mode."""
        if tv.device_id and about.id != tv.device_id:
            raise _Leave("other_tv")
        if about.power != "on":
            if about.year < STANDBY_IN_ART_FROM:
                raise _Leave("off")
            if not tv.trust_standby:
                raise _Leave("unsure")

    @staticmethod
    async def _may_change(art: ArtChannel) -> None:
        if not await art.showing_art():
            raise _Leave("watching")

    async def _change(self, tv: ArtTv, state: ArtState, client: FrameTv,
                      keep: Callable[[], None]) -> str:
        about = await client.about()
        self._may_look(tv, about)
        async with client.art() as art:
            await self._may_change(art)
            if await art.version() < ART_VERSION_LEAST:
                raise _Leave("too_old")
            if await art.own_slideshow():
                raise _Leave("slideshow")
            if await art.upright():
                raise _Leave("upright")
            listed = await art.contents()
            self._reconcile(state, listed)
            keep()

            size = (about.width, about.height)
            choices = await picture.choices(self._ctx, tv, size)
            if not choices:
                raise _Leave("no_photos")
            # One sent before the TV was switched to something else, and still
            # a photo this TV may show, is used rather than sent twice.
            new = next((one for one in state.mine(listed)
                        if not one.shown and one.ref in choices), None)
            if new is None:
                if len(state.ours) + len(state.unconfirmed) >= OURS_MOST:
                    raise _Leave("cannot_delete")
                new = await self._send(art, state, listed, choices, size, keep)

            before = await art.current()
            if not state.before and before and all(one.id != before for one in state.ours):
                state.before = before
                keep()
            await self._may_change(art)
            await art.select(new.id)
            settled = await self._settled(art, new.id)
            if settled != "changed":
                return settled
            new.shown = True
            state.unconfirmed = []  # not listed beside this one: they never arrived
            shown.mark(picture.screen_id(tv), [new.ref])
            keep()
            await art.delete([one.id for one in state.mine(await art.contents())
                              if one.id != new.id])
            self._reconcile(state, await art.contents())
            return "changed"

    @staticmethod
    async def _settled(art: ArtChannel, content_id: str) -> str:
        """What choosing a picture came to. A TV that says nothing now counts
        as having left Art Mode: better stopped than lighting up every day."""
        showing = ""
        try:
            for _ in range(SETTLE_TRIES):
                await asyncio.sleep(SETTLE_SECONDS)
                if not await art.showing_art():
                    return "left_art"
                showing = await art.current()
                if showing == content_id:
                    return "changed"
        except FrameTvError:
            return "left_art"
        return "not_shown"

    async def _send(self, art: ArtChannel, state: ArtState, listed: dict[str, str],
                    choices: dict[str, bool], size: tuple[int, int],
                    keep: Callable[[], None]) -> Ours:
        """The next photo that can be read, on the TV."""
        for ref, drawing in list(choices.items())[:5]:
            jpeg = await picture.make(ref, size, whole=drawing)
            if jpeg is not None:
                break
        else:
            raise _Leave("no_photos")
        # Making the picture took a while: somebody may have sat down to watch.
        await self._may_change(art)
        # The date is how a picture is known, and it is in whole seconds: one
        # no other picture on the TV has.
        taken = {*listed.values(), *(one.date for one in state.ours + state.unconfirmed)}
        moment = datetime.fromtimestamp(self._clock())
        while (stamp := moment.strftime("%Y:%m:%d %H:%M:%S")) in taken:
            moment += timedelta(seconds=1)
        # Written down before it is sent, so a picture whose arrival is never
        # confirmed (a slow TV, a restart here) is still known as ours later.
        sent = Ours(id="", date=stamp, ref=ref)
        state.unconfirmed.append(sent)
        keep()
        try:
            content_id = await art.upload(jpeg, stamp)
        except FrameTvError as exc:
            if exc.code != "no_answer":
                state.unconfirmed.remove(sent)  # the TV said no: nothing is coming
            raise
        # Found by its date, not by the id just heard: that can be another
        # picture's late arrival. On a TV that does not keep the date nothing
        # can be known as ours, and this stops at `OURS_MOST`.
        self._reconcile(state, await art.contents())
        keep()
        arrived = next((one for one in state.ours if one.date == stamp), None)
        if arrived is None:
            log.info("art_tv_picture_not_listed", heard=bool(content_id))
            raise FrameTvError("no_answer")
        return arrived

    @staticmethod
    def _reconcile(state: ArtState, listed: dict[str, str]) -> None:
        """`ours` as the TV has it now: a late arrival taken in, and what is
        gone, or is no longer the picture we sent, forgotten (never deleted)."""
        by_date = {date: cid for cid, date in listed.items() if date}
        for one in list(state.unconfirmed):
            if one.date in by_date:
                state.unconfirmed.remove(one)
                state.ours.append(one.model_copy(update={"id": by_date[one.date]}))
        state.ours = state.mine(listed)

    # --- taking Homeframe's pictures off --------------------------------------------

    async def clean(self, tv_id: str) -> int:
        """Delete Homeframe's pictures from this TV and put back the one it
        showed before, if it is in Art Mode now; how many are left on it."""
        async with self._busy:
            store = store_of(self._ctx)
            tv = store.get(tv_id)
            if tv is None:
                return 0
            state = store.state(tv_id)
            if not state.ours and not state.unconfirmed:
                return 0
            client = connect(tv.host, store.token(tv_id))
            with contextlib.suppress(FrameTvError, _Leave):
                self._may_look(tv, await client.about())
                async with client.art() as art:
                    await self._may_change(art)
                    listed = await art.contents()
                    self._reconcile(state, listed)
                    mine = [one.id for one in state.ours]
                    if state.before in listed and await art.current() in mine:
                        await art.select(state.before)
                    await art.delete(mine)
                    self._reconcile(state, await art.contents())
            store.save_state(tv_id, state)
            return len(state.ours) + len(state.unconfirmed)


def art_tvs_of(ctx: Any) -> ArtTvService:
    held = getattr(ctx, "_art_tv_service", None)
    if held is None:
        held = ArtTvService(ctx)
        ctx._art_tv_service = held  # noqa: SLF001
    return held
