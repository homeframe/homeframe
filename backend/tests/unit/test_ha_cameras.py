"""Cameras straight from Home Assistant (ha/cameras.py): a house without Frigate.

Home Assistant's answers here were recorded from a throwaway Home Assistant
2026.12 (the `demo` integration's cameras, and an `ffmpeg` camera on a test
pattern served over RTSP): its states, `camera/stream`'s answer, the master and
media playlists of its low-latency HLS. Tokens in them are replaced.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from homeframe.ha import cameras as ha_cameras
from homeframe.ha.cameras import (
    HACameraError,
    HACameras,
    cameras_from_states,
    house_cameras_from,
    is_ha_camera,
    master_codecs,
    next_part,
    parse_playlist,
    relay_playlist,
    start_part,
)

# --- recorded from Home Assistant 2026.12.3 --------------------------------------

STATES = [
    {"entity_id": "camera.test_stream", "state": "idle",
     "attributes": {"access_token": "x",
                    "entity_picture": "/api/camera_proxy/camera.test_stream?token=x",
                    "friendly_name": "Test stream", "supported_features": 2}},
    {"entity_id": "camera.demo_camera", "state": "streaming",
     "attributes": {"access_token": "x",
                    "entity_picture": "/api/camera_proxy/camera.demo_camera?token=x",
                    "friendly_name": "Demo camera", "supported_features": 3}},
    {"entity_id": "camera.demo_camera_without_stream", "state": "streaming",
     "attributes": {"access_token": "x", "friendly_name": "Demo camera without stream",
                    "supported_features": 1}},
    {"entity_id": "light.kitchen", "state": "on", "attributes": {"friendly_name": "Kitchen"}},
]

STREAM_URL = "/api/hls/0123abcd/master_playlist.m3u8"

MASTER = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=282099,CODECS="avc1.42c016"
playlist.m3u8
"""

PLAYLIST = """#EXTM3U
#EXT-X-VERSION:6
#EXT-X-INDEPENDENT-SEGMENTS
#EXT-X-MAP:URI="init.mp4"
#EXT-X-TARGETDURATION:6
#EXT-X-MEDIA-SEQUENCE:0
#EXT-X-DISCONTINUITY-SEQUENCE:0
#EXT-X-PART-INF:PART-TARGET=1.000
#EXT-X-SERVER-CONTROL:CAN-BLOCK-RELOAD=YES,PART-HOLD-BACK=2.000
#EXT-X-START:TIME-OFFSET=-2.000,PRECISE=YES
#EXT-X-PART:DURATION=0.933,URI="./segment/0.0.m4s",INDEPENDENT=YES
#EXT-X-PART:DURATION=0.933,URI="./segment/0.1.m4s",INDEPENDENT=YES
#EXT-X-PART:DURATION=0.933,URI="./segment/0.2.m4s",INDEPENDENT=YES
#EXT-X-PART:DURATION=0.933,URI="./segment/0.3.m4s",INDEPENDENT=YES
#EXT-X-PART:DURATION=0.933,URI="./segment/0.4.m4s",INDEPENDENT=YES
#EXT-X-PART:DURATION=0.933,URI="./segment/0.5.m4s",INDEPENDENT=YES
#EXT-X-PART:DURATION=0.400,URI="./segment/0.6.m4s"
#EXT-X-PROGRAM-DATE-TIME:2026-12-22T19:52:27.816Z
#EXTINF:6.000,
./segment/0.m4s
#EXT-X-PART:DURATION=0.933,URI="./segment/1.0.m4s",INDEPENDENT=YES
#EXT-X-PRELOAD-HINT:TYPE=PART,URI="./segment/1.1.m4s"
"""


def _connection() -> Any:
    return SimpleNamespace(
        get=lambda: SimpleNamespace(base_url="http://ha.test:8123"),
        get_token=lambda: "server-token",
    )


