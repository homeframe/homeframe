"""Games other people wrote (#355, docs/GAME-PACKAGES.md): the file an admin
adds, the frames they play in, and what this server lets a game and a phone
say. Every package and every message here is taken for hostile."""

from __future__ import annotations

import io
import json
import random
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from homeframe.games.contract import Seat, Table
from homeframe.games.packages import frame, rules
from homeframe.games.packages.manifest import ManifestError, parse
from homeframe.games.packages.package import (
    MAX_ZIP_BYTES,
    PackageRefused,
    build,
    read,
)
from homeframe.games.packages.rules import BadUpdate, PackagedGame
from homeframe.games.packages.store import GameStore
from homeframe.tiles import frame as tile_frame
from homeframe.tiles import package as tiles

ROOT = Path(__file__).resolve().parents[3]
EXAMPLE = ROOT / "examples" / "games" / "only-one"

MANIFEST = {"schema": "homeframe-game/v1", "id": "test-game", "name": "Test game",
            "version": "1.0.0", "api": 1, "author": "Alex", "license": "MIT"}


def manifest(**changes) -> bytes:
    return json.dumps({**MANIFEST, **changes}).encode()


def package(screen: bytes = b"1;", phone: bytes = b"2;", **changes):
    return build(manifest(**changes), screen, phone)


