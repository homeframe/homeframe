"""Household actions' answers per language (#241, #304, voice/action_words.py)."""

from __future__ import annotations

import copy
import pickle
import string
from datetime import datetime, timedelta

import pytest

from homeframe.voice.action_words import (
    LANGUAGES,
    WORDS,
    Said,
    in_language,
    language_of,
    ordinal_said,
    said_of,
)
from homeframe.voice.actions import clock, events_speech, joined
from homeframe.voice.grant import _sensitive
from homeframe.voice.grant import clock as grant_clock
from homeframe.voice.grant_words import said_duration
from homeframe.voice.message_words import parse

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
    assert in_language(Said("which.camera"), "pt") == "Which camera?"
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


def test_german_has_every_sentence() -> None:
    assert "de" in LANGUAGES
    assert set(WORDS["de"]) == set(WORDS["en"])


def test_a_capital_letter_is_asked_for_only_by_name() -> None:
    """`!c` (capital) and `!l` (lower case) are the only conversions."""
    for language, table in WORDS.items():
        for key, template in table.items():
            for _, name, _, conversion in string.Formatter().parse(template):
                assert conversion in (None, "c", "l"), f"{language}: {key}"


@pytest.mark.parametrize(("said", "english", "arabic", "german"), [
    (Said("grant.doneCan", name="Mia", words=Said("grantWords.lists"),
          duration=said_duration(timedelta(minutes=90)),
          time=Said("clock.minutePm", hour=8, minute="05")),
     "Okay, Mia can change the lists for 1 hour and 30 minutes, until 8:05 PM.",
     "حسنًا، يمكن لـMia تغيير القوائم لمدة 1 ساعة و30 دقيقة، حتى 8:05 مساءً.",
     "Okay, Mia darf 1 Stunde und 30 Minuten lang die Listen ändern, bis 8:05 Uhr nachmittags."),
    (Said("grant.doneUse", name="Mia", place=Said("target.tv"),
          duration=said_duration(timedelta(minutes=45)),
          time=Said("clock.minuteAm", hour=9, minute="30")),
     "Okay, Mia can use the TV for 45 minutes, until 9:30 AM.",
     "حسنًا، يمكن لـMia استخدام التلفاز لمدة 45 دقيقة، حتى 9:30 صباحًا.",
     "Okay, der Fernseher ist 45 Minuten lang für Mia freigegeben, bis 9:30 Uhr vormittags."),
    (Said("message.tell", who="Sam"), "Okay, I'll tell Sam.", "حسنًا، سأخبر Sam.",
     "Okay, ich sage es Sam."),
    (Said("message.what", who=Said("message.everyone")), "What should I tell everyone?",
     "بماذا أخبر الجميع؟", "Was soll ich allen sagen?"),
    (Said("message.nobodyHome"), "There's nobody else home to tell.",
     "لا يوجد أحد آخر في المنزل لأخبره.", "Es ist sonst niemand zu Hause, dem ich es sagen kann."),
    (Said("refusal.kid"), "That needs a grown-up.", "هذا يحتاج إلى شخص بالغ.",
     "Dafür brauchst du einen Erwachsenen."),
    (Said("refusal.guest"), "That's not available on this screen.",
     "هذا غير متاح على هذه الشاشة.", "Das ist auf diesem Bildschirm nicht verfügbar."),
    (Said("song.queued", song=Said("song.by", name="Hey Jude", artist="The Beatles")),
     "Added Hey Jude by The Beatles to the queue.",
     "أضفت Hey Jude لـThe Beatles إلى قائمة الانتظار.",
     "Ich habe Hey Jude von The Beatles zur Warteschlange hinzugefügt."),
    (Said("song.which"), "Which song?", "أي أغنية؟", "Welches Lied?"),
    (Said("camera.on", camera="porch", target=KITCHEN),
     "Okay, the porch camera is on the kitchen screen.", "حسنًا، كاميرا porch على شاشة kitchen.",
     "Okay, der Bildschirm im Raum kitchen zeigt jetzt die Kamera porch."),
    (Said("off.target", target=Said("target.every")), "Every screen is off.",
     "كل الشاشات مطفأ.", "Jeder Bildschirm ist aus."),
])
def test_the_new_answers_are_said_in_arabic_and_german(
        said: Said, english: str, arabic: str, german: str) -> None:
    assert said == english
    assert in_language(said, "ar") == arabic
    assert in_language(said, "de-AT") == german


def test_a_length_and_a_time_are_said_values() -> None:
    assert said_duration(timedelta(hours=2)) == "2 hours"
    assert in_language(said_duration(timedelta(hours=1)), "de") == "1 Stunde"
    assert in_language(said_duration(timedelta(minutes=1)), "ar") == "1 دقيقة"
    moment = datetime(2026, 12, 4, 19, 45).astimezone()
    assert grant_clock(moment) == "7:45 PM"
    assert in_language(grant_clock(moment), "de") == "7:45 Uhr nachmittags"


def test_a_message_that_cannot_be_sent_says_why_in_the_language() -> None:
    people = [("person.sam", "Sam")]
    heard = parse("tell Bob hi", people)
    assert heard.speech == "I don't know anyone called Bob."
    assert in_language(heard.speech, "de") == "Ich kenne niemanden namens Bob."
    heard = parse("tell everyone", people)
    assert heard.speech == "What should I tell everyone?"
    assert in_language(heard.speech, "ar") == "بماذا أخبر الجميع؟"


