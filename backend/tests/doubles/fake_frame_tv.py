"""A pretend Samsung Frame TV (#398), on loopback, over real sockets and TLS.

Nobody here has the real thing, and Samsung documents none of this, so it is
built from docs/ART-TVS.md: the message shapes open-source libraries document
and have recorded from real 2021 and 2022 Frames. What it holds to:

- the description on plain HTTP; the channels over TLS with the TV's own
  certificate; the token in the address, or the Allow prompt on the remote
  channel; another app's comings and goings announced before `ready`;
- 2021: answers carry `id`, an unknown request is error -9, `image_added`
  names the request. 2022: answers carry `request_id`, an unknown request gets
  no answer, `image_added` names none, and the picture's socket is TLS;
- a picture arrives on a second socket (four length bytes, a JSON header with
  the key, the bytes), at a port and an *address* the TV names. The address
  named here leads nowhere, as a client must use the TV's own.

Everything sent to it is in `asked`; a key press would be in `keys`.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime
import json
import logging
import ssl
import tempfile
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

TOKEN = "73125570"

# The TV's side of the log is not the app's: a test that looks for the token in
# the log must find only what the app wrote.
_silent = logging.getLogger("tests.fake_frame_tv")
_silent.addHandler(logging.NullHandler())
_silent.propagate = False
_silent.setLevel(logging.CRITICAL + 1)


def _certificate() -> ssl.SSLContext:
    """A certificate of the TV's own, signed by itself for a name that is not
    its address, as the real one's is."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "SmartViewSDK")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(1)
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA256()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "tv.pem"
        path.write_bytes(
            key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption())
            + cert.public_bytes(serialization.Encoding.PEM))
        context.load_cert_chain(path)
    return context