def zipped(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return out.getvalue()


def files(**more: bytes) -> dict[str, bytes]:
    return {"manifest.json": manifest(), "screen.js": b"1;", "phone.js": b"2;", **more}


# --- the file ------------------------------------------------------------------------


def test_a_package_is_read_and_goes_out_as_it_came() -> None:
    found = read(zipped(files()))
    assert found.manifest.id == "test-game" and found.screen == b"1;" and found.phone == b"2;"
    assert read(found.to_zip()).hash == found.hash
    assert package(screen=b"1;2;", phone=b"3;").hash != package(screen=b"1;", phone=b"2;3;").hash


@pytest.mark.parametrize("name", [
    "../screen.js", "/etc/passwd", "a/../../screen.js", "..\\screen.js", "assets/screen.js",
    "screen.js/", "index.html", "tile.js", "tile.css", "SCREEN.JS", "screen.js\n", ".htaccess",
    "phone.html", "picture.svg", "lib.wasm",
])
def test_a_zip_with_any_other_name_is_refused(name: str) -> None:
    with pytest.raises(PackageRefused, match="only; this file also has"):
        read(zipped(files(**{name: b"x"})))


def test_a_name_twice_a_file_missing_and_a_tile_are_refused() -> None:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive, pytest.warns(UserWarning):
        for name, data in [*files().items(), ("screen.js", b"other")]:
            archive.writestr(name, data)
    with pytest.raises(PackageRefused, match="twice"):
        read(out.getvalue())
    for name in files():
        short = files()
        del short[name]
        with pytest.raises(PackageRefused, match=f"no {name}"):
            read(zipped(short))
    with pytest.raises(PackageRefused, match="not a game file"):
        read(b"not a zip")
    with pytest.raises(tiles.PackageRefused):
        tiles.read(zipped(files()))  # nor is a game ever a tile


def test_sizes_are_held_before_and_while_inflating() -> None:
    with pytest.raises(PackageRefused, match="bigger than 256 KB"):
        read(b"x" * (MAX_ZIP_BYTES + 1))
    # A bomb: small on the wire, far over the cap once inflated.
    with pytest.raises(PackageRefused, match="phone.js is bigger than 64 KB"):
        read(zipped(files(**{"phone.js": b" " * 5_000_000})))
    # And one whose directory lies about it.
    data = zipped(files(**{"phone.js": b"/" * 200_000}))
    lied = data.replace((200_000).to_bytes(4, "little"), (10).to_bytes(4, "little"))
    with pytest.raises(PackageRefused):
        read(lied)


def test_a_script_is_utf8_text_with_something_in_it() -> None:
    for bad in (b"", b"  \n"):
        with pytest.raises(PackageRefused, match="screen.js is empty"):
            package(screen=bad)
    with pytest.raises(PackageRefused, match="not UTF-8"):
        package(phone=b"\x89PNG\xff\xfe")


@pytest.mark.parametrize(("changes", "says"), [
    ({"id": "../../etc"}, "id"), ({"id": "a"}, "id"), ({"id": "x" * 41}, "id"),
    ({"id": "Upper"}, "id"), ({"id": "test-game\n"}, "id"),
    ({"name": ""}, "name"), ({"name": "   "}, "name"), ({"name": "x\u202ecod.exe"}, "reorders"),
    ({"version": "1"}, "version"), ({"api": 2}, "game API 2"), ({"api": True}, "api"),
    ({"min_players": 0}, "min_players"), ({"max_players": 9}, "max_players"),
    ({"min_players": 5, "max_players": 2}, "max_players is below"),
    ({"translations": {"../x": {"name": "x"}}}, "language tag"),
    # There is nothing to ask for, and no word for paying.
    ({"pays": True}, "pays"), ({"household_data": True}, "household_data"),
    ({"photos": True}, "photos"), ({"entities": []}, "entities"),
    ({"permissions": ["network"]}, "permissions"),
])
def test_a_bad_manifest_is_refused_with_a_sentence(changes: dict, says: str) -> None:
    with pytest.raises(ManifestError, match=says):
        parse(manifest(**changes))


def test_a_manifest_that_is_not_one_is_refused() -> None:
    for raw in (b"[]", b"nope", b"[" * 15_000, b" " * 17_000, b"\xff\xfe",
                manifest(schema="homeframe-tile/v1")):
        with pytest.raises(ManifestError):
            parse(raw)


def test_the_example_is_valid_and_the_pack_script_agrees_on_the_hash(tmp_path: Path) -> None:
    out = subprocess.run(  # noqa: S603
        [sys.executable, str(ROOT / "scripts" / "pack-tile.py"), str(EXAMPLE), str(tmp_path)],
        check=True, capture_output=True, text=True).stdout
    found = read((tmp_path / "only-one-1.0.0.hfgame").read_bytes())
    assert f"fingerprint {found.hash}" in out
    assert set(found.manifest.translations) == {"ar", "de", "sv"}


# --- the store -----------------------------------------------------------------------


def test_the_store_keeps_one_version_and_serves_only_what_was_added(tmp_path: Path) -> None:
    store = GameStore(tmp_path / "games")
    first, second = package(), package(screen=b"3;", version="1.1.0")
    assert store.install(first) is True and store.install(first) is False
    assert store.install(second) is True
    assert [p.hash for p in store.list()] == [second.hash]
    (tmp_path / "games" / "test-game" / "phone.js").write_bytes(b"edited")
    assert store.get("test-game") is None and store.list() == []
    assert store.remove("test-game") is True and store.remove("test-game") is False


@pytest.mark.parametrize("bad", ["..", "../x", "a/b", "", "x" * 41, "test-game\n", ".test.new"])
def test_the_store_never_builds_a_path_from_a_bad_id(tmp_path: Path, bad: str) -> None:
    store = GameStore(tmp_path / "games")
    (tmp_path / "x").mkdir()
    store.install(package())
    assert store.get(bad) is None and store.remove(bad) is False and store.problem(bad) is None
    assert (tmp_path / "x").is_dir()


def test_the_store_is_capped_and_keeps_why_one_was_stopped(
        tmp_path: Path, monkeypatch) -> None:
    store = GameStore(tmp_path)
    one = package()
    store.install(one)
    store.stopped(one, "flood")
    assert store.problem("test-game")["reason"] == "flood"
    store.stopped(one, "<b>made up</b>")
    assert store.problem("test-game")["reason"] == "flood"
    store.install(package(version="1.0.1"))
    assert store.problem("test-game") is None  # the new version has not been stopped
    store.stopped(one, "load")
    assert store.problem("test-game") is None  # and the old one's news is not its own
    monkeypatch.setattr("homeframe.games.packages.store.MAX_GAMES", 1)
    with pytest.raises(PackageRefused, match="At most 1"):
        store.install(package(id="another-game"))


class Stopped(BaseException):
    """The process ends here: nothing after it runs."""


@pytest.mark.parametrize("dies", ["before", "between", "after"])
def test_an_update_that_stops_halfway_loses_no_game(tmp_path: Path, monkeypatch, dies) -> None:
    first, second = package(), package(screen=b"3;", version="1.1.0")
    GameStore(tmp_path).install(first)
    rename = Path.rename

    def stops(self: Path, target: Path):
        new = self.name.endswith(".new")
        if (dies == "before" and not new) or (dies == "between" and new):
            raise Stopped
        out = rename(self, target)
        if dies == "after" and new:
            raise Stopped
        return out

    with monkeypatch.context() as patch, pytest.raises(Stopped):
        patch.setattr(Path, "rename", stops)
        GameStore(tmp_path).install(second)
    kept = second if dies == "after" else first
    # A new start, whichever is asked first.
    assert GameStore(tmp_path).get("test-game").hash == kept.hash
    again = GameStore(tmp_path)
    assert [p.hash for p in again.list()] == [kept.hash]
    assert not list(tmp_path.glob(".*.old"))
    again.install(package(version="1.2.0"))
    assert again.get("test-game").manifest.version == "1.2.0"
    assert [p.name for p in tmp_path.iterdir()] == ["test-game"]


def test_a_disk_that_refuses_the_new_one_keeps_the_old(tmp_path: Path, monkeypatch) -> None:
    store = GameStore(tmp_path)
    store.install(package())
    rename = Path.rename

    def full(self: Path, target: Path):
        if self.name.endswith(".new"):
            raise OSError("no space left")
        return rename(self, target)

    with monkeypatch.context() as patch, pytest.raises(OSError, match="no space"):
        patch.setattr(Path, "rename", full)
        store.install(package(version="1.1.0"))
    assert store.get("test-game").manifest.version == "1.0.0"


def test_a_removed_game_does_not_come_back(tmp_path: Path) -> None:
    store = GameStore(tmp_path)
    store.install(package())
    (tmp_path / "test-game").rename(tmp_path / ".test-game.old")  # stopped halfway
    assert store.remove("test-game") is True
    assert store.list() == [] and GameStore(tmp_path).list() == []


def test_packages_are_read_once_until_their_files_change(tmp_path: Path, monkeypatch) -> None:
    store = GameStore(tmp_path)
    store.install(package())
    reads = []
    real = GameStore._read
    monkeypatch.setattr(GameStore, "_read",
                        lambda self, *a: reads.append(a[0]) or real(self, *a))
    for _ in range(5):
        assert len(store.list()) == 1
    assert reads == ["test-game"]
    store.install(package(version="1.1.0"))
    assert [p.manifest.version for p in store.list()] == ["1.1.0"]
    script = tmp_path / "test-game" / "screen.js"
    before = script.stat().st_mtime_ns
    while script.stat().st_mtime_ns == before:  # until the file system's clock has ticked
        script.write_bytes(b"9;")  # the same size, by hand
    assert store.list() == []
    store.remove("test-game")
    assert store.get("test-game") is None


# --- the frames ----------------------------------------------------------------------


def test_the_frame_that_runs_a_game_has_the_tiles_own_policy() -> None:
    hostile = b"</script><script>alert(1)</script>"
    html, policy = frame.runs(package(screen=hostile, phone=b"phoneCode()"))
    for rule in ("default-src 'none'", "worker-src blob:", "frame-src 'none'",
                 "form-action 'none'", "base-uri 'none'", "webrtc 'block'",
                 "sandbox allow-scripts"):
        assert rule in policy.split("; ")
    assert "unsafe" not in policy and "http" not in policy and "connect-src" not in policy
    # Nothing of the package is in the page as markup or as a script of the page's.
    assert "alert(1)" not in html and "phoneCode" not in html
    assert frame.headers is tile_frame.headers


def test_a_phones_frame_holds_no_game_and_can_start_no_worker() -> None:
    html, policy = frame.draws()
    assert "worker-src 'none'" in policy.split("; ") and "blob:" not in policy
    assert "hf-code&quot;" not in html and "octet-stream" not in html
    assert "sandbox allow-scripts" in policy


def test_a_tiles_frame_is_told_nothing_of_games() -> None:
    tile = tiles.build(json.dumps({"schema": "homeframe-tile/v1", "id": "some-tile", "name": "T",
                                   "version": "1.0.0", "api": 2}).encode(), b"1;")
    html, _policy = tile_frame.document(tile)
    assert "var HomeframeGame =" not in html


# --- a round -------------------------------------------------------------------------


@pytest.fixture
def table():
    game = PackagedGame(package())
    state = game.start(Table(players=[Seat("aa"), Seat("bb", kid=True)], options={},
                             rng=random.Random(1)), 0)  # noqa: S311
    return game, state


BUTTON = {"type": "button", "id": "go", "label": "Go"}


def test_a_seat_is_a_number_and_a_package_never_pays(table) -> None:
    game, state = table
    assert state["seats"] == {"aa": "p1", "bb": "p2"}
    assert game.manifest.pays is False and game.manifest.household_data is False
    assert game.manifest.photos is False and game.results(state) == {}
    game.leave(state, "aa")
    game.join(state, Seat("cc"), 0)
    assert state["seats"] == {"bb": "p2", "cc": "p3"}  # a leaver's number is not given again


def test_a_phone_is_sent_its_own_tree_and_no_other(table) -> None:
    game, state = table
    secret = {"type": "text", "text": "only for p1"}
    assert game.update(state, {"type": "game", "phones": {"p1": secret}}) == {"aa"}
    assert game.private(state, "aa", 0)["tree"] == secret
    assert game.private(state, "bb", 0)["tree"] is None
    assert "only for p1" not in json.dumps([game.private(state, "bb", 0), game.shared(state, 0)])
    # The same again changes nobody's phone; a seat that is nobody's is dropped.
    assert game.update(state, {"type": "game", "phones": {"p1": secret, "p7": BUTTON}}) == set()
    assert "p7" not in state["trees"]


def test_a_press_is_only_of_what_that_phone_was_shown(table) -> None:
    game, state = table
    game.update(state, {"type": "game", "phones": {
        "p1": {"type": "column", "children": [
            BUTTON, {"type": "toggle", "id": "flip", "on": False},
            {"type": "slider", "id": "bet", "value": 5, "min": 1, "max": 9},
            {"type": "button", "id": "off", "label": "x", "disabled": True}]},
        "p2": {"type": "button", "id": "theirs", "label": "x"}}})
    assert game.press(state, "aa", {"id": "go"}) == {"seat": "p1", "id": "go"}
    assert game.press(state, "aa", {"id": "flip", "value": True}) == {
        "seat": "p1", "id": "flip", "value": True}
    assert game.press(state, "aa", {"id": "bet", "value": 9}) == {
        "seat": "p1", "id": "bet", "value": 9}
    # A seat in the message is not read: it is the token's.
    assert game.press(state, "aa", {"id": "go", "seat": "p2"}) == {"seat": "p1", "id": "go"}
    for move in ({"id": "theirs"}, {"id": "off"}, {"id": "nope"}, {"id": ["go"]}, {},
                 {"id": "go", "value": 1}, {"id": "go", "value": {"a": 1}},
                 {"id": "flip", "value": 1}, {"id": "flip"}, {"id": "bet", "value": 10},
                 {"id": "bet", "value": True}, {"id": "bet", "value": float("nan")},
                 {"id": "bet", "value": 10**400}, {"id": "bet", "value": float("inf")},
                 {"id": "bet", "value": "5"}):
        assert game.press(state, "aa", move) is None, move
    assert game.press(state, "nobody", {"id": "go"}) is None


DEEP = {"type": "row", "children": []}
for _ in range(7):
    DEEP = {"type": "row", "children": [DEEP]}


@pytest.mark.parametrize("message", [
    {"phones": []}, {"phones": {f"p{n}": None for n in range(1, 10)}},
    {"phones": {"p1": "text"}}, {"phones": {"p1": {"type": "iframe", "src": "http://x"}}},
    {"phones": {"p1": {"type": ["text"]}}},
    {"phones": {"p1": {"type": "text", "text": {"a": 1}}}},
    {"phones": {"p1": {"type": "text", "text": "x" * 161}}},
    {"phones": {"p1": {"type": "text", "text": "\ud800"}}},  # cannot be sent: would end a socket
    {"phones": {"p1": {"type": "text", "text": "x", "size": float("inf")}}},
    {"phones": {"p1": {"type": "row", "children": [BUTTON, BUTTON]}}},
    {"phones": {"p1": {"type": "row", "children": [{"type": "text", "text": "x"}] * 64}}},
    {"phones": {"p1": {"type": "row", "children": [
        {"type": "text", "text": "x" * 160}] * 60}}},
    {"phones": {"p1": DEEP}},
    {"phones": {"p1": {"type": "text", "text": "x", "size": 10**400}}}, {"save": 10**400},
    {"scores": {"p1": 10**400}}, {"save": float("-inf")},
    {"scores": {"p1": 1.5}}, {"scores": {"p1": True}}, {"scores": {"p1": 10**9}},
    {"scores": {"p1": "5"}}, {"scores": [1]},
    {"save": "x" * 9000}, {"save": {"__proto__": 1}}, {"save": float("nan")},
    {"save": [[[[[[[1]]]]]]]}, {"save": {"a": "\udfff"}},
    {"over": "yes"}, {"pay": {"p1": 50}}, {"points": 5}, {"url": "http://x"},
])
def test_an_update_that_breaks_the_rules_changes_nothing(table, message: dict) -> None:
    game, state = table
    before = json.dumps(state)
    with pytest.raises(BadUpdate):
        game.update(state, {"type": "game", "round": 1, **message})
    assert json.dumps(state) == before


def test_scores_are_by_player_and_over_is_final(table) -> None:
    game, state = table
    game.update(state, {"type": "game", "scores": {"p1": 3, "p9": 50}, "save": {"n": [1, "a"]}})
    assert game.scores(state) == {"aa": 3, "bb": 0} and state["saved"] == {"n": [1, "a"]}
    assert not game.over(state)
    game.update(state, {"type": "game", "over": True})
    assert game.over(state)


def test_the_limits_are_the_same_in_the_frame_and_here() -> None:
    script = frame._asset("game.js")
    for name, value in (("tree", rules.MAX_TREE), ("save", rules.MAX_SAVE),
                        ("depth", rules.MAX_DEPTH), ("score", rules.MAX_SCORE)):
        assert f"{name}: {value}" in script
    tree = tile_frame._asset("tree.js")
    assert f"nodes: {rules.MAX_NODES}, depth: {rules.MAX_DEPTH}" in tree
    for node in rules.NODES:
        assert f"    {node}: {{" in tree
