"""Tunarr's channels and guide as the screens show them (tunarr/guide.py,
tunarr/service.py), from a real Tunarr's answers (fixtures/tunarr)."""

from __future__ import annotations

import asyncio

import pytest

from homeframe.storage.json_store import JsonStore
from homeframe.tunarr import guide
from homeframe.tunarr.client import TunarrClient
from homeframe.tunarr.config import TunarrAddressError, TunarrConfigStore, clean_address
from homeframe.tunarr.service import (
    AFTER_END_SECONDS,
    REFRESH_SECONDS,
    TunarrService,
    logo_url,
)
from tests.doubles.fake_tunarr import FakeTunarr, recorded


def _service(tmp_path, fake: FakeTunarr, now_ms: float) -> TunarrService:
    config = TunarrConfigStore(JsonStore(tmp_path).collection("config"))
    config.save("http://tunarr.test:8000", "2026.12.1")
    clock = {"t": now_ms / 1000}
    service = TunarrService(config, TunarrClient(config.url, transport=fake.transport()),
                            clock=lambda: clock["t"])
    service.clock = clock  # type: ignore[attr-defined]
    return service


def test_an_address_is_cleaned_or_refused() -> None:
    assert clean_address("tunarr.local:8000") == "http://tunarr.local:8000"
    assert clean_address("http://tunarr.local:8000/") == "http://tunarr.local:8000"
    # pasted from the browser: Tunarr's own pages are under /web
    assert clean_address("http://tunarr.local:8000/web/channels") == "http://tunarr.local:8000"
    for bad in ("", "ftp://tunarr.local", "http://"):
        with pytest.raises(TunarrAddressError):
            clean_address(bad)


def test_an_episode_says_its_show_and_a_film_its_year() -> None:
    episode = guide.program_of({"type": "content", "start": 0, "stop": 10, "program": {
        "type": "episode", "title": "The Long Tide", "episodeNumber": 3,
        "season": {"index": 2}, "show": {"title": "The Lighthouse Keepers"}}})
    assert episode == {"kind": "content", "type": "episode", "start": 0, "stop": 10,
                       "title": "The Lighthouse Keepers", "subtitle": "The Long Tide",
                       "season": 2, "episode": 3}
    film = guide.program_of({"type": "content", "start": 0, "stop": 10, "program": {
        "type": "movie", "title": "The Paper Kite", "year": 1961}})
    assert film["title"] == "The Paper Kite" and film["year"] == 1961 and film["subtitle"] == ""
    custom = guide.program_of({"type": "custom", "start": 0, "stop": 10, "program": {
        "type": "content", "program": {"type": "movie", "title": "Moonlit Orchard"}}})
    assert custom["title"] == "Moonlit Orchard" and custom["kind"] == "content"
    flex = guide.program_of(
        {"type": "flex", "start": 0, "stop": 10}, {"guideFlexTitle": "Intermission"})
    assert flex["kind"] == "flex" and flex["title"] == "Intermission"
    assert guide.program_of({"type": "content", "start": 10, "stop": 10}) is None


def test_channels_by_number_without_the_stealth_one() -> None:
    channels = guide.channel_list(recorded()["channels"])
    assert [c["name"] for c in channels] == [
        "Harbor Lights", "Saturday Matinee", "Night Owl Theater", "Comet TV"]
    assert [c["number"] for c in channels] == [1, 2, 3, 4]


def test_now_and_next_at_a_moment() -> None:
    programs = [{"start": 0, "stop": 10, "title": "a"}, {"start": 10, "stop": 20, "title": "b"}]
    assert guide.now_next(programs, 5) == (programs[0], programs[1])
    assert guide.now_next(programs, 15) == (programs[1], None)
    assert guide.now_next(programs, -5) == (None, programs[0])
    assert guide.now_next(programs, 25) == (None, None)


def test_the_reader_shows_now_and_next_from_a_real_guide(tmp_path) -> None:
    data = recorded()
    fake = FakeTunarr()
    service = _service(tmp_path, fake, data["recorded_at"])
    asyncio.run(service.refresh())
    view = service.view(streams=True)
    assert view["configured"] and not view["error"]
    first = view["channels"][0]
    assert first["name"] == "Harbor Lights" and first["number"] == 1
    assert first["now"]["title"] == "The Lighthouse Keepers"
    assert first["now"]["subtitle"] == "The Long Tide"
    assert first["next"]["subtitle"] == "Lost and Found"
    assert first["now"]["start"] <= data["recorded_at"] < first["now"]["stop"]
    assert first["stream"] == f"http://tunarr.test:8000/stream/channels/{first['id']}.m3u8"
    # A screen is never given the stream address.
    assert "stream" not in service.view()["channels"][0]


