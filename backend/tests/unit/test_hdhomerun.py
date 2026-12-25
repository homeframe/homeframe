"""An HDHomeRun's channels and SiliconDust's guide as the screens show them
(hdhomerun/guide.py, hdhomerun/service.py), from a real FLEX 4K's answers
(fixtures/hdhomerun), with DeviceAuth made up."""

from __future__ import annotations

import asyncio
import json

import pytest

from homeframe.hdhomerun import guide
from homeframe.hdhomerun.client import HdhrClient
from homeframe.hdhomerun.config import HdhrAddressError, HdhrConfigStore, clean_address
from homeframe.hdhomerun.service import HdhrService
from homeframe.storage.json_store import JsonStore
from tests.doubles.fake_hdhomerun import ADDRESS, FakeHdhomerun, recorded

KEY = recorded()["discover"]["DeviceAuth"]


def _service(tmp_path, fake: FakeHdhomerun, *, guide_on: bool = True) -> HdhrService:
    store = JsonStore(tmp_path)
    config = HdhrConfigStore(store.collection("config"))
    config.save(ADDRESS, recorded()["discover"])
    if not guide_on:
        config.set_options(guide=False)
    at = recorded()["recorded_at"] / 1000
    service = HdhrService(config, HdhrClient(config.url, transport=fake.transport()),
                          clock=lambda: at)
    return service


def test_an_address_is_cleaned_or_refused() -> None:
    assert clean_address("hdhomerun.local") == "http://hdhomerun.local"
    assert clean_address("http://tuner.test/lineup.html") == "http://tuner.test"
    for bad in ("", "ftp://tuner.test", "http://"):
        with pytest.raises(HdhrAddressError):
            clean_address(bad)


def test_channels_by_number_with_the_tuners_own_streams_and_no_drm() -> None:
    channels = guide.channel_list(recorded()["lineup"])
    numbers = [c["number"] for c in channels]
    # 107.1 is encrypted (ATSC 3.0 DRM): left out; 7.10 would sort after 7.2
    assert numbers == ["4.1", "4.2", "5.1", "7.1", "7.2", "9.1", "10.4", "13.1", "22.2", "104.1"]
    first = channels[0]
    assert first == {
        "id": "antenna:4.1", "number": "4.1", "name": "KAAA", "source": "antenna", "affiliate": "",
        "hd": True, "video": "MPEG2", "audio": "AC3", "stream": "http://192.0.2.20:5004/auto/v4.1",
    }


def test_a_guide_item_in_ms_with_its_episode() -> None:
    item = {"StartTime": 100, "EndTime": 200, "Title": "Garden Hour",
            "EpisodeNumber": "S44E74", "EpisodeTitle": "Winter Bulbs"}
    assert guide.program_of(item) == {
        "kind": "content", "start": 100_000, "stop": 200_000, "title": "Garden Hour",
        "subtitle": "Winter Bulbs", "season": 44, "episode": 74}
    assert guide.program_of({"StartTime": 5, "EndTime": 5}) is None


def test_the_reader_has_now_and_next_and_each_network(tmp_path) -> None:
    fake = FakeHdhomerun()
    service = _service(tmp_path, fake)
    asyncio.run(service.refresh())
    assert service.error == "" and service.guide_error == ""
    cbs = next(c for c in service.channels() if c["number"] == "7.1")
    assert cbs["affiliate"] == "CBS"
    assert cbs["now"]["start"] <= recorded()["recorded_at"] < cbs["now"]["stop"]
    assert cbs["next"]["start"] == cbs["now"]["stop"]
    assert "stream" not in cbs
    assert service.channel("antenna:7.1")["stream"].endswith("/auto/v7.1")
    networks = service.networks()
    # the lowest number that plays on any TV: ABC 4.1 over its ATSC 3.0 104.1; FOX 13.1 over 22.2
    assert networks["ABC"] == "4.1" and networks["FOX"] == "13.1" and networks["CBS"] == "7.1"
    # DeviceAuth went to the guide, and is nowhere in what is kept or shown
    assert fake.guide_keys == [KEY]
    for text in (json.dumps(service.view(streams=True)), json.dumps(service.config.to_public()),
                 json.dumps(service.config.get().__dict__)):
        assert KEY not in text
    assert not any(KEY in p.read_text() for p in tmp_path.rglob("*") if p.is_file())


def test_with_no_guide_the_channels_show_by_name(tmp_path) -> None:
    fake = FakeHdhomerun()
    fake.guide_down = True
    service = _service(tmp_path, fake)
    asyncio.run(service.refresh())
    assert service.error == ""
    assert service.guide_error == "HDHomeRun's guide is not answering"
    assert KEY not in service.guide_error
    assert [c["now"] for c in service.channels()] == [None] * 10
    assert service.channels()[0]["name"] == "KAAA"
    # turned off: the guide is never asked
    fake2 = FakeHdhomerun()
    off = _service(tmp_path / "off", fake2, guide_on=False)
    asyncio.run(off.refresh())
    assert fake2.guide_keys == [] and len(off.channels()) == 10


def test_a_tuner_that_stops_answering_keeps_the_last_channels(tmp_path) -> None:
    fake = FakeHdhomerun()
    service = _service(tmp_path, fake)
    asyncio.run(service.refresh())
    fake.down = True
    asyncio.run(service.refresh())
    assert service.error == "The tuner is not answering"
    assert len(service.channels()) == 10
    assert service.next_wait() < 120


def test_a_game_finds_its_antenna_channel(tmp_path) -> None:
    service = _service(tmp_path, FakeHdhomerun())
    asyncio.run(service.refresh())
    game = {"network": "CBS", "broadcasts": [{"name": "CBS", "type": "tv", "market": "national"}]}
    assert service.channel_for_game(game) == {"id": "antenna:7.1", "number": "7.1", "name": "KCCC"}
    # a local station by its call sign; a streaming service is never on the antenna
    assert service.channel_for_game({"network": "KBBB 5", "broadcasts": []})["number"] == "5.1"
    assert service.channel_for_game({"network": "ESPN+", "broadcasts": [
        {"name": "ESPN+", "type": "streaming"}]}) is None
    assert service.channel_for_game({"network": "ESPN", "broadcasts": [
        {"name": "ESPN", "type": "tv"}, {"name": "Fox", "type": "tv"}]})["number"] == "13.1"
    # the admin's own pick over the guide's, and "not on the antenna"
    service.config.set_options(networks={"CBS": "22.2", "FOX": ""})
    assert service.channel_for_game({"network": "CBS"})["number"] == "22.2"
    assert service.channel_for_game({"network": "FOX"}) is None
    # a pick of a channel the tuner no longer has falls back to none
    service.config.set_options(networks={"CBS": "99.9"})
    assert service.channel_for_game({"network": "CBS"}) is None


def test_reconnecting_keeps_the_admins_choices(tmp_path) -> None:
    config = HdhrConfigStore(JsonStore(tmp_path).collection("config"))
    config.save(ADDRESS, recorded()["discover"])
    config.set_options(guide=False, networks={"CBS": "7.1"})
    again = config.save(ADDRESS, recorded()["discover"])
    assert again.guide is False and again.networks == {"CBS": "7.1"}
    assert again.tuner_count == 4 and again.model == "HDFX-4K"
    assert "DeviceAuth" not in json.dumps(config.to_public())
