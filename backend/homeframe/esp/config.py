"""The ESPHome config of a room remote: one fixed page, sized for the board,
whose places are filled while it runs.

What the screen shows (ESPHome's LVGL component, LVGL 9):

  the time (the device's own clock), the date, the weather line, the
  household's game of the moment (a board with a Sports tile, #316) and the alert
  of the moment (from this server, once a minute: GET /api/esp/device/<id>/state,
  with the screen's key in an `X-Homeframe-Key` header);
  the room's controls: a Lights button and a brightness slider, up to six
  tiles (lights, scenes, play/pause) and the thermostat's setpoint. Their
  states come through ESPHome's native Home Assistant API. A house without
  Home Assistant gets the time, date, weather and alert only.

Nothing about the room is compiled in (#398). Which entities the places show,
their names, the clock's format, the language's direction, the theme, the
backlight and the rest time are a JSON document (slots.py), held in the global
`slots`. The config brings the document of the day it was written; the state
answer brings another when the house has changed; the last one is kept in flash
(`slot_store`), so a screen that starts with the server away shows its room.
What stays compiled is what the hardware and the build decide: the board, how
it is mounted, the key and the server's address, the time zone, whether there
is a Home Assistant, and which Chinese, Japanese and Korean characters the
fonts hold (`slots.config_tag` tells the server).

Every press goes to this server (POST /api/esp/device/<id>/press), which checks
it against what the screen may control. Only when the server does not answer
does the screen call Home Assistant itself, and then only the few actions
written out in `_call_home`, on an entity of the kind each is for.

Which entities Home Assistant sends states for is said once, when the device
starts: a screen sent a light it does not follow yet shows and switches it at
once, and restarts itself while nobody is using it to follow its state.

Every size is computed in pixels (layout.py), so the layout is the same on
every board and a test can add the heights up. Nothing here imports the server:
the config is a function of a `Spec` (spec.py), which api/esp_screens.py fills
from the house and scripts/esphome-check.sh fills with made-up rooms.

The backlight follows the house: at night (the room's night setting, as the
e-ink displays read it) it dims, and after the rest time without a touch it
goes dark until the next touch; by day it only dims. A critical alert lights it.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import replace
from urllib.parse import urlsplit

from homeframe.esp import slots
from homeframe.esp.boards import BOARDS, ESPHOME_VERSION, Board
from homeframe.esp.layout import (
    MIN_NAME_W,
    Layout,
    fitted,
    layout_for,
    needs,
    noto_drop,
)
from homeframe.esp.spec import (
    MAX_LABEL,
    MAX_TILES,
    MAX_WATCHED_LIGHTS,
    Climate,
    Controls,
    Light,
    Media,
    Palette,
    Scene,
    Spec,
    label,
    labelled,
    numbered,
    tiles_of,
)
from homeframe.esp.text import (
    ARABIC_DIGITS,
    ARABIC_LETTERS,
    ARABIC_NEUTRALS,
    CLOCK_ARABIC,
    CLOCK_LATIN,
    CYRILLIC_LETTERS,
    GREEK_LETTERS,
    HEBREW_LETTERS,
    LRM,
    cjk_glyphs,
    house_cjk_family,
    screen_text,
)

KEY_HEADER = "x-homeframe-key"
#: What the firmware is, and which document it has (slots.py), in every request.
CONFIG_HEADER, SLOTS_HEADER = "x-homeframe-config", "x-homeframe-slots"
#: How often the screen asks for its state, in seconds.
POLL_SECONDS = 60
#: The entity a follower has until the document names one: Home Assistant has none of it.
NO_ENTITY = "sensor.homeframe_not_used"
#: The preference the document is kept under, its first piece's number.
STORE_KEY = 0x48460398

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


# --- the page ------------------------------------------------------------------------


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


def _tap(slot: int, value: object = Raw("0.0")) -> dict:
    return {"script.execute": {"id": Raw("tap"), "slot": slot, "value": value}}


def _button(widget_id: str, label_id: str | None, lay: Layout, *, width: int, on_click: list,
            text: str = "", font: str = "font_body", **extra: object) -> dict:
    return {
        "button": {
            "id": Raw(widget_id), "styles": Raw("tile"), "width": width, "height": lay.row_h,
            "checked": {"styles": Raw("tile_on")},
            "widgets": [{
                "label": {
                    **({"id": Raw(label_id)} if label_id else {}),
                    "align": Raw("CENTER"), "text": text, "text_font": Raw(font),
                    "width": width - 2 * lay.gap, "long_mode": Raw("DOT"),
                    "text_align": Raw("CENTER"),
                },
            }],
            **extra,
            "on_click": on_click,
        },
    }


def _info(lay: Layout) -> dict:
    """The clock and the lines under it. Their sizes, fonts and sides are
    `_show_slots`'s: they depend on the room and the language."""
    def line(widget_id: str, style: str, **extra: object) -> dict:
        return {"label": {
            "id": Raw(widget_id), "text": "", "width": lay.info_w,
            "height": lay.lines * lay.line_h, "long_mode": Raw("DOT"),
            # Its own color: LVGL's theme gives the box around it dark text.
            "styles": Raw(style), **extra,
        }}

    return {"obj": _box(
        id=Raw("info_box"), width=lay.info_w, height=lay.info_h,
        layout=_flex("COLUMN", lay, "CENTER", "CENTER"),
        widgets=[
            {"label": {
                "id": Raw("clock_label"), "text": "--:--", "text_font": Raw("font_clock_big"),
                "width": lay.info_w, "height": lay.clock_h, "styles": Raw("ink"),
            }},
            line("date_label", "ink"),
            line("weather_label", "quiet"),
            # The game of the moment (#316), else the air's line (#371) or a
            # package: one line, hidden while none has anything to say.
            line("sports_label", "ink", hidden=True),
            {"obj": {
                "id": Raw("alert_box"), "hidden": True, "width": lay.info_w,
                "height": lay.alert_h, "styles": Raw("band"), "bg_opa": Raw("COVER"),
                "border_width": 0, "pad_all": 0, "scrollable": False,
                "widgets": [{"label": {
                    "id": Raw("alert_label"), "align": Raw("CENTER"), "text": "",
                    "width": lay.info_w - 2 * lay.gap, "long_mode": Raw("SCROLL_CIRCULAR"),
                    "styles": Raw("band_ink"), "text_align": Raw("CENTER"),
                }}],
            }},
        ],
    )}


