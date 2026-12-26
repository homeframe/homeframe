"""Tunarr's HTTP API, the few reads Homeframe needs (Tunarr 1.x and later).

    GET /api/version          {"tunarr": "1.2.3", ...}: the connection's proof
    GET /api/channels         every channel (id, number, name, ...)
    GET /api/guide/channels   each channel's programs between two times
    GET /stream/channels/<id>.m3u8   a channel's playlist, for a TV that plays it
                              through Homeframe (tunarr/sound.py)

Nothing here writes to Tunarr. Reading the guide costs Tunarr nothing; a
channel only works while somebody plays it, and a playlist is only read for a
TV that is playing it.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx

TIMEOUT = 10.0


class TunarrError(Exception):
    """Tunarr did not answer, or answered something that is not Tunarr."""


def _iso(ms: float) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class TunarrClient:
    def __init__(
        self,
        base_url: Callable[[], str],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        # The address is read per call: a change in the admin takes effect at once.
        self._base_url = base_url
        self._transport = transport

    async def _response(
        self, path: str, params: dict[str, Any] | None = None, base: str | None = None
    ) -> httpx.Response:
        url = (base if base is not None else self._base_url()).rstrip("/")
        if not url:
            raise TunarrError("Tunarr is not connected")
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT, transport=self._transport) as client:
                response = await client.get(f"{url}{path}", params=params)
        except httpx.TimeoutException as exc:
            raise TunarrError("Tunarr did not answer in time") from exc
        except httpx.HTTPError as exc:
            raise TunarrError("Tunarr is not answering at that address") from exc
        if response.status_code != 200:
            raise TunarrError(f"Tunarr answered {response.status_code}")
        return response

    async def _get(
        self, path: str, params: dict[str, Any] | None = None, base: str | None = None
    ) -> Any:
        response = await self._response(path, params, base)
        try:
            return response.json()
        except ValueError as exc:
            raise TunarrError("That address answered, but not as Tunarr") from exc

    async def version(self, base: str | None = None) -> str:
        """Tunarr's version: the proof that the address is Tunarr."""
        body = await self._get("/api/version", base=base)
        version = body.get("tunarr") if isinstance(body, dict) else None
        if not isinstance(version, str) or not version:
            raise TunarrError("That address answered, but not as Tunarr")
        return version

    async def channels(self) -> list[dict[str, Any]]:
        body = await self._get("/api/channels")
        if not isinstance(body, list):
            raise TunarrError("Tunarr's channel list was not a list")
        return [c for c in body if isinstance(c, dict)]

    async def guide(self, start_ms: float, end_ms: float) -> dict[str, Any]:
        """Each channel's programs from `start_ms` to `end_ms`, by channel id."""
        body = await self._get(
            "/api/guide/channels", {"dateFrom": _iso(start_ms), "dateTo": _iso(end_ms)}
        )
        if isinstance(body, list):  # an older Tunarr answered a list of channels
            return {str(c.get("id")): c for c in body if isinstance(c, dict)}
        if not isinstance(body, dict):
            raise TunarrError("Tunarr's guide was not readable")
        return body

    async def playlist(self, channel_id: str) -> str:
        """A channel's HLS playlist as Tunarr wrote it (its stream_url)."""
        response = await self._response(f"/stream/channels/{quote(channel_id, safe='')}.m3u8")
        text = response.text
        if not text.lstrip().startswith("#EXTM3U"):
            raise TunarrError("Tunarr's playlist was not a playlist")
        return text
