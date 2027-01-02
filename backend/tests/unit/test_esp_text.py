"""A small ESP32 touchscreen in the house's language (#270): Arabic laid out
right to left and joined as LVGL joins it, CJK and Hebrew names drawn, and
only the glyphs the screen can be asked to draw in its fonts."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
import yaml

from homeframe.eink.words import WORDS, day_and_date, word
from homeframe.esp.config import Controls, Light, Spec, config_yaml
from homeframe.esp.samples import ARABIC, ARABIC_WORDS, CJK_NAMES, MIXED_NAMES
from homeframe.esp.state import date_line, screen_words, sent, weather_line, western_digits
from homeframe.esp.text import (
    ARABIC_ALPHABET,
    ARABIC_DIGITS,
    ARABIC_NEUTRALS,
    LATIN_ONLY,
    LRM,
    ScreenWords,
    cjk_glyphs,
    indic_name,
    ligatured,
    lv_order,
    lv_shape,
    screen_text,
    sent_scripts,
    unmarked,
)
from tests.unit.test_esp_config import Loader, doc, texts


def spec_of(controls: Controls, words: ScreenWords | None = None, **over) -> Spec:
    return Spec(**{"id": "den-remote", "name": "Den remote", "model": "guition_4848s040",
                   "server": "http://192.0.2.10:8080", "room": "Den", "controls": controls,
                   "words": words or ScreenWords(), **over})


def load(controls: Controls, words: ScreenWords | None = None, **over) -> dict:
    spec = spec_of(controls, words, **over)
    return yaml.load(config_yaml(spec), Loader=Loader)  # noqa: S506 - a SafeLoader subclass


def said(controls: Controls, words: ScreenWords | None = None, **over) -> dict:
    """The document the screen is sent (esp/slots.py)."""
    return doc(spec_of(controls, words, **over))


def script(config: dict, script_id: str) -> str:
    """A script's first lambda."""
    return next(s for s in config["script"] if s["id"] == script_id)["then"][0]["lambda"]


def font(config: dict, font_id: str) -> dict:
    return next(f for f in config["font"] if f["id"] == font_id)


def extras(config: dict, font_id: str = "font_body") -> dict[str, str]:
    return {x["file"]["family"]: x["glyphs"] for x in font(config, font_id).get("extras", [])}


# --- LVGL's joining, letter for letter ----------------------------------------------------


def test_letters_join_as_lvgl_joins_them() -> None:
    # Alef isolated, lam initial, sin and beh medial, teh final.
    assert lv_shape("السبت") == "ﺍﻟﺴﺒﺖ"
    # Lam + alef is one ligature; after a letter that joins, its final form.
    assert lv_shape("لا") == "ﻻ"
    assert lv_shape("الأضواء") == "ﺍﻷﺿﻮﺍء"
    # A letter alone is isolated; Latin, digits and spaces pass through and break the joins.
    assert lv_shape("م") == "ﻡ" and lv_shape("ص") == "ﺹ"
    assert lv_shape("Lamp 2") == "Lamp 2"
    # Persian letters are in LVGL's table too.
    assert lv_shape("پ") == "ﭖ"


def test_the_arabic_alphabet_is_every_form_lvgl_makes() -> None:
    every_letter = "".join(chr(cp) for cp in range(0x0621, 0x064B)) + "پچژکگی"
    for a in every_letter:
        for b in every_letter:
            assert set(lv_shape(a + b + a)) <= ARABIC_ALPHABET, (a, b)
    assert LRM in ARABIC_ALPHABET and len(ARABIC_ALPHABET) < 200


def test_what_the_screen_keeps() -> None:
    # Vowel signs go (LVGL places no marks), Arabic-Indic digits become Western
    # (LVGL's bidi would reverse them), an invisible Arabic letter mark goes.
    assert screen_text("غدًا ٣١ أكتوبر") == "غدا 31 أكتوبر"
    assert screen_text("21٫5٪") == "21.5%"
    assert screen_text("a؜b") == "ab"
    # The server sends Arabic only to an Arabic house, whose configs carry the alphabet.
    assert screen_text("تنبيه", scripts=LATIN_ONLY) == ""
    assert screen_text("تنبيه", scripts=sent_scripts("ar")) == "تنبيه"
    assert screen_text("客厅", scripts=sent_scripts("ar")) == ""