class FakeHA:
    def __init__(self, states=STATES, stream: Any = None) -> None:
        self.states = states
        self.stream = stream if stream is not None else {"url": STREAM_URL}
        self.commands: list[tuple[str, dict]] = []

    async def send_command(self, command: str, **payload: Any) -> Any:
        self.commands.append((command, payload))
        if command == "get_states":
            return self.states
        if command == "camera/stream":
            if isinstance(self.stream, Exception):
                raise self.stream
            return self.stream
        raise AssertionError(command)


def _service(handler, ha: FakeHA | None = None) -> HACameras:
    ctx = SimpleNamespace(ha=ha or FakeHA(), ha_config=_connection())
    service = HACameras(ctx)
    service.transport = httpx.MockTransport(handler)
    return service


def _run(coro):
    return asyncio.run(coro)


# --- names -----------------------------------------------------------------------


def test_a_home_assistant_camera_is_named_by_its_entity_id_and_a_frigate_one_never_is() -> None:
    assert is_ha_camera("camera.front_door")
    for name in ("front_door", "front-door", "", None, "camera.", "camera.Front", "light.x",
                 "camera.a/b", "camera.../x"):
        assert not is_ha_camera(name), name


def test_the_cameras_in_home_assistants_states_with_whether_each_streams() -> None:
    found = cameras_from_states(STATES)
    assert [(c.entity_id, c.name, c.stream) for c in found] == [
        ("camera.demo_camera", "Demo camera", True),
        ("camera.demo_camera_without_stream", "Demo camera without stream", False),
        ("camera.test_stream", "Test stream", True),
    ]
    # Nothing of Home Assistant's own tokens reaches a screen.
    assert "access_token" not in json.dumps([c.to_dict() for c in found])


def test_the_boards_offer_frigates_cameras_with_frigate_and_home_assistants_without() -> None:
    assert house_cameras_from(True, ["porch"], STATES, {"porch": "Porch"}) == (
        ["porch"], {"porch": "Porch"})
    names, words = house_cameras_from(False, [], STATES)
    assert names == ["camera.demo_camera", "camera.demo_camera_without_stream",
                     "camera.test_stream"]
    assert words["camera.test_stream"] == "Test stream"


# --- stills ----------------------------------------------------------------------


def test_a_still_is_read_with_the_servers_token_and_shared_for_a_moment() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b"\xff\xd8jpeg", headers={"content-type": "image/jpg"})

    service = _service(handler)

    async def go():
        first = await service.still("camera.demo_camera", height=360)
        # Six screens at once: one read.
        rest = await asyncio.gather(*(service.still("camera.demo_camera", height=360)
                                      for _ in range(5)))
        return first, rest

    first, rest = _run(go())
    assert first == (b"\xff\xd8jpeg", "image/jpeg")
    assert all(r == first for r in rest)
    assert len(seen) == 1
    assert seen[0].url.path == "/api/camera_proxy/camera.demo_camera"
    assert seen[0].url.params["height"] == "360"
    assert seen[0].headers["authorization"] == "Bearer server-token"


def test_a_camera_home_assistant_does_not_have_is_never_read() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("read")

    service = _service(handler)
    for name in ("camera.garage", "front_door", "camera.x/../../api/states"):
        with pytest.raises(HACameraError) as refused:
            _run(service.still(name))
        assert refused.value.status == 404


def test_a_still_too_large_or_not_a_picture_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ha_cameras, "MAX_STILL_BYTES", 10)
    service = _service(lambda r: httpx.Response(200, content=b"x" * 11,
                                                headers={"content-type": "image/jpeg"}))
    with pytest.raises(HACameraError, match="too large"):
        _run(service.still("camera.demo_camera"))
    service = _service(lambda r: httpx.Response(200, content=b"<html>",
                                                headers={"content-type": "text/html"}))
    with pytest.raises(HACameraError):
        _run(service.still("camera.demo_camera"))
    # Home Assistant's 500 for a camera with no picture now.
    service = _service(lambda r: httpx.Response(500, text="500 Internal Server Error"))
    with pytest.raises(HACameraError) as failed:
        _run(service.still("camera.test_stream"))
    assert failed.value.status == 502


