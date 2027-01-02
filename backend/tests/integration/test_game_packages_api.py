"""Games other people wrote (#355, docs/GAME-PACKAGES.md) over HTTP and the
game socket: off until switched on, added and removed by an admin, run by one
screen, and what a hostile phone, screen or game can and cannot do to the
others. A made-up household."""

from __future__ import annotations

import io
import json
import zipfile

import pytest

from homeframe.games.sessions import games_of
from tests.conftest import AdminClient, without_session
from tests.integration.test_chores_rewards_api import as_panel
from tests.integration.test_games_api import (  # noqa: F401 - fixtures
    WS,
    _join,
    _state,
    _until,
    ctx,
    on,
    panel_token,
    robin,
    settings,
)

URL = "/api/games/packages"
GAME = "pkg:test-game"
GO = {"type": "button", "id": "go", "label": "Go"}


def _file(version: str = "1.0.0", **more: bytes) -> bytes:
    manifest = {"schema": "homeframe-game/v1", "id": "test-game", "name": "Test game",
                "version": version, "api": 1, "author": "Alex"}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in {"manifest.json": json.dumps(manifest).encode(),
                           "screen.js": b"SCREEN_SECRET;", "phone.js": b"2;", **more}.items():
            archive.writestr(name, data)
    return out.getvalue()


@pytest.fixture
def packages(admin_client: AdminClient, on) -> None:  # noqa: F811
    switched = admin_client.put("/api/features/game_packages", json={"enabled": True})
    assert switched.status_code == 200, switched.text


def _add(admin_client: AdminClient, data: bytes):
    looked = admin_client.post(f"{URL}/inspect", content=data)
    assert looked.status_code == 200, looked.text
    return admin_client.post(f"{URL}?hash={looked.json()['game']['hash']}", content=data)


@pytest.fixture
def added(admin_client: AdminClient, packages) -> None:
    assert _add(admin_client, _file()).status_code == 201


@pytest.fixture
def pass_token(admin_client: AdminClient, added, panel_token) -> str:  # noqa: F811
    with without_session(admin_client) as raw:
        return raw.post("/api/games/screens", json={},
                        headers=as_panel(raw, panel_token)).json()["token"]


def _hello(ws, token: str, packages: bool | None = True) -> dict:
    ws.send_json({"type": "hello", "screen": token,
                  **({} if packages is None else {"packages": packages})})
    return ws.receive_json()


def _phone(raw, ws, secret: str, name: str) -> dict:
    joined = _join(raw, {"secret": secret, "name": name}).json()
    ws.send_json({"type": "hello", "player": joined["token"]})
    return joined


def _open(ws, token: str) -> dict:
    assert _hello(ws, token)["type"] == "idle"
    ws.send_json({"type": "open", "game": GAME})
    return _until(ws, _state("lobby"))["session"]


def test_it_is_off_until_a_person_turns_it_on(admin_client, on) -> None:  # noqa: F811
    assert admin_client.get(URL).json() == {"enabled": False, "file_bytes": 256 * 1024,
                                            "games": []}
    assert admin_client.post(f"{URL}/inspect", content=_file()).status_code == 409
    assert admin_client.post(f"{URL}?hash=x", content=_file()).status_code == 409
    assert admin_client.get(f"{URL}/draw").status_code == 404


def test_packages_need_games_on_too(admin_client, packages) -> None:
    admin_client.put("/api/features/party_games", json={"enabled": False})
    assert admin_client.get(URL).json()["enabled"] is False
    assert admin_client.get(f"{URL}/draw").status_code == 404


def test_only_an_admin_adds_lists_exports_and_removes(admin_client, added, panel_token) -> None:  # noqa: F811
    with without_session(admin_client) as raw:
        headers = as_panel(raw, panel_token)
        for call in (raw.get(URL, headers=headers), raw.get(f"{URL}/export/test-game"),
                     raw.post(f"{URL}/inspect", content=_file(), headers=headers),
                     raw.post(f"{URL}?hash=x", content=_file(), headers=headers),
                     raw.delete(f"{URL}/test-game", headers=headers)):
            assert call.status_code in (401, 403)
    assert [g["id"] for g in admin_client.get(URL).json()["games"]] == ["test-game"]


