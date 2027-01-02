"""Talking to a Samsung Frame TV on the home network (#398, docs/ART-TVS.md).

Samsung publishes no document for Art Mode's own messages. What is here was
written from what two maintained open-source libraries document and have
recorded from real 2021 and 2022 Frames (docs/ART-TVS.md names them, with the
model years each thing was seen on); none of their code is used.

- **The TV's description.** `GET http://<tv>:8001/api/v2/`: the model, whether
  it is a Frame, its panel size and `PowerState`. Reading it changes nothing.
- **A channel.** `wss://<tv>:8002/api/v2/channels/<name>?name=<base64>&token=`.
  The TV answers `ms.channel.connect` (with a token when it gave one), or
  `ms.channel.unauthorized` / `ms.channel.timeOut` when it does not know us.
- **Pairing.** The `samsung.remote.control` channel opened without a token:
  the one on which every model shows its Allow prompt. Nothing is ever sent
  on it, so no key press can come from here.
- **Art Mode.** The `com.samsung.art-app` channel, ready at `ms.channel.ready`.
  A request is an `ms.channel.emit` whose `data` is JSON in a string; the
  answer is a `d2d_service_message` naming the request by `request_id` (2022
  and later) or `id` (2021).
- **A picture's bytes** go over a second socket, whose port and key come with
  the answer to `send_image`.

**Where it connects.** Only ever the address it was made with: the TV's answer
names an address for the picture's socket, and that is ignored; redirects are
refused and proxy settings in the environment are not used.

**The token** is part of the channel's address, so nothing here logs an
address, and websockets' own logger (which writes the request line at debug)
is replaced by one that stays silent.

**The certificate** is the TV's own, signed by nobody a client can check, so
it is not checked, as in every client of these TVs.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import html
import json
import logging
import secrets
import ssl
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx
from websockets.exceptions import WebSocketException

from homeframe.core.redirects import same_host_connect

REST_PORT = 8001
CHANNEL_PORT = 8002
NAME = "Homeframe"
ART_CHANNEL = "com.samsung.art-app"
PAIR_CHANNEL = "samsung.remote.control"

REST_TIMEOUT = 5.0
OPEN_TIMEOUT = 10.0
#: How long the TV's Allow prompt is waited for.
PAIR_TIMEOUT = 45.0
REPLY_TIMEOUT = 6.0
#: From the picture's last byte to the TV saying it has it.
ADDED_TIMEOUT = 30.0
SEND_TIMEOUT = 60.0
#: A 2022 Frame drops a TLS picture socket opened the moment it answers.
TLS_SOCKET_DELAY = 1.0
#: A content list of some hundreds of pictures is a few hundred KB.
MAX_MESSAGE = 8 * 1024 * 1024

# Never "websockets.client": its debug lines hold the address, token included.
_quiet = logging.getLogger("homeframe.art_tv.silent")
_quiet.addHandler(logging.NullHandler())
_quiet.propagate = False
_quiet.setLevel(logging.CRITICAL + 1)


class FrameTvError(Exception):
    """Why the TV did not do it; `code` is one of `CODES`."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


#: unreachable  nothing answers at the address
#: not_paired   the TV does not know Homeframe (any more), or said no
#: no_answer    it is there, and its art service did not answer
#: storage_full its memory for the household's own pictures is full
#: busy         its art service asked to be left a moment
#: terms        its own Art Mode terms have not been accepted on the TV
#: failed       it refused, and did not say anything more useful
CODES = frozenset({
    "unreachable", "not_paired", "no_answer", "storage_full", "busy", "terms", "failed",
})
#: The art service's own error numbers that mean something to a household.
_ERRORS = {"-2": "terms", "-10": "busy", "-11": "storage_full", "-12": "busy",
           "-14": "storage_full"}


class _connect(same_host_connect):  # noqa: N801 - used as websockets' `connect`
    """No redirect at all, not even on the same host: the address holds the token."""

    def process_redirect(self, exc: Exception) -> Exception | str:
        return exc


@dataclass(frozen=True)
class About:
    """The TV's description of itself."""

    id: str
    name: str
    model: str
    #: 2022 for a "22_PONTUSM_FTV"; 0 when it does not say.
    year: int
    #: It says it is a Frame. Some later TVs with Art Mode say they are not.
    frame: bool
    #: "on" or "standby"; older TVs do not say, and only answer while on.
    power: str
    width: int
    height: int


