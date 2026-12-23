"""Cameras straight from Home Assistant, for a house without Frigate.

A Reolink, Ring, UniFi Protect, Nest or plain RTSP camera that Home Assistant
has is a `camera.*` entity there, and Home Assistant already serves three ways
to see it. This server reads them with its own Home Assistant token and hands
the screens the bytes, so a screen never holds that token and never learns
Home Assistant's address (the same rule as Frigate's, api/frigate.py):

- **A still** (`/api/camera_proxy/<entity>`): every camera has one. Kept for
  `STILL_SECONDS`, so a wall of tiles and a doorbell ringing on six screens is
  one fetch, and capped at `MAX_STILL_BYTES`.
- **Refreshing stills** (`/api/camera_proxy_stream/<entity>?interval=`): Home
  Assistant's MJPEG, which for a camera without video of its own is its still
  again every `interval` seconds. The last rung, as Frigate's MJPEG is.
- **Live video** (`camera/stream`, HLS): for a camera Home Assistant can stream
  (RTSP behind it: Reolink, UniFi Protect, ONVIF, generic). Home Assistant's
  HLS is fragmented MP4, so the server reads its low-latency parts as they come
  and passes them on over the socket the screens' MSE player already speaks
  (go2rtc's: a JSON line naming the codecs, then the init segment, then the
  fragments). The screen decodes H.264 in hardware, as it does for Frigate.

The names a screen uses: a Frigate camera is its Frigate name (letters, digits,
`-` and `_`, never a dot); a Home Assistant camera is its entity id,
`camera.front_door`. So one string says which, everywhere a camera is named (a
tile, a doorbell, a board's cameras), and nothing that worked with Frigate
changes.

WebRTC through Home Assistant (`camera/webrtc/offer`) and talking back are not
here: see docs/help/cameras-from-home-assistant.md.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from homeframe.core.logging import get_logger
from homeframe.ha.entity_ids import valid_entity_id
from homeframe.ha.urls import rest_url

log = get_logger(__name__)

#: A still is shared this long: one fetch from Home Assistant for every screen
#: that asks within it (a TV refreshes its still a few times a second).
STILL_SECONDS = 1.0
#: A still larger than this is refused (a 4K JPEG is about 1.5 MB).
MAX_STILL_BYTES = 8 * 1024 * 1024
#: The camera list is read again after this long, or when a name is not in it.
LIST_SECONDS = 30.0
#: A miss reads the list again at most this often (a tampered board naming
#: cameras that do not exist must not become one Home Assistant read per tap).
LIST_RETRY_SECONDS = 5.0
#: Refreshing stills: one a second unless asked for faster (never faster than 2).
MJPEG_INTERVAL = 1.0
MIN_MJPEG_INTERVAL = 0.5
#: How long Home Assistant has to have the first part of a stream.
FIRST_PART_SECONDS = 15.0
#: A stream that brings nothing new for this long is over.
STALL_SECONDS = 20.0
#: A fragment larger than this ends the stream (a part is about a second).
MAX_PART_BYTES = 16 * 1024 * 1024
TIMEOUT_SECONDS = 10.0
#: A camera's HLS address at Home Assistant is asked again after this long.
HLS_ROOT_SECONDS = 60.0
#: A media playlist larger than this is refused (one is a few kilobytes).
MAX_PLAYLIST_BYTES = 512 * 1024
#: How many stills are kept at once (each camera at one or two heights).
MAX_STILLS = 64

_CAMERA_ID = re.compile(r"^camera\.[a-z0-9_]+$")
_CODECS = re.compile(r'CODECS="([^"]+)"')
_PART = re.compile(r'#EXT-X-PART:([^\n]*)')
_ATTR = re.compile(r'([A-Z-]+)=("[^"]*"|[^,]*)')
_SEGMENT_URI = re.compile(r"^\./segment/(\d+)\.m4s$")
_PART_URI = re.compile(r"^\./segment/(\d+)\.(\d+)\.m4s$")


class HACameraError(Exception):
    """Why a camera could not be read. `status` is the HTTP answer a screen gets."""

    def __init__(self, message: str, status: int = 502, code: str = "upstream") -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def is_ha_camera(name: Any) -> bool:
    """Whether a screen's camera name is a Home Assistant camera (`camera.x`)."""
    return isinstance(name, str) and bool(_CAMERA_ID.match(name)) and valid_entity_id(name)