# --- the words are the product's -----------------------------------------------------------


def test_the_screens_words_come_from_the_products_words() -> None:
    assert screen_words("en-US") == ScreenWords()
    assert screen_words("en-GB") == ScreenWords(locale="en-GB")
    # The sample configs ESPHome checks cannot import the server: the same words.
    assert screen_words("ar-EG") == ARABIC_WORDS
    assert screen_words("ar").locale == "ar"
    assert screen_words("ar").lights == WORDS["ar"]["lights"]
    for lang in WORDS:
        assert all(WORDS[lang].get(key) for key in WORDS["en"] if key.startswith("esp_"))


def test_western_digits_keep_the_region() -> None:
    assert western_digits("ar-EG") == "ar-EG-u-nu-latn"
    assert western_digits("ar-u-nu-arab") == "ar-u-nu-latn"
    assert western_digits("ar") == "ar"
    assert western_digits("en-US") == "en-US"


def test_the_date_and_the_weather_in_arabic() -> None:
    moment = datetime(2026, 10, 31, 9, 0)
    tag = western_digits("ar-EG")
    assert date_line(moment, tag) == "السبت، 31 أكتوبر"
    assert date_line(moment, "en-US") == "Saturday, October 31"
    weather = SimpleNamespace(condition="مطر", temperature="11‎°‎",
                              high="14‎°‎", low="6‎°‎")
    line = weather_line(weather, tag)
    assert line.startswith("مطر 11") and "العظمى 14" in line and "الصغرى 6" in line
    english = SimpleNamespace(condition="Rain", temperature="52°", high="57°", low="43°")
    assert weather_line(english) == "Rain 52° • 57° / 43°"


@pytest.mark.parametrize("tag", ["ar", "ar-EG", "ar-SY", "ar-u-nu-arab"])
def test_everything_an_arabic_house_is_sent_is_in_its_font(tag: str) -> None:
    said = western_digits(tag)
    texts = [word(said, key) for key in WORDS["ar"] if key in WORDS["en"]
             and "{" not in WORDS["en"][key] and not key.startswith(("pair_", "old_", "basic_"))]
    start = datetime(2026, 1, 5)
    texts += [date_line(start + timedelta(days=d), said) for d in range(0, 366, 3)]
    texts += [" ".join(day_and_date(start + timedelta(days=d), said)) for d in range(7)]
    texts += [word(said, "high", value="14°"), word(said, "low", value="6°")]
    font_has = ARABIC_ALPHABET | {chr(cp) for cp in range(0x20, 0x7F)} | set("°•")
    for text in texts:
        drawn = lv_shape(screen_text(text, scripts=sent_scripts(said)))
        assert set(drawn) <= font_has, (text, set(drawn) - font_has)


# --- the configs ---------------------------------------------------------------------------


def test_an_arabic_house_is_right_to_left_in_arabic() -> None:
    got = said(ARABIC, ARABIC_WORDS, room="المجلس")
    assert (got["rtl"], got["arabic"], got["indic"]) == (True, True, True)
    names = texts(got)
    assert "الأضواء" in names and "Lights" not in names and "المجلس" in names
    config = load(ARABIC, ARABIC_WORDS, room="المجلس")
    assert config["esphome"]["build_flags"] == [
        "-DLV_USE_BIDI=1", "-DLV_USE_ARABIC_PERSIAN_CHARS=1"]
    show = script(config, "show_slots")
    assert "rtl ? LV_BASE_DIR_RTL : LV_BASE_DIR_LTR" in show
    assert "rtl ? LV_TEXT_ALIGN_RIGHT : LV_TEXT_ALIGN_LEFT" in show
    # "2:05 م" in a house with Western digits: the marks are Arabic.
    assert said(ARABIC, replace(ARABIC_WORDS, indic=False))["clock"] == {
        "h12": True, "am": "ص", "pm": "م", "gap": " ", "first": False}
    # A left-to-right mark before the time keeps LVGL from drawing 14:05 as
    # 05:14 there (rendered headless, #398); Arabic-Indic digits are turned round.
    clock = script(config, "show_clock")
    assert 'if ((id(slots)["rtl"] | false) && !(id(slots)["indic"] | false)) ' in clock
    assert 'out = "\\u200E" + out;' in clock