def _about(data: Any) -> About:
    device = data.get("device") if isinstance(data, dict) else None
    if not isinstance(device, dict):
        raise FrameTvError("unreachable")
    year = str(device.get("model") or "").split("_", 1)[0]
    width, _, height = str(device.get("resolution") or "").partition("x")
    try:
        size = (int(width), int(height))
    except ValueError:
        size = (3840, 2160)
    if not (1280 <= size[0] <= 7680 and 720 <= size[1] <= 4320):
        size = (3840, 2160)
    return About(
        id=str(device.get("duid") or device.get("id") or data.get("id") or "")[:128],
        name=html.unescape(str(device.get("name") or data.get("name") or ""))[:64],
        model=str(device.get("modelName") or "")[:64],
        year=2000 + int(year) if year.isdigit() and len(year) == 2 else 0,
        frame=str(device.get("FrameTVSupport") or "").lower() == "true",
        power=str(device.get("PowerState") or "on").lower(),
        width=size[0], height=size[1],
    )


def _inner(value: Any, default: Any) -> Any:
    """JSON the TV put inside a string; "" when there is none (the 2022 art
    service since late 2026), and now and then with its quotes as HTML entities."""
    if value is None or value == "":
        return default
    if not isinstance(value, str):
        return value
    for text in (value, html.unescape(value)):
        try:
            return json.loads(text)
        except ValueError:
            continue
    return default


def _yes(value: Any) -> bool:
    return value is True or str(value).lower() in ("true", "on", "1")


def _tls() -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


class FrameTv:
    """One TV at one address. `tls` and the ports are a test's to change."""

    def __init__(self, host: str, token: str = "", *, rest_port: int = REST_PORT,
                 channel_port: int = CHANNEL_PORT, tls: bool = True) -> None:
        self.host = host
        self.token = token
        self._rest_port = rest_port
        self._channel_port = channel_port
        self._tls = tls

    async def about(self) -> About:
        try:
            async with httpx.AsyncClient(timeout=REST_TIMEOUT, follow_redirects=False,
                                         trust_env=False) as client:
                answer = await client.get(f"http://{self.host}:{self._rest_port}/api/v2/")
            if answer.status_code != 200:
                raise FrameTvError("unreachable")
            return _about(answer.json())
        except (httpx.HTTPError, ValueError) as exc:
            raise FrameTvError("unreachable") from exc

    def _address(self, channel: str, token: str) -> str:
        name = quote(base64.b64encode(NAME.encode()).decode(), safe="")
        scheme = "wss" if self._tls else "ws"
        address = (f"{scheme}://{self.host}:{self._channel_port}/api/v2/channels/"
                   f"{channel}?name={name}")
        return f"{address}&token={quote(token, safe='')}" if token else address

    @contextlib.asynccontextmanager
    async def _channel(self, channel: str, token: str, timeout: float,
                       late: str) -> AsyncIterator[Any]:
        """An open channel the TV has let us into (`ms.channel.connect`);
        `late` is the error when it says neither yes nor no in `timeout`."""
        extra = {"ssl": _tls()} if self._tls else {}
        try:
            socket = await _connect(
                self._address(channel, token), open_timeout=OPEN_TIMEOUT, close_timeout=2,
                max_size=MAX_MESSAGE, proxy=None, logger=_quiet, **extra)
        except (OSError, TimeoutError, WebSocketException) as exc:
            raise FrameTvError("unreachable") from exc
        try:
            deadline = time.monotonic() + timeout
            while True:
                said = await _next(socket, deadline, late)
                event = said.get("event")
                if event == "ms.channel.connect":
                    break
                if event in ("ms.channel.unauthorized", "ms.channel.timeOut"):
                    raise FrameTvError("not_paired")
            given = (said.get("data") or {}).get("token") if isinstance(
                said.get("data"), dict) else None
            if given:
                # A number on some models. The TV may also hand out a new one.
                self.token = str(given)
            yield socket
        finally:
            with contextlib.suppress(Exception):
                await socket.close()

    async def pair(self, timeout: float = PAIR_TIMEOUT) -> str:
        """Ask the TV to let Homeframe in: it shows its Allow prompt, and this
        waits for somebody to press it. The token it gives; "" from a TV that
        lets everybody in without one."""
        self.token = ""
        async with self._channel(PAIR_CHANNEL, "", timeout, "not_paired"):
            return self.token

    @contextlib.asynccontextmanager
    async def art(self) -> AsyncIterator[ArtChannel]:
        """The art channel, ready for requests."""
        # Slow is not the same as "no": only a TV that says so has forgotten us.
        async with self._channel(ART_CHANNEL, self.token, OPEN_TIMEOUT, "no_answer") as socket:
            deadline = time.monotonic() + OPEN_TIMEOUT
            # Another app joining or leaving may be announced first.
            while (await _next(socket, deadline, "no_answer")).get("event") != "ms.channel.ready":
                pass
            yield ArtChannel(self, socket)

    async def send_bytes(self, where: dict[str, Any], header: dict[str, Any],
                         data: bytes) -> None:
        """A picture over the socket the TV opened for it (`conn_info`): the
        header's length in four bytes, the header, the picture. To this TV's
        own address, whatever address the answer names."""
        try:
            port = int(where["port"])
        except (KeyError, TypeError, ValueError) as exc:
            raise FrameTvError("failed") from exc
        if not 1024 <= port <= 65535:
            raise FrameTvError("failed")
        secured = _yes(where.get("secured"))
        head = json.dumps(header).encode("ascii")

        async def send() -> None:
            if secured:
                await asyncio.sleep(TLS_SOCKET_DELAY)
            _reader, writer = await asyncio.open_connection(
                self.host, port, ssl=_tls() if secured else None)
            try:
                writer.write(len(head).to_bytes(4, "big") + head)
                for at in range(0, len(data), 65536):
                    writer.write(data[at:at + 65536])
                    await writer.drain()
            finally:
                writer.close()
                with contextlib.suppress(OSError, TimeoutError):
                    await asyncio.wait_for(writer.wait_closed(), 5)

        try:
            await asyncio.wait_for(send(), SEND_TIMEOUT)
        except (OSError, TimeoutError) as exc:
            raise FrameTvError("no_answer") from exc


