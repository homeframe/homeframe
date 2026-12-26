"""The ESPHome config of a room remote: one fixed layout, sized for the board.

What the screen shows (ESPHome's LVGL component, LVGL 9):

  the time (the device's own clock), the date, the weather line, the
  household's game of the moment (a board with a Sports tile, #316) and the alert
  of the moment (from this server, once a minute: GET /api/esp/device/<id>/state,
  with the screen's key in an `X-Homeframe-Key` header);
  the room's controls, through ESPHome's native Home Assistant API: a Lights
  button and a brightness slider, up to six tiles (lights, scenes, play/pause)
  and the thermostat's setpoint. A house without Home Assistant gets the
  time, date, weather and alert only: there is nothing for a button to call.

Every size is computed here in pixels, so the layout is the same on every
board and a test can add the heights up. Nothing here imports the server: the
config is a function of a `Spec`, which api/esp_screens.py fills from the house
and scripts/esphome-check.sh fills with made-up rooms for ESPHome's own checker.

The backlight follows the house: at night (the room's night setting, as the
e-ink displays read it) it dims, and after `idle_timeout` without a touch it
goes dark until the next touch; by day it only dims. A critical alert wakes it.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from dataclasses import dataclass, field, replace
from urllib.parse import urlsplit

from homeframe.esp.boards import BOARDS, ESPHOME_VERSION, Board
from homeframe.esp.text import (
    ARABIC,
    ARABIC_DIGITS,
    CJK,
    CYRILLIC,
    GREEK,
    LRM,
    RTL,
    ScreenWords,
    extra_glyphs,
    has,
    house_cjk_family,
    indic_name,
    ligatured,
    lv_shape,
    needs_bidi,
    needs_joining,
    screen_text,
    within,
)

KEY_HEADER = "x-homeframe-key"
#: How often the screen asks for its state, in seconds.
POLL_SECONDS = 60
MAX_LIGHT_TILES = 3
MAX_SCENE_TILES = 3
MAX_TILES = 6
#: How many lights the Lights button watches to know whether any is on.
MAX_WATCHED_LIGHTS = 4
MAX_LABEL = 24
#: The narrowest the thermostat's name is shown, in pixels.
MIN_NAME_W = 48
#: ESPHome places each glyph by its own font file's ascender (font/__init__.py,
#: 2026.12), on the line of the font's first file. Noto Sans Arabic's ascender
#: is 1374/1000 of an em and Inter's 1984/2048, so in an Inter font its glyphs
#: come out about 0.4 em low, and LVGL cuts their feet at the label's bottom.
#: A label drawn in Noto Sans Arabic is lifted back (`_lift`).
NOTO_ARABIC_ASCENT = (1374, 1000)
INTER_ASCENT = (1984, 2048)

@dataclass(frozen=True)
class Light:
    entity: str
    label: str


@dataclass(frozen=True)
class Scene:
    entity: str
    label: str


@dataclass(frozen=True)
class Climate:
    entity: str
    label: str
    step: float = 0.5
    low: float = 7.0
    high: float = 35.0


@dataclass(frozen=True)
class Media:
    entity: str
    label: str


@dataclass(frozen=True)
class Controls:
    """The room's controls, most used first (controls.py picks them)."""

    lights: tuple[Light, ...] = ()
    scenes: tuple[Scene, ...] = ()
    climate: Climate | None = None
    media: Media | None = None

    def __bool__(self) -> bool:
        return bool(self.lights or self.scenes or self.climate or self.media)


@dataclass(frozen=True)
class Palette:
    """The screen's theme, as six colors and a corner (`0xRRGGBB`, pixels)."""

    bg: int = 0x101418
    surface: int = 0x1E252D
    text: int = 0xF2F4F6
    dim: int = 0x9AA5B1
    accent: int = 0x4C9FFF
    accent_ink: int = 0x0B1622
    alert: int = 0xD92D20
    alert_ink: int = 0xFFFFFF
    warn: int = 0xB54708
    radius: int = 12


@dataclass(frozen=True)
class Spec:
    id: str
    name: str
    model: str
    server: str
    #: What the screen calls its room, above the date.
    room: str = ""
    hour12: bool = True
    #: False in a house without Home Assistant: no API, no controls.
    home_assistant: bool = True
    controls: Controls = field(default_factory=Controls)
    palette: Palette = field(default_factory=Palette)
    version: str = ""
    #: The house's zone by its tz-database name; None leaves it to ESPHome,
    #: which uses the zone of the computer that builds the config.
    timezone: str | None = None
    #: The words the screen says itself, in the house's language.
    words: ScreenWords = field(default_factory=ScreenWords)
    #: How the screen is mounted: 0, or 180 for upside down (esp/boards.py `rotations`).
    rotation: int = 0
    #: The room's board has a Sports tile (#316): a line for the game of the
    #: moment under the weather, empty and hidden while no team plays.
    sports: bool = False


# --- names -----------------------------------------------------------------------


def secret_name(screen_id: str) -> str:
    return "homeframe_screen_key_" + re.sub(r"[^a-z0-9]+", "_", screen_id).strip("_")


def api_secret_name(screen_id: str) -> str:
    return "homeframe_screen_api_" + re.sub(r"[^a-z0-9]+", "_", screen_id).strip("_")


def device_name(screen_id: str) -> str:
    """ESPHome's node name: lowercase letters, digits and hyphens."""
    return ("homeframe-" + re.sub(r"[^a-z0-9]+", "-", screen_id).strip("-"))[:31].rstrip("-")


def valid_server(url: str) -> str:
    """The server address the screen fetches from: http(s)://host[:port], no path."""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("The server address must be http://host:port or https://host")
    if parts.path not in ("", "/") or parts.query or parts.fragment or parts.username:
        raise ValueError("The server address is a host and port only")
    if not re.match(r"^[A-Za-z0-9.\-\[\]:]+$", parts.netloc):
        raise ValueError("The server address has characters a device cannot use")
    return f"{parts.scheme}://{parts.netloc}"


# --- text the screen can draw: esp/text.py ----------------------------------------------


def label(text: str, fallback: str, words: ScreenWords | None = None,
          limit: int = MAX_LABEL) -> str:
    """A name as the screen draws it: its letters, the word Allah as its
    ligature, and in a house that writes Arabic-Indic digits, its numbers in
    them (esp/text.py). `fallback` is said when nothing of it can be drawn."""
    indic = bool(words and words.indic)
    kept = ligatured(screen_text(text, limit, indic=indic))
    if not kept:
        return fallback
    return indic_name(kept) if indic else kept


def numbered(template: str, number: int, words: ScreenWords) -> str:
    """"Light 2", with the number as the house writes it."""
    said = template.format(number=number)
    return indic_name(said) if words.indic else said


def _glyphsets(texts: list[str]) -> list[str]:
    sets = ["GF_Latin_Core"]
    joined = "".join(texts)
    if has(joined, GREEK):
        sets.append("GF_Greek_Core")
    if has(joined, CYRILLIC):
        sets.append("GF_Cyrillic_Core")
    return sets


# --- a small YAML writer -----------------------------------------------------------
#
# ESPHome's tags (`!secret`, `!lambda`) and its comments are the reason this is
# not PyYAML: the config is read by a person, in ESPHome's editor.


