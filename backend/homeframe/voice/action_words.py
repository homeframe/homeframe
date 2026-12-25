"""Household actions' answers in the language they were asked in (#241, #304).

voice/actions.py and voice/grant.py never write an answer out: each is a
`Said`, a sentence id from `WORDS` with its values ("camera.on", camera=…,
target=…). A `Said` is a `str` that reads as its English, so the code and its
tests read English as before; `in_language` says it again in the language the
request was asked in (the voice pipeline's language, sent by the integration)
or, with no language sent, the language of the screen that heard it or the
house's.

`WORDS` is one table per language, keyed by the same ids. Adding a language is
copying the "en" table under its tag ("de") and translating each sentence,
keeping the `{placeholders}`. An id a language lacks is said in English, the
whole sentence, so a new English answer never breaks a translation.

- A value that is a `Said` itself (a target, "the kitchen screen"; a view,
  "the weather") is said in the same language as the sentence around it.
- A value that is a list or a tuple is joined the language's way ("list.two",
  "list.many", "list.sep").
- `{name!c}`: the value with a capital first letter, where a sentence starts
  with it in English. Other languages write `{name}` when they have no capitals.

Pure: every answer can be pinned in a test. The Arabic is Modern Standard
Arabic written by the project, waiting for a native speaker's review
(docs/TRANSLATING.md).
"""

from __future__ import annotations

import string
from typing import Any

