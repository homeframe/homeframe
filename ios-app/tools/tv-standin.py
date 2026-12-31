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
    python3 tools/tv-standin.py 18531 games   # Games (#355): a ticket, a pass and a
                                              # game socket that plays trivia and a drawing

Then pair the simulator with it once:
    xcrun simctl launch booted app.homeframe.ios -hf.debug.server http://127.0.0.1:18531
and run the UI tests with TEST_RUNNER_HF_KID=who (or up, or catchup). Loopback only.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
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
GAMES = SCENARIO == "games"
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
    if GAMES:
        return {"type": "config", "tv": {"id": "standin-tv", "room": "den", "name": "Den TV"},
                "config": {}, "access": {}, "games": True}
    if CATCHUP:
        return {"type": "config", "tv": {"id": "standin-tv", "room": "den", "name": "Den TV"},
                "config": CATCHUP_CONFIG, "access": {}, "wifi": True,
                "air": {"text": "Pollen high: trees", "kind": "pollen"},
                "media_servers": [{"kind": "jellyfin", "name": "Basement", "app": "org.jellyfin.androidtv"}],
                "twitch": True}
    return {"type": "config", "tv": {"id": "standin-tv", "room": "den", "name": "Den TV"},
            "config": {}, "access": {}, "kid_time": block(),
            **({"language": {"locale": LANGUAGE}} if LANGUAGE else {})}


# --- Games (#355), shaped as backend games/sessions.py sends a screen its states ---------

GAME_CATALOG = [
    {"id": "quiz", "offered": True, "options": {"subject": ["both", "math", "spelling"], "count": [10, 5, 15],
                                                "level": [2, 1, 3, 4]}},
    {"id": "trivia", "offered": True, "options": {"mix": ["both", "house", "general"], "ages": ["family", "kids"],
                                                  "count": [8, 5, 12]}},
    {"id": "sketch", "offered": True, "options": {"words": ["family", "kids"], "answers": ["type", "pick"],
                                                  "seconds": [80, 60, 100], "rounds": [1, 2, 3]}},
    {"id": "photos", "offered": False, "why": "no_photos", "options": {"count": [8, 5, 12]}},
]
GAME_PLAYERS = [
    {"id": "p1", "name": "Robin", "guest": False, "kid": True, "colour": "#3b82f6", "here": True, "score": 0},
    {"id": "p2", "name": "Sam", "guest": False, "kid": True, "colour": "#e5484d", "here": True, "score": 0},
    {"id": "p3", "name": "Ann", "guest": True, "kid": False, "colour": "#30a46c", "here": False, "score": 0},
]


def ink(points: list[tuple[float, float]]) -> str:
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    out = ""
    for x, y in points:
        gx, gy = min(4095, round(x * 4096)), min(3071, round(y * 3072))
        out += "".join(alphabet[n] for n in (gx >> 6, gx & 63, gy >> 6, gy & 63))
    return out


HOUSE = [(0.3, 0.75), (0.3, 0.45), (0.5, 0.25), (0.7, 0.45), (0.7, 0.75), (0.3, 0.75)]
SUN = [(0.82 + 0.07 * math.cos(a / 8 * 6.283), 0.2 + 0.09 * math.sin(a / 8 * 6.283))
       for a in range(9)]


class Game:
    """One screen's game: step `n` of the scripted play."""

    def __init__(self) -> None:
        self.game = None
        self.step = 0

    def message(self) -> dict:
        if self.game is None:
            return {"type": "idle", "games": GAME_CATALOG}
        players = [dict(p) for p in GAME_PLAYERS]
        phase = "lobby" if self.step == 0 else ("results" if self.step >= 3 else "playing")
        if phase == "results":
            for p, score in zip(players, (120, 340, 80)):
                p["score"] = score
        session = {"id": "g1", "game": self.game, "phase": phase, "code": "AC3DE", "join": "joinsecret",
                   "options": {}, "players": players, "paid": {"p2": {"points": 3}} if phase == "results" else {},
                   "error": None}
        view = None
        if phase == "playing" and self.game == "sketch":
            reveal = self.step == 2
            view = {"phase": "reveal" if reveal else "draw", "drawer": "p1", "n": 1, "of": 3, "left": 42,
                    "answers": "type", "word": "house" if reveal else None,
                    "lines": [[1, 1, ink(HOUSE)], [5, 2, ink(SUN)], [2, 0, ink([(0.45, 0.75), (0.45, 0.6), (0.55, 0.6),
                                                                                  (0.55, 0.75)])]],
                    "pattern": list("house") if reveal else ["_", "o", "_", "_", "_"],
                    "right": {"p2": 150}, "drawer_gained": 60}
        elif phase == "playing":
            reveal = self.step == 2
            q = {"n": 3, "of": 8, "kind": "lightsIn", "params": {"room": "Kitchen"}, "options": [2, 4, 6, 9],
                 "months": False, "left": 0 if reveal else 12}
            if reveal:
                q["answer"] = 1
            view = {"phase": "reveal" if reveal else "question", "q": q, "answered": ["p1"],
                    "gained": {"p1": 100} if reveal else {}, "empty": False}
        return {"type": "state", "role": "screen", "session": session, "view": view}

    def take(self, msg: dict) -> None:
        kind = msg.get("type")
        if kind == "open":
            self.game, self.step = msg.get("game") or "trivia", 0
        elif kind == "start":
            self.step = 1
        elif kind == "next":
            self.step += 1
        elif kind == "end":
            self.game = None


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
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/api/games/screens" and GAMES:
            ticket = json.loads(body or b"{}").get("ticket")
            print("games pass", ticket, "key" if self.headers.get("x-device-token") else "no key", flush=True)
            self._json({"token": "pass-1"} if ticket == "t1" else {"detail": {"code": "ticket"}},
                       200 if ticket == "t1" else 401)
        elif self.path == "/api/pair/start":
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
        if self.path == "/api/games/ws" and GAMES:
            self._game_socket()
            return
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
        send = self._upgrade()

        print("ws open", flush=True)
        send(config())
        while (text := read(self.rfile, self.connection.sendall)) is not None:
            msg = json.loads(text)
            if msg.get("type") == "tv_game":
                print("tv_game", flush=True)
                send({"type": "tv_answer", "id": msg.get("id"), "ok": GAMES,
                      **({"url": f"http://127.0.0.1:{PORT}/games/screen?ticket=t1"} if GAMES
                         else {"error": "Games are off"})})
            else:
                self._tv(msg, send)

    def _game_socket(self) -> None:
        send = self._upgrade()
        hello = json.loads(read(self.rfile) or "{}")
        print("games hello", json.dumps(hello), flush=True)
        if hello.get("screen") != "pass-1":
            return
        game = Game()
        send(game.message())
        while (text := read(self.rfile)) is not None:
            msg = json.loads(text)
            print("games", json.dumps(msg), flush=True)
            game.take(msg)
            send(game.message())

    def _upgrade(self):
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

        return send

    def _tv(self, msg: dict, send) -> None:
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
