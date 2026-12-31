"""A TV reads a signed-in Frigate through the server (tv/frigate_proxy.py)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from homeframe.tv import defaults, server
from tests.integration.test_tv import _new_tv


@pytest.fixture(autouse=True)
def tv_data(tmp_path, monkeypatch):
    monkeypatch.setenv("HOMEFRAME_TV_DATA", str(tmp_path / "tv"))
    monkeypatch.setenv("HOMEFRAME_TV_BUNDLED", str(tmp_path / "bundled"))
    (tmp_path / "bundled").mkdir()


class Frigate:
    NAMES = ("porch", "garden")

    def cached_cameras(self):
        return [SimpleNamespace(name=n, enabled=True) for n in self.NAMES]

    async def camera(self, name):
        return SimpleNamespace(default_stream=f"{name}_main") if name in self.NAMES else None

    async def snapshot(self, camera, *, height=None):
        return b"jpeg-of-" + camera.encode(), "image/jpeg"

    async def events(self, *, limit=20):
        return [{"camera": "porch", "label": "person", "start_time": 1.0},
                {"camera": "garden", "label": "cat", "start_time": 2.0}][:limit]


def _signed_in(admin_client, monkeypatch, cameras=("porch", "garden")):
    token = _new_tv(admin_client, "lounge")
    r = admin_client.put("/api/tv-hub/tvs/lounge/config",
                         json={"cameras_mode": "chosen", "cameras": list(cameras)})
    assert r.status_code == 200, r.text
    monkeypatch.setattr(defaults, "_frigate", Frigate())
    monkeypatch.setattr(defaults, "_frigate_config",
                        SimpleNamespace(get=lambda: SimpleNamespace(base_url="http://nvr")))
    return TestClient(server.create_tv_app()), {"x-device-token": token}


def test_a_tv_with_its_token_gets_snapshots_and_events(admin_client, monkeypatch):
    tv, key = _signed_in(admin_client, monkeypatch)
    assert tv.get("/api/tv/frigate/porch/latest.webp").status_code == 401
    r = tv.get("/api/tv/frigate/porch/latest.webp?h=360", headers=key)
    assert r.status_code == 200 and r.content == b"jpeg-of-porch"
    events = tv.get("/api/tv/frigate/events?limit=60", headers=key)
    assert [e["camera"] for e in events.json()] == ["porch", "garden"]


def test_events_are_only_of_the_cameras_the_tv_shows(admin_client, monkeypatch):
    tv, key = _signed_in(admin_client, monkeypatch, cameras=["porch"])
    events = tv.get("/api/tv/frigate/events", headers=key).json()
    assert [e["camera"] for e in events] == ["porch"]


def test_a_still_is_only_of_a_camera_frigate_has(admin_client, monkeypatch):
    tv, key = _signed_in(admin_client, monkeypatch, cameras=["porch"])
    # One outside its grid is fine (a doorbell's pop-up, "show the garden camera")...
    assert tv.get("/api/tv/frigate/garden/latest.webp", headers=key).status_code == 200
    # ...a name Frigate does not have is not passed on.
    assert tv.get("/api/tv/frigate/nowhere/latest.webp", headers=key).status_code == 404


def test_without_frigate_it_says_cameras_need_frigate(admin_client, monkeypatch):
    token = _new_tv(admin_client, "lounge")
    monkeypatch.setattr(defaults, "_frigate_config", SimpleNamespace(get=lambda: None))
    tv = TestClient(server.create_tv_app())
    r = tv.get("/api/tv/frigate/events", headers={"x-device-token": token})
    assert r.status_code == 404 and "Cameras need Frigate" in r.text


def test_the_rtsp_port_is_kept_and_reported(admin_client, app):
    config = app.state.ctx.frigate_config
    config.save("http://nvr.example:5000", rtsp_port=18554)
    config.save("http://nvr.example:5000", verified=True)  # a re-probe keeps it
    assert config.rtsp_port() == 18554
    assert config.to_public()["rtsp_port"] == 18554
    restream = app.state.ctx.frigate._restream_url("porch")  # noqa: SLF001
    assert restream == "rtsp://nvr.example:18554/porch"


# --- live video as HLS (an Apple TV) ---------------------------------------


class Hls:
    def __init__(self):
        self.asked: list[str] = []

    @staticmethod
    def available() -> bool:
        return True

    async def playlist(self, stream):
        from homeframe.frigate.hls import HlsBusy, HlsUnavailable

        self.asked.append(stream)
        if stream == "busy_main":
            raise HlsBusy("too many live streams at once")
        if stream == "dark_main":
            raise HlsUnavailable("stream 'dark_main' gave no picture")
        return '#EXTM3U\n#EXT-X-MAP:URI="live/init.mp4"\n#EXTINF:1.0,\nlive/seg00001.m4s\n'

    async def segment(self, stream, name):
        from homeframe.frigate.hls import HlsUnavailable

        if name == "seg00009.m4s":
            raise HlsUnavailable("no such segment")
        kind = "video/mp4" if name == "init.mp4" else "video/iso.segment"
        return f"{stream}:{name}".encode(), kind


class LiveFrigate(Frigate):
    def __init__(self):
        self.hls = Hls()

    def cached_cameras(self):
        return [SimpleNamespace(name=n, enabled=True) for n in ("porch", "garden", "busy", "dark")]

    async def camera(self, name):
        if name == "garden":  # Frigate has it, with no stream to restream
            return SimpleNamespace(default_stream=None)
        return SimpleNamespace(default_stream=f"{name}_main")


def _live(admin_client, monkeypatch, cameras):
    token = _new_tv(admin_client, "lounge")
    r = admin_client.put("/api/tv-hub/tvs/lounge/config",
                         json={"cameras_mode": "chosen", "cameras": cameras})
    assert r.status_code == 200, r.text
    frigate = LiveFrigate()
    monkeypatch.setattr(defaults, "_frigate", frigate)
    monkeypatch.setattr(defaults, "_frigate_config",
                        SimpleNamespace(get=lambda: SimpleNamespace(base_url="http://nvr")))
    return TestClient(server.create_tv_app()), {"x-device-token": token}, frigate


def test_a_tv_plays_a_camera_it_shows_as_hls(admin_client, monkeypatch):
    tv, key, frigate = _live(admin_client, monkeypatch, ["porch", "garden"])
    r = tv.get("/api/tv/frigate/porch/live.m3u8", headers=key)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.apple.mpegurl")
    assert "live/seg00001.m4s" in r.text and r.headers["cache-control"] == "no-store"
    assert frigate.hls.asked == ["porch_main"]
    init = tv.get("/api/tv/frigate/porch/live/init.mp4", headers=key)
    assert init.status_code == 200 and init.content == b"porch_main:init.mp4"
    assert init.headers["content-type"] == "video/mp4"
    segment = tv.get("/api/tv/frigate/porch/live/seg00001.m4s", headers=key)
    assert segment.content == b"porch_main:seg00001.m4s"
    assert tv.get("/api/tv/frigate/porch/live/seg00009.m4s", headers=key).status_code == 404
    # Nothing but the stream's own files.
    for name in ("live.m3u8", "seg1.ts", "init.mp4.bak"):
        assert tv.get(f"/api/tv/frigate/porch/live/{name}", headers=key).status_code == 404
    # The config says where: the Apple TV app plays it from there.
    cfg = tv.get("/api/tv/config", headers=key).json()["config"]
    assert cfg["camera_live_base"] == "/api/tv/frigate"


def test_live_video_is_only_for_the_tv_and_the_cameras_it_shows(admin_client, monkeypatch):
    tv, key, frigate = _live(admin_client, monkeypatch, ["porch", "garden"])
    assert tv.get("/api/tv/frigate/porch/live.m3u8").status_code == 401
    assert tv.get("/api/tv/frigate/porch/live/init.mp4").status_code == 401
    wrong = {"x-device-token": "not-a-token"}
    assert tv.get("/api/tv/frigate/porch/live.m3u8", headers=wrong).status_code == 401
    # A camera Frigate has that this TV was not given: not its stream, not its segments.
    assert tv.get("/api/tv/frigate/busy/live.m3u8", headers=key).status_code == 404
    assert tv.get("/api/tv/frigate/busy/live/init.mp4", headers=key).status_code == 404
    assert tv.get("/api/tv/frigate/nowhere/live.m3u8", headers=key).status_code == 404
    # One it shows that has no stream: said, so the TV keeps its stills.
    assert tv.get("/api/tv/frigate/garden/live.m3u8", headers=key).status_code == 404
    assert frigate.hls.asked == []


def test_a_stream_that_cannot_start_is_refused_not_hung(admin_client, monkeypatch):
    tv, key, _ = _live(admin_client, monkeypatch, ["busy", "dark"])
    assert tv.get("/api/tv/frigate/busy/live.m3u8", headers=key).status_code == 429
    r = tv.get("/api/tv/frigate/dark/live.m3u8", headers=key)
    assert r.status_code == 502 and "no picture" in r.text


def test_no_live_base_without_frigate_or_ffmpeg(admin_client, monkeypatch):
    token = _new_tv(admin_client, "lounge")
    tv = TestClient(server.create_tv_app())
    monkeypatch.setattr(defaults, "_frigate_config", SimpleNamespace(get=lambda: None))
    cfg = tv.get("/api/tv/config", headers={"x-device-token": token}).json()["config"]
    assert cfg["camera_live_base"] == ""
    frigate = LiveFrigate()
    frigate.hls.available = lambda: False
    monkeypatch.setattr(defaults, "_frigate", frigate)
    monkeypatch.setattr(defaults, "_frigate_config",
                        SimpleNamespace(get=lambda: SimpleNamespace(base_url="http://nvr")))
    assert defaults.live_base() == ""


class Profiles:
    """The house's profiles as the check reads them: the `guest` TV is refused the cameras."""

    def __init__(self, refused: str):
        self.refused = refused
        self.asked: list[tuple[str, list[str]]] = []

    def check_route(self, caller, categories, path):
        self.asked.append((caller, categories))
        return "cameras" if caller == self.refused and "cameras" in categories else None


