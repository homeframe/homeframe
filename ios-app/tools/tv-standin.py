"""A stand-in for a Homeframe server's TV side, for the Apple TV app's UI tests
in a simulator: TV time (#364, HomeframeTVUITests/TVKidTimeUITests.swift) and
what caught up with Android TV (#376, TVCatchUpUITests.swift).
Python's standard library only, so it runs on a Mac as it is.

It pairs any TV at once (no admin), then serves the TV socket (/api/tv/ws)
with a config that carries a `kid_time` block, and answers the kid-time ops as
backend tv/kid_time.py does. Kids: Robin (no PIN, console time), Sam (PIN
4321), Kai (no limit). The grown-up PIN is 1234.

    python3 tools/tv-standin.py 18531 who     # nobody picked yet
    python3 tools/tv-standin.py 18531 up      # Robin picked, no time left
    (also: chores, bedtime; warn: Robin picked, 5 1/2 min left)
    HF_STANDIN_LANG=ar python3 tools/tv-standin.py 18531 who   # the house in Arabic

Android TV's emulator check (scripts/tv-kid-time-emulator.sh) uses it too: it
also counts the TV's `used` reports, as the server does.
    python3 tools/tv-standin.py 18531 catchup # no TV time; guest Wi-Fi, the air
                                              # line, named pages, Jellyfin, Twitch

Then pair the simulator with it once:
    xcrun simctl launch booted app.homeframe.ios -hf.debug.server http://127.0.0.1:18531
and run the UI tests with TEST_RUNNER_HF_KID=who (or up, or catchup). Loopback only.
"""

from __future__ import annotations

import base64
import hashlib
import json
import struct
import sys
import threading
import os
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 18531
SCENARIO = sys.argv[2] if len(sys.argv) > 2 else "who"
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
GROWN_UP_PIN = "1234"
LOCK = threading.Lock()


def now_ms() -> int:
    return int(time.time() * 1000)


def kid(kid_id: str, name: str, colour: str, **extra) -> dict:
    day = {"id": kid_id, "name": name, "colour": colour, "photo": "", "pin": False,
           "limited": True, "open": True, "gate_open": True, "chores_left": 0, "allowed": 60,
           "used_s": 0, "left_s": 0, "ends_ms": 0, "bedtime_up": False, "blocked": [], "free": []}
    day.update(extra)
    return day


STATE = {
    "viewer": "" if SCENARIO == "who" else "robin",
    "people": [
        kid("robin", "Robin", "#3b82f6", gate_open=SCENARIO != "chores", chores_left=2,
            left_s=0 if SCENARIO == "up" else 330 if SCENARIO == "warn" else 2100, console={"open": True},
            ends_ms=now_ms() + 60_000 if SCENARIO == "bedtime" else 0),
        kid("sam", "Sam", "#e5484d", pin=True, allowed=45, left_s=1500),
        kid("kai", "Kai", "#30a46c", limited=False),
    ],
}
KID_PINS = {"sam": "4321"}
LANGUAGE = os.environ.get("HF_STANDIN_LANG", "")


def block() -> dict:
    with LOCK:
        return {"on": True, "viewer": STATE["viewer"], "people": json.loads(json.dumps(STATE["people"])),
                "warn_minutes": 5, "pin": True, "day": time.strftime("%Y-%m-%d"), "at_ms": now_ms()}


