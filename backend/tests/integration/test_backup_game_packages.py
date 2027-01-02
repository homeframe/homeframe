"""The games people made in "Everything as one file" (#355, api/backup_games.py):
one survives a restore on an empty server, and a copy an import would refuse is
refused here with the same words. A made-up game."""

from __future__ import annotations

import base64

import pytest
from fastapi.testclient import TestClient

from homeframe.app import create_app
from homeframe.core.settings import Settings
from homeframe.games.packages.package import read
from homeframe.games.packages.store import packages_of
from tests.conftest import AdminClient
from tests.integration.test_game_packages_api import _file
from tests.integration.test_scale_and_backup import restore_headers


@pytest.fixture
def export(admin_client: AdminClient, app, tmp_path, monkeypatch) -> dict:
    monkeypatch.setenv("HOMEFRAME_TV_DATA", str(tmp_path / "fresh" / "tv"))
    packages_of(app.state.ctx).install(read(_file()))
    return admin_client.get("/api/backup").json()


def _restore(tmp_path, export: dict, held: bytes | None = None):
    fresh = create_app(Settings(data_dir=tmp_path / "fresh"))
    with TestClient(fresh) as client:
        store = packages_of(fresh.state.ctx)
        if held is not None:
            store.install(read(held))
        response = client.post("/api/backup/restore", json=export,
                               headers=restore_headers(client))
        assert response.status_code == 200, response.text
        return response.json(), store


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def test_an_added_game_survives_a_restore(export: dict, tmp_path) -> None:
    [row] = export["game_packages"]
    assert (row["id"], row["version"]) == ("test-game", "1.0.0")
    body, store = _restore(tmp_path, export)
    assert body["ok"] is True, body["problems"]
    assert body["restored"]["game_packages"] == 1
    found = store.get("test-game")
    assert found.hash == row["hash"] == read(_file()).hash
    assert found.screen == b"SCREEN_SECRET;"


def test_a_backup_without_games_leaves_the_ones_here(export: dict, tmp_path) -> None:
    del export["game_packages"]
    body, store = _restore(tmp_path, export, held=_file("2.0.0"))
    assert body["ok"] is True, body["problems"]
    assert store.get("test-game").manifest.version == "2.0.0"


@pytest.mark.adversarial
@pytest.mark.parametrize(("change", "says"), [
    # Code swapped under the fingerprint somebody approved.
    (lambda: {"file": _b64(_file(**{"screen.js": b"swapped;"}))}, "fingerprint"),
    (lambda: {"id": "other-game"}, "fingerprint"),
    (lambda: {"hash": None}, "fingerprint"),
    # Everything an import refuses, in the import's own words.
    (lambda: {"file": _b64(_file(**{"../../evil.js": b"x"}))}, "this file also has"),
    (lambda: {"file": _b64(_file(**{"index.html": b"x"}))}, "this file also has"),
    (lambda: {"file": _b64(_file(**{"phone.js": b" " * 5_000_000}))}, "bigger than 64 KB"),
    (lambda: {"file": _b64(_file(**{"phone.js": b"\xff\xfe"}))}, "not UTF-8"),
    (lambda: {"file": _b64(_file(**{"manifest.json": b'{"pays": true}'}))}, ""),
    (lambda: {"file": _b64(b"not a zip")}, "not a game file"),
    (lambda: {"file": "A" * 400_000}, "bigger than a game"),
    (lambda: {"file": "!!"}, "unreadable"),
    (lambda: {"file": 7}, "bigger than a game"),
])
def test_what_an_import_refuses_a_restore_refuses(
        export: dict, tmp_path, change, says: str) -> None:
    export["game_packages"][0].update(change())
    body, store = _restore(tmp_path, export)
    assert body["ok"] is False
    [line] = [p for p in body["problems"] if p.startswith("game ")]
    assert says in line
    assert store.list() == [] and not body["restored"].get("game_packages")
