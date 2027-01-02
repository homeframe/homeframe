"""The layouts a household can pick for an e-ink display (#398), beside the
house's own (`day`, eink/render.py `_wide` and `_strip`), which stays the
default and is drawn exactly as before.

  week    today and the six days after it, each with its events
  glance  the day, the weather and what is next, in type to read across a room
  family  today's chores by person, and the week's dinners
  photo   a photo, with the day under it (beside it, for an upright photo on a
          wide panel)

Each is drawn for the panel's shape (wide, tall, strip), its grays, the
display's theme and its large text, mirrored for a right-to-left house, like
the house's own face. Every one of them:

- leads with the alerts and with any door that wants a look, as a band across
  the top, so no choice of layout hides an open door (`with_attention`);
- says when it was drawn and what the battery has left, the battery drawn
  when it is low;
- holds back what is the household's while a guest has the room (`layout_of`:
  the day, the weather and the room's note, in big type).

The picture depends on the face alone: the same face is the same bytes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Literal, get_args

from PIL import Image, ImageOps

from homeframe.eink import words
from homeframe.eink.face import Event, Face, PersonChores, Photo
from homeframe.eink.render import (
    _LOCALE,
    BLACK,
    DARK,
    WHITE,
    Canvas,
    _alert_band,
    _daily_note,
    _date_words,
    _day_line,
    _day_lines,
    _heading,
    _note,
    _strip,
    drawn,
    fit,
    font,
    heading_font,
    length,
    say,
    style,
    ts,
    weather_icon,
    wrap,
)

Layout = Literal["day", "week", "glance", "family", "photo"]
LAYOUTS: tuple[str, ...] = get_args(Layout)
DEFAULT_LAYOUT = "day"


@dataclass(frozen=True)
class Box:
    """Where a part of a face goes, in layout coordinates."""

    x: int
    y: int
    w: int
    bottom: int


def layout_of(face: Face, layout: str) -> str:
    """The layout this face is really drawn in: a room with a guest in it gets
    the big-type day, whatever it was given (the usual face too), and so does a
    photo layout with no photo to show and a family board in a house with
    neither chores nor a meal plan."""
    if face.guest:
        return "glance"
    if layout == DEFAULT_LAYOUT:
        return layout
    bare = (face.photo is None if layout == "photo"
            else layout == "family" and face.chores is None and face.dinners is None)
    if bare:
        return "glance"
    return layout


def with_attention(face: Face) -> Face:
    """The face with the doors that want a look among its alerts, after the
    real ones: these layouts have no house list to say them in. A guest is not
    told of doors."""
    if face.guest:
        return face
    open_ones = [f"{state.label}: {state.value}" for state in face.states if state.attention]
    return replace(face, alerts=[*face.alerts, *open_ones]) if open_ones else face


def draw(c: Canvas, face: Face, layout: str) -> None:
    layout = layout_of(face, layout)
    face = with_attention(face)
    if c.spec.layout == "strip":
        if face.alerts:
            _strip(c, face)  # an alert takes a small panel over, as on the day's face
            return
        _STRIPS[layout](c, face)
        return
    _FULL[layout](c, face, c.spec.layout == "tall")


def _scale(c: Canvas, tall: bool) -> float:
    w, h = (480, 800) if tall else (800, 480)
    return min(c.spec.width / w, c.spec.height / h)


def _nothing(face: Face) -> str:
    """What a face with no events says: that there are none, or why it cannot know."""
    return face.problem or say("nothing_on")


# --- parts -----------------------------------------------------------------------


def _sized(text: str, width: float, size: float, least: float, make=None):
    """The largest font from `size` down to `least` that `text` fits `width`
    in, and the text (cut with an ellipsis only at the least)."""
    make = make or (lambda px: font("bold", px))
    px, floor = round(size), max(6, round(least))
    while px > floor and length(text, make(px)) > width:
        px -= 1
    f = make(px)
    return f, fit(text, f, round(width))


def _battery(c: Canvas, x: float, cy: float, h: float) -> float:
    """A battery nearly empty, `h` tall from `x`; returns its width."""
    w = h * 1.8
    stroke = max(1, round(h / 9))
    c.rect((x, cy - h / 2, x + w, cy + h / 2), outline=BLACK, width=stroke)
    c.rect((x + w, cy - h / 5, x + w + stroke * 1.5, cy + h / 5), fill=BLACK)
    inset = stroke * 2
    c.rect((x + inset, cy - h / 2 + inset, x + inset + w * 0.16, cy + h / 2 - inset), fill=BLACK)
    return w + stroke * 1.5


def _foot(c: Canvas, face: Face, x: int, y: int, w: int, s: float, size: float = 15) -> None:
    """When it was drawn and the battery, the baseline at `y`; what could not
    be read on the other side, else the room."""
    f, bold = font("regular", round(size * s * ts())), font("bold", round(size * s * ts()))
    updated = say("updated", time=drawn(face))
    right = x + w
    if face.battery_low and face.battery is not None:
        low = say("eink_battery_low", percent=face.battery)
        c.text((right, y), low, bold, anchor="rs")
        right -= round(length(low, bold) + 6 * s)
        h = size * 0.72 * s * ts()
        wide = h * 1.8 + 3 * max(1, round(h / 9))
        _battery(c, right - wide, y - h / 2, h)
        right -= round(wide + 12 * s)
    elif face.battery is not None:
        updated = "  ·  ".join([updated, say("battery", percent=face.battery)])
    updated = fit(updated, f, max(0, right - x))
    c.text((right, y), updated, f, fill=c.tone(DARK), anchor="rs")
    room = right - x - round(length(updated, f)) - round(20 * s)
    if room < 30 * s:
        return
    if face.problem:
        c.text((x, y), fit(face.problem, bold, room), bold, anchor="ls")
    else:
        c.text((x, y), fit(face.title, f, room), f, fill=c.tone(DARK), anchor="ls")


def _foot_h(s: float) -> int:
    return round(26 * s * ts())


def _high_low(face: Face) -> str:
    weather = face.weather
    if weather is None:
        return ""
    return "  ".join(part for part in (
        say("high", value=weather.high) if weather.high else "",
        say("low", value=weather.low) if weather.low else "") if part)


def _small_weather(c: Canvas, face: Face, right: int, top: int, s: float) -> int:
    """The sky, the temperature and the high and low in two short lines,
    right-aligned at `right`; returns its left edge."""
    if face.weather is None:
        return right
    temp_f, small = font("bold", round(34 * s)), font("regular", round(16 * s))
    hi_lo = _high_low(face) or face.weather.condition
    c.text((right, top), face.weather.temperature, temp_f, anchor="ra")
    c.text((right, top + round(40 * s)), hi_lo, small, fill=c.tone(DARK), anchor="ra")
    wide = max(length(face.weather.temperature, temp_f), length(hi_lo, small))
    icon = round(54 * s)
    left = round(right - wide - 10 * s)
    weather_icon(c, face.weather, (left - icon, top, left, top + icon))
    return left - icon


def _flow_lines(c: Canvas, face: Face, x: int, y: int, w: int, s: float, rows: int) -> int:
    """What goes with the date (the ok-to-wake clock, trash day, the trip …)
    side by side, over up to `rows` rows; returns the height."""
    f = font("bold", round(19 * s))
    row_h = round(28 * s)
    at, row = x, 0
    for kind, text in _day_lines(face):
        need = round(26 * s + length(text, f))
        if at > x and at + need > x + w:
            row, at = row + 1, x
        if row >= rows:
            break
        _day_line(c, kind, text, at, y + row * row_h, x + w - at, s)
        at += need + round(26 * s)
    return (min(row, rows - 1) + 1) * row_h if at > x or row else 0


def _slim_header(c: Canvas, face: Face, x: int, y: int, w: int, s: float, *, tall: bool) -> int:
    """The day and the date on one line (two where they do not fit), the
    weather small; returns where the body starts."""
    left = _small_weather(c, face, x + w, y, s)
    room = left - x - round(16 * s)
    day, date = _date_words(face)
    day_f, date_f = heading_font(round(38 * s)), font("regular", round(26 * s))
    gap = round(14 * s)
    if length(day, day_f) + gap + length(date, date_f) <= room:
        base = y + round(40 * s)
        c.text((x, base), day, day_f, anchor="ls")
        c.text((x + round(length(day, day_f)) + gap, base), date, date_f, anchor="ls")
    else:
        top, lift = _day_type(face, 32)
        day_f, day = _sized(day, room, top * s, 18 * s, heading_font)
        c.text((x, y + round((26 - lift) * s)), day, day_f, anchor="ls")
        date_f, date = _sized(date, room, 22 * s, 14 * s, lambda px: font("regular", px))
        c.text((x, y + round(53 * s)), date, date_f, anchor="ls")
    y += round(64 * s)
    y += _flow_lines(c, face, x, y, w, s, 2 if tall else 1)
    c.line([(x, y), (x + w, y)], width=max(2, round(2 * s)))
    return y + round(12 * s)


def _start(c: Canvas, face: Face, s: float, least: int) -> Box:
    """The page inside its margins, under the alert band and above the footer,
    the family note and the day's note, all drawn. `least`: the height the
    layout itself wants (at the design size); a note that would leave less than
    that is not drawn, the family's before the day's."""
    m = round(20 * s)
    x, w, y = m, c.spec.width - 2 * m, m
    band = _alert_band(c, face, x, y, w, s)
    if band:
        y += band + round(12 * s)
    _foot(c, face, x, c.spec.height - m + round(2 * s), w, s)
    bottom = c.spec.height - m - _foot_h(s)
    room = bottom - y - round(least * s)
    note_h = _note(c, face, x, 0, w, s, draw=False) + round(10 * s) if face.note else 0
    note_h = note_h if note_h <= room else 0
    daily_h = round(46 * s * ts()) + round(6 * s) if face.daily_note else 0
    if daily_h and daily_h <= room - note_h:
        _daily_note(c, face, x, bottom, w, s)
        bottom -= daily_h
    if note_h:
        _note(c, face, x, bottom - note_h + round(10 * s), w, s)
        bottom -= note_h
    return Box(x, y, w, bottom)


# --- week -------------------------------------------------------------------------


#: The week's type at the design size, largest first: the largest every day
#: fits whole in, else the smallest, and a full day says how many more it has.
WEEK_SIZES = (23, 21, 19, 18)
#: How wide a day's name is beside its events, on a tall panel.
DAY_W = 92


def _week_list(c: Canvas, face: Face, box: Box, s: float) -> None:
    """A tall panel: the days one under another, each name beside its events,
    each day as tall as it has events to show."""
    at = round(DAY_W * s * ts())
    gap = round(13 * s)
    inner = box.w - at - round(12 * s)
    free = box.bottom - box.y - gap * (len(face.week) - 1)
    needs: list[int] = []
    for size in WEEK_SIZES:
        px = size * s * ts()
        bold, regular = font("bold", round(px)), font("regular", round(px))
        line_h = round(px * 1.28)
        needs = [max(1, sum(len(rows) for rows, _ in _laid(day.events, inner, bold, regular, 2, s)))
                 for day in face.week]
        if sum(needs) * line_h <= free:
            break
    room = max(len(needs), free // line_h)
    while sum(needs) > room:
        # The fullest day gives a line up first, today last.
        most = max(range(len(needs)), key=lambda i: (needs[i] - (1 if i == 0 else 0), i))
        needs[most] -= 1
    spare = max(0, free - sum(needs) * line_h) // len(needs)
    spare = min(spare, round(22 * s))
    y = box.y
    for index, (day, rows) in enumerate(zip(face.week, needs, strict=True)):
        h = rows * line_h
        pad = round(6 * s)
        name_f, label = _sized(f"{day.name} {day.number}", at - 2 * pad, size * s * ts(),
                               12 * s * ts())
        if index == 0:
            c.rect((box.x, y, box.x + at - 1, y + line_h - 1), fill=BLACK, radius=style().r(5 * s))
            c.text((box.x + pad, y + line_h / 2), label, name_f, fill=WHITE, anchor="lm", over=True)
        else:
            line = y - (gap + spare) // 2 - 1
            c.line([(box.x, line), (box.x + box.w - 1, line)], fill=c.tone(DARK), width=1)
            c.text((box.x + pad, y + line_h / 2), label, name_f, anchor="lm")
        _day_events(c, day.events, Box(box.x + at + round(12 * s), y, inner, y + h), bold,
                    regular, line_h, s)
        y += h + gap + spare


def _week_cells(c: Canvas, face: Face, boxes: list[Box], s: float) -> None:
    for size in WEEK_SIZES:
        px, head_h = size * s * ts(), round((size + 10) * s * ts())
        bold, regular = font("bold", round(px)), font("regular", round(px))
        line_h = round(px * 1.28)
        if all(
            sum(len(rows) for rows, _ in _laid(day.events, box.w, bold, regular, 2, s))
            <= (box.bottom - box.y - head_h - round(4 * s)) // line_h
            for day, box in zip(face.week, boxes, strict=True)
        ):
            break
    for index, box in enumerate(boxes):
        _day_cell(c, face, index, box, s, bold, regular, line_h, head_h)


def _day_cell(c: Canvas, face: Face, index: int, box: Box, s: float, bold, regular,
              line_h: int, head_h: int) -> None:
    """One day: its name and number, then as many of its events as fit."""
    day = face.week[index]
    pad = round(8 * s)
    name = say("today") if index == 0 else day.name
    label = fit(f"{name}  {day.number}" if index else name, bold, box.w - 2 * pad)
    if index == 0:
        # Today stands out without a gray: white on black, like an open door.
        c.rect((box.x, box.y, box.x + box.w - 1, box.y + head_h - 1), fill=BLACK,
               radius=style().r(5 * s))
        c.text((box.x + pad, box.y + head_h / 2), label, bold, fill=WHITE, anchor="lm", over=True)
    else:
        c.text((box.x, box.y + head_h / 2), label, bold, anchor="lm")
        under = box.y + head_h - 1
        c.line([(box.x, under), (box.x + box.w - 1, under)], fill=c.tone(DARK), width=1)
    _day_events(c, day.events, Box(box.x, box.y + head_h + round(4 * s), box.w, box.bottom),
                bold, regular, line_h, s)


def _laid(events: list[Event], width: int, bold, regular, lines: int,
          s: float) -> list[tuple[list[str], int]]:
    """Each event as its rows of text, and how far the first is set in for the
    time before it."""
    gap = round(6 * s)

    def one(event: Event) -> tuple[list[str], int]:
        indent = round(length(event.when, bold)) + gap if event.when else 0
        if indent > width * 0.6:
            # The time on a line of its own.
            return ["", *wrap(event.title, regular, width, max(1, lines - 1))][:lines], 0
        first = [fit(event.title, regular, width - indent)]
        if lines == 1 or length(event.title, regular) <= width - indent:
            return first, indent
        # The first line beside the time, the second under it, full width.
        taken: list[str] = []
        rest = event.title.split()
        while rest and length(" ".join([*taken, rest[0]]), regular) <= width - indent:
            taken.append(rest.pop(0))
        if not rest:
            return first, indent
        return [" ".join(taken), fit(" ".join(rest), regular, width)], indent

    return [one(event) for event in events]


def _day_events(c: Canvas, events: list[Event], box: Box, bold, regular, line_h: int,
                s: float) -> None:
    """Events as flowing text, the time in bold before the title, up to two
    lines each; "+2 more" where the rest would not fit."""
    room = max(0, (box.bottom - box.y) // line_h)
    if not events or not room:
        return
    if room == 1 and len(events) > 1:
        # One line for several: the first, and how many are behind it.
        more = words.digits(f"+{len(events) - 1}", _LOCALE.get())
        more_w = round(length(more, bold) + 8 * s)
        rows, indent = _laid(events[:1], box.w - more_w, bold, regular, 1, s)[0]
        mid = box.y + line_h / 2
        if indent:
            c.text((box.x, mid), events[0].when, bold, anchor="lm")
        c.text((box.x + indent, mid), rows[0] or fit(events[0].title, regular, box.w - more_w),
               regular, anchor="lm")
        c.text((box.x + box.w, mid), more, bold, anchor="rm")
        return
    # Two lines each if they all fit so, else one each, and a last line that
    # says how many more there are.
    for lines in (2, 1):
        laid_out = _laid(events, box.w, bold, regular, lines, s)
        if sum(len(rows) for rows, _ in laid_out) <= room:
            break
    shown = len(events)
    used = sum(len(rows) for rows, _ in laid_out)
    while used > room - (1 if shown < len(events) else 0) and shown > 0:
        shown -= 1
        used -= len(laid_out[shown][0])
    y = box.y
    for event, (rows, indent) in zip(events[:shown], laid_out, strict=False):
        if event.when:
            c.text((box.x, y + line_h / 2), fit(event.when, bold, box.w), bold, anchor="lm")
        for i, row in enumerate(rows):
            c.text((box.x + (indent if i == 0 else 0), y + line_h / 2), row, regular, anchor="lm")
            y += line_h
    if shown < len(events):
        c.text((box.x, y + line_h / 2),
               fit(say("more", count=len(events) - shown), regular, box.w), regular,
               fill=c.tone(DARK), anchor="lm")


def _week(c: Canvas, face: Face, tall: bool) -> None:
    s = _scale(c, tall)
    box = _start(c, face, s, 480 if tall else 280)
    top = _slim_header(c, face, box.x, box.y, box.w, s, tall=tall)
    if not any(day.events for day in face.week):
        f = font("regular", round(28 * s * ts()))
        c.text((box.x + box.w / 2, (top + box.bottom) / 2), fit(_nothing(face), f, box.w), f,
               anchor="mm")
        return
    gap = round(16 * s)
    if tall:
        _week_list(c, face, Box(box.x, top, box.w, box.bottom), s)
        return
    # Two rows of four, today two wide.
    cell = (box.w - 3 * gap) / 4
    row_h = (box.bottom - top - round(8 * s)) / 2
    boxes = []
    for i in range(len(face.week)):
        slot = 0 if i == 0 else i + 1
        x = box.x + (slot % 4) * (cell + gap)
        y = top + (slot // 4) * (row_h + round(8 * s))
        w = cell * 2 + gap if i == 0 else cell
        boxes.append(Box(round(x), round(y), round(w), round(y + row_h)))
    _week_cells(c, face, boxes, s)


# --- glance -----------------------------------------------------------------------


def _day_type(face: Face, size: float) -> tuple[float, float]:
    """The day's name at `size`, and how far to lift it: Arabic letters reach
    well below the line, so there it is smaller and higher over the date."""
    return (size * 0.8, size * 0.1) if words.language(face.locale) == "ar" else (size, 0)


def _big_day(c: Canvas, face: Face, x: int, y: int, w: int, s: float, size: float) -> int:
    """The day as large as it fits, the date under it; returns their height."""
    day, date = _date_words(face)
    top, lift = _day_type(face, size)
    day_f, day = _sized(day, w, top * s, top * s * 0.4, heading_font)
    c.text((x, y + round((size * 0.86 - lift) * s)), day, day_f, anchor="ls")
    date_f, date = _sized(date, w, size * 0.5 * s, size * 0.25 * s,
                          lambda px: font("regular", px))
    c.text((x, y + round(size * 1.46 * s)), date, date_f, anchor="ls")
    return round(size * 1.66 * s)


def _big_weather(c: Canvas, face: Face, x: int, y: int, w: int, s: float, size: float,
                 *, right: bool) -> int:
    """The sky and the temperature large, the words under them; returns the
    width it took. `right`: against the right edge of its room, else the left."""
    weather = face.weather
    if weather is None:
        return 0
    temp_f = font("bold", round(size * s))
    said = "  ".join(part for part in (weather.condition, _high_low(face)) if part)
    icon = round(size * 1.15 * s)
    gap = round(size * 0.16 * s)
    temp_w = round(length(weather.temperature, temp_f))
    small_f, said = _sized(said, w, size * 0.3 * s, size * 0.2 * s,
                           lambda px: font("regular", px))
    wide = max(icon + gap + temp_w, round(length(said, small_f)))
    left = x + w - wide if right else x
    edge = x + w if right else x + icon + gap + temp_w
    weather_icon(c, weather, (edge - temp_w - gap - icon, y, edge - temp_w - gap, y + icon))
    c.text((edge, y + round(size * 0.93 * s)), weather.temperature, temp_f, anchor="rs")
    c.text((x + w if right else x, y + round(size * 1.46 * s)), said, small_f,
           fill=c.tone(DARK), anchor="rs" if right else "ls")
    return x + w - left


def _event_rows(c: Canvas, events: list[Event], box: Box, bold, regular, row_h: int,
                s: float) -> int:
    """Events a row each, the time in bold before the title; a long title goes
    on to a second line while every event still has its own. Returns where the
    next thing goes."""
    y = box.y
    for at, event in enumerate(events):
        room = (box.bottom - y) // row_h
        if room < 1:
            break
        when = fit(event.when, bold, box.w // 2)
        x = box.x + round(length(when, bold) + 12 * s)
        rows = wrap(event.title, regular, box.x + box.w - x, 2)
        if len(rows) > 1 and room < len(events) - at + 1:
            rows = [fit(event.title, regular, box.x + box.w - x)]
        c.text((box.x, y + row_h / 2), when, bold, anchor="lm")
        for row in rows:
            c.text((x, y + row_h / 2), row, regular, anchor="lm")
            y += row_h
    return y


def _next_up(c: Canvas, face: Face, box: Box, s: float, size: float) -> None:
    """What is next, large: when, then what; then the ones after it as rows,
    as far as the room goes."""
    if face.guest:
        return
    y = box.y
    when_f = font("bold", round(size * 0.66 * s))
    if not face.events:
        f, text = _sized(_nothing(face), box.w, size * 0.8 * s, size * 0.4 * s,
                         lambda px: font("regular", px))
        if y + size * s <= box.bottom:
            c.text((box.x, y + round(size * 0.9 * s)), text, f, anchor="ls")
        return
    first = face.events[0]
    row_h = round(size * 1.16 * s)
    when_h = round(size * (0.94 if words.language(face.locale) == "ar" else 0.86) * s)
    lines = 2 if y + when_h + 2 * row_h <= box.bottom else 1
    if y + when_h + row_h > box.bottom:
        # One line of room: when and what beside each other.
        f, text = _sized(f"{first.when}  {first.title}", box.w, size * 0.7 * s, size * 0.45 * s)
        if y + size * 0.7 * s <= box.bottom:
            c.text((box.x, y + round(size * 0.6 * s)), text, f, anchor="ls")
        return
    c.text((box.x, y + round(size * 0.64 * s)), fit(first.when, when_f, box.w), when_f, anchor="ls")
    y += when_h
    title_f = font("bold", round(size * s))
    if lines == 1:
        # Smaller before shorter: one line has no second to go on to.
        title_f, title = _sized(first.title, box.w, size * s, size * 0.6 * s)
        rows = [title]
    else:
        rows = wrap(first.title, title_f, box.w, lines)
    for row in rows:
        c.text((box.x, y + round(size * 0.88 * s)), row, title_f, anchor="ls")
        y += row_h
    y += round(6 * s)
    small = font("regular", round(size * 0.58 * s))
    small_bold = font("bold", round(size * 0.58 * s))
    h = round(size * 0.84 * s)
    _event_rows(c, face.events[1:], Box(box.x, y, box.w, box.bottom), small_bold, small, h, s)


def _glance(c: Canvas, face: Face, tall: bool) -> None:
    s = _scale(c, tall)
    box = _start(c, face, s, 480 if tall else 290)
    x, y, w = box.x, box.y, box.w
    if tall:
        y += _big_day(c, face, x, y, w, s, 78)
        if face.weather is not None:
            y += round(8 * s)
            _big_weather(c, face, x, y, w, s, 80, right=False)
            y += round(80 * 1.66 * s)
    else:
        weather_w = _big_weather(c, face, x + w // 2, y, w - w // 2, s, 84, right=True)
        room = w - weather_w - (round(20 * s) if weather_w else 0)
        y += _big_day(c, face, x, y, room, s, 84)
    big = 1.35 * s
    lines = _day_lines(face)
    for kind, text in lines[:3 if tall else 2]:
        _day_line(c, kind, text, x, y, w, big)
        y += round(28 * big)
    y += round(4 * s)
    c.line([(x, y), (x + w, y)], width=max(2, round(3 * s)))
    y += round(12 * s)
    _next_up(c, face, Box(x, y, w, box.bottom), s, 42 * (1.1 if ts() > 1 else 1))


# --- family -----------------------------------------------------------------------


def _check(c: Canvas, x: float, cy: float, size: float, done: bool) -> None:
    """A box to tick, ticked when it is done: a shape, not a gray."""
    stroke = max(1, round(size / 9))
    c.rect((x, cy - size / 2, x + size, cy + size / 2), outline=BLACK, width=stroke)
    if done:
        with c.upright((x, cy - size / 2, x + size, cy + size / 2)) as (x0, y0, _x1, _y1):
            c.line([(x0 + size * 0.22, y0 + size * 0.52), (x0 + size * 0.42, y0 + size * 0.74),
                    (x0 + size * 0.8, y0 + size * 0.26)], width=max(2, round(size / 6)))


def _person_rows(person: PersonChores, most: int) -> tuple[list, int]:
    """What of a person's chores to draw in `most` rows, what is left to do
    first, and how many that leaves out (said on a row of its own)."""
    chores = sorted(person.chores, key=lambda chore: chore.done)
    if len(chores) <= most:
        return chores, 0
    return chores[:max(0, most - 1)], len(chores) - max(0, most - 1)


def _packed(people: list[PersonChores], most: int, columns: int, room: int) -> list[list] | None:
    """The people in `columns` columns of `room` rows, nobody split over two,
    with at most `most` rows of chores each; None when they do not fit."""
    out: list[list[PersonChores]] = [[]]
    used = 0
    for person in people:
        rows = 1 + min(len(person.chores), most)
        rows += 0.4 if used else 0  # the space between two people
        if used and used + rows > room:
            out.append([])
            rows, used = rows - 0.4, 0
        if rows > room or len(out) > columns:
            return None
        out[-1].append(person)
        used += rows
    return out


def _chores(c: Canvas, face: Face, box: Box, s: float) -> None:
    people = face.chores or []
    y = box.y + _heading(c, say("eink_chores"), box.x, box.y, s)
    f, bold = font("regular", round(20 * s * ts())), font("bold", round(21 * s * ts()))
    row_h = round(29 * s * ts())
    if not people:
        c.text((box.x, y + row_h / 2), fit(say("eink_no_chores"), f, box.w), f, anchor="lm")
        return
    room = (box.bottom - y) // row_h
    longest = max(len(person.chores) for person in people)
    plan = None
    most = columns = 1
    # As much of everybody's list as fits, in one column before two.
    for most in range(longest, -1, -1):
        if most == 1 < longest:
            continue  # a lone "+3 more" under a name says less than its count does
        for columns in (1, 2):
            plan = _packed(people, most, columns, room)
            if plan is not None:
                break
        if plan is not None:
            break
    if plan is None:
        # Too many people even for their names alone: the ones that fit.
        plan, most, columns = [people[:max(1, int(room))]], 0, 1
    if len(plan) > 1:
        # The same lists as evenly as they go: the shortest two columns that hold them.
        plan = next(p for rows in range(1, room + 1)
                    if (p := _packed(people, most, columns, rows)) is not None)
    gap = round(20 * s)
    width = (box.w - gap * (columns - 1)) // columns
    size = 15 * s * ts()
    for at, column in enumerate(plan):
        x, top = box.x + at * (width + gap), float(y)
        for index, person in enumerate(column):
            if index:
                top += 0.4 * row_h
            count = (say("eink_all_done") if not person.left
                     else say("eink_left", count=person.left))
            count_f = font("regular", round(17 * s * ts()))
            count = fit(count, count_f, round(width * 0.5))
            count_w = round(length(count, count_f))
            c.text((x, top + row_h / 2), fit(person.name, bold, width - count_w - round(10 * s)),
                   bold, anchor="lm")
            c.text((x + width, top + row_h / 2), count, count_f, fill=c.tone(DARK), anchor="rm")
            top += row_h
            rows, hidden = _person_rows(person, most)
            for chore in rows:
                _check(c, x, top + row_h / 2, size, chore.done)
                indent = round(size + 9 * s)
                chore_f, text = _sized(chore.text, width - indent, 20 * s * ts(), 17 * s * ts(),
                                       lambda px: font("regular", px))
                c.text((x + indent, top + row_h / 2), text, chore_f,
                       fill=c.tone(DARK) if chore.done else BLACK, anchor="lm")
                top += row_h
            if hidden and most:
                c.text((x + round(size + 9 * s), top + row_h / 2), say("more", count=hidden), f,
                       fill=c.tone(DARK), anchor="lm")
                top += row_h


def _dinners(c: Canvas, face: Face, box: Box, s: float) -> None:
    """Tonight's dinner large, the next ones a line each."""
    y = box.y + _heading(c, say("eink_dinner"), box.x, box.y, s)
    dinners = face.dinners or []
    tonight = next((d for d in dinners if d.when == say("eink_tonight")), None)
    label_f = font("bold", round(18 * s * ts()))
    big = font("bold", round(28 * s * ts()))
    big_h = round(35 * s * ts())
    label_h = round(25 * s * ts())
    c.text((box.x, y + label_h / 2), fit(say("eink_tonight"), label_f, box.w), label_f,
           anchor="lm")
    y += label_h
    title = tonight.title if tonight else say("eink_no_dinner")
    lines = 2 if y + 2 * big_h <= box.bottom else 1
    for row in wrap(title, big, box.w, lines):
        c.text((box.x, y + big_h / 2), row, big, anchor="lm")
        y += big_h
    rest = [d for d in dinners if d is not tonight]
    if not rest:
        return
    y += round(6 * s)
    f = font("regular", round(19 * s * ts()))
    row_h = round(30 * s * ts())
    when_w = min(max(math.ceil(length(d.when, label_f)) for d in rest), round(box.w * 0.45))
    for dinner in rest:
        if y + row_h > box.bottom:
            break
        c.text((box.x, y + row_h / 2), fit(dinner.when, label_f, when_w), label_f, anchor="lm")
        at = when_w + round(12 * s)
        c.text((box.x + at, y + row_h / 2), fit(dinner.title, f, box.w - at), f, anchor="lm")
        y += row_h


