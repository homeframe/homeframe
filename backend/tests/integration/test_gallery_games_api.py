"""Games from the community gallery (#355, docs/GAME-PACKAGES.md, "Sharing a
game"; api/gallery.py): listed only with the maintainers' signature and only
while games people made are on, the file held to what was signed before anyone
sees it, added only as the fingerprint the admin reviewed, a newer one only
offered, and a withdrawn one never played again.

The gallery is a stand-in served by httpx's MockTransport, and the project's
key is a test key put in place of the shipped one.
"""

from __future__ import annotations

import hashlib
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from homeframe.games.packages.package import GamePackage
from homeframe.games.sessions import GameError, games_of
from homeframe.packages.gallery import game_facts
from homeframe.tiles import signing
from tests.conftest import AdminClient, without_session
from tests.integration.test_backup_game_packages import _restore
from tests.integration.test_chores_rewards_api import as_panel
from tests.integration.test_gallery_tiles_api import BASE, _png
from tests.integration.test_game_packages_api import (  # noqa: F401 - fixtures
    ctx,
    on,
    packages,
    panel_token,
    settings,
)
from tests.unit.test_game_signing import game, signed, signer  # noqa: F401 - a fixture

FILE = "odd-socks/odd-socks.hfgame"
GAMES = "/api/games/packages"


def entry(one: GamePackage, private: Ed25519PrivateKey, **over: Any) -> dict[str, Any]:
    blob = one.to_zip()
    record = signed(private, one)
    return {
        "id": "odd-socks", "kind": "game", "title": "Odd socks", "author": "a-neighbor",
        "description": "Find the other sock.", "devices": ["wall", "phone"], "requires": [],
        "license": "MIT",
        "package": {"path": FILE, "sha256": hashlib.sha256(blob).hexdigest(), "size": len(blob)},
        "preview": {"path": "odd-socks/preview.png", "width": 1200, "height": 750, "alt": "A."},
        "demo": None, "based_on": None,
        "game": {"version": one.manifest.version, "fingerprint": one.hash, "key": record["key"],
                 "signature": record["signature"], **game_facts(one.manifest)},
        **over,
    }


class Stand:
    def __init__(self, private: Ed25519PrivateKey) -> None:
        self.private = private
        self.seen: list[httpx.Request] = []
        self.revoked: list[Any] = []
        self.publish(game())

    def publish(self, one: GamePackage) -> None:
        self.one = one
        self.files = {FILE: one.to_zip(), "odd-socks/preview.png": _png()}
        self.entries = [entry(one, self.private)]

    def serve(self, blob: bytes) -> None:
        """Other bytes under the same name, the list's checksum put right."""
        self.files[FILE] = blob
        self.entries[0]["package"].update(
            sha256=hashlib.sha256(blob).hexdigest(), size=len(blob))

    @property
    def paths(self) -> list[str]:
        return [r.url.path.removeprefix("/homeframe/gallery/") for r in self.seen]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        path = self.paths[-1]
        if path == "index.json":
            return httpx.Response(200, json={
                "format": "homeframe-gallery-index/v1", "entries": self.entries,
                "revoked_games": self.revoked})
        if path in self.files:
            return httpx.Response(200, content=self.files[path])
        return httpx.Response(404)


@pytest.fixture
def stand(admin_client: AdminClient, packages, signer, monkeypatch) -> Stand:  # noqa: F811
    monkeypatch.setenv("HOMEFRAME_GALLERY_URL", BASE)
    served = Stand(signer)
    admin_client.raw.app.state.gallery_transport = httpx.MockTransport(served)
    on_ = admin_client.put("/api/features/community_gallery", json={"enabled": True})
    assert on_.status_code == 200, on_.text
    return served


def listing(client: AdminClient) -> dict[str, Any]:
    out = client.get("/api/gallery", params={"fresh": "true"})
    assert out.status_code == 200, out.text
    return out.json()


def review(client: AdminClient):
    return client.post("/api/gallery/odd-socks/game", json={})


def install(client: AdminClient, fingerprint: str):
    return client.post("/api/gallery/odd-socks/game/install", json={"fingerprint": fingerprint})


def added(client: AdminClient) -> list[dict[str, Any]]:
    return client.get(GAMES).json()["games"]


def test_a_signed_game_is_listed_with_what_its_card_says(admin_client, stand: Stand) -> None:
    body = listing(admin_client)
    (one,) = body["entries"]
    assert one["kind"] == "game" and one["installed"] is False and one["tile"] is None
    assert one["game"] == {
        "version": "1.0.0", "fingerprint": stand.one.hash, "min_players": 2, "max_players": 6,
        "languages": ["en", "de"],
        "words": {"de": {"name": "Einzelne Socken", "description": "Finde die zweite Socke."}},
        "installed_version": None, "update": False,
    }
    assert body["games_on"] is True and body["unsigned_games"] == 0
    assert body["language"] == "en-US"
    # Listing downloads no game, and the request says nothing about the house.
    assert stand.paths == ["index.json"]
    sent = stand.seen[0]
    assert sent.headers["user-agent"] == "Homeframe-gallery" and not sent.url.query
    assert not {"cookie", "referer", "authorization"} & set(sent.headers)