def test_a_guest_tv_gets_no_stills_events_or_cameras(admin_client, monkeypatch):
    from homeframe.tv import tv_api
    from tests.integration.test_permissions_enforcement import assign

    tv, key = _signed_in(admin_client, monkeypatch)
    monkeypatch.setattr(tv_api, "permissions", admin_client.raw.app.state.ctx.permissions)
    normal = tv.get("/api/tv/config", headers=key).json()["config"]
    assert normal["cameras"] == ["porch", "garden"] and normal["camera_snapshot_base"]
    assert tv.get("/api/tv/frigate/porch/latest.webp", headers=key).status_code == 200

    assign(admin_client, screens={"tv:lounge": {"profile": "guest"}})
    assert tv.get("/api/tv/frigate/porch/latest.webp", headers=key).status_code == 403
    assert tv.get("/api/tv/frigate/events", headers=key).status_code == 403
    assert tv.get("/api/tv/frigate/porch/live.m3u8", headers=key).status_code == 403
    cfg = tv.get("/api/tv/config", headers=key).json()["config"]
    assert cfg["cameras"] == [] and cfg["camera_favorites"] == [] and cfg["camera_names"] == {}
    for base in ("camera_snapshot_base", "camera_stream_base", "camera_live_base"):
        assert cfg[base] == "", base

    # An Adult profile for the same TV: its cameras again.
    assign(admin_client, screens={"tv:lounge": {"profile": "adult"}})
    assert tv.get("/api/tv/frigate/porch/latest.webp", headers=key).status_code == 200
    assert tv.get("/api/tv/config", headers=key).json()["config"]["cameras"] == ["porch", "garden"]