class Raw(str):
    """Written as it is: a pin, a color, `!secret name`."""


class Lambda(str):
    """A C++ lambda: `!lambda` and a block."""


def _quoted(text: str) -> str:
    # Invisible characters (the left-to-right mark) as escapes a person can see.
    return "".join(
        f"\\u{ord(ch):04X}" if unicodedata.category(ch) == "Cf" else ch
        for ch in json.dumps(text, ensure_ascii=False)
    )


def _scalar(value: object) -> str:
    if isinstance(value, Raw):
        return str(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    return _quoted(str(value))


def _dump(value: object, indent: int = 0) -> list[str]:
    pad = " " * indent
    out: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, Lambda):
                out.append(f"{pad}{key}: !lambda |-")
                out += [f"{pad}  {line}" for line in item.splitlines()]
            elif isinstance(item, dict | list) and item:
                out.append(f"{pad}{key}:")
                out += _dump(item, indent + 2)
            elif isinstance(item, dict | list) or item is None:
                out.append(f"{pad}{key}:")
            else:
                out.append(f"{pad}{key}: {_scalar(item)}")
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, dict | list) and item:
                lines = _dump(item, indent + 2)
                out.append(f"{pad}- {lines[0][indent + 2:]}")
                out += lines[1:]
            else:
                out.append(f"{pad}- {_scalar(item)}")
    else:
        out.append(f"{pad}{_scalar(value)}")
    return out


def _section(value: dict, comment: str = "") -> str:
    head = "".join(f"# {line}\n" for line in comment.splitlines())
    return head + "\n".join(_dump(value)) + "\n"


def _color(value: int) -> Raw:
    return Raw(f"0x{value & 0xFFFFFF:06X}")


# --- the layout, in pixels ---------------------------------------------------------


@dataclass(frozen=True)
class Layout:
    """Where everything goes on a `width` x `height` panel.

    Landscape panels put the clock on the left and the controls on the right;
    the rest stack them. With no controls the clock has the whole screen.
    """

    width: int
    height: int
    controls: bool
    landscape: bool
    pad: int
    gap: int
    clock_font: int
    body_font: int
    big_font: int
    icon_font: int
    info_w: int
    info_h: int
    clock_h: int
    line_h: int
    alert_h: int
    pane_w: int
    pane_h: int
    row_h: int
    tile_w: int
    #: The lines the date and the weather may each wrap to (2 on a small panel,
    #: whose narrow clock column would cut them short).
    lines: int = 1
    #: A line for the game of the moment under the weather (`Spec.sports`),
    #: wrapping to `lines` as the date and the weather do.
    sports: bool = False

    @property
    def info_needs(self) -> int:
        """The height the clock, the date, the weather, the game and the alert take."""
        game = self.lines * self.line_h + self.gap if self.sports else 0
        return self.clock_h + 2 * self.lines * self.line_h + self.alert_h + 3 * self.gap + game


#: The built-in LVGL icon font sizes (Montserrat), for the play/pause symbol.
_ICON_SIZES = (20, 24, 28, 32, 36, 40, 48)


#: Below this short side the panel gets the compact layout (`_compact`).
COMPACT_BELOW = 320