def test_the_gallery_is_asked_only_when_its_page_is_opened(admin_client, stand: Stand) -> None:
    assert added(admin_client) == []
    assert stand.seen == []


def test_games_are_left_out_while_games_people_made_are_off(admin_client, stand: Stand) -> None:
    admin_client.put("/api/features/game_packages", json={"enabled": False})
    body = listing(admin_client)
    assert body["entries"] == [] and body["games_on"] is False and body["unsigned_games"] == 0
    assert review(admin_client).status_code == 409
    assert install(admin_client, stand.one.hash).status_code == 409
    assert FILE not in stand.paths


@pytest.mark.parametrize("spoil", [
    lambda e, s: e["game"].update(version="1.0.1"),
    lambda e, s: e["game"].update(fingerprint="ab" * 32),
    lambda e, s: e["game"].pop("signature"),
    lambda e, s: e["game"].update(signed(Ed25519PrivateKey.generate(), s.one)),
    # The same words signed as a tile's.
    lambda e, s: e["game"].update(signing.sign(s.private, "odd-socks", "1.0.0", s.one.hash)),
], ids=["other-version", "other-fingerprint", "none", "a-strangers", "a-tiles"])
@pytest.mark.adversarial
def test_without_a_good_signature_it_is_never_shown_nor_fetched(
    admin_client, stand: Stand, spoil
) -> None:
    spoil(stand.entries[0], stand)
    body = listing(admin_client)
    assert body["entries"] == [] and body["unsigned_games"] + body["skipped"] == 1
    assert review(admin_client).status_code in (404, 422)
    assert install(admin_client, stand.one.hash).status_code in (404, 422)
    assert FILE not in stand.paths and added(admin_client) == []


def test_reviewing_adds_nothing_and_adding_marks_it_reviewed(admin_client, stand: Stand) -> None:
    out = review(admin_client)
    assert out.status_code == 200, out.text
    body = out.json()
    assert body["game"]["hash"] == stand.one.hash and body["installed"] is False
    assert body["gallery"]["reviewed"] is True and body["replaces"] is None
    assert added(admin_client) == []
    done = install(admin_client, stand.one.hash)
    assert done.status_code == 201, done.text
    (one,) = added(admin_client)
    assert one["reviewed"] is True and one["revoked"] is None
    assert listing(admin_client)["entries"][0]["installed"] is True


def test_the_same_game_from_a_file_is_not_reviewed(admin_client, stand: Stand) -> None:
    blob = stand.one.to_zip()
    looked = admin_client.post(f"{GAMES}/inspect", content=blob).json()
    assert "gallery" not in looked and looked["revoked"] is None
    assert admin_client.post(f"{GAMES}?hash={stand.one.hash}", content=blob).status_code == 201
    assert added(admin_client)[0]["reviewed"] is False


@pytest.mark.adversarial
def test_bytes_that_are_not_the_signed_ones_are_refused(admin_client, stand: Stand) -> None:
    # Other code under the signed name, the list's checksum put right.
    stand.serve(game(screen=b"other();\n").to_zip())
    out = review(admin_client)
    assert out.status_code == 422 and out.json()["code"] == "mismatch"
    assert install(admin_client, stand.one.hash).status_code == 422
    # The signed file, but not the one the list's checksum names.
    stand.publish(game())
    stand.files[FILE] = game(version="1.0.1").to_zip()
    listing(admin_client)
    assert review(admin_client).status_code == 409
    assert added(admin_client) == []


@pytest.mark.adversarial
def test_a_card_that_says_other_than_the_signed_file_is_refused(
    admin_client, stand: Stand
) -> None:
    stand.entries[0]["game"]["languages"] = ["en", "ar"]
    assert len(listing(admin_client)["entries"]) == 1
    assert review(admin_client).status_code == 422
    assert install(admin_client, stand.one.hash).status_code == 422


@pytest.mark.adversarial
def test_a_file_too_big_is_not_downloaded(admin_client, stand: Stand) -> None:
    stand.serve(b"x" * (256 * 1024 + 1))
    out = review(admin_client)
    assert out.status_code == 422 and "bigger than 256 KB" in out.json()["detail"]
    assert out.json()["code"] == "too_big"
    assert FILE not in stand.paths
    # Nor is more read than the list said there is.
    stand.publish(game())
    stand.files[FILE] = b"x" * 1_000_000
    listing(admin_client)
    assert review(admin_client).status_code == 502
    assert added(admin_client) == []


