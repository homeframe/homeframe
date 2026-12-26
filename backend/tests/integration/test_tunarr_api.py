"""Tunarr end to end (#310): connecting it, the screens' channels, the TVs'
Live TV row, and putting a channel on a TV. Tunarr is a stand-in answering
what a real one answered (doubles/fake_tunarr.py)."""

from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from homeframe.tunarr import sound
from homeframe.tunarr.client import TunarrClient
from homeframe.tunarr.service import tunarr_of
from homeframe.tv import server, tv_api
from homeframe.tv import store as tv_store
from homeframe.tv.tv_api import token_hash
from tests.conftest import AdminClient, without_session
from tests.doubles.fake_tunarr import FakeTunarr, recorded


@pytest.fixture(autouse=True)
def tv_data(tmp_path, monkeypatch):
    monkeypatch.setenv("HOMEFRAME_TV_DATA", str(tmp_path / "tv"))
    monkeypatch.setenv("HOMEFRAME_TV_BUNDLED", str(tmp_path / "bundled"))
    (tmp_path / "bundled").mkdir()


@pytest.fixture
def fake(app, monkeypatch) -> FakeTunarr:
    stand_in = FakeTunarr()
    service = tunarr_of(app.state.ctx)
    service.client = TunarrClient(service.config.url, transport=stand_in.transport())
    at = recorded()["recorded_at"] / 1000
    monkeypatch.setattr(service, "_clock", lambda: at)
    monkeypatch.setattr(tv_api, "live_tv", service)
    return stand_in


def connect(client: AdminClient):
    return client.put("/api/tunarr/config", json={"base_url": "tunarr.test:8000"})


@pytest.fixture
def ffmpeg(monkeypatch):
    """This server can convert sound, whatever the test machine has installed."""
    monkeypatch.setattr(sound, "available", lambda: True)


def test_off_until_connected(admin_client: AdminClient, fake) -> None:
    current = admin_client.get("/api/tunarr/config").json()
    current.pop("sound_available")
    assert current == {"configured": False, "base_url": "", "version": "", "convert_sound": True}
    assert admin_client.get("/api/tunarr/channels").json()["channels"] == []


def test_connecting_asks_tunarr_for_its_version(admin_client: AdminClient, fake) -> None:
    saved = connect(admin_client)
    assert saved.status_code == 200, saved.text
    assert {k: v for k, v in saved.json().items() if k != "sound_available"} == {
        "configured": True, "base_url": "http://tunarr.test:8000", "version": "2026.12.1",
        "convert_sound": True, "channels": 4}
    assert fake.asked[0] == "/api/version"


def test_an_address_that_is_not_tunarr_never_saves(admin_client: AdminClient, fake) -> None:
    fake.down = True
    down = connect(admin_client)
    assert down.status_code == 502
    assert "not answering" in down.json()["detail"]
    fake.down, fake.not_tunarr = False, True
    other = connect(admin_client)
    assert other.status_code == 502
    assert "not as Tunarr" in other.json()["detail"]
    bad = admin_client.put("/api/tunarr/config", json={"base_url": "ftp://tunarr.test"})
    assert bad.status_code == 422
    assert admin_client.get("/api/tunarr/config").json()["configured"] is False


def test_a_screen_reads_the_channels_without_the_address(admin_client: AdminClient, fake) -> None:
    connect(admin_client)
    body = admin_client.get("/api/tunarr/channels").json()
    assert [c["name"] for c in body["channels"]] == [
        "Harbor Lights", "Saturday Matinee", "Night Owl Theater", "Comet TV"]
    assert body["channels"][0]["now"]["title"] == "The Lighthouse Keepers"
    assert "tunarr.test" not in json.dumps(body)
    with without_session(admin_client) as anon:
        assert anon.get("/api/tunarr/channels").status_code == 401
        assert anon.get("/api/tunarr/config").status_code == 401


def test_disconnecting_empties_the_row(admin_client: AdminClient, fake) -> None:
    connect(admin_client)
    assert admin_client.delete("/api/tunarr/config").json()["configured"] is False
    assert admin_client.get("/api/tunarr/channels").json()["channels"] == []


def _tv(tv_id: str = "den", token: str = "tv-secret") -> dict[str, str]:
    tv_store.x(
        "insert into tvs (id, room, name, token_hash, config, created, app_version) "
        "values (?,?,?,?,?,?,?)",
        tv_id, tv_id, "Den TV", token_hash(token), json.dumps({}), time.time(), "1.0",
    )
    return {"x-device-token": token}


def test_a_tv_gets_the_channels_with_their_streams(
    admin_client: AdminClient, fake, ffmpeg
) -> None:
    """Sound conversion is on by default: each channel plays through this server."""
    connect(admin_client)
    headers = _tv()
    tv = TestClient(server.create_tv_app())
    assert tv.get("/api/tv/live").status_code == 401
    body = tv.get("/api/tv/live", headers=headers).json()
    first = body["channels"][0]
    assert first["stream"] == (
        f"http://testserver/api/tv/live/sound/{first['id']}.m3u8?t=tv-secret")
    assert first["next"]["subtitle"] == "Lost and Found"
    tunarr = next(g for g in body["groups"] if g["id"] == "tunarr")
    assert tunarr["channels"][0]["stream"] == first["stream"]
    grid = tv.get("/api/tv/live/guide", headers=headers).json()
    assert grid["channels"][0]["stream"] == first["stream"]