def test_a_copy_of_an_answer_is_the_same_answer() -> None:
    said = Said("song.notFound", song="Hey Jude")
    for again in (copy.copy(said), copy.deepcopy(said), pickle.loads(pickle.dumps(said))):
        assert again == "I couldn't find Hey Jude."
        assert in_language(again, "de") == "Ich habe Hey Jude nicht gefunden."


def test_the_language_of_a_tag() -> None:
    assert language_of("ar-u-nu-arab") == "ar"
    assert language_of("en_US") == "en"
    assert language_of(None) == ""


def test_a_grant_refusal_is_said_in_the_language_asked() -> None:
    from homeframe.permissions.grants import GrantRefused

    refused = GrantRefused(Said("grantRefused.max", days=30))
    assert str(refused) == "A grant can last at most 30 days"
    assert in_language(said_of(refused), "de") == "Ein Zugriff kann höchstens 30 Tage dauern"
    assert in_language(said_of(refused), "ar") == "أقصى مدة للإذن 30 يومًا"
    assert said_of(GrantRefused("Plain")) == "Plain"


def test_a_guest_refusal_and_a_place_in_line_are_said_in_the_language() -> None:
    from homeframe.music.guest import GuestRefused

    refused = GuestRefused(Said("guestRefused.limitOne", count=1), code="guest_limit")
    assert str(refused).startswith("The queue already has 1 song from guests.")
    assert in_language(said_of(refused), "de").startswith("In der Warteschlange ist schon 1 Song")
    line = Said("song.inLine", ordinal=ordinal_said(3))
    assert line == "3rd in line"
    assert Said("song.inLine", ordinal=ordinal_said(11)) == "11th in line"
    assert Said("song.inLine", ordinal=ordinal_said(22)) == "22nd in line"
    assert in_language(line, "de") == "Platz 3 in der Warteschlange"
    assert in_language(line, "ar") == "رقم 3 في الانتظار"


def test_a_room_is_named_with_its_article_in_english_only() -> None:
    room = Said("message.theRoom", room="Kitchen")
    assert room == "the kitchen"
    assert in_language(Said("message.tell", who=room), "de") == "Okay, ich sage es Kitchen."


def test_the_realtime_assistant_refuses_in_the_language() -> None:
    from homeframe.voice.realtime.gate import SENSITIVE_SPEECH

    assert SENSITIVE_SPEECH == "I can't do that by voice. Use the app or the screen."
    assert in_language(SENSITIVE_SPEECH, "de").startswith("Das kann ich nicht per Sprache")


def test_the_glass_gets_a_guest_refusal_in_the_house_language() -> None:
    from types import SimpleNamespace

    from homeframe.api.music_mode import guest_refused
    from homeframe.music.guest import GuestRefused

    refused = GuestRefused(Said("guestRefused.notActive"), code="not_active")
    assert guest_refused(refused).detail["error"] == "Music is not playing right now"
    # No usable context: English, never lost.
    assert guest_refused(refused, SimpleNamespace()).detail["error"] == (
        "Music is not playing right now")
    assert in_language(Said("guestRefused.playingRoom"), "de").startswith("Gäste können Songs zu")
    assert in_language(Said("guestRefused.nothingThere"), "ar").startswith("لا شيء")


def test_the_glass_gets_a_guest_refusal_in_the_screen_language() -> None:
    from types import SimpleNamespace

    from homeframe.api.music_mode import caller_locales, guest_refused
    from homeframe.models.appearance import Appearance
    from homeframe.music.guest import GuestRefused

    class Panel:  # the screen's token, as current_panel gives it
        def __init__(self, locale: str | None) -> None:
            self.id = "p1"
            self.locale = locale

    class User:  # a person's account
        def __init__(self, locale: str | None) -> None:
            self.id = "u1"
            self.locale = locale

    ctx = SimpleNamespace(appearance=SimpleNamespace(get=lambda: Appearance(locale="en-US")))
    refused = GuestRefused(Said("guestRefused.notActive"), code="not_active")
    german = "Gerade läuft keine Musik"
    # The screen's own language, over the house's English.
    assert guest_refused(refused, ctx, Panel("de")).detail["error"] == german
    # A TV by its device token says its language in its config.
    assert guest_refused(refused, ctx, {"id": "tv1", "locale": "de"}).detail["error"] == german
    # A person's own language, on their phone.
    assert guest_refused(refused, ctx, User("de")).detail["error"] == german
    # A screen that uses the house's: the house's.
    assert guest_refused(refused, ctx, Panel(None)).detail["error"] == (
        "Music is not playing right now")
    house_de = SimpleNamespace(appearance=SimpleNamespace(get=lambda: Appearance(locale="de-DE")))
    assert guest_refused(refused, house_de, Panel(None)).detail["error"] == german
    assert guest_refused(refused, house_de).detail["error"] == german
    # Home Assistant's token, or nothing: no screen language.
    assert caller_locales(None) == (None, None)
    assert caller_locales(SimpleNamespace(locale="de")) == (None, None)
    assert caller_locales(Panel("de")) == (None, "de")
    assert caller_locales(User("de")) == ("de", None)