#: Every answer, per language. "en" holds every id; the others what they have.
WORDS: dict[str, dict[str, str]] = {
    "en": {
        # The screens an answer is about.
        "target.every": "every screen",
        "target.tv": "the TV",
        "target.room": "the {room} {kind}",
        "target.kind.screen": "screen",
        "target.kind.tv": "TV",
        # What `show` puts on a screen (voice/actions.py VIEWS).
        "view.calendar": "the calendar",
        "view.photos": "the photos",
        "view.brief": "the morning brief",
        "view.weather": "the weather",
        "view.cameras": "the cameras",
        "view.shopping": "the shopping list",
        # Finding the screens.
        "screens.none": "There are no screens yet.",
        "screens.noTv": "There's no TV in the {room}.",
        "screens.noScreen": "There's no screen in the {room}.",
        "screens.notFound": "I couldn't find a screen called {name}.",
        "which.tv": "Which TV?",
        "which.screen": "Which screen?",
        "which.camera": "Which camera?",
        # Doing it.
        "notNow": "I couldn't do that right now.",
        "notTv": "{target!c} isn't a TV.",
        "off.target": "{target!c} is off.",
        "off.tv": "The TV is off.",
        "off.tvs": "The TVs are off.",
        "notConnected": "{target!c} isn't connected right now.",
        "camera.notFound": "I couldn't find a camera called {name}.",
        "camera.on": "Okay, the {camera} camera is on {target}.",
        "show.what": ("I can show the calendar, the weather, the shopping list, the cameras, "
                      "the photos or the morning brief."),
        "show.cant": "{target!c} can't show {view}.",
        "show.gapOff": "{view!c} is turned off on {target}.",
        "show.gapMissing": "{view!c} isn't set up on {target}.",
        "show.calendarToday": "Okay, today's calendar is on {target}.",
        "show.doneOne": "Okay, {view} is on {target}.",
        "show.doneMany": "Okay, {view} are on {target}.",
        "shopping.empty": "The shopping list is empty.",
        "clear.done": "Okay, {target} is clear.",
        "list.what": "What should I add?",
        "list.added": "Added {item} to the {name} list.",
        # What's on.
        "who.unknown": "I don't know who's asking.",
        "who.noOne": "I don't know anyone or any room called {name}.",
        "calendar.private": "{name}'s calendar is private.",
        "events.none": "Nothing is on the calendar today.",
        "events.noneFor": "{name} has nothing on today.",
        "events.today": "Today: {events}.",
        "events.todayFor": "{name} has {events} today.",
        "event.allDay": "{title} all day",
        "event.allDayFor": "{title} all day for {who}",
        "event.at": "{title} at {time}",
        "event.atFor": "{title} at {time} for {who}",
        "events.more": "{count} more",
        "clock.hourAm": "{hour} AM",
        "clock.hourPm": "{hour} PM",
        "clock.minuteAm": "{hour}:{minute} AM",
        "clock.minutePm": "{hour}:{minute} PM",
        # A list of things, said: "a and b", "a, b, and c".
        "list.two": "{first} and {second}",
        "list.many": "{rest}, and {last}",
        "list.sep": ", ",
        "list.all": "{items}",
        # Grants by voice (voice/grant.py).
        "grant.notSetUp": "Permissions aren't set up.",
        "grant.notKnown": "Only a grown-up I recognize can give access by voice.",
        "grant.sensitive": ("I can't give {thing} by voice. An admin can give that in "
                            "Homeframe's Permissions, with a confirmation."),
        "grant.what": ("I can give the lights, the fans, the blinds, the heating, the TV, "
                       "the music, the lists or the calendars by voice."),
        "grant.howLong": "For how long?",
        "grant.tooLong": ("By voice, access can last up to a day. For longer, use Homeframe's "
                          "Permissions page."),
        "grant.whoUnknown": "I don't know who {who} is.",
        "grant.whoFor": "Who is it for?",
        "grant.already": "You can already do that.",
        "grant.notNeeded": ("{name} doesn't need it: only a kid or a guest is given access "
                            "by voice."),
        "grant.stayEnded": "{name}'s stay has ended. An admin can extend it in Homeframe.",
        "grant.denied": "An admin set that {name} may never have that, so I can't give it.",
        "grant.notLimited": "{place!c} isn't limited, so there's nothing to give.",
        "grant.failed": "I couldn't give that.",
        # What is never given by voice (voice/grant_words.py SENSITIVE).
        "sensitive.locks": "the locks",
        "sensitive.doors": "the doors",
        "sensitive.garage": "the garage",
        "sensitive.gate": "the gate",
        "sensitive.alarm": "the alarm",
        "sensitive.cameras": "the cameras",
        "sensitive.admin": "the admin pages",
    },
    # Needs a native speaker's review (docs/TRANSLATING.md).
    "ar": {
        "target.every": "كل الشاشات",
        "target.tv": "التلفاز",
        "target.room": "{kind} {room}",
        "target.kind.screen": "شاشة",
        "target.kind.tv": "تلفاز",
        "view.calendar": "التقويم",
        "view.photos": "الصور",
        "view.brief": "موجز الصباح",
        "view.weather": "الطقس",
        "view.cameras": "الكاميرات",
        "view.shopping": "قائمة التسوق",
        "screens.none": "لا توجد شاشات بعد.",
        "screens.noTv": "لا يوجد تلفاز في {room}.",
        "screens.noScreen": "لا توجد شاشة في {room}.",
        "screens.notFound": "لم أجد شاشة باسم {name}.",
        "which.tv": "أي تلفاز؟",
        "which.screen": "أي شاشة؟",
        "which.camera": "أي كاميرا؟",
        "notNow": "لم أستطع فعل ذلك الآن.",
        "notTv": "{target} ليس تلفازًا.",
        "off.target": "{target} مطفأ.",
        "off.tv": "التلفاز مطفأ.",
        "off.tvs": "أجهزة التلفاز مطفأة.",
        "notConnected": "{target} غير متصل الآن.",
        "camera.notFound": "لم أجد كاميرا باسم {name}.",
        "camera.on": "حسنًا، كاميرا {camera} على {target}.",
        "show.what": ("يمكنني عرض التقويم أو الطقس أو قائمة التسوق أو الكاميرات أو الصور "
                      "أو موجز الصباح."),
        "show.cant": "لا يمكن عرض {view} على {target}.",
        "show.gapOff": "{view} متوقف على {target}.",
        "show.gapMissing": "{view} غير مُعدّ على {target}.",
        "show.calendarToday": "حسنًا، تقويم اليوم على {target}.",
        "show.doneOne": "حسنًا، {view} على {target}.",
        "show.doneMany": "حسنًا، {view} على {target}.",
        "shopping.empty": "قائمة التسوق فارغة.",
        "clear.done": "حسنًا، أُزيل ما كان على {target}.",
        "list.what": "ماذا أضيف؟",
        "list.added": "أضفت {item} إلى قائمة {name}.",
        "who.unknown": "لا أعرف من يسأل.",
        "who.noOne": "لا أعرف أحدًا أو غرفة باسم {name}.",
        "calendar.private": "تقويم {name} خاص.",
        "events.none": "لا شيء في التقويم اليوم.",
        "events.noneFor": "ليس لدى {name} شيء اليوم.",
        "events.today": "اليوم: {events}.",
        "events.todayFor": "لدى {name} اليوم: {events}.",
        "event.allDay": "{title} طوال اليوم",
        "event.allDayFor": "{title} طوال اليوم ({who})",
        "event.at": "{title} في الساعة {time}",
        "event.atFor": "{title} في الساعة {time} ({who})",
        "events.more": "{count} أخرى",
        "clock.hourAm": "{hour} صباحًا",
        "clock.hourPm": "{hour} مساءً",
        "clock.minuteAm": "{hour}:{minute} صباحًا",
        "clock.minutePm": "{hour}:{minute} مساءً",
        "list.two": "{first} و{second}",
        "list.many": "{rest} و{last}",
        "list.sep": "، ",
        "list.all": "{items}",
        "grant.notSetUp": "الأذونات غير مُعدّة.",
        "grant.notKnown": "لا يمنح الوصول بالصوت إلا شخص بالغ أتعرّف عليه.",
        "grant.sensitive": ("لا يمكنني منح {thing} بالصوت. يستطيع المسؤول منح ذلك في "
                            "أذونات Homeframe، مع تأكيد."),
        "grant.what": ("يمكنني أن أمنح بالصوت الأضواء أو المراوح أو الستائر أو التدفئة أو التلفاز "
                       "أو الموسيقى أو القوائم أو التقاويم."),
        "grant.howLong": "لأي مدة؟",
        "grant.tooLong": ("بالصوت، يمكن أن يدوم الوصول حتى يوم واحد. لمدة أطول، استخدم "
                          "صفحة الأذونات في Homeframe."),
        "grant.whoUnknown": "لا أعرف من هو {who}.",
        "grant.whoFor": "لمن هذا؟",
        "grant.already": "يمكنك فعل ذلك بالفعل.",
        "grant.notNeeded": "{name} لا يحتاج إليه: لا يُمنح الوصول بالصوت إلا لطفل أو ضيف.",
        "grant.stayEnded": "انتهت إقامة {name}. يستطيع المسؤول تمديدها في Homeframe.",
        "grant.denied": "حدّد المسؤول أن {name} لا يُمنح ذلك أبدًا، لذا لا يمكنني منحه.",
        "grant.notLimited": "{place} غير مقيّد، فلا شيء لمنحه.",
        "grant.failed": "لم أستطع منح ذلك.",
        "sensitive.locks": "الأقفال",
        "sensitive.doors": "الأبواب",
        "sensitive.garage": "المرآب",
        "sensitive.gate": "البوابة",
        "sensitive.alarm": "جهاز الإنذار",
        "sensitive.cameras": "الكاميرات",
        "sensitive.admin": "صفحات الإدارة",
    },
}

