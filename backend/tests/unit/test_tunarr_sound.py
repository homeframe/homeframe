"""Live TV sound every TV can play (tunarr/sound.py): the playlist a TV is
handed, one ffmpeg per watching TV, ended when the TV goes away, at most
MAX_CONVERSIONS at once, and a TrueHD or DTS program coming out AC-3."""

from __future__ import annotations

import asyncio
import functools
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from homeframe.tunarr import sound
from tests.doubles.fake_tunarr import playlist

TOKEN = "tv-secret"
CHANNEL = "a9ae3bda-3061-445a-9143-1fb18d11fe70"
HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def test_a_tv_is_handed_this_servers_playlist() -> None:
    url = sound.channel_url("http://192.0.2.10:8520/", CHANNEL, TOKEN)
    assert url == f"http://192.0.2.10:8520/api/tv/live/sound/{CHANNEL}.m3u8?t=tv-secret"
    channels = [{"id": CHANNEL, "stream": "http://tunarr.test/x.m3u8"}, {"id": "b"}]
    assert sound.with_sound(channels, "http://192.0.2.10:8520/", TOKEN) == [
        {"id": CHANNEL, "stream": url}, {"id": "b"}]


def test_each_program_in_the_playlist_points_back_here() -> None:
    text = playlist("http://tunarr.test:8000", CHANNEL)
    out = sound.rewrite_playlist(
        text, playlist_url=f"http://tunarr.test:8000/stream/channels/{CHANNEL}.m3u8",
        channel_id=CHANNEL, token=TOKEN)
    lines = out.splitlines()
    assert [line for line in lines if line.startswith("#")] == [
        line for line in text.splitlines() if line.startswith("#")]
    segment = lines[-1]
    assert segment.startswith(f"/api/tv/live/sound/{CHANNEL}/segment.ts?src=%2Fstream.ts%3F")
    assert segment.endswith("&t=tv-secret")
    assert "tunarr.test" not in out
    # a relative segment address is taken the same way
    relative = sound.rewrite_playlist(
        "#EXTM3U\nseg/1.ts?x=1\n", playlist_url="http://tunarr.test/stream/channels/c.m3u8",
        channel_id="c", token=TOKEN)
    assert "src=%2Fstream%2Fchannels%2Fseg%2F1.ts%3Fx%3D1" in relative


@pytest.mark.parametrize("src", [
    "", "stream.ts", "//elsewhere.test/a", "/a b", "/a\r\nHost: x", "/x?u=http://elsewhere",
    "/" + "a" * 600,
])
def test_a_segment_address_is_only_ever_a_path_on_tunarr(src: str) -> None:
    assert sound.clean_source(src) is None


def test_a_real_segment_address_is_kept() -> None:
    src = f"/stream.ts?channel={CHANNEL}&index=3&mode=hls_direct"
    assert sound.clean_source(src) == src


def test_ffmpeg_copies_the_picture_and_makes_the_sound_ac3() -> None:
    args = sound.ffmpeg_args("http://tunarr.test/stream.ts?index=1")
    joined = " ".join(args)
    assert "-c:v copy" in joined and "-c:a ac3 -b:a 640k" in joined
    assert "-protocol_whitelist http,https,tcp,tls" in joined
    assert args[args.index("-i") + 1] == "http://tunarr.test/stream.ts?index=1"
    assert args[-2:] == ["mpegts", "pipe:1"]


# --- running one --------------------------------------------------------------


def endless(_source: str) -> list[str]:
    """A stand-in ffmpeg that writes forever, a little at a time."""
    code = ("import sys, time\n"
            "while True:\n"
            "    sys.stdout.buffer.write(b'G' * 188 * 10); sys.stdout.flush(); time.sleep(0.02)\n")
    return [sys.executable, "-c", code]


def once_then_quiet(_source: str) -> list[str]:
    """A stand-in that writes once and then sends nothing (Tunarr stalled)."""
    code = ("import sys, time\n"
            "sys.stdout.buffer.write(b'G' * 188); sys.stdout.flush(); time.sleep(600)\n")
    return [sys.executable, "-c", code]


def silent(_source: str) -> list[str]:
    return [sys.executable, "-c", "import sys; sys.stderr.write('Tunarr said 404\\n')"]


class Tv:
    """An ASGI client: it reads `leave_after` body messages, then goes away."""

    def __init__(self, leave_after: int | None = None) -> None:
        self.leave_after = leave_after
        self.messages: list[dict] = []
        self.body = bytearray()
        self._left = asyncio.Event()

    async def receive(self) -> dict:
        await self._left.wait()
        return {"type": "http.disconnect"}

    async def send(self, message: dict) -> None:
        self.messages.append(message)
        if message["type"] == "http.response.body":
            self.body += message["body"]
            bodies = sum(1 for m in self.messages if m["type"] == "http.response.body")
            if self.leave_after is not None and bodies >= self.leave_after:
                self._left.set()


def gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