def _name_w(lay: Layout) -> tuple[int, int, int]:
    """The thermostat's row: a button's width, the setpoint's, and the name's
    (0 where there is no room for it and the setpoint takes its place)."""
    small = max(lay.row_h, lay.tile_w // 2)
    # The setpoint ("21.5°") is five glyphs at the big font, about 2.7 em:
    # three ems keep it on one line, whatever the board's size (#318).
    set_w = max(small, round(3 * lay.big_font))
    name_w = lay.pane_w - 2 * small - set_w - 3 * lay.gap
    # On a narrow pane the thermostat's name would be a dot or two: it
    # goes, and the setpoint takes its room.
    if name_w < MIN_NAME_W:
        return small, lay.pane_w - 2 * small - 2 * lay.gap, 0
    return small, set_w, name_w


def _pane(lay: Layout) -> dict:
    """The controls' places, all of them: `_show_slots` hides the empty ones."""
    button_w = lay.tile_w
    slider_w = lay.pane_w - button_w - lay.gap
    small, set_w, name_w = _name_w(lay)

    def step(widget_id: str, sign: str) -> dict:
        return _button(widget_id, None, lay, width=small, text=sign, font="font_big",
                       on_click=[{"script.execute": {
                           "id": Raw("climate_step"), "way": 1 if sign == "+" else -1}}])

    return {"obj": _box(
        id=Raw("pane"), hidden=True, width=lay.pane_w, height=lay.pane_h,
        layout=_flex("COLUMN", lay, "CENTER"),
        widgets=[
            {"obj": _box(
                id=Raw("lights_row"), width=lay.pane_w, height=lay.row_h,
                layout=_flex("ROW", lay),
                widgets=[
                    _button("lights_button", "lights_label", lay, width=button_w,
                            on_click=[_tap(0)]),
                    # The slider sits in a box of its own, so its knob has room at both ends.
                    {"obj": _box(
                        id=Raw("slider_box"), width=slider_w, height=lay.row_h,
                        widgets=[{"slider": {
                            "id": Raw("lights_slider"), "align": Raw("CENTER"),
                            "width": slider_w - 2 * lay.pad, "height": max(8, lay.row_h // 4),
                            "min_value": 1, "max_value": 100, "value": 50,
                            "ext_click_area": lay.gap, "styles": Raw("track"),
                            "indicator": {"styles": Raw("fill")},
                            "knob": {"styles": Raw("knob")},
                            "on_release": [_tap(MAX_TILES + 1, Lambda("return x;"))],
                        }}],
                    )},
                ],
            )},
            {"obj": _box(
                id=Raw("tiles_box"), width=lay.pane_w, height=2 * lay.row_h + lay.gap,
                layout=_flex("ROW_WRAP", lay),
                widgets=[_button(f"tile_{i}", f"tile_label_{i}", lay, width=lay.tile_w,
                                 # LVGL's own icon font, which play/pause needs.
                                 font=f"montserrat_{lay.icon_font}", on_click=[_tap(i + 1)])
                         for i in range(MAX_TILES)],
            )},
            {"obj": _box(
                id=Raw("climate_row"), width=lay.pane_w, height=lay.row_h,
                layout=_flex("ROW", lay),
                widgets=[
                    *([{"label": {
                        "id": Raw("climate_name"), "text": "", "width": name_w,
                        "long_mode": Raw("DOT"), "styles": Raw("quiet"),
                    }}] if name_w else []),
                    step("climate_down", "-"),
                    {"label": {
                        "id": Raw("climate_label"), "text": "--", "text_font": Raw("font_big"),
                        "width": set_w, "height": round(lay.big_font * 1.25),
                        "long_mode": Raw("CLIP"), "text_align": Raw("CENTER"),
                        "styles": Raw("ink"),
                    }},
                    step("climate_up", "+"),
                ],
            )},
        ],
    )}


#: The page's styles, whose colors `_show_slots` sets from the theme.
_STYLES = ("paper", "tile", "tile_on", "ink", "quiet", "track", "fill", "knob", "band", "band_ink")


def _lvgl(spec: Spec, clock: Layout, room: Layout | None) -> dict:
    widgets = [_info(clock)]
    if room:
        widgets.append(_pane(room))
    used = [s for s in _STYLES if room or s not in ("tile", "tile_on", "track", "fill", "knob")]
    solid = {"bg_opa": Raw("COVER"), "border_width": 0, "shadow_width": 0, "pad_all": 0}
    lay = room or clock
    return {"lvgl": {
        "displays": [Raw("panel")],
        "touchscreens": [Raw("touch")],
        "buffer_size": Raw("25%"),
        **({"rotation": spec.rotation} if spec.rotation else {}),
        "style_definitions": [
            {"id": Raw(name), **(solid if name == "tile" else {}),
             ("text_color" if name in ("ink", "quiet", "band_ink") else "bg_color"):
             _color(0)} for name in used],
        "on_idle": [{
            "timeout": Lambda("return id(idle_ms);"),
            "then": [{"script.execute": Raw("screen_rest")}],
        }],
        "pages": [{
            "id": Raw("room_page"), "styles": Raw("paper"), "bg_opa": Raw("COVER"),
            "text_font": Raw("font_body"), "pad_all": lay.pad, "scrollable": False,
            "layout": _flex("ROW" if lay.landscape else "COLUMN", lay, "SPACE_BETWEEN"),
            "widgets": widgets,
        }],
    }}


# --- the fonts -----------------------------------------------------------------------


def _gfont(family: str, weight: int) -> dict:
    return {"type": Raw("gfonts"), "family": Raw(family), "weight": weight}


def _fonts(spec: Spec, clock: Layout, room: Layout | None) -> dict:
    """The same alphabets on every screen, whatever its language and names, so
    they can change while it runs: two body fonts and two of each number font.
    One takes its digits from Inter; the `_ar` one from Noto Sans Arabic, for an
    Arabic house's lines, which sit on one line when they are one font's glyphs
    (layout.py `noto_drop`). Chinese, Japanese and Korean are the exception:
    only the characters this house uses."""
    def font(name: str, family: str, weight: int, size: int, glyphs: str,
             extras: dict[str, str], **more: object) -> dict:
        return {"id": Raw(name), "file": _gfont(family, weight), "size": size, "bpp": 4, **more,
                "glyphs": glyphs,
                **({"extras": [{"file": _gfont(who, weight), "glyphs": what}
                               for who, what in extras.items()]} if extras else {})}

    words = spec.words
    marks = "".join(sorted(set(words.am + words.pm))) if words.cjk else ""
    fonts = []
    for name, size in (("font_clock_big", clock.clock_font),
                       *([("font_clock", room.clock_font)] if room else [])):
        fonts.append(font(name, "Inter", 600, size, CLOCK_LATIN, {
            # The marks of an Arabic clock in Western digits, and the
            # left-to-right mark that keeps the time before them.
            "Noto Sans Arabic": CLOCK_ARABIC + LRM,
            # 下午2:05, 午後2:05: the marks come from the house's Noto Sans.
            **({house_cjk_family(words.locale): marks} if marks else {})}))
        # Arabic-Indic digits, the colon and the marks, all from Noto Sans
        # Arabic so they sit on one line.
        fonts.append(font(name + "_ar", "Inter", 600, size, "-APM",
                          {"Noto Sans Arabic": ARABIC_DIGITS[:10] + ": " + CLOCK_ARABIC}))
    size = clock.body_font
    fonts.append(font("font_body", "Inter", 500, size, GREEK_LETTERS + CYRILLIC_LETTERS, {
        "Noto Sans Arabic": "".join(sorted(set(ARABIC_LETTERS) - ARABIC_NEUTRALS)),
        "Noto Sans Hebrew": HEBREW_LETTERS,
        **cjk_glyphs(slots.names_of(spec), words.locale, words.glyphs),
    }, glyphsets=[Raw("GF_Latin_Core")], ignore_missing_glyphs=True))
    fonts.append(font("font_body_ar", "Inter", 500, size, "", {
        "Noto Sans Arabic": "".join(sorted(set(ARABIC_LETTERS) | ARABIC_NEUTRALS)),
    }, glyphsets=[Raw("GF_Latin_Core")], ignore_missing_glyphs=True))
    del fonts[-1]["glyphs"]
    if room:
        fonts.append(font("font_big", "Inter", 600, room.big_font, "0123456789.-+° ", {}))
        # The setpoint in Arabic-Indic digits, with the Arabic decimal sign
        # and its degree sign, from Noto Sans Arabic.
        fonts.append(font("font_big_ar", "Inter", 600, room.big_font, "-+ ",
                          {"Noto Sans Arabic": ARABIC_DIGITS[:11] + "°"}))
    return {"font": fonts}


# --- filling the places ------------------------------------------------------------------
#
# The lambdas below are the whole of what the document can do. They read it with
# a default for everything, so one from a newer server, with parts they do not
# know or without some they do, still draws.


def _c_string(text: str) -> str:
    """`text` as a C++ string literal."""
    return json.dumps(text, ensure_ascii=False)


_DIGITS = ("static const char *const DIGITS[] = {"
           + ", ".join(_c_string(d) for d in ARABIC_DIGITS[:10]) + "};")


def _load_slots(spec: Spec) -> Lambda:
    """At start, before the API: the document kept in flash, when this same
    config kept it, else the one written here; then which entities to ask Home
    Assistant for."""
    follow = []
    if spec.home_assistant:
        for i in range(MAX_WATCHED_LIGHTS):
            follow.append(f"if (!id(followed)[{i}].empty()) {{ "
                          f"id(ha_light_{i}).set_entity_id(id(followed)[{i}].c_str()); "
                          f"id(ha_brightness_{i}).set_entity_id(id(followed)[{i}].c_str()); }}")
        media, climate = MAX_WATCHED_LIGHTS, MAX_WATCHED_LIGHTS + 1
        follow.append(f"if (!id(followed)[{media}].empty()) "
                      f"id(ha_media).set_entity_id(id(followed)[{media}].c_str());")
        follow.append(f"if (!id(followed)[{climate}].empty()) "
                      f"id(ha_climate_target).set_entity_id(id(followed)[{climate}].c_str());")
    written = slots.document(spec)
    return Lambda("\n".join([
        f'static const char WRITTEN[] = R"HF({slots.text_of(written)})HF";',
        f'static const char KEPT_BY[] = "{slots.config_tag(spec)};{written["rev"]}\\n";',
        "std::string kept;",
        f"for (int i = 0; i < {slots.SAVE_PIECES}; i++) {{",
        f"  id(slot_store)[i] = global_preferences->make_preference<std::array<char, "
        f"{slots.SAVE_PIECE}>>({STORE_KEY}u + i);",
        "}",
        f"for (int i = 0; i < {slots.SAVE_PIECES}; i++) {{",
        f"  std::array<char, {slots.SAVE_PIECE}> piece{{}};",
        "  if (!id(slot_store)[i].load(&piece)) break;",
        "  size_t used = strnlen(piece.data(), piece.size());",
        "  kept.append(piece.data(), used);",
        "  if (used < piece.size()) break;",
        "}",
        "if (kept.rfind(KEPT_BY, 0) == 0) deserializeJson(id(slots), "
        "kept.c_str() + sizeof(KEPT_BY) - 1);",
        f'if ((id(slots)["v"] | 0) != {slots.SLOTS_VERSION}) deserializeJson(id(slots), WRITTEN);',
        "id(kept_by) = KEPT_BY;",
        *([_wanted(), "id(followed) = wanted;", *follow] if spec.home_assistant else []),
    ]))


def _wanted() -> str:
    """The entities the document needs the states of: the first lights, the
    speaker, the thermostat."""
    return "\n".join([
        f"std::array<std::string, {MAX_WATCHED_LIGHTS + 2}> wanted{{}};",
        "{",
        "  int i = 0;",
        '  for (JsonVariantConst one : id(slots)["lights"]["ids"].as<JsonArrayConst>())',
        f'    if (i < {MAX_WATCHED_LIGHTS}) wanted[i++] = one | "";',
        '  for (JsonVariantConst tile : id(slots)["tiles"].as<JsonArrayConst>())',
        '    if (strcmp(tile["kind"] | "", "media") == 0) '
        f'wanted[{MAX_WATCHED_LIGHTS}] = tile["id"] | "";',
        f'  wanted[{MAX_WATCHED_LIGHTS + 1}] = id(slots)["climate"]["id"] | "";',
        "}",
    ])


def _keep_slots(spec: Spec) -> Lambda:
    """A new document: into flash, and whether it names an entity the screen
    does not follow yet. Restarting is only worth it when the document is there
    to start with, so a screen whose flash will not take it never restarts."""
    lines = [
        "std::string text = id(kept_by), json;",
        "serializeJson(id(slots), json);",
        "text += json;",
        "bool kept = text.size() < "
        f"{slots.SAVE_PIECE * slots.SAVE_PIECES};",
        f"for (int i = 0; kept && i < {slots.SAVE_PIECES}; i++) {{",
        f"  std::array<char, {slots.SAVE_PIECE}> piece{{}};",
        "  size_t from = i * piece.size();",
        "  if (from > text.size()) break;",
        "  memcpy(piece.data(), text.data() + from, std::min(piece.size(), text.size() - from));",
        "  kept = id(slot_store)[i].save(&piece);",
        "}",
        "kept = global_preferences->sync() && kept;",
    ]
    if spec.home_assistant:
        lines += [
            _wanted(),
            "bool all = true;",
            "for (auto &one : wanted)",
            "  all = all && (one.empty() || std::find(id(followed).begin(), id(followed).end(), "
            "one) != id(followed).end());",
            "id(restart_wanted) = kept && !all;",
            "id(climate_target) = NAN;",
            f"if (wanted[{MAX_WATCHED_LIGHTS + 1}] == id(followed)[{MAX_WATCHED_LIGHTS + 1}])",
            "  id(climate_target) = id(ha_climate_target).state;",
        ]
    return Lambda("\n".join(lines))


def _shape(lay: Layout) -> str:
    return "{" + ", ".join(str(n) for n in (
        lay.info_w, lay.info_h, lay.clock_h, lay.lines * lay.line_h, lay.pane_h, lay.row_h)) + "}"


def _show_slots(spec: Spec, clock: Layout, room: Layout | None) -> Lambda:
    """The document onto the page."""
    board = BOARDS[spec.model]
    lay = room or clock

    def lay_of(controls: bool, moment: bool) -> Layout:
        return layout_for(board.width, board.height, controls=controls and room is not None,
                          sports=moment)

    shapes = ", ".join("{" + ", ".join(_shape(lay_of(c, m)) for m in (False, True)) + "}"
                       for c in (False, True))
    drop = noto_drop
    small_clock, small_ar = ("font_clock", "font_clock_ar") if room else (
        "font_clock_big", "font_clock_big_ar")
    lines = [
        "auto doc = id(slots).as<JsonObjectConst>();",
        'auto color = [&](int i) { return lv_color_hex(doc["colors"][i] | 0u); };',
        'const bool rtl = doc["rtl"] | false, arabic = doc["arabic"] | false, '
        'indic = doc["indic"] | false;',
        'auto tiles = doc["tiles"].as<JsonArrayConst>();',
        ('const bool controls = doc["lights"]["ids"].size() > 0 || tiles.size() > 0 || '
         '!doc["climate"].isNull();' if room else "const bool controls = false;"),
        "// Width and height of the clock's column, height of the clock, of a line, of the",
        "// controls and of a row: [with controls][with the line of the moment].",
        f"static const int16_t SHAPES[2][2][6] = {{{shapes}}};",
        'const int16_t *s = SHAPES[controls][(doc["moment"] | false) ? 1 : 0];',
        "",
        "lv_style_set_bg_color(id(paper), color(0));",
        "lv_style_set_text_color(id(paper), color(2));",
        "lv_style_set_text_color(id(ink), color(2));",
        "lv_style_set_text_color(id(quiet), color(3));",
        "lv_style_set_bg_color(id(band), color(6));",
        "lv_style_set_text_color(id(band_ink), color(7));",
        'lv_style_set_radius(id(band), doc["radius"] | 12);',
    ]
    if room:
        lines += [
            "lv_style_set_bg_color(id(tile), color(1));",
            "lv_style_set_text_color(id(tile), color(2));",
            'lv_style_set_radius(id(tile), doc["radius"] | 12);',
            "lv_style_set_bg_color(id(tile_on), color(4));",
            "lv_style_set_text_color(id(tile_on), color(5));",
            "lv_style_set_bg_color(id(track), color(1));",
            "lv_style_set_bg_color(id(fill), color(4));",
            "lv_style_set_bg_color(id(knob), color(2));",
        ]
    lines += [
        "lv_obj_report_style_change(nullptr);",
        "// A right-to-left house: the layout mirrored, every line read right to left.",
        "lv_obj_set_style_base_dir(id(room_page)->obj, "
        "rtl ? LV_BASE_DIR_RTL : LV_BASE_DIR_LTR, 0);",
        "",
        "// LVGL draws a panel in strips, and skips a line whose font's height ends above the",
        "// strip. Noto Sans Arabic hangs below that height here, so its feet were cut where a",
        "// strip began: the same fonts, said to be that much taller.",
        "auto taller = [](lv_font_t *copy, const lv_font_t *font, int more) -> const lv_font_t * {",
        "  *copy = *font;",
        "  copy->line_height += more;",
        "  copy->base_line += more;",
        "  return copy;",
        "};",
        "static lv_font_t lines_ar, names_ar, clock_ar, big_clock_ar;",
        "",
        "lv_obj_set_size(id(info_box), s[0], s[1]);",
        "const lv_flex_align_t cross = controls ? LV_FLEX_ALIGN_START : LV_FLEX_ALIGN_CENTER;",
        "lv_obj_set_flex_align(id(info_box), cross, cross, cross);",
        "// The page's own direction puts a right-to-left house's lines on the right.",
        "const lv_text_align_t side = !controls ? LV_TEXT_ALIGN_CENTER",
        "                             : rtl ? LV_TEXT_ALIGN_RIGHT : LV_TEXT_ALIGN_LEFT;",
        "lv_obj_set_size(id(clock_label), s[0], s[2]);",
        "lv_obj_set_style_text_align(id(clock_label), side, 0);",
        "lv_obj_set_style_text_font(id(clock_label), (controls "
        f"? (indic ? taller(&clock_ar, id({small_ar})->get_lv_font(), {drop(lay.clock_font)})",
        f"         : id({small_clock})->get_lv_font())",
        "    : (indic ? taller(&big_clock_ar, id(font_clock_big_ar)->get_lv_font(), "
        f"{drop(clock.clock_font)})",
        "             : id(font_clock_big)->get_lv_font())), 0);",
        "lv_obj_set_style_pad_top(id(clock_label), "
        f"!indic ? 0 : controls ? {-drop(lay.clock_font)} : {-drop(clock.clock_font)}, 0);",
        "const lv_font_t *latin = id(font_body)->get_lv_font();",
        f"const int lift = {-drop(lay.body_font)};",
        "// An Arabic tail hangs below its line: its room, without moving the next line down.",
        "// None where a line may wrap to one more than its box holds, which would peek out.",
        f"const int tail = arabic && s[3] <= {lay.line_h} ? {round(lay.body_font / 3)} : 0;",
        "const lv_font_t *house = arabic "
        "? taller(&names_ar, id(font_body_ar)->get_lv_font(), -lift)",
        "                                : id(font_body)->get_lv_font();",
        "const lv_font_t *lines = arabic "
        "? taller(&lines_ar, id(font_body_ar)->get_lv_font(), tail - lift)",
        "                                : house;",
        "for (lv_obj_t *line : {id(date_label), id(weather_label), id(sports_label)}) {",
        "  lv_obj_set_size(line, s[0], s[3] + tail);",
        "  lv_obj_set_style_margin_bottom(line, -tail, 0);",
        "  lv_obj_set_style_text_align(line, side, 0);",
        "  lv_obj_set_style_text_font(line, lines, 0);",
        "  lv_obj_set_style_text_line_space(line, arabic ? lift - tail : 0, 0);",
        "  lv_obj_set_style_pad_top(line, arabic ? lift : 0, 0);",
        "  // LVGL 9.6 draws a line it wrapped itself in a right-to-left label about a space",
        "  // further right than it measured it, past the box's edge (#270).",
        f"  lv_obj_set_style_pad_right(line, rtl && controls ? {round(lay.body_font / 4)} : 0, 0);",
        "}",
        "// The room's name, until the first date: it may be written the other way round.",
        "lv_obj_set_style_base_dir(id(date_label), "
        "rtl ? LV_BASE_DIR_RTL : LV_BASE_DIR_AUTO, 0);",
        "lv_obj_set_width(id(alert_box), s[0]);",
        f"lv_obj_set_width(id(alert_label), s[0] - {2 * lay.gap});",
        "lv_obj_set_style_text_font(id(alert_label), house, 0);",
        "lv_obj_set_style_pad_top(id(alert_label), arabic ? lift : 0, 0);",
        f"lv_obj_set_height(id(alert_label), arabic ? {lay.line_h} : LV_SIZE_CONTENT);",
        'id(idle_ms) = (doc["idle"] | 30u) * 1000u;',
    ]
    if not room:
        return Lambda("\n".join(lines))
    named = _name_w(room)[2] > 0
    buttons = ", ".join(f"id(tile_{i})" for i in range(MAX_TILES))
    names = ", ".join(f"id(tile_label_{i})" for i in range(MAX_TILES))
    lines += [
        "",
        "// A name, as slots.py fitted it: its font, its direction, its height.",
        "auto name = [&](lv_obj_t *one, JsonVariantConst said) {",
        '  const int high = said["lines"] | 0;',
        '  const bool up = said["up"] | false;',
        '  lv_label_set_text(one, said["text"] | "");',
        '  lv_obj_set_style_text_font(one, (said["latin"] | false) ? latin : house, 0);',
        "  lv_obj_set_style_pad_top(one, up ? lift : 0, 0);",
        "  lv_obj_set_style_text_line_space(one, "
        'arabic && !(said["latin"] | false) ? lift : 0, 0);',
        '  lv_obj_set_style_base_dir(one, (said["auto"] | false) ? LV_BASE_DIR_AUTO',
        '                            : rtl && !(said["latin"] | false) ? LV_BASE_DIR_RTL',
        "                            : LV_BASE_DIR_LTR, 0);",
        f"  lv_obj_set_height(one, high > 0 ? high * {room.line_h} "
        f": up ? {room.line_h} : LV_SIZE_CONTENT);",
        "};",
        "lv_obj_set_hidden(id(pane), !controls);",
        "if (!controls) return;",
        f"lv_obj_set_size(id(pane), {room.pane_w}, s[4]);",
        "const int row = s[5];",
        "for (lv_obj_t *one : {id(lights_row), id(slider_box), id(climate_row)})",
        "  lv_obj_set_height(one, row);",
        "for (lv_obj_t *one : {id(lights_button), id(climate_down), id(climate_up)})",
        "  lv_obj_set_height(one, row);",
        'lv_obj_set_hidden(id(lights_row), doc["lights"]["ids"].size() == 0);',
        'name(id(lights_label), doc["lights"]);',
        "",
        f"lv_obj_t *const buttons[] = {{{buttons}}};",
        f"lv_obj_t *const names[] = {{{names}}};",
        "int used = 0;",
        f"for (int i = 0; i < {MAX_TILES}; i++) {{",
        "  JsonVariantConst one = tiles[i];",
        '  const char *kind = one["kind"] | "";',
        '  const bool media = strcmp(kind, "media") == 0;',
        "  // A kind this screen does not know is left out.",
        '  const bool known = media || strcmp(kind, "light") == 0 || strcmp(kind, "scene") == 0;',
        "  lv_obj_set_hidden(buttons[i], !known);",
        "  if (!known) continue;",
        "  used++;",
        "  lv_obj_set_height(buttons[i], row);",
        "  if (media) {",
        f"    lv_obj_set_style_text_font(names[i], &lv_font_montserrat_{room.icon_font}, 0);",
        "    lv_obj_set_style_pad_top(names[i], 0, 0);",
        "    lv_obj_set_height(names[i], LV_SIZE_CONTENT);",
        "  } else {",
        "    name(names[i], one);",
        "  }",
        "}",
        "lv_obj_set_hidden(id(tiles_box), used == 0);",
        f"lv_obj_set_height(id(tiles_box), used > 3 ? 2 * row + {room.gap} : row);",
        "",
        'lv_obj_set_hidden(id(climate_row), doc["climate"].isNull());',
        *(['name(id(climate_name), doc["climate"]);'] if named else []),
        "static lv_font_t big_ar;",
        "lv_obj_set_style_text_font(id(climate_label), indic "
        f"? taller(&big_ar, id(font_big_ar)->get_lv_font(), {drop(room.big_font)})",
        "    : id(font_big)->get_lv_font(), 0);",
        f"lv_obj_set_style_pad_top(id(climate_label), indic ? {-drop(room.big_font)} : 0, 0);",
    ]
    return Lambda("\n".join(lines))


#: The time as the house writes it. Arabic-Indic digits go back to front: LVGL's
#: bidi takes them for Arabic letters and reverses the run (esp/text.py
#: `lv_order`), so "٥٠:٢ م" is drawn "٢:٠٥ م".
_SHOW_CLOCK = Lambda("\n".join([
    "auto now = id(clock_time).now();",
    "if (!now.is_valid()) return;",
    _DIGITS,
    'JsonVariantConst how = id(slots)["clock"];',
    'const bool h12 = how["h12"] | false;',
    "char t[16];",
    'if (h12) snprintf(t, sizeof(t), "%d:%02d", (now.hour + 11) % 12 + 1, now.minute);',
    'else snprintf(t, sizeof(t), "%02d:%02d", now.hour, now.minute);',
    "std::string out = t;",
    'if (id(slots)["indic"] | false) {',
    "  out.clear();",
    "  for (int i = (int) strlen(t) - 1; i >= 0; i--) {",
    "    if (t[i] >= '0' && t[i] <= '9') out += DIGITS[t[i] - '0']; else out += t[i];",
    "  }",
    "}",
    "if (h12) {",
    '  const std::string mark = now.hour < 12 ? (how["am"] | "AM") : (how["pm"] | "PM");',
    '  const std::string gap = how["gap"] | " ";',
    '  out = (how["first"] | false) ? mark + gap + out : out + gap + mark;',
    "}",
    "// Western digits in a right-to-left line: a left-to-right mark keeps their order.",
    f'if ((id(slots)["rtl"] | false) && !(id(slots)["indic"] | false)) '
    f'out = "\\u{ord(LRM):04X}" + out;',
    "lv_label_set_text(id(clock_label), out.c_str());",
]))

#: The setpoint; in Arabic-Indic digits back to front, as the clock's are ("٢١٫٥°").
_SHOW_CLIMATE = Lambda("\n".join([
    "if (std::isnan(id(climate_target))) {",
    '  lv_label_set_text(id(climate_label), "--");',
    "  return;",
    "}",
    _DIGITS,
    "char t[16];",
    'snprintf(t, sizeof(t), "%.*f", (int) (id(slots)["climate"]["digits"] | 1), '
    "id(climate_target));",
    "std::string out = t;",
    'if (id(slots)["indic"] | false) {',
    "  out.clear();",
    "  for (int i = (int) strlen(t) - 1; i >= 0; i--) {",
    "    if (t[i] >= '0' && t[i] <= '9') out += DIGITS[t[i] - '0'];",
    f"    else if (t[i] == '.') out += {_c_string(ARABIC_DIGITS[10])};",
    "    else out += t[i];",
    "  }",
    "}",
    'out += "°";',
    "lv_label_set_text(id(climate_label), out.c_str());",
]))

_STATE_OF = "\n".join([
    "text_sensor::TextSensor *const lights[] = {"
    + ", ".join(f"id(ha_light_{i})" for i in range(MAX_WATCHED_LIGHTS)) + "};",
    "// What Home Assistant says a light is; empty for one the screen does not follow yet.",
    "auto state_of = [&](const char *which) -> std::string {",
    f"  for (int i = 0; i < {MAX_WATCHED_LIGHTS}; i++)",
    "    if (id(followed)[i] == which) return lights[i]->state;",
    '  return "";',
    "};",
])

_SHOW_STATES = Lambda("\n".join([
    _STATE_OF,
    "lv_obj_t *const buttons[] = {" + ", ".join(f"id(tile_{i})" for i in range(MAX_TILES)) + "};",
    "lv_obj_t *const names[] = {"
    + ", ".join(f"id(tile_label_{i})" for i in range(MAX_TILES)) + "};",
    "auto lit = [](lv_obj_t *one, bool yes) {",
    "  if (yes) lv_obj_add_state(one, LV_STATE_CHECKED);",
    "  else lv_obj_remove_state(one, LV_STATE_CHECKED);",
    "};",
    "bool any = false;",
    'for (JsonVariantConst one : id(slots)["lights"]["ids"].as<JsonArrayConst>())',
    '  any = any || state_of(one | "") == "on";',
    "lit(id(lights_button), any);",
    f"for (int i = 0; i < {MAX_TILES}; i++) {{",
    '  JsonVariantConst one = id(slots)["tiles"][i];',
    '  const char *kind = one["kind"] | "";',
    '  lit(buttons[i], strcmp(kind, "light") == 0 && state_of(one["id"] | "") == "on");',
    "  // LVGL's own icon font: play, or pause while it plays.",
    '  if (strcmp(kind, "media") == 0)',
    "    lv_label_set_text(names[i], "
    'id(ha_media).state == "playing" ? "\\uF04C" : "\\uF04B");',
    "}",
]))

_SHOW_BRIGHTNESS = Lambda("\n".join([
    "sensor::Sensor *const levels[] = {"
    + ", ".join(f"id(ha_brightness_{i})" for i in range(MAX_WATCHED_LIGHTS)) + "};",
    'const char *first = id(slots)["lights"]["ids"][0] | "";',
    f"for (int i = 0; i < {MAX_WATCHED_LIGHTS}; i++)",
    "  if (id(followed)[i] == first && !std::isnan(levels[i]->state))",
    "    lv_slider_set_value(id(lights_slider), "
    "(int) std::max(1.0f, levels[i]->state / 2.55f), LV_ANIM_OFF);",
]))


# --- a press ---------------------------------------------------------------------------

#: A press says what the finger saw: on a lit button "off", on a dark one "on".
#: Said that way it can be sent twice (to the server, then to Home Assistant
#: when no answer came) and still do one thing.
_TAP = Lambda("\n".join([
    _STATE_OF,
    "if (slot == 0) {",
    "  bool on = false, known = false;",
    '  for (JsonVariantConst one : id(slots)["lights"]["ids"].as<JsonArrayConst>()) {',
    '    const std::string state = state_of(one | "");',
    '    on = on || state == "on";',
    "    known = known || !state.empty();",
    "  }",
    '  id(send_press).execute("lights", !known ? "toggle" : on ? "off" : "on", 0);',
    "  return;",
    "}",
    f"if (slot == {MAX_TILES + 1}) {{",
    '  id(send_press).execute("lights", "dim", value);',
    "  return;",
    "}",
    f"if (slot == {MAX_TILES + 2}) {{",
    '  id(send_press).execute(id(slots)["climate"]["id"] | "", "set", value);',
    "  return;",
    "}",
    'JsonVariantConst one = id(slots)["tiles"][slot - 1];',
    'const std::string kind = one["kind"] | "", which = one["id"] | "";',
    'if (kind == "light") {',
    "  const std::string state = state_of(which.c_str());",
    '  id(send_press).execute(which, state == "on" ? "off" : state == "off" ? "on" : "toggle", 0);',
    '} else if (kind == "scene") {',
    '  id(send_press).execute(which, "run", 0);',
    '} else if (kind == "media") {',
    f"  const bool follows = id(followed)[{MAX_WATCHED_LIGHTS}] == which && "
    "!id(ha_media).state.empty();",
    '  id(send_press).execute(which, !follows ? "playpause" : '
    'id(ha_media).state == "playing" ? "pause" : "play", 0);',
    "}",
]))

#: A light's id, or every light of the room's as Home Assistant takes a list.
_TARGET = Lambda("\n".join([
    'if (what != "lights") return what;',
    "std::string all;",
    'for (JsonVariantConst one : id(slots)["lights"]["ids"].as<JsonArrayConst>()) {',
    '  const std::string which = one | "";',
    '  if (which.rfind("light.", 0) != 0) continue;',
    '  if (!all.empty()) all += ", ";',
    "  all += which;",
    "}",
    "return all;",
]))


def _call_home() -> list[dict]:
    """The server did not answer: the press goes to Home Assistant directly.
    These actions are all a screen can do there, whatever it was sent, and each
    only on an entity of its own kind."""
    def when(act: str, domain: str, action: str, **data: object) -> dict:
        of_kind = f'what.rfind("{domain}.", 0) == 0'
        if domain == "light":
            of_kind = f'(what == "lights" || {of_kind})'
        target = _TARGET if domain == "light" else Lambda("return what;")
        return {"if": {
            "condition": {"lambda": Lambda(f'return act == "{act}" && {of_kind};')},
            "then": [{"homeassistant.action": {
                "action": action, "data": {"entity_id": target, **data}}}],
        }}

    return [
        when("on", "light", "light.turn_on"),
        when("off", "light", "light.turn_off"),
        when("toggle", "light", "light.toggle"),
        when("dim", "light", "light.turn_on", brightness_pct=Lambda("return (int) value;")),
        when("run", "scene", "scene.turn_on"),
        when("play", "media_player", "media_player.media_play"),
        when("pause", "media_player", "media_player.media_pause"),
        when("playpause", "media_player", "media_player.media_play_pause"),
        when("set", "climate", "climate.set_temperature", temperature=Lambda("return value;")),
    ]


def _headers(secret: str) -> dict:
    return {
        "X-Homeframe-Key": Raw(f"!secret {secret}"),
        "X-Homeframe-Config": Raw("${config_tag}"),
    }


def _press_scripts(secret: str) -> list[dict]:
    words = {"what": Raw("string"), "act": Raw("string"), "value": Raw("float")}
    again = {"script.execute": {
        "id": Raw("call_home"), "what": Lambda("return what;"), "act": Lambda("return act;"),
        "value": Lambda("return value;")}}
    return [
        {"id": Raw("tap"), "mode": Raw("queued"),
         "parameters": {"slot": Raw("int"), "value": Raw("float")}, "then": [{"lambda": _TAP}]},
        # To the server, which checks it against what this screen may control
        # now; to Home Assistant when the server is away (or too old to ask).
        {"id": Raw("send_press"), "mode": Raw("queued"), "max_runs": 8, "parameters": words,
         "then": [{"if": {
             "condition": {"lambda": Lambda("return id(server_up);")},
             "then": [{"http_request.post": {
                 "url": Raw("${homeframe_url}/api/esp/device/${screen_id}/press"),
                 "request_headers": {
                     **_headers(secret), "Content-Type": Raw("application/json")},
                 "timeout": Raw("4s"),
                 "json": Lambda('root["what"] = what;\nroot["act"] = act;\n'
                                'root["value"] = value;'),
                 "on_response": {"then": [
                     {"if": {
                         "condition": {"lambda": Lambda(
                             "return response->status_code == 404 || "
                             "response->status_code >= 500;")},
                         "then": [again],
                     }},
                     # Not this screen's any more: ask what is.
                     {"if": {
                         "condition": {"lambda": Lambda("return response->status_code == 403;")},
                         "then": [{"script.execute": Raw("fetch_state")}],
                     }},
                 ]},
                 "on_error": {"then": [{"lambda": Lambda("id(server_up) = false;")}, again]},
             }}],
             "else": [again],
         }}]},
        {"id": Raw("call_home"), "mode": Raw("queued"), "parameters": dict(words),
         "then": _call_home()},
        {"id": Raw("climate_step"), "mode": Raw("queued"), "parameters": {"way": Raw("int")},
         "then": [{"if": {
             "condition": {"lambda": Lambda("return !std::isnan(id(climate_target));")},
             "then": [
                 {"lambda": Lambda("\n".join([
                     'JsonVariantConst how = id(slots)["climate"];',
                     "const float to = id(climate_target) + way * (how[\"step\"] | 0.5f);",
                     'id(climate_target) = std::min(how["high"] | 35.0f, '
                     'std::max(how["low"] | 7.0f, to));',
                 ]))},
                 {"script.execute": Raw("show_climate")},
                 {"script.execute": Raw("climate_send")},
             ],
         }}]},
        # A few taps in a row are one change.
        {"id": Raw("climate_send"), "mode": Raw("restart"), "then": [
            {"delay": Raw("600ms")}, _tap(MAX_TILES + 2, Lambda("return id(climate_target);")),
        ]},
    ]


# --- what Home Assistant says ------------------------------------------------------------


def _home_assistant() -> tuple[list[dict], list[dict]]:
    """The Home Assistant states the controls follow: text sensors, sensors.
    Which entity each follows is set as the device starts (`_load_slots`)."""
    texts: list[dict] = []
    numbers: list[dict] = []
    states, level = Raw("show_states"), Raw("show_brightness")
    for i in range(MAX_WATCHED_LIGHTS):
        texts.append({"platform": Raw("homeassistant"), "id": Raw(f"ha_light_{i}"),
                      "entity_id": Raw(NO_ENTITY), "on_value": [{"script.execute": states}]})
        numbers.append({"platform": Raw("homeassistant"), "id": Raw(f"ha_brightness_{i}"),
                        "entity_id": Raw(NO_ENTITY), "attribute": Raw("brightness"),
                        "on_value": [{"script.execute": level}]})
    texts.append({"platform": Raw("homeassistant"), "id": Raw("ha_media"),
                  "entity_id": Raw(NO_ENTITY), "on_value": [{"script.execute": states}]})
    numbers.append({
        "platform": Raw("homeassistant"), "id": Raw("ha_climate_target"),
        "entity_id": Raw(NO_ENTITY), "attribute": Raw("temperature"),
        "on_value": [
            {"lambda": Lambda("\n".join([
                f"if (id(followed)[{MAX_WATCHED_LIGHTS + 1}] == "
                '(id(slots)["climate"]["id"] | "")) id(climate_target) = x;',
            ]))},
            {"script.execute": Raw("show_climate")},
        ],
    })
    return texts, numbers


# --- asking the server, and resting ---------------------------------------------------------


def _read_state(spec: Spec) -> Lambda:
    return Lambda("\n".join([
        "// A server that refuses this screen's key is there, and its no is a no.",
        "id(server_up) = response->status_code != 404 && response->status_code < 500;",
        "if (response->status_code != 200) return;",
        "json::parse_json(body, [](JsonObject root) -> bool {",
        '  id(date_text) = root["date"] | "";',
        '  id(weather_text) = root["weather"] | "";',
        '  id(alert_text) = root["alert"] | "";',
        '  id(sports_text) = root["sports"] | "";',
        '  id(alert_critical) = root["critical"] | false;',
        '  id(night) = root["night"] | false;',
        *(['  id(server_target) = root["target"] | NAN;'] if spec.home_assistant else []),
        "  // What goes in the places, when it differs from what this screen has.",
        f'  if ((root["slots"]["v"] | 0) == {slots.SLOTS_VERSION}) {{',
        '    id(slots).set(root["slots"]);',
        "    id(slots_new) = true;",
        "  }",
        "  return true;",
        "});",
    ]))


_SHOW_STATE = Lambda("\n".join([
    "// Until the first date, the room's name.",
    "lv_label_set_text(id(date_label), id(date_text).empty() "
    '? (id(slots)["room"] | "") : id(date_text).c_str());',
    "lv_label_set_text(id(weather_label), id(weather_text).c_str());",
    "lv_label_set_text(id(sports_label), id(sports_text).c_str());",
    "lv_label_set_text(id(alert_label), id(alert_text).c_str());",
    "lv_obj_set_style_bg_color(id(alert_box), "
    'lv_color_hex(id(slots)["colors"][id(alert_critical) ? 6 : 8] | 0u), 0);',
    "lv_obj_set_hidden(id(sports_label), id(sports_text).empty());",
    "lv_obj_set_hidden(id(alert_box), id(alert_text).empty());",
]))

#: How bright the backlight is now: in use, or lit by something critical; left
#: alone by day it dims, at night it goes dark.
_LEVEL = Lambda("\n".join([
    "const bool up = !id(resting) || (id(alert_critical) && !id(alert_text).empty());",
    'JsonVariantConst light = id(slots)["light"];',
    "id(level) = up ? (id(night) ? (light[2] | 15) : (light[0] | 85))",
    "               : (id(night) ? 0 : (light[1] | 35));",
]))


def _scripts(spec: Spec, clock: Layout, room: Layout | None, secret: str) -> list[dict]:
    def run(name: str) -> dict:
        return {"script.execute": Raw(name)}

    after_slots = [run("show_slots"), run("show_state"), run("show_clock")]
    if room:
        after_slots += [run("show_states"), run("show_brightness"), run("show_climate")]
    scripts: list[dict] = [
        {"id": Raw("fetch_state"), "mode": Raw("single"), "then": [{"if": {
            "condition": {"wifi.connected": None},
            "then": [{"http_request.get": {
                "url": Raw("${homeframe_url}/api/esp/device/${screen_id}/state"),
                "request_headers": {
                    **_headers(secret),
                    # A pointer that outlives the call: these headers take `const char *`.
                    "X-Homeframe-Slots": Raw("!lambda 'static std::string v; "
                                             "v = id(slots)[\"rev\"] | \"\"; return v.c_str();'"),
                    "X-RSSI": Raw("!lambda 'static std::string v; "
                                  "v = to_string((int) id(wifi_rssi).state); return v.c_str();'"),
                    "X-Firmware": Raw("!lambda 'return \"ESPHome \" ESPHOME_VERSION;'"),
                },
                "capture_response": True,
                "max_response_buffer_size": slots.MAX_BYTES + 1024,
                "on_response": {"then": [
                    {"lambda": _read_state(spec)},
                    {"if": {
                        "condition": {"lambda": Lambda("return id(slots_new);")},
                        "then": [
                            {"lambda": Lambda("id(slots_new) = false;")},
                            {"lambda": _keep_slots(spec)},
                            # Its levels may have changed: set them again.
                            {"lambda": Lambda("id(level_shown) = -1;")},
                            *after_slots,
                        ],
                    }},
                    *([{"if": {
                        # A thermostat the screen does not follow yet: the server says it.
                        "condition": {"lambda": Lambda(
                            f"return id(followed)[{MAX_WATCHED_LIGHTS + 1}] != "
                            '(id(slots)["climate"]["id"] | "");')},
                        "then": [{"lambda": Lambda("id(climate_target) = id(server_target);")},
                                 run("show_climate")],
                    }}] if room else []),
                    run("show_state"),
                    run("backlight"),
                    *([run("restart_if_idle")] if room else []),
                ]},
                "on_error": {"then": [{"lambda": Lambda("id(server_up) = false;")}]},
            }}],
        }}]},
        {"id": Raw("load_slots"), "then": [{"lambda": _load_slots(spec)}]},
        {"id": Raw("show_slots"), "then": [{"lambda": _show_slots(spec, clock, room)}]},
        {"id": Raw("show_state"), "then": [{"lambda": _SHOW_STATE}]},
        {"id": Raw("show_clock"), "then": [{"lambda": _SHOW_CLOCK}]},
        {"id": Raw("backlight"), "then": [
            {"lambda": _LEVEL},
            {"if": {
                "condition": {"lambda": Lambda("return id(level) != id(level_shown);")},
                "then": [
                    {"if": {
                        "condition": {"lambda": Lambda("return id(level) == 0;")},
                        "then": [
                            {"light.turn_off": Raw("display_backlight")},
                            {"lvgl.pause": None},
                        ],
                        "else": [
                            {"if": {"condition": {"lvgl.is_paused": None},
                                    "then": [{"lvgl.resume": None},
                                             {"lvgl.widget.redraw": None}]}},
                            {"light.turn_on": {
                                "id": Raw("display_backlight"),
                                "brightness": Lambda("return id(level) / 100.0f;"),
                            }},
                        ],
                    }},
                    {"lambda": Lambda("id(level_shown) = id(level);")},
                ],
            }},
        ]},
        {"id": Raw("screen_wake"), "then": [
            {"lambda": Lambda("id(resting) = false;\nid(level_shown) = -1;")}, run("backlight"),
        ]},
        # Nobody has touched it for a while: dark at night, dim by day.
        {"id": Raw("screen_rest"), "then": [
            {"lambda": Lambda("id(resting) = true;\nid(level_shown) = -1;")}, run("backlight"),
            *([run("restart_if_idle")] if room else []),
        ]},
    ]
    if room:
        scripts += [
            {"id": Raw("show_states"), "then": [{"lambda": _SHOW_STATES}]},
            {"id": Raw("show_brightness"), "then": [{"lambda": _SHOW_BRIGHTNESS}]},
            {"id": Raw("show_climate"), "then": [{"lambda": _SHOW_CLIMATE}]},
            # To follow a new light, speaker or thermostat: Home Assistant is told
            # which as the device starts. Never under a finger, never in the dark
            # (it would light up), and not again within two minutes.
            {"id": Raw("restart_if_idle"), "then": [{"lambda": Lambda(
                "if (id(restart_wanted) && id(resting) && !id(night) && millis() > 120000)\n"
                "  App.safe_reboot();")}]},
            *_press_scripts(secret),
        ]
    return scripts


def _globals(spec: Spec) -> list[dict]:
    def one(name: str, kind: str, value: str | None = None) -> dict:
        return {"id": Raw(name), "type": Raw(kind), "restore_value": False,
                **({"initial_value": value} if value is not None else {})}

    out = [
        # What goes in the page's places, and where it is kept (esp/slots.py).
        one("slots", "JsonDocument"),
        one("slot_store", f"std::array<ESPPreferenceObject, {slots.SAVE_PIECES}>"),
        one("kept_by", "std::string"), one("slots_new", "bool", "false"),
        # What the server said last.
        *(one(f"{name}_text", "std::string") for name in ("date", "weather", "alert", "sports")),
        one("alert_critical", "bool", "false"), one("night", "bool", "false"),
        one("server_up", "bool", "false"),
        # The backlight.
        one("resting", "bool", "false"), one("level", "int", "0"),
        one("level_shown", "int", "-1"), one("idle_ms", "uint32_t", "30000"),
    ]
    if spec.home_assistant:
        out += [
            one("followed", f"std::array<std::string, {MAX_WATCHED_LIGHTS + 2}>"),
            one("restart_wanted", "bool", "false"),
            one("climate_target", "float", "NAN"), one("server_target", "float", "NAN"),
        ]
    return out


# --- the config ------------------------------------------------------------------------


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
    spec = replace(slots.drawn(spec), server=server)
    # Both shapes the page can take: the clock alone, and the clock beside the
    # controls. A house with no Home Assistant has only the first.
    clock_lay = layout_for(board.width, board.height, controls=False)
    room_lay = layout_for(board.width, board.height, controls=True) if with_ha else None
    secret = secret_name(spec.id)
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
#    the buttons work only while this server answers.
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
    boot = "\n".join(f"        - script.execute: {name}" for name in (
        "show_slots", "show_state", "show_clock",
        *(("show_states", "show_climate") if with_ha else ()), "backlight"))
    header = f"""# Homeframe room screen: {name}
# Generated by Homeframe {spec.version or "(development)"} for the {board.name}.
# Checked with ESPHome {ESPHOME_VERSION}; {seen}
# docs/ESP32-SCREENS.md says how to report how it went.
#
{steps}# The room's lights, scenes and names, the language, the colors, the brightness
# and the rest time are not here: change them in the admin, and the screen has
# them within a minute. Install this again when the admin says so.
substitutions:
  name: {device_name(spec.id)}
  friendly_name: {_quoted(name)}
  homeframe_url: {server}
  screen_id: {spec.id}
  # What the screen tells the server it was built with.
  config_tag: "{slots.config_tag(spec)}"

esphome:
  name: ${{name}}
  friendly_name: ${{friendly_name}}
  # Right-to-left lines and joined Arabic letters, whatever language comes.
  build_flags:
    - -DLV_USE_BIDI=1
    - -DLV_USE_ARABIC_PERSIAN_CHARS=1
  on_boot:
    - priority: 600
      then:
        - script.execute: load_slots
    - priority: -100
      then:
{boot}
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
            "The controls' states come from Home Assistant through ESPHome's own API, and\n"
            "a press goes that way when the Homeframe server does not answer (step 3 above).",
        ))
    clock = {
        "platform": Raw("homeassistant" if with_ha else "sntp"),
        "id": Raw("clock_time"),
        **({"timezone": Raw(zone)} if (zone := slots.zone_of(spec)) else {}),
        "on_time_sync": {"then": [{"script.execute": Raw("show_clock")}]},
        "on_time": [{"seconds": 0, "then": [{"script.execute": Raw("show_clock")}]}],
    }
    parts.append(_section({"time": [clock]}))
    http: dict = {"timeout": Raw("10s")}
    if server.startswith("https://"):
        # One request at a time: two TLS sessions at once are too much for a CYD.
        http["verify_ssl"] = False
    elif with_ha:
        # A press does not wait behind a state request the server is slow to answer.
        http["max_concurrent_requests"] = 2
    parts.append(_section({"http_request": http}))
    parts.append(_section({"interval": [{
        "interval": Raw(f"{POLL_SECONDS}s"),
        "then": [{"script.execute": Raw("fetch_state")}],
    }]}, "The date, the weather, the alert of the moment, whether it is night, and what\n"
        "the screen shows when that has changed."))
    parts.append(_section({"globals": _globals(spec)}))
    parts.append(board.buses)
    parts.append(board.backlight)
    parts.append(board.display)
    parts.append(touchscreen_for(board.touchscreen, spec.rotation)
                 + "    on_release:\n      - script.execute: screen_wake\n")
    texts, numbers = _home_assistant() if with_ha else ([], [])
    numbers.append({"platform": Raw("wifi_signal"), "id": Raw("wifi_rssi"),
                    "update_interval": Raw("60s")})
    if texts:
        parts.append(_section({"text_sensor": texts}))
    parts.append(_section({"sensor": numbers}))
    parts.append(_section({"script": _scripts(spec, clock_lay, room_lay, secret)}))
    parts.append(_section(_fonts(spec, clock_lay, room_lay)))
    parts.append(_section(_lvgl(spec, clock_lay, room_lay)))
    return "\n".join(parts)


def secrets_lines(screen_id: str, key: str, api_key: str | None) -> str:
    lines = f'{secret_name(screen_id)}: "{key}"\n'
    if api_key:
        lines += f'{api_secret_name(screen_id)}: "{api_key}"\n'
    return lines


__all__ = [
    "MAX_LABEL", "MAX_TILES", "Climate", "Controls", "Light", "Media", "Palette", "Scene", "Spec",
    "api_secret_name", "config_yaml", "device_name", "fitted", "label", "labelled", "layout_for",
    "needs", "noto_drop", "numbered", "secret_name", "secrets_lines", "tiles_of", "touchscreen_for",
    "valid_server",
]
