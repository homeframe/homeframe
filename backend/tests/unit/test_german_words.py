"""German (de, #304): accepted with its regions, the e-ink and basic-view words
in German, dates as German writes them, 24-hour clock, °C, km and euros."""

from __future__ import annotations

import re
from datetime import datetime

from homeframe.core.languages import is_supported
from homeframe.core.locale import currency, distance_unit, hour12, temperature_unit
from homeframe.eink.words import (
    WORDS,
    clock,
    day_and_date,
    eink_tag,
    language,
    short_day,
    weekday,
    word,
)
from homeframe.models.appearance import Appearance

SATURDAY = datetime(2026, 10, 31, 14, 5)


def test_german_is_a_catalog_language_with_its_regions() -> None:
    for tag in ("de", "de-DE", "de-AT", "de-CH"):
        assert is_supported(tag), tag
        assert language(tag) == "de"
        assert eink_tag(tag) == tag  # Latin letters: the e-ink fonts draw it


def test_every_english_word_has_a_german_one_with_the_same_blanks_and_markup() -> None:
    assert set(WORDS["de"]) == set(WORDS["en"])
    for key, english in WORDS["en"].items():
        german = WORDS["de"][key]
        assert german, key
        assert re.findall(r"\{\w+\}", german) == re.findall(r"\{\w+\}", english), key
        tags = sorted(re.findall(r"<[^>]+>", english))
        assert sorted(re.findall(r"<[^>]+>", german)) == tags, key


def test_german_dates_and_clock() -> None:
    assert day_and_date(SATURDAY, "de") == ("Samstag", "31. Oktober")
    assert day_and_date(datetime(2026, 1, 5), "de-AT") == ("Montag", "5. Jänner")
    assert day_and_date(datetime(2026, 1, 5), "de-DE") == ("Montag", "5. Januar")
    assert short_day(SATURDAY, "de") == weekday(SATURDAY, "de") == "Sa"
    assert clock(SATURDAY, False, "de") == "14:05"
    assert word("de", "lights_on", count=3) == "3 an"
    assert word("de-CH", "basic_title") == "Einfache Ansicht"


def test_a_german_house_gets_metric_24_hour_and_euros() -> None:
    house = Appearance(locale="de")
    assert temperature_unit(house) == "C"
    assert distance_unit(house) == "km"
    assert hour12(house) is False
    assert currency(house) == "EUR"
    assert currency(Appearance(locale="de-CH")) == "CHF"
    assert currency(Appearance(locale="en-US")) == "USD"
