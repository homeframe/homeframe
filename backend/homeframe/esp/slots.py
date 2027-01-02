"""What a running room screen is sent, so it changes without a new install (#398).

The firmware (config.py) carries one fixed page with a fixed set of places: the
clock, the date, the weather, the line of the moment, the alert, a Lights
button and a brightness slider, six buttons, and the thermostat's row. What
goes in each place is data, this module's `document`:

  room, words and clock   the room's name, the 12-hour marks, which way it reads
  colors, radius          the theme
  light, idle             the backlight's three levels, and when it rests
  lights, tiles, climate  which of the room's entities each place shows, its
                          name as the button draws it, and the thermostat's range

The config carries the document of the day it was written, for a screen that
starts before it has ever reached the server; the screen keeps the last one it
was sent in its flash, so it starts with that when the server is away. The
once-a-minute request says which one it has (`rev`), and the answer brings
another only when it differs.

It is data and nothing else: no lambda, no YAML, no Home Assistant action. The
screen knows four kinds of thing (a light, a scene, a speaker, a thermostat)
and what a press on each does; anything else in the document it ignores.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import replace
from typing import Any

from homeframe.esp.boards import BOARDS
from homeframe.esp.layout import (
    Layout,
    _text_width,
    _tile_lines,
    _wraps,
    arabic_label,
    fitted,
    latin_label,
    layout_for,
)
from homeframe.esp.spec import (
    Controls,
    Spec,
    label,
    labelled,
    numbered,
    tiles_of,
)
from homeframe.esp.text import CJK, HEBREW, RTL, cjk_glyphs, cjk_missing, has

#: The document's shape. A screen ignores a document of another shape.
SLOTS_VERSION = 1
#: What the firmware itself can do. Raise it when config.py gains something a
#: running screen cannot be sent: the admin then says a newer config is ready.
CONFIG_VERSION = 1
#: The screen keeps it in flash in `SAVE_PIECES` pieces of `SAVE_PIECE` bytes
#: (config.py), with a line of its own before it; longer than this is not sent.
SAVE_PIECE, SAVE_PIECES = 240, 16
MAX_BYTES = SAVE_PIECE * SAVE_PIECES - 160


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def size_of(document: dict[str, Any]) -> int:
    return len(_dumps(document).encode())


def text_of(document: dict[str, Any]) -> str:
    """The document as the config carries it, in a raw C++ string in a lambda in
    a YAML file: what ESPHome or YAML would read something into, or a person
    could not see, is written as JSON's own escape. None of these is part of
    JSON's own punctuation."""
    return "".join(
        f"\\u{ord(ch):04x}" if ch in "$%#()/'" or unicodedata.category(ch) == "Cf" else ch
        for ch in _dumps(document))


def drawn(spec: Spec) -> Spec:
    """`spec` with its names as the screen can draw them."""
    controls = labelled(spec.controls, spec.words) if spec.home_assistant else Controls()
    return replace(spec, controls=controls, room=label(spec.room, "", spec.words, 32))


def _latin(text: str, spec: Spec) -> bool:
    """Drawn in the font whose digits are Inter's: everywhere but in an Arabic
    house, whose own font takes its digits from Noto Sans Arabic."""
    return not spec.words.arabic or latin_label(text) or has(text, CJK + HEBREW)


def _said(text: str, spec: Spec) -> dict[str, Any]:
    """A name and how it is drawn. `latin`: in the font whose digits are
    Inter's. `up`: lifted onto the line (wholly Arabic: layout.py `noto_drop`).
    `auto`: it finds its own direction. Each is left out when it is not so."""
    out: dict[str, Any] = {"text": text}
    if spec.words.arabic and _latin(text, spec):
        out["latin"] = True
    if arabic_label(text):
        out["up"] = True
    if has(text, RTL):
        out["auto"] = True
    return out


def button_words(text: str, lay: Layout) -> tuple[str, int]:
    """A name as a button shows it, and how many lines high its label is (0:
    as high as it needs). A name that may wrap gets the height of two lines:
    LVGL's DOT mode only cuts a label whose height is set, and a third line
    ran off the button (#286)."""
    inner = lay.tile_w - 2 * lay.gap
    # Only at spaces, and a name that does not fit ends with "…".
    text = fitted(text, inner, lay.body_font, _tile_lines(lay))
    if _wraps(text, inner, lay.body_font):
        return text, _tile_lines(lay)
    # One word on one line: a near miss is cut with "…" rather than broken
    # inside the word ("Ceilin" over "g" on a CYD's tile, #270). Chinese and
    # Japanese break between any two characters, as they should.
    near = _text_width(text, lay.body_font) > inner
    if (near and " " not in text and not has(text, CJK)) or arabic_label(text):
        return text, 1
    return text, 0


def _button(text: str, spec: Spec, lay: Layout) -> dict[str, Any]:
    shown, lines = button_words(text, lay)
    return {**_said(shown, spec), **({"lines": lines} if lines else {})}


def _clock(spec: Spec) -> dict[str, Any]:
    words = spec.words
    if not spec.hour12:
        return {"h12": False}
    # "下午2:05": the mark first, with no space.
    return {"h12": True, "am": words.am, "pm": words.pm, "gap": "" if words.cjk else " ",
            "first": words.cjk}


