"""What the server says of packages itself: the TV's line and the alerts.

The walls and phones say their lines from the frontend's catalogs
(frontend/src/i18n/*/screens.json, `packages.*`); a TV and an alert get
their words from here, already said in the house's (or the TV's) language.
English, German (informal "du", machine-drafted, waiting for a native
speaker as the rest of the German is), Arabic, Swedish (native, informal "du"),
and the lines a screen says in Japanese and Chinese (the rest of those stay
English); any other language gets English, as eink/words.py does for a word it
lacks.
"""

from __future__ import annotations

from homeframe.eink.words import digits, language

WORDS: dict[str, dict[str, str]] = {
    "en": {
        "today_one": "1 package today",
        "today_other": "{count} packages today",
        "delivered": "Delivered: {names}",
        "delivered_some_one": "1 delivered",
        "delivered_some_other": "{count} delivered",
        "joined": "{first} · {second}",
        "list": "{rest} and {last}",
        "porch": "A package is at the door",
        "alert_delivered_one": "Package delivered",
        "alert_delivered_other": "{count} packages delivered",
        "alert_still": "A package is still at the door",
        "reason_dusk": "It's getting dark. Time to bring it in.",
        "reason_rain": "It's raining. Time to bring it in.",
        "reason_while_one": "It's been there an hour.",
        "reason_while_other": "It's been there {hours} hours.",
        "brief_today_one": "A package comes today.",
        "brief_today_other": "{count} packages come today.",
        "brief_delivered": "Delivered: {names}.",
        "brief_porch": "A package is at the door.",
        "sender": "Packages",
    },
    "de": {
        "today_one": "Heute 1 Paket",
        "today_other": "Heute {count} Pakete",
        "delivered": "Zugestellt: {names}",
        "delivered_some_one": "1 zugestellt",
        "delivered_some_other": "{count} zugestellt",
        "joined": "{first} · {second}",
        "list": "{rest} und {last}",
        "porch": "Ein Paket liegt vor der Tür",
        "alert_delivered_one": "Paket zugestellt",
        "alert_delivered_other": "{count} Pakete zugestellt",
        "alert_still": "Das Paket liegt noch vor der Tür",
        "reason_dusk": "Es wird dunkel. Hol es rein.",
        "reason_rain": "Es regnet. Hol es rein.",
        "reason_while_one": "Es liegt seit einer Stunde da.",
        "reason_while_other": "Es liegt seit {hours} Stunden da.",
        "brief_today_one": "Heute kommt ein Paket.",
        "brief_today_other": "Heute kommen {count} Pakete.",
        "brief_delivered": "Zugestellt: {names}.",
        "brief_porch": "Ein Paket liegt vor der Tür.",
        "sender": "Pakete",
    },
    "ar": {
        "today_one": "طرد واحد اليوم",
        "today_two": "طردان اليوم",
        "today_other": "{count} طرود اليوم",
        "today_many": "{count} طردًا اليوم",
        "delivered": "سُلِّم: {names}",
        "delivered_some_one": "سُلِّم واحد",
        "delivered_some_two": "سُلِّم اثنان",
        "delivered_some_other": "سُلِّم {count}",
        "joined": "{first} · {second}",
        "list": "{rest} و{last}",
        "porch": "طرد عند الباب",
        "alert_delivered_one": "سُلِّم طرد",
        "alert_delivered_two": "سُلِّم طردان",
        "alert_delivered_other": "سُلِّم {count} طرود",
        "alert_delivered_many": "سُلِّم {count} طردًا",
        "alert_still": "الطرد لا يزال عند الباب",
        "reason_dusk": "بدأ الظلام. أدخِله الآن.",
        "reason_rain": "إنها تمطر. أدخِله الآن.",
        "reason_while_one": "إنه هناك منذ ساعة.",
        "reason_while_two": "إنه هناك منذ ساعتين.",
        "reason_while_other": "إنه هناك منذ {hours} ساعات.",
        "reason_while_many": "إنه هناك منذ {hours} ساعة.",
        "brief_today_one": "يصل طرد اليوم.",
        "brief_today_two": "يصل طردان اليوم.",
        "brief_today_other": "تصل {count} طرود اليوم.",
        "brief_today_many": "يصل {count} طردًا اليوم.",
        "brief_delivered": "سُلِّم: {names}.",
        "brief_porch": "طرد عند الباب.",
        "sender": "الطرود",
    },
    "sv": {
        "today_one": "1 paket i dag",
        "today_other": "{count} paket i dag",
        "delivered": "Levererat: {names}",
        "delivered_some_one": "1 levererat",
        "delivered_some_other": "{count} levererade",
        "joined": "{first} · {second}",
        "list": "{rest} och {last}",
        "porch": "Ett paket står vid dörren",
        "alert_delivered_one": "Paket levererat",
        "alert_delivered_other": "{count} paket levererade",
        "alert_still": "Ett paket står fortfarande vid dörren",
        "reason_dusk": "Det börjar bli mörkt. Dags att ta in det.",
        "reason_rain": "Det regnar. Dags att ta in det.",
        "reason_while_one": "Det har stått där i en timme.",
        "reason_while_other": "Det har stått där i {hours} timmar.",
        "brief_today_one": "Ett paket kommer i dag.",
        "brief_today_other": "{count} paket kommer i dag.",
        "brief_delivered": "Levererat: {names}.",
        "brief_porch": "Ett paket står vid dörren.",
        "sender": "Paket",
    },
    "ja": {
        "today_one": "今日の荷物：1個",
        "today_other": "今日の荷物：{count}個",
        "delivered": "配達済み：{names}",
        "delivered_some_one": "1個配達済み",
        "delivered_some_other": "{count}個配達済み",
        "joined": "{first} · {second}",
        "list": "{rest}、{last}",
        "porch": "玄関に荷物があります",
        "alert_delivered_one": "荷物が配達されました",
        "alert_delivered_other": "荷物が{count}個配達されました",
        "alert_still": "荷物がまだ玄関にあります",
        "reason_dusk": "暗くなってきました。中に入れましょう。",
        "reason_rain": "雨が降っています。中に入れましょう。",
        "reason_while_one": "1時間前から置かれています。",
        "reason_while_other": "{hours}時間前から置かれています。",
        "sender": "荷物",
    },
    "zh": {
        "today_one": "今天有 1 个包裹",
        "today_other": "今天有 {count} 个包裹",
        "delivered": "已送达：{names}",
        "delivered_some_one": "已送达 1 个",
        "delivered_some_other": "已送达 {count} 个",
        "joined": "{first} · {second}",
        "list": "{rest}、{last}",
        "porch": "有包裹在门口",
        "alert_delivered_one": "包裹已送达",
        "alert_delivered_other": "{count} 个包裹已送达",
        "alert_still": "包裹还在门口",
        "reason_dusk": "天快黑了。该拿进来了。",
        "reason_rain": "下雨了。该拿进来了。",
        "reason_while_one": "已经放了一个小时。",
        "reason_while_other": "已经放了 {hours} 个小时。",
        "sender": "包裹",
    },
    "zh-Hant": {
        "today_one": "今天有 1 個包裹",
        "today_other": "今天有 {count} 個包裹",
        "delivered": "已送達：{names}",
        "delivered_some_one": "已送達 1 個",
        "delivered_some_other": "已送達 {count} 個",
        "joined": "{first} · {second}",
        "list": "{rest}、{last}",
        "porch": "門口有包裹",
        "alert_delivered_one": "包裹已送達",
        "alert_delivered_other": "{count} 個包裹已送達",
        "alert_still": "包裹還在門口",
        "reason_dusk": "天快黑了。該拿進來了。",
        "reason_rain": "下雨了。該拿進來了。",
        "reason_while_one": "已經放了一個小時。",
        "reason_while_other": "已經放了 {hours} 個小時。",
        "sender": "包裹",
    },
}


