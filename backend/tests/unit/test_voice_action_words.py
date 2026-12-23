"""Household actions' answers in Arabic (#241, voice/action_words.py)."""

from __future__ import annotations

import pytest

from homeframe.voice.action_words import in_language, language_of


@pytest.mark.parametrize(("english", "arabic"), [
    ("Okay, the front door camera is on the kitchen screen.",
     "حسنًا، كاميرا front door على شاشة kitchen."),
    ("Okay, the garage camera is on المطبخ.", "حسنًا، كاميرا garage على المطبخ."),
    ("Okay, the TV is clear.", "حسنًا، أُزيل ما كان على التلفاز."),
    ("Okay, every screen is clear.", "حسنًا، أُزيل ما كان على كل الشاشات."),
    ("Okay, the weather is on the living room tv.", "حسنًا، الطقس على تلفاز living room."),
    ("Okay, the photos are on Hall Tablet.", "حسنًا، الصور على Hall Tablet."),
    ("Okay, today's calendar is on the TV.", "حسنًا، تقويم اليوم على التلفاز."),
    ("The kitchen screen isn't connected right now.", "شاشة kitchen غير متصل الآن."),
    ("The weather isn't set up on the kitchen screen.", "الطقس غير مُعدّ على شاشة kitchen."),
    ("The TVs are off.", "أجهزة التلفاز مطفأة."),
    ("Which camera?", "أي كاميرا؟"),
    ("I couldn't find a camera called porch.", "لم أجد كاميرا باسم porch."),
    ("There's no TV in the hall.", "لا يوجد تلفاز في hall."),
    ("Added milk to the shopping list.", "أضفت milk إلى قائمة shopping."),
])
def test_an_answer_is_said_in_arabic(english: str, arabic: str) -> None:
    assert in_language(english, "ar") == arabic
    assert in_language(english, "ar-EG") == arabic


def test_english_and_unknown_answers_stay_as_they_are() -> None:
    assert in_language("Which camera?", "en-US") == "Which camera?"
    assert in_language("Which camera?", "") == "Which camera?"
    assert in_language("Which camera?", None) == "Which camera?"
    # A sentence with no Arabic yet is said in English rather than not at all.
    assert in_language("Sam can use the TV until 8 PM.", "ar") == "Sam can use the TV until 8 PM."
    assert in_language(None, "ar") is None


def test_the_language_of_a_tag() -> None:
    assert language_of("ar-u-nu-arab") == "ar"
    assert language_of("en_US") == "en"
    assert language_of(None) == ""
