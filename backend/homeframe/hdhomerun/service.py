"""One shared reader of the HDHomeRun's channels and guide (#314).

Every TV and every screen asks this, never the tuner: the channel list
(lineup.json) and SiliconDust's guide are read about every 15 minutes, and
what is on now and next is worked out from that guide on the server's clock
in between. If the guide cannot be read the channels still show, by name.

Off until a tuner is connected (Settings -> Connections -> HDHomeRun). Nothing
here tunes a channel: reading costs no tuner, a TV takes one only while it
plays a channel, straight from the tuner.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from typing import Any

from homeframe.core.logging import get_logger
from homeframe.ha.config import CONFIG_COLLECTION, HA_SCHEMA_VERSION
from homeframe.hdhomerun import guide
from homeframe.hdhomerun.client import HdhrClient, HdhrError
from homeframe.hdhomerun.config import HdhrConfigStore

log = get_logger(__name__)

#: How often the channels and the guide are read again (the guide is a cache this old at most).
REFRESH_SECONDS = 15 * 60.0
#: After a failed read of the channels, how long before the next try.
RETRY_SECONDS = 60.0


class HdhrService:
    def __init__(self, config: HdhrConfigStore, client: HdhrClient | None = None,
                 clock: Any = time.time) -> None:
        self.config = config
        self.client = client or HdhrClient(config.url)
        self._clock = clock
        self._channels: list[dict[str, Any]] = []
        self._lineups: dict[str, list[dict[str, Any]]] = {}
        self._affiliates: dict[str, str] = {}
        self.read_at: float = 0.0
        self.guide_at: float = 0.0
        self.error: str = ""
        self.guide_error: str = ""
        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()

    # --- reading ---------------------------------------------------------------

    async def refresh(self) -> None:
        """Read the channels and the guide once; on failure the last good copy stays."""
        found = self.config.get()
        if found is None:
            self._channels, self._lineups, self._affiliates = [], {}, {}
            self.read_at = self.guide_at = 0.0
            self.error = self.guide_error = ""
            return
        try:
            discover = await self.client.discover()
            lineup = await self.client.lineup()
        except HdhrError as exc:
            self.error = str(exc)
            log.info("hdhomerun_read_failed", error=self.error)
            return
        channels = guide.channel_list(lineup)
        self.read_at, self.error = self._clock(), ""
        if found.guide:
            try:
                # DeviceAuth goes from discover.json straight into this one call.
                by_number = guide.guide_by_number(
                    await self.client.guide(str(discover.get("DeviceAuth") or "")))
                self._lineups = {n: g["programs"] for n, g in by_number.items()}
                self._affiliates = {n: g["affiliate"] for n, g in by_number.items()}
                self.guide_at, self.guide_error = self._clock(), ""
            except HdhrError as exc:
                # Names only from now on, until the guide answers again; the
                # last guide read stays for what it still covers.
                self.guide_error = str(exc)
                log.info("hdhomerun_guide_failed", error=self.guide_error)
        else:
            self._lineups, self._affiliates, self.guide_at, self.guide_error = {}, {}, 0.0, ""
        for channel in channels:
            channel["affiliate"] = self._affiliates.get(channel["number"], "")
        self._channels = channels

    def next_wait(self) -> float:
        return RETRY_SECONDS if self.error else REFRESH_SECONDS

    async def _run(self) -> None:
        while True:
            try:
                await self.refresh()
            except Exception as exc:  # noqa: BLE001 - the reader never dies
                log.warning("hdhomerun_refresh_crashed", error=type(exc).__name__)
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

        `streams`: with the tuner's own stream address, for a TV that plays it."""
        now_ms = self._clock() * 1000
        out = []
        for channel in self._channels:
            on_now, later = guide.now_next(self._lineups.get(channel["number"], []), now_ms)
            entry = {**channel, "now": on_now, "next": later}
            if not streams:
                entry.pop("stream", None)
            out.append(entry)
        return out

    def channel(self, channel_id: str) -> dict[str, Any] | None:
        return next((c for c in self.channels(streams=True) if c["id"] == channel_id), None)

    def networks(self) -> dict[str, str]:
        """Network -> antenna channel number: the guide's, with the admin's picks over it."""
        found = self.config.get()
        return guide.network_map(self._channels, found.networks if found else {})

    def channel_for_game(self, game: dict[str, Any]) -> dict[str, Any] | None:
        """The antenna channel a game is on (sports/, #306): its shown network
        first, then its other TV broadcasts. Only number, name and id."""
        if not self._channels or not isinstance(game, dict):
            return None
        names = [str(game.get("network") or "")]
        for b in game.get("broadcasts") or []:
            if isinstance(b, dict) and b.get("type") in ("tv", "") and b.get("name"):
                names.append(str(b["name"]))
        found = guide.channel_for([n for n in names if n], self._channels, self.networks())
        if found is None:
            return None
        return {"id": found["id"], "number": found["number"], "name": found["name"]}

    def view(self, *, streams: bool = False) -> dict[str, Any]:
        configured = self.config.is_configured
        return {
            "configured": configured,
            "channels": self.channels(streams=streams) if configured else [],
            "read_at": self.read_at,
            "guide_at": self.guide_at,
            "error": self.error,
            "guide_error": self.guide_error,
            "now": int(self._clock() * 1000),
        }


def hdhomerun_of(ctx: Any) -> HdhrService:
    """The one reader per context, made on first use (no wiring in AppContext)."""
    service = getattr(ctx, "_hdhomerun", None)
    if service is None:
        service = HdhrService(HdhrConfigStore(
            ctx.store.collection(CONFIG_COLLECTION, current_version=HA_SCHEMA_VERSION)
        ))
        ctx._hdhomerun = service  # noqa: SLF001
    return service