async def test_the_tv_going_away_ends_ffmpeg_at_once() -> None:
    converter = sound.SoundConverter(args=endless)
    stream = await converter.open("http://tunarr.test/s.ts", channel=CHANNEL)
    assert converter.active == 1
    tv = Tv(leave_after=3)
    await asyncio.wait_for(stream({"type": "http"}, tv.receive, tv.send), 10)
    start = tv.messages[0]
    assert start["type"] == "http.response.start" and start["status"] == 200
    headers = dict(start["headers"])
    assert headers[b"content-type"] == b"video/mp2t"
    assert b"content-length" not in headers
    assert stream.process.returncode is not None and gone(stream.process.pid)
    assert converter.active == 0


async def test_a_tv_going_away_while_nothing_comes_still_ends_ffmpeg() -> None:
    """uvicorn drops a write to a closed connection quietly, so the stream
    listens for the TV leaving instead of waiting for a write to fail."""
    converter = sound.SoundConverter(args=once_then_quiet)
    stream = await converter.open("http://tunarr.test/s.ts")
    tv = Tv(leave_after=1)
    await asyncio.wait_for(stream({"type": "http"}, tv.receive, tv.send), 10)
    assert gone(stream.process.pid) and converter.active == 0


async def test_at_most_the_limit_run_at_once() -> None:
    converter = sound.SoundConverter(limit=2, args=endless)
    first = await converter.open("http://tunarr.test/1.ts")
    second = await converter.open("http://tunarr.test/2.ts")
    with pytest.raises(sound.ConversionsFull):
        await converter.open("http://tunarr.test/3.ts")
    tv = Tv(leave_after=1)
    await asyncio.wait_for(first({"type": "http"}, tv.receive, tv.send), 10)
    assert converter.active == 1
    third = await converter.open("http://tunarr.test/3.ts")
    for stream in (second, third):
        tv = Tv(leave_after=1)
        await asyncio.wait_for(stream({"type": "http"}, tv.receive, tv.send), 10)
    assert converter.active == 0


async def test_a_start_that_sends_nothing_is_tried_again_then_fails() -> None:
    started: list[str] = []

    def counted(source: str) -> list[str]:
        started.append(source)
        return silent(source)

    converter = sound.SoundConverter(args=counted)
    with pytest.raises(sound.ConversionFailed):
        await converter.open("http://tunarr.test/s.ts")
    assert len(started) == sound.ATTEMPTS == 2
    assert converter.active == 0


async def test_ffmpeg_runs_at_a_low_priority() -> None:
    converter = sound.SoundConverter(args=endless)
    stream = await converter.open("http://tunarr.test/s.ts")
    try:
        assert os.getpriority(os.PRIO_PROCESS, stream.process.pid) >= sound.NICE
    finally:
        tv = Tv(leave_after=1)
        await asyncio.wait_for(stream({"type": "http"}, tv.receive, tv.send), 10)


# --- real ffmpeg on a tiny program --------------------------------------------


def make_program(folder: Path, audio: str, channels: int) -> Path:
    """One second of MPEG-2 picture with TrueHD or DTS sound, in a transport
    stream: what Tunarr's direct mode passes on from a Blu-ray rip."""
    out = folder / f"{audio}.ts"
    subprocess.run([
        "ffmpeg", "-v", "error", "-y",
        "-f", "lavfi", "-i", "testsrc=size=64x36:rate=10",
        "-f", "lavfi", "-i", "sine=f=440:sample_rate=48000",
        "-t", "1", "-c:v", "mpeg2video", "-c:a", audio, "-strict", "-2",
        "-ac", str(channels), "-f", "mpegts", str(out),
    ], check=True, timeout=60)
    return out


@pytest.fixture
def tunarr_files(tmp_path):
    """A web server for the made programs, as Tunarr serves a segment."""
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield tmp_path, f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def probe(path: Path) -> dict[str, str]:
    """Each kind of stream in `path` and its codec ("ac3/6": AC-3, six channels)."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,channels",
         "-of", "json", str(path)], capture_output=True, text=True, check=True, timeout=30)
    found = {}
    for stream in json.loads(out.stdout)["streams"]:
        name = stream["codec_name"]
        if stream.get("channels"):
            name += f"/{stream['channels']}"
        found[stream["codec_type"]] = name
    return found


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg is not installed")
@pytest.mark.parametrize(("audio", "channels", "expected"), [
    ("truehd", 6, "ac3/6"),  # 5.1 stays 5.1
    ("dca", 2, "ac3/2"),     # stereo stays stereo
])
async def test_a_truehd_or_dts_program_comes_out_ac3(
    tunarr_files, audio: str, channels: int, expected: str
) -> None:
    folder, base = tunarr_files
    source = make_program(folder, audio, channels)
    assert probe(source)["audio"].split("/")[0] in ("truehd", "dts")
    converter = sound.SoundConverter()
    stream = await converter.open(f"{base}/{source.name}?index=1", channel=CHANNEL)
    tv = Tv()
    await asyncio.wait_for(stream({"type": "http"}, tv.receive, tv.send), 60)
    assert tv.messages[-1] == {"type": "http.response.body", "body": b"", "more_body": False}
    out = folder / "out.ts"
    out.write_bytes(bytes(tv.body))
    assert probe(out) == {"video": "mpeg2video", "audio": expected}
    assert converter.active == 0 and gone(stream.process.pid)