# --- HLS, pure ---------------------------------------------------------------------


def master_codecs(text: str) -> str:
    """The codecs Home Assistant's master playlist names (`avc1.42c016`,
    `avc1.640028,mp4a.40.2`); "" when it names none."""
    found = _CODECS.search(text or "")
    return found.group(1).strip() if found else ""


@dataclass
class Playlist:
    """What a Home Assistant media playlist says, by (segment, part)."""

    #: (segment, part) -> whether that part starts with a keyframe.
    parts: dict[tuple[int, int], bool] = field(default_factory=dict)
    #: Segments whose every part is out (the playlist lists them whole).
    complete: set[int] = field(default_factory=set)


def parse_playlist(text: str) -> Playlist:
    out = Playlist()
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith("#EXT-X-PART:"):
            attrs = dict(_ATTR.findall(line.split(":", 1)[1]))
            uri = attrs.get("URI", "").strip('"')
            found = _PART_URI.match(uri)
            if found:
                key = (int(found.group(1)), int(found.group(2)))
                out.parts[key] = attrs.get("INDEPENDENT", "").upper() == "YES"
        else:
            found = _SEGMENT_URI.match(line)
            if found:
                out.complete.add(int(found.group(1)))
    return out


def start_part(playlist: Playlist) -> tuple[int, int] | None:
    """Where a new viewer starts: the newest part that begins with a keyframe
    (the picture can be decoded from it on), so the screen is as live as Home
    Assistant is. None: no such part yet."""
    starts = [key for key, independent in playlist.parts.items() if independent]
    return max(starts) if starts else None


#: The pieces of a Home Assistant stream a player may ask for, by the name it
#: is relayed under (`relay_playlist`): the init segment, a segment, a part.
RELAY_INIT = "init.mp4"
RELAY_PIECE = re.compile(r"^(?:init\.mp4|\d{1,9}\.m4s|\d{1,9}\.\d{1,4}\.m4s)$")
_HA_PIECE = re.compile(r"^(?:\./)?(?:segment/)?(init\.mp4|\d{1,9}\.m4s|\d{1,9}\.\d{1,4}\.m4s)$")
_URI_ATTR = re.compile(r'URI="([^"]*)"')
#: The query a low-latency player sends with a playlist reload (blocking
#: reload, delta updates); passed on to Home Assistant, nothing else is.
RELAY_QUERY = ("_HLS_msn", "_HLS_part", "_HLS_skip")


def relay_playlist(text: str, prefix: str) -> str:
    """Home Assistant's media playlist for a player that reaches it through
    this server: every address becomes `prefix` + the piece's name (`init.mp4`,
    `12.m4s`, `12.3.m4s`), which `relay_piece` serves. Pure.

    The low-latency tags stay (parts, preload hints, blocking reload), so a
    player that knows LL-HLS is as live as Home Assistant. A line naming
    anything else (another rendition's playlist) is left out: the relay serves
    only this camera's pieces."""
    out = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            uris = _URI_ATTR.findall(line)
            if not uris:
                out.append(line)
                continue
            names = [_HA_PIECE.match(uri) for uri in uris]
            if not all(names):
                continue
            for uri, name in zip(uris, names, strict=True):
                line = line.replace(f'URI="{uri}"', f'URI="{prefix}{name.group(1)}"')  # type: ignore[union-attr]
            out.append(line)
            continue
        name = _HA_PIECE.match(line)
        if name:
            out.append(f"{prefix}{name.group(1)}")
        elif out and out[-1].startswith("#EXTINF"):
            out.pop()  # a segment this relay cannot serve: its duration goes with it
    return "\n".join(out) + "\n"


def next_part(at: tuple[int, int], playlist: Playlist) -> tuple[int, int]:
    """The part after `at`: the next of the same segment, or the first of the
    next one once the playlist says `at`'s segment is complete and has no
    part `at`."""
    segment, part = at
    if (segment, part) not in playlist.parts and segment in playlist.complete:
        return (segment + 1, 0)
    return at


# --- the cameras -------------------------------------------------------------------


@dataclass(frozen=True)
class HACamera:
    entity_id: str
    name: str
    #: Home Assistant says it can stream (`supported_features` has STREAM).
    stream: bool

    def to_dict(self) -> dict[str, Any]:
        return {"entity_id": self.entity_id, "name": self.name, "stream": self.stream}


