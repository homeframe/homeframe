"""Household actions' answers in the language they were asked in (#241, #304).

voice/actions.py, voice/grant.py, voice/message.py, the scoped voice's song
answers (voice/scoped.py) and its refusals (permissions/voice.py) never write
an answer out: each is a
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
- `{name!l}`: the value in lower case ("the {room!l}"); other languages write
  `{room}`, a noun's capital being theirs.
- `{name!c}`: the value with a capital first letter, where a sentence starts
  with it in English. Other languages write `{name}` when they have no capitals.

Pure but for `request_language`: every answer can be pinned in a test. The
Arabic is Modern Standard Arabic written by the project, waiting for a native
speaker's review; the German is machine-drafted (informal "du"), waiting for
one too (docs/TRANSLATING.md). The Swedish is native Swedish (informal "du").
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
        # Said back when a grant by voice is given (voice/grant.py).
        "grant.doneUse": "Okay, {name} can use {place} for {duration}, until {time}.",
        "grant.doneCan": "Okay, {name} can {words} for {duration}, until {time}.",
        # Pausing a kid's internet by voice (#345, voice/internet.py).
        "internet.off": "Internet time isn't switched on.",
        "internet.notKnown": "Only a grown-up I recognize can pause the internet by voice.",
        "internet.noDevices": "{name} has no devices for internet time yet.",
        "internet.tooLong": ("By voice, a pause can last up to a day. Leave the time out to pause "
                             "it until you turn it back on."),
        "internet.failed": "I couldn't do that.",
        "internet.paused": "Okay, {name}'s internet is paused until you turn it back on.",
        "internet.pausedFor": "Okay, {name}'s internet is paused for {duration}, until {time}.",
        "internet.resumed": "Okay, {name}'s internet is back on.",
        "internet.resumedOver": ("Okay, {name}'s internet is no longer paused, but their internet "
                                 "time is over for today."),
        # A room's "Guest staying" switch by voice (#410, voice/guest_stay.py).
        "guestStay.off": "Guest staying isn't switched on.",
        "guestStay.which": "Which room is the guest staying in?",
        "guestStay.notFound": "I couldn't find a room called {room}.",
        "guestStay.notOffered": "The {room!l} doesn't have Guest staying. An admin can add it.",
        "guestStay.ownRoom": "This screen can switch Guest staying for its own room only.",
        "guestStay.tooLong": "A stay can be set for up to 30 days.",
        "guestStay.failed": "I couldn't do that.",
        "guestStay.started": ("Okay, guest staying in the {room!l} until {time}. "
                              "Nothing will turn its lights on by itself."),
        "guestStay.startedOpen": ("Okay, guest staying in the {room!l} until you turn it off. "
                                  "Nothing will turn its lights on by itself."),
        "guestStay.ended": "Okay, guest staying is off in the {room!l}.",
        "duration.hour": "{count} hour",
        "duration.hours": "{count} hours",
        "duration.minute": "{count} minute",
        "duration.minutes": "{count} minutes",
        "duration.both": "{hours} and {minutes}",
        # What a grant lets one do (permissions/service.py grant_words).
        "grantWords.cameras": "see the cameras",
        "grantWords.music": "control the music",
        "grantWords.media": "use the TV and music",
        "grantWords.climate": "change the heating and cooling",
        "grantWords.lists": "change the lists",
        "grantWords.calendars": "change the calendars",
        "grantWords.lights": "switch the lights",
        "grantWords.switches": "switch the switches",
        "grantWords.fans": "switch the fans",
        "grantWords.covers": "switch the covers",
        "grantWords.vacuums": "switch the vacuums",
        "grantWords.switch": "switch the {capability}",
        "grantWords.things": "use {names}",
        "grantWords.someThings": "use some things",
        # Messages by voice (voice/message.py, voice/message_words.py).
        "message.phone": "Okay, I'll send it to {who}'s phone.",
        "message.phones": "Okay, I'll send it to everyone's phones.",
        "message.tell": "Okay, I'll tell {who}.",
        "message.tell.phoneToo": "Okay, I'll tell {who}, on their phone too.",
        "message.tell.phonesToo": "Okay, I'll tell {who}, on their phones too.",
        "message.tell.whenHome": "Okay, I'll tell {who} when they're home.",
        "message.remind": "Okay, I'll remind {who}.",
        "message.remind.phoneToo": "Okay, I'll remind {who}, on their phone too.",
        "message.remind.phonesToo": "Okay, I'll remind {who}, on their phones too.",
        "message.remind.whenHome": "Okay, I'll remind {who} when they're home.",
        "message.ask": "Okay, I'll ask {who}.",
        "message.ask.phoneToo": "Okay, I'll ask {who}, on their phone too.",
        "message.ask.phonesToo": "Okay, I'll ask {who}, on their phones too.",
        "message.ask.whenHome": "Okay, I'll ask {who} when they're home.",
        "message.everyone": "everyone",
        "message.unknown": "I don't know anyone called {name}.",
        "message.whoFor": "Who is the message for?",
        "message.what": "What should I tell {who}?",
        "message.nobodyHome": "There's nobody else home to tell.",
        "message.failed": "I couldn't send that.",
        # A Kid or Guest screen's voice, refused (permissions/voice.py SPEECH).
        "refusal.kid": "That needs a grown-up.",
        "refusal.guest": "That's not available on this screen.",
        # A song to the queue from a scoped screen (voice/scoped.py queue_song).
        "song.which": "Which song?",
        "song.noRoom": "I don't know which room this is.",
        "song.noMusic": "There's no music in this room.",
        "song.notPlaying": "Nothing is playing here. Start the music first.",
        "song.notFound": "I couldn't find {song}.",
        "song.by": "{name} by {artist}",
        "song.added": "Added {song}.",
        "song.addedInLine": "Added {song}. It's {place}.",
        "song.queued": "Added {song} to the queue.",
        "song.unreachable": "I couldn't reach the music right now.",
        # A grant the permissions refuse (permissions/grants.py), spoken.
        "grant.refusedWith": "{reason}.",
        "grantRefused.passed": "That time has already passed",
        "grantRefused.max": "A grant can last at most {days} days",
        "grantRefused.maxSensitive": (
            "Access to a lock, the alarm or a garage door can last at most {days} days"),
        "grantRefused.kid": (
            "A Kid profile never gets locks, the alarm, garage doors, gates or doors, not even for "
            "a while"),
        "grantRefused.toWho": (
            "Locks, the alarm, garage doors, gates and doors can be given only to a person or a "
            "wall screen, not to a TV or the visitors"),
        "grantRefused.confirm": "Confirm access to a lock, the alarm or a garage door",
        "grantRefused.tooMany": "There are too many grants; revoke some first",
        # A guest's song the house says no to (music/guest.py).
        "guestRefused.single": "Guests can add songs one at a time",
        "guestRefused.limitOne": (
            "The queue already has {count} song from guests. Add another once one has played."),
        "guestRefused.limitMany": (
            "The queue already has {count} songs from guests. Add another once one has played."),
        "guestRefused.endOnly": "Guests can add songs to the end of the queue",
        "guestRefused.notNow": "Guests can add songs to the queue, not play them now",
        "guestRefused.playingRoom": "Guests can add songs to a room that is already playing",
        "guestRefused.nothingThere": "Nothing is playing there. Ask your host to start the music.",
        "guestRefused.notActive": "Music is not playing right now",
        # Where a guest's song landed ("3rd in line").
        "ordinal.st": "{n}st",
        "ordinal.nd": "{n}nd",
        "ordinal.rd": "{n}rd",
        "ordinal.th": "{n}th",
        "song.inLine": "{ordinal} in line",
        # The messages service's own refusals, as far as a voice says them.
        "message.noPhone": "{name} has no phone with Homeframe.",
        "message.noScreens": "{name} has no screens to show a message on.",
        "message.noScreensAnywhere": "There are no screens or phones to show a message on.",
        "message.phoneRoom": (
            "A message to a room shows on its screens: send it to a person for their phone."),
        "message.noRoom": "There is no room called {name} here.",
        "message.noPerson": "There is nobody called {name} here.",
        "message.theRoom": "the {room!l}",
        # The realtime assistant's refusals (voice/realtime/gate.py, session.py).
        "realtime.sensitive": "I can't do that by voice. Use the app or the screen.",
        "realtime.cannot": "I can't do that here.",
        "realtime.notFound": "I can't find that.",
        "realtime.cantDoIt": "That can't be done to it.",
        "realtime.failed": "That didn't work.",
        # A TV's alerts while another input is on (tv/other_input.py, #363): a ring of
        # Homeframe's own, and the admin's Try it.
        "tv_alert.door": "Someone is at {place}",
        "tv_alert.test": "Test: {words}",
        "tv_alert.try.title": "Homeframe test",
        "tv_alert.try.line": "This is how alerts reach you while {tv} shows another input.",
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
        "grant.doneUse": "حسنًا، يمكن لـ{name} استخدام {place} لمدة {duration}، حتى {time}.",
        "grant.doneCan": "حسنًا، يمكن لـ{name} {words} لمدة {duration}، حتى {time}.",
        "internet.off": "وقت الإنترنت غير مُفعّل.",
        "internet.notKnown": "لا يوقف الإنترنت بالصوت إلا شخص بالغ أتعرّف عليه.",
        "internet.noDevices": "ليس لدى {name} أجهزة لوقت الإنترنت بعد.",
        "internet.tooLong": ("بالصوت، يمكن أن يدوم الإيقاف المؤقت حتى يوم واحد. لا تذكر مدة "
                             "ليبقى متوقفًا حتى تعيد تشغيله."),
        "internet.failed": "لم أستطع فعل ذلك.",
        "internet.paused": "حسنًا، أُوقف إنترنت {name} مؤقتًا حتى تعيد تشغيله.",
        "internet.pausedFor": "حسنًا، أُوقف إنترنت {name} مؤقتًا لمدة {duration}، حتى {time}.",
        "internet.resumed": "حسنًا، عاد إنترنت {name}.",
        "internet.resumedOver": ("حسنًا، لم يعد إنترنت {name} متوقفًا مؤقتًا، لكن وقت الإنترنت "
                                 "لديه انتهى لهذا اليوم."),
        "guestStay.off": "ميزة «ضيف يبيت» غير مُفعّلة.",
        "guestStay.which": "في أي غرفة يبيت الضيف؟",
        "guestStay.notFound": "لم أجد غرفة باسم {room}.",
        "guestStay.notOffered": "لا تتوفر ميزة «ضيف يبيت» في {room}. يمكن للمسؤول إضافتها.",
        "guestStay.ownRoom": "هذه الشاشة تشغّل «ضيف يبيت» لغرفتها فقط.",
        "guestStay.tooLong": "يمكن ضبط الإقامة حتى 30 يومًا.",
        "guestStay.failed": "لم أستطع فعل ذلك.",
        "guestStay.started": ("حسنًا، ضيف يبيت في {room} حتى {time}. لن يُشعل شيء أضواءها "
                              "من تلقاء نفسه."),
        "guestStay.startedOpen": ("حسنًا، ضيف يبيت في {room} حتى تُطفئه. لن يُشعل شيء أضواءها "
                                  "من تلقاء نفسه."),
        "guestStay.ended": "حسنًا، أُطفئ «ضيف يبيت» في {room}.",
        "duration.hour": "{count} ساعة",
        "duration.hours": "{count} ساعات",
        "duration.minute": "{count} دقيقة",
        "duration.minutes": "{count} دقيقة",
        "duration.both": "{hours} و{minutes}",
        "grantWords.cameras": "رؤية الكاميرات",
        "grantWords.music": "التحكم في الموسيقى",
        "grantWords.media": "استخدام التلفاز والموسيقى",
        "grantWords.climate": "تغيير التدفئة والتبريد",
        "grantWords.lists": "تغيير القوائم",
        "grantWords.calendars": "تغيير التقاويم",
        "grantWords.lights": "التحكم في الأضواء",
        "grantWords.switches": "التحكم في المفاتيح",
        "grantWords.fans": "التحكم في المراوح",
        "grantWords.covers": "التحكم في الستائر",
        "grantWords.vacuums": "التحكم في المكانس الآلية",
        "grantWords.switch": "التحكم في {capability}",
        "grantWords.things": "استخدام {names}",
        "grantWords.someThings": "استخدام بعض الأشياء",
        "message.phone": "حسنًا، سأرسلها إلى هاتف {who}.",
        "message.phones": "حسنًا، سأرسلها إلى هواتف الجميع.",
        "message.tell": "حسنًا، سأخبر {who}.",
        "message.tell.phoneToo": "حسنًا، سأخبر {who}، على هاتفه أيضًا.",
        "message.tell.phonesToo": "حسنًا، سأخبر {who}، على هواتفهم أيضًا.",
        "message.tell.whenHome": "حسنًا، سأخبر {who} عند عودته إلى المنزل.",
        "message.remind": "حسنًا، سأذكّر {who}.",
        "message.remind.phoneToo": "حسنًا، سأذكّر {who}، على هاتفه أيضًا.",
        "message.remind.phonesToo": "حسنًا، سأذكّر {who}، على هواتفهم أيضًا.",
        "message.remind.whenHome": "حسنًا، سأذكّر {who} عند عودته إلى المنزل.",
        "message.ask": "حسنًا، سأسأل {who}.",
        "message.ask.phoneToo": "حسنًا، سأسأل {who}، على هاتفه أيضًا.",
        "message.ask.phonesToo": "حسنًا، سأسأل {who}، على هواتفهم أيضًا.",
        "message.ask.whenHome": "حسنًا، سأسأل {who} عند عودته إلى المنزل.",
        "message.everyone": "الجميع",
        "message.unknown": "لا أعرف أحدًا باسم {name}.",
        "message.whoFor": "لمن الرسالة؟",
        "message.what": "بماذا أخبر {who}؟",
        "message.nobodyHome": "لا يوجد أحد آخر في المنزل لأخبره.",
        "message.failed": "لم أستطع إرسال ذلك.",
        "refusal.kid": "هذا يحتاج إلى شخص بالغ.",
        "refusal.guest": "هذا غير متاح على هذه الشاشة.",
        "song.which": "أي أغنية؟",
        "song.noRoom": "لا أعرف أي غرفة هذه.",
        "song.noMusic": "لا توجد موسيقى في هذه الغرفة.",
        "song.notPlaying": "لا شيء يُشغَّل هنا. شغّل الموسيقى أولًا.",
        "song.notFound": "لم أجد {song}.",
        "song.by": "{name} لـ{artist}",
        "song.added": "أضفت {song}.",
        "song.addedInLine": "أضفت {song}. ({place})",
        "song.queued": "أضفت {song} إلى قائمة الانتظار.",
        "song.unreachable": "لم أستطع الوصول إلى الموسيقى الآن.",
        "grant.refusedWith": "{reason}.",
        "grantRefused.passed": "هذا الوقت قد مضى بالفعل",
        "grantRefused.max": "أقصى مدة للإذن {days} يومًا",
        "grantRefused.maxSensitive": (
            "أقصى مدة للوصول إلى قفل أو جهاز الإنذار أو باب المرآب {days} يومًا"),
        "grantRefused.kid": (
            "ملف الطفل لا يحصل أبدًا على الأقفال أو الإنذار أو أبواب المرآب أو البوابات أو الأبواب، "
            "ولو لوقت قصير"),
        "grantRefused.toWho": (
            "الأقفال والإنذار وأبواب المرآب والبوابات والأبواب تُمنح فقط لشخص أو لشاشة جدارية، لا "
            "لتلفاز ولا للزوار"),
        "grantRefused.confirm": "أكّد الوصول إلى قفل أو جهاز الإنذار أو باب المرآب",
        "grantRefused.tooMany": "عدد الأذونات كبير جدًا؛ ألغِ بعضها أولًا",
        "guestRefused.single": "يمكن للضيوف إضافة أغنية واحدة في كل مرة",
        "guestRefused.limitOne": (
            "في قائمة الانتظار {count} أغنية من الضيوف بالفعل. أضف أغنية أخرى بعد أن تُشغَّل واحدة."),
        "guestRefused.limitMany": (
            "في قائمة الانتظار {count} أغنية من الضيوف بالفعل. أضف أغنية أخرى بعد أن تُشغَّل واحدة."),
        "guestRefused.endOnly": "يمكن للضيوف إضافة الأغاني إلى نهاية قائمة الانتظار",
        "guestRefused.notNow": "يمكن للضيوف إضافة الأغاني إلى قائمة الانتظار، لا تشغيلها الآن",
        "guestRefused.playingRoom": "يمكن للضيوف إضافة الأغاني إلى غرفة تُشغَّل فيها الموسيقى بالفعل",
        "guestRefused.nothingThere": "لا شيء يُشغَّل هناك. اطلب من المضيف بدء الموسيقى.",
        "guestRefused.notActive": "الموسيقى غير مُشغَّلة الآن",
        "ordinal.st": "رقم {n}",
        "ordinal.nd": "رقم {n}",
        "ordinal.rd": "رقم {n}",
        "ordinal.th": "رقم {n}",
        "song.inLine": "{ordinal} في الانتظار",
        "message.noPhone": "{name} ليس لديه هاتف مرتبط بـ Homeframe.",
        "message.noScreens": "{name} ليس فيها شاشات لعرض رسالة.",
        "message.noScreensAnywhere": "لا توجد شاشات أو هواتف لعرض رسالة.",
        "message.phoneRoom": "الرسالة إلى غرفة تظهر على شاشاتها: أرسلها إلى شخص لتصل إلى هاتفه.",
        "message.noRoom": "لا توجد غرفة باسم {name} هنا.",
        "message.noPerson": "لا يوجد أحد باسم {name} هنا.",
        "message.theRoom": "{room}",
        "realtime.sensitive": "لا أستطيع فعل ذلك بالصوت. استخدم التطبيق أو الشاشة.",
        "realtime.cannot": "لا أستطيع فعل ذلك هنا.",
        "realtime.notFound": "لا أجد ذلك.",
        "realtime.cantDoIt": "لا يمكن فعل ذلك به.",
        "realtime.failed": "لم ينجح ذلك.",
        "tv_alert.door": "شخص ما عند {place}",
        "tv_alert.test": "تجربة: {words}",
        "tv_alert.try.title": "اختبار Homeframe",
        "tv_alert.try.line": "هكذا تصلك التنبيهات بينما يعرض {tv} مدخلًا آخر.",
    },
    # German, machine-drafted (informal "du"); native review welcome (docs/TRANSLATING.md).
    # A target is said as the subject ("der Fernseher") and a view as the object
    # ("den Kalender"), so the sentences are built around that.
    "de": {
        "target.every": "jeder Bildschirm",
        "target.tv": "der Fernseher",
        "target.room": "{kind} im Raum {room}",
        "target.kind.screen": "der Bildschirm",
        "target.kind.tv": "der Fernseher",
        "view.calendar": "den Kalender",
        "view.photos": "die Fotos",
        "view.brief": "die Morgenübersicht",
        "view.weather": "das Wetter",
        "view.cameras": "die Kameras",
        "view.shopping": "die Einkaufsliste",
        "screens.none": "Es gibt noch keine Bildschirme.",
        "screens.noTv": "Im Raum {room} gibt es keinen Fernseher.",
        "screens.noScreen": "Im Raum {room} gibt es keinen Bildschirm.",
        "screens.notFound": "Ich habe keinen Bildschirm namens {name} gefunden.",
        "which.tv": "Welcher Fernseher?",
        "which.screen": "Welcher Bildschirm?",
        "which.camera": "Welche Kamera?",
        "notNow": "Das konnte ich gerade nicht machen.",
        "notTv": "{target!c} ist kein Fernseher.",
        "off.target": "{target!c} ist aus.",
        "off.tv": "Der Fernseher ist aus.",
        "off.tvs": "Die Fernseher sind aus.",
        "notConnected": "{target!c} ist gerade nicht verbunden.",
        "camera.notFound": "Ich habe keine Kamera namens {name} gefunden.",
        "camera.on": "Okay, {target} zeigt jetzt die Kamera {camera}.",
        "show.what": ("Ich kann den Kalender, das Wetter, die Einkaufsliste, die Kameras, die "
                      "Fotos oder die Morgenübersicht anzeigen."),
        "show.cant": "{target!c} kann {view} nicht anzeigen.",
        "show.gapOff": "{target!c} hat {view} ausgeschaltet.",
        "show.gapMissing": "{target!c} hat {view} nicht eingerichtet.",
        "show.calendarToday": "Okay, {target} zeigt jetzt den Kalender von heute.",
        "show.doneOne": "Okay, {target} zeigt jetzt {view}.",
        "show.doneMany": "Okay, {target} zeigt jetzt {view}.",
        "shopping.empty": "Die Einkaufsliste ist leer.",
        "clear.done": "Okay, {target} ist jetzt frei.",
        "list.what": "Was soll ich hinzufügen?",
        "list.added": "Ich habe {item} zur Liste {name} hinzugefügt.",
        "who.unknown": "Ich weiß nicht, wer fragt.",
        "who.noOne": "Ich kenne niemanden und keinen Raum namens {name}.",
        "calendar.private": "Der Kalender von {name} ist privat.",
        "events.none": "Heute steht nichts im Kalender.",
        "events.noneFor": "{name} hat heute nichts vor.",
        "events.today": "Heute: {events}.",
        "events.todayFor": "{name} hat heute: {events}.",
        "event.allDay": "{title} ganztägig",
        "event.allDayFor": "{title} ganztägig für {who}",
        "event.at": "{title} um {time}",
        "event.atFor": "{title} um {time} für {who}",
        "events.more": "{count} weitere",
        "clock.hourAm": "{hour} Uhr vormittags",
        "clock.hourPm": "{hour} Uhr nachmittags",
        "clock.minuteAm": "{hour}:{minute} Uhr vormittags",
        "clock.minutePm": "{hour}:{minute} Uhr nachmittags",
        "list.two": "{first} und {second}",
        "list.many": "{rest} und {last}",
        "list.sep": ", ",
        "list.all": "{items}",
        "grant.notSetUp": "Die Berechtigungen sind nicht eingerichtet.",
        "grant.notKnown": "Nur ein Erwachsener, den ich erkenne, kann per Sprache Zugriff geben.",
        "grant.sensitive": ("{thing!c} kann ich nicht per Sprache freigeben. Ein Admin kann das "
                            "in den Berechtigungen von Homeframe freigeben, mit einer "
                            "Bestätigung."),
        "grant.what": ("Per Sprache kann ich das Licht, die Ventilatoren, die Jalousien, die "
                       "Heizung, den Fernseher, die Musik, die Listen oder die Kalender "
                       "freigeben."),
        "grant.howLong": "Für wie lange?",
        "grant.tooLong": ("Per Sprache kann ein Zugriff höchstens einen Tag dauern. Für länger "
                          "nutze die Seite „Berechtigungen“ in Homeframe."),
        "grant.whoUnknown": "Ich weiß nicht, wer {who} ist.",
        "grant.whoFor": "Für wen ist es?",
        "grant.already": "Das kannst du schon.",
        "grant.notNeeded": ("{name} braucht das nicht: Per Sprache bekommen nur Kinder oder "
                            "Gäste Zugriff."),
        "grant.stayEnded": ("Der Aufenthalt von {name} ist vorbei. Ein Admin kann ihn in "
                            "Homeframe verlängern."),
        "grant.denied": ("Ein Admin hat festgelegt, dass {name} das nie bekommen darf, also kann "
                         "ich es nicht freigeben."),
        "grant.notLimited": "{place!c} ist nicht eingeschränkt, es gibt also nichts freizugeben.",
        "grant.failed": "Das konnte ich nicht freigeben.",
        "sensitive.locks": "die Schlösser",
        "sensitive.doors": "die Türen",
        "sensitive.garage": "die Garage",
        "sensitive.gate": "das Tor",
        "sensitive.alarm": "die Alarmanlage",
        "sensitive.cameras": "die Kameras",
        "sensitive.admin": "die Admin-Seiten",
        "grant.doneUse": "Okay, {place} ist {duration} lang für {name} freigegeben, bis {time}.",
        "grant.doneCan": "Okay, {name} darf {duration} lang {words}, bis {time}.",
        "internet.off": "Die Internetzeit ist nicht eingeschaltet.",
        "internet.notKnown": ("Nur ein Erwachsener, den ich erkenne, kann das Internet per "
                              "Sprache pausieren."),
        "internet.noDevices": "{name} hat noch keine Geräte für die Internetzeit.",
        "internet.tooLong": ("Per Sprache kann eine Pause höchstens einen Tag dauern. Ohne Dauer "
                             "bleibt sie, bis du es wieder einschaltest."),
        "internet.failed": "Das konnte ich nicht.",
        "internet.paused": ("Okay, das Internet von {name} ist pausiert, bis du es wieder "
                            "einschaltest."),
        "internet.pausedFor": ("Okay, das Internet von {name} ist {duration} lang pausiert, "
                               "bis {time}."),
        "internet.resumed": "Okay, das Internet von {name} ist wieder an.",
        "internet.resumedOver": ("Okay, das Internet von {name} ist nicht mehr pausiert, aber die "
                                 "Internetzeit ist für heute vorbei."),
        "guestStay.off": "„Gast übernachtet“ ist nicht eingeschaltet.",
        "guestStay.which": "In welchem Raum übernachtet der Gast?",
        "guestStay.notFound": "Ich habe keinen Raum namens {room} gefunden.",
        "guestStay.notOffered": ("{room} hat „Gast übernachtet“ nicht. Ein Admin kann es "
                                 "hinzufügen."),
        "guestStay.ownRoom": ("Dieser Bildschirm schaltet „Gast übernachtet“ nur für seinen "
                              "eigenen Raum."),
        "guestStay.tooLong": "Ein Aufenthalt geht bis zu 30 Tage.",
        "guestStay.failed": "Das hat nicht geklappt.",
        "guestStay.started": ("Okay, Gast übernachtet in {room} bis {time}. Nichts schaltet dort "
                              "von selbst das Licht ein."),
        "guestStay.startedOpen": ("Okay, Gast übernachtet in {room}, bis du es ausschaltest. "
                                  "Nichts schaltet dort von selbst das Licht ein."),
        "guestStay.ended": "Okay, „Gast übernachtet“ ist in {room} aus.",
        "duration.hour": "{count} Stunde",
        "duration.hours": "{count} Stunden",
        "duration.minute": "{count} Minute",
        "duration.minutes": "{count} Minuten",
        "duration.both": "{hours} und {minutes}",
        "grantWords.cameras": "die Kameras sehen",
        "grantWords.music": "die Musik steuern",
        "grantWords.media": "den Fernseher und die Musik nutzen",
        "grantWords.climate": "die Heizung und Kühlung einstellen",
        "grantWords.lists": "die Listen ändern",
        "grantWords.calendars": "die Kalender ändern",
        "grantWords.lights": "das Licht schalten",
        "grantWords.switches": "die Schalter schalten",
        "grantWords.fans": "die Ventilatoren schalten",
        "grantWords.covers": "die Jalousien bedienen",
        "grantWords.vacuums": "die Saugroboter steuern",
        "grantWords.switch": "{capability} schalten",
        "grantWords.things": "{names} nutzen",
        "grantWords.someThings": "einige Dinge nutzen",
        "message.phone": "Okay, ich schicke es an das Handy von {who}.",
        "message.phones": "Okay, ich schicke es an alle Handys.",
        "message.tell": "Okay, ich sage es {who}.",
        "message.tell.phoneToo": "Okay, ich sage es {who}, auch auf dem Handy.",
        "message.tell.phonesToo": "Okay, ich sage es {who}, auch auf den Handys.",
        "message.tell.whenHome": "Okay, ich sage es {who}, sobald die Person zu Hause ist.",
        "message.remind": "Okay, ich schicke {who} eine Erinnerung.",
        "message.remind.phoneToo": "Okay, ich schicke {who} eine Erinnerung, auch auf das Handy.",
        "message.remind.phonesToo": "Okay, ich schicke {who} eine Erinnerung, auch auf die Handys.",
        "message.remind.whenHome": ("Okay, ich schicke {who} eine Erinnerung, sobald die Person "
                                    "zu Hause ist."),
        "message.ask": "Okay, ich stelle {who} die Frage.",
        "message.ask.phoneToo": "Okay, ich stelle {who} die Frage, auch auf dem Handy.",
        "message.ask.phonesToo": "Okay, ich stelle {who} die Frage, auch auf den Handys.",
        "message.ask.whenHome": "Okay, ich stelle {who} die Frage, sobald die Person zu Hause ist.",
        "message.everyone": "allen",
        "message.unknown": "Ich kenne niemanden namens {name}.",
        "message.whoFor": "Für wen ist die Nachricht?",
        "message.what": "Was soll ich {who} sagen?",
        "message.nobodyHome": "Es ist sonst niemand zu Hause, dem ich es sagen kann.",
        "message.failed": "Das konnte ich nicht senden.",
        "refusal.kid": "Dafür brauchst du einen Erwachsenen.",
        "refusal.guest": "Das ist auf diesem Bildschirm nicht verfügbar.",
        "song.which": "Welches Lied?",
        "song.noRoom": "Ich weiß nicht, welcher Raum das ist.",
        "song.noMusic": "In diesem Raum gibt es keine Musik.",
        "song.notPlaying": "Hier läuft gerade nichts. Starte zuerst die Musik.",
        "song.notFound": "Ich habe {song} nicht gefunden.",
        "song.by": "{name} von {artist}",
        "song.added": "Ich habe {song} hinzugefügt.",
        "song.addedInLine": "Ich habe {song} hinzugefügt. ({place})",
        "song.queued": "Ich habe {song} zur Warteschlange hinzugefügt.",
        "song.unreachable": "Ich konnte die Musik gerade nicht erreichen.",
        "grant.refusedWith": "{reason}.",
        "grantRefused.passed": "Diese Zeit ist schon vorbei",
        "grantRefused.max": "Ein Zugriff kann höchstens {days} Tage dauern",
        "grantRefused.maxSensitive": (
            "Zugriff auf ein Schloss, die Alarmanlage oder ein Garagentor kann höchstens {days} "
            "Tage dauern"),
        "grantRefused.kid": (
            "Ein Kinderprofil bekommt nie Schlösser, die Alarmanlage, Garagentore, "
            "Tore oder Türen, "
            "auch nicht für kurze Zeit"),
        "grantRefused.toWho": (
            "Schlösser, die Alarmanlage, Garagentore, Tore und Türen gibt es nur für eine Person "
            "oder einen Wandbildschirm, nicht für einen Fernseher oder die Besucher"),
        "grantRefused.confirm": (
            "Bestätige den Zugriff auf ein Schloss, die Alarmanlage oder ein Garagentor"),
        "grantRefused.tooMany": "Es gibt zu viele Freigaben; widerrufe zuerst ein paar",
        "guestRefused.single": "Gäste können Songs nur einzeln hinzufügen",
        "guestRefused.limitOne": (
            "In der Warteschlange ist schon {count} Song von Gästen. Füge einen weiteren hinzu, "
            "sobald einer gelaufen ist."),
        "guestRefused.limitMany": (
            "In der Warteschlange sind schon {count} Songs von Gästen. Füge einen weiteren hinzu, "
            "sobald einer gelaufen ist."),
        "guestRefused.endOnly": "Gäste können Songs ans Ende der Warteschlange stellen",
        "guestRefused.notNow": (
            "Gäste können Songs zur Warteschlange hinzufügen, aber nicht sofort abspielen"),
        "guestRefused.playingRoom": (
            "Gäste können Songs zu einem Raum hinzufügen, in dem schon Musik läuft"),
        "guestRefused.nothingThere": (
            "Dort läuft gerade nichts. Bitte den Gastgeber, die Musik zu starten."),
        "guestRefused.notActive": "Gerade läuft keine Musik",
        "ordinal.st": "Platz {n}",
        "ordinal.nd": "Platz {n}",
        "ordinal.rd": "Platz {n}",
        "ordinal.th": "Platz {n}",
        "song.inLine": "{ordinal} in der Warteschlange",
        "message.noPhone": "{name} hat kein Telefon mit Homeframe.",
        "message.noScreens": (
            "{name} hat keine Bildschirme, auf denen eine Nachricht erscheinen kann."),
        "message.noScreensAnywhere": (
            "Es gibt keine Bildschirme oder Telefone, auf denen eine Nachricht erscheinen kann."),
        "message.phoneRoom": (
            "Eine Nachricht an einen Raum erscheint auf dessen Bildschirmen: Schick sie an eine "
            "Person, damit sie aufs Telefon kommt."),
        "message.noRoom": "Hier gibt es keinen Raum namens {name}.",
        "message.noPerson": "Hier gibt es niemanden namens {name}.",
        "message.theRoom": "{room}",
        "realtime.sensitive": (
            "Das kann ich nicht per Sprache machen. Nimm die App oder den Bildschirm."),
        "realtime.cannot": "Das kann ich hier nicht tun.",
        "realtime.notFound": "Das finde ich nicht.",
        "realtime.cantDoIt": "Das lässt sich damit nicht machen.",
        "realtime.failed": "Das hat nicht geklappt.",
        "tv_alert.door": "{place}: Jemand ist da",
        "tv_alert.test": "Test: {words}",
        "tv_alert.try.title": "Homeframe-Test",
        "tv_alert.try.line": (
            "So erreichen dich Hinweise, während {tv} einen anderen Eingang zeigt."),
    },
    "sv": {
        # Native Swedish, informal "du".
        # The screens an answer is about.
        "target.every": "alla skärmar",
        "target.tv": "TV:n",
        "target.room": "{kind} i {room}",
        "target.kind.screen": "skärmen",
        "target.kind.tv": "TV:n",
        # What `show` puts on a screen (voice/actions.py VIEWS).
        "view.calendar": "kalendern",
        "view.photos": "fotona",
        "view.brief": "morgonöversikten",
        "view.weather": "vädret",
        "view.cameras": "kamerorna",
        "view.shopping": "inköpslistan",
        # Finding the screens.
        "screens.none": "Det finns inga skärmar än.",
        "screens.noTv": "Det finns ingen TV i {room}.",
        "screens.noScreen": "Det finns ingen skärm i {room}.",
        "screens.notFound": "Jag hittade ingen skärm som heter {name}.",
        "which.tv": "Vilken TV?",
        "which.screen": "Vilken skärm?",
        "which.camera": "Vilken kamera?",
        # Doing it.
        "notNow": "Jag kunde inte göra det nu.",
        "notTv": "{target!c} är inte en TV.",
        "off.target": "{target!c} är avstängd.",
        "off.tv": "TV:n är av.",
        "off.tvs": "TV-apparaterna är av.",
        "notConnected": "{target!c} är inte ansluten just nu.",
        "camera.notFound": "Jag hittade ingen kamera som heter {name}.",
        "camera.on": "Okej, kameran {camera} visas på {target}.",
        "show.what": (
            "Jag kan visa kalendern, vädret, inköpslistan, kamerorna, fotona eller "
            "morgonöversikten."),
        "show.cant": "{target!c} kan inte visa {view}.",
        "show.gapOff": "{view!c} är avstängd på {target}.",
        "show.gapMissing": "{view!c} är inte inställd på {target}.",
        "show.calendarToday": "Okej, dagens kalender visas på {target}.",
        "show.doneOne": "Okej, {view} visas på {target}.",
        "show.doneMany": "Okej, {view} visas på {target}.",
        "shopping.empty": "Inköpslistan är tom.",
        "clear.done": "Okej, allt på {target} är rensat.",
        "list.what": "Vad ska jag lägga till?",
        "list.added": "Jag lade till {item} i listan {name}.",
        # What's on.
        "who.unknown": "Jag vet inte vem som frågar.",
        "who.noOne": "Jag vet ingen person eller något rum som heter {name}.",
        "calendar.private": "{name}s kalender är privat.",
        "events.none": "Inget står i kalendern i dag.",
        "events.noneFor": "{name} har inget i dag.",
        "events.today": "I dag: {events}.",
        "events.todayFor": "{name} har {events} i dag.",
        "event.allDay": "{title} hela dagen",
        "event.allDayFor": "{title} hela dagen för {who}",
        "event.at": "{title} klockan {time}",
        "event.atFor": "{title} klockan {time} för {who}",
        "events.more": "{count} till",
        "clock.hourAm": "{hour} på morgonen",
        "clock.hourPm": "{hour} på kvällen",
        "clock.minuteAm": "{hour}:{minute} på morgonen",
        "clock.minutePm": "{hour}:{minute} på kvällen",
        # A list of things, said: "a och b", "a, b och c".
        "list.two": "{first} och {second}",
        "list.many": "{rest} och {last}",
        "list.sep": ", ",
        "list.all": "{items}",
        # Grants by voice (voice/grant.py).
        "grant.notSetUp": "Behörigheterna är inte inställda.",
        "grant.notKnown": "Bara en vuxen jag känner igen kan ge åtkomst med rösten.",
        "grant.sensitive": (
            "Jag kan inte ge {thing} med rösten. En administratör kan ge det i "
            "Homeframes behörigheter, med en bekräftelse."),
        "grant.what": (
            "Jag kan ge lamporna, fläktarna, persiennerna, värmen, TV:n, musiken, listorna "
            "eller kalendrarna med rösten."),
        "grant.howLong": "Hur länge?",
        "grant.tooLong": (
            "Med rösten kan åtkomst gälla i upp till ett dygn. För längre tid, använd "
            "Homeframes behörighetssida."),
        "grant.whoUnknown": "Jag vet inte vem {who} är.",
        "grant.whoFor": "Vem gäller det?",
        "grant.already": "Du kan redan göra det.",
        "grant.notNeeded": (
            "{name} behöver det inte: bara ett barn eller en gäst får åtkomst med rösten."),
        "grant.stayEnded": (
            "{name}s vistelse är slut. En administratör kan förlänga den i Homeframe."),
        "grant.denied": (
            "En administratör har ställt in att {name} aldrig får ha det, så jag kan inte ge det."),
        "grant.notLimited": "{place!c} är inte begränsad, så det finns inget att ge.",
        "grant.failed": "Jag kunde inte ge det.",
        # What is never given by voice (voice/grant_words.py SENSITIVE).
        "sensitive.locks": "låsen",
        "sensitive.doors": "dörrarna",
        "sensitive.garage": "garaget",
        "sensitive.gate": "grinden",
        "sensitive.alarm": "larmet",
        "sensitive.cameras": "kamerorna",
        "sensitive.admin": "admin-sidorna",
        # Said back when a grant by voice is given (voice/grant.py).
        "grant.doneUse": "Okej, {name} får använda {place} i {duration}, till {time}.",
        "grant.doneCan": "Okej, {name} får {words} i {duration}, till {time}.",
        # Pausing a kid's internet by voice (#345, voice/internet.py).
        "internet.off": "Internettiden är inte påslagen.",
        "internet.notKnown": "Bara en vuxen jag känner igen kan pausa internet med rösten.",
        "internet.noDevices": "{name} har inga enheter för internettid än.",
        "internet.tooLong": (
            "Med rösten kan en paus vara högst ett dygn. Lämna tiden tom för att "
            "pausa tills du sätter på det igen."
        ),
        "internet.failed": "Jag kunde inte göra det.",
        "internet.paused": "Okej, {name}s internet är pausat tills du sätter på det igen.",
        "internet.pausedFor": "Okej, {name}s internet är pausat i {duration}, till {time}.",
        "internet.resumed": "Okej, {name}s internet är tillbaka.",
        "internet.resumedOver": (
            "Okej, {name}s internet är inte längre pausat, men deras internettid är "
            "slut för i dag."
        ),
        "guestStay.off": "Gäst sover över är inte påslaget.",
        "guestStay.which": "Vilket rum sover gästen i?",
        "guestStay.notFound": "Jag hittade inget rum som heter {room}.",
        "guestStay.notOffered": "{room} har inte Gäst sover över. En admin kan lägga till det.",
        "guestStay.ownRoom": ("Den här skärmen slår bara på Gäst sover över för sitt eget "
                              "rum."),
        "guestStay.tooLong": "En vistelse kan vara upp till 30 dagar.",
        "guestStay.failed": "Det gick inte.",
        "guestStay.started": ("Okej, gäst sover över i {room} till {time}. Inget tänder lamporna "
                              "där av sig självt."),
        "guestStay.startedOpen": ("Okej, gäst sover över i {room} tills du stänger av det. Inget "
                                  "tänder lamporna där av sig självt."),
        "guestStay.ended": "Okej, gäst sover över är avstängt i {room}.",
        "duration.hour": "{count} timme",
        "duration.hours": "{count} timmar",
        "duration.minute": "{count} minut",
        "duration.minutes": "{count} minuter",
        "duration.both": "{hours} och {minutes}",
        # What a grant lets one do (permissions/service.py grant_words).
        "grantWords.cameras": "se kamerorna",
        "grantWords.music": "styra musiken",
        "grantWords.media": "använda TV:n och musiken",
        "grantWords.climate": "ändra värmen och kylan",
        "grantWords.lists": "ändra listorna",
        "grantWords.calendars": "ändra kalendrarna",
        "grantWords.lights": "styra lamporna",
        "grantWords.switches": "styra strömbrytarna",
        "grantWords.fans": "styra fläktarna",
        "grantWords.covers": "styra persiennerna",
        "grantWords.vacuums": "styra dammsugarna",
        "grantWords.switch": "styra {capability}",
        "grantWords.things": "använda {names}",
        "grantWords.someThings": "använda några saker",
        # Messages by voice (voice/message.py, voice/message_words.py).
        "message.phone": "Okej, jag skickar det till {who}s telefon.",
        "message.phones": "Okej, jag skickar det till allas telefoner.",
        "message.tell": "Okej, jag säger till {who}.",
        "message.tell.phoneToo": "Okej, jag säger till {who}, även i deras telefon.",
        "message.tell.phonesToo": "Okej, jag säger till {who}, även i deras telefoner.",
        "message.tell.whenHome": "Okej, jag säger till {who} när de är hemma.",
        "message.remind": "Okej, jag påminner {who}.",
        "message.remind.phoneToo": "Okej, jag påminner {who}, även i deras telefon.",
        "message.remind.phonesToo": "Okej, jag påminner {who}, även i deras telefoner.",
        "message.remind.whenHome": "Okej, jag påminner {who} när de är hemma.",
        "message.ask": "Okej, jag frågar {who}.",
        "message.ask.phoneToo": "Okej, jag frågar {who}, även i deras telefon.",
        "message.ask.phonesToo": "Okej, jag frågar {who}, även i deras telefoner.",
        "message.ask.whenHome": "Okej, jag frågar {who} när de är hemma.",
        "message.everyone": "alla",
        "message.unknown": "Jag vet ingen som heter {name}.",
        "message.whoFor": "Vem är meddelandet till?",
        "message.what": "Vad ska jag säga till {who}?",
        "message.nobodyHome": "Det finns ingen annan hemma att säga till.",
        "message.failed": "Jag kunde inte skicka det.",
        # A Kid or Guest screen's voice, refused (permissions/voice.py SPEECH).
        "refusal.kid": "Det behövs en vuxen.",
        "refusal.guest": "Det är inte tillgängligt på den här skärmen.",
        # A song to the queue from a scoped screen (voice/scoped.py queue_song).
        "song.which": "Vilken låt?",
        "song.noRoom": "Jag vet inte vilket rum det här är.",
        "song.noMusic": "Det finns ingen musik i det här rummet.",
        "song.notPlaying": "Inget spelas här. Starta musiken först.",
        "song.notFound": "Jag hittade inte {song}.",
        "song.by": "{name} med {artist}",
        "song.added": "Jag lade till {song}.",
        "song.addedInLine": "Jag lade till {song}. Den är {place}.",
        "song.queued": "Jag lade till {song} i kön.",
        "song.unreachable": "Jag kunde inte nå musiken just nu.",
        # A grant the permissions refuse (permissions/grants.py), spoken.
        "grant.refusedWith": "{reason}.",
        "grantRefused.passed": "Den tiden har redan passerat",
        "grantRefused.max": "En behörighet kan gälla i högst {days} dagar",
        "grantRefused.maxSensitive": (
            "Åtkomst till ett lås, larmet eller en garageport kan gälla i högst {days} dagar"),
        "grantRefused.kid": (
            "En barnprofil får aldrig lås, larmet, garageportar, grindar eller dörrar, inte ens "
            "en kort stund"),
        "grantRefused.toWho": (
            "Lås, larmet, garageportar, grindar och dörrar kan bara ges till en person eller en "
            "väggskärm, inte till en TV eller besökare"),
        "grantRefused.confirm": "Bekräfta åtkomst till ett lås, larmet eller en garageport",
        "grantRefused.tooMany": "Det finns för många behörigheter; återkalla några först",
        # A guest's song the house says no to (music/guest.py).
        "guestRefused.single": "Gäster kan lägga till låtar en åt gången",
        "guestRefused.limitOne": (
            "Kön har redan {count} låt från gäster. Lägg till en till när en har spelats."),
        "guestRefused.limitMany": (
            "Kön har redan {count} låtar från gäster. Lägg till en till när en har spelats."),
        "guestRefused.endOnly": "Gäster kan lägga till låtar sist i kön",
        "guestRefused.notNow": "Gäster kan lägga till låtar i kön, inte spela dem direkt",
        "guestRefused.playingRoom": "Gäster kan lägga till låtar i ett rum som redan spelar",
        "guestRefused.nothingThere": "Inget spelas där. Be värden starta musiken.",
        "guestRefused.notActive": "Ingen musik spelas just nu",
        # Where a guest's song landed ("3:e i kön").
        "ordinal.st": "{n}:a",
        "ordinal.nd": "{n}:a",
        "ordinal.rd": "{n}:e",
        "ordinal.th": "{n}:e",
        "song.inLine": "{ordinal} i kön",
        # The messages service's own refusals, as far as a voice says them.
        "message.noPhone": "{name} har ingen telefon med Homeframe.",
        "message.noScreens": "{name} har inga skärmar att visa ett meddelande på.",
        "message.noScreensAnywhere": (
            "Det finns inga skärmar eller telefoner att visa ett meddelande på."),
        "message.phoneRoom": (
            "Ett meddelande till ett rum visas på rummets skärmar: skicka det till en person "
            "för att nå deras telefon."),
        "message.noRoom": "Det finns inget rum som heter {name} här.",
        "message.noPerson": "Det finns ingen som heter {name} här.",
        "message.theRoom": "rummet {room!l}",
        # The realtime assistant's refusals (voice/realtime/gate.py, session.py).
        "realtime.sensitive": ("Jag kan inte göra det med rösten. Använd appen eller skärmen."),
        "realtime.cannot": "Jag kan inte göra det här.",
        "realtime.notFound": "Jag hittar inte det.",
        "realtime.cantDoIt": "Det går inte att göra mot det.",
        "realtime.failed": "Det gick inte.",
        # A TV's alerts while another input is on (tv/other_input.py, #363).
        "tv_alert.door": "Någon är vid {place}",
        "tv_alert.test": "Test: {words}",
        "tv_alert.try.title": "Homeframe-test",
        "tv_alert.try.line": (
            "Så här når aviseringar dig medan {tv} visar en annan ingång."),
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
        if conversion == "l":
            return str(value).lower()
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

    def __reduce__(self) -> tuple[Any, ...]:
        # A copy (copy.deepcopy, a dataclass's asdict) is the same answer.
        return (_said_again, (self.key, self.values))


def _said_again(key: str, values: dict[str, Any]) -> Said:
    return Said(key, **values)


def said_of(exc: BaseException) -> str:
    """A refusal's words: its `Said` when it was raised with one (said again in
    the request's language), else its text as it is."""
    first = exc.args[0] if exc.args else ""
    return first if isinstance(first, Said) else str(exc)


def ordinal_said(n: int) -> Said:
    """"3rd" (`ordinal.*`): English picks its ending here, others one form."""
    if 10 <= n % 100 <= 20:
        key = "th"
    else:
        key = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return Said(f"ordinal.{key}", n=n)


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


def request_language(ctx: Any, body: dict[str, Any]) -> str:
    """The language to answer a voice request in: the voice pipeline's, when
    the integration sent it (`language`); else that of the screen that heard
    it, else the house's. "" when none can be told (English)."""
    said = language_of(body.get("language"))
    if said:
        return said
    try:
        from homeframe.core.locale import house_locale
        from homeframe.voice.scoped import scoped_voice_of

        try:
            heard = scoped_voice_of(ctx)._panel_for(body)  # noqa: SLF001
        except Exception:  # noqa: BLE001 - a satellite that is no screen
            heard = None
        panels = ctx.panels.list() if heard else []
        panel = next((p for p in panels if p.id == heard), None)
        return language_of(house_locale(ctx.appearance.get(),
                                        screen=getattr(panel, "locale", None)))
    except Exception:  # noqa: BLE001 - an answer is never lost for want of a language
        return ""
