"""Cameras from Home Assistant through the server (api/ha_camera.py), for a
house without Frigate: the demo house's Home Assistant on the mock, its
camera's HTTP side (`/api/camera_proxy`) answered as Home Assistant 2026.12
answers it."""

from __future__ import annotations

import sys
from pathlib import Path

import httpx

from homeframe.ha.cameras import cameras_of
from tests.doubles.mock_ha import VALID_TOKEN, threaded_mock_ha

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from demo import house as demo_house  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0door"


def test_a_screen_lists_the_cameras_and_gets_a_still_without_the_ha_token(admin_client, app):
    ctx = app.state.ctx
    asked: list[httpx.Request] = []

    def ha_http(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        if request.url.path == "/api/camera_proxy/camera.front_door":
            return httpx.Response(200, content=JPEG, headers={"content-type": "image/jpg"})
        return httpx.Response(404)

    state = demo_house.build_demo_state()
    state.states["camera.front_door"]["attributes"].update(
        {"supported_features": 2, "access_token": "ha-side-token"})
    with threaded_mock_ha(state=state) as runner:
        connected = admin_client.post(
            "/api/setup/ha", json={"base_url": runner.mock.http_url, "token": VALID_TOKEN})
        assert connected.status_code == 200, connected.text
        cameras_of(ctx).transport = httpx.MockTransport(ha_http)

        listed = admin_client.get("/api/ha-camera/cameras")
        assert listed.status_code == 200, listed.text
        assert {"entity_id": "camera.front_door", "name": "Front Door", "stream": True,
                "webrtc": False, "two_way_audio": False} in listed.json()["cameras"]
        assert "ha-side-token" not in listed.text

        still = admin_client.get("/api/ha-camera/snapshot/camera.front_door?h=360")
        assert still.status_code == 200
        assert still.content == JPEG and still.headers["content-type"] == "image/jpeg"
        assert asked[0].headers["authorization"] == f"Bearer {VALID_TOKEN}"
        assert asked[0].url.params["height"] == "360"
        # What the screen got says nothing of Home Assistant's token.
        assert VALID_TOKEN.encode() not in still.content

        # A camera Home Assistant does not have is never asked for.
        assert admin_client.get("/api/ha-camera/snapshot/camera.garage").status_code == 404
        assert admin_client.get("/api/ha-camera/snapshot/front_door").status_code == 404
        assert len(asked) == 1


def test_a_guest_profile_is_refused_the_cameras_as_it_is_frigates() -> None:
    from homeframe.permissions.http import categories

    for path in ("/api/ha-camera/cameras", "/api/ha-camera/snapshot/camera.front_door",
                 "/api/ha-camera/mjpeg/camera.front_door", "/api/ha-camera/mse",
                 "/api/ha-camera/webrtc"):
        assert "cameras" in categories("GET", path)


# --- WebRTC through Home Assistant (`camera/webrtc/offer`) -------------------------
#
# The shapes are Home Assistant's own (homeassistant/components/camera/webrtc.py,
# 2026.12): the offer is a subscription whose events are `session`, `answer`,
# `candidate` and `error`; unsubscribing closes the camera's session. The answer
# is go2rtc's, as Home Assistant's go2rtc integration passes it on.

OFFER = ("v=0\r\no=- 1 2 IN IP4 127.0.0.1\r\ns=-\r\nt=0 0\r\na=group:BUNDLE 0 1\r\n"
         "m=video 9 UDP/TLS/RTP/SAVPF 96\r\nc=IN IP4 0.0.0.0\r\na=mid:0\r\na=recvonly\r\n"
         "a=rtpmap:96 H264/90000\r\n"
         "m=audio 9 UDP/TLS/RTP/SAVPF 111\r\nc=IN IP4 0.0.0.0\r\na=mid:1\r\na=recvonly\r\n"
         "a=rtpmap:111 opus/48000/2\r\n")
TALK_OFFER = OFFER.replace("a=mid:1\r\na=recvonly", "a=mid:1\r\na=sendrecv")
ANSWER = ("v=0\r\no=- 3 2 IN IP4 0.0.0.0\r\ns=-\r\nt=0 0\r\na=group:BUNDLE 0 1\r\n"
          "m=video 9 UDP/TLS/RTP/SAVPF 96\r\nc=IN IP4 0.0.0.0\r\na=mid:0\r\na=sendonly\r\n"
          "a=rtpmap:96 H264/90000\r\n"
          "m=audio 9 UDP/TLS/RTP/SAVPF 111\r\nc=IN IP4 0.0.0.0\r\na=mid:1\r\na=sendrecv\r\n"
          "a=rtpmap:111 opus/48000/2\r\n")
HA_CANDIDATE = {"candidate": "candidate:1 1 udp 2130706431 192.0.2.10 8555 typ host",
                "sdpMid": "0"}
SCREEN_CANDIDATE = {"candidate": "candidate:9 1 udp 2122260223 198.51.100.7 50000 typ host",
                    "sdpMid": "0", "sdpMLineIndex": 0}


def _webrtc_house(*, webrtc: bool = True, talk: bool = False):
    state = demo_house.build_demo_state()
    state.states["camera.front_door"]["attributes"].update({"supported_features": 2})
    if webrtc:
        state.camera_capabilities["camera.front_door"] = {
            "frontend_stream_types": ["hls", "web_rtc"], "two_way_audio": talk}
        state.camera_webrtc["camera.front_door"] = {"answer": ANSWER,
                                                    "candidates": [HA_CANDIDATE]}
    return state


def _connect(admin_client, runner) -> None:
    connected = admin_client.post(
        "/api/setup/ha", json={"base_url": runner.mock.http_url, "token": VALID_TOKEN})
    assert connected.status_code == 200, connected.text


def _wait(check, seconds: float = 3.0) -> None:
    import time

    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.02)
    assert check()