def test_a_profile_without_the_cameras_gets_no_live_video(admin_client, monkeypatch):
    tv, key, frigate = _live(admin_client, monkeypatch, ["porch"])
    from homeframe.tv import tv_api

    monkeypatch.setattr(tv_api, "permissions", Profiles(refused="tv:lounge"))
    assert tv.get("/api/tv/frigate/porch/live.m3u8", headers=key).status_code == 403
    assert tv.get("/api/tv/frigate/porch/live/init.mp4", headers=key).status_code == 403
    assert tv_api.permissions.asked[0] == ("tv:lounge", ["cameras"])
    assert frigate.hls.asked == []
    # The same profile check lets an Adult TV through.
    monkeypatch.setattr(tv_api, "permissions", Profiles(refused="tv:someone-else"))
    assert tv.get("/api/tv/frigate/porch/live.m3u8", headers=key).status_code == 200


def test_the_upstream_is_built_from_frigates_stream_never_the_request(admin_client, monkeypatch):
    tv, key, frigate = _live(admin_client, monkeypatch, ["porch"])
    # Whatever the request says, only a camera this TV shows reaches the restreams,
    # and then only as Frigate's own stream name for it.
    for path in ("porch%2F..%2Fadmin/live.m3u8", "..%2Fporch/live.m3u8", "porch%3Fx=1/live.m3u8",
                 "rtsp:%2F%2Felsewhere/live.m3u8", "porch/live/..%2F..%2Fetc%2Fpasswd",
                 "porch/live/seg00001.m4s%3Fx"):
        assert tv.get(f"/api/tv/frigate/{path}", headers=key).status_code in (404, 405), path
    assert frigate.hls.asked == []


