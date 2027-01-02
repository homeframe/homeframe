"""Named pages on e-ink (#309) and sports on e-ink and ESP32 screens (#316):
eink/data.py `named_lists`, eink/render.py `render_paged`, eink/sports.py,
esp/state.py and the ESP32 config's sports line."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace

import pytest
import yaml

from homeframe.eink import sports
from homeframe.eink.data import Gathered, named_lists, states_from, tile_lines
from homeframe.eink.face import NamedList, State, sample_face
from homeframe.eink.refresh import Presence
from homeframe.eink.render import Spec, render, render_paged
from homeframe.esp import slots
from homeframe.esp import state as esp_state
from homeframe.esp.config import Spec as EspSpec
from homeframe.esp.config import config_yaml, layout_for
from homeframe.esp.models import EspScreen
from homeframe.esp.samples import FULL

NOW = datetime(2026, 12, 27, 18, 40)

STATES = {
    "light.kitchen": {"entity_id": "light.kitchen", "state": "on"},
    "light.lamp": {"entity_id": "light.lamp", "state": "off"},
    "lock.front": {"entity_id": "lock.front", "state": "unlocked",
                   "attributes": {"friendly_name": "Front door"}},
    "lock.back": {"entity_id": "lock.back", "state": "locked"},
    "climate.hall": {"entity_id": "climate.hall", "state": "heat",
                     "attributes": {"current_temperature": 20.5}},
}
CONFIG = {
    "tiles": [
        {"kind": "light", "entity": "light.kitchen", "label": "Kitchen lights"},
        {"kind": "climate", "entity": "climate.hall", "label": "Heating"},
        {"kind": "sports"},
        {"kind": "light", "entity": "light.lamp", "label": "Kids' lamp"},
        {"kind": "camera", "entity": "camera.yard"},
    ],
}
# The generated keys (core/arrange.py `tile_keys`).
KITCHEN, HEATING, SPORTS, LAMP, CAMERA = (
    "light", "climate:climate.hall", "sports:", "light#2", "camera:camera.yard",
)

VIEW = {"teams": [
    {"short": "Fleet", "show": "quiet", "game": None},
    {"short": "Patriots", "show": "next",
     "game": {"home": False, "time_known": True, "start": "2026-12-28T18:00:00",
              "opponent": {"abbr": "NYJ"}}},
    {"short": "Georgia", "show": "final",
     "game": {"home": True, "start": "2026-12-27T01:00:00", "opponent": {"abbr": "BYU"},
              "score": {"team": "31", "opponent": "17"}, "status": "Final"}},
    {"short": "Kraken", "show": "live",
     "game": {"home": True, "start": "2026-12-27T18:00:00", "opponent": {"abbr": "PHI"},
              "score": {"team": "2", "opponent": "1"}, "status": "12:34 - 2nd"}},
]}


# --- sports, in words ---------------------------------------------------------------


def test_the_teams_are_lines_the_game_on_first_and_boxed() -> None:
    lines = sports.lines(VIEW, NOW, True, "en-US")
    assert lines == [
        State("Kraken vs PHI", "2–1 · 12:34 - 2nd", attention=True),
        State("Georgia vs BYU", "31–17 · Final"),
        State("Patriots at NYJ", "Tomorrow 6 pm"),
    ]
    # A quiet team (nothing this week) has no line.
    assert all("Fleet" not in line.label for line in lines)


def test_a_next_game_says_its_day_and_time_on_the_displays_clock() -> None:
    game = {"home": True, "time_known": True, "start": "2026-12-27T19:30:00",
            "opponent": {"abbr": "SJ"}}
    today = sports.line({"short": "Kraken", "show": "next", "game": game}, NOW, False, "en-US")
    assert today == State("Kraken vs SJ", "19:30")
    later = {**game, "start": "2026-12-31T19:30:00", "time_known": False}
    assert sports.line({"short": "Kraken", "show": "next", "game": later},
                       NOW, True, "en-US").value == "Thu"


def test_the_words_are_the_houses() -> None:
    lines = sports.lines(VIEW, NOW, False, "ar-EG")
    assert lines[0].label == "Kraken ضد PHI" and lines[0].value.startswith("٢–١")
    assert sports.lines(VIEW, NOW, True, "ja-JP")[2].label == "Patriots @ NYJ"


def test_only_a_board_with_a_sports_tile_has_them() -> None:
    assert sports.has_sports_tile(CONFIG)
    assert not sports.has_sports_tile({"tiles": [{"kind": "light"}]})
    assert not sports.has_sports_tile(None)


def test_the_sports_tile_is_its_lines_where_it_is_on_the_board() -> None:
    teams = sports.lines(VIEW, NOW, True, "en-US")
    keyed = tile_lines(STATES, CONFIG, "en-US", NOW, teams)
    assert [key for key, _lines in keyed] == [KITCHEN, HEATING, SPORTS, LAMP]
    assert dict(keyed)[SPORTS] == teams
    # No scores (or no team plays): the tile has no line.
    assert SPORTS not in dict(tile_lines(STATES, CONFIG, "en-US", NOW, []))
    # A board without pages: one list, the ones wanting a look first.
    flat = states_from(STATES, {**CONFIG, "locks": {"entities": ["lock.front"]}},
                       "en-US", NOW, teams)
    assert [line.label for line in flat if line.attention] == ["Front door", "Kraken vs PHI"]


# --- named pages ----------------------------------------------------------------------


PAGES = [
    {"name": "Home", "tiles": [KITCHEN, HEATING]},
    {"name": "Game day", "tiles": [SPORTS]},
    {"name": "Kids", "tiles": [LAMP]},
    {"name": "Yard", "tiles": [CAMERA]},
]


def test_each_named_page_lists_its_tiles_and_home_keeps_what_wants_a_look() -> None:
    teams = sports.lines(VIEW, NOW, True, "en-US")
    config = {**CONFIG, "locks": {"entities": ["lock.front", "lock.back"]}}
    named = named_lists(STATES, config, PAGES, "en-US", NOW, teams)
    # The yard has only a camera: nothing to draw, so no page.
    assert [n.name for n in named] == ["Home", "Game day", "Kids"]
    home, game, kids = named
    # Home: the doors, its own tiles, and the live game from another page.
    assert [line.label for line in home.states] == [
        "Front door", "Kraken vs PHI", "Kitchen lights", "Heating",
    ]
    assert game.states == teams
    assert [line.label for line in kids.states] == ["Kids' lamp"]


def test_a_tile_no_page_names_is_on_the_first() -> None:
    pages = [{"name": "Main", "tiles": [KITCHEN]}, {"name": "Kids", "tiles": [LAMP]}]
    named = named_lists(STATES, CONFIG, pages, "en-US", NOW, [])
    assert [line.label for line in named[0].states] == ["Kitchen lights", "Heating"]


def _named_face():
    teams = sports.lines(VIEW, NOW, True, "en-US")
    named = named_lists(STATES, CONFIG, PAGES, "en-US", NOW, teams)
    return replace(sample_face(NOW), named=named, states=named[0].states)


def test_a_picture_shows_one_named_page_under_its_name() -> None:
    face = _named_face()
    spec = Spec(800, 480, 2)
    pictures = [render_paged(face, spec, page=at) for at in range(3)]
    assert {count for _image, count in pictures} == {3}
    assert len({image.tobytes() for image, _count in pictures}) == 3
    # Page two is the game-day list under its own name, said "2/3".
    expected = render(replace(face, states=face.named[1].states, page=(1, 3),
                              list_name="Game day"), spec)
    assert pictures[1][0].tobytes() == expected.tobytes()
    # Past the last is home again.
    assert render_paged(face, spec, page=7)[0].tobytes() == pictures[0][0].tobytes()


def test_a_long_named_page_is_itself_a_page_at_a_time() -> None:
    many = [State(f"Lamp {n}", "On") for n in range(24)]
    face = replace(sample_face(NOW), named=[NamedList("Home", many[:2]),
                                            NamedList("Lamps", many)], states=many[:2])
    _image, count = render_paged(face, Spec(800, 480, 2))
    assert count >= 3  # home, then the lamps over two pages or more
    # A strip shows one line: no pages, named or not.
    assert render_paged(face, Spec(296, 128, 2))[1] == 1


def test_a_board_without_pages_is_drawn_as_before() -> None:
    face = sample_face(NOW)
    image, count = render_paged(face, Spec(800, 480, 2))
    assert count == 1 and image.tobytes() == render(face, Spec(800, 480, 2)).tobytes()


# --- the ESP32 screen -----------------------------------------------------------------


def _esp(sports_line: bool) -> dict:
    spec = EspSpec(id="kitchen-remote", name="Kitchen remote", model="guition_4848s040",
                   server="http://192.0.2.10:8080", room="Kitchen", controls=FULL,
                   sports=sports_line)
    return yaml.load(config_yaml(spec), Loader=_Loader)  # noqa: S506 - a SafeLoader subclass


class _Loader(yaml.SafeLoader):
    pass


for _tag in ("!secret", "!lambda"):
    _Loader.add_constructor(_tag, lambda loader, node: loader.construct_scalar(node))


def _ids(node) -> set[str]:
    found: set[str] = set()
    for item in node.get("widgets") or []:
        for _kind, config in item.items():
            if "id" in config:
                found.add(config["id"])
            found |= _ids(config)
    return found


def test_a_board_with_a_sports_tile_gets_the_games_line_on_its_screen() -> None:
    with_line, without = _esp(True), _esp(False)
    # Every screen has the line; whether this one leaves room for it is data (#398).
    assert "sports_label" in _ids(with_line["lvgl"]["pages"][0])
    assert "sports_label" in _ids(without["lvgl"]["pages"][0])
    assert _document(sports=True)["moment"] is True and _document()["moment"] is False
    fetch = str(next(s for s in with_line["script"] if s["id"] == "fetch_state"))
    assert "id(sports_text) = root[" in fetch
    assert "sports_text" in {g["id"] for g in with_line["globals"]}


def _document(**line) -> dict:
    return slots.document(slots.drawn(EspSpec(
        id="kitchen-remote", name="Kitchen remote", model="guition_4848s040",
        server="http://192.0.2.10:8080", room="Kitchen", controls=FULL, **line)))


@pytest.mark.parametrize("size", [(480, 480), (480, 800), (320, 240), (800, 480)])
def test_the_line_fits_in_the_clocks_column(size) -> None:
    for controls in (True, False):
        lay = layout_for(*size, controls=controls, sports=True)
        assert lay.info_needs <= lay.info_h, (size, controls)
        assert lay.info_needs == layout_for(*size, controls=controls).info_needs + (
            lay.lines * lay.line_h + lay.gap
        )


async def test_the_screen_is_sent_the_game_of_the_moment(monkeypatch) -> None:
    teams = sports.lines(VIEW, NOW, True, "en-US")

    async def gathered(ctx, display, now, cjk=False):
        return Gathered(replace(sample_face(now), alerts=[]), Presence(), [], [], teams)

    monkeypatch.setattr(esp_state, "gather", gathered)
    monkeypatch.setattr(esp_state, "screen_locale", lambda ctx, screen: "en-US")
    screen = EspScreen(id="kitchen-remote", name="Kitchen remote", model="guition_4848s040")
    out = await esp_state.state_for(SimpleNamespace(), screen, NOW)
    assert out["sports"] == "Kraken vs PHI 2–1 · 12:34 - 2nd"

    async def quiet(ctx, display, now, cjk=False):
        return Gathered(sample_face(now), Presence(), [], [], [])

    monkeypatch.setattr(esp_state, "gather", quiet)
    assert "sports" not in await esp_state.state_for(SimpleNamespace(), screen, NOW)


async def test_the_air_takes_the_line_of_the_moment_on_a_screen_without_a_game(
    monkeypatch,
) -> None:
    """#371: with the air on, a screen gets the line under the weather even
    without a Sports tile; the game comes first, the air while none is on."""
    assert _document(air=True)["moment"] is True
    assert config_yaml(EspSpec(id="k", name="K", model="guition_4848s040",
                               server="http://192.0.2.10:8080", air=True, sports=True)) == \
        config_yaml(EspSpec(id="k", name="K", model="guition_4848s040",
                            server="http://192.0.2.10:8080", sports=True))

    teams = sports.lines(VIEW, NOW, True, "en-US")
    face = replace(sample_face(NOW), alerts=[], air="Tree pollen high today")

    async def with_game(ctx, display, now, cjk=False):
        return Gathered(face, Presence(), [], [], teams)

    async def no_game(ctx, display, now, cjk=False):
        return Gathered(face, Presence(), [], [], [])

    monkeypatch.setattr(esp_state, "screen_locale", lambda ctx, screen: "en-US")
    screen = EspScreen(id="kitchen-remote", name="Kitchen remote", model="guition_4848s040")
    monkeypatch.setattr(esp_state, "gather", with_game)
    game = await esp_state.state_for(SimpleNamespace(), screen, NOW)
    assert game["sports"].startswith("Kraken")
    monkeypatch.setattr(esp_state, "gather", no_game)
    out = await esp_state.state_for(SimpleNamespace(), screen, NOW)
    assert out["sports"] == "Tree pollen high today"


def test_a_chinese_houses_screen_font_holds_the_airs_words() -> None:
    from homeframe.air import words as air_words

    glyphs = set(air_words.glyphs("zh-CN"))
    for notice in ({"kind": "pollen", "band": "high", "pollen": "tree"},
                   {"kind": "uv", "band": "extreme", "uv": 11},
                   {"kind": "dry", "humidity": 20}):
        line = air_words.line("zh-CN", notice)
        assert {ch for ch in line if ord(ch) > 0x7F} <= glyphs, line
    assert air_words.glyphs("ja") != air_words.glyphs("zh")


def _packages_out(monkeypatch, *, door: bool, air: str | None, packages: str | None,
                  games=()):
    async def gathered(ctx, display, now, cjk=False):
        face = replace(sample_face(now), alerts=[], air=air, packages=packages)
        return Gathered(face, Presence(), [], [], list(games))

    monkeypatch.setattr(esp_state, "gather", gathered)
    monkeypatch.setattr(esp_state, "screen_locale", lambda ctx, screen: "en-US")
    monkeypatch.setattr(esp_state, "at_the_door", lambda ctx, locale: door)
    screen = EspScreen(id="kitchen-remote", name="Kitchen remote", model="guition_4848s040")
    return esp_state.state_for(SimpleNamespace(), screen, NOW)


async def test_the_lines_of_the_moment_go_game_door_air_then_the_days_packages(
    monkeypatch,
) -> None:
    """#372: a game, else a package at the door, else the air, else today's packages."""
    teams = sports.lines(VIEW, NOW, True, "en-US")
    door, today, air = "A package is at the door", "2 packages today", "Tree pollen high today"
    out = await _packages_out(monkeypatch, door=True, air=air, packages=door, games=teams)
    assert out["sports"].startswith("Kraken")
    out = await _packages_out(monkeypatch, door=True, air=air, packages=door)
    assert out["sports"] == door
    out = await _packages_out(monkeypatch, door=False, air=air, packages=today)
    assert out["sports"] == air
    out = await _packages_out(monkeypatch, door=False, air=None, packages=today)
    assert out["sports"] == today
    out = await _packages_out(monkeypatch, door=False, air=None, packages=None)
    assert "sports" not in out


def test_packages_give_a_screen_the_line_with_no_game_or_air() -> None:
    assert _document(packages=True)["moment"] is True
    assert config_yaml(EspSpec(id="k", name="K", model="guition_4848s040",
                               server="http://192.0.2.10:8080", packages=True, air=True)) == \
        config_yaml(EspSpec(id="k", name="K", model="guition_4848s040",
                            server="http://192.0.2.10:8080", sports=True))


def test_a_chinese_houses_screen_font_holds_the_packages_words() -> None:
    from homeframe.deliveries import words as pw

    for tag in ("zh-CN", "zh-TW", "ja"):
        glyphs = set(pw.glyphs(tag))
        assert glyphs, tag
        for view in ({"on": True, "porch": True},
                     {"on": True, "today": 3, "delivered": ["UPS", "Amazon"]},
                     {"on": True, "today": 1, "delivered_count": 2}):
            line = pw.line(tag, view)
            assert line and {ch for ch in line if ord(ch) > 0x7F} <= glyphs, (tag, line)
    assert set(pw.glyphs("en-US")) <= {"·"}