def test_every_screen_has_the_alphabets_of_every_house() -> None:
    """So a new language or name shows on a running screen (#398)."""
    from homeframe.esp.samples import FULL

    config = load(FULL)
    arabic = ARABIC_ALPHABET | {"\uFDF2"}  # (and the word Allah's ligature)
    body = extras(config, "font_body")
    assert set(body) == {"Noto Sans Arabic", "Noto Sans Hebrew"}
    # Digits and punctuation from Inter there; in an Arabic house's own font from
    # Noto Sans Arabic, so its lines are one font's glyphs.
    assert set(body["Noto Sans Arabic"]) == arabic - ARABIC_NEUTRALS
    assert set(extras(config, "font_body_ar")["Noto Sans Arabic"]) == arabic | ARABIC_NEUTRALS
    assert set("אבגדהוזחטיכךלמםנןסעפףצץקרשת") <= set(body["Noto Sans Hebrew"])
    for name in ("font_clock", "font_clock_big"):
        # 2:05 PM, 2:05 em, 2:05 م; and ٢:٠٥ م.
        assert set("0123456789:AMPfem ") <= set(font(config, name)["glyphs"])
        assert set(extras(config, name)["Noto Sans Arabic"]) == set("ﺹﻡ" + LRM)
        assert set(ARABIC_DIGITS[:10] + ": ﺹﻡ") == set(
            extras(config, name + "_ar")["Noto Sans Arabic"])
    assert extras(config, "font_big_ar") == {"Noto Sans Arabic": ARABIC_DIGITS[:11] + "°"}


def lvgl_draws(logical: str) -> str:
    """What LVGL's bidi (lv_bidi.c, 9.6) shows, left to right, for a line of
    Arabic letters, Arabic-Indic digits and neutrals in a right-to-left page:
    one right-to-left run, reversed letter by letter (only Western digits are
    weak and kept in order, and this text has none)."""
    assert not any(ch.isascii() and ch.isalnum() for ch in logical)
    return logical[::-1]


def test_arabic_indic_digits_reach_the_screen_the_right_way_round() -> None:
    # Each number back to front, separators inside it too; nothing else moves.
    assert lv_order("السبت، ٣١ أكتوبر") == "السبت، ١٣ أكتوبر"
    assert lv_order("٢١:٣٠ و ١٢٫٥٪") == "٠٣:١٢ و ٥٫٢١٪"
    assert lv_order(lv_order("٢١:٣٠")) == "٢١:٣٠"
    # Drawn by LVGL, the number reads as written: ٣١ on the screen, left to right.
    assert "٣١" in lvgl_draws(lv_order("السبت، ٣١ أكتوبر"))
    assert lvgl_draws(lv_order("٢١:٣٠")) == "٢١:٣٠"
    # An Egyptian house is sent them; a Moroccan one (Western digits) is not.
    moment = datetime(2026, 10, 31, 9, 0)
    egypt = date_line(moment, "ar-EG")
    assert "٣١" in egypt and sent(egypt, 40, "ar-EG") == lv_order(egypt)
    assert sent(date_line(moment, "ar-MA"), 40, "ar-MA") == date_line(moment, "ar-MA")
    assert "31" in sent(date_line(moment, "ar-MA"), 40, "ar-MA")
    weather = SimpleNamespace(condition="مطر", temperature="١١°", high="١٤°", low="٦°")
    line = lv_order(weather_line(weather, "ar-EG"))  # as sent: each number back to front
    assert line.startswith("مطر ١١") and "العظمى ١٤" in line and "الصغرى ٦" in line
    # Persian digits are not Arabic's: Western ones still.
    assert screen_text("۴۵", scripts=sent_scripts("ar"), indic=True) == "45"
    # Their glyphs are in every Arabic house's font.
    assert set(ARABIC_DIGITS) <= ARABIC_ALPHABET