#: Languages the answers are said in besides English.
LANGUAGES = frozenset(WORDS) - {"en"}


class _Format(string.Formatter):
    """str.format, with `!c`: the value with a capital first letter."""

    def convert_field(self, value: Any, conversion: str | None) -> Any:
        if conversion == "c":
            text = str(value)
            return text[:1].upper() + text[1:]
        return super().convert_field(value, conversion)


_FORMAT = _Format()


def _value(value: Any, language: str) -> Any:
    if isinstance(value, Said):
        return value.said(language)
    if isinstance(value, (list, tuple)):
        parts = [str(_value(part, language)) for part in value]
        if len(parts) <= 1:
            return "".join(parts)
        if len(parts) == 2:
            return render("list.two", language, {"first": parts[0], "second": parts[1]})
        sep = WORDS.get(language, {}).get("list.sep") or WORDS["en"]["list.sep"]
        return render("list.many", language, {"rest": sep.join(parts[:-1]), "last": parts[-1]})
    return value


def render(key: str, language: str, values: dict[str, Any]) -> str:
    """The sentence `key` in `language` (a bare language, "ar"), with `values`
    put in; English, whole, when the language has no such sentence."""
    template = WORDS.get(language, {}).get(key)
    if template is None:
        language, template = "en", WORDS["en"][key]
    return _FORMAT.format(template, **{name: _value(value, language)
                                       for name, value in values.items()})


class Said(str):
    """An answer: reads as its English, and can be said in another language."""

    key: str
    values: dict[str, Any]

    def __new__(cls, key: str, /, **values: Any) -> Said:
        said = super().__new__(cls, render(key, "en", values))
        said.key = key
        said.values = values
        return said

    def said(self, language: str) -> str:
        return render(self.key, language, self.values)


def language_of(tag: str | None) -> str:
    """The language part of a tag ("ar-EG" → "ar"); "" for none."""
    return str(tag or "").strip().replace("_", "-").split("-")[0].casefold()


def in_language(speech: str | None, language: str | None) -> str | None:
    """`speech` said in `language` when it is a `Said`; a plain string (an
    answer not in `WORDS` yet) as it was. Always a plain `str` back."""
    if not speech:
        return speech
    if isinstance(speech, Said):
        return speech.said(language_of(language))
    return str(speech)
