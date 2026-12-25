"""HDHomeRun end to end (#314): connecting a tuner, finding one, testing it,
the networks for sports, both Live TV groups on the screens and the TVs, and
putting an antenna channel on a TV. The tuner and SiliconDust's guide are a
stand-in answering what a real FLEX 4K answered (doubles/fake_hdhomerun.py)."""

from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from homeframe.hdhomerun.client import HdhrClient
from homeframe.hdhomerun.service import hdhomerun_of
from homeframe.tunarr.client import TunarrClient
from homeframe.tunarr.service import tunarr_of
from homeframe.tv import server, tv_api
from homeframe.tv import store as tv_store
from homeframe.tv.tv_api import token_hash
from tests.conftest import AdminClient, without_session
from tests.doubles.fake_hdhomerun import ADDRESS, FakeHdhomerun, recorded
from tests.doubles.fake_tunarr import FakeTunarr
from tests.doubles.fake_tunarr import recorded as tunarr_recorded

KEY = recorded()["discover"]["DeviceAuth"]


@pytest.fixture(autouse=True)
def tv_data(tmp_path, monkeypatch):
    monkeypatch.setenv("HOMEFRAME_TV_DATA", str(tmp_path / "tv"))
    monkeypatch.setenv("HOMEFRAME_TV_BUNDLED", str(tmp_path / "bundled"))
    (tmp_path / "bundled").mkdir()


@pytest.fixture
def fake(app, monkeypatch) -> FakeHdhomerun:
    stand_in = FakeHdhomerun()
    service = hdhomerun_of(app.state.ctx)
    service.client = HdhrClient(service.config.url, transport=stand_in.transport())
    at = recorded()["recorded_at"] / 1000
    monkeypatch.setattr(service, "_clock", lambda: at)
    monkeypatch.setattr(tv_api, "antenna", service)
    monkeypatch.setattr(tv_api, "live_tv", tunarr_of(app.state.ctx))
    return stand_in


@pytest.fixture
def tunarr(app, monkeypatch) -> FakeTunarr:
    stand_in = FakeTunarr()
    service = tunarr_of(app.state.ctx)
    service.client = TunarrClient(service.config.url, transport=stand_in.transport())
    at = tunarr_recorded()["recorded_at"] / 1000
    monkeypatch.setattr(service, "_clock", lambda: at)
    return stand_in


def connect(client: AdminClient, address: str = "192.0.2.20"):
    return client.put("/api/hdhomerun/config", json={"base_url": address})


def test_off_until_connected(admin_client: AdminClient, fake) -> None:
    body = admin_client.get("/api/hdhomerun/config").json()
    assert body["configured"] is False and body["channels"] == []
    assert admin_client.get("/api/live-tv/channels").json() == {
        "configured": False, "groups": [], "now": pytest.approx(time.time() * 1000, abs=60_000)}


def test_connecting_asks_the_tuner_and_never_keeps_its_key(admin_client: AdminClient, fake) -> None:
    saved = connect(admin_client)
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["configured"] is True and body["base_url"] == ADDRESS
    assert (body["model"], body["tuner_count"], body["firmware"]) == ("HDFX-4K", 4, "20261224")
    assert len(body["channels"]) == 10
    cbs = {"network": "CBS", "number": "7.1", "from_guide": True, "picked": False}
    assert cbs in body["network_channels"]
    assert fake.asked[0] == "192.0.2.20/discover.json"
    assert KEY not in saved.text
    assert KEY not in json.dumps(admin_client.get("/api/hdhomerun/config").json())


def test_an_address_that_is_not_a_tuner_never_saves(admin_client: AdminClient, fake) -> None:
    fake.down = True
    down = connect(admin_client)
    assert down.status_code == 502 and "not answering" in down.json()["detail"]
    fake.down, fake.not_tuner = False, True
    other = connect(admin_client)
    assert other.status_code == 502 and "not as an HDHomeRun" in other.json()["detail"]
    assert connect(admin_client, "ftp://tuner.test").status_code == 422
    assert admin_client.get("/api/hdhomerun/config").json()["configured"] is False


def test_find_offers_each_tuner_once_checked(admin_client: AdminClient, fake) -> None:
    found = admin_client.post("/api/hdhomerun/find").json()
    # SiliconDust's finder named it; hdhomerun.local did not answer
    assert found == {"tuners": [{"base_url": ADDRESS, "name": "HDHomeRun FLEX 4K",
                                 "model": "HDFX-4K", "tuner_count": 4}]}


def test_test_says_tuners_free_channels_and_the_guide(admin_client: AdminClient, fake) -> None:
    assert admin_client.post("/api/hdhomerun/test").status_code == 404
    connect(admin_client)
    fake.busy = 1
    result = admin_client.post("/api/hdhomerun/test").json()
    assert result == {"ok": True, "model": "HDFX-4K", "tuner_count": 4, "free_tuners": 3,
                      "channels": 10, "drm_skipped": 1, "guide": "ok"}
    fake.guide_down = True
    failing = admin_client.post("/api/hdhomerun/test").json()
    assert failing["guide"] == "failed" and KEY not in json.dumps(failing)
    fake.down = True
    assert admin_client.post("/api/hdhomerun/test").json() == {
        "ok": False, "error": "The tuner is not answering"}