def test_no_home_assistant_is_said_as_such() -> None:
    ctx = SimpleNamespace(ha=FakeHA(), ha_config=SimpleNamespace(get=lambda: None,
                                                                 get_token=lambda: None))
    with pytest.raises(HACameraError) as refused:
        _run(HACameras(ctx).still("camera.demo_camera"))
    assert refused.value.code == "not_configured"


def test_refreshing_stills_are_home_assistants_mjpeg_at_a_second_a_frame() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b"--frameboundary\r\n...",
                              headers={"content-type":
                                       "multipart/x-mixed-replace; boundary=--frameboundary"})

    service = _service(handler)

    async def go():
        kind, body = await service.mjpeg("camera.demo_camera_without_stream", 0.1)
        return kind, b"".join([chunk async for chunk in body])

    kind, body = _run(go())
    assert kind == "multipart/x-mixed-replace; boundary=--frameboundary"
    assert body.startswith(b"--frameboundary")
    assert seen[0].url.path == "/api/camera_proxy_stream/camera.demo_camera_without_stream"
    # Never faster than two a second, whatever a screen asks.
    assert seen[0].url.params["interval"] == "0.5"


# --- live video ------------------------------------------------------------------


def test_the_codecs_and_the_parts_of_home_assistants_hls() -> None:
    assert master_codecs(MASTER) == "avc1.42c016"
    assert master_codecs("#EXTM3U\nplaylist.m3u8\n") == ""
    playlist = parse_playlist(PLAYLIST)
    assert playlist.complete == {0}
    assert playlist.parts[(0, 0)] is True and playlist.parts[(0, 6)] is False
    assert (1, 1) not in playlist.parts  # a hint is not a part yet
    # A new viewer starts at the newest keyframe: as live as Home Assistant is.
    assert start_part(playlist) == (1, 0)
    assert start_part(parse_playlist("#EXTM3U\n")) is None
    # Past a complete segment's last part, the next segment.
    assert next_part((0, 7), playlist) == (1, 0)
    assert next_part((1, 1), playlist) == (1, 1)


def test_a_camera_home_assistant_cannot_stream_is_said_before_anything_is_opened() -> None:
    service = _service(lambda r: httpx.Response(404))
    with pytest.raises(HACameraError) as refused:
        _run(service.hls_url("camera.demo_camera_without_stream"))
    assert refused.value.status == 409
    # Home Assistant's own refusal (the demo camera says it streams, and cannot).
    ha = FakeHA(stream=RuntimeError("start_stream_failed: does not support streaming"))
    service = _service(lambda r: httpx.Response(404), ha)
    with pytest.raises(HACameraError) as refused:
        _run(service.hls_url("camera.demo_camera"))
    assert refused.value.code == "no_stream"


def test_live_video_is_the_codecs_then_the_init_then_each_part_in_order(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ha_cameras, "STALL_SECONDS", 0.0)
    later = PLAYLIST.replace('#EXT-X-PRELOAD-HINT:TYPE=PART,URI="./segment/1.1.m4s"',
                             '#EXT-X-PART:DURATION=0.933,URI="./segment/1.1.m4s"\n'
                             '#EXT-X-PRELOAD-HINT:TYPE=PART,URI="./segment/1.2.m4s"')
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        asked.append(path + (f"?{request.url.query.decode()}" if request.url.query else ""))
        assert "authorization" not in request.headers  # HLS is addressed by its token
        if path.endswith("/master_playlist.m3u8"):
            return httpx.Response(200, text=MASTER)
        if path.endswith("/playlist.m3u8"):
            blocking = b"_HLS_msn" in request.url.query
            return httpx.Response(200, text=later if blocking else PLAYLIST)
        if path.endswith("/init.mp4"):
            return httpx.Response(200, content=b"INIT")
        if "/segment/" in path:
            return httpx.Response(200, content=path.rsplit("/", 1)[1].encode())
        return httpx.Response(404)

    ha = FakeHA()
    service = _service(handler, ha)
    sent: list[Any] = []

    async def text(value: str) -> None:
        sent.append(json.loads(value))

    async def data(value: bytes) -> None:
        sent.append(value)

    with pytest.raises(HACameraError, match="stopped"):
        _run(service.relay_mse("camera.test_stream", text, data))
    assert ha.commands[-1] == ("camera/stream",
                               {"entity_id": "camera.test_stream", "format": "hls"})
    # What go2rtc's MSE socket says first, so the screen's player needs nothing new.
    assert sent[:2] == [{"type": "mse", "value": "avc1.42c016"}, b"INIT"]
    assert sent[2:] == [b"1.0.m4s", b"1.1.m4s"]
    assert "/api/hls/0123abcd/playlist.m3u8?_HLS_msn=1&_HLS_part=1" in asked
    assert all(a.startswith("/api/hls/0123abcd/") for a in asked)


