"""Reviewed gallery games (docs/GAME-PACKAGES.md, "Sharing a game"): the
maintainers' signature, the store's kept signature and withdrawn games, a game
entry's check, and the commands a maintainer runs. The key is a test key put in
place of the shipped one; the game is made up."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PIL import Image

from homeframe.core.safepath import PathEscape
from homeframe.games.packages.package import GamePackage, PackageRefused, build
from homeframe.games.packages.store import GameStore
from homeframe.packages import gallery
from homeframe.tiles import signing

MANIFEST: dict[str, Any] = {
    "schema": "homeframe-game/v1", "id": "odd-socks", "name": "Odd socks", "version": "1.0.0",
    "api": 1, "author": "a-neighbor", "license": "MIT", "description": "Find the other sock.",
    "min_players": 2, "max_players": 6, "languages": ["en", "de"],
    "translations": {"de": {"name": "Einzelne Socken", "description": "Finde die zweite Socke."}},
}


def game(screen: bytes = b"game.start(function () {});\n", phone: bytes = b"var a = 1;\n",
         **changes: Any) -> GamePackage:
    return build(json.dumps({**MANIFEST, **changes}).encode(), screen, phone)


@pytest.fixture
def signer(monkeypatch: pytest.MonkeyPatch) -> Ed25519PrivateKey:
    private = Ed25519PrivateKey.generate()
    raw = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    trusted = {signing.key_id(private.public_key()): base64.b64encode(raw).decode()}
    monkeypatch.setattr(signing, "TRUSTED_KEYS", trusted)
    return private


def signed(private: Ed25519PrivateKey, one: GamePackage) -> dict[str, str]:
    return signing.sign(private, one.manifest.id, one.manifest.version, one.hash, "game")


# --- the signature ---------------------------------------------------------------------


def test_a_tiles_signature_is_never_a_games(signer) -> None:
    claim = ("odd-socks", "1.0.0", "a" * 64)
    for made, other in (("tile", "game"), ("game", "tile")):
        record = signing.sign(signer, *claim, made)
        assert signing.verify(*claim, record["key"], record["signature"], kind=made)
        assert not signing.verify(*claim, record["key"], record["signature"], kind=other)
        assert signing.read_record(record, made) and signing.read_record(record, other) is None
        gone = signing.sign_revocation(signer, "a" * 64, "broken", made)
        assert signing.verify_revocation(*gone.values(), kind=made)
        assert not signing.verify_revocation(*gone.values(), kind=other)


def test_reviewed_only_while_the_signature_verifies(tmp_path: Path, signer, monkeypatch) -> None:
    store, one = GameStore(tmp_path), game()
    store.install(one)
    assert store.reviewed(one) is False
    stranger = signed(Ed25519PrivateKey.generate(), one)
    assert store.keep_signature(one, stranger) is False
    assert store.keep_signature(one, signed(signer, game(version="1.0.1"))) is False
    assert store.reviewed(one) is False
    assert store.keep_signature(one, signed(signer, one)) is True
    assert store.reviewed(one) is True and store.get("odd-socks") is not None
    # Another file in its place, and it is a file again.
    store.install(game(version="1.1.0"))
    assert store.reviewed(store.get("odd-socks")) is False
    store.install(one)
    assert store.reviewed(one) is False
    store.keep_signature(one, signed(signer, one))
    monkeypatch.setattr(signing, "TRUSTED_KEYS", {})
    assert store.reviewed(one) is False


def test_a_withdrawn_game_is_kept_out_for_good(tmp_path: Path) -> None:
    store, one = GameStore(tmp_path), game()
    store.install(one)
    assert store.revoke({one.hash: "security", "junk": "security", "b" * 64: "because"}) == [
        one.hash]
    assert store.revoke({one.hash: "broken"}) == []
    assert store.get("odd-socks") is None and store.list() == []
    assert [g.hash for g in store.list(revoked=True)] == [one.hash]
    assert store.revoked(one.hash) == "security"
    with pytest.raises(PackageRefused, match="withdrew"):
        store.install(one)
    # Its fixed version takes its place; the old one stays out.
    store.install(game(version="1.0.1"))
    assert store.get("odd-socks").manifest.version == "1.0.1"
    assert store.remove("odd-socks") is True
    with pytest.raises(PackageRefused, match="withdrew"):
        store.install(one)


# --- the entry's check -------------------------------------------------------------------


def entry(tmp_path: Path, one: GamePackage, **meta_over: Any) -> Path:
    folder = tmp_path / "odd-socks"
    (folder / "source").mkdir(parents=True)
    meta = {
        "format": "homeframe-gallery/v1", "id": "odd-socks", "kind": "game", "title": "Odd socks",
        "author": "a-neighbor", "description": "Find the other sock.",
        "devices": ["wall", "phone"], "requires": [], "license": "MIT",
        "package": "odd-socks.hfgame", "preview": "preview.png", "preview_alt": "Two socks.",
        "demo": None, "based_on": None, **meta_over,
    }
    (folder / "gallery.json").write_text(json.dumps(meta))
    (folder / "odd-socks.hfgame").write_bytes(one.to_zip())
    for name, data in one.files:
        (folder / "source" / name).write_bytes(data)
    out = io.BytesIO()
    Image.new("RGB", (1280, 800), (240, 236, 228)).save(out, "PNG")
    (folder / "preview.png").write_bytes(out.getvalue())
    return folder


def problems(tmp_path: Path, one: GamePackage | None = None, **meta_over: Any) -> str:
    return "\n".join(gallery.check_entry(entry(tmp_path, one or game(), **meta_over)))


def test_a_sound_game_waits_until_it_is_signed(tmp_path: Path, signer, capsys) -> None:
    one = game()
    folder = entry(tmp_path, one)
    assert gallery.check_entry(folder) == [] and gallery.waiting(folder) is True
    assert gallery._main(["check", "--root", str(tmp_path)]) == 0
    said = capsys.readouterr().out
    assert "wait odd-socks" in said and "0 of 1 entries can be published" in said
    (folder / "signature.json").write_text(json.dumps(signed(signer, one)))
    assert gallery.check_entry(folder) == [] and gallery.waiting(folder) is False
    assert gallery._main(["check", "--root", str(tmp_path)]) == 0
    assert "ok   odd-socks" in capsys.readouterr().out


@pytest.mark.parametrize("record", [
    lambda s: signing.sign(s, "odd-socks", "1.0.0", game().hash),  # a tile's
    lambda s: signed(Ed25519PrivateKey.generate(), game()),
    lambda s: signed(s, game(version="1.0.1")),
    lambda s: {"format": "homeframe-game-signature/v1"},
], ids=["a-tiles", "a-strangers", "another-versions", "empty"])
def test_a_wrong_signature_is_worse_than_none(tmp_path: Path, signer, record) -> None:
    folder = entry(tmp_path, game())
    (folder / "signature.json").write_text(json.dumps(record(signer)))
    assert any("doesn't verify" in p for p in gallery.check_entry(folder))


def test_the_source_and_the_license_are_held_to_the_file(tmp_path: Path) -> None:
    folder = entry(tmp_path, game(), license="CC-BY-4.0")
    (folder / "source" / "screen.js").write_bytes(b"other;\n")
    (folder / "source" / "notes.txt").write_text("hi")
    said = "\n".join(gallery.check_entry(folder))
    for part in ("source/screen.js isn't what", "phone.js and screen.js only",
                 "a game is licensed", "is licensed MIT"):
        assert part in said


@pytest.mark.parametrize(("changes", "says"), [
    ({"languages": []}, "which languages"),
    ({"languages": ["en", "sv"]}, "speaks sv"),
    ({"author": ""}, "no author"),
    ({"description": ""}, "no description"),
    ({"author": "me@example.com"}, "an email address"),
    ({"changes": "Call 555 010 4477 22"}, "a phone number"),
    ({"translations": {"de": {"name": "<b>x</b>", "description": "y"}}}, "looks like markup"),
])
def test_what_a_manifest_owes_the_gallery(tmp_path: Path, changes: dict, says: str) -> None:
    assert says in problems(tmp_path, game(**changes))


@pytest.mark.parametrize(("code", "says"), [
    (b"fetch('/x');", "asks for the network"),
    (b"new WebSocket(a);", "asks for the network"),
    (b"var a = 'https://example.com/';", "web address"),
    (b"import('x');", "more code"),
    (b"eval(a);", "more code"),
    (b"new Function('a');", "more code"),
    ("var a = '\u202e';".encode(), "hide or reorder"),
    (b"a = [" + b"1," * 300 + b"1];", "longer than 400"),
])
def test_a_script_is_read_for_what_it_has_no_use_for(
    tmp_path: Path, code: bytes, says: str
) -> None:
    said = problems(tmp_path, game(screen=b"var ok = 1;\n" + code + b"\n"))
    assert "screen.js, line 2" in said and says in said


def test_a_game_names_its_screens_and_needs_nothing(tmp_path: Path) -> None:
    said = problems(tmp_path, devices=["tv"], requires=["home_assistant"],
                    demo={"device": "wall"})
    for part in ("devices are wall", "requires nothing", "no demo"):
        assert part in said


def test_a_file_the_importer_refuses_is_refused(tmp_path: Path) -> None:
    folder = entry(tmp_path, game())
    (folder / "odd-socks.hfgame").write_bytes(b"x" * (256 * 1024 + 1))
    assert any("bigger than 256 KB" in p for p in gallery.check_entry(folder))


def test_the_projects_own_game_is_the_starter_and_is_not_marked_reviewed() -> None:
    """gallery/only-one is examples/games/only-one, word for word. Only a
    maintainer's signature publishes it, and that one must verify."""
    root = Path(__file__).resolve().parents[3]
    folder = root / "gallery" / "only-one"
    for name in ("manifest.json", "screen.js", "phone.js"):
        example = root / "examples" / "games" / "only-one" / name
        assert (folder / "source" / name).read_bytes() == example.read_bytes(), (
            f"{name}: pack the gallery's copy again (docs/SUBMIT-TO-GALLERY.md)")
    assert gallery.check_entry(folder) == []


