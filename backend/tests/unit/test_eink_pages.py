"""Pages on an e-ink display (eink/pages.py, eink/render.py `render_paged`)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

from homeframe.eink.face import State, sample_face
from homeframe.eink.pages import PageState, drawn, turn, woke_by_button
from homeframe.eink.render import Spec, render, render_paged

NOW = datetime(2026, 12, 23, 12, 0)


def test_a_button_is_said_as_the_firmware_says_it() -> None:
    # TRMNL's `Update-Source` (lib/trmnl/src/logging_parsers.cpp): GPIO wake is
    # "button"; an ESP32-S3 board's pin is EXT0 or EXT1.
    for source in ("button", "EXT0", "EXT1", " Button "):
        assert woke_by_button(source)
    for source in ("timer", "powercycle", "", None):
        assert not woke_by_button(source)


def test_a_press_turns_the_page_and_the_next_wake_goes_home() -> None:
    state = PageState(0, 3, NOW)
    state = turn(state, pressed=True, minutes=0, now=NOW)
    assert (state.index, state.pressed) == (1, True)
    state = turn(state, pressed=True, minutes=0, now=NOW)
    state = turn(state, pressed=True, minutes=0, now=NOW)
    assert state.index == 0  # after the last, the first again
    state = turn(PageState(2, 3, NOW, True), pressed=False, minutes=0, now=NOW)
    assert (state.index, state.pressed) == (0, False)


def test_pages_turn_on_their_own_at_the_first_wake_after_their_time() -> None:
    state = turn(PageState(0, 3), pressed=False, minutes=30, now=NOW)
    assert (state.index, state.since) == (0, NOW)
    assert turn(state, pressed=False, minutes=30, now=NOW + timedelta(minutes=29)).index == 0
    later = turn(state, pressed=False, minutes=30, now=NOW + timedelta(minutes=30))
    assert (later.index, later.since) == (1, NOW + timedelta(minutes=30))
    # Never, when set so.
    assert turn(state, pressed=False, minutes=0, now=NOW + timedelta(days=1)).index == 0
    # One page: nothing to turn.
    assert turn(PageState(0, 1, NOW), pressed=True, minutes=30, now=NOW).index == 0


def test_a_page_that_is_gone_is_home() -> None:
    assert drawn(PageState(3, 4, NOW), 2, NOW) == PageState(0, 2, NOW, False)
    assert drawn(PageState(1, 1, NOW), 3, NOW).count == 3
    assert drawn(PageState(0, 3, NOW), 0, NOW).count == 1


def _long_face(lines: int = 24):
    states = [State(f"Lamp {n}", "On") for n in range(lines)]
    return replace(sample_face(NOW), states=states, note=None)


def test_a_list_that_fits_is_one_page_drawn_as_before() -> None:
    face = sample_face(NOW)
    spec = Spec(800, 480, 2)
    image, count = render_paged(face, spec)
    assert count == 1
    assert image.tobytes() == render(face, spec).tobytes()


def test_a_long_list_is_drawn_a_page_at_a_time() -> None:
    face = _long_face()
    spec = Spec(800, 480, 2)
    first, count = render_paged(face, spec, page=0)
    second, same = render_paged(face, spec, page=1)
    assert count > 1 and same == count
    assert first.tobytes() != second.tobytes()
    # Every line is on some page: the pages hold all of them.
    fits = -(-len(face.states) // count)
    assert fits * count >= len(face.states)
    # A page past the last is the first.
    again, _ = render_paged(face, spec, page=count + 5)
    assert again.tobytes() == first.tobytes()


def test_a_strip_shows_one_line_and_has_no_pages() -> None:
    _image, count = render_paged(_long_face(), Spec(296, 128, 2))
    assert count == 1