@dataclass
class FakeFrameTv:
    year: int = 2022
    device_id: str = "uuid:frame-in-the-hall"
    power: str = "on"
    art_on: bool = True
    #: What somebody does with the Allow prompt: "allow", "deny", "nothing".
    answer: str = "allow"
    knows: set[str] = field(default_factory=lambda: {TOKEN})
    slideshow: str = "off"
    rotation: int = 1
    #: id -> {"category_id", "image_date"}: the household's picture and Samsung's art.
    pictures: dict[str, dict[str, str]] = field(default_factory=lambda: {
        "MY_F0001": {"category_id": "MY-C0002", "image_date": "2026:05:01 10:00:00"},
        "SAM-F0206": {"category_id": "MY-C0004", "image_date": ""},
    })
    showing: str = "SAM-F0206"
    files: dict[str, bytes] = field(default_factory=dict)

    # What can go wrong.
    leaves_art_on_select: bool = False
    ignores_select: bool = False
    ignores_delete: bool = False
    keeps_no_dates: bool = False
    #: The picture arrives and the TV never says so (it is listed all the same).
    silent_arrival: bool = False
    #: The picture is not listed until `arrive_late()`.
    late_arrival: bool = False
    send_error: str = ""
    #: Somebody picks up the remote as the picture finishes sending.
    watched_after_upload: bool = False

    asked: list[str] = field(default_factory=list)
    keys: list[Any] = field(default_factory=list)
    prompts: int = 0
    channels: list[str] = field(default_factory=list)
    sent_dates: list[str] = field(default_factory=list)
    _late: list[tuple[str, dict[str, str], bytes]] = field(default_factory=list)

    rest_port: int = 0
    channel_port: int = 0
    _servers: list[Any] = field(default_factory=list)
    _tls: ssl.SSLContext | None = None
    _next: int = 2

    @property
    def old(self) -> bool:
        return self.year <= 2021

    def client(self, _host: str, token: str):
        """The app's client, sent to this TV whatever address it was given."""
        from homeframe.art_tv.client import FrameTv

        return FrameTv("127.0.0.1", token, rest_port=self.rest_port,
                       channel_port=self.channel_port)

    def arrive_late(self) -> None:
        for cid, row, data in self._late:
            self.pictures[cid], self.files[cid] = row, data
        self._late.clear()

    # --- servers -------------------------------------------------------------

    async def start(self) -> None:
        self._tls = _certificate()
        rest = await asyncio.start_server(self._rest, "127.0.0.1", 0)
        channels = await serve(self._channel, "127.0.0.1", 0, ssl=self._tls, logger=_silent)
        self.rest_port = rest.sockets[0].getsockname()[1]
        self.channel_port = next(iter(channels.sockets)).getsockname()[1]
        self._servers = [rest, channels]

    async def stop(self) -> None:
        for server in self._servers:
            server.close()

    async def _rest(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        line = await reader.readline()
        while (await reader.readline()).strip():
            pass
        about = {
            "device": {
                "FrameTVSupport": "true", "OS": "Tizen", "PowerState": self.power,
                "TokenAuthSupport": "true", "duid": self.device_id, "id": self.device_id,
                "model": f"{self.year % 100}_PONTUSM_FTV", "modelName": "QN43LS03BAFXZC",
                "name": "Hall &quot;Frame&quot;", "resolution": "3840x2160",
                "type": "Samsung SmartTV",
            },
            "id": self.device_id, "name": "Hall Frame", "version": "2.0.25",
        }
        found = line.split()[1:2] == [b"/api/v2/"]
        body = json.dumps(about).encode() if found else b"{}"
        writer.write(b"HTTP/1.1 %s\r\ncontent-type: application/json\r\ncontent-length: %d\r\n"
                     b"connection: close\r\n\r\n" % (b"200 OK" if found else b"404 No", len(body)))
        writer.write(body)
        await writer.drain()
        writer.close()

    async def _channel(self, socket: Any) -> None:
        url = urlsplit(socket.request.path)
        channel = url.path.rsplit("/", 1)[-1]
        token = parse_qs(url.query).get("token", [""])[0]
        self.channels.append(channel)

        async def say(event: str, data: Any = None) -> None:
            await socket.send(json.dumps({"event": event, "data": data or {}}))

        given: dict[str, Any] = {}
        if token not in self.knows:
            if token or channel != "samsung.remote.control":
                await say("ms.channel.timeOut" if token else "ms.channel.unauthorized")
                return
            self.prompts += 1
            if self.answer == "nothing":
                with contextlib.suppress(ConnectionClosed):
                    await socket.recv()
                return
            if self.answer == "deny":
                await say("ms.channel.unauthorized")
                return
            # A number, as some models send it.
            given = {"token": int(TOKEN)}
            self.knows.add(TOKEN)
        await say("ms.channel.connect", {**given, "id": "b2f1", "clients": []})
        if channel == "com.samsung.art-app":
            await say("ms.channel.clientConnect", {"id": "another-app"})
            await say("ms.channel.ready")
        with contextlib.suppress(ConnectionClosed):
            async for raw in socket:
                message = json.loads(raw)
                if message.get("method") == "ms.remote.control":
                    self.keys.append(message)
                elif channel == "com.samsung.art-app":
                    await self._art(socket, json.loads(message["params"]["data"]))

    # --- the art service --------------------------------------------------------

    async def _say(self, socket: Any, **data: Any) -> None:
        await socket.send(json.dumps({"event": "d2d_service_message", "data": json.dumps(data)}))

    async def _art(self, socket: Any, ask: dict[str, Any]) -> None:
        name = ask["request"]
        self.asked.append(name)
        named = {"id": ask["id"]} if self.old else {"request_id": ask["request_id"]}

        async def reply(event: str, **data: Any) -> None:
            await self._say(socket, **named, event=event if self.old else name, **data)

        async def refuse(code: str) -> None:
            await self._say(socket, **named, event="error", error_code=code,
                            request_data=json.dumps(ask))

        if name == "get_artmode_status":
            await reply("artmode_status", value="on" if self.art_on else "off")
        elif name == "get_api_version" and self.old:
            await reply("api_version", version="2.03")
        elif name == "api_version" and not self.old:
            await reply("api_version", version="4.3.4.0")
        elif name == ("get_auto_rotation_status" if self.old else "get_slideshow_status"):
            await reply("auto_rotation_status", value=self.slideshow, type="slideshow")
        elif name == "get_current_rotation":
            await reply("current_rotation_status", current_rotation_status=self.rotation)
        elif name == "get_content_list":
            rows = [{"content_id": cid, "width": 3840, "height": 2160, "content_type": "mobile",
                     **row} for cid, row in self.pictures.items()]
            await reply("content_list", content_list=json.dumps(rows) if rows else "")
        elif name == "get_current_artwork":
            await reply("current_artwork", content_id=self.showing, category_id="MY-C0002")
        elif name == "send_image":
            if self.send_error:
                await refuse(self.send_error)
            else:
                await self._receive(socket, ask, named)
        elif name == "select_image":
            if self.leaves_art_on_select:
                self.art_on = False
                await self._say(socket, event="art_mode_changed", status="off")
            elif not self.ignores_select:
                self.showing = ask["content_id"]
                await reply("image_selected", content_id=self.showing, is_shown="No")
        elif name == "delete_image_list":
            if not self.ignores_delete:
                for one in ask["content_id_list"]:
                    self.pictures.pop(one["content_id"], None)
                    self.files.pop(one["content_id"], None)
                await reply("image_list_deleted")
        elif self.old:
            await refuse("-9")

    async def _receive(self, socket: Any, ask: dict[str, Any], named: dict[str, str]) -> None:
        done: asyncio.Future[tuple[dict[str, Any], bytes]] = (
            asyncio.get_running_loop().create_future())

        async def picture(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            with contextlib.suppress(asyncio.IncompleteReadError):
                size = int.from_bytes(await reader.readexactly(4), "big")
                header = json.loads(await reader.readexactly(size))
                data = await reader.readexactly(header["fileLength"])
                if not done.done():
                    done.set_result((header, data))
            writer.close()

        secured = not self.old
        door = await asyncio.start_server(picture, "127.0.0.1", 0,
                                          ssl=self._tls if secured else None)
        port = door.sockets[0].getsockname()[1]
        where = {"ip": "192.0.2.77", "port": str(port), "key": "k3y", "secured": secured}
        await self._say(socket, **named, event="ready_to_use", conn_info=json.dumps(where))
        try:
            header, data = await asyncio.wait_for(done, 10)
        finally:
            door.close()
        assert header["secKey"] == "k3y" and len(data) == ask["file_size"]
        cid = f"MY_F{self._next:04d}"
        self._next += 1
        # What a picture is known by: never the date of another one on the TV.
        assert ask["image_date"] not in {row["image_date"] for row in self.pictures.values()}
        self.sent_dates.append(ask["image_date"])
        row = {"category_id": "MY-C0002",
               "image_date": "" if self.keeps_no_dates else ask["image_date"]}
        if self.late_arrival:
            self._late.append((cid, row, data))
        else:
            self.pictures[cid], self.files[cid] = row, data
        if self.watched_after_upload:
            self.art_on = False
            await self._say(socket, event="art_mode_changed", status="off")
        if not (self.silent_arrival or self.late_arrival):
            await self._say(socket, **(named if self.old else {}), event="image_added",
                            content_id=cid, category_id="MY-C0002")


@contextlib.contextmanager
def threaded_frame_tv(**kwargs: Any) -> Iterator[FakeFrameTv]:
    """The TV on a loop of its own, beside a blocking TestClient."""
    tv = FakeFrameTv(**kwargs)
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True, name="fake-frame-tv")
    thread.start()
    asyncio.run_coroutine_threadsafe(tv.start(), loop).result(10)
    try:
        yield tv
    finally:
        asyncio.run_coroutine_threadsafe(tv.stop(), loop).result(10)
        loop.call_soon_threadsafe(loop.stop)
        thread.join(10)
