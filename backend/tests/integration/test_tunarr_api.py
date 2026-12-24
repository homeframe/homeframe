"""Tunarr end to end (#310): connecting it, the screens' channels, the TVs'
Live TV row, and putting a channel on a TV. Tunarr is a stand-in answering
what a real one answered (doubles/fake_tunarr.py)."""

from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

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


def test_off_until_connected(admin_client: AdminClient, fake) -> None:
    assert admin_client.get("/api/tunarr/config").json() == {
        "configured": False, "base_url": "", "version": ""}
    assert admin_client.get("/api/tunarr/channels").json()["channels"] == []


def test_connecting_asks_tunarr_for_its_version(admin_client: AdminClient, fake) -> None:
    saved = connect(admin_client)
    assert saved.status_code == 200, saved.text
    assert saved.json() == {"configured": True, "base_url": "http://tunarr.test:8000",
                            "version": "2026.12.1", "channels": 4}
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


def test_a_tv_gets_the_channels_with_their_streams(admin_client: AdminClient, fake) -> None:
    connect(admin_client)
    headers = _tv()
    tv = TestClient(server.create_tv_app())
    assert tv.get("/api/tv/live").status_code == 401
    body = tv.get("/api/tv/live", headers=headers).json()
    first = body["channels"][0]
    assert first["stream"] == f"http://tunarr.test:8000/stream/channels/{first['id']}.m3u8"
    assert first["next"]["subtitle"] == "Lost and Found"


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