def _compact(width: int, height: int, *, controls: bool) -> Layout:
    """A 320x240 panel: scaling the big layout down would leave 10-pixel text
    and 30-pixel buttons, so the sizes are set for it. The text stays at 16
    pixels and a button at 48 and up; the clock goes in a narrow column on the
    left and the controls take the rest, with the date and the weather
    wrapping to two lines under the clock."""
    pad, gap, body = 6, 4, 16
    line_h = round(body * 1.3)
    alert_h = 28
    if not controls:
        clock = 56
        info_w, info_h = width - 2 * pad, height - 2 * pad
        return Layout(
            width=width, height=height, controls=False, landscape=False, pad=pad, gap=gap,
            clock_font=clock, body_font=body, big_font=22, icon_font=20, info_w=info_w,
            info_h=info_h, clock_h=round(clock * 1.2), line_h=line_h, alert_h=alert_h,
            pane_w=0, pane_h=0, row_h=0, tile_w=0,
        )
    # A wide panel (the boards here are 320x240). The clock's column holds
    # "12:59 PM" at 24 pixels; a tile keeps 48 pixels and more.
    clock = 24
    info_w = round((width - 2 * pad - gap) * 0.4)
    pane_w = width - 2 * pad - gap - info_w
    pane_h = info_h = height - 2 * pad
    return Layout(
        width=width, height=height, controls=True, landscape=True, pad=pad, gap=gap,
        clock_font=clock, body_font=body, big_font=22, icon_font=20, info_w=info_w,
        info_h=info_h, clock_h=round(clock * 1.2), line_h=line_h, alert_h=alert_h,
        pane_w=pane_w, pane_h=pane_h, row_h=min(56, (pane_h - 3 * gap) // 4),
        tile_w=(pane_w - 2 * gap) // 3, lines=2,
    )


def layout_for(width: int, height: int, *, controls: bool, tiles: int = MAX_TILES,
               sports: bool = False) -> Layout:
    if min(width, height) < COMPACT_BELOW:
        return replace(_compact(width, height, controls=controls), sports=sports)
    k = min(width, height) / 480
    pad, gap = round(16 * k), round(8 * k)
    body = round(20 * k)
    line_h = round(body * 1.3)
    alert_h = round(40 * k)
    landscape = controls and width >= height * 1.4
    if not controls:
        clock = round(112 * k)
        info_w, info_h = width - 2 * pad, height - 2 * pad
        pane_w = pane_h = row_h = tile_w = 0
    else:
        clock = round(64 * k)
        if landscape:
            info_w = round((width - 2 * pad - 2 * gap) * 0.42)
            info_h = height - 2 * pad
            pane_w = width - 2 * pad - 2 * gap - info_w
            pane_h = info_h
        else:
            info_w = pane_w = width - 2 * pad
            info_h = round(clock * 1.2) + 2 * line_h + alert_h + 3 * gap
            if sports:
                info_h += line_h + gap
            pane_h = height - 2 * pad - gap - info_h
        # Four rows at most: the lights, two rows of tiles, the thermostat.
        row_h = min(round(64 * k), (pane_h - 3 * gap) // 4)
        tile_w = (pane_w - 2 * gap) // 3
    icon = min(_ICON_SIZES, key=lambda size: abs(size - round(28 * k)))
    return Layout(
        width=width, height=height, controls=controls, landscape=landscape, pad=pad, gap=gap,
        clock_font=clock, body_font=body, big_font=round(30 * k), icon_font=icon,
        info_w=info_w, info_h=info_h, clock_h=round(clock * 1.2), line_h=line_h,
        alert_h=alert_h, pane_w=pane_w, pane_h=pane_h, row_h=row_h, tile_w=tile_w,
        sports=sports,
    )


# --- the config --------------------------------------------------------------------


def tiles_of(controls: Controls) -> tuple[list[Light], list[Scene], Media | None]:
    """The tiles under the Lights row: each light when there is more than one,
    then scenes, then play/pause; six at most."""
    lights = list(controls.lights[:MAX_LIGHT_TILES]) if len(controls.lights) > 1 else []
    room = MAX_TILES - len(lights) - (1 if controls.media else 0)
    scenes = list(controls.scenes[: min(MAX_SCENE_TILES, room)])
    return lights, scenes, controls.media


def _action(action: str, **data: object) -> dict:
    return {"homeassistant.action": {"action": action, "data": dict(data)}}


def _box(**extra: object) -> dict:
    """A container nobody sees: no background, border, padding or scrolling."""
    return {
        "bg_opa": Raw("TRANSP"), "border_width": 0, "pad_all": 0, "radius": 0,
        "scrollable": False, **extra,
    }


def _flex(flow: str, lay: Layout, main: str = "START", cross: str = "CENTER") -> dict:
    return {
        "type": Raw("FLEX"), "flex_flow": Raw(flow), "flex_align_main": Raw(main),
        "flex_align_cross": Raw(cross), "flex_align_track": Raw(cross),
        "pad_row": lay.gap, "pad_column": lay.gap,
    }


def noto_drop(size: int) -> int:
    """How many pixels lower ESPHome draws a Noto Sans Arabic glyph than an
    Inter one at `size`: the two ascenders as FreeType rounds them (up)."""
    def ascent(units: int, em: int) -> int:
        return -(-units * size // em)
    return ascent(*NOTO_ARABIC_ASCENT) - ascent(*INTER_ASCENT)


def _lift(size: int) -> dict:
    """A label drawn in Noto Sans Arabic on an Inter font, lifted back onto
    the line: its text starts `noto_drop` higher. LVGL cuts the text at the
    label's bottom edge, which stays where it is: lower, a cut-off name
    showed a sliver of its next line. Its height must be set: the padding
    would shrink an automatic one."""
    return {"pad_top": -noto_drop(size)}


def arabic_label(text: str) -> bool:
    """Drawn wholly in Noto Sans Arabic: Arabic letters and no letters of
    another script (digits and punctuation come from it too in an Arabic
    house, `ARABIC_NEUTRALS`)."""
    return has(text, ARABIC) and not any(
        ch.isalpha() and not within(ch, ARABIC) for ch in text)


def _own_dir(text: str) -> dict:
    """A name written right to left finds its own direction (LVGL's bidi)."""
    return {"base_dir": Raw("AUTO")} if has(text, RTL) else {}


#: Inter's narrow and wide letters; the rest are about 0.57 of the font size
#: (Noto Sans Arabic's letters vary more: alef, lam, dal, reh and waw are
#: about 0.28, the joined ones 0.78, as the SDL render showed).
_ARABIC_NARROW = frozenset("ادذرزوءلأإآ")
_NARROW, _WIDE = frozenset("ijlrtfI.,:;'|!()[] "), frozenset("mwMW@%&")


def _text_width(text: str, font: int) -> float:
    """About how wide `text` is drawn, in pixels."""
    ems = sum(0.3 if ch in _NARROW else 0.88 if ch in _WIDE
              else 0.68 if ch.isupper() else 1.0 if ord(ch) > 0x2E7F
              else (0.28 if ch in _ARABIC_NARROW else 0.78) if 0x600 <= ord(ch) <= 0x6FF
              else 0.57 for ch in text)
    return ems * font


def _cut(word: str, width: int, font: int) -> str:
    """`word` cut so that, with "…", it is no wider than `width`."""
    while len(word) > 1 and _text_width(word + "…", font) > width:
        word = word[:-1]
    return word + "…"


def fitted(text: str, width: int, font: int, lines: int) -> str:
    """`text` as a tile of `width` shows it: LVGL wraps at spaces, but breaks
    inside a word that is wider than the line (a CYD's 50 px tile: "Übergr"
    over "oße"), and says nothing when it cuts a name. The first word that
    does not fit a line by itself is cut with "…" and the name ends there; a
    name whose words all fit is left to LVGL, which wraps it and cuts a third
    line with "…". Chinese and Japanese break between any two characters, as
    they should, and are left alone."""
    if " " not in text or has(text, CJK):
        return text
    kept: list[str] = []
    for word in text.split():
        if _text_width(word, font) > width:
            kept.append(_cut(word, width, font))
            break
        kept.append(word)
    else:
        return text
    # Words that wrapped past the last line would not be shown anyway.
    rows, row = 1, ""
    for index, word in enumerate(kept):
        joined = f"{row} {word}" if row else word
        if _text_width(joined, font) > width:
            rows, row = rows + 1, word
            if rows > lines:
                kept = kept[:index]
                kept[-1] = _cut(kept[-1].rstrip("…"), width, font)
                break
        else:
            row = joined
    return " ".join(kept)


def _wraps(text: str, width: int, font: int) -> bool:
    """Whether a name may take more than a line. One word only breaks when it
    is far too long; a near miss there would sit off the button's middle."""
    return _text_width(text, font) > (width if " " in text else 1.5 * width)


def _tile_lines(lay: Layout) -> int:
    """How many lines a name may take on a tile."""
    return max(1, min(2, lay.row_h // lay.line_h))


def latin_label(text: str) -> bool:
    """A name in Latin, Greek or Cyrillic letters only: no Arabic, Hebrew or
    Chinese, Japanese or Korean in it."""
    return any(ch.isalpha() for ch in text) and not has(text, RTL + CJK)


def _body_font(text: str, spec: Spec) -> str:
    """The font a name is drawn in. In an Arabic house the body font takes its
    digits from Noto Sans Arabic (`ARABIC_NEUTRALS`), which sit about 0.4 em
    low in a label of Latin letters ("Desk 2"): those names get the same
    Inter without Noto Sans Arabic."""
    return "font_body_latin" if spec.words.arabic and latin_label(text) else "font_body"


def _button(widget_id: str, text: str, lay: Layout, *, width: int, on_click: list,
            font: str = "font_body") -> dict:
    # A name that may wrap gets the height of two lines: LVGL's DOT mode only
    # cuts a label whose height is set, and a third line ran off the button (#286).
    inner = width - 2 * lay.gap
    body = font.startswith("font_body")
    if body:
        # Only at spaces, and a name that does not fit ends with "…".
        text = fitted(text, inner, lay.body_font, _tile_lines(lay))
    wraps = body and _wraps(text, inner, lay.body_font)
    two = {"height": min(2, lay.row_h // lay.line_h) * lay.line_h} if wraps else {}
    near = _text_width(text, lay.body_font) > inner
    if body and near and not wraps and " " not in text and not has(text, CJK):
        # One word on one line: a near miss is cut with "…" rather than
        # broken inside the word ("Ceilin" over "g" on a CYD's tile, #270).
        # Chinese and Japanese break between any two characters, as they should.
        two = {"height": lay.line_h}
    lift = {}
    if body and arabic_label(text):
        lift = {"height": lay.line_h, **two, **_lift(lay.body_font)}
    return {
        "button": {
            "id": Raw(widget_id), "styles": Raw("tile"), "width": width, "height": lay.row_h,
            "checked": {"bg_color": Raw("${accent}"), "text_color": Raw("${accent_ink}")},
            "widgets": [{
                "label": {
                    "align": Raw("CENTER"), "text": text, "text_font": Raw(font),
                    "width": inner, **two, **lift, "long_mode": Raw("DOT"),
                    "text_align": Raw("CENTER"), **_own_dir(text),
                },
            }],
            "on_click": on_click,
        },
    }


def _info(spec: Spec, lay: Layout) -> dict:
    centered = not lay.controls
    cross = "CENTER" if centered else "START"
    # The page's own direction puts a right-to-left house's lines on the right.
    text_align = Raw("CENTER" if centered else "RIGHT" if spec.words.rtl else "LEFT")

    # The date, the weather and the alert come in the house's language: in an
    # Arabic house, drawn in Noto Sans Arabic, lifted onto the line.
    arabic = spec.words.arabic
    # LVGL 9.6 draws a line it wrapped itself in a right-to-left label about a
    # space further right than it measured it, past the box's edge, where the
    # first letter was cut off (seen in the CYD's render, #270); a space of
    # padding on the right keeps it inside.
    edge = {"pad_right": round(lay.body_font / 4)} if spec.words.rtl and not centered else {}

    def line(widget_id: str, text: str, color: str) -> dict:
        return {
            "label": {
                "id": Raw(widget_id), "text": text, "width": lay.info_w,
                "height": lay.lines * lay.line_h,
                "long_mode": Raw("DOT"), "text_color": Raw(color), "text_align": text_align,
                **_own_dir(text), **edge, **(_lift(lay.body_font) if arabic else {}),
            },
        }

    return {
        "obj": _box(
            width=lay.info_w, height=lay.info_h,
            layout=_flex("COLUMN", lay, "CENTER" if centered else "START", cross),
            widgets=[
                {"label": {
                    "id": Raw("clock_label"), "text": "--:--", "text_font": Raw("font_clock"),
                    "width": lay.info_w, "height": lay.clock_h, "text_align": text_align,
                    # Its own color: LVGL's theme gives the box around it dark text.
                    "text_color": Raw("${text}"),
                    **(_lift(lay.clock_font) if spec.words.indic else {}),
                }},
                line("date_label", spec.room, "${text}"),
                line("weather_label", "", "${dim}"),
                *([{"label": {
                    # The game of the moment (#316): one line, hidden while no team plays.
                    "id": Raw("sports_label"), "text": "", "hidden": True,
                    "width": lay.info_w, "height": lay.lines * lay.line_h,
                    "long_mode": Raw("DOT"),
                    "text_color": Raw("${text}"), "text_align": text_align,
                    **edge, **(_lift(lay.body_font) if arabic else {}),
                }}] if spec.sports else []),
                {"obj": {
                    "id": Raw("alert_box"), "hidden": True, "width": lay.info_w,
                    "height": lay.alert_h, "bg_color": Raw("${alert}"), "bg_opa": Raw("COVER"),
                    "radius": Raw("${radius}"), "border_width": 0, "pad_all": 0,
                    "scrollable": False,
                    "widgets": [{"label": {
                        "id": Raw("alert_label"), "align": Raw("CENTER"), "text": "",
                        "width": lay.info_w - 2 * lay.gap, "long_mode": Raw("SCROLL_CIRCULAR"),
                        "text_color": Raw("${alert_ink}"), "text_align": Raw("CENTER"),
                        **({"height": lay.line_h, **_lift(lay.body_font)} if arabic else {}),
                    }}],
                }},
            ],
        ),
    }


def _all_lights(controls: Controls) -> str:
    return ", ".join(light.entity for light in controls.lights)


def _pane(spec: Spec, lay: Layout) -> dict:
    controls = spec.controls
    rows: list[dict] = []
    if controls.lights:
        everything = _all_lights(controls)
        button_w = lay.tile_w
        rows.append({"obj": _box(
            width=lay.pane_w, height=lay.row_h, layout=_flex("ROW", lay),
            widgets=[
                _button("lights_button", spec.words.lights, lay, width=button_w,
                        font=_body_font(spec.words.lights, spec),
                        on_click=[_action("light.toggle", entity_id=everything)]),
                # The slider sits in a box of its own, so its knob has room at both ends.
                {"obj": _box(
                    width=lay.pane_w - button_w - lay.gap, height=lay.row_h,
                    widgets=[{"slider": {
                        "id": Raw("lights_slider"), "align": Raw("CENTER"),
                        "width": lay.pane_w - button_w - lay.gap - 2 * lay.pad,
                        "height": max(8, lay.row_h // 4),
                        "min_value": 1, "max_value": 100, "value": 50,
                        "ext_click_area": lay.gap,
                        "bg_color": Raw("${surface}"),
                        "indicator": {"bg_color": Raw("${accent}")},
                        "knob": {"bg_color": Raw("${text}")},
                        "on_release": [_action(
                            "light.turn_on", entity_id=everything,
                            brightness_pct=Lambda("return (int) x;"),
                        )],
                    }}],
                )},
            ],
        )})
    lights, scenes, media = tiles_of(controls)
    tiles: list[dict] = []
    for i, light in enumerate(lights):
        tiles.append(_button(f"light_tile_{i}", light.label, lay, width=lay.tile_w,
                             font=_body_font(light.label, spec),
                             on_click=[_action("light.toggle", entity_id=light.entity)]))
    for i, scene in enumerate(scenes):
        tiles.append(_button(f"scene_tile_{i}", scene.label, lay, width=lay.tile_w,
                             font=_body_font(scene.label, spec),
                             on_click=[_action("scene.turn_on", entity_id=scene.entity)]))
    if media:
        # LVGL's own icon font: "" is play, "" pause.
        tiles.append(_button(
            "media_tile", "", lay, width=lay.tile_w,
            font=f"montserrat_{lay.icon_font}",
            on_click=[_action("media_player.media_play_pause", entity_id=media.entity)],
        ))
        tiles[-1]["button"]["widgets"][0]["label"]["id"] = Raw("media_icon")
    if tiles:
        height = lay.row_h if len(tiles) <= 3 else 2 * lay.row_h + lay.gap
        rows.append({"obj": _box(
            width=lay.pane_w, height=height, layout=_flex("ROW_WRAP", lay), widgets=tiles,
        )})
    if controls.climate:
        climate = controls.climate
        small = max(lay.row_h, lay.tile_w // 2)

        def step(widget_id: str, sign: str, text: str) -> dict:
            bound = (f"std::min({climate.high:.1f}f, id(climate_target) + {climate.step:.2f}f)"
                     if sign == "+" else
                     f"std::max({climate.low:.1f}f, id(climate_target) - {climate.step:.2f}f)")
            return _button(widget_id, text, lay, width=small, font="font_big", on_click=[{
                "if": {
                    "condition": {"lambda": Raw("'return !std::isnan(id(climate_target));'")},
                    "then": [
                        {"lambda": Raw(f"'id(climate_target) = {bound};'")},
                        {"script.execute": Raw("show_climate")},
                        _action("climate.set_temperature", entity_id=climate.entity,
                                temperature=Lambda("return id(climate_target);")),
                    ],
                },
            }])

        # The setpoint ("21.5°") is five glyphs at the big font, about 2.7 em:
        # three ems keep it on one line, whatever the board's size (#318).
        set_w = max(small, round(3 * lay.big_font))
        name_w = lay.pane_w - 2 * small - set_w - 3 * lay.gap
        # On a narrow pane the thermostat's name would be a dot or two: it
        # goes, and the setpoint takes its room.
        named = name_w >= MIN_NAME_W
        rows.append({"obj": _box(
            width=lay.pane_w, height=lay.row_h, layout=_flex("ROW", lay),
            widgets=[
                *([{"label": {
                    "text": climate.label, "text_font": Raw(_body_font(climate.label, spec)),
                    "long_mode": Raw("DOT"), "text_color": Raw("${dim}"),
                    **({"height": lay.line_h, **_lift(lay.body_font)}
                       if arabic_label(climate.label) else {}),
                    "width": name_w, **_own_dir(climate.label),
                }}] if named else []),
                step("climate_down", "-", "-"),
                {"label": {
                    "id": Raw("climate_label"), "text": "--", "text_font": Raw("font_big"),
                    "text_color": Raw("${text}"),
                    **({"height": round(lay.big_font * 1.25), **_lift(lay.big_font)}
                       if spec.words.indic else {}),
                    "width": set_w if named else lay.pane_w - 2 * small - 2 * lay.gap,
                    "long_mode": Raw("CLIP"), "text_align": Raw("CENTER"),
                }},
                step("climate_up", "+", "+"),
            ],
        )})
    return {"obj": _box(
        width=lay.pane_w, height=lay.pane_h, layout=_flex("COLUMN", lay, "CENTER"), widgets=rows,
    )}


def _lvgl(spec: Spec, lay: Layout) -> dict:
    widgets = [_info(spec, lay)]
    if lay.controls:
        widgets.append(_pane(spec, lay))
    return {"lvgl": {
        "displays": [Raw("panel")],
        "touchscreens": [Raw("touch")],
        "buffer_size": Raw("25%"),
        **({"rotation": spec.rotation} if spec.rotation else {}),
        "style_definitions": [{
            "id": Raw("tile"), "bg_color": Raw("${surface}"), "bg_opa": Raw("COVER"),
            "text_color": Raw("${text}"), "radius": Raw("${radius}"), "border_width": 0,
            "shadow_width": 0, "pad_all": 0,
        }],
        "on_idle": [{
            "timeout": Raw("${idle_timeout}"),
            "then": [{"script.execute": Raw("screen_rest")}],
        }],
        "pages": [{
            "id": Raw("room_page"), "bg_color": Raw("${bg}"), "bg_opa": Raw("COVER"),
            # A right-to-left house: the layout mirrored, every line read right to left.
            **({"base_dir": Raw("RTL")} if spec.words.rtl else {}),
            "text_color": Raw("${text}"), "text_font": Raw("font_body"),
            "pad_all": lay.pad, "scrollable": False,
            "layout": _flex("ROW" if lay.landscape else "COLUMN", lay, "SPACE_BETWEEN"),
            "widgets": widgets,
        }],
    }}


def _static_texts(spec: Spec) -> list[str]:
    """Every word written into the config, as the screen will draw it."""
    controls = spec.controls
    static = [spec.room] + [x.label for x in controls.lights + controls.scenes]
    if controls.lights:
        static.append(spec.words.lights)
    if controls.climate:
        static.append(controls.climate.label)
    return static


def _gfont(family: str, weight: int) -> dict:
    return {"type": Raw("gfonts"), "family": Raw(family), "weight": weight}


def _fonts(spec: Spec, lay: Layout) -> dict:
    controls = spec.controls
    static = _static_texts(spec)
    # A name cut for its tile (`fitted`) is joined anew, so its letters take
    # other forms than in the whole name: the font holds those too.
    static += [fitted(x, lay.tile_w - 2 * lay.gap, lay.body_font, _tile_lines(lay))
               for x in static[1:] if x]
    clock: dict = {"id": Raw("font_clock"), "file": _gfont("Inter", 600),
                   "size": lay.clock_font, "bpp": 4, "glyphs": "0123456789:-APM "}
    shaped = lv_shape(spec.words.am) + lv_shape(spec.words.pm)
    marks = "".join(sorted(set(shaped) - set("0123456789:-APM ")))
    if spec.words.indic:
        # An Arabic-Indic clock: its digits, the colon and the 12-hour marks,
        # all from Noto Sans Arabic so they sit on one line (`_lift`).
        clock["glyphs"] = "-APM"
        glyphs = ARABIC_DIGITS[:10] + ": " + (marks if spec.hour12 else "")
        clock["extras"] = [{"file": _gfont("Noto Sans Arabic", 600), "glyphs": glyphs}]
    elif spec.words.cjk and spec.hour12:
        # 下午2:05, 午後2:05: the marks come from the house's Noto Sans.
        clock["extras"] = [{"file": _gfont(house_cjk_family(spec.words.locale), 600),
                            "glyphs": "".join(sorted(set(spec.words.am + spec.words.pm)))}]
    elif spec.hour12 and marks:
        # The 12-hour marks of an Arabic clock ("ص", "م"), and the left-to-right
        # mark that keeps the time before them; Noto Sans Arabic draws both.
        clock["extras"] = [{"file": _gfont("Noto Sans Arabic", 600), "glyphs": marks + LRM}]
    body: dict = {
        "id": Raw("font_body"), "file": _gfont("Inter", 500), "size": lay.body_font, "bpp": 4,
        # Greek and Cyrillic come along when a name here uses them.
        "glyphsets": [Raw(name) for name in _glyphsets(static)],
        "ignore_missing_glyphs": True,
    }
    # Arabic, Hebrew, Chinese, Japanese and Korean: only the glyphs the names
    # use, and in an Arabic house the whole alphabet (the date, the weather and
    # an alert come in Arabic).
    extras = extra_glyphs(static, spec.words.locale, spec.words.glyphs)
    if extras:
        body["extras"] = [{"file": _gfont(family, 500), "glyphs": glyphs}
                          for family, glyphs in extras.items()]
    fonts = [clock, body]
    if spec.words.arabic and any(latin_label(t) for t in static[1:]):
        fonts.append({"id": Raw("font_body_latin"), "file": _gfont("Inter", 500),
                      "size": lay.body_font, "bpp": 4, "glyphsets": body["glyphsets"],
                      "ignore_missing_glyphs": True})
    if controls.climate:
        big: dict = {"id": Raw("font_big"), "file": _gfont("Inter", 600),
                     "size": lay.big_font, "bpp": 4, "glyphs": "0123456789.-+° "}
        if spec.words.indic:
            # The setpoint in Arabic-Indic digits, with the Arabic decimal sign
            # and its degree sign, from Noto Sans Arabic (`_lift`).
            big["glyphs"] = "0123456789.-+ "
            big["extras"] = [{"file": _gfont("Noto Sans Arabic", 600),
                              "glyphs": ARABIC_DIGITS[:11] + "°"}]
        fonts.append(big)
    return {"font": fonts}


def _indic_clock(spec: Spec) -> Lambda:
    """The time in Arabic-Indic digits, written back to front: LVGL's bidi
    takes them for Arabic letters and reverses the run (esp/text.py
    `lv_order`), so "٥٠:٢ م" is drawn "٢:٠٥ م"."""
    digits = ", ".join(json.dumps(d, ensure_ascii=False) for d in ARABIC_DIGITS[:10])
    if spec.hour12:
        am, pm = (json.dumps(x, ensure_ascii=False) for x in (spec.words.am, spec.words.pm))
        time = ('snprintf(t, sizeof(t), "%d:%02d", (now.hour + 11) % 12 + 1, now.minute);',
                f"std::string mark = now.hour < 12 ? {am} : {pm};")
        tail = 'out += " "; out += mark;'
    else:
        time = ('snprintf(t, sizeof(t), "%02d:%02d", now.hour, now.minute);', "")
        tail = ""
    lines = [
        "auto now = id(clock_time).now();",
        f"static const char *const digits[] = {{{digits}}};",
        "char t[16];", *[x for x in time if x],
        "std::string out;",
        "for (int i = (int) strlen(t) - 1; i >= 0; i--) {",
        "  if (t[i] >= '0' && t[i] <= '9') out += digits[t[i] - '0']; else out += t[i];",
        "}",
        *([tail] if tail else []),
        "return out;",
    ]
    return Lambda("\n".join(lines))


def _indic_setpoint(decimals: int) -> Lambda:
    """The thermostat's setpoint in Arabic-Indic digits ("٢١٫٥°"), the number
    written back to front for LVGL's bidi, as the clock's is."""
    digits = ", ".join(json.dumps(d, ensure_ascii=False) for d in ARABIC_DIGITS[:10])
    return Lambda("\n".join([
        f"static const char *const digits[] = {{{digits}}};",
        "char t[16];",
        f'snprintf(t, sizeof(t), "%.{decimals}f", id(climate_target));',
        "std::string out;",
        "for (int i = (int) strlen(t) - 1; i >= 0; i--) {",
        "  if (t[i] >= '0' && t[i] <= '9') out += digits[t[i] - '0'];",
        f"  else if (t[i] == '.') out += {json.dumps(ARABIC_DIGITS[10], ensure_ascii=False)};",
        "  else out += t[i];",
        "}",
        'out += "°";',
        "return out;",
    ]))


def _clock_update(spec: Spec) -> dict:
    now = "id(clock_time).now()"
    if spec.words.indic:
        text: dict | Lambda = _indic_clock(spec)
    elif spec.hour12 and spec.words.cjk:
        am, pm = (json.dumps(x, ensure_ascii=False) for x in (spec.words.am, spec.words.pm))
        # "下午2:05": the mark first, then the time.
        text = {"format": "%s%d:%02d", "args": [
            f"{now}.hour < 12 ? {am} : {pm}", f"({now}.hour + 11) % 12 + 1", f"{now}.minute",
        ]}
    elif spec.hour12:
        am, pm = (json.dumps(x, ensure_ascii=False) for x in (spec.words.am, spec.words.pm))
        # "2:05 م" in Arabic: the mark after the minutes keeps LVGL's bidi from
        # reading the whole time as right-to-left and reversing it.
        gap = f"{LRM} " if spec.words.rtl else " "
        text = {"format": f"%d:%02d{gap}%s", "args": [
            f"({now}.hour + 11) % 12 + 1", f"{now}.minute", f"{now}.hour < 12 ? {am} : {pm}",
        ]}
    else:
        text = {"format": "%02d:%02d", "args": [f"{now}.hour", f"{now}.minute"]}
    return {"if": {
        "condition": {"time.has_time": None},
        "then": [{"lvgl.label.update": {"id": Raw("clock_label"), "text": text}}],
    }}


def _home_assistant(spec: Spec) -> tuple[list[dict], list[dict]]:
    """The Home Assistant states the controls follow: text sensors, sensors."""
    controls = spec.controls
    texts: list[dict] = []
    numbers: list[dict] = []
    lights, _scenes, media = tiles_of(controls)
    tile_of = {light.entity: i for i, light in enumerate(lights)}
    for i, light in enumerate(controls.lights[:MAX_WATCHED_LIGHTS]):
        then: list[dict] = [{"script.execute": Raw("show_lights")}]
        if light.entity in tile_of:
            then.insert(0, {"lvgl.widget.update": {
                "id": Raw(f"light_tile_{tile_of[light.entity]}"),
                "state": {"checked": Lambda('return x == "on";')},
            }})
        texts.append({"platform": Raw("homeassistant"), "id": Raw(f"ha_light_{i}"),
                      "entity_id": Raw(light.entity), "on_value": then})
    if controls.lights:
        numbers.append({
            "platform": Raw("homeassistant"), "id": Raw("ha_brightness"),
            "entity_id": Raw(controls.lights[0].entity), "attribute": Raw("brightness"),
            "on_value": [{"if": {
                "condition": {"lambda": Raw("'return !std::isnan(x);'")},
                "then": [{"lvgl.slider.update": {
                    "id": Raw("lights_slider"),
                    "value": Lambda("return std::max(1.0f, x / 2.55f);"),
                }}],
            }}],
        })
    if media:
        texts.append({
            "platform": Raw("homeassistant"), "id": Raw("ha_media"),
            "entity_id": Raw(media.entity),
            "on_value": [{"lvgl.label.update": {
                "id": Raw("media_icon"),
                "text": Lambda('return std::string(x == "playing" ? "\\uF04C" : "\\uF04B");'),
            }}],
        })
    if controls.climate:
        numbers.append({
            "platform": Raw("homeassistant"), "id": Raw("ha_climate_target"),
            "entity_id": Raw(controls.climate.entity), "attribute": Raw("temperature"),
            "on_value": [
                {"lambda": Raw("'id(climate_target) = x;'")},
                {"script.execute": Raw("show_climate")},
            ],
        })
    return texts, numbers


def _scripts(spec: Spec, secret: str) -> list[dict]:
    controls = spec.controls
    wake = [
        {"if": {"condition": {"lvgl.is_paused": None},
                "then": [{"lvgl.resume": None}, {"lvgl.widget.redraw": None}]}},
        {"light.turn_on": {
            "id": Raw("display_backlight"),
            "brightness": Lambda("return id(night) ? ${night_brightness} : ${day_brightness};"),
        }},
    ]
    scripts: list[dict] = [
        {"id": Raw("fetch_state"), "mode": Raw("single"), "then": [{"if": {
            "condition": {"wifi.connected": None},
            "then": [{"http_request.get": {
                "url": Raw("${homeframe_url}/api/esp/device/${screen_id}/state"),
                "request_headers": {
                    "X-Homeframe-Key": Raw(f"!secret {secret}"),
                    # A pointer that outlives the call: these headers take `const char *`.
                    "X-RSSI": Raw("!lambda 'static std::string v; "
                                  "v = to_string((int) id(wifi_rssi).state); return v.c_str();'"),
                    "X-Firmware": Raw("!lambda 'return \"ESPHome \" ESPHOME_VERSION;'"),
                },
                "capture_response": True,
                "max_response_buffer_size": 1024,
                "on_response": {"then": [
                    {"lambda": Lambda(
                        "if (response->status_code != 200) return;\n"
                        "json::parse_json(body, [](JsonObject root) -> bool {\n"
                        '  id(date_text) = root["date"] | "";\n'
                        '  id(weather_text) = root["weather"] | "";\n'
                        '  id(alert_text) = root["alert"] | "";\n'
                        + ('  id(sports_text) = root["sports"] | "";\n' if spec.sports else "")
                        + '  id(alert_critical) = root["critical"] | false;\n'
                        '  id(night) = root["night"] | false;\n'
                        "  return true;\n"
                        "});"
                    )},
                    {"script.execute": Raw("show_state")},
                ]},
            }}],
        }}]},
        {"id": Raw("show_state"), "then": [
            {"if": {
                "condition": {"lambda": Raw("'return !id(date_text).empty();'")},
                "then": [{"lvgl.label.update": {
                    "id": Raw("date_label"), "text": Lambda("return id(date_text);"),
                }}],
            }},
            {"lvgl.label.update": {
                "id": Raw("weather_label"), "text": Lambda("return id(weather_text);"),
            }},
            *([{"if": {
                "condition": {"lambda": Raw("'return id(sports_text).empty();'")},
                "then": [{"lvgl.widget.hide": Raw("sports_label")}],
                "else": [
                    {"lvgl.label.update": {
                        "id": Raw("sports_label"), "text": Lambda("return id(sports_text);"),
                    }},
                    {"lvgl.widget.show": Raw("sports_label")},
                ],
            }}] if spec.sports else []),
            {"if": {
                "condition": {"lambda": Raw("'return id(alert_text).empty();'")},
                "then": [{"lvgl.widget.hide": Raw("alert_box")}],
                "else": [
                    {"lvgl.label.update": {
                        "id": Raw("alert_label"),
                        "text": Lambda("return id(alert_text);"),
                    }},
                    {"if": {
                        "condition": {"lambda": Raw("'return id(alert_critical);'")},
                        "then": [{"lvgl.widget.update": {
                            "id": Raw("alert_box"), "bg_color": Raw("${alert}")}}],
                        "else": [{"lvgl.widget.update": {
                            "id": Raw("alert_box"), "bg_color": Raw("${warn}")}}],
                    }},
                    {"lvgl.widget.show": Raw("alert_box")},
                ],
            }},
            # Night began or ended, or something critical came up in the dark.
            {"if": {
                "condition": {"lambda": Raw(
                    "'return id(night) != id(night_shown) || "
                    "(id(alert_critical) && !id(alert_text).empty() && !id(alert_woke));'"
                )},
                "then": [
                    {"lambda": Lambda(
                        "id(night_shown) = id(night);\n"
                        "id(alert_woke) = id(alert_critical) && !id(alert_text).empty();"
                    )},
                    {"script.execute": Raw("screen_wake")},
                ],
            }},
            {"if": {
                "condition": {"lambda": Raw(
                    "'return !id(alert_critical) || id(alert_text).empty();'")},
                "then": [{"lambda": Raw("'id(alert_woke) = false;'")}],
            }},
        ]},
        {"id": Raw("screen_wake"), "then": wake},
        # Nobody has touched it for a while: dark at night, dim by day.
        {"id": Raw("screen_rest"), "then": [{"if": {
            "condition": {"lambda": Raw("'return id(night);'")},
            "then": [
                {"light.turn_off": Raw("display_backlight")},
                {"lvgl.pause": None},
            ],
            "else": [{"light.turn_on": {
                "id": Raw("display_backlight"), "brightness": Raw("${idle_brightness}"),
            }}],
        }}]},
        {"id": Raw("show_clock"), "then": [_clock_update(spec)]},
    ]
    if spec.home_assistant and controls.lights:
        watched = range(min(len(controls.lights), MAX_WATCHED_LIGHTS))
        any_on = " || ".join(f'id(ha_light_{i}).state == "on"' for i in watched)
        scripts.append({"id": Raw("show_lights"), "then": [{"lvgl.widget.update": {
            "id": Raw("lights_button"),
            "state": {"checked": Lambda(f"return {any_on};")},
        }}]})
    if spec.home_assistant and controls.climate:
        digits = 0 if controls.climate.step >= 1 else 1
        scripts.append({"id": Raw("show_climate"), "then": [{"if": {
            "condition": {"lambda": Raw("'return !std::isnan(id(climate_target));'")},
            "then": [{"lvgl.label.update": {
                "id": Raw("climate_label"),
                "text": (_indic_setpoint(digits) if spec.words.indic else
                         {"format": f"%.{digits}f°", "args": ["id(climate_target)"]}),
            }}],
        }}]})
    return scripts


def _globals(spec: Spec) -> list[dict]:
    def text(name: str) -> dict:
        return {"id": Raw(name), "type": Raw("std::string"), "restore_value": False,
                "initial_value": "\"\""}

    def flag(name: str) -> dict:
        return {"id": Raw(name), "type": Raw("bool"), "restore_value": False,
                "initial_value": "false"}

    out = [text("date_text"), text("weather_text"), text("alert_text"),
           flag("alert_critical"), flag("alert_woke"), flag("night"), flag("night_shown")]
    if spec.sports:
        out.append(text("sports_text"))
    if spec.home_assistant and spec.controls.climate:
        out.append({"id": Raw("climate_target"), "type": Raw("float"), "restore_value": False,
                    "initial_value": "NAN"})
    return out


def _percent(value: float) -> str:
    return f"{value:.2f}"


def _labelled(controls: Controls, words: ScreenWords) -> Controls:
    """The controls with every name as the screen can draw it, whoever made them."""
    climate, media = controls.climate, controls.media
    return Controls(
        lights=tuple(Light(x.entity, label(x.label, numbered(words.light, i + 1, words), words))
                     for i, x in enumerate(controls.lights)),
        scenes=tuple(Scene(x.entity, label(x.label, numbered(words.scene, i + 1, words), words))
                     for i, x in enumerate(controls.scenes)),
        climate=Climate(climate.entity, label(climate.label, words.heat, words), climate.step,
                        climate.low, climate.high) if climate else None,
        media=Media(media.entity, label(media.label, words.music, words)) if media else None,
    )


def _build_flags(spec: Spec) -> str:
    """LVGL's right-to-left layout and Arabic joining, only when the screen
    needs them (they cost flash): ESPHome leaves both off, and takes LVGL
    options as build flags."""
    static = _static_texts(spec)
    flags = []
    if needs_bidi(static, spec.words.locale):
        flags.append("-DLV_USE_BIDI=1")
    if needs_joining(static, spec.words.locale):
        flags.append("-DLV_USE_ARABIC_PERSIAN_CHARS=1")
    if not flags:
        return ""
    return "  build_flags:\n" + "".join(f"    - {flag}\n" for flag in flags)


_MIRROR = re.compile(r"^(\s+mirror_[xy]: )(true|false)$", re.M)


def touchscreen_for(touchscreen: str, rotation: int) -> str:
    """The board's touchscreen block for a screen mounted turned by `rotation`.

    Upside down (180) flips both mirrors of the board's own
    transform and keeps its swap_xy; a board with no transform block gets one
    (all false before flipping). Checked on a real 4848S040 mounted upside
    down (#286): LVGL's rotation alone left the touch wrong, this fixed it."""
    if rotation == 0:
        return touchscreen
    if rotation != 180:
        raise ValueError("A screen can be mounted as it comes or upside down")
    if "    transform:\n" not in touchscreen:
        touchscreen = touchscreen.replace(
            "    display: panel\n",
            "    display: panel\n    transform:\n      swap_xy: false\n"
            "      mirror_x: false\n      mirror_y: false\n", 1)
    return _MIRROR.sub(lambda m: m.group(1) + ("false" if m.group(2) == "true" else "true"),
                       touchscreen)


def config_yaml(spec: Spec) -> str:
    """The screen's ESPHome config, its keys left as `!secret`s."""
    board: Board | None = BOARDS.get(spec.model)
    if board is None:
        raise ValueError(f"No ESPHome config for {spec.model}")
    server = valid_server(spec.server)
    with_ha = spec.home_assistant
    controls = _labelled(spec.controls, spec.words) if with_ha else Controls()
    spec = Spec(**{**spec.__dict__, "controls": controls, "server": server,
                   "room": label(spec.room, "", spec.words, 32)})
    lay = layout_for(board.width, board.height, controls=bool(controls), sports=spec.sports)
    secret = secret_name(spec.id)
    palette = spec.palette
    name = screen_text(spec.name, 64) or "Room screen"

    if with_ha:
        steps = f"""# 1. In Home Assistant: ESPHome add-on -> New device -> skip, then paste this.
# 2. In the ESPHome add-on's Secrets, add the lines the admin showed once:
#      {secret}: the screen's key for this server
#      {api_secret_name(spec.id)}: its Home Assistant API key
#    and, if they are not there already: wifi_ssid, wifi_password,
#    homeframe_ota_password (any password, for updates over Wi-Fi).
# 3. Install it over USB the first time. Home Assistant then finds the device:
#    add it, and in its ESPHome entry choose Configure and turn on
#    "Allow the device to perform Home Assistant actions". Until that is on,
#    the buttons do nothing.
"""
    else:
        steps = f"""# 1. In the ESPHome dashboard (or with `esphome run`): a new device, paste this.
# 2. In its secrets, add the line the admin showed once:
#      {secret}: the screen's key for this server
#    and, if they are not there already: wifi_ssid, wifi_password,
#    homeframe_ota_password (any password, for updates over Wi-Fi).
# 3. Install it over USB the first time.
# This house has no Home Assistant, so the screen shows the time, the date,
# the weather and the alert of the moment, and has no buttons.
"""
    seen = ("an owner has reported this board working." if board.reported
            else "nobody has reported running it on this board yet.")
    header = f"""# Homeframe room screen: {name}
# Generated by Homeframe {spec.version or "(development)"} for the {board.name}.
# Checked with ESPHome {ESPHOME_VERSION}; {seen}
# docs/ESP32-SCREENS.md says how to report how it went.
#
{steps}substitutions:
  name: {device_name(spec.id)}
  friendly_name: {_quoted(name)}
  homeframe_url: {server}
  screen_id: {spec.id}
  # The backlight, from 0.0 to 1.0: in use, left alone by day, in use at night.
  day_brightness: "{_percent(0.85)}"
  idle_brightness: "{_percent(0.35)}"
  night_brightness: "{_percent(0.15)}"
  # Without a touch for this long it dims by day and goes dark at night.
  idle_timeout: 30s
  # The screen's theme.
  bg: "0x{palette.bg:06X}"
  surface: "0x{palette.surface:06X}"
  text: "0x{palette.text:06X}"
  dim: "0x{palette.dim:06X}"
  accent: "0x{palette.accent:06X}"
  accent_ink: "0x{palette.accent_ink:06X}"
  alert: "0x{palette.alert:06X}"
  alert_ink: "0x{palette.alert_ink:06X}"
  warn: "0x{palette.warn:06X}"
  radius: "{palette.radius}"

esphome:
  name: ${{name}}
  friendly_name: ${{friendly_name}}
{_build_flags(spec)}  on_boot:
    priority: -100
    then:
      - light.turn_on:
          id: display_backlight
          brightness: ${{day_brightness}}
      - wait_until:
          condition: wifi.connected
          timeout: 30s
      - script.execute: fetch_state

{board.esp32}
logger:

ota:
  - platform: esphome
    password: !secret homeframe_ota_password

wifi:
  ssid: !secret wifi_ssid
  password: !secret wifi_password
"""
    parts = [header]
    if with_ha:
        parts.append(_section(
            {"api": {"encryption": {"key": Raw(f"!secret {api_secret_name(spec.id)}")}}},
            "The controls reach Home Assistant through ESPHome's own API. The buttons\n"
            "work once the device may perform Home Assistant actions (step 3 above).",
        ))
    clock = {
        "platform": Raw("homeassistant" if with_ha else "sntp"),
        "id": Raw("clock_time"),
        **({"timezone": Raw(spec.timezone)}
           if spec.timezone and re.fullmatch(r"[A-Za-z0-9_+\-/]{1,64}", spec.timezone) else {}),
        "on_time_sync": {"then": [{"script.execute": Raw("show_clock")}]},
        "on_time": [{"seconds": 0, "then": [{"script.execute": Raw("show_clock")}]}],
    }
    parts.append(_section({"time": [clock]}))
    http: dict = {"timeout": Raw("10s")}
    if server.startswith("https://"):
        http["verify_ssl"] = False
    parts.append(_section({"http_request": http}))
    parts.append(_section({"interval": [{
        "interval": Raw(f"{POLL_SECONDS}s"),
        "then": [{"script.execute": Raw("fetch_state")}],
    }]}, "The date, the weather, the alert of the moment and whether it is night."))
    parts.append(_section({"globals": _globals(spec)}))
    parts.append(board.buses)
    parts.append(board.backlight)
    parts.append(board.display)
    parts.append(touchscreen_for(board.touchscreen, spec.rotation)
                 + "    on_release:\n      - script.execute: screen_wake\n")
    texts, numbers = _home_assistant(spec) if with_ha else ([], [])
    numbers.append({"platform": Raw("wifi_signal"), "id": Raw("wifi_rssi"),
                    "update_interval": Raw("60s")})
    if texts:
        parts.append(_section({"text_sensor": texts}))
    parts.append(_section({"sensor": numbers}))
    parts.append(_section({"script": _scripts(spec, secret)}))
    parts.append(_section(_fonts(spec, lay)))
    parts.append(_section(_lvgl(spec, lay)))
    return "\n".join(parts)


def secrets_lines(screen_id: str, key: str, api_key: str | None) -> str:
    lines = f'{secret_name(screen_id)}: "{key}"\n'
    if api_key:
        lines += f'{api_secret_name(screen_id)}: "{api_key}"\n'
    return lines


def needs(controls: Controls) -> float:
    """How many rows the controls take (a test holds the layout to it)."""
    lights, scenes, media = tiles_of(controls)
    tiles = len(lights) + len(scenes) + (1 if media else 0)
    return (1 if controls.lights else 0) + math.ceil(tiles / 3) + (1 if controls.climate else 0)