def test_options_turn_the_guide_off_and_pick_networks(admin_client: AdminClient, fake) -> None:
    connect(admin_client)
    off = admin_client.put("/api/hdhomerun/options", json={"guide": False}).json()
    assert off["guide"] is False
    picked = admin_client.put("/api/hdhomerun/options", json={"networks": {"CBS": "22.2"}}).json()
    row = next(r for r in picked["network_channels"] if r["network"] == "CBS")
    assert row == {"network": "CBS", "number": "22.2", "from_guide": False, "picked": True}
    with without_session(admin_client) as anon:
        assert anon.get("/api/hdhomerun/config").status_code == 401
        assert anon.put("/api/hdhomerun/options", json={"guide": True}).status_code in (401, 403)


def test_screens_read_both_groups_antenna_first(admin_client: AdminClient, fake, tunarr) -> None:
    connect(admin_client)
    admin_client.put("/api/tunarr/config", json={"base_url": "tunarr.test:8000"})
    body = admin_client.get("/api/live-tv/channels").json()
    assert body["configured"] is True
    assert [g["id"] for g in body["groups"]] == ["antenna", "tunarr"]
    antenna, house = body["groups"]
    assert antenna["channels"][0]["source"] == "antenna"
    assert house["channels"][0]["source"] == "tunarr"
    assert antenna["channels"][3]["now"]["title"]
    # a screen gets no stream or source addresses
    assert "192.0.2.20" not in json.dumps(body) and "tunarr.test" not in json.dumps(body)
    with without_session(admin_client) as anon:
        assert anon.get("/api/live-tv/channels").status_code == 401


def test_the_antenna_works_on_its_own(admin_client: AdminClient, fake) -> None:
    connect(admin_client)
    body = admin_client.get("/api/live-tv/channels").json()
    assert [g["id"] for g in body["groups"]] == ["antenna"]


def _tv(tv_id: str = "den", token: str = "tv-secret") -> dict[str, str]:
    tv_store.x(
        "insert into tvs (id, room, name, token_hash, config, created, app_version) "
        "values (?,?,?,?,?,?,?)",
        tv_id, tv_id, "Den TV", token_hash(token), json.dumps({}), time.time(), "1.0",
    )
    return {"x-device-token": token}


def test_a_tv_gets_both_groups_and_plays_straight_from_the_tuner(
    admin_client: AdminClient, fake, tunarr
) -> None:
    connect(admin_client)
    admin_client.put("/api/tunarr/config", json={"base_url": "tunarr.test:8000"})
    headers = _tv()
    tv = TestClient(server.create_tv_app())
    body = tv.get("/api/tv/live", headers=headers).json()
    # a TV app from before the antenna reads Tunarr's channels where it always did
    assert body["configured"] is True and body["channels"][0]["stream"].endswith(".m3u8")
    antenna = body["groups"][0]
    assert antenna["id"] == "antenna" and antenna["guide_error"] == ""
    seven = next(c for c in antenna["channels"] if c["number"] == "7.1")
    assert seven["stream"] == "http://192.0.2.20:5004/auto/v7.1"
    assert (seven["video"], seven["audio"], seven["hd"]) == ("MPEG2", "AC3", True)
    assert body["groups"][1]["id"] == "tunarr"
    assert KEY not in json.dumps(body)


def test_a_tv_with_only_the_antenna(admin_client: AdminClient, fake) -> None:
    connect(admin_client)
    tv = TestClient(server.create_tv_app())
    body = tv.get("/api/tv/live", headers=_tv()).json()
    assert body["configured"] is False and body["channels"] == []
    assert [g["id"] for g in body["groups"]] == ["antenna"]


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


def test_a_screen_puts_an_antenna_channel_on_a_tv(
    admin_client: AdminClient, fake, monkeypatch
) -> None:
    connect(admin_client)
    link = FakeLink()
    monkeypatch.setattr(admin_client.raw.app.state.ctx.watch, "_tvs", link)
    done = admin_client.post(
        "/api/live-tv/watch", json={"target": "Den TV", "channel": "antenna:7.1"})
    assert done.status_code == 200, done.text
    assert done.json()["ok"] is True
    assert link.sent == [("den", "play_live", {
        "channel": "antenna:7.1", "name": "KCCC", "source": "antenna", "number": "7.1",
        "stream": "http://192.0.2.20:5004/auto/v7.1"})]
    assert admin_client.post("/api/live-tv/watch", json={
        "target": "Den TV", "channel": "antenna:107.1"}).status_code == 404
    assert admin_client.post("/api/live-tv/watch", json={
        "target": "Attic", "channel": "antenna:7.1"}).status_code == 404


def test_a_sports_card_says_the_antenna_channel(
    admin_client: AdminClient, fake, monkeypatch
) -> None:
    from homeframe.api import sports as sports_api
    from homeframe.sports.service import sports_of

    connect(admin_client)
    service = sports_of(admin_client.raw.app.state.ctx)
    game = {"state": "pre", "network": "CBS",
            "broadcasts": [{"name": "CBS", "type": "tv", "market": "national"}]}
    view = {"teams": [{"key": "nfl-17", "show": "next", "game": game}],
            "live": False, "ask_again": 300}

    async def fake_view():
        return view

    monkeypatch.setattr(service, "view", fake_view)
    monkeypatch.setattr(sports_api, "_on", lambda ctx: True)
    body = admin_client.get("/api/sports").json()
    assert body["teams"][0]["game"]["antenna"] == {
        "id": "antenna:7.1", "number": "7.1", "name": "KCCC"}
    assert "antenna" not in game  # the poller's own view is left as it is