def _chores_need(face: Face, s: float) -> int:
    """How tall the chores are in one column, whole."""
    rows = sum(1.4 + len(person.chores) for person in face.chores or []) or 1
    return round(24 * s * ts() + (rows + 1) * 29 * s * ts())


def _family(c: Canvas, face: Face, tall: bool) -> None:
    s = _scale(c, tall)
    box = _start(c, face, s, 480 if tall else 270)
    top = _slim_header(c, face, box.x, box.y, box.w, s, tall=tall)
    body = Box(box.x, top, box.w, box.bottom)
    if face.chores is None or face.dinners is None:
        # A house with only one of them gives it the whole width.
        if face.dinners is not None:
            _dinners(c, face, body, s)
        else:
            _chores(c, face, body, s)
        return
    if tall:
        dinners_h = round((24 + 25 + 70 + 6 + 30 * max(0, min(len(face.dinners), 4) - 1))
                          * s * ts())
        free = box.bottom - top - round(20 * s)
        split = top + min(max(_chores_need(face, s), round(free * 0.35)), free - dinners_h)
        _chores(c, face, Box(box.x, top, box.w, split), s)
        line = split + round(8 * s)
        c.line([(box.x, line), (box.x + box.w, line)], fill=c.tone(DARK), width=1)
        _dinners(c, face, Box(box.x, line + round(12 * s), box.w, box.bottom), s)
        return
    gap = round(28 * s)
    left_w = round((box.w - gap) * 0.6)
    _chores(c, face, Box(box.x, top, left_w, box.bottom), s)
    divider = box.x + left_w + gap // 2
    c.line([(divider, top + 2 * s), (divider, box.bottom - 2 * s)], fill=c.tone(DARK), width=1)
    _dinners(c, face, Box(box.x + left_w + gap, top, box.w - left_w - gap, box.bottom), s)