def cameras_from_states(states: Any) -> list[HACamera]:
    """The cameras in a `get_states` answer, by name. Pure."""
    out = []
    for row in states or []:
        if not isinstance(row, dict):
            continue
        entity_id = str(row.get("entity_id") or "")
        if not is_ha_camera(entity_id):
            continue
        attributes = row.get("attributes") or {}
        try:
            features = int(attributes.get("supported_features") or 0)
        except (TypeError, ValueError):
            features = 0
        name = str(attributes.get("friendly_name") or "").strip() or (
            entity_id.split(".", 1)[1].replace("_", " ").capitalize())
        out.append(HACamera(entity_id, name, bool(features & 2)))
    return sorted(out, key=lambda c: (c.name.lower(), c.entity_id))


class HACameras:
    """The server's reads of Home Assistant's cameras (one per server: `cameras_of`)."""

    def __init__(self, ctx: Any) -> None:
        self._ctx = ctx
        #: For tests: Home Assistant's HTTP side without a Home Assistant.
        self.transport: httpx.AsyncBaseTransport | None = None
        self._list: list[HACamera] | None = None
        self._listed_at = 0.0
        self._list_lock = asyncio.Lock()
        self._stills: dict[tuple[str, int | None], tuple[float, bytes, str]] = {}
        #: Each streaming camera's HLS address at Home Assistant, and when it was asked.
        self._hls_roots: dict[str, tuple[float, str]] = {}
        self._still_locks: dict[tuple[str, int | None], asyncio.Lock] = {}
        #: Home Assistant fetches made, for tests and the log.
        self.fetches = 0

    # -- what Home Assistant has --

    def _connection(self) -> tuple[str, str]:
        config = getattr(self._ctx, "ha_config", None)
        connection = config.get() if config is not None else None
        token = config.get_token() if config is not None else None
        if connection is None or not token:
            raise HACameraError("Home Assistant is not set up", 503, "not_configured")
        return connection.base_url, token

    def cached(self) -> list[HACamera]:
        """The last list read, without asking (empty before the first)."""
        return list(self._list or [])

    async def cameras(self, *, fresh: bool = False) -> list[HACamera]:
        now = time.monotonic()
        if self._list is not None and not fresh and now - self._listed_at < LIST_SECONDS:
            return list(self._list)
        async with self._list_lock:
            now = time.monotonic()
            if self._list is not None and (
                    now - self._listed_at < (LIST_RETRY_SECONDS if fresh else LIST_SECONDS)):
                return list(self._list)
            try:
                states = await self._ctx.ha.send_command("get_states")
            except Exception as exc:  # noqa: BLE001 - no Home Assistant is no cameras
                if self._list is not None:
                    return list(self._list)
                raise HACameraError("Home Assistant did not answer", 503, "unreachable") from exc
            self._list = cameras_from_states(states)
            self._listed_at = time.monotonic()
            return list(self._list)

    async def camera(self, entity_id: str) -> HACamera:
        """The camera by its id, or HACameraError 404: only a camera Home
        Assistant has is ever read (a board names cameras; a tampered one must
        not steer a read anywhere else)."""
        if not is_ha_camera(entity_id):
            raise HACameraError(f"Not a camera: {entity_id!r}", 404, "unknown")
        for fresh in (False, True):
            for camera in await self.cameras(fresh=fresh):
                if camera.entity_id == entity_id:
                    return camera
        raise HACameraError(f"Unknown camera: {entity_id!r}", 404, "unknown")

    def _client(self, timeout: float | None = TIMEOUT_SECONDS) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=timeout, transport=self.transport)

    # -- stills --

    async def still(self, entity_id: str, height: int | None = None) -> tuple[bytes, str]:
        """The camera's picture now (at most STILL_SECONDS old): its bytes and type."""
        await self.camera(entity_id)
        key = (entity_id, height)
        held = self._stills.get(key)
        if held and time.monotonic() - held[0] < STILL_SECONDS:
            return held[1], held[2]
        lock = self._still_locks.setdefault(key, asyncio.Lock())
        async with lock:
            held = self._stills.get(key)
            if held and time.monotonic() - held[0] < STILL_SECONDS:
                return held[1], held[2]
            body, kind = await self._fetch_still(entity_id, height)
            if len(self._stills) >= MAX_STILLS:
                oldest = min(self._stills, key=lambda k: self._stills[k][0])
                self._stills.pop(oldest, None)
            self._stills[key] = (time.monotonic(), body, kind)
            return body, kind

    async def _fetch_still(self, entity_id: str, height: int | None) -> tuple[bytes, str]:
        base, token = self._connection()
        url = rest_url(base, f"/api/camera_proxy/{entity_id}")
        params = {"height": str(height)} if height else None
        self.fetches += 1
        try:
            async with self._client() as client, client.stream(
                    "GET", url, params=params,
                    headers={"Authorization": f"Bearer {token}"}) as response:
                if response.status_code != 200:
                    log.info("ha_camera_still_refused", entity_id=entity_id,
                             status=response.status_code)
                    raise HACameraError("Home Assistant has no picture from this camera now")
                kind = response.headers.get("content-type", "image/jpeg").split(";")[0]
                if not kind.startswith("image/"):
                    raise HACameraError("Home Assistant answered with something not a picture")
                chunks: list[bytes] = []
                size = 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_STILL_BYTES:
                        raise HACameraError("The camera's picture is too large")
                    chunks.append(chunk)
        except httpx.HTTPError as exc:
            # The class name only: httpx's text can carry the address.
            log.info("ha_camera_still_failed", entity_id=entity_id, error=type(exc).__name__)
            raise HACameraError("Home Assistant did not answer") from exc
        # HA writes `image/jpg` for some cameras; browsers take it, tidy anyway.
        return b"".join(chunks), "image/jpeg" if kind == "image/jpg" else kind

    # -- refreshing stills (MJPEG) --

    async def mjpeg(self, entity_id: str, interval: float = MJPEG_INTERVAL
                    ) -> tuple[str, AsyncIterator[bytes]]:
        """Home Assistant's MJPEG for the camera: its content type (the boundary
        is Home Assistant's) and the bytes as they come. Opened before this
        answers, so a refusal is an error and not an empty stream."""
        await self.camera(entity_id)
        base, token = self._connection()
        interval = max(MIN_MJPEG_INTERVAL, float(interval))
        url = rest_url(base, f"/api/camera_proxy_stream/{entity_id}")
        client = self._client(timeout=httpx.Timeout(TIMEOUT_SECONDS, read=60.0))
        request = client.build_request("GET", url, params={"interval": f"{interval:g}"},
                                       headers={"Authorization": f"Bearer {token}"})
        try:
            response = await client.send(request, stream=True)
        except httpx.HTTPError as exc:
            await client.aclose()
            log.info("ha_camera_mjpeg_failed", entity_id=entity_id, error=type(exc).__name__)
            raise HACameraError("Home Assistant did not answer") from exc
        kind = response.headers.get("content-type", "")
        if response.status_code != 200 or not kind.startswith("multipart/"):
            await response.aclose()
            await client.aclose()
            raise HACameraError("Home Assistant has no moving picture from this camera")

        async def body() -> AsyncIterator[bytes]:
            try:
                async for chunk in response.aiter_bytes():
                    yield chunk
            except httpx.HTTPError as exc:
                log.info("ha_camera_mjpeg_ended", entity_id=entity_id, error=type(exc).__name__)
            finally:
                await response.aclose()
                await client.aclose()

        return kind, body()

    # -- live video (HLS from Home Assistant, as MSE to the screen) --

    async def hls_url(self, entity_id: str) -> str:
        """Home Assistant's HLS address for the camera (`/api/hls/<token>/...`).
        HACameraError 409 when Home Assistant cannot stream it."""
        camera = await self.camera(entity_id)
        if not camera.stream:
            raise HACameraError("This camera has no video stream in Home Assistant", 409,
                                "no_stream")
        try:
            result = await self._ctx.ha.send_command("camera/stream", entity_id=entity_id,
                                                     format="hls")
        except Exception as exc:  # noqa: BLE001 - HA's words go to the log
            log.info("ha_camera_stream_refused", entity_id=entity_id, error=str(exc)[:200])
            raise HACameraError("Home Assistant could not start this camera's video", 409,
                                "no_stream") from exc
        url = str((result or {}).get("url") or "")
        if not url.startswith("/api/hls/") or not url.endswith("/master_playlist.m3u8"):
            raise HACameraError("Home Assistant answered with no video address")
        return url

    # -- live video relayed as HLS (a TV's player plays HLS itself) --

    async def _hls_root(self, entity_id: str, *, fresh: bool = False) -> str:
        """Home Assistant's address of the camera's stream, without the file:
        asked once and kept `HLS_ROOT_SECONDS` (a player reloads its playlist
        every second or so; `camera/stream` is a Home Assistant command)."""
        held = self._hls_roots.get(entity_id)
        if held and not fresh and time.monotonic() - held[0] < HLS_ROOT_SECONDS:
            return held[1]
        path = await self.hls_url(entity_id)
        base, _token = self._connection()
        root = rest_url(base, path.rsplit("/", 1)[0])
        self._hls_roots[entity_id] = (time.monotonic(), root)
        return root

    async def _relay_get(self, entity_id: str, file: str, params: dict[str, str] | None,
                         max_bytes: int) -> tuple[bytes, str]:
        """One file of the camera's stream at Home Assistant. A stream Home
        Assistant has ended answers 404: asked for again once, from the start."""
        for fresh in (False, True):
            root = await self._hls_root(entity_id, fresh=fresh)
            timeout = httpx.Timeout(TIMEOUT_SECONDS, read=30.0)
            try:
                async with self._client(timeout=timeout) as client, \
                        client.stream("GET", f"{root}/{file}", params=params) as response:
                    if response.status_code == 404 and not fresh:
                        self._hls_roots.pop(entity_id, None)
                        continue
                    if response.status_code != 200:
                        raise HACameraError("Home Assistant's video did not answer", 502)
                    kind = response.headers.get("content-type", "").split(";")[0]
                    chunks: list[bytes] = []
                    size = 0
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > max_bytes:
                            raise HACameraError("A piece of the video was too large")
                        chunks.append(chunk)
                    return b"".join(chunks), kind
            except httpx.HTTPError as exc:
                raise HACameraError("Home Assistant's video did not answer") from exc
        raise HACameraError("Home Assistant's video did not answer", 404)

    async def relay_playlist(self, entity_id: str, prefix: str,
                             query: dict[str, str] | None = None) -> str:
        """The camera's live media playlist for a player that comes through
        this server (`relay_playlist`, the pure one). HACameraError 409 for a
        camera Home Assistant cannot stream."""
        params = {k: v for k, v in (query or {}).items()
                  if (k in RELAY_QUERY and v.isdigit())
                  or (k == "_HLS_skip" and v in ("YES", "v2"))}
        body, _kind = await self._relay_get(entity_id, "playlist.m3u8", params or None,
                                            MAX_PLAYLIST_BYTES)
        return relay_playlist(body.decode("utf-8", "replace"), prefix)

    async def relay_piece(self, entity_id: str, name: str) -> tuple[bytes, str]:
        """A piece the relayed playlist names (`RELAY_PIECE`): its bytes and type."""
        if not RELAY_PIECE.match(name):
            raise HACameraError("No such piece", 404, "unknown")
        file = name if name == RELAY_INIT else f"segment/{name}"
        body, _kind = await self._relay_get(entity_id, file, None, MAX_PART_BYTES)
        return body, "video/mp4"

    async def relay_mse(self, entity_id: str, send_text: Any, send_bytes: Any) -> None:
        """Play the camera's HLS into `send_text`/`send_bytes` (the screen's
        socket) until it stalls, fails, or the socket's sender raises."""
        path = await self.hls_url(entity_id)
        base, _token = self._connection()
        root = rest_url(base, path.rsplit("/", 1)[0])
        async with self._client(timeout=httpx.Timeout(TIMEOUT_SECONDS, read=30.0)) as client:
            master = await self._get_text(client, f"{root}/master_playlist.m3u8",
                                          FIRST_PART_SECONDS)
            codecs = master_codecs(master)
            if not codecs:
                raise HACameraError("Home Assistant's video names no codec")
            playlist = parse_playlist(await self._get_text(client, f"{root}/playlist.m3u8",
                                                           FIRST_PART_SECONDS))
            at = start_part(playlist)
            deadline = time.monotonic() + FIRST_PART_SECONDS
            while at is None:
                if time.monotonic() > deadline:
                    raise HACameraError("Home Assistant's video did not start")
                await asyncio.sleep(0.5)
                playlist = parse_playlist(await self._get_text(client, f"{root}/playlist.m3u8"))
                at = start_part(playlist)
            init = await self._get_bytes(client, f"{root}/init.mp4")
            await send_text(_mse_hello(codecs))
            await send_bytes(init)
            log.info("ha_camera_live", entity_id=entity_id, codecs=codecs, at=list(at))
            last_new = time.monotonic()
            while True:
                if at in playlist.parts:
                    await send_bytes(await self._get_bytes(
                        client, f"{root}/segment/{at[0]}.{at[1]}.m4s"))
                    at = (at[0], at[1] + 1)
                    last_new = time.monotonic()
                    continue
                moved = next_part(at, playlist)
                if moved != at:
                    at = moved
                    continue
                # Home Assistant holds this answer until the part exists (LL-HLS
                # blocking reload), so this is a wait, not a poll.
                text = await self._get_text(
                    client, f"{root}/playlist.m3u8?_HLS_msn={at[0]}&_HLS_part={at[1]}")
                playlist = parse_playlist(text)
                lowest = min((key for key in playlist.parts), default=None)
                if lowest is not None and at < lowest and next_part(at, playlist) == at:
                    # Fell behind what Home Assistant still holds: back to now.
                    at = start_part(playlist) or lowest
                if at in playlist.parts or next_part(at, playlist) != at:
                    continue
                if time.monotonic() - last_new > STALL_SECONDS:
                    raise HACameraError("Home Assistant's video stopped")
                # An answer that did not wait (an older Home Assistant): not a busy loop.
                await asyncio.sleep(0.2)

    async def _get_text(self, client: httpx.AsyncClient, url: str, wait: float = 0.0) -> str:
        deadline = time.monotonic() + wait
        while True:
            try:
                response = await client.get(url)
            except httpx.HTTPError as exc:
                raise HACameraError("Home Assistant's video did not answer") from exc
            if response.status_code == 200:
                return response.text
            # A stream just asked for answers 404 until its first segment is in.
            if response.status_code == 404 and time.monotonic() < deadline:
                await asyncio.sleep(0.5)
                continue
            raise HACameraError("Home Assistant's video did not answer")

    async def _get_bytes(self, client: httpx.AsyncClient, url: str) -> bytes:
        try:
            async with client.stream("GET", url) as response:
                if response.status_code != 200:
                    raise HACameraError("Home Assistant's video did not answer")
                chunks: list[bytes] = []
                size = 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_PART_BYTES:
                        raise HACameraError("A piece of the video was too large")
                    chunks.append(chunk)
                return b"".join(chunks)
        except httpx.HTTPError as exc:
            raise HACameraError("Home Assistant's video did not answer") from exc


