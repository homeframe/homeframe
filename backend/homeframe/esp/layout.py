"""Where everything goes on a room screen, in pixels, and how a name fits its
button: one fixed layout, sized for the board.

Every size is computed here, so the layout is the same on every board and a
test can add the heights up.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from homeframe.esp.spec import MAX_TILES, Controls, tiles_of
from homeframe.esp.text import ARABIC, CJK, RTL, has, within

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
        info_w, info_h = width - 2 * pad, height - 2 * pad
        # "12:58 AM" is about 4.9 times its font's size: wider than the panel it
        # wrapped, and the mark was gone (drawn on a 480x480 page, #398).
        clock = min(round(112 * k), int(info_w / 4.9))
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


def noto_drop(size: int) -> int:
    """How many pixels lower ESPHome draws a Noto Sans Arabic glyph than an
    Inter one at `size`: the two ascenders as FreeType rounds them (up)."""
    def ascent(units: int, em: int) -> int:
        return -(-units * size // em)
    return ascent(*NOTO_ARABIC_ASCENT) - ascent(*INTER_ASCENT)


def arabic_label(text: str) -> bool:
    """Drawn wholly in Noto Sans Arabic: Arabic letters and no letters of
    another script (digits and punctuation come from it too in an Arabic
    house, `ARABIC_NEUTRALS`)."""
    return has(text, ARABIC) and not any(
        ch.isalpha() and not within(ch, ARABIC) for ch in text)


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


def needs(controls: Controls) -> float:
    """How many rows the controls take (a test holds the layout to it)."""
    lights, scenes, media = tiles_of(controls)
    tiles = len(lights) + len(scenes) + (1 if media else 0)
    return (1 if controls.lights else 0) + math.ceil(tiles / 3) + (1 if controls.climate else 0)
