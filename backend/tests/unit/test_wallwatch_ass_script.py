"""An ASS track's script and the film's fonts, for the page's ASS renderer
(#240, media/wallwatch.py `subtitle_script` and `film_fonts`).

Pinned:

- the whole read of an ASS track inside the film keeps its script beside its
  WebVTT, in one read: a page asking for both waits on the same read;
- the script is kept on disk too, so a server started again reads nothing;
- a track read before scripts were kept is read once more for it;
- a track that is not ASS has no script;
- the film's fonts are read once per file, and a file that cannot be read
  for them has none;
- with a real ffmpeg: the script is the film's own (rotation and all), and
  a Matroska file's font attachment comes back byte for byte.
"""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from homeframe.media import subtitle_extract
from homeframe.media.subtitle_cache import SubtitleCache
from homeframe.media.wallwatch import WallWatchService
from tests.unit.test_wallwatch import Directives, FakePlex, _with_subtitles, panel

SCRIPT = ("[Script Info]\nScriptType: v4.00+\n\n[Events]\n"
          "Dialogue: 0,0:00:01.00,0:00:02.00,,,0,0,0,,{\\frz30}Turned\n")
WHOLE = "WEBVTT\n\n00:01.000 --> 00:02.000\nTurned\n"


class Reads:
    """ffmpeg's stand-in: the whole track when let, its script handed over."""

    def __init__(self) -> None:
        self.asked: list[int] = []
        self.gate = asyncio.Event()

    async def __call__(self, fetch, index, codec="", start=None, length=None, timeout=None,
                       script=None):
        self.asked.append(index)
        await self.gate.wait()
        if script is not None:
            script(SCRIPT)
        return WHOLE


def service(extract, shelf=None, fonts_read=None) -> WallWatchService:
    screen = panel()
    return WallWatchService(
        panels=SimpleNamespace(get={screen.id: screen}.get),
        directives=Directives(),
        plex=lambda: FakePlex(_with_subtitles()),
        tier_of=lambda p: p.tier,
        extract=extract,
        shelf=shelf,
        **({"fonts_read": fonts_read} if fonts_read else {}),
    )


async def play(made: WallWatchService):
    answer = await made.play_plex("kitchen", media_type="movie", title="A", year=None)
    return made.ticket(answer["ticket"], "kitchen")


async def test_the_script_and_the_webvtt_come_from_one_read_and_are_kept(tmp_path) -> None:
    reads = Reads()
    shelf = SubtitleCache(tmp_path)
    made = service(reads, shelf)
    ticket = await play(made)
    track = ticket.subtitle("12")  # ASS, inside the film
    both = asyncio.gather(made.subtitle_script(ticket, track), made.subtitle_inside(ticket, track))
    await asyncio.sleep(0)
    reads.gate.set()
    assert await both == [SCRIPT, WHOLE]
    assert reads.asked == [3]
    # A server started again: from disk, nothing read.
    again = service(Reads(), SubtitleCache(tmp_path))
    ticket = await play(again)
    assert await again.subtitle_script(ticket, ticket.subtitle("12")) == SCRIPT


async def test_a_track_read_before_scripts_were_kept_is_read_once_more(tmp_path) -> None:
    reads = Reads()
    reads.gate.set()
    shelf = SubtitleCache(tmp_path)
    made = service(reads, shelf)
    ticket = await play(made)
    track = ticket.subtitle("12")
    shelf.put((ticket.part_key, "12", "ass"), WHOLE)  # its WebVTT only, from before
    assert await made.subtitle_inside(ticket, track) == WHOLE
    assert reads.asked == []
    assert await made.subtitle_script(ticket, track) == SCRIPT
    assert reads.asked == [3]


async def test_a_track_that_is_not_ass_has_no_script() -> None:
    made = service(Reads())
    ticket = await play(made)
    with pytest.raises(subtitle_extract.ExtractFailed):
        await made.subtitle_script(ticket, ticket.subtitle("11"))  # SubRip


async def test_the_films_fonts_are_read_once_and_a_failed_read_is_none() -> None:
    asked: list[object] = []

    async def fonts(fetch):
        asked.append(fetch)
        await asyncio.sleep(0)
        return [("Typeset.ttf", b"\x00\x01\x00\x00font")]

    made = service(Reads(), fonts_read=fonts)
    ticket = await play(made)
    got = await asyncio.gather(made.film_fonts(ticket), made.film_fonts(ticket))
    assert got == [[("Typeset.ttf", b"\x00\x01\x00\x00font")]] * 2
    assert await made.film_fonts(ticket) == got[0]
    assert len(asked) == 1

    async def broken(fetch):
        raise subtitle_extract.ExtractFailed("unreadable")

    made = service(Reads(), fonts_read=broken)
    assert await made.film_fonts(await play(made)) == []


def _fetch_of(film: bytes):
    async def fetch(wanted):  # noqa: ANN202 - subtitle_extract.Fetch
        first, last = 0, len(film) - 1
        if wanted:
            head, _, tail = wanted.removeprefix("bytes=").partition("-")
            first, last = int(head), int(tail) if tail else last

        async def body():
            yield film[first:last + 1]

        async def close() -> None:
            return None

        headers = {"content-length": str(last - first + 1), "accept-ranges": "bytes"}
        if wanted:
            headers["content-range"] = f"bytes {first}-{last}/{len(film)}"
        return (206 if wanted else 200), headers, body(), close

    return fetch


async def test_ffmpeg_gives_the_script_as_it_is_and_the_films_fonts(tmp_path) -> None:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("no ffmpeg here")
    (tmp_path / "sub.ass").write_text(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 640\nPlayResY: 360\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, "
        "Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Typeset,20,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,"
        "0,0,1,2,0,2,10,10,10,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:00.50,0:00:02.00,Default,,0,0,0,,{\\frz30}Turned\n"
    )
    # Not a real font: Matroska carries an attachment's bytes as they are.
    font = bytes(range(256)) * 40
    (tmp_path / "Typeset.ttf").write_bytes(font)
    made = subprocess.run(  # noqa: S603 - a fixed command on files made here
        ["ffmpeg", "-nostdin", "-v", "error", "-y",  # noqa: S607
         "-f", "lavfi", "-i", "color=size=64x36:rate=5:duration=3",
         "-i", str(tmp_path / "sub.ass"), "-map", "0:v", "-map", "1:s",
         "-c:v", "mpeg4", "-c:s", "ass", "-attach", str(tmp_path / "Typeset.ttf"),
         "-metadata:s:t:0", "mimetype=font/ttf", str(tmp_path / "film.mkv")],
        capture_output=True, timeout=120, check=False,
    )
    if made.returncode != 0:
        pytest.skip("this ffmpeg cannot make the sample")
    fetch = _fetch_of((tmp_path / "film.mkv").read_bytes())
    scripts: list[str] = []
    vtt = await subtitle_extract.from_film(fetch, 1, codec="ass", timeout=60, script=scripts.append)
    assert vtt.startswith("WEBVTT") and "Turned" in vtt
    assert scripts and scripts[0].startswith("[Script Info]") and "{\\frz30}Turned" in scripts[0]
    assert await subtitle_extract.fonts_of_film(fetch, timeout=60) == [("Typeset.ttf", font)]
