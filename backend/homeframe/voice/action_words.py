"""Household actions' answers in the language they were asked in (#241).

voice/actions.py words its answers in English. Here an answer is said again
in Arabic, sentence by sentence, when the request was in Arabic (the voice
pipeline's language, sent by the integration) or, with no language sent, when
the screen that heard it or the house speaks Arabic. A sentence with no
Arabic form yet stays English, so a new English answer never breaks one.

Pure: English in, Arabic out, so every answer can be pinned in a test. The
Arabic is Modern Standard Arabic written by the project, waiting for a native
speaker's review (docs/TRANSLATING.md).
"""

from __future__ import annotations

import re
from collections.abc import Callable

#: Languages the answers are said in besides English.
LANGUAGES = frozenset({"ar"})

#: A view as voice/actions.py `VIEWS` says it, in Arabic.
_VIEWS_AR = {
    "the calendar": "التقويم",
    "today's calendar": "تقويم اليوم",
    "the weather": "الطقس",
    "the shopping list": "قائمة التسوق",
    "the cameras": "الكاميرات",
    "the photos": "الصور",
    "the morning brief": "موجز الصباح",
}

_TARGET = re.compile(r"^the (?P<label>.+) (?P<word>screen|tv)$", re.IGNORECASE)


def _target_ar(name: str) -> str:
    """A target's name as actions.py says it ("the kitchen screen", "the TV",
    "every screen", or a screen's own name), in Arabic."""
    said = name.strip()
    low = said.casefold()
    if low == "the tv":
        return "التلفاز"
    if low == "every screen":
        return "كل الشاشات"
    if match := _TARGET.match(said):
        word = "تلفاز" if match["word"].casefold() == "tv" else "شاشة"
        return f"{word} {match['label']}"
    return said


def _view_ar(view: str) -> str:
    return _VIEWS_AR.get(view.strip().casefold(), view)


Say = Callable[[re.Match[str]], str]


def _rule(pattern: str, say: Say) -> tuple[re.Pattern[str], Say]:
    return re.compile(pattern, re.IGNORECASE | re.DOTALL), say


#: Each English answer of voice/actions.py, and how it is said in Arabic.
_ARABIC = (
    _rule(r"Okay, the (?P<camera>.+) camera is on (?P<target>.+)\.",
          lambda m: f"حسنًا، كاميرا {m['camera']} على {_target_ar(m['target'])}."),
    _rule(r"Okay, (?P<target>.+) is clear\.",
          lambda m: f"حسنًا، أُزيل ما كان على {_target_ar(m['target'])}."),
    _rule(r"Okay, today's calendar is on (?P<target>.+)\.",
          lambda m: f"حسنًا، تقويم اليوم على {_target_ar(m['target'])}."),
    _rule(r"Okay, (?P<view>the [a-z ]+) (?:is|are) on (?P<target>.+)\.",
          lambda m: f"حسنًا، {_view_ar(m['view'])} على {_target_ar(m['target'])}."),
    _rule(r"(?P<target>.+) isn't connected right now\.",
          lambda m: f"{_target_ar(m['target'])} غير متصل الآن."),
    _rule(r"(?P<target>.+) can't show (?P<view>.+)\.",
          lambda m: f"لا يمكن عرض {_view_ar(m['view'])} على {_target_ar(m['target'])}."),
    _rule(r"(?P<view>.+) is turned off on (?P<target>.+)\.",
          lambda m: f"{_view_ar(m['view'])} متوقف على {_target_ar(m['target'])}."),
    _rule(r"(?P<view>.+) isn't set up on (?P<target>.+)\.",
          lambda m: f"{_view_ar(m['view'])} غير مُعدّ على {_target_ar(m['target'])}."),
    _rule(r"The TV is off\.", lambda m: "التلفاز مطفأ."),
    _rule(r"The TVs are off\.", lambda m: "أجهزة التلفاز مطفأة."),
    _rule(r"(?P<target>.+) is off\.", lambda m: f"{_target_ar(m['target'])} مطفأ."),
    _rule(r"(?P<target>.+) isn't a TV\.",
          lambda m: f"{_target_ar(m['target'])} ليس تلفازًا."),
    _rule(r"Which camera\?", lambda m: "أي كاميرا؟"),
    _rule(r"Which screen\?", lambda m: "أي شاشة؟"),
    _rule(r"Which TV\?", lambda m: "أي تلفاز؟"),
    _rule(r"I couldn't find a camera called (?P<x>.+)\.",
          lambda m: f"لم أجد كاميرا باسم {m['x']}."),
    _rule(r"I couldn't find a screen called (?P<x>.+)\.",
          lambda m: f"لم أجد شاشة باسم {m['x']}."),
    _rule(r"There are no screens yet\.", lambda m: "لا توجد شاشات بعد."),
    _rule(r"There's no TV in the (?P<x>.+)\.", lambda m: f"لا يوجد تلفاز في {m['x']}."),
    _rule(r"There's no screen in the (?P<x>.+)\.", lambda m: f"لا توجد شاشة في {m['x']}."),
    _rule(r"I couldn't do that right now\.", lambda m: "لم أستطع فعل ذلك الآن."),
    _rule(r"The shopping list is empty\.", lambda m: "قائمة التسوق فارغة."),
    _rule(r"I can show the calendar, the weather, the shopping list, the cameras, "
          r"the photos or the morning brief\.",
          lambda m: "يمكنني عرض التقويم أو الطقس أو قائمة التسوق أو الكاميرات أو الصور "
                    "أو موجز الصباح."),
    _rule(r"What should I add\?", lambda m: "ماذا أضيف؟"),
    _rule(r"Added (?P<item>.+) to the (?P<name>.+) list\.",
          lambda m: f"أضفت {m['item']} إلى قائمة {m['name']}."),
    _rule(r"I don't know who's asking\.", lambda m: "لا أعرف من يسأل."),
    _rule(r"I don't know anyone or any room called (?P<x>.+)\.",
          lambda m: f"لا أعرف أحدًا أو غرفة باسم {m['x']}."),
    _rule(r"(?P<name>.+)'s calendar is private\.", lambda m: f"تقويم {m['name']} خاص."),
    _rule(r"Nothing is on the calendar today\.", lambda m: "لا شيء في التقويم اليوم."),
    _rule(r"(?P<name>.+) has nothing on today\.", lambda m: f"ليس لدى {m['name']} شيء اليوم."),
)


def language_of(tag: str | None) -> str:
    """The language part of a tag ("ar-EG" → "ar"); "" for none."""
    return str(tag or "").strip().replace("_", "-").split("-")[0].casefold()


def in_language(speech: str | None, language: str | None) -> str | None:
    """`speech` said in `language` when it has that sentence; else as it was."""
    if not speech or language_of(language) not in LANGUAGES:
        return speech
    text = speech.strip()
    for pattern, say in _ARABIC:
        if match := pattern.fullmatch(text):
            return say(match)
    return speech