# --- photo ------------------------------------------------------------------------


def photo_ready(photo: Photo | None) -> Photo | None:
    """The photo, if its file opens as a picture; else None."""
    if photo is None:
        return None
    try:
        with Image.open(photo.path) as image:
            image.verify()
        return photo
    except Exception:  # noqa: BLE001 - a broken file is a day without a photo
        return None


def _photo_shape(photo: Photo) -> float:
    """Width over height, as it is seen."""
    with Image.open(photo.path) as image:
        w, h = image.size
        if image.getexif().get(0x0112) in (5, 6, 7, 8):
            w, h = h, w
    return w / max(1, h)


def _place_photo(c: Canvas, photo: Photo, box: tuple[int, int, int, int]) -> None:
    """The photo filling `box`, cropped around its focus and dithered by error
    diffusion, which keeps a face a face on black and white. Its contrast is
    stretched and its shadows opened: paper is never as bright as a screen."""
    with c.upright(box) as landed:
        x0, y0, x1, y1 = (round(v) for v in landed)
        size = (x1 - x0 + 1, y1 - y0 + 1)
        with Image.open(photo.path) as image:
            image.draft("L", (size[0] * 2, size[1] * 2))
            grey = ImageOps.exif_transpose(image).convert("L")
        grey = ImageOps.fit(grey, size, Image.Resampling.LANCZOS,
                            centering=(photo.focus[0] / 100, photo.focus[1] / 100))
        grey = ImageOps.autocontrast(grey, cutoff=1)
        grey = grey.point([round(255 * (v / 255) ** 0.8) for v in range(256)])
        c.picture(grey, (x0, y0))


