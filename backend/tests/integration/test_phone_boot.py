"""A phone's board hands its first boot what it waits for (#327, api/runtime.py
`phone_boot`): the app layout in the page and the face's files as preloads
(frontend/tools/runtime-chunks.js `partsManifest`), not a round trip each after
the board is drawn. Any other board's page carries neither."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from homeframe.core.logging import configure_logging
from homeframe.core.settings import Settings
from tests.conftest import AdminClient
from tests.doubles.boards import window_board
from tests.integration.test_send_page import SHELL

PARTS = {
    "phone": [
        "assets/runtime-Phone001.js", "assets/runtime-Sheets01.js", "assets/runtime-Phone001.css",
    ],
    "app": ["assets/runtime-AppFace1.js", "../../etc/passwd"],
}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    (runtime / "index.html").write_text(SHELL, encoding="utf-8")
    (runtime / "parts.json").write_text(json.dumps(PARTS), encoding="utf-8")
    s = Settings(data_dir=tmp_path, runtime_dir=runtime)
    configure_logging(s)
    return s


def _published(admin: AdminClient, board_id: str, profile_id: str) -> None:
    assert admin.put(
        f"/api/dashboards/{board_id}", json=window_board(board_id, profile_id=profile_id)
    ).status_code in (200, 201)
    published = admin.post(f"/api/dashboards/{board_id}/publish", params={"force": True})
    assert published.status_code == 200


def _config(html: str) -> dict:
    blob = re.search(r'<script type="application/json" id="hd-config">(.*?)</script>', html, re.S)
    assert blob, html
    return json.loads(blob.group(1))


def _preloads(html: str) -> list[str]:
    head = html[: html.index("</head>")]
    link = r'<link rel="(?:modulepreload" crossorigin|preload" as="style") href="/(assets/[^"]+)">'
    return re.findall(link, head)


def test_a_phone_s_page_carries_its_app_layout_and_preloads_its_face(
    admin_client: AdminClient,
) -> None:
    _published(admin_client, "my-phone", "iphone")
    page = admin_client.get("/dashboards/my-phone")
    assert page.status_code == 200, page.text
    phone = _config(page.text)["phone"]
    # The very answer GET /api/app/layout gives the same caller.
    later = admin_client.get("/api/app/layout").json()
    # The server's clock in it, which the timers' ends are on (#400), has moved on since.
    assert 0 <= later["timers"].pop("now") - phone["app"]["timers"].pop("now") < 60
    assert phone["app"] == later
    # The phone page's files and the app's, nothing the manifest should not name.
    assert _preloads(page.text) == [*PARTS["phone"], "assets/runtime-AppFace1.js"]


def test_a_wall_s_page_carries_neither(admin_client: AdminClient) -> None:
    _published(admin_client, "kitchen-window", "pi-15in-1080p")
    page = admin_client.get("/dashboards/kitchen-window")
    assert page.status_code == 200
    assert "phone" not in _config(page.text)
    assert _preloads(page.text) == []


def test_without_a_manifest_the_phone_still_gets_its_layout(
    admin_client: AdminClient, settings: Settings
) -> None:
    (settings.resolved_runtime_dir / "parts.json").unlink()
    _published(admin_client, "my-phone", "iphone")
    page = admin_client.get("/dashboards/my-phone")
    assert page.status_code == 200
    assert _config(page.text)["phone"]["app"]["layout"]
    assert _preloads(page.text) == []