def test_without_frigate_a_tv_gets_a_home_assistant_cameras_still(admin_client, monkeypatch):
    """A doorbell's camera from Home Assistant (no Frigate, ha/cameras.py): its
    still through this server, with the server's Home Assistant token."""
    from homeframe.ha.cameras import HACameraError

    asked: list[tuple[str, int | None]] = []

    class HACameras:
        async def still_taken(self, entity_id, height=None):
            asked.append((entity_id, height))
            if entity_id != "camera.front_door":
                raise HACameraError("Unknown camera", 404)
            return b"jpeg-of-the-door", "image/jpeg", 1767225600.7

    token = _new_tv(admin_client, "lounge")
    monkeypatch.setattr(defaults, "_frigate_config", SimpleNamespace(get=lambda: None))
    monkeypatch.setattr(defaults, "_ha_cameras", HACameras())
    tv = TestClient(server.create_tv_app())
    assert tv.get("/api/tv/frigate/camera.front_door/latest.webp").status_code == 401
    r = tv.get("/api/tv/frigate/camera.front_door/latest.webp?h=720",
               headers={"x-device-token": token})
    assert r.status_code == 200 and r.content == b"jpeg-of-the-door"
    # When it was taken, for "from 2 hours ago" (#382): the picture's answer is unchanged.
    assert r.headers["x-picture-taken"] == "1767225600"
    assert r.headers["content-type"] == "image/jpeg"
    assert tv.get("/api/tv/frigate/camera.garage/latest.webp",
                  headers={"x-device-token": token}).status_code == 404
    assert asked == [("camera.front_door", 720), ("camera.garage", None)]


class HALive:
    """Home Assistant's cameras as the TV routes read them (ha/cameras.py)."""

    def __init__(self):
        self.asked: list[tuple] = []

    async def cameras(self):
        return [SimpleNamespace(entity_id=e, name=n) for e, n in
                (("camera.front_door", "Front door"), ("camera.garage", "Garage"))]

    def cached(self):
        return []

    async def relay_playlist(self, entity_id, prefix, query=None):
        self.asked.append(("playlist", entity_id, prefix, query))
        return f'#EXTM3U\n#EXT-X-MAP:URI="{prefix}init.mp4"\n'

    async def relay_piece(self, entity_id, name):
        from homeframe.ha.cameras import HACameraError

        self.asked.append(("piece", entity_id, name))
        if name == "9.m4s":
            raise HACameraError("Home Assistant's video did not answer", 502)
        return b"piece-" + name.encode(), "video/mp4"


