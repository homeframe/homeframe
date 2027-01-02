"""The layouts a display can be given (#398, eink/layouts.py): every one in
every shape, with long names, nothing at all, right to left, a guest in the
room and large text, with every word on the panel and none over another."""

from __future__ import annotations

import os
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from homeframe.eink import text as script
from homeframe.eink import words
from homeframe.eink.face import (
    Chore,
    Day,
    Event,
    Face,
    OkWake,
    PersonChores,
    Photo,
    State,
    Weather,
    sample_face,
)
from homeframe.eink.layouts import LAYOUTS, layout_of
from homeframe.eink.render import Canvas, Spec, encode, render, render_paged

GOLDEN = Path(__file__).resolve().parent.parent / "eink_golden"
NOW = datetime(2026, 10, 31, 14, 5)
LONG = "Parent-teacher conference about the spring camping trip and the bus"
PICKED = [layout for layout in LAYOUTS if layout != "day"]
SHAPES = {
    "wide": Spec(800, 480, 2),
    "wide-4grey": Spec(800, 480, 4),
    "tall": Spec(480, 800, 2),
    "reader-16grey": Spec(1072, 1448, 16),
    "small": Spec(400, 300, 2),
    "strip": Spec(296, 128, 2),
    "strip-250": Spec(250, 122, 2),
    "square": Spec(200, 200, 2),
}


def _faces() -> dict[str, Face]:
    usual = sample_face(NOW)
    calm = replace(usual, alerts=[], states=[], note=None)
    tag = "ar-EG"
    days = [NOW + timedelta(days=at) for at in range(7)]
    return {
        "usual": usual,
        "calm": calm,
        "full": replace(
            usual, locale="de-DE", hour12=False, battery=9, battery_low=True,
            events=[Event("Morgen 15:30", LONG)] + [Event("Mo 08:15", LONG)] * 6,
            week=[Day(d.name, d.number, [Event("15:30", LONG)] * (5 - at % 3))
                  for at, d in enumerate(usual.week)],
            chores=[PersonChores(name, [Chore(LONG, at % 2 == 0) for at in range(5)])
                    for name in ("Maximiliana-Alexandra", "Bartholomew", "Christopher", "Jo",
                                 "Wer mag")],
            dinners=[Event("Heute Abend", LONG)] + [Event("Morgen", LONG)] * 5,
            trash="Trash and recycling go out tomorrow", packages="2 packages today",
            daily_note="Be kind to each other, and close the back door behind you please",
            okwake=OkWake("night", "Still sleep time · up at 7 am"),
            states=[State("Garage", "Open", True)],
            weather=Weather("-12°", "Thunderstorms", "lightning-rainy", "100°", "-12°"),
        ),
        "empty": Face("Kitchen", NOW, week=[replace(d, events=[]) for d in usual.week],
                      chores=[], dinners=[], photo=usual.photo,
                      problem="Home Assistant is not reachable"),
        "arabic": replace(
            calm, locale=tag, title="المطبخ", battery=12, battery_low=True,
            weather=Weather(words.digits("12°", tag), "غائم جزئيًا", "partlycloudy",
                            words.digits("14°", tag), words.digits("6°", tag)),
            events=[Event("اليوم ٣:٣٠ م", "درس السباحة"), Event("غدًا", "إخراج القمامة")],
            trip="لشبونة بعد ١٢ يومًا",
            week=[Day(words.short_day(day, tag), words.digits(str(day.day), tag),
                      [Event("٣:٣٠ م", "درس السباحة مع Sam"), Event("", "عطلة")][: 2 - at % 3])
                  for at, day in enumerate(days)],
            chores=[PersonChores("سامي", [Chore("ترتيب الغرفة"), Chore("إطعام القطة", True)]),
                    PersonChores("Alex", [Chore("الواجب", True)])],
            dinners=[Event(words.word(tag, "eink_tonight"), "دجاج مشوي"), Event("غدًا", "شوربة")],
        ),
        "guest": replace(calm, guest=True, note="Towels are in the closet"),
    }


FACES = _faces()