# --- paths ------------------------------------------------------------------------------


def test_a_name_in_an_entry_never_leaves_its_folder(tmp_path: Path, signer) -> None:
    folder = entry(tmp_path, game())
    (tmp_path / "other.hfgame").write_bytes(game().to_zip())
    meta = json.loads((folder / "gallery.json").read_text())
    (folder / "gallery.json").write_text(json.dumps({**meta, "package": "../other.hfgame"}))
    assert gallery.check_entry(folder) != []
    with pytest.raises(PathEscape):
        signing._entry_code(folder)
    assert GameStore(tmp_path).get("../odd-socks") is None


# --- the maintainer's commands -----------------------------------------------------------


def test_the_maintainer_signs_verifies_and_withdraws(
    tmp_path: Path, signer, capsys
) -> None:
    key = tmp_path / "key.pem"
    key.write_bytes(signer.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()))
    root = tmp_path / "gallery"
    one = game()
    folder = entry(root, one)
    assert signing._main(["verify", str(folder)]) == 1
    assert signing._main(["sign", str(key), str(folder)]) == 0
    assert signing._main(["verify", str(folder)]) == 0
    assert gallery.check_entry(folder) == []
    assert signing._main(
        ["revoke", "--game", str(key), one.hash, "broken", "--gallery", str(root)]) == 0
    raw = json.loads((root / "revoked-games.json").read_text())
    assert gallery.check_revoked(root / "revoked-games.json", "game") == []
    assert gallery.parse_revoked({"revoked_games": raw["revoked"]}, "game") == {
        one.hash: "broken"}
    # A game's withdrawal says nothing about tiles.
    assert gallery.parse_revoked({"revoked_tiles": raw["revoked"]}) == {}
    assert not (root / "revoked-tiles.json").exists()
    assert "PRIVATE" not in capsys.readouterr().out
