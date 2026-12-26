"""Homedocs' share links, the two reads the guide needs.

    GET /api/share/<token>             what the link shares: a page, or a folder and its pages
    GET /api/share/<token>/doc?path=   one page's Markdown

Both answer without a sign-in, for an enabled link only; a link that was
disabled or deleted answers 404, the same as one that never was.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from homeframe.house_guide.config import GuideConnection

#: One wait on Homedocs: to connect, or for its next bytes.
TIMEOUT = 10.0
#: The whole answer: a server that sends a little at a time never reaches TIMEOUT.
TOTAL_TIMEOUT = 15.0
#: A page of words is a few KB; more than this is not one.
MAX_BYTES = 1024 * 1024


class HomedocsError(Exception):
    """Homedocs did not answer, or not as Homedocs. Its words are for a person."""


class HomedocsClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def _get(
        self, conn: GuideConnection, path: str = "", params: dict[str, str] | None = None
    ) -> dict[str, Any]:
        # No redirects (httpx's default): the token in the path goes to this address only.
        url = f"{conn.base_url}/api/share/{conn.token}{path}"
        try:
            async with (
                asyncio.timeout(TOTAL_TIMEOUT),
                httpx.AsyncClient(timeout=TIMEOUT, transport=self._transport) as client,
                client.stream("GET", url, params=params) as response,
            ):
                body = b""
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise HomedocsError("That Homedocs page is too big to show")
        except (TimeoutError, httpx.TimeoutException) as exc:
            raise HomedocsError("Homedocs did not answer in time") from exc
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            # The exception's own words can hold the address, token included.
            raise HomedocsError("Homedocs is not answering at that address") from exc
        if response.status_code == 404:
            raise HomedocsError("Homedocs does not share that any more")
        if response.status_code != 200:
            raise HomedocsError(f"Homedocs answered {response.status_code}")
        try:
            found = httpx.Response(200, content=body).json()
        except ValueError as exc:
            raise HomedocsError("That address answered, but not as Homedocs") from exc
        if not isinstance(found, dict):
            raise HomedocsError("That address answered, but not as Homedocs")
        return found

    async def share(self, conn: GuideConnection) -> dict[str, Any]:
        found = await self._get(conn)
        if found.get("type") not in ("page", "folder"):
            raise HomedocsError("That address answered, but not as Homedocs")
        return found

    async def page(self, conn: GuideConnection, path: str) -> str:
        """One page's Markdown."""
        content = (await self._get(conn, "/doc", {"path": path})).get("content")
        if not isinstance(content, str):
            raise HomedocsError("That address answered, but not as Homedocs")
        return content