async def _next(socket: Any, deadline: float, late: str) -> dict[str, Any]:
    """The next message as a dict ({} for one that is not JSON); `late` is the
    error when none comes before `deadline`."""
    left = deadline - time.monotonic()
    if left <= 0:
        raise FrameTvError(late)
    try:
        raw = await asyncio.wait_for(socket.recv(), left)
    except TimeoutError as exc:
        raise FrameTvError(late) from exc
    except (OSError, WebSocketException) as exc:
        raise FrameTvError("no_answer") from exc
    try:
        said = json.loads(raw)
    except ValueError:  # UnicodeDecodeError is one
        return {}
    return said if isinstance(said, dict) else {}


class ArtChannel:
    """Requests to the TV's art service, one at a time."""

    def __init__(self, tv: FrameTv, socket: Any) -> None:
        self._tv = tv
        self._socket = socket
        self._major: int | None = None

    async def _listen(self, deadline: float) -> dict[str, Any]:
        """The art service's next message, unwrapped."""
        while True:
            said = await _next(self._socket, deadline, "no_answer")
            if said.get("event") != "d2d_service_message":
                continue
            data = _inner(said.get("data"), {})
            if isinstance(data, dict):
                return data

    async def _ask(self, request: str, *, timeout: float = REPLY_TIMEOUT,
                   ask_id: str | None = None, **fields: Any) -> dict[str, Any]:
        ask_id = ask_id or str(uuid.uuid4())
        # `id` is what 2021 reads, `request_id` what 2022 and later do.
        body = {"request": request, **fields, "id": ask_id, "request_id": ask_id}
        message = {"method": "ms.channel.emit", "params": {
            "event": "art_app_request", "to": "host", "data": json.dumps(body)}}
        try:
            await self._socket.send(json.dumps(message))
        except (OSError, WebSocketException) as exc:
            raise FrameTvError("no_answer") from exc
        deadline = time.monotonic() + timeout
        while True:
            data = await self._listen(deadline)
            if data.get("request_id", data.get("id")) != ask_id:
                continue
            if data.get("event") == "error":
                raise FrameTvError(_ERRORS.get(str(data.get("error_code")), "failed"))
            return data

    # --- what it says -----------------------------------------------------------

    async def showing_art(self) -> bool:
        """Whether the TV says it is in Art Mode."""
        said = await self._ask("get_artmode_status")
        return str(said.get("value") or said.get("status") or "").lower() == "on"

    async def version(self) -> int:
        """The art service's major version: 0 or 1 on 2017 and 2018 Frames, 2
        on 2021, 4 and 6 on 2022 and later."""
        if self._major is None:
            said: dict[str, Any] = {}
            # The newer name first: 2021 answers it with an error at once, while
            # 2022 and later never answer the older one.
            for name in ("api_version", "get_api_version"):
                try:
                    said = await self._ask(name)
                    break
                except FrameTvError as exc:
                    if name == "get_api_version" or exc.code not in ("failed", "no_answer"):
                        raise
            try:
                self._major = int(str(said.get("version")).split(".", 1)[0])
            except ValueError as exc:
                raise FrameTvError("failed") from exc
        return self._major

    async def own_slideshow(self) -> bool:
        """Whether the TV is changing pictures by itself (its slideshow)."""
        name = "get_slideshow_status" if await self.version() >= 4 else "get_auto_rotation_status"
        said = await self._ask(name)
        return str(said.get("value") or "off").lower() not in ("off", "0")

    async def upright(self) -> bool:
        """Whether the TV is turned to portrait (1 is landscape; 0, not known)."""
        said = await self._ask("get_current_rotation")
        return str(said.get("current_rotation_status") or "0") not in ("0", "1")

    async def current(self) -> str:
        """The id of the picture Art Mode shows."""
        return str((await self._ask("get_current_artwork")).get("content_id") or "")

    async def contents(self) -> dict[str, str]:
        """Every picture on the TV: its id -> the date it was sent with ("" for
        Samsung's own art). One picture can be listed in several groups."""
        said = await self._ask("get_content_list", category=None)
        if "content_list" not in said:
            raise FrameTvError("failed")
        rows = _inner(said["content_list"], None)
        if rows is None and said["content_list"]:
            raise FrameTvError("failed")
        out: dict[str, str] = {}
        for row in rows or []:
            if isinstance(row, dict) and row.get("content_id"):
                key = str(row["content_id"])
                out[key] = str(row.get("image_date") or "") or out.get(key, "")
        return out

    # --- what it is asked to do ---------------------------------------------------

    async def upload(self, jpeg: bytes, date: str) -> str:
        """Put a picture among the TV's own "My Photos"; the id it gets.

        `no_answer` can come after the TV has the picture: it may still add it,
        and `date` is how the caller finds it in `contents` later."""
        ask_id = str(uuid.uuid4())
        ready = await self._ask(
            "send_image", ask_id=ask_id, file_type="jpg", file_size=len(jpeg),
            image_date=date, matte_id="none", portrait_matte_id="none",
            conn_info={"d2d_mode": "socket", "connection_id": secrets.randbelow(2**32),
                       "id": ask_id})
        where = _inner(ready.get("conn_info"), {})
        if not isinstance(where, dict) or not where.get("key"):
            raise FrameTvError("failed")
        await self._tv.send_bytes(where, {
            "num": 0, "total": 1, "fileLength": len(jpeg), "fileName": "homeframe",
            "fileType": "jpg", "secKey": where["key"], "version": "0.0.1"}, jpeg)
        deadline = time.monotonic() + ADDED_TIMEOUT
        while True:
            data = await self._listen(deadline)
            # 2021 names our request in `image_added`; 2022 and later name none.
            named = data.get("request_id", data.get("id"))
            if named not in (None, ask_id):
                continue
            if data.get("event") == "error":
                raise FrameTvError(_ERRORS.get(str(data.get("error_code")), "failed"))
            if data.get("event") == "image_added" and data.get("content_id"):
                return str(data["content_id"])

    async def select(self, content_id: str) -> None:
        """Make this the Art Mode picture. `show` is always false: it changes
        the picture of a TV in Art Mode and does not bring Art Mode up on one
        that is not. Some TVs do not answer, so the caller looks (`current`)."""
        with contextlib.suppress(FrameTvError):
            await self._ask("select_image", category_id=None, content_id=content_id, show=False)

    async def delete(self, content_ids: list[str]) -> None:
        """Ask for these to be deleted. Some TVs do not answer: look again."""
        if not content_ids:
            return
        with contextlib.suppress(FrameTvError):
            await self._ask("delete_image_list",
                            content_id_list=[{"content_id": one} for one in content_ids])
