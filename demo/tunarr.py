"""A stand-in Tunarr for the demo house (docs/DEMO.md, #310).

The demo's live TV channels: four made-up channels whose made-up programs run
back to back from midnight, so there is always something on now and next.
Tunarr's own three reads on the container's loopback (`/api/version`,
`/api/channels`, `/api/guide/channels`), in Tunarr's own shapes, so the
server's real reader (backend tunarr/) reads them. It streams nothing. The
in-browser demo and the TV app's demo have the same channels
(frontend/demo/shim/live.js, tv-app DemoHouse.kt). Standard library only.
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime
from urllib.parse import urlsplit

HOST = "127.0.0.1"
PORT = 8037

#: Each channel: its name, and its programs as (title, episode title, minutes).
CHANNELS: list[tuple[str, list[tuple[str, str, int]]]] = [
    ("Harbor Lights", [("The Lighthouse Keepers", "The Long Tide", 30),
                       ("The Lighthouse Keepers", "Fog Warning", 30),
                       ("Pocket Detectives", "The Missing Mitten", 25)]),
    ("Saturday Matinee", [("The Paper Kite", "", 95), ("Moonlit Orchard", "", 110),
                          ("Nine Bridges Over Fenwick", "", 120)]),
    ("Night Owl Theater", [("The Tinsmith's Lantern", "", 100), ("Last Tram to Wexmoor", "", 90)]),
    ("Comet TV", [("Maple Street Bakery", "Rising Dough", 22),
                  ("Maple Street Bakery", "Second Helpings", 22),
                  ("Captain Pip's Garden", "Snail Mail", 11)]),
]


def _id(index: int) -> str:
    return f"00000000-0000-4000-8000-{index + 1:012d}"


def _item(show: tuple[str, str, int], start: int, stop: int, k: int) -> dict:
    title, episode, _ = show
    program = (
        {"type": "episode", "title": episode, "episodeNumber": k % 12 + 1,
         "season": {"type": "season", "index": 1}, "show": {"type": "show", "title": title}}
        if episode else {"type": "movie", "title": title}
    )
    return {"type": "content", "start": start, "stop": stop, "duration": stop - start,
            "id": f"demo-{k}", "isPaused": False, "program": program}


def guide(now_ms: int, ahead_ms: int = 4 * 3600_000) -> dict:
    """Each channel's programs from the one on now to `ahead_ms` later."""
    midnight = int(datetime.fromtimestamp(now_ms / 1000).replace(
        hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000)
    out = {}
    for index, (name, shows) in enumerate(CHANNELS):
        start, k, programs = midnight, 0, []
        while start < now_ms + ahead_ms:
            show = shows[k % len(shows)]
            stop = start + show[2] * 60_000
            if stop > now_ms:
                programs.append(_item(show, start, stop, k))
            start, k = stop, k + 1
        out[_id(index)] = {"id": _id(index), "number": index + 1, "name": name, "programs": programs}
    return out


def channels() -> list[dict]:
    return [{"id": _id(i), "number": i + 1, "name": name, "stealth": False}
            for i, (name, _shows) in enumerate(CHANNELS)]


def answer(path: str) -> tuple[int, object]:
    if path == "/api/version":
        return 200, {"tunarr": "1.0.0-demo"}
    if path == "/api/channels":
        return 200, channels()
    if path == "/api/guide/channels":
        return 200, guide(int(time.time() * 1000))
    return 404, {"message": "Not in the demo house"}


async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        line = (await reader.readline()).decode("latin-1").split()
        while (await reader.readline()) not in (b"\r\n", b"\n", b""):
            pass
        status, body = answer(urlsplit(line[1] if len(line) > 1 else "/").path)
        raw = json.dumps(body).encode()
        writer.write(f"HTTP/1.1 {status} OK\r\nContent-Type: application/json\r\n".encode()
                     + f"Content-Length: {len(raw)}\r\nConnection: close\r\n\r\n".encode() + raw)
        await writer.drain()
    finally:
        writer.close()


async def serve() -> asyncio.Server:
    return await asyncio.start_server(handle, HOST, PORT)