def test_a_screen_plays_a_camera_over_home_assistants_webrtc_through_the_server(
        admin_client, app) -> None:
    import json

    with threaded_mock_ha(state=_webrtc_house()) as runner:
        _connect(admin_client, runner)
        listed = admin_client.get("/api/ha-camera/cameras").json()["cameras"]
        door = next(c for c in listed if c["entity_id"] == "camera.front_door")
        assert door["webrtc"] is True and door["two_way_audio"] is False

        with admin_client.raw.websocket_connect(
                "/api/ha-camera/webrtc?stream=camera.front_door") as socket:
            config = json.loads(socket.receive_text())
            assert config == {"type": "config", "two_way_audio": False,
                              "iceServers": [{"urls": ["stun:stun.example.org:3478"]}]}
            socket.send_text(json.dumps({"type": "offer", "sdp": OFFER}))
            assert json.loads(socket.receive_text()) == {"type": "answer", "sdp": ANSWER}
            assert json.loads(socket.receive_text()) == {
                "type": "candidate", "candidate": HA_CANDIDATE}
            socket.send_text(json.dumps({"type": "candidate", "candidate": SCREEN_CANDIDATE}))
            calls = runner.mock.webrtc_calls
            _wait(lambda: calls and calls[0].candidates)
            assert calls[0].entity_id == "camera.front_door" and calls[0].offer == OFFER
            assert calls[0].candidates == [SCREEN_CANDIDATE]
            assert not calls[0].closed
            # Nothing the screen heard names Home Assistant or its token.
            assert VALID_TOKEN not in json.dumps(config)
        # The screen let go: Home Assistant's session is closed with it.
        _wait(lambda: runner.mock.webrtc_calls[0].closed)


def test_a_camera_home_assistant_streams_only_as_hls_says_so_and_offers_nothing(
        admin_client, app) -> None:
    import json

    with threaded_mock_ha(state=_webrtc_house(webrtc=False)) as runner:
        _connect(admin_client, runner)
        door = next(c for c in admin_client.get("/api/ha-camera/cameras").json()["cameras"]
                    if c["entity_id"] == "camera.front_door")
        assert door["webrtc"] is False
        with admin_client.raw.websocket_connect(
                "/api/ha-camera/webrtc?stream=camera.front_door") as socket:
            assert json.loads(socket.receive_text()) == {"type": "error", "code": "no_webrtc"}
        assert runner.mock.webrtc_calls == []


def test_home_assistants_refusal_reaches_the_screen_as_its_code(admin_client, app) -> None:
    import json

    state = _webrtc_house()
    state.camera_webrtc["camera.front_door"] = {"error": "go2rtc is not running"}
    with threaded_mock_ha(state=state) as runner:
        _connect(admin_client, runner)
        with admin_client.raw.websocket_connect(
                "/api/ha-camera/webrtc?stream=camera.front_door") as socket:
            socket.receive_text()
            socket.send_text(json.dumps({"type": "offer", "sdp": OFFER}))
            said = json.loads(socket.receive_text())
            assert said == {"type": "error", "code": "webrtc_offer_failed"}
            assert "go2rtc" not in json.dumps(said)
        _wait(lambda: runner.mock.webrtc_calls[0].closed)


def test_talking_back_needs_a_camera_that_takes_sound(admin_client, app) -> None:
    import json

    for talk, expected in ((False, {"type": "error", "code": "no_talk"}),
                           (True, {"type": "answer", "sdp": ANSWER})):
        with threaded_mock_ha(state=_webrtc_house(talk=talk)) as runner:
            _connect(admin_client, runner)
            with admin_client.raw.websocket_connect(
                    "/api/ha-camera/webrtc?stream=camera.front_door") as socket:
                assert json.loads(socket.receive_text())["two_way_audio"] is talk
                socket.send_text(json.dumps({"type": "offer", "sdp": TALK_OFFER}))
                assert json.loads(socket.receive_text()) == expected
            # A refused talk never reached Home Assistant.
            assert len(runner.mock.webrtc_calls) == (1 if talk else 0)


def test_the_webrtc_socket_refuses_strangers_and_unknown_cameras(admin_client, app) -> None:
    import pytest

    from tests.conftest import without_session

    with threaded_mock_ha(state=_webrtc_house()) as runner:
        _connect(admin_client, runner)
        for stream in ("camera.garage", "front_door", "camera.../x"):
            with pytest.raises(Exception), admin_client.raw.websocket_connect(  # noqa: B017, PT011
                    f"/api/ha-camera/webrtc?stream={stream}") as socket:
                socket.receive_text()
        with without_session(admin_client) as anon, pytest.raises(Exception), \
                anon.websocket_connect(  # noqa: B017, PT011
                    "/api/ha-camera/webrtc?stream=camera.front_door") as socket:
            socket.receive_text()
        assert runner.mock.webrtc_calls == []