def _photo_words(c: Canvas, face: Face, box: Box, s: float) -> None:
    """Under a photo: the day, the date and the weather, then what is next."""
    top = _slim_header_plain(c, face, box, s)
    f, bold = font("regular", round(21 * s * ts())), font("bold", round(20 * s * ts()))
    row_h = round(31 * s * ts())
    y = top
    for kind, text in _day_lines(face)[:1]:
        if y + 28 * s <= box.bottom:
            _day_line(c, kind, text, box.x, y + round(3 * s), box.w, s)
            y += round(30 * s)
    y = _event_rows(c, face.events[:1], Box(box.x, y, box.w, min(box.bottom, y + row_h)), bold, f,
                    row_h, s)
    if face.note and y + row_h <= box.bottom:
        lead = say("note")
        c.text((box.x, y + row_h / 2), lead, bold, anchor="lm")
        at = round(length(lead, bold) + 12 * s)
        c.text((box.x + at, y + row_h / 2), fit(face.note, f, box.w - at), f, anchor="lm")
        y += row_h
    _event_rows(c, face.events[1:], Box(box.x, y, box.w, box.bottom), bold, f, row_h, s)
    if not face.events and not face.note and y + row_h <= box.bottom:
        c.text((box.x, y + row_h / 2), fit(_nothing(face), f, box.w), f, anchor="lm")