def test_now_turns_over_between_reads(tmp_path) -> None:
    data = recorded()
    service = _service(tmp_path, FakeTunarr(), data["recorded_at"])
    asyncio.run(service.refresh())
    first = service.channels()[0]
    service.clock["t"] = first["now"]["stop"] / 1000 + 1  # type: ignore[attr-defined]
    assert service.channels()[0]["now"]["subtitle"] == "Lost and Found"


def test_the_next_read_is_a_minute_or_just_after_a_program_ends(tmp_path) -> None:
    data = recorded()
    service = _service(tmp_path, FakeTunarr(), data["recorded_at"])
    asyncio.run(service.refresh())
    ends = guide.soonest_change(service._lineups, data["recorded_at"])  # noqa: SLF001
    wait = service.next_wait()
    left = (ends - data["recorded_at"]) / 1000
    assert wait == pytest.approx(min(REFRESH_SECONDS, left + AFTER_END_SECONDS))
    service.clock["t"] = ends / 1000 - 1  # type: ignore[attr-defined]
    assert service.next_wait() == pytest.approx(5.0)  # never sooner than the floor


def test_a_failed_read_keeps_the_last_good_one(tmp_path) -> None:
    data = recorded()
    fake = FakeTunarr()
    service = _service(tmp_path, fake, data["recorded_at"])
    asyncio.run(service.refresh())
    fake.down = True
    asyncio.run(service.refresh())
    assert service.error == "Tunarr is not answering at that address"
    assert len(service.channels()) == 4


def test_reading_tunarr_never_starts_a_stream(tmp_path) -> None:
    fake = FakeTunarr()
    service = _service(tmp_path, fake, recorded()["recorded_at"])
    asyncio.run(service.refresh())
    assert set(fake.asked) == {"/api/channels", "/api/guide/channels"}


def test_a_channel_logo_is_an_address_on_tunarr_for_a_tv_only(tmp_path) -> None:
    assert logo_url("http://tunarr.test:8000", "") == ""
    assert logo_url("http://tunarr.test:8000/", "/images/uploads/a.png") == (
        "http://tunarr.test:8000/images/uploads/a.png")
    assert logo_url("http://tunarr.test:8000", "https://example.org/b.png") == "https://example.org/b.png"
    assert logo_url("http://tunarr.test:8000", "c.png") == ""
    fake = FakeTunarr()
    fake.data["channels"][0]["icon"]["path"] = "http://tunarr.test:8000/images/uploads/harbor.png"
    service = _service(tmp_path, fake, recorded()["recorded_at"])
    asyncio.run(service.refresh())
    tv = {c["name"]: c for c in service.view(streams=True)["channels"]}
    assert tv["Harbor Lights"]["logo"] == "http://tunarr.test:8000/images/uploads/harbor.png"
    # No icon of its own (Tunarr's empty path): no logo, the TV draws its initials.
    assert "logo" not in tv["Saturday Matinee"]
    # A screen is not given it either: it is an address on Tunarr.
    assert all("logo" not in c for c in service.view()["channels"])


def test_the_guide_grid_is_the_next_hours_from_this_half_hour(tmp_path) -> None:
    data = recorded()
    service = _service(tmp_path, FakeTunarr(), data["recorded_at"])
    asyncio.run(service.refresh())
    grid = service.guide_view(hours=3, streams=True)
    assert grid["start"] % 1_800_000 == 0
    assert grid["start"] <= grid["now"] < grid["start"] + 1_800_000
    assert grid["end"] - grid["start"] == 3 * 3600_000
    first = grid["channels"][0]
    assert first["name"] == "Harbor Lights" and "now" not in first and first["stream"]
    assert first["programs"], "programs in the window"
    assert all(p["stop"] > grid["start"] and p["start"] < grid["end"] for p in first["programs"])
    assert [p["start"] for p in first["programs"]] == sorted(p["start"] for p in first["programs"])
    # Never past what was read, and a screen gets no addresses.
    assert service.guide_view(hours=12)["end"] - grid["start"] <= 4 * 3600_000
    assert "stream" not in service.guide_view()["channels"][0]
