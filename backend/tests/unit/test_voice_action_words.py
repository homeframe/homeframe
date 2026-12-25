"""Household actions' answers per language (#241, #304, voice/action_words.py)."""

from __future__ import annotations

import string

import pytest

from homeframe.voice.action_words import LANGUAGES, WORDS, Said, in_language, language_of
from homeframe.voice.actions import clock, events_speech, joined
from homeframe.voice.grant import _sensitive

KITCHEN = Said("target.room", room="kitchen", kind=Said("target.kind.screen"))
LIVING_TV = Said("target.room", room="living room", kind=Said("target.kind.tv"))


@pytest.mark.parametrize(("said", "english", "arabic"), [
    (Said("camera.on", camera="front door", target=KITCHEN),
     "Okay, the front door camera is on the kitchen screen.",
     "حسنًا، كاميرا front door على شاشة kitchen."),
    (Said("camera.on", camera="garage", target="المطبخ"),
     "Okay, the garage camera is on المطبخ.", "حسنًا، كاميرا garage على المطبخ."),
    (Said("clear.done", target=Said("target.tv")), "Okay, the TV is clear.",
     "حسنًا، أُزيل ما كان على التلفاز."),
    (Said("clear.done", target=Said("target.every")), "Okay, every screen is clear.",
     "حسنًا، أُزيل ما كان على كل الشاشات."),
    (Said("show.doneOne", view=Said("view.weather"), target=LIVING_TV),
     "Okay, the weather is on the living room TV.", "حسنًا، الطقس على تلفاز living room."),
    (Said("show.doneMany", view=Said("view.photos"), target="Hall Tablet"),
     "Okay, the photos are on Hall Tablet.", "حسنًا، الصور على Hall Tablet."),
    (Said("show.calendarToday", target=Said("target.tv")),
     "Okay, today's calendar is on the TV.", "حسنًا، تقويم اليوم على التلفاز."),
    (Said("notConnected", target=KITCHEN), "The kitchen screen isn't connected right now.",
     "شاشة kitchen غير متصل الآن."),
    (Said("show.gapMissing", view=Said("view.weather"), target=KITCHEN),
     "The weather isn't set up on the kitchen screen.", "الطقس غير مُعدّ على شاشة kitchen."),
    (Said("off.tvs"), "The TVs are off.", "أجهزة التلفاز مطفأة."),
    (Said("which.camera"), "Which camera?", "أي كاميرا؟"),
    (Said("camera.notFound", name="porch"), "I couldn't find a camera called porch.",
     "لم أجد كاميرا باسم porch."),
    (Said("screens.noTv", room="hall"), "There's no TV in the hall.", "لا يوجد تلفاز في hall."),
    (Said("list.added", item="milk", name="shopping"), "Added milk to the shopping list.",
     "أضفت milk إلى قائمة shopping."),
    (Said("grant.sensitive", thing=_sensitive("the locks")),
     "I can't give the locks by voice. An admin can give that in Homeframe's Permissions, "
     "with a confirmation.",
     "لا يمكنني منح الأقفال بالصوت. يستطيع المسؤول منح ذلك في أذونات Homeframe، مع تأكيد."),
])
def test_an_answer_reads_as_its_english_and_is_said_in_arabic(
        said: Said, english: str, arabic: str) -> None:
    assert said == english
    assert in_language(said, "en-US") == english
    assert in_language(said, "ar") == arabic
    assert in_language(said, "ar-EG") == arabic
    assert type(in_language(said, "ar")) is str


def test_events_are_said_in_the_language_too() -> None:
    events = [{"title": "Dentist", "start": "2026-12-04T15:00:00"},
              {"title": "Soccer", "start": "2026-12-04T17:30:00", "who": "Sam"},
              {"title": "Holiday", "all_day": True}]
    said = events_speech(events, None)
    assert said == "Today: Dentist at 3 PM, Soccer at 5:30 PM for Sam, and Holiday all day."
    assert in_language(said, "ar") == (
        "اليوم: Dentist في الساعة 3 مساءً، Soccer في الساعة 5:30 مساءً (Sam) و"
        "Holiday طوال اليوم.")
    assert in_language(events_speech([], "Sam"), "ar") == "ليس لدى Sam شيء اليوم."
    assert clock("2026-12-04T00:05:00") == "12:05 AM"
    assert joined(["a", "b"]) == "a and b" and joined(["a"]) == "a"


def test_english_and_unknown_answers_stay_as_they_are() -> None:
    assert in_language(Said("which.camera"), "") == "Which camera?"
    assert in_language(Said("which.camera"), None) == "Which camera?"
    # A language with no table yet says English.
    assert in_language(Said("which.camera"), "de") == "Which camera?"
    # A plain string (not in the table yet) is said as it is.
    assert in_language("Sam can use the TV until 8 PM.", "ar") == "Sam can use the TV until 8 PM."
    assert in_language(None, "ar") is None


def test_a_missing_sentence_falls_back_to_english_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    arabic = {k: v for k, v in WORDS["ar"].items() if k != "camera.on"}
    monkeypatch.setitem(WORDS, "ar", arabic)
    # The sentence and the target inside it both in English, never a mix.
    said = Said("camera.on", camera="porch", target=KITCHEN)
    assert in_language(said, "ar") == "Okay, the porch camera is on the kitchen screen."


def _fields(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def test_every_language_has_the_same_placeholders_as_english() -> None:
    assert "ar" in LANGUAGES and "en" not in LANGUAGES
    for language in LANGUAGES:
        for key, template in WORDS[language].items():
            assert key in WORDS["en"], f"{language}: {key} is not an English sentence"
            assert _fields(template) == _fields(WORDS["en"][key]), f"{language}: {key}"


def test_arabic_has_every_sentence() -> None:
    assert set(WORDS["ar"]) == set(WORDS["en"])


def test_the_language_of_a_tag() -> None:
    assert language_of("ar-u-nu-arab") == "ar"
    assert language_of("en_US") == "en"
    assert language_of(None) == ""
