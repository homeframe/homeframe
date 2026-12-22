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
        assert {"entity_id": "camera.front_door", "name": "Front Door",
                "stream": True} in listed.json()["cameras"]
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
                 "/api/ha-camera/mjpeg/camera.front_door", "/api/ha-camera/mse"):
        assert "cameras" in categories("GET", path)
