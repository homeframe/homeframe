"""One shared reader of Tunarr's channels and guide (#310).

Every TV and every screen asks this, never Tunarr: one read about once a
minute, and one more just after the first program on now ends, so a card's
"now" turns over on time. Between reads, what is on now and next is worked
out from the guide already read (four hours of it), on the server's clock.

Off until Tunarr is connected (Settings -> Connections -> Tunarr); saving the
connection wakes the reader at once. Nothing here starts a stream.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from typing import Any

from homeframe.core.logging import get_logger
from homeframe.ha.config import CONFIG_COLLECTION, HA_SCHEMA_VERSION
from homeframe.tunarr import guide
from homeframe.tunarr.client import TunarrClient, TunarrError
from homeframe.tunarr.config import TunarrConfigStore

log = get_logger(__name__)

#: How often the channels and guide are read again.
REFRESH_SECONDS = 60.0
#: How far ahead the guide is read: "next" is always in it.
GUIDE_AHEAD_MS = 4 * 3600_000
#: The soonest a program's end brings the next read, and how long after it.
MIN_WAIT_SECONDS = 5.0
AFTER_END_SECONDS = 2.0
#: After a failed read, how long before the next try.
RETRY_SECONDS = 30.0


def stream_url(base_url: str, channel_id: str) -> str:
    """The channel's HLS playlist on Tunarr (Tunarr's /stream/channels/<id>.m3u8)."""
    return f"{base_url.rstrip('/')}/stream/channels/{channel_id}.m3u8"


class TunarrService:
    def __init__(self, config: TunarrConfigStore, client: TunarrClient | None = None,
                 clock: Any = time.time) -> None:
        self.config = config
        self.client = client or TunarrClient(config.url)
        self._clock = clock
        self._channels: list[dict[str, Any]] = []
        self._lineups: dict[str, list[dict[str, Any]]] = {}
        self.read_at: float = 0.0
        self.error: str = ""
        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()

    # --- reading ---------------------------------------------------------------

    async def refresh(self) -> None:
        """Read the channels and the guide once; on failure the last good copy stays."""
        if not self.config.is_configured:
            self._channels, self._lineups, self.read_at, self.error = [], {}, 0.0, ""
            return
        now_ms = self._clock() * 1000
        try:
            raw = await self.client.channels()
            found = await self.client.guide(now_ms - 60_000, now_ms + GUIDE_AHEAD_MS)
        except TunarrError as exc:
            self.error = str(exc)
            log.info("tunarr_read_failed", error=self.error)
            return
        by_id = {str(c.get("id")): c for c in raw}
        self._channels = guide.channel_list(raw)
        self._lineups = {
            c["id"]: guide.lineup(found.get(c["id"]) or {}, by_id.get(c["id"]))
            for c in self._channels
        }
        self.read_at = self._clock()
        self.error = ""

    def next_wait(self) -> float:
        """Seconds until the next read: a minute, or just after the first program on now ends."""
        if self.error:
            return RETRY_SECONDS
        now_ms = self._clock() * 1000
        soonest = guide.soonest_change(self._lineups, now_ms)
        wait = REFRESH_SECONDS
        if soonest is not None:
            wait = min(wait, (soonest - now_ms) / 1000 + AFTER_END_SECONDS)
        return max(MIN_WAIT_SECONDS, wait)

    async def _run(self) -> None:
        while True:
            try:
                await self.refresh()
            except Exception as exc:  # noqa: BLE001 - the reader never dies
                log.warning("tunarr_refresh_crashed", error=type(exc).__name__)
            wait = self.next_wait() if self.config.is_configured else 3600.0
            self._wake.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), wait)

    def wake(self) -> None:
        """Read again now (the connection was saved or removed)."""
        self._wake.set()

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    # --- what the screens get --------------------------------------------------

    def channels(self, *, streams: bool = False) -> list[dict[str, Any]]:
        """Each channel with what is on now and next, at this moment.

        `streams`: with each channel's stream address, for a TV that plays it.
        """
        now_ms = self._clock() * 1000
        base = self.config.url()
        out = []
        for channel in self._channels:
            on_now, later = guide.now_next(self._lineups.get(channel["id"], []), now_ms)
            entry = {**channel, "now": on_now, "next": later}
            if streams and base:
                entry["stream"] = stream_url(base, channel["id"])
            out.append(entry)
        return out

    def view(self, *, streams: bool = False) -> dict[str, Any]:
        return {
            "configured": self.config.is_configured,
            "channels": self.channels(streams=streams) if self.config.is_configured else [],
            "read_at": self.read_at,
            "error": self.error,
            "now": int(self._clock() * 1000),
        }


def tunarr_of(ctx: Any) -> TunarrService:
    """The one reader per context, made on first use (no wiring in AppContext)."""
    service = getattr(ctx, "_tunarr", None)
    if service is None:
        service = TunarrService(TunarrConfigStore(
            ctx.store.collection(CONFIG_COLLECTION, current_version=HA_SCHEMA_VERSION)
        ))
        ctx._tunarr = service  # noqa: SLF001
    return service