def _slim_header_plain(c: Canvas, face: Face, box: Box, s: float) -> int:
    """The slim header with no rule and no lines under it (the photo's edge is
    rule enough)."""
    left = _small_weather(c, face, box.x + box.w, box.y, s)
    room = left - box.x - round(16 * s)
    day, date = _date_words(face)
    top, lift = _day_type(face, 34)
    day_f, day = _sized(day, room, top * s, 18 * s, heading_font)
    c.text((box.x, box.y + round((28 - lift) * s)), day, day_f, anchor="ls")
    date_f, date = _sized(date, room, 23 * s, 14 * s, lambda px: font("regular", px))
    c.text((box.x, box.y + round(56 * s)), date, date_f, anchor="ls")
    return box.y + round(66 * s)


def _photo(c: Canvas, face: Face, tall: bool) -> None:
    photo = face.photo
    assert photo is not None  # layout_of
    s = _scale(c, tall)
    m = round(20 * s)
    w, h = c.spec.width, c.spec.height
    shape = _photo_shape(photo)
    foot = h - m + round(2 * s)
    bottom = h - m - _foot_h(s)
    top = 0
    if not tall and shape < 1:
        # An upright photo on a wide panel stands beside the day, whole.
        photo_w = round(min(w * 0.46, max(w * 0.3, h * shape)))
        _place_photo(c, photo, (0, 0, photo_w - 1, h - 1))
        x = photo_w + m
        room = w - x - m
        y = m
        band = _alert_band(c, face, x, y, room, s)
        if band:
            y += band + round(12 * s)
        y += _big_day(c, face, x, y, room, s, 62)
        if face.weather is not None:
            _big_weather(c, face, x, y, room, s, 54, right=False)
            y += round(54 * 1.66 * s)
        for kind, text in _day_lines(face)[:1]:
            _day_line(c, kind, text, x, y, room, s * 1.1)
            y += round(31 * s)
        c.line([(x, y), (x + room, y)], width=max(2, round(2 * s)))
        y += round(8 * s)
        daily = _daily_note(c, face, x, bottom, room, s)
        bottom -= daily + round(6 * s) if daily else 0
        _next_up(c, face, Box(x, y, room, bottom), s, 27 * ts())
        _foot(c, face, x, foot, room, s)
        return
    daily = _daily_note(c, face, m, bottom, w - 2 * m, s)
    bottom -= daily + round(6 * s) if daily else 0
    # The words have the date and what there is to say, as far as it goes; the
    # photo has the rest.
    rows = (1 if _day_lines(face) else 0) + (1 if face.note else 0) + max(1, len(face.events))
    words_h = round((66 + 31 * ts() * min(6 if tall else 3, rows)) * s)
    photo_h = max(round(h * 0.4), bottom - words_h - round(12 * s))
    _place_photo(c, photo, (0, top, w - 1, photo_h - 1))
    if face.alerts:
        # Over the photo, in its own black band: news goes first.
        _alert_band(c, face, m, m, w - 2 * m, s)
    _photo_words(c, face, Box(m, photo_h + round(12 * s), w - 2 * m, bottom), s)
    _foot(c, face, m, foot, w - 2 * m, s)