CATCHUP = SCENARIO == "catchup"
# What the server's catch-up features send (#376), shaped as backend tv/tv_api.py does.
CATCHUP_CONFIG = {
    "info_panel": ["air"],
    # The room's own row too, so the home screen is seen with every row it can have.
    "room_lights": ["light.lamp", "light.desk"],
    "quick_controls": ["scene.movie"],
    "library_rows": True,
    "twitch_live": True,
    "pages": [
        {"name": "Lights", "tiles": [{"entity": "light.lamp", "label": "Lamp"},
                                     {"entity": "light.desk", "label": ""}]},
        {"name": "Movie", "tiles": [{"entity": "scene.movie", "label": "Movie time"}]},
        {"name": "Away", "tiles": []},
    ],
    "entities": {"names": {"light.desk": "Desk"}},
}
STATES = {
    "light.lamp": {"s": "on", "a": {"friendly_name": "Lamp", "brightness": 200}},
    "light.desk": {"s": "off", "a": {"friendly_name": "Desk lamp"}},
    "scene.movie": {"s": "2026-12-29T18:00:00", "a": {"friendly_name": "Movie"}},
}
WIFI = {"ssid": "Den Guests", "security": "WPA", "qr": "WIFI:T:WPA;S:Den Guests;P:sunny-otter-42;;",
        "password": "sunny-otter-42", "hidden": False}


def card(key: str, title: str, **extra) -> dict:
    return {"rating_key": key, "server": "jellyfin", "type": "movie", "title": title,
            "poster": f"/media/jellyfin/image/{key}/poster", **extra}


LIBRARY = {"servers": [{"kind": "jellyfin", "name": "Basement", "app": "org.jellyfin.androidtv", "rows": {
    "new": [card("m1", "The Long Summer", year=2025), card("m2", "Night Train", year=2024)],
    "continue": [card("e1", "Harbor Lights", type="episode", episode="S2E5", episode_title="The Fog",
                      progress=0.4)],
    "next_up": [], "favorites": [card("m3", "Paper Moon", year=1973)]}}]}
TWITCH = {"live": [
    {"id": "11", "name": "FarmDays", "login": "farmdays", "game": "Cozy Farm", "title": "Spring planting",
     "viewers": 85, "thumbnail": "/media/twitch/image/11/thumb?v=1", "avatar": ""},
    {"id": "12", "name": "Speedy", "login": "speedy_runs", "game": "Kart Racer", "title": "Any% runs",
     "viewers": 1, "thumbnail": "", "avatar": ""},
]}


def png(rgb: tuple[int, int, int], width: int = 40, height: int = 60) -> bytes:
    """A plain picture, for the posters and thumbnails."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + bytes(rgb) * width for _ in range(height))
    head = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def config() -> dict:
    if CATCHUP:
        return {"type": "config", "tv": {"id": "standin-tv", "room": "den", "name": "Den TV"},
                "config": CATCHUP_CONFIG, "access": {}, "wifi": True,
                "air": {"text": "Pollen high: trees", "kind": "pollen"},
                "media_servers": [{"kind": "jellyfin", "name": "Basement", "app": "org.jellyfin.androidtv"}],
                "twitch": True}
    return {"type": "config", "tv": {"id": "standin-tv", "room": "den", "name": "Den TV"},
            "config": {}, "access": {}, "kid_time": block(),
            **({"language": {"locale": LANGUAGE}} if LANGUAGE else {})}


def find(person: str) -> dict | None:
    return next((p for p in STATE["people"] if p["id"] == person), None)


def answer(msg: dict) -> str:
    """The op's refusal code, "" when it worked."""
    op, pin, person = msg.get("op"), str(msg.get("pin") or ""), str(msg.get("person") or "")
    with LOCK:
        if op == "ask":
            STATE["viewer"] = ""
            return ""
        if op == "viewer" and person == "adult":
            if pin != GROWN_UP_PIN:
                return "pin_wrong"
            STATE["viewer"] = "adult"
            return ""
        day = find(person)
        if day is None:
            return "not_a_kid"
        if op == "used":
            seconds = max(0, int(msg.get("seconds") or 0))
            day.update(used_s=day["used_s"] + seconds, left_s=max(0, day["left_s"] - seconds))
            if day["left_s"] == 0:
                day["open"] = False
            return ""
        if op == "viewer":
            if day["pin"] and pin not in (KID_PINS.get(person), GROWN_UP_PIN):
                return "pin_wrong"
            STATE["viewer"] = person
        elif op in ("more", "gate"):
            if pin != GROWN_UP_PIN:
                return "pin_wrong"
            if op == "gate":
                day["gate_open"] = True
            elif msg.get("kind") != "console":
                day.update(left_s=day["left_s"] + 60 * int(msg.get("minutes") or 0), open=True, ends_ms=0)
        else:
            return "unknown_op"
    return ""