def say(tag: str | None, key: str, **values: object) -> str:
    """A word in the tag's language (English for one it lacks), its numbers in
    its digits; names the household or a carrier wrote are put in as written."""
    table = WORDS.get(language(tag)) or WORDS["en"]
    text = table.get(key) or WORDS["en"][key]
    numbers = {k: digits(str(v), tag) for k, v in values.items() if isinstance(v, int)}
    text = digits(text, tag)
    return text.format(**{**{k: v for k, v in values.items() if not isinstance(v, int)}, **numbers})


def plural(tag: str | None, count: int) -> str:
    """The number's plural form: one or other; Arabic also two, and many (11 to 99)."""
    if count == 1:
        return "one"
    if language(tag) == "ar":
        if count == 2:
            return "two"
        if 11 <= count % 100 <= 99:
            return "many"
    return "other"


def counted(tag: str | None, key: str, count: int, **values: object) -> str:
    """`key_<form>` for the number (`plural`), else `key_other`."""
    table = WORDS.get(language(tag)) or WORDS["en"]
    form = f"{key}_{plural(tag, count)}"
    return say(tag, form if form in table else f"{key}_other", count=count, **values)


def names(tag: str | None, items: list[str]) -> str:
    """"UPS", "UPS and Amazon", "UPS, FedEx and Amazon"."""
    items = [i for i in items if i]
    if len(items) <= 1:
        return items[0] if items else ""
    sep = "، " if language(tag) == "ar" else ", "
    return say(tag, "list", rest=sep.join(items[:-1]), last=items[-1])


def line(tag: str | None, view: dict | None) -> str:
    """The one line a TV or an e-ink face says: the door first, then today's."""
    view = view or {}
    if not view.get("on"):
        return ""
    if view.get("porch"):
        return say(tag, "porch")
    today = view.get("today")
    delivered = list(view.get("delivered") or [])
    parts = []
    if isinstance(today, int) and today > 0:
        parts.append(counted(tag, "today", today))
    if delivered:
        parts.append(say(tag, "delivered", names=names(tag, delivered)))
    elif parts and view.get("delivered_count"):
        parts.append(counted(tag, "delivered_some", int(view["delivered_count"])))
    if len(parts) == 2:
        return say(tag, "joined", first=parts[0], second=parts[1])
    return parts[0] if parts else ""


def brief(tag: str | None, facts: dict | None) -> str:
    """The morning brief's sentence (brief/words.py `packages`)."""
    facts = facts or {}
    out = []
    if facts.get("porch"):
        out.append(say(tag, "brief_porch"))
    today = facts.get("today")
    if isinstance(today, int) and today > 0:
        out.append(counted(tag, "brief_today", today))
    if facts.get("delivered"):
        out.append(say(tag, "brief_delivered", names=names(tag, list(facts["delivered"]))))
    return " ".join(out)


def glyphs(tag: str | None) -> str:
    """Every character the packages line may need in the tag's language, for an
    ESP32 screen's font in a Chinese or Japanese house (esp/text.py)."""
    table = WORDS.get(language(tag), WORDS["en"])
    # An alert's and a phone's words are never on such a screen.
    shown = (text for key, text in table.items()
             if not key.startswith(("alert_", "reason_", "brief_", "sender")))
    return "".join(sorted({ch for text in shown for ch in text if ord(ch) > 0x7F}))