def _mse_hello(codecs: str) -> str:
    import json

    return json.dumps({"type": "mse", "value": codecs})


def cameras_of(ctx: Any) -> HACameras:
    service = getattr(ctx, "_ha_cameras", None)
    if service is None:
        service = HACameras(ctx)
        with contextlib.suppress(AttributeError):
            ctx._ha_cameras = service  # noqa: SLF001
    return service


def house_cameras_from(frigate_on: bool, frigate: list[str], states: Any,
                       names: dict[str, str] | None = None) -> tuple[list[str], dict[str, str]]:
    """The cameras the boards offer, by the names the screens use, and the
    household's words for them. Pure.

    With a Frigate connection, Frigate's cameras as they always were (its Home
    Assistant integration makes a `camera.*` of each, and a house that has
    Frigate sees its cameras through it). Without one, Home Assistant's
    cameras, by their entity ids and named as Home Assistant names them."""
    names = dict(names or {})
    if frigate_on:
        return list(frigate), names
    found = cameras_from_states(states)
    for camera in found:
        names.setdefault(camera.entity_id, camera.name)
    return [camera.entity_id for camera in found], names


async def house_cameras(ctx: Any, states: Any) -> tuple[list[str], dict[str, str]]:
    """`house_cameras_from` for this server: Frigate's list read (an error is
    no cameras, as it always was), `states` being Home Assistant's `get_states`."""
    frigate_config = getattr(ctx, "frigate_config", None)
    frigate_on = bool(frigate_config is not None and frigate_config.is_configured)
    frigate: list[str] = []
    if frigate_on:
        try:
            frigate = [c.name for c in await ctx.frigate.cameras() if c.enabled]
        except Exception:  # noqa: BLE001 - no Frigate is no cameras, not an error
            frigate = []
    names = frigate_config.camera_names() if frigate_config is not None else {}
    return house_cameras_from(frigate_on, frigate, states, names)