def test_without_frigate_a_tv_shows_and_plays_home_assistants_cameras(admin_client, monkeypatch):
    token = _new_tv(admin_client, "lounge")
    ha = HALive()
    monkeypatch.setattr(defaults, "_frigate_config", SimpleNamespace(get=lambda: None))
    monkeypatch.setattr(defaults, "_ha_cameras", ha)
    tv = TestClient(server.create_tv_app())
    key = {"x-device-token": token}
    cfg = tv.get("/api/tv/config", headers=key).json()["config"]
    # Its grid: Home Assistant's cameras, by their entity ids and Home Assistant's words.
    assert cfg["cameras"] == ["camera.front_door", "camera.garage"]
    assert tv.get("/api/tv/frigate/camera.front_door/live.m3u8").status_code == 401
    r = tv.get("/api/tv/frigate/camera.front_door/live.m3u8?_HLS_msn=4&_HLS_part=2", headers=key)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.apple.mpegurl")
    assert 'URI="live/init.mp4"' in r.text and r.headers["cache-control"] == "no-store"
    assert ha.asked[0] == ("playlist", "camera.front_door", "live/",
                           {"_HLS_msn": "4", "_HLS_part": "2"})
    piece = tv.get("/api/tv/frigate/camera.front_door/live/4.2.m4s", headers=key)
    assert piece.status_code == 200 and piece.content == b"piece-4.2.m4s"
    assert piece.headers["content-type"] == "video/mp4"
    assert tv.get("/api/tv/frigate/camera.front_door/live/9.m4s", headers=key).status_code == 502
    # Nothing but the stream's own pieces, and only of the cameras it shows.
    asked = len(ha.asked)
    for path in ("camera.front_door/live/playlist.m3u8", "camera.front_door/live/x.ts",
                 "camera.attic/live.m3u8", "camera.attic/live/init.mp4"):
        assert tv.get(f"/api/tv/frigate/{path}", headers=key).status_code == 404, path
    assert len(ha.asked) == asked


def test_a_tv_that_chose_cameras_plays_only_those_of_home_assistants(admin_client, monkeypatch):
    token = _new_tv(admin_client, "lounge")
    r = admin_client.put("/api/tv-hub/tvs/lounge/config",
                         json={"cameras_mode": "chosen", "cameras": ["camera.garage"]})
    assert r.status_code == 200, r.text
    monkeypatch.setattr(defaults, "_frigate_config", SimpleNamespace(get=lambda: None))
    monkeypatch.setattr(defaults, "_ha_cameras", HALive())
    tv = TestClient(server.create_tv_app())
    key = {"x-device-token": token}
    assert tv.get("/api/tv/config", headers=key).json()["config"]["cameras"] == ["camera.garage"]
    assert tv.get("/api/tv/frigate/camera.garage/live.m3u8", headers=key).status_code == 200
    assert tv.get("/api/tv/frigate/camera.front_door/live.m3u8", headers=key).status_code == 404


def test_with_frigate_a_home_assistant_cameras_alert_plays_live(admin_client, monkeypatch):
    # #397: a house with Frigate, whose TVs choose among Frigate's cameras; a Home
    # Assistant camera reaches one only by an alert (its still it already had), and its
    # live video was refused as "not shown". It plays now, as its still does.
    tv, key = _signed_in(admin_client, monkeypatch, cameras=["porch"])
    ha = HALive()
    monkeypatch.setattr(defaults, "_ha_cameras", ha)
    r = tv.get("/api/tv/frigate/camera.front_door/live.m3u8", headers=key)
    assert r.status_code == 200 and 'URI="live/init.mp4"' in r.text
    assert tv.get("/api/tv/frigate/camera.front_door/live/4.2.m4s", headers=key).status_code == 200
    assert tv.get("/api/tv/frigate/camera.front_door/live.m3u8").status_code == 401
    assert [a[:2] for a in ha.asked] == [("playlist", "camera.front_door"),
                                         ("piece", "camera.front_door")]