def test_what_was_looked_at_is_what_is_added(admin_client, packages) -> None:
    looked = admin_client.post(f"{URL}/inspect", content=_file()).json()["game"]["hash"]
    other = _file(**{"screen.js": b"swapped;"})
    assert admin_client.post(f"{URL}?hash={looked}", content=other).status_code == 409
    assert admin_client.get(URL).json()["games"] == []
    assert admin_client.post(f"{URL}?hash={looked}", content=_file()).status_code == 201
    newer = admin_client.post(f"{URL}/inspect", content=_file("1.1.0")).json()
    held = newer["replaces"]
    assert (held["name"], held["version"], held["reviewed"]) == ("Test game", "1.0.0", False)
    assert newer["revoked"] is None


@pytest.mark.parametrize("body", [
    b"", b"not a zip", _file(**{"../../evil.js": b"x"}), _file(**{"index.html": b"x"}),
    _file(**{"phone.js": b"\xff\xfe"}),
])
def test_a_bad_file_is_refused_with_a_sentence(admin_client, packages, body: bytes) -> None:
    refused = admin_client.post(f"{URL}/inspect", content=body)
    assert refused.status_code == 422 and refused.json()["detail"].endswith((".", ")"))
    assert admin_client.post(f"{URL}/inspect", content=b"x" * 300_000).status_code == 413


def test_a_screen_that_cannot_run_one_is_not_handed_it(admin_client, pass_token) -> None:
    with without_session(admin_client) as raw:
        with raw.websocket_connect(WS) as ws:  # an app that has never heard of them
            assert GAME not in [g["id"] for g in _hello(ws, pass_token, None)["games"]]
        with raw.websocket_connect(WS) as ws:
            games = {g["id"]: g for g in _hello(ws, pass_token, False)["games"]}
            assert games[GAME]["offered"] is False and games[GAME]["why"] == "no_sandbox"
            ws.send_json({"type": "open", "game": GAME})
            assert _until(ws, lambda m: m["type"] == "refused")["code"] == "no_sandbox"


def test_the_game_is_served_to_its_screens_only(admin_client, pass_token, ctx) -> None:  # noqa: F811
    with without_session(admin_client) as raw, raw.websocket_connect(WS) as screen:
        session = _open(screen, pass_token)
        assert session["package"] == {"name": "Test game", "author": "Alex", "translations": {}}
        page = raw.get(session["frame"])
        assert page.status_code == 200
        assert "sandbox allow-scripts" in page.headers["content-security-policy"]
        assert page.headers["x-content-type-options"] == "nosniff"
        path = session["frame"].split("?")[0]
        for url in (path, f"{path}?k=", f"{path}?k=wrong", f"{path}?k=%C3%A9",
                    f"{URL}/run/other?k=x"):
            assert raw.get(url).status_code == 404
        with raw.websocket_connect(WS) as phone:
            _phone(raw, phone, session["join"], "Sam")
            seen = json.dumps(_until(phone, _state("lobby")))
            # Neither the key nor the frame's address: the game's script can hold the answers.
            key = games_of(ctx).sessions[session["id"]].face_key
            assert "frame" not in seen and key not in seen
        # What a phone draws in says nothing of any game, and runs nothing.
        drawn = raw.get(f"{URL}/draw")
        assert drawn.status_code == 200 and "SCREEN_SECRET" not in drawn.text
        assert "worker-src 'none'" in drawn.headers["content-security-policy"]