def test_an_arabic_indic_clock() -> None:
    assert screen_words("ar-EG").indic and screen_words("ar-SA").indic
    assert not screen_words("ar-MA").indic and not screen_words("en-US").indic
    # The clock is written in Arabic-Indic digits, back to front, then the mark.
    text = script(load(ARABIC, ARABIC_WORDS), "show_clock")
    assert "strlen(t) - 1; i >= 0; i--" in text and 'id(slots)["indic"]' in text
    assert "".join(ARABIC_DIGITS[:10]) in text.replace('"', "").replace(", ", "")
    got = said(ARABIC, ARABIC_WORDS)
    assert got["indic"] and got["clock"]["gap"] == " " and got["clock"]["pm"] == "م"
    assert said(ARABIC, ARABIC_WORDS, hour12=False)["clock"] == {"h12": False}


def test_marks_lvgl_cannot_place_are_stripped() -> None:
    # Harakat, shadda, sukun, the dagger alef and a Quranic mark: the letters stay.
    assert unmarked("مُحَمَّدٌ") == "محمد"
    assert unmarked("رَحْمٰن ۖ") == "رحمن "
    # Their presentation forms and the mark-only ligatures go too.
    assert unmarked("ﹰﹲﹴﹶ\uFC60") == ""
    # Hamza and madda letters are letters.
    assert unmarked("آأإؤئ") == "آأإؤئ"
    # Hebrew points and cantillation, and a letter with a dagesh written as one glyph.
    assert unmarked("שָׁלוֹם") == "שלום"
    assert unmarked("\uFB2A\uFB35") == "שו"
    assert screen_text("בְּרֵאשִׁית") == "בראשית"
    # Nothing reaches the screen as a lone mark.
    assert screen_text("مُحَمَّد ٣", scripts=sent_scripts("ar")) == "محمد 3"


def test_names_with_no_drawable_letters_fall_back_to_the_houses_words() -> None:
    thai = Controls(lights=(Light("light.a", "ไฟ"), Light("light.b", "ไฟสอง")))
    names = texts(said(thai, ARABIC_WORDS))
    assert "ضوء ١" in names and "ضوء ٢" in names
    names = texts(said(thai, replace(ARABIC_WORDS, indic=False)))
    assert "ضوء 1" in names and "ضوء 2" in names
    names = texts(said(thai))
    assert "Light 1" in names and "Light 2" in names


def test_cjk_names_bring_only_their_own_characters() -> None:
    config = load(CJK_NAMES, room="客厅")
    glyphs = {k: v for k, v in extras(config).items()
              if k not in ("Noto Sans Arabic", "Noto Sans Hebrew")}
    # Chinese names in Simplified Chinese, Japanese ones (with kana) in Japanese.
    assert set(glyphs) == {"Noto Sans SC", "Noto Sans JP"}
    assert "フ" in glyphs["Noto Sans JP"] and "書" in glyphs["Noto Sans JP"]
    assert "厅" in glyphs["Noto Sans SC"]
    used = {ch for light in CJK_NAMES.lights for ch in light.label} | set("客厅")
    used |= {ch for scene in CJK_NAMES.scenes for ch in scene.label}
    used |= set(CJK_NAMES.climate.label)
    assert set("".join(glyphs.values())) == used
    # No glyph twice, and the page left to right.
    assert sum(len(g) for g in glyphs.values()) == len(used)
    assert said(CJK_NAMES)["rtl"] is False
    assert cjk_glyphs(["客厅"], "en-TW") == {"Noto Sans TC": "厅客"}
    assert cjk_glyphs(["책상"], "en-US") == {"Noto Sans KR": "상책"}


def test_right_to_left_names_in_an_english_house() -> None:
    got = said(MIXED_NAMES, room="חדר עבודה")
    assert got["rtl"] is False
    named = {x["text"]: x for x in [got["lights"], *got["tiles"]] if "text" in x}
    assert named["מנורת קריאה"]["auto"] is True and named["ضوء السقف"]["auto"] is True
    assert "auto" not in named["Movie"] and "auto" not in named["Lights"]
    # Only the Korean name brings letters of its own.
    glyphs = extras(load(MIXED_NAMES, room="חדר עבודה"))
    assert set(glyphs) == {"Noto Sans Arabic", "Noto Sans Hebrew", "Noto Sans KR"}