# --- small panels -----------------------------------------------------------------


@dataclass(frozen=True)
class _Small:
    s: float
    m: int
    w: int
    bottom: int


def _small(c: Canvas, face: Face) -> _Small:
    """A strip's measures, with its last line drawn: when it was drawn, and
    the battery once it is low."""
    spec = c.spec
    s = min(spec.width / 296, spec.height / 128)
    m = round(8 * s)
    w = spec.width - 2 * m
    f = font("regular", round(12 * s))
    y = spec.height - round(6 * s)
    room = w
    if face.battery_low and face.battery is not None:
        bold = font("bold", round(12 * s))
        percent = words.digits(f"{face.battery}%", face.locale)
        c.text((m + w, y), percent, bold, anchor="rs")
        h = 9 * s
        wide = h * 1.8 + 2
        left = m + w - round(length(percent, bold) + 5 * s + wide)
        _battery(c, left, y - h / 2, h)
        room = left - m - round(6 * s)
    c.text((m, y), fit(say("updated", time=drawn(face)), f, room), f, fill=c.tone(DARK),
           anchor="ls")
    return _Small(s, m, w, y - round(14 * s))


def _small_line(face: Face) -> str:
    """The one line worth knowing, as the day's strip picks it."""
    if face.okwake:
        return face.okwake.text
    if face.events and not face.guest:
        return f"{face.events[0].when}  {face.events[0].title}"
    return (face.trash or face.packages or face.air or face.trip or face.note
            or face.daily_note or face.problem or ("" if face.guest else say("nothing_on")))