def test_a_round_each_phone_its_own_view_and_its_own_presses(
        admin_client, pass_token) -> None:
    with without_session(admin_client) as raw, raw.websocket_connect(WS) as screen:
        session = _open(screen, pass_token)
        with raw.websocket_connect(WS) as sam, raw.websocket_connect(WS) as alex:
            one = _phone(raw, sam, session["join"], "Sam")
            two = _phone(raw, alex, session["join"], "Alex")
            _until(screen, lambda m: len(m["session"]["players"]) == 2)
            screen.send_json({"type": "start"})
            run = _until(screen, lambda m: m["type"] == "run")
            assert run == {"type": "run", "round": 1, "saved": None}
            playing = _until(screen, _state("playing"))
            assert playing["runs"] is True
            assert playing["view"]["seats"] == {one["player"]: "p1", two["player"]: "p2"}
            _until(sam, _state("playing"))
            _until(alex, _state("playing"))

            screen.send_json({"type": "game", "round": 1, "phones": {
                "p1": {"type": "text", "text": "secret of p1"}, "p2": GO}})
            told = _until(sam, lambda m: m["view"]["tree"])
            assert told["view"]["tree"]["text"] == "secret of p1"
            mine = _until(alex, lambda m: m["view"]["tree"])
            assert mine["view"]["tree"] == GO and "secret of p1" not in json.dumps(mine)

            # Sam presses what only Alex was shown, and says to be Alex; then Alex does.
            sam.send_json({"type": "move", "move": {
                "id": "go", "seat": "p2", "player": two["player"]}})
            # Phones say nothing a screen says: no tree, no score, no end.
            sam.send_json({"type": "game", "round": 1, "scores": {"p1": 99}, "over": True})
            sam.send_json({"type": "stopped", "round": 1, "reason": "flood"})
            alex.send_json({"type": "move", "move": {"id": "go"}})
            pressed = _until(screen, lambda m: m["type"] == "input")
            assert pressed == {"type": "input", "round": 1, "seat": "p2", "id": "go"}

            screen.send_json({"type": "game", "round": 1, "scores": {"p2": 4}, "over": True})
            done = _until(screen, _state("results"))["session"]
            assert {p["name"]: p["score"] for p in done["players"]} == {"Sam": 0, "Alex": 4}
            assert done["paid"] == {}


def test_a_kid_of_the_house_earns_nothing_from_a_package(
        admin_client, pass_token, ctx, robin, monkeypatch) -> None:  # noqa: F811
    """The Kids' quiz pays; a package is never asked, whatever it says."""
    from homeframe.games import payouts, store
    from homeframe.games.model import GameSettings
    from homeframe.games.sessions import Who

    store.save(ctx, GameSettings(points_per_right=10, daily_points=100, tv_minutes=60, set_by="u"))
    paid = []
    monkeypatch.setattr(payouts, "pay", lambda *a: paid.append(a) or {})
    games = games_of(ctx)
    session = games.open(games.screen(pass_token), GAME, None, runs=True)
    player, _token = games.join(session, Who(person=robin.id, name="Robin", kid=True))
    games.start(session)
    session.packaged.update(session.state, {
        "type": "game", "scores": {"p1": 1_000_000}, "over": True})
    games._check_over(session)
    assert session.phase == "results" and session.scores == {player.id: 1_000_000}
    assert paid == [] and session.paid == {}


def test_only_the_screen_that_runs_it_speaks_for_it(admin_client, pass_token) -> None:
    with without_session(admin_client) as raw, raw.websocket_connect(WS) as first:
        session = _open(first, pass_token)
        with raw.websocket_connect(WS) as sam:
            _phone(raw, sam, session["join"], "Sam")
            first.send_json({"type": "start"})
            _until(first, lambda m: m["type"] == "run")
            first.send_json({"type": "game", "round": 1, "save": {"turn": 3}, "phones": {"p1": GO}})
            _until(sam, lambda m: (m["view"] or {}).get("tree"))
            # The same screen opened again (a reload) takes the round over, from what was saved.
            with raw.websocket_connect(WS) as again:
                _hello(again, pass_token)
                # (the hello's answer is the hand-over itself)
                assert _until(again, _state("playing"))["runs"] is True
                assert _until(first, lambda m: m.get("runs") is False)
                first.send_json({"type": "game", "round": 1,
                                 "phones": {"p1": {"type": "text", "text": "from the old one"}}})
                again.send_json({"type": "game", "round": 7,
                                 "phones": {"p1": {"type": "text", "text": "another round"}}})
                again.send_json({"type": "game", "round": 1,
                                 "phones": {"p1": {"type": "text", "text": "from the new one"}}})
                seen = _until(sam, lambda m: m["view"]["tree"] != GO)
                assert seen["view"]["tree"]["text"] == "from the new one"


