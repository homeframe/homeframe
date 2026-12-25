"""Live TV sound every TV can play: a Tunarr channel through Homeframe.

Tunarr's direct mode passes each movie's own sound on: TrueHD, DTS, DTS-HD,
E-AC-3, changing from one program to the next on one channel. Most TVs play
none of the first three, and Media3 can't read TrueHD out of a transport
stream at all, so those movies played silent. Re-encoding the picture as well
(Tunarr's transcode mode) costs a core or a GPU per viewer.

So the server converts the sound only. A TV is handed this server's own copy
of the channel's playlist (`playlist`), every segment in it pointing back
here; each segment is Tunarr's, read by one ffmpeg that copies the picture as
it is and makes the sound AC-3 at 640 kb/s (5.1 stays 5.1, more channels fold
down to 5.1, stereo stays stereo). Every program comes out with the same sound
codec, which is what a player needs. A Tunarr segment is a whole program, so
one ffmpeg runs per watching TV, for as long as it watches:

- it is killed the moment the TV goes away (`ConvertedStream`), never left
  running to the program's end;
- at most MAX_CONVERSIONS run at once: past that a TV is sent to Tunarr's own
  segment (sound as it is), and the log says so;
- it runs at a low priority (NICE), so voice and the screens come first.

Measured on the 8-core house server: a 4K movie with 7.1 TrueHD took about 11%
of one core in ffmpeg (most of it moving the 50 Mb/s picture through) and 3% in
this server relaying it; a 1080p movie with E-AC-3 about 3% and 1%.
The antenna's channels are not converted: their
AC-3 plays everywhere, and ATSC 3.0's AC-4 is a codec ffmpeg can't decode.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from homeframe.core.logging import get_logger

log = get_logger(__name__)

#: The most conversions at once: about 7% of a core each, and a TV each.
MAX_CONVERSIONS = 4
#: ffmpeg's priority: below the voice pipeline and the web server.
NICE = 10
#: How long Tunarr may take to start a program before ffmpeg is tried again,
#: and how many tries before the TV is told it failed.
FIRST_BYTES_SECONDS = 15.0
ATTEMPTS = 2
#: The most read from ffmpeg at a time.
CHUNK = 256 * 1024
#: The longest segment address taken from a TV (Tunarr's are about 100 characters).
MAX_SOURCE = 512
#: Where the TVs get the converted channels (tv/tv_api.py).
ROUTE = "/api/tv/live/sound"

PLAYLIST_TYPE = "application/vnd.apple.mpegurl"
SEGMENT_TYPE = "video/mp2t"


def available() -> bool:
    return shutil.which("ffmpeg") is not None


def ffmpeg_args(source: str) -> list[str]:
    """The ffmpeg that reads one Tunarr segment and writes it with AC-3 sound."""
    return [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
        # Only ever Tunarr over HTTP: no files, no other protocols.
        "-protocol_whitelist", "http,https,tcp,tls",
        # Tunarr marks TrueHD with a stream type ffmpeg has to guess from the data;
        # with its default first look (5 MB) about one start in six guessed MP3 and
        # came out silent. Twice that look guessed right every time, for about a
        # second more before the picture.
        "-probesize", "10M", "-analyzeduration", "5M",
        "-i", source,
        "-map", "0:v:0?", "-map", "0:a:0?",
        "-c:v", "copy",
        "-c:a", "ac3", "-b:a", "640k",
        # AC-3 carries at most 5.1: 7.1 folds down, stereo and mono stay as they are.
        "-af", "aformat=channel_layouts=5.1(side)|5.1|stereo|mono",
        "-f", "mpegts", "pipe:1",
    ]


def channel_url(base: str, channel_id: str, token: str) -> str:
    """The playlist a TV is handed for a Tunarr channel, on this server (`base`)."""
    return f"{base.rstrip('/')}{ROUTE}/{quote(channel_id, safe='')}.m3u8?t={quote(token, safe='')}"


def with_sound(channels: list[dict[str, Any]], base: str, token: str) -> list[dict[str, Any]]:
    """Each Tunarr channel with its stream through this server."""
    return [{**c, "stream": channel_url(base, c["id"], token)} if c.get("stream") else c
            for c in channels]


def rewrite_playlist(text: str, *, playlist_url: str, channel_id: str, token: str) -> str:
    """Tunarr's playlist with each segment pointing here. A segment address
    keeps only Tunarr's path and query (`src`): the server adds Tunarr's own
    address back, so a TV can never point ffmpeg anywhere else."""
    out = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            parts = urlsplit(urljoin(playlist_url, stripped))
            src = parts.path + (f"?{parts.query}" if parts.query else "")
            line = (f"{ROUTE}/{quote(channel_id, safe='')}/segment.ts"
                    f"?src={quote(src, safe='')}&t={quote(token, safe='')}")
        out.append(line)
    return "\n".join(out) + "\n"


def clean_source(src: str) -> str | None:
    """A segment's path and query on Tunarr, or None for anything else."""
    if not src or len(src) > MAX_SOURCE or not src.startswith("/") or src.startswith("//"):
        return None
    if any(ch in src for ch in "\r\n\\ ") or "://" in src:
        return None
    return src


class ConversionsFull(Exception):
    """MAX_CONVERSIONS are already running."""


class ConversionFailed(Exception):
    """ffmpeg could not start, or Tunarr sent nothing."""


