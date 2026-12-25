"""A TV's Pages row (#309, tv/board_pages.py), its own screensaver face and
its home rows' order (#312, #310; tv/config.py)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from homeframe.tv import access, board_pages
from homeframe.tv import config as tv_config


def _board(pages: list[tuple[str, list[str]]] | None, tiles: list[dict[str, Any]]) -> Any:
    named = None if pages is None else SimpleNamespace(
        pages=[SimpleNamespace(name=name, tiles=keys) for name, keys in pages])
    record = {"pages": [{"widgets": [{"type": "window", "config": {"tiles": tiles}}]}]}
    return SimpleNamespace(named_pages=named, to_record=lambda: record)


TILES = [
    {"key": "lamp", "kind": "light", "entity": "light.lamp", "label": "Lamp"},
    {"key": "cam", "kind": "camera", "entity": "camera.door"},
    {"key": "fan", "kind": "fan", "entity": "fan.ceiling"},
    {"key": "all", "kind": "light", "entities": ["light.a", "light.b"]},
    {"key": "movie", "kind": "scene", "entity": "scene.movie", "label": "Movie"},
]


def test_a_board_of_one_page_has_no_pages_row() -> None:
    assert board_pages.pages_of(_board(None, TILES)) == []
    assert board_pages.pages_of(_board([("Home", [])], TILES)) == []


def test_each_page_has_the_tiles_a_tv_can_press_and_home_the_rest() -> None:
    board = _board([("Home", ["lamp"]), ("Movies", ["movie", "cam", "fan"])], TILES)
    pages = board_pages.pages_of(board)
    assert [p["name"] for p in pages] == ["Home", "Movies"]
    # Home: its own tile, and every tile no page names; a camera and a group are left out.
    assert pages[0]["tiles"] == [{"entity": "light.lamp", "label": "Lamp"}]
    assert pages[1]["tiles"] == [{"entity": "fan.ceiling", "label": ""},
                                 {"entity": "scene.movie", "label": "Movie"}]
    assert board_pages.entities_of(pages) == ["light.lamp", "fan.ceiling", "scene.movie"]


def test_a_room_without_a_board_has_no_pages() -> None:
    room = SimpleNamespace(board_id=None)
    ctx = SimpleNamespace(panels=SimpleNamespace(get_room=lambda _id: room))
    assert board_pages.for_room(ctx, "living_room") == []
    assert board_pages.for_room(None, "living_room") == []
    broken = SimpleNamespace(panels=SimpleNamespace(get_room=lambda _id: 1 / 0))
    assert board_pages.for_room(broken, "living_room") == []


def test_what_the_pages_name_is_checked_like_the_quick_controls() -> None:
    cfg = {"pages": [{"name": "Home", "tiles": [{"entity": "lock.front", "label": ""}]}]}
    assert "lock.front" in access.candidates(None, cfg, "")


def test_a_tvs_own_face_is_a_known_one_or_its_screensavers() -> None:
    assert tv_config.clock_face_of("flip") == "flip"
    assert tv_config.clock_face_of("photos") == "photos"
    for other in ("", None, "sundial", 3):
        assert tv_config.clock_face_of(other) == ""


def test_the_home_rows_keep_every_row_once() -> None:
    assert tv_config.home_rows_of(None) == ["plex", "live_tv", "apps"]
    assert tv_config.home_rows_of(["live_tv"]) == ["live_tv", "plex", "apps"]
    picked = ["apps", "apps", "weather", "plex"]
    assert tv_config.home_rows_of(picked) == ["apps", "plex", "live_tv"]
    assert tv_config.BASE["home_rows"] == ["plex", "live_tv", "apps"]
    assert tv_config.BASE["clock_face"] == ""