@pytest.mark.parametrize("bad", [
    {"phones": {"p1": {"type": "iframe"}}}, {"scores": {"p1": 1e99}}, {"award": 5},
])
def test_a_game_that_breaks_the_rules_is_stopped_and_said(
        admin_client, pass_token, bad: dict) -> None:
    with without_session(admin_client) as raw, raw.websocket_connect(WS) as screen:
        session = _open(screen, pass_token)
        with raw.websocket_connect(WS) as sam:
            _phone(raw, sam, session["join"], "Sam")
            screen.send_json({"type": "start"})
            _until(screen, lambda m: m["type"] == "run")
            screen.send_json({"type": "game", "round": 1, **bad})
            assert _until(screen, lambda m: (m.get("session") or {}).get("error"))[
                "session"]["error"] == "stopped"
    assert admin_client.get(URL).json()["games"][0]["problem"]["reason"] == "protocol"


def test_floods_from_either_side_end_where_they_start(admin_client, pass_token) -> None:
    with without_session(admin_client) as raw, raw.websocket_connect(WS) as screen:
        session = _open(screen, pass_token)
        with raw.websocket_connect(WS) as sam:
            _phone(raw, sam, session["join"], "Sam")
            screen.send_json({"type": "start"})
            _until(screen, lambda m: m["type"] == "run")
            _until(screen, _state("playing"))
            screen.send_json({"type": "game", "round": 1, "phones": {"p1": GO}})
            _until(sam, lambda m: (m["view"] or {}).get("tree"))
            sam.send_text("[" * 4000)  # nested to take the reader down
            sam.send_text("x" * 100_000)
            sam.send_json(["not", "an", "object"])
            for _ in range(500):
                sam.send_json({"type": "move", "move": {"id": "go"}})
            sam.send_json({"type": "leave"})
            got = 0
            while (msg := screen.receive_json())["type"] == "input" or msg["session"]["players"]:
                got += msg["type"] == "input"
            assert got == 60  # the rest were dropped, and the screen heard nothing of them


def test_a_game_that_floods_is_stopped(admin_client, pass_token) -> None:
    with without_session(admin_client) as raw, raw.websocket_connect(WS) as screen:
        session = _open(screen, pass_token)
        with raw.websocket_connect(WS) as sam:
            _phone(raw, sam, session["join"], "Sam")
            screen.send_json({"type": "start"})
            _until(screen, lambda m: m["type"] == "run")
            for n in range(130):
                screen.send_json({"type": "game", "round": 1, "scores": {"p1": n}})
            stopped = _until(screen, lambda m: (m.get("session") or {}).get("error"))
            assert stopped["session"]["phase"] == "lobby"
    assert admin_client.get(URL).json()["games"][0]["problem"]["reason"] == "flood"


def test_removing_a_game_ends_it_and_it_cannot_be_opened(admin_client, pass_token) -> None:
    with without_session(admin_client) as raw, raw.websocket_connect(WS) as screen:
        session = _open(screen, pass_token)
        frame = session["frame"]
    assert admin_client.delete(f"{URL}/test-game").json() == {"ok": True}
    assert admin_client.delete(f"{URL}/test-game").status_code == 404
    with without_session(admin_client) as raw:
        assert raw.get(frame).status_code == 404
        with raw.websocket_connect(WS) as screen:
            assert GAME not in [g["id"] for g in _hello(screen, pass_token)["games"]]
            screen.send_json({"type": "open", "game": GAME})
            assert _until(screen, lambda m: m["type"] == "refused")["code"] == "unknown_game"


def test_an_export_is_the_same_file_again(admin_client, added) -> None:
    out = admin_client.get(f"{URL}/export/test-game")
    assert out.headers["content-disposition"].endswith('test-game-1.0.0.hfgame"')
    assert admin_client.post(f"{URL}/inspect", content=out.content).json()["installed"] is True
    assert admin_client.get(f"{URL}/export/..%2F..%2Fsecrets").status_code in (404, 422)