def test_a_relayed_playlist_names_only_this_cameras_pieces_and_keeps_low_latency() -> None:
    out = relay_playlist(PLAYLIST, "live/")
    assert '#EXT-X-MAP:URI="live/init.mp4"' in out
    assert '#EXT-X-PART:DURATION=0.933,URI="live/0.0.m4s",INDEPENDENT=YES' in out
    assert "#EXTINF:6.000,\nlive/0.m4s" in out
    assert '#EXT-X-PRELOAD-HINT:TYPE=PART,URI="live/1.1.m4s"' in out
    assert "CAN-BLOCK-RELOAD=YES" in out and "/api/hls" not in out and "./segment" not in out
    # Anything else (another rendition, an address elsewhere) is left out, with its duration.
    odd = relay_playlist(PLAYLIST + '#EXT-X-RENDITION-REPORT:URI="../playlist.m3u8",LAST-MSN=1\n'
                         "#EXTINF:6.000,\nhttp://elsewhere/1.m4s\n", "live/")
    assert "RENDITION" not in odd and "elsewhere" not in odd
    assert odd.count("#EXTINF") == 1


def _hls_handler(asked: list[str], gone: list[bool] | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        asked.append(path + (f"?{request.url.query.decode()}" if request.url.query else ""))
        assert "authorization" not in request.headers  # HLS is addressed by its token
        if gone and gone[0]:
            gone[0] = False
            return httpx.Response(404)  # Home Assistant ended the stream: asked again
        if path.endswith("/playlist.m3u8"):
            return httpx.Response(200, text=PLAYLIST)
        if path.endswith("/init.mp4"):
            return httpx.Response(200, content=b"INIT")
        if "/segment/" in path:
            return httpx.Response(200, content=path.rsplit("/", 1)[1].encode())
        return httpx.Response(404)
    return handler


def test_a_tvs_player_gets_home_assistants_hls_piece_by_piece() -> None:
    asked: list[str] = []
    ha = FakeHA()
    service = _service(_hls_handler(asked), ha)
    text = _run(service.relay_playlist("camera.test_stream", "live/",
                                       {"_HLS_msn": "1", "_HLS_part": "1", "x": "y",
                                        "_HLS_skip": "../"}))
    assert 'URI="live/1.1.m4s"' in text
    # Only the blocking-reload query reaches Home Assistant.
    assert asked == ["/api/hls/0123abcd/playlist.m3u8?_HLS_msn=1&_HLS_part=1"]
    assert _run(service.relay_piece("camera.test_stream", "init.mp4")) == (b"INIT", "video/mp4")
    assert _run(service.relay_piece("camera.test_stream", "1.1.m4s"))[0] == b"1.1.m4s"
    assert asked[-1] == "/api/hls/0123abcd/segment/1.1.m4s"
    # The stream's address is asked of Home Assistant once, not with every reload.
    assert [c for c, _ in ha.commands].count("camera/stream") == 1
    for name in ("../init.mp4", "playlist.m3u8", "1.m4s?x", "a.m4s"):
        with pytest.raises(HACameraError) as refused:
            _run(service.relay_piece("camera.test_stream", name))
        assert refused.value.status == 404
    with pytest.raises(HACameraError) as refused:
        _run(service.relay_playlist("camera.demo_camera_without_stream", "live/"))
    assert refused.value.status == 409


def test_a_stream_home_assistant_ended_is_started_again() -> None:
    asked: list[str] = []
    ha = FakeHA()
    service = _service(_hls_handler(asked), ha)
    _run(service.relay_piece("camera.test_stream", "init.mp4"))
    gone = [True]
    service.transport = httpx.MockTransport(_hls_handler(asked, gone))
    assert _run(service.relay_piece("camera.test_stream", "init.mp4"))[0] == b"INIT"
    assert [c for c, _ in ha.commands].count("camera/stream") == 2


# --- the doorbell and the TVs ----------------------------------------------------


def _entity(entity_id: str, area: str | None = None, device: str | None = None) -> Any:
    return SimpleNamespace(entity_id=entity_id, domain=entity_id.split(".", 1)[0],
                           name=entity_id, area_id=area, device_id=device, disabled=False,
                           device_class="doorbell" if entity_id.startswith("event.") else None)


def test_a_doorbell_without_frigate_rings_with_home_assistants_camera() -> None:
    from homeframe.moments.doorbell import camera_for, discover

    bell = _entity("event.front_door_doorbell", "hall")
    cams = [_entity("camera.front_door", "hall")]
    # As before, for a caller that does not ask for Home Assistant's cameras.
    assert camera_for(bell, cams) == "front_door"
    assert camera_for(bell, cams, ha_cameras=True) == "camera.front_door"
    # Frigate's name wins where Frigate has it; a camera it does not have is HA's.
    assert camera_for(bell, cams, ["front_door"], ha_cameras=True) == "front_door"
    assert camera_for(bell, cams, ["garden"], ha_cameras=True) == "camera.front_door"
    # Picked in the admin before the names were told apart: HA's, when Frigate lacks it.
    [found] = discover([bell, *cams], cameras_set={bell.entity_id: "front_door"},
                       ha_cameras=True)
    assert found.camera == "camera.front_door"
    [found] = discover([bell, *cams], cameras_set={bell.entity_id: "camera.front_door"},
                       frigate=["front_door"], ha_cameras=True)
    assert found.camera == "camera.front_door"


def test_the_settings_keep_a_home_assistant_camera_by_its_entity_id() -> None:
    from pydantic import ValidationError

    from homeframe.moments.settings import MomentSettings

    kept = MomentSettings(doorbell_cameras={"event.front_door_doorbell": " camera.porch ",
                                            "event.back_door_doorbell": "garden"})
    assert kept.doorbell_cameras == {"event.front_door_doorbell": "camera.porch",
                                     "event.back_door_doorbell": "garden"}
    for wrong in ("camera.", "camera.a b", "a.b", "../x"):
        with pytest.raises(ValidationError):
            MomentSettings(doorbell_cameras={"event.front_door_doorbell": wrong})


# --- the first run's checklist ------------------------------------------------


def test_the_checklist_ticks_cameras_for_a_house_with_only_home_assistant_cameras() -> None:
    from types import SimpleNamespace

    from homeframe.features import detect, starter_set

    def registry(*entities: tuple[str, str]) -> SimpleNamespace:
        found = [
            SimpleNamespace(entity_id=e, domain=e.split(".")[0], platform=p, disabled=False)
            for e, p in entities
        ]

        def search(*, domains: list[str] | None = None, **_: object) -> list[SimpleNamespace]:
            return [e for e in found if not domains or e.domain in domains]

        return SimpleNamespace(is_synced=True, search=search)

    def probe(reg: SimpleNamespace) -> detect.Probe:
        return detect.Probe(ctx=SimpleNamespace(registry=reg, store=None), screens=[])

    reolink = registry(("camera.front_door", "reolink"), ("light.porch", "hue"))
    assert starter_set.detected(probe(reolink))["cameras"]
    assert not starter_set.detected(probe(registry(("light.porch", "hue"))))["cameras"]


def test_a_republished_window_keeps_a_frigate_camera_while_the_list_is_home_assistants() -> None:
    from homeframe.core import window_plan

    keep = {"cameras": [{"camera": "frontdoor", "label": "Front door"},
                        {"camera": "camera.gone", "label": "Gone"}]}
    context = {"cameras": [{"camera": "camera.garden", "label": "Garden"}]}
    merged = window_plan.build_config(candidates=[], picks=[], scenes=[], context=context,
                                      keep=keep)["cameras"]
    assert [c["camera"] for c in merged] == ["frontdoor", "camera.garden"]


# --- WebRTC through Home Assistant -------------------------------------------------
# `camera/capabilities` and `camera/webrtc/get_client_config` as Home Assistant
# 2026.12 answers them (homeassistant/components/camera: CameraCapabilities,
# WebRTCClientConfiguration.to_frontend_dict).


def test_what_home_assistant_says_a_camera_can_do() -> None:
    from homeframe.ha.cameras import abilities_from

    assert abilities_from({"frontend_stream_types": ["hls"], "two_way_audio": False}) == (
        ha_cameras.HACameraAbilities(False, False))
    assert abilities_from({"frontend_stream_types": ["hls", "web_rtc"],
                           "two_way_audio": True}) == ha_cameras.HACameraAbilities(True, True)
    # An older Home Assistant names no two-way audio; talk needs WebRTC.
    assert abilities_from({"frontend_stream_types": ["web_rtc"]}).two_way_audio is False
    assert abilities_from({"frontend_stream_types": ["hls"], "two_way_audio": True}) == (
        ha_cameras.HACameraAbilities(False, False))
    for junk in (None, [], "web_rtc", {"frontend_stream_types": "web_rtc"}):
        assert abilities_from(junk) == ha_cameras.HACameraAbilities()


def test_a_screen_gets_only_stun_and_turn_servers_from_home_assistants_config() -> None:
    from homeframe.ha.cameras import ice_servers_from

    config = {"configuration": {"iceServers": [
        {"urls": "stun:stun.home-assistant.io:3478"},
        {"urls": ["turn:turn.example.org:3478", "http://ha.local:8123/x"],
         "username": "u", "credential": "c"},
        {"urls": ["javascript:alert(1)"]}, "nope"]}, "dataChannel": "dataSendChannel"}
    assert ice_servers_from(config) == [
        {"urls": ["stun:stun.home-assistant.io:3478"]},
        {"urls": ["turn:turn.example.org:3478"], "username": "u", "credential": "c"}]
    assert ice_servers_from({}) == [] and ice_servers_from(None) == []


def test_a_candidate_is_passed_on_only_as_a_candidate() -> None:
    from homeframe.ha.cameras import candidate_from

    line = "candidate:1 1 udp 2130706431 192.0.2.1 50000 typ host"
    assert candidate_from({"candidate": line, "sdpMid": "0"}) == {"candidate": line,
                                                                   "sdpMid": "0"}
    # go2rtc sends the line as it appears in an SDP; where it goes defaults to the first.
    assert candidate_from({"candidate": "a=" + line}) == {"candidate": line,
                                                          "sdpMLineIndex": 0}
    for junk in (None, {}, {"candidate": ""}, {"candidate": "x" * 5000},
                 {"candidate": "rm -rf"}, "candidate:1"):
        assert candidate_from(junk) is None


class FakeSubscribingHA(FakeHA):
    """A Home Assistant that answers a WebRTC offer the way 2026.12 does."""

    def __init__(self, events: list[dict], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.events = events
        self.callback = None
        self.unsubscribed: list[int] = []
        self.is_connected = True

    async def subscribe(self, callback, command: str, **payload: Any) -> int:
        self.commands.append((command, payload))
        self.callback = callback
        for event in self.events:
            callback(event)
        return 7

    async def unsubscribe(self, key: int) -> None:
        self.unsubscribed.append(key)

    async def send_command(self, command: str, **payload: Any) -> Any:
        if command == "camera/webrtc/candidate":
            self.commands.append((command, payload))
            return None
        return await super().send_command(command, **payload)


def test_a_webrtc_session_relays_the_answer_and_candidates_and_closes_home_assistants() -> None:
    line = "candidate:1 1 udp 1 192.0.2.1 8555 typ host"
    ha = FakeSubscribingHA([
        {"type": "session", "session_id": "01JSESSION"},
        {"type": "answer", "answer": "v=0\r\n"},
        {"type": "candidate", "candidate": {"candidate": line, "sdpMid": "0"}},
    ])

    async def go():
        session = ha_cameras.WebRTCSession(ha, "camera.test_stream")
        await session.offer("v=0\r\noffer")
        assert await session.next(1) == {"type": "answer", "sdp": "v=0\r\n"}
        assert await session.next(1) == {"type": "candidate",
                                         "candidate": {"candidate": line, "sdpMid": "0"}}
        await session.candidate({"candidate": line, "sdpMLineIndex": 1})
        await session.candidate({"candidate": "not one"})
        await session.close()
        await session.close()

    _run(go())
    assert ha.commands[0] == ("camera/webrtc/offer",
                              {"entity_id": "camera.test_stream", "offer": "v=0\r\noffer"})
    assert ha.commands[1] == ("camera/webrtc/candidate", {
        "entity_id": "camera.test_stream", "session_id": "01JSESSION",
        "candidate": {"candidate": line, "sdpMLineIndex": 1}})
    assert len(ha.commands) == 2
    assert ha.unsubscribed == [7]


def test_a_second_session_after_home_assistant_came_back_ends_the_call() -> None:
    ha = FakeSubscribingHA([{"type": "session", "session_id": "a"}])

    async def go():
        session = ha_cameras.WebRTCSession(ha, "camera.test_stream")
        await session.offer("v=0")
        # Home Assistant restarted and the client offered the same offer again.
        ha.callback({"type": "session", "session_id": "b"})
        return await session.next(1)

    assert _run(go()) == {"type": "error", "code": "ended"}


def test_a_refused_offer_is_said_as_no_webrtc() -> None:
    from homeframe.ha.errors import HACommandError

    class Refusing(FakeSubscribingHA):
        async def subscribe(self, callback, command: str, **payload: Any) -> int:
            raise HACommandError("webrtc_offer_failed", "Camera does not support WebRTC")

    async def go():
        await ha_cameras.WebRTCSession(Refusing([]), "camera.test_stream").offer("v=0")

    with pytest.raises(HACameraError) as refused:
        _run(go())
    assert refused.value.code == "no_webrtc" and refused.value.status == 409


def test_capabilities_are_asked_once_and_a_camera_without_a_stream_has_none() -> None:
    class Capable(FakeHA):
        async def send_command(self, command: str, **payload: Any) -> Any:
            if command == "camera/capabilities":
                self.commands.append((command, payload))
                return {"frontend_stream_types": ["hls", "web_rtc"], "two_way_audio": True}
            return await super().send_command(command, **payload)

    ha = Capable()
    service = _service(lambda request: httpx.Response(404), ha)

    async def go():
        listed = await service.listed()
        await service.abilities("camera.test_stream")
        return listed

    listed = {row["entity_id"]: row for row in _run(go())}
    assert listed["camera.test_stream"]["webrtc"] is True
    assert listed["camera.test_stream"]["two_way_audio"] is True
    assert listed["camera.demo_camera_without_stream"]["webrtc"] is False
    asked = [p["entity_id"] for c, p in ha.commands if c == "camera/capabilities"]
    assert sorted(asked) == ["camera.demo_camera", "camera.test_stream"]