@pytest.fixture
def placed(monkeypatch):
    """Every line of text a face draws, and the box its ink is in."""
    boxes: list[tuple[str, tuple[int, int, int, int]]] = []
    real = Canvas.text

    def text(self, xy, said, f, **kw):
        if said:
            at, anchor = xy, kw.get("anchor", "la")
            if self.rtl:
                at = (self.spec.width - xy[0], xy[1])
                anchor = {"l": "r", "r": "l"}.get(anchor[0], anchor[0]) + anchor[1:]
            x, y = round(at[0]), round(at[1])
            if script.has_arabic(said):
                laid = self._lay_out(said, f, anchor)
                if laid is not None:
                    glyphs, (left, top) = laid
                    boxes.append((said, (x + left, y + top, x + left + glyphs.width,
                                         y + top + glyphs.height)))
            else:
                box = f.getbbox(script.plain(said), anchor=anchor)
                boxes.append((said, (x + box[0], y + box[1], x + box[2], y + box[3])))
        return real(self, xy, said, f, **kw)

    monkeypatch.setattr(Canvas, "text", text)
    return boxes


@pytest.mark.parametrize("large", [False, True], ids=["normal", "large"])
@pytest.mark.parametrize("face", list(FACES))
@pytest.mark.parametrize("shape", list(SHAPES))
@pytest.mark.parametrize("layout", PICKED)
def test_every_word_is_on_the_panel_and_none_over_another(
    layout: str, shape: str, face: str, large: bool, placed
) -> None:
    spec = SHAPES[shape]
    image = render(FACES[face], spec, layout=layout, large_text=large)
    assert image.size == (spec.width, spec.height)
    assert placed
    slack = max(1, round(min(spec.width, spec.height) / 240))
    for said, (left, top, right, bottom) in placed:
        assert left >= 0 and top >= 0 and right <= spec.width and bottom <= spec.height, (
            f"{said!r} runs off the panel: {(left, top, right, bottom)}")
    for at, (said, a) in enumerate(placed):
        for other, b in placed[at + 1:]:
            wide = min(a[2], b[2]) - max(a[0], b[0])
            high = min(a[3], b[3]) - max(a[1], b[1])
            assert wide <= slack or high <= slack, f"{said!r} {a} is over {other!r} {b}"


def _said(placed) -> str:
    return " | ".join(said for said, _ in placed)


@pytest.mark.parametrize("shape", list(SHAPES))
@pytest.mark.parametrize("layout", PICKED)
def test_no_layout_hides_an_alert_or_an_open_door(layout: str, shape: str, placed) -> None:
    render(replace(FACES["calm"], states=[State("Garage", "Open", True)]), SHAPES[shape],
           layout=layout)
    assert "Garage" in _said(placed)


@pytest.mark.parametrize("shape", list(SHAPES))
@pytest.mark.parametrize("layout", PICKED)
def test_a_low_battery_is_said_in_every_layout(layout: str, shape: str, placed) -> None:
    render(replace(FACES["calm"], battery=9, battery_low=True), SHAPES[shape], layout=layout)
    assert "9%" in _said(placed)


@pytest.mark.parametrize("big", [False, True])
@pytest.mark.parametrize("levels", [2, 16])
@pytest.mark.parametrize("size", [(800, 480), (480, 800), (1872, 1404), (1404, 1872)])
def test_under_a_photo_the_note_comes_after_the_events_and_is_never_dropped(
    size: tuple[int, int], levels: int, big: bool, placed
) -> None:
    """However many events there are, and a line for the day above them."""
    usual = FACES["usual"]
    busy = replace(usual, events=[Event("Today 3:30 pm", f"Thing {at}") for at in range(12)])
    for face in (usual, busy, replace(FACES["full"], locale="en-US")):
        placed.clear()
        render(face, Spec(*size, levels), layout="photo", large_text=big)
        tops = {said: box[1] for said, box in placed}
        whens = [box[1] for said, box in placed if said in {e.when for e in face.events}]
        assert "Note" in tops, tops
        assert whens and max(whens) < tops["Note"]


@pytest.mark.parametrize("shape", list(SHAPES))
@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_guests_room_shows_nothing_of_the_households(layout: str, shape: str, placed) -> None:
    """Even a face somebody forgot to clear (eink/extras.py `for_guest`)."""
    render(FACES["guest"], SHAPES[shape], layout=layout)
    said = _said(placed)
    for private in ("Swimming", "Dentist", "lasagna", "dishwasher", "Sam"):
        assert private not in said
    assert "Saturday" in said
    assert "Nothing on" not in said  # it does not speak for the calendar