class SoundConverter:
    """Counts and starts the conversions: one for the server (CONVERTER)."""

    def __init__(self, limit: int = MAX_CONVERSIONS,
                 args: Callable[[str], list[str]] = ffmpeg_args) -> None:
        self.limit = limit
        self._args = args
        self.running: set[int] = set()
        self._next = 0

    @property
    def active(self) -> int:
        return len(self.running)

    async def open(self, source: str, *, channel: str = "") -> ConvertedStream:
        """Start a conversion of `source`; it is the TV's from the first bytes on.
        A start that sends nothing is tried once more, on a new read of Tunarr."""
        if self.active >= self.limit:
            log.warning("live_sound_full", running=self.active, limit=self.limit, channel=channel)
            raise ConversionsFull
        self._next += 1
        key = self._next
        self.running.add(key)
        try:
            for attempt in range(1, ATTEMPTS + 1):
                started = await self._start(source, channel=channel, attempt=attempt)
                if started is not None:
                    break
            else:
                raise ConversionFailed("Tunarr sent nothing for that channel")
        except BaseException:
            self.running.discard(key)
            raise
        process, first, errors = started
        log.info("live_sound_started", channel=channel, pid=process.pid,
                 running=self.active, limit=self.limit)
        began = time.monotonic()

        def ended(reason: str, sent: int) -> None:
            self.running.discard(key)
            log.info("live_sound_ended", channel=channel, pid=process.pid, reason=reason,
                     seconds=round(time.monotonic() - began, 1), mb=round(sent / 1e6, 1),
                     code=process.returncode, error=errors.last, running=self.active)

        return ConvertedStream(process, first, ended, errors)

    async def _start(self, source: str, *, channel: str, attempt: int
                     ) -> tuple[asyncio.subprocess.Process, bytes, _Errors] | None:
        """One ffmpeg and its first bytes; None (ffmpeg gone) when it sent none."""
        try:
            process = await asyncio.create_subprocess_exec(
                *self._args(source),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=2 * CHUNK,
            )
        except OSError as exc:
            log.warning("live_sound_no_ffmpeg", error=type(exc).__name__)
            raise ConversionFailed("ffmpeg did not start") from exc
        with contextlib.suppress(OSError):
            os.setpriority(os.PRIO_PROCESS, process.pid, NICE)
        errors = _Errors(process)
        assert process.stdout is not None
        try:
            first = await asyncio.wait_for(process.stdout.read(CHUNK), FIRST_BYTES_SECONDS)
        except TimeoutError:
            first = b""
        except BaseException:
            await stop(process)
            await errors.done()
            raise
        if first:
            return process, first, errors
        await stop(process)
        await errors.done()
        log.warning("live_sound_failed", channel=channel, attempt=attempt,
                    code=process.returncode, error=errors.last)
        return None


class _Errors:
    """ffmpeg's error lines, read as they come (a full pipe would stall it); the last kept."""

    def __init__(self, process: asyncio.subprocess.Process) -> None:
        self.last = ""
        self._task = asyncio.create_task(self._read(process))

    async def _read(self, process: asyncio.subprocess.Process) -> None:
        assert process.stderr is not None
        while line := await process.stderr.readline():
            self.last = line.decode(errors="replace").strip()[:200]

    async def done(self) -> None:
        with contextlib.suppress(Exception):
            await asyncio.wait_for(self._task, 2.0)
        self._task.cancel()


async def stop(process: asyncio.subprocess.Process) -> None:
    """End ffmpeg now and reap it."""
    if process.returncode is None:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
    with contextlib.suppress(Exception):
        await asyncio.wait_for(process.wait(), 5.0)


class ConvertedStream(Response):
    """ffmpeg's output to one TV. The TV going away ends ffmpeg at once: the
    response listens for the disconnect itself, as a write to a closed
    connection is not always an error (uvicorn drops it quietly)."""

    media_type = SEGMENT_TYPE

    def __init__(self, process: asyncio.subprocess.Process, first: bytes,
                 ended: Callable[[str, int], None], errors: _Errors) -> None:
        # No body given, so no Content-Length: the stream runs until ffmpeg ends.
        self.status_code = 200
        self.background = None
        self.init_headers({"Cache-Control": "no-store"})
        self.process = process
        self._first = first
        self._ended = ended
        self._errors = errors
        self.sent = 0

    async def _pump(self, send: Send) -> None:
        assert self.process.stdout is not None
        chunk = self._first
        while chunk:
            await send({"type": "http.response.body", "body": chunk, "more_body": True})
            self.sent += len(chunk)
            chunk = await self.process.stdout.read(CHUNK)
        await send({"type": "http.response.body", "body": b"", "more_body": False})

    @staticmethod
    async def _gone(receive: Receive) -> None:
        while True:
            if (await receive())["type"] == "http.disconnect":
                return

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        reason = "error"
        pump: asyncio.Future[None] | None = None
        gone: asyncio.Future[None] | None = None
        try:
            await send({"type": "http.response.start", "status": self.status_code,
                        "headers": self.raw_headers})
            pump = asyncio.ensure_future(self._pump(send))
            gone = asyncio.ensure_future(self._gone(receive))
            done, _ = await asyncio.wait({pump, gone}, return_when=asyncio.FIRST_COMPLETED)
            if gone in done:
                reason = "left"
            elif pump.exception() is None:
                reason = "ended"
            else:
                reason = f"error: {type(pump.exception()).__name__}"
        finally:
            tasks = [t for t in (pump, gone) if t is not None]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await stop(self.process)
            await self._errors.done()
            self._ended(reason, self.sent)


#: The server's one converter: every TV's conversions count against one limit.
CONVERTER = SoundConverter()
