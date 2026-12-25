"""An HDHomeRun tuner's own HTTP API, and SiliconDust's guide, read only.

    GET <tuner>/discover.json     model, tuner count, firmware, DeviceAuth
    GET <tuner>/lineup.json       every channel: GuideNumber, GuideName, URL, codecs, HD, DRM
    GET <tuner>/status.json       each tuner, and what it is tuned to (busy or free)
    GET https://api.hdhomerun.com/api/guide?DeviceAuth=...   a few hours of now/next, free
    GET https://api.hdhomerun.com/discover                   the tuners on this internet address

Nothing here writes to the tuner (never a channel scan, never a setting), and
nothing here opens a stream: the TVs play a channel straight from the tuner.

DeviceAuth is the tuner's own secret for SiliconDust's guide. It is read from
discover.json just before each guide read and handed straight to the guide
call: never kept, logged, returned or put in an error message.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

TIMEOUT = 10.0
GUIDE_URL = "https://api.hdhomerun.com/api/guide"
CLOUD_DISCOVER_URL = "https://api.hdhomerun.com/discover"
#: The name SiliconDust's tuners answer to on many home networks (mDNS).
LOCAL_NAME = "http://hdhomerun.local"


class HdhrError(Exception):
    """The tuner (or SiliconDust's guide) did not answer, or answered something else.

    The words never carry a URL: a guide URL has the tuner's DeviceAuth in it."""


class HdhrClient:
    def __init__(
        self,
        base_url: Callable[[], str],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        # The address is read per call: a change in the admin takes effect at once.
        self._base_url = base_url
        self._transport = transport

    async def _get(self, url: str, what: str, params: dict[str, Any] | None = None) -> Any:
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT, transport=self._transport) as client:
                response = await client.get(url, params=params)
        except httpx.HTTPError as exc:
            # No cause kept: httpx's words carry the URL, and the guide's has DeviceAuth in it.
            late = isinstance(exc, httpx.TimeoutException)
            words = f"{what} did not answer in time" if late else f"{what} is not answering"
            raise HdhrError(words) from None
        if response.status_code != 200:
            raise HdhrError(f"{what} answered {response.status_code}")
        try:
            return response.json()
        except ValueError:
            raise HdhrError(f"{what} answered, but not as an HDHomeRun") from None

    def _base(self, base: str | None) -> str:
        url = (base if base is not None else self._base_url()).rstrip("/")
        if not url:
            raise HdhrError("No HDHomeRun is connected")
        return url

    async def discover(self, base: str | None = None) -> dict[str, Any]:
        """The tuner's discover.json: the proof that the address is an HDHomeRun."""
        body = await self._get(f"{self._base(base)}/discover.json", "The tuner")
        if not isinstance(body, dict) or not body.get("DeviceID") or "TunerCount" not in body:
            raise HdhrError("That address answered, but not as an HDHomeRun")
        return body

    async def lineup(self, base: str | None = None) -> list[dict[str, Any]]:
        """Every channel the tuner found in its last scan (lineup.json)."""
        body = await self._get(f"{self._base(base)}/lineup.json", "The tuner's channel list")
        if not isinstance(body, list):
            raise HdhrError("The tuner's channel list was not a list")
        return [c for c in body if isinstance(c, dict)]

    async def status(self, base: str | None = None) -> list[dict[str, Any]]:
        """Each tuner and what it is tuned to; a free one has no VctNumber."""
        body = await self._get(f"{self._base(base)}/status.json", "The tuner's status")
        if not isinstance(body, list):
            raise HdhrError("The tuner's status was not a list")
        return [t for t in body if isinstance(t, dict)]

    async def guide(self, device_auth: str) -> list[dict[str, Any]]:
        """SiliconDust's guide for this tuner's channels: a few hours of now/next."""
        if not device_auth:
            raise HdhrError("The tuner did not give a guide key")
        body = await self._get(GUIDE_URL, "HDHomeRun's guide", params={"DeviceAuth": device_auth})
        if not isinstance(body, list):
            raise HdhrError("HDHomeRun's guide was not readable")
        return [c for c in body if isinstance(c, dict)]

    async def find(self) -> list[str]:
        """Addresses a tuner might be at: the ones SiliconDust has seen on this
        internet address (each tuner reports its local address there), and the
        tuner's own name on the home network. Each is checked by its
        discover.json before it is offered (api/hdhomerun.py)."""
        found: list[str] = []
        try:
            body = await self._get(CLOUD_DISCOVER_URL, "HDHomeRun's tuner finder")
        except HdhrError:
            body = []
        for device in body if isinstance(body, list) else []:
            if not isinstance(device, dict):
                continue
            base = str(device.get("BaseURL") or "")
            if not base and device.get("LocalIP"):
                base = f"http://{device['LocalIP']}"
            if base.startswith("http") and base not in found:
                found.append(base.rstrip("/"))
        if LOCAL_NAME not in found:
            found.append(LOCAL_NAME)
        return found