def frame(data: bytes) -> bytes:
    n = len(data)
    if n < 126:
        head = bytes([0x81, n])
    elif n < 65536:
        head = bytes([0x81, 126]) + struct.pack(">H", n)
    else:
        head = bytes([0x81, 127]) + struct.pack(">Q", n)
    return head + data


def read(stream, pong=None) -> str | None:
    """The next text message from the TV; None when it closed. A ping is answered
    with `pong` (Android's OkHttp pings every 20 s and gives up without one)."""
    while True:
        head = stream.read(2)
        if len(head) < 2:
            return None
        opcode, n = head[0] & 0x0F, head[1] & 0x7F
        if n == 126:
            n = struct.unpack(">H", stream.read(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", stream.read(8))[0]
        mask = stream.read(4) if head[1] & 0x80 else b"\0\0\0\0"
        data = bytes(b ^ mask[i % 4] for i, b in enumerate(stream.read(n)))
        if opcode == 8:
            return None
        if opcode == 9 and pong is not None:
            pong(bytes([0x8A, len(data)]) + data)
        if opcode == 1:
            return data.decode()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _json(self, obj: dict, status: int = 200) -> None:
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/api/pair/start":
            self._json({"pair_id": "p1", "secret": "s1", "code": "123456", "expires_in": 600})
        elif self.path == "/api/pair/wait":
            self._json({"status": "paired", "tv_id": "standin-tv", "room": "den",
                        "token": "standin-key", "hub_url": f"http://127.0.0.1:{PORT}"})
        else:
            self._json({}, 404)

    def _bytes(self, data: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path != "/api/tv/ws":
            print("GET", self.path, "key" if self.headers.get("x-device-token") == "standin-key" else "no key",
                  flush=True)
            if self.headers.get("x-device-token") != "standin-key":
                self._json({"detail": "no key"}, 401)
            elif self.path == "/api/tv/library" and CATCHUP:
                self._json(LIBRARY)
            elif self.path == "/api/tv/twitch" and CATCHUP:
                self._json(TWITCH)
            elif self.path.startswith("/media/twitch/image/"):
                self._bytes(png((100, 65, 165), 64, 36), "image/png")
            elif self.path.startswith("/media/jellyfin/image/"):
                self._bytes(png((40, 90, 140)), "image/png")
            else:
                self._json({}, 404)
            return
        # The WebSocket handshake's own hash, not a secret.
        digest = hashlib.sha1(
            (self.headers["Sec-WebSocket-Key"] + WS_GUID).encode(), usedforsecurity=False).digest()
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", base64.b64encode(digest).decode())
        self.end_headers()
        self.wfile.flush()
        self.close_connection = True

        def send(obj: dict) -> None:
            self.connection.sendall(frame(json.dumps(obj).encode()))

        print("ws open", flush=True)
        send(config())
        while (text := read(self.rfile, self.connection.sendall)) is not None:
            msg = json.loads(text)
            if msg.get("type") == "get_config":
                send(config())
            elif msg.get("type") == "ha_subscribe":
                held = {k: v for k, v in STATES.items() if k in (msg.get("entity_ids") or [])}
                send({"type": "ha_states", "a": held})
            elif msg.get("type") == "tv_wifi":
                print("tv_wifi", flush=True)
                send({"type": "tv_answer", "id": msg.get("id"), "ok": CATCHUP,
                      **({"wifi": WIFI} if CATCHUP else {"error": "not here"})})
            elif msg.get("type") == "kid_time":
                print("kid_time", json.dumps(msg), flush=True)
                code = answer(msg)
                send({"type": "kid_time_result", "op": msg.get("op"), "ok": not code,
                      **({"code": code} if code else {})})
                send({"type": "kid_time", **block()})


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