def document(spec: Spec) -> dict[str, Any]:
    """What goes in the screen's places now. Its names are already as the screen
    can draw them (`drawn`)."""
    board = BOARDS[spec.model]
    controls = spec.controls if spec.home_assistant else Controls()
    lay = layout_for(board.width, board.height, controls=bool(controls), sports=spec.moment)
    colors = spec.palette
    out: dict[str, Any] = {
        "v": SLOTS_VERSION,
        "room": spec.room,
        "clock": _clock(spec),
        "moment": spec.moment,
        "colors": [colors.bg, colors.surface, colors.text, colors.dim, colors.accent,
                   colors.accent_ink, colors.alert, colors.alert_ink, colors.warn],
        "radius": colors.radius,
        "light": list(spec.brightness),
        "idle": spec.idle_seconds,
        "rtl": spec.words.rtl,
        "arabic": spec.words.arabic,
        "indic": spec.words.indic,
    }
    if controls.lights:
        out["lights"] = {**_button(spec.words.lights, spec, lay),
                         "ids": [light.entity for light in controls.lights]}
    lights, scenes, media = tiles_of(controls)
    tiles = [{"kind": "light", "id": x.entity, **_button(x.label, spec, lay)} for x in lights]
    tiles += [{"kind": "scene", "id": x.entity, **_button(x.label, spec, lay)} for x in scenes]
    if media:
        tiles.append({"kind": "media", "id": media.entity})
    if tiles:
        out["tiles"] = tiles
    if controls.climate:
        climate = controls.climate
        out["climate"] = {
            **_said(climate.label, spec), "id": climate.entity, "step": climate.step,
            "low": climate.low, "high": climate.high,
            "digits": 0 if climate.step >= 1 else 1,
        }
    out["rev"] = hashlib.sha256(_dumps(out).encode()).hexdigest()[:8]
    return out


# --- what a firmware was built with ------------------------------------------------


def names_of(spec: Spec) -> list[str]:
    """The room's own names on the screen."""
    controls = spec.controls if spec.home_assistant else Controls()
    return [spec.room, *(x.label for x in controls.lights + controls.scenes),
            *([controls.climate.label] if controls.climate else [])]


def cjk_of(spec: Spec) -> str:
    """Every Chinese, Japanese and Korean character the config brings."""
    return "".join(sorted(set("".join(
        cjk_glyphs(names_of(spec), spec.words.locale, spec.words.glyphs).values()))))


def cjk_mark(cjk: str) -> str:
    """Those characters as the screen says it has them, in a few letters."""
    return hashlib.sha256(cjk.encode()).hexdigest()[:8] if cjk else "-"


def zone_of(spec: Spec) -> str | None:
    """The house's time zone, when it is a name a config can carry."""
    zone = spec.timezone or ""
    return zone if re.fullmatch(r"[A-Za-z0-9_+\-/]{1,64}", zone) else None


def config_tag(spec: Spec) -> str:
    """What the firmware says about itself in every request (`X-Homeframe-Config`):
    the parts of the config no document can change."""
    return ";".join([
        str(CONFIG_VERSION), f"r={spec.rotation}", f"ha={int(spec.home_assistant)}",
        f"cjk={cjk_mark(cjk_of(spec))}", f"tz={zone_of(spec) or '-'}",
    ])


def read_tag(tag: str | None) -> dict[str, str] | None:
    """A screen's tag as {v, r, ha, cjk, tz}, or None when it has none (a config
    from before the screens changed while running) or says something else."""
    parts = (tag or "").split(";")
    if not parts[0].isdigit():
        return None
    return {"v": parts[0], **dict(p.split("=", 1) for p in parts[1:] if "=" in p)}


def as_it_can_draw(spec: Spec, held: str) -> Spec:
    """`spec` with the names a firmware built with the characters `held` cannot
    draw said plainly ("Light 2"), until the config is installed again."""
    words, controls = spec.words, spec.controls

    def said(text: str, fallback: str) -> str:
        return fallback if cjk_missing(text, held) else text

    return replace(spec, room=said(spec.room, ""), controls=Controls(
        lights=tuple(replace(x, label=said(x.label, numbered(words.light, i + 1, words)))
                     for i, x in enumerate(controls.lights)),
        scenes=tuple(replace(x, label=said(x.label, numbered(words.scene, i + 1, words)))
                     for i, x in enumerate(controls.scenes)),
        climate=replace(controls.climate, label=said(controls.climate.label, label(
            words.heat, "Heat", words))) if controls.climate else None,
        media=controls.media,
    ))


def reasons(spec: Spec, tag: str | None, letters: bool) -> list[str]:
    """Why the config has to be installed again on a screen whose firmware says
    `tag`, in the words the admin has for each; empty when it has nothing to gain.
    `spec` is the house as it is now."""
    said = read_tag(tag)
    if said is None:
        return ["old"]
    out = []
    if int(said["v"]) < CONFIG_VERSION:
        out.append("version")
    if said.get("r") != str(spec.rotation):
        out.append("mounted")
    if said.get("ha") != str(int(spec.home_assistant)):
        out.append("home_assistant")
    # One built with no zone took the building computer's: as good as any until said.
    if said.get("tz", "-") != "-" and zone_of(spec) not in (None, said["tz"]):
        out.append("time_zone")
    return [*out, "letters"] if letters else out


__all__ = ["CONFIG_VERSION", "MAX_BYTES", "SAVE_PIECE", "SAVE_PIECES", "SLOTS_VERSION",
           "as_it_can_draw", "button_words", "cjk_mark", "cjk_of", "config_tag", "document",
           "drawn", "read_tag", "reasons", "size_of", "text_of", "zone_of"]