def test_only_what_was_looked_at_is_added(admin_client, stand: Stand) -> None:
    other = install(admin_client, "ab" * 32)
    assert other.status_code == 409 and other.json()["code"] == "changed"
    assert admin_client.post("/api/gallery/odd-socks/stage", json={}).status_code == 422
    assert admin_client.post("/api/gallery/odd-socks/tile", json={}).status_code in (404, 409)
    assert added(admin_client) == []


def test_an_update_is_offered_and_says_what_it_changes(admin_client, stand: Stand) -> None:
    assert install(admin_client, stand.one.hash).status_code == 201
    first = stand.one.hash
    stand.publish(game(version="1.10.0", max_players=8, changes="Room for eight."))
    facts = listing(admin_client)["entries"][0]["game"]
    assert facts["update"] is True and facts["installed_version"] == "1.0.0"
    assert added(admin_client)[0]["hash"] == first  # offered, not added
    body = review(admin_client).json()
    assert body["game"]["changes"] == "Room for eight."
    assert (body["replaces"]["version"], body["replaces"]["max_players"]) == ("1.0.0", 6)
    assert body["replaces"]["reviewed"] is True
    assert install(admin_client, stand.one.hash).status_code == 201
    (one,) = added(admin_client)
    assert one["version"] == "1.10.0" and one["reviewed"] is True
    # An older one in the list is no update.
    stand.publish(game(version="1.9.0"))
    assert listing(admin_client)["entries"][0]["game"]["update"] is False


def test_a_withdrawn_game_ends_and_stays_out(
    admin_client, stand: Stand, panel_token, ctx  # noqa: F811
) -> None:
    assert install(admin_client, stand.one.hash).status_code == 201
    with without_session(admin_client) as raw:
        token = raw.post("/api/games/screens", json={},
                         headers=as_panel(raw, panel_token)).json()["token"]
    games = games_of(ctx)
    session = games.open(games.screen(token), "pkg:odd-socks", None, runs=True)
    stand.revoked = [signing.sign_revocation(stand.private, stand.one.hash, "security", "game")]
    body = listing(admin_client)
    assert body["games_withdrawn"] == 1 and body["entries"] == []
    assert session.id not in games.sessions
    with pytest.raises(GameError):
        games.open(games.screen(token), "pkg:odd-socks", None, runs=True)
    (one,) = added(admin_client)
    assert one["revoked"] == "security"
    assert admin_client.get(f"{GAMES}/export/odd-socks").status_code == 404
    assert admin_client.get("/api/backup").json()["game_packages"] == []
    blob = stand.one.to_zip()
    assert admin_client.post(f"{GAMES}/inspect", content=blob).json()["revoked"] == "security"
    assert admin_client.post(f"{GAMES}?hash={stand.one.hash}", content=blob).status_code == 422
    # Dropped from the list, it stays withdrawn; the admin can take it away.
    stand.revoked = []
    assert listing(admin_client)["games_withdrawn"] == 0
    assert review(admin_client).status_code == 409
    assert admin_client.delete(f"{GAMES}/odd-socks").status_code == 200


@pytest.mark.adversarial
def test_a_withdrawal_not_signed_for_games_is_ignored(admin_client, stand: Stand) -> None:
    assert install(admin_client, stand.one.hash).status_code == 201
    stand.revoked = [
        {"fingerprint": stand.one.hash, "reason": "security"},
        signing.sign_revocation(stand.private, stand.one.hash, "security"),  # a tile's
        signing.sign_revocation(Ed25519PrivateKey.generate(), stand.one.hash, "broken", "game"),
    ]
    body = listing(admin_client)
    assert body["games_withdrawn"] == 0 and len(body["entries"]) == 1
    assert added(admin_client)[0]["revoked"] is None


def test_a_backup_brings_back_a_reviewed_game_as_reviewed(
    admin_client, stand: Stand, tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("HOMEFRAME_TV_DATA", str(tmp_path / "fresh" / "tv"))
    assert install(admin_client, stand.one.hash).status_code == 201
    export = admin_client.get("/api/backup").json()
    [row] = export["game_packages"]
    assert set(row["signature"]) == {"key", "signature"}
    _body, store = _restore(tmp_path, export)
    assert store.reviewed(store.get("odd-socks")) is True
    # A signature somebody wrote into the backup makes nothing reviewed.
    row["signature"] = signed(Ed25519PrivateKey.generate(), stand.one)
    (tmp_path / "again").mkdir()
    monkeypatch.setenv("HOMEFRAME_TV_DATA", str(tmp_path / "again" / "fresh" / "tv"))
    _body, store = _restore(tmp_path / "again", export)
    assert store.get("odd-socks") is not None
    assert store.reviewed(store.get("odd-socks")) is False