def test_turned_off_a_tv_plays_straight_from_tunarr(
    admin_client: AdminClient, fake, ffmpeg
) -> None:
    connect(admin_client)
    off = admin_client.put("/api/tunarr/options", json={"convert_sound": False})
    assert off.status_code == 200 and off.json()["convert_sound"] is False
    # connecting again keeps the choice
    connect(admin_client)
    assert admin_client.get("/api/tunarr/config").json()["convert_sound"] is False
    headers = _tv()
    tv = TestClient(server.create_tv_app(), follow_redirects=False)
    first = tv.get("/api/tv/live", headers=headers).json()["channels"][0]
    assert first["stream"] == f"http://tunarr.test:8000/stream/channels/{first['id']}.m3u8"
    # a TV that read the channels before it was turned off is sent to Tunarr
    stale = tv.get(f"/api/tv/live/sound/{first['id']}.m3u8?t=tv-secret")
    assert stale.status_code == 307 and stale.headers["location"] == first["stream"]


def test_without_ffmpeg_a_tv_plays_straight_from_tunarr(
    admin_client: AdminClient, fake, monkeypatch
) -> None:
    monkeypatch.setattr(sound, "available", lambda: False)
    connect(admin_client)
    assert admin_client.get("/api/tunarr/config").json()["sound_available"] is False
    tv = TestClient(server.create_tv_app())
    first = tv.get("/api/tv/live", headers=_tv()).json()["channels"][0]
    assert first["stream"].startswith("http://tunarr.test:8000/stream/channels/")


def test_options_need_tunarr_and_an_admin(admin_client: AdminClient, fake) -> None:
    assert admin_client.put("/api/tunarr/options", json={"convert_sound": False}).status_code == 404
    with without_session(admin_client) as anon:
        assert anon.put("/api/tunarr/options", json={"convert_sound": False}).status_code in (
            401, 403)


def test_the_playlist_points_every_program_back_here(
    admin_client: AdminClient, fake, ffmpeg
) -> None:
    connect(admin_client)
    headers = _tv()
    tv = TestClient(server.create_tv_app())
    channel = tv.get("/api/tv/live", headers=headers).json()["channels"][0]["id"]
    assert tv.get(f"/api/tv/live/sound/{channel}.m3u8").status_code == 401
    assert tv.get("/api/tv/live/sound/nope.m3u8?t=tv-secret").status_code == 404
    got = tv.get(f"/api/tv/live/sound/{channel}.m3u8?t=tv-secret")
    assert got.status_code == 200
    assert got.headers["content-type"].startswith("application/vnd.apple.mpegurl")
    lines = got.text.splitlines()
    assert lines[:6] == ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:10",
                         "#EXT-X-MEDIA-SEQUENCE:3", "#EXT-X-DISCONTINUITY", "#EXTINF:1631.368"]
    src = f"%2Fstream.ts%3Fchannel%3D{channel}%26index%3D3%26mode%3Dhls_direct"
    assert lines[6] == f"/api/tv/live/sound/{channel}/segment.ts?src={src}&t=tv-secret"
    assert "tunarr.test" not in got.text
    assert f"/stream/channels/{channel}.m3u8" in fake.asked


def test_a_segment_is_converted_or_sent_to_tunarr_when_full(
    admin_client: AdminClient, fake, ffmpeg, monkeypatch
) -> None:
    connect(admin_client)
    headers = _tv()
    tv = TestClient(server.create_tv_app(), follow_redirects=False)
    channel = tv.get("/api/tv/live", headers=headers).json()["channels"][0]["id"]
    segment = f"/api/tv/live/sound/{channel}/segment.ts"
    src = f"/stream.ts?channel={channel}&index=3&mode=hls_direct"
    assert tv.get(segment, params={"src": src}).status_code == 401
    for bad in ("http://elsewhere.test/x.ts", "//elsewhere.test/x.ts", "", "stream.ts"):
        assert tv.get(segment, params={"src": bad, "t": "tv-secret"}).status_code == 400, bad
    opened: list[str] = []

    class Full:
        async def open(self, source, *, channel=""):
            opened.append(source)
            raise sound.ConversionsFull

    monkeypatch.setattr(sound, "CONVERTER", Full())
    full = tv.get(segment, params={"src": src, "t": "tv-secret"})
    # every slot taken: Tunarr's own segment, sound as it is, rather than nothing
    assert full.status_code == 307
    assert full.headers["location"] == f"http://tunarr.test:8000{src}"
    # ffmpeg is only ever pointed at Tunarr's own address
    assert opened == [f"http://tunarr.test:8000{src}"]


class FakeLink:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, dict]] = []

    def known(self):
        return [{"id": "den", "name": "Den TV", "room": "den"}]

    def online(self, tv_id):
        return True

    async def wake(self, tv_id):
        return None

    async def play(self, tv_id, data):
        return True

    async def command(self, tv_id, action, data):
        self.sent.append((tv_id, action, data))
        return True


def test_a_screen_puts_a_channel_on_a_tv(admin_client: AdminClient, fake, monkeypatch) -> None:
    connect(admin_client)
    link = FakeLink()
    monkeypatch.setattr(admin_client.raw.app.state.ctx.watch, "_tvs", link)
    channel = admin_client.get("/api/tunarr/channels").json()["channels"][1]
    done = admin_client.post(
        "/api/tunarr/watch", json={"target": "Den TV", "channel": channel["id"]})
    assert done.status_code == 200, done.text
    assert done.json()["ok"] is True
    assert link.sent == [
        ("den", "play_live", {"channel": channel["id"], "name": "Saturday Matinee"})]
    gone = admin_client.post("/api/tunarr/watch", json={"target": "Den TV", "channel": "nope"})
    assert gone.status_code == 404
    nowhere = admin_client.post(
        "/api/tunarr/watch", json={"target": "Attic", "channel": channel["id"]})
    assert nowhere.status_code == 404