def _small_lines(face: Face, f, width: int) -> list[str]:
    """That line over two: an event's time, then what it is."""
    if face.events and not face.guest and not face.okwake:
        event = face.events[0]
        whole = f"{event.when}  {event.title}"
        if length(whole, f) > width:
            return [fit(event.when, f, width), fit(event.title, f, width)]
        return [whole]
    return wrap(_small_line(face), f, width, 2)


def _small_rest(c: Canvas, events: list[Event], x: float, y: float, w: int, bottom: int,
                s: float) -> None:
    """The ones after it, where a small panel is square enough to have room."""
    if w < 150 * s:
        # Beside a photo: too narrow for a time and a title on one line.
        small, bold = font("regular", round(14 * s)), font("bold", round(14 * s))
        for event in events:
            if y + 38 * s > bottom:
                return
            c.text((x, y + 9 * s), fit(event.when, bold, w), bold, anchor="lm")
            c.text((x, y + 26 * s), fit(event.title, small, w), small, anchor="lm")
            y += 42 * s
        return
    _event_rows(c, events, Box(round(x), round(y), w, bottom), font("bold", round(14 * s)),
                font("regular", round(14 * s)), round(20 * s), s * 0.6)


def _strip_week(c: Canvas, face: Face) -> None:
    """Seven small days with a mark for each event, and what is next."""
    p = _small(c, face)
    s = p.s
    cell = p.w / max(1, len(face.week))
    # One size for the seven names: the one the longest fits in.
    widest = max((day.name for day in face.week), default="",
                 key=lambda name: length(name, font("bold", 40)))
    name_f, _ = _sized(widest, cell - 4 * s, 13 * s, 8 * s)
    number_f = font("bold", round(20 * s))
    for i, day in enumerate(face.week):
        x = p.m + i * cell
        mid = x + cell / 2
        first = i == 0
        if first:
            c.rect((x, 5 * s, x + cell - 2, 48 * s), fill=BLACK, radius=style().r(4 * s))
        ink = WHITE if first else BLACK
        c.text((mid, 14 * s), fit(day.name, name_f, round(cell - 3 * s)), name_f, fill=ink,
               anchor="mm", over=first)
        c.text((mid, 34 * s), day.number, number_f, fill=ink, anchor="mm", over=first)
        marks = min(len(day.events), 4)
        r = 2.4 * s
        start = mid - (marks * 2 * r + (marks - 1) * 2.5 * s) / 2
        for k in range(marks):
            left = start + k * (2 * r + 2.5 * s)
            c.ellipse((left, 53 * s, left + 2 * r, 53 * s + 2 * r), fill=BLACK)
    y = round(64 * s)
    c.line([(p.m, y), (p.m + p.w, y)], width=max(1, round(s)))
    f = font("bold", round(17 * s))
    c.text((p.m, y + round(17 * s)), fit(_small_line(face), f, p.w), f, anchor="lm")
    _small_rest(c, face.events[1:], p.m, y + 32 * s, p.w, p.bottom, s)


