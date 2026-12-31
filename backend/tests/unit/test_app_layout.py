"""A person's own app layout (core/app_layout.py): checked, trimmed, kid-safe."""

from __future__ import annotations

import pytest

from homeframe.core import app_layout


def test_every_template_is_a_valid_layout() -> None:
    for key in app_layout.TEMPLATES:
        layout = app_layout.template(key)
        assert layout["template"] == key
        assert 1 <= len(layout["tabs"]) <= app_layout.MAX_TABS
        assert layout["first"]["home"] in [t["id"] for t in layout["tabs"]]


def test_music_is_a_tab_of_its_own_in_the_home_layout() -> None:
    tabs = app_layout.template("home")["tabs"]
    music = next(t for t in tabs if t["kind"] == "music")
    assert music["sections"] == ["nowplaying", "speakers", "queue", "browse"]


def test_unknown_sections_and_refused_favorites_are_dropped() -> None:
    layout = app_layout.validate({
        "version": 1,
        "tabs": [{"id": "home", "kind": "home", "sections": ["rooms", "rooms", "teleport"]}],
        "favorites": ["light.kitchen", "lock.front_door", "not an id", "light.kitchen"],
    })
    assert layout["tabs"][0]["sections"] == ["rooms"]
    assert layout["favorites"] == ["light.kitchen"]
    assert layout["first"] == {"home": "home", "away": "home"}


def test_a_kid_never_gets_doors_cameras_or_the_thermostat() -> None:
    layout = app_layout.validate({
        "version": 1,
        "tabs": [
            {
                "id": "home",
                "kind": "home",
                "sections": ["security", "climate", "chores", "favorites"],
            },
            {"id": "cameras", "kind": "cameras", "sections": ["cameras"]},
        ],
        "favorites": ["light.bedroom", "climate.main", "media_player.bedroom"],
        "first": {"home": "cameras"},
    }, kid=True)
    assert [t["kind"] for t in layout["tabs"]] == ["home"]
    assert layout["tabs"][0]["sections"] == ["chores", "favorites"]
    assert layout["favorites"] == ["light.bedroom", "media_player.bedroom"]
    assert layout["first"]["home"] == "home"


@pytest.mark.parametrize("raw, words", [
    ({"version": 2, "tabs": [{"kind": "home"}]}, "another version"),
    ({"version": 1, "tabs": []}, "at least one tab"),
    ({"version": 1, "tabs": [{"kind": "home", "id": f"t{i}"} for i in range(6)]}, "at most 5"),
    ({"version": 1, "tabs": [{"kind": "custom", "id": "mine"}]}, "needs a title"),
    ({"version": 1, "tabs": [{"kind": "home"}, {"kind": "home"}]}, "own short name"),
    ({"version": 1, "tabs": [{"kind": "spaceship"}]}, "does not know"),
])
def test_a_layout_that_cannot_be_kept_says_why(raw: dict, words: str) -> None:
    with pytest.raises(app_layout.LayoutError, match=words):
        app_layout.validate(raw)


def test_a_rooms_screen_is_a_display_and_has_no_layout() -> None:
    from types import SimpleNamespace

    from fastapi import HTTPException

    from homeframe.api.app_layout import _owner

    wall = SimpleNamespace(use="room", user_id=None)
    with pytest.raises(HTTPException) as refused:
        _owner(SimpleNamespace(users=None), None, wall)
    assert refused.value.status_code == 404