def test_a_guests_usual_face_is_one_page_of_the_day_in_big_type() -> None:
    face = FACES["guest"]
    image, pages = render_paged(face, SHAPES["wide"], page=1)
    assert pages == 1
    assert image.tobytes() == render(face, SHAPES["wide"], layout="glance").tobytes()


def test_a_layout_with_nothing_to_show_is_the_day_in_big_type() -> None:
    face = FACES["calm"]
    assert layout_of(face, "photo") == "photo"
    assert layout_of(replace(face, photo=None), "photo") == "glance"
    assert layout_of(replace(face, chores=None, dinners=None), "family") == "glance"
    assert layout_of(replace(face, chores=None), "family") == "family"
    assert layout_of(replace(face, guest=True), "week") == "glance"
    assert layout_of(replace(face, guest=True), "day") == "glance"
    assert layout_of(face, "day") == "day"


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("levels", [2, 4, 16])
def test_the_same_face_is_the_same_bytes(layout: str, levels: int) -> None:
    """An unchanged picture keeps its hash, so a panel need not redraw it."""
    spec = Spec(800, 480, levels)
    first = encode(render(FACES["usual"], spec, layout=layout), "png", levels)[0]
    again = encode(render(_faces()["usual"], spec, layout=layout), "png", levels)[0]
    assert first == again
    # Only the panel's own grays, a photo's too.
    greys = {round(at * 255 / (levels - 1)) for at in range(levels)}
    image = render(FACES["usual"], spec, layout=layout).convert("L")
    assert {value for _, value in image.getcolors()} <= greys


@pytest.mark.parametrize("shape", list(SHAPES))
def test_the_usual_face_is_as_it_was(shape: str) -> None:
    """A display nobody changed draws what it drew: what the other layouts
    read is not on it."""
    spec = SHAPES[shape]
    bare = replace(FACES["usual"], week=[], chores=None, dinners=None, photo=None)
    assert render(FACES["usual"], spec).tobytes() == render(bare, spec).tobytes()
    assert render(bare, spec, layout="day").tobytes() == render_paged(bare, spec)[0].tobytes()


def test_a_picked_layout_is_one_page() -> None:
    many = replace(FACES["calm"], states=[State(f"Light {at}", "On") for at in range(40)])
    assert render_paged(many, SHAPES["wide"])[1] > 1
    assert render_paged(many, SHAPES["wide"], layout="week", page=3)[1] == 1


@pytest.mark.parametrize(("size", "beside"), [((900, 1200), True), ((1600, 900), False)])
def test_an_upright_photo_goes_beside_the_day_on_a_wide_panel(
    tmp_path, size, beside: bool
) -> None:
    path = tmp_path / "photo.png"
    Image.new("L", size, 0).save(path)
    image = render(replace(FACES["calm"], photo=Photo(str(path))), SHAPES["wide"], layout="photo")
    # The bottom-left corner is photo beside the day, paper under it.
    corner = image.convert("L").crop((0, 440, 15, 480))
    assert (corner.getextrema() == (0, 0)) is beside


@pytest.mark.parametrize("layout", PICKED)
@pytest.mark.parametrize("shape", ["wide", "tall", "strip"])
def test_the_sample_matches_its_golden_image(layout: str, shape: str) -> None:
    face = FACES["calm"] if shape == "strip" else FACES["usual"]
    image = render(face, SHAPES[shape], layout=layout)
    path = GOLDEN / f"layout-{layout}-{shape}-1bit.png"
    if os.environ.get("HOMEFRAME_EINK_GOLDEN") == "write":
        image.save(path)
    golden = Image.open(path)
    diff = ImageChops.difference(image.convert("L"), golden.convert("L"))
    changed = sum(diff.histogram()[1:]) / (image.width * image.height)
    # A photo's dither moves more pixels than a shifted glyph does.
    assert changed <= (0.02 if layout == "photo" else 0.004), f"{path.name} drifted: {changed:.4f}"