def _strip_glance(c: Canvas, face: Face) -> None:
    p = _small(c, face)
    s = p.s
    right = p.m + p.w
    if face.weather:
        temp_f = font("bold", round(38 * s))
        c.text((right, 38 * s), face.weather.temperature, temp_f, anchor="rs")
        right -= round(length(face.weather.temperature, temp_f) + 4 * s)
        icon = round(38 * s)
        weather_icon(c, face.weather, (right - icon, round(4 * s), right, round(4 * s) + icon))
        right -= icon + round(6 * s)
    day, date = _date_words(face)
    top, lift = _day_type(face, 30)
    f, day = _sized(day, right - p.m, top * s, 14 * s, heading_font)
    c.text((p.m, (30 - lift) * s), day, f, anchor="ls")
    f, date = _sized(date, right - p.m, 18 * s, 11 * s, lambda px: font("regular", px))
    c.text((p.m, 51 * s), date, f, anchor="ls")
    y = round(60 * s)
    c.line([(p.m, y), (p.m + p.w, y)], width=max(1, round(s)))
    f = font("bold", round(18 * s))
    for i, line in enumerate(_small_lines(face, f, p.w)):
        c.text((p.m, y + round((13 + 20 * i) * s)), line, f, anchor="lm")
    if not face.guest:
        _small_rest(c, face.events[1:], p.m, y + 46 * s, p.w, p.bottom, s)


def _strip_family(c: Canvas, face: Face) -> None:
    """Tonight's dinner, and who still has chores to do."""
    p = _small(c, face)
    s = p.s
    y = round(6 * s)
    if face.dinners is not None:
        tonight = next((d for d in face.dinners if d.when == say("eink_tonight")), None)
        f = font("bold", round(13 * s))
        c.text((p.m, y + 8 * s), fit(say("eink_tonight"), f, p.w), f, fill=c.tone(DARK),
               anchor="lm")
        f, title = _sized(tonight.title if tonight else say("eink_no_dinner"), p.w, 25 * s, 16 * s)
        c.text((p.m, y + 30 * s), title, f, anchor="lm")
        y += round(50 * s)
        c.line([(p.m, y), (p.m + p.w, y)], width=max(1, round(s)))
        y += round(4 * s)
    people = face.chores or []
    f = font("bold", round(16 * s))
    row_h = round(22 * s)
    if not people:
        if face.chores is not None and y + row_h <= p.bottom:
            c.text((p.m, y + row_h / 2), fit(say("eink_no_chores"), f, p.w), f, anchor="lm")
        return
    x = float(p.m)
    size = 14 * s
    for person in people:
        count = words.digits(str(person.left), face.locale)
        mark = size if not person.left else length(count, f)
        name = fit(person.name, f, round(p.w * 0.6))
        need = length(name, f) + 5 * s + mark
        if x > p.m and x + need > p.m + p.w:
            x, y = float(p.m), y + row_h
        if y + row_h > p.bottom + 2 * s:
            return
        c.text((x, y + row_h / 2), name, f, anchor="lm")
        at = x + length(name, f) + 5 * s
        if person.left:
            c.text((at, y + row_h / 2), count, f, anchor="lm")
        else:
            _check(c, at, y + row_h / 2, size, True)
        x += need + 16 * s
    rest = [d for d in face.dinners or [] if d.when != say("eink_tonight")]
    _small_rest(c, rest, p.m, y + row_h + 8 * s, p.w, p.bottom, s)


def _strip_photo(c: Canvas, face: Face) -> None:
    """The photo at one end, the day, the temperature and the time it was
    drawn beside it."""
    assert face.photo is not None
    spec = c.spec
    s = min(spec.width / 296, spec.height / 128)
    photo_w = round(min(spec.width * 0.46, spec.height * max(0.8, _photo_shape(face.photo))))
    _place_photo(c, face.photo, (0, 0, photo_w - 1, spec.height - 1))
    m = round(8 * s)
    x = photo_w + m
    w = spec.width - x - m
    _, date = _date_words(face)
    day = f"{words.short_day(face.drawn_at, face.locale)} {date}"
    f, day = _sized(day, w, 22 * s, 12 * s)
    c.text((x, 24 * s), day, f, anchor="ls")
    top = 34
    if face.weather:
        icon = round(28 * s)
        weather_icon(c, face.weather, (x, round(32 * s), x + icon, round(32 * s) + icon))
        c.text((x + icon + 6 * s, 47 * s), face.weather.temperature, font("bold", round(24 * s)),
               anchor="lm")
        top = 62
    f = font("bold", round(16 * s))
    for i, line in enumerate(_small_lines(face, f, w)):
        c.text((x, (top + 10 + 22 * i) * s), line, f, anchor="lm")
    _small_rest(c, face.events[1:], x, (top + 46) * s, w, spec.height - round(20 * s), s)
    small = font("regular", round(12 * s))
    y = spec.height - round(6 * s)
    said = say("updated", time=drawn(face))
    if face.battery_low and face.battery is not None:
        # Both do not fit beside a photo: the battery's own mark, then the time.
        h = 9 * s
        x += round(_battery(c, x, y - h / 2, h) + 5 * s)
        said = (words.digits(f"{face.battery}%", face.locale) + " · " + drawn(face))
    c.text((x, y), fit(said, small, spec.width - m - x), small, fill=c.tone(DARK), anchor="ls")


_FULL = {"week": _week, "glance": _glance, "family": _family, "photo": _photo}
_STRIPS = {"week": _strip_week, "glance": _strip_glance, "family": _strip_family,
           "photo": _strip_photo}