def test_numbers_on_buttons_follow_the_house() -> None:
    """An Arabic house that writes Arabic-Indic digits gets them on its buttons
    too: the light and scene numbers, the names' own numbers and the
    thermostat's setpoint (#270)."""
    room = Controls(lights=(Light("light.a", "إضاءة الرف 2"), Light("light.b", "Office 2"),
                            Light("light.c", "غرفة ١٢")))
    names = texts(said(room, ARABIC_WORDS, room="المجلس"))
    # Sent back to front, as the date is: LVGL's bidi turns them round.
    assert "إضاءة الرف ٢" in names
    assert indic_name("غرفة ١٢") == "غرفة ٢١" and "غرفة ٢١" in names
    assert lvgl_draws(indic_name("غرفة ١٢")).startswith("١٢ ")
    # A name in Latin letters keeps its Western digits.
    assert "Office 2" in names
    # A house with Western digits (ar-MA) keeps them everywhere.
    western = texts(said(room, replace(ARABIC_WORDS, indic=False)))
    assert "إضاءة الرف 2" in western and "غرفة 12" in western
    # The setpoint: Arabic-Indic digits with the Arabic decimal sign.
    config = load(ARABIC, ARABIC_WORDS, room="المجلس")
    text = script(config, "show_climate")
    assert '"%.*f"' in text and '"٫"' in text and 'id(slots)["indic"]' in text
    # Drawn wholly in Noto Sans Arabic, which ESPHome sets lower: lifted back.
    assert "id(font_big_ar)" in script(config, "show_slots")
    assert "pad_top(id(climate_label), indic ? -" in script(config, "show_slots")


def test_the_word_allah_is_its_ligature() -> None:
    """Besides lam + alef, the one ligature a name can be given ahead of LVGL:
    only where no letter joins it, since LVGL's joining does not know it."""
    assert ligatured("الله") == "\uFDF2"
    assert ligatured("غرفة عبدالله") == "غرفة عبد\uFDF2"  # dal never joins forward
    assert ligatured("والله") == "و\uFDF2"
    # A letter that would join it, before or after: left to LVGL.
    assert ligatured("بالله") == "بالله"
    assert ligatured("اللهم") == "اللهم"
    assert "غرفة عبد\uFDF2" in texts(said(ARABIC, ARABIC_WORDS, room="المجلس"))
    assert "\uFDF2" in extras(load(ARABIC, ARABIC_WORDS))["Noto Sans Arabic"]
    # LVGL passes it through as it is, with the letters around it joined as before.
    assert lv_shape("عبد\uFDF2") == lv_shape("عبد") + "\uFDF2"


def test_arabic_text_sits_on_the_line() -> None:
    """ESPHome draws a Noto Sans Arabic glyph lower than an Inter one (each by
    its own file's ascender), and LVGL cut the feet off. Rendered headless on
    a CYD (#270): Arabic labels are lifted back, and a right-to-left line LVGL
    wraps keeps a space of padding on the right, where its first letter was cut."""
    from homeframe.esp.config import layout_for, noto_drop

    assert noto_drop(16) == 22 - 16 and noto_drop(24) == 33 - 24
    body = layout_for(480, 480, controls=True).body_font  # the Guition's
    got = said(ARABIC, ARABIC_WORDS, room="المجلس")
    named = {x["text"]: x for x in [got["lights"], *got["tiles"]] if "text" in x}
    assert named["الثريا"]["up"] is True and named["الأضواء"]["up"] is True
    show = script(load(ARABIC, ARABIC_WORDS), "show_slots")
    assert f"const int lift = {-noto_drop(body)};" in show
    assert "lv_obj_set_style_pad_top(line, arabic ? lift : 0, 0);" in show
    # A strip of the panel that starts at a letter's foot still draws the line:
    # the font's height reaches the foot, and the lines stay as close (#398).
    assert "taller(&lines_ar, id(font_body_ar)->get_lv_font(), tail - lift)" in show
    assert "lv_obj_set_style_text_line_space(line, arabic ? lift - tail : 0, 0);" in show
    assert f"rtl && controls ? {round(body / 4)} : 0" in show
    # Latin names keep their place; an English house's own words are not touched.
    mixed = said(Controls(lights=(Light("light.a", "Office"), Light("light.b", "ضوء"))),
                 ARABIC_WORDS)
    office, lamp = mixed["tiles"]
    assert "up" not in office and lamp["up"] is True
    assert "up" not in said(ARABIC)["lights"]
