"""What Homeframe itself says on somebody's phone, in their language (#400).

A notification's own words: its title and its buttons, the doorbell's line,
why a quick reply was not said at the door, a missed call, a warranty, and
what the household's Telegram or Signal number answers. Said in the language
that person chose for their account, else the house's (`language_of`), and in
English for a language with no words here, as eink/words.py does.

What the household wrote (a message, a quick reply, a name) goes in as it is.

The German ("du"), the Arabic, the Japanese and the Chinese are drafted by the
project, waiting for a native speaker's review (docs/TRANSLATING.md); the
Swedish is informal "du".
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from homeframe.core.logging import get_logger
from homeframe.eink.words import clock, day_and_date, digits, is_rtl, language

log = get_logger(__name__)

WORDS: dict[str, dict[str, str]] = {
    "en": {
        "from": "From {name}",
        "for_you": "A message for you",
        "got_it": "Got it",
        "doorbell": "Doorbell",
        "door": "Someone is at {place}.",
        "the_door": "the door",
        "not_said_over": "That ring is over. Nothing was said at the door.",
        "not_said_too_soon": "Another reply was just said at the door. Try again in a moment.",
        "not_said_not_allowed": "You can't reply at the door. Nothing was said there.",
        "not_said": "The speaker at the door didn't take it. Nothing was said there.",
        "missed_call": "Missed call from {name}.",
        "dinner": "Dinner's ready.",
        "records": "Household records",
        "console_time": "Console time",
        "internet_time": "Internet time",
        "warranty_today": "The warranty on {name} ends today.",
        "warranty_tomorrow": "The warranty on {name} ends tomorrow, {date}.",
        "warranty_days": "The warranty on {name} ends in {days} days, on {date}.",
        "chat_welcome_telegram": (
            "This is a household's own Homeframe bot. To send things to it, ask for a "
            "link code in Homeframe, then send /start and the code here."),
        "chat_welcome_signal": (
            "This is a household's own Homeframe number. To send things to it, ask for a "
            "link code in Homeframe, then send the code here."),
        "chat_linked": (
            "Linked as {name}. Photos, PDFs, links and messages you send here go to the "
            "household inbox. Send /stop to unlink."),
        "chat_wrong_code": (
            "That code didn't work. Codes work once, for 15 minutes. Ask for a new one."),
        "chat_too_many_tries": "Too many tries. Wait an hour, then ask for a new code.",
        "chat_unlinked": "Unlinked. This chat no longer sends to the household inbox.",
        "chat_added": "Got it. It's in the household inbox.",
        "chat_added_reading": (
            "Got it. It's in the household inbox and being read. Nothing is added "
            "until someone approves it."),
        "chat_slow_down": "That's a lot at once. Try again in a while.",
        "chat_what": "Send a photo, a PDF, a link or a message.",
        "chat_too_big": "That file is larger than 20 MB.",
        "chat_only": "Only a photo or a PDF can go to the household inbox.",
        "chat_no_file": "{service} didn't hand over that file. Try sending it again.",
    },
    "de": {
        "from": "Von {name}",
        "for_you": "Eine Nachricht für dich",
        "got_it": "Verstanden",
        "doorbell": "Türklingel",
        "door": "{place}: Jemand ist da.",
        "the_door": "Tür",
        "not_said_over": "Dieses Klingeln ist vorbei. An der Tür wurde nichts gesagt.",
        "not_said_too_soon": (
            "An der Tür wurde gerade schon geantwortet. Versuch es gleich noch einmal."),
        "not_said_not_allowed": (
            "Du darfst an der Tür nicht antworten. Dort wurde nichts gesagt."),
        "not_said": (
            "Der Lautsprecher an der Tür hat es nicht angenommen. Dort wurde nichts gesagt."),
        "missed_call": "Verpasster Anruf von {name}.",
        "dinner": "Essen ist fertig.",
        "records": "Haushaltsunterlagen",
        "console_time": "Spielzeit",
        "internet_time": "Internetzeit",
        "warranty_today": "Die Garantie endet heute: {name}.",
        "warranty_tomorrow": "Die Garantie endet morgen, am {date}: {name}.",
        "warranty_days": "Die Garantie endet in {days} Tagen, am {date}: {name}.",
        "chat_welcome_telegram": (
            "Das ist der eigene Homeframe-Bot eines Haushalts. Um ihm etwas zu schicken, hol "
            "dir in Homeframe einen Code und schick dann /start und den Code hierher."),
        "chat_welcome_signal": (
            "Das ist die eigene Homeframe-Nummer eines Haushalts. Um ihr etwas zu schicken, "
            "hol dir in Homeframe einen Code und schick ihn dann hierher."),
        "chat_linked": (
            "Verknüpft als {name}. Fotos, PDFs, Links und Nachrichten, die du hierher "
            "schickst, landen im Posteingang "
            "des Haushalts. Mit /stop hebst du die Verknüpfung auf."),
        "chat_wrong_code": (
            "Der Code hat nicht funktioniert. Ein Code gilt einmal, 15 Minuten lang. Hol dir "
            "einen neuen."),
        "chat_too_many_tries": (
            "Zu viele Versuche. Warte eine Stunde und hol dir dann einen neuen Code."),
        "chat_unlinked": (
            "Verknüpfung aufgehoben. Dieser Chat schickt nichts mehr an den "
            "Posteingang des Haushalts."),
        "chat_added": "Alles klar. Es ist im Posteingang des Haushalts.",
        "chat_added_reading": (
            "Alles klar. Es ist im Posteingang des Haushalts und wird gelesen. "
            "Eingetragen wird erst etwas, wenn jemand zustimmt."),
        "chat_slow_down": "Das war viel auf einmal. Versuch es später noch einmal.",
        "chat_what": "Schick ein Foto, ein PDF, einen Link oder eine Nachricht.",
        "chat_too_big": "Die Datei ist größer als 20 MB.",
        "chat_only": "In den Posteingang des Haushalts kommen nur Fotos und PDFs.",
        "chat_no_file": (
            "{service} hat die Datei nicht herausgegeben. Schick sie noch einmal."),
    },
    "ar": {
        "from": "من {name}",
        "for_you": "رسالة لك",
        "got_it": "فهمت",
        "doorbell": "جرس الباب",
        "door": "شخص ما عند {place}.",
        "the_door": "الباب",
        "not_said_over": "انتهى ذلك الرنين. لم يُقَل شيء عند الباب.",
        "not_said_too_soon": "قيل رد آخر عند الباب للتو. أعد المحاولة بعد لحظات.",
        "not_said_not_allowed": "لا يمكنك الرد عند الباب. لم يُقَل شيء هناك.",
        "not_said": "لم يستجب مكبر الصوت عند الباب. لم يُقَل شيء هناك.",
        "missed_call": "مكالمة فائتة من {name}.",
        "dinner": "العشاء جاهز.",
        "records": "سجلات المنزل",
        "console_time": "وقت اللعب",
        "internet_time": "وقت الإنترنت",
        "warranty_today": "ينتهي الضمان اليوم: {name}.",
        "warranty_tomorrow": "ينتهي الضمان غدًا، {date}: {name}.",
        "warranty_days_two": "ينتهي الضمان بعد يومين، في {date}: {name}.",
        "warranty_days": "ينتهي الضمان بعد {days} أيام، في {date}: {name}.",
        "warranty_days_many": "ينتهي الضمان بعد {days} يومًا، في {date}: {name}.",
        "chat_welcome_telegram": (
            "هذا بوت Homeframe خاص بأسرة. لإرسال شيء إليه، اطلب رمز ربط في Homeframe، "
            "ثم أرسل /start والرمز هنا."),
        "chat_welcome_signal": (
            "هذا رقم Homeframe خاص بأسرة. لإرسال شيء إليه، اطلب رمز ربط في Homeframe، "
            "ثم أرسل الرمز هنا."),
        "chat_linked": (
            "تم الربط باسم {name}. ما ترسله هنا من صور وملفات PDF وروابط ورسائل يصل إلى "
            "صندوق البيت. أرسل /stop لإلغاء الربط."),
        "chat_wrong_code": (
            "لم ينجح هذا الرمز. يعمل الرمز مرة واحدة، لمدة 15 دقيقة. اطلب رمزًا جديدًا."),
        "chat_too_many_tries": "محاولات كثيرة. انتظر ساعة، ثم اطلب رمزًا جديدًا.",
        "chat_unlinked": "أُلغي الربط. لم تعد هذه المحادثة ترسل إلى صندوق البيت.",
        "chat_added": "تم. أصبح في صندوق البيت.",
        "chat_added_reading": (
            "تم. أصبح في صندوق البيت وتجري قراءته. لا يُضاف شيء حتى يوافق أحدهم."),
        "chat_slow_down": "هذا كثير دفعة واحدة. أعد المحاولة بعد قليل.",
        "chat_what": "أرسل صورة أو ملف PDF أو رابطًا أو رسالة.",
        "chat_too_big": "هذا الملف أكبر من 20 ميغابايت.",
        "chat_only": "لا يقبل صندوق البيت سوى الصور وملفات PDF.",
        "chat_no_file": "لم يسلّم {service} هذا الملف. أعد إرساله.",
    },
    "sv": {
        "from": "Från {name}",
        "for_you": "Ett meddelande till dig",
        "got_it": "Uppfattat",
        "doorbell": "Dörrklocka",
        "door": "Någon är vid {place}.",
        "the_door": "dörren",
        "not_said_over": "Den ringningen är över. Inget sades vid dörren.",
        "not_said_too_soon": "Ett annat svar sades nyss vid dörren. Försök igen om en stund.",
        "not_said_not_allowed": "Du kan inte svara vid dörren. Inget sades där.",
        "not_said": "Högtalaren vid dörren tog inte emot det. Inget sades där.",
        "missed_call": "Missat samtal från {name}.",
        "dinner": "Middagen är klar.",
        "records": "Hemmets papper",
        "console_time": "Speltid",
        "internet_time": "Internettid",
        "warranty_today": "Garantin går ut i dag: {name}.",
        "warranty_tomorrow": "Garantin går ut i morgon, {date}: {name}.",
        "warranty_days": "Garantin går ut om {days} dagar, {date}: {name}.",
        "chat_welcome_telegram": (
            "Det här är ett hushålls egen Homeframe-bot. Hämta en länkkod i Homeframe och "
            "skicka sedan /start och koden hit för att kunna skicka saker till den."),
        "chat_welcome_signal": (
            "Det här är ett hushålls eget Homeframe-nummer. Hämta en länkkod i Homeframe och "
            "skicka sedan koden hit för att kunna skicka saker till det."),
        "chat_linked": (
            "Länkad som {name}. Foton, PDF:er, länkar och meddelanden du skickar hit hamnar i "
            "hushållets inkorg. Skicka /stop för att ta bort länken."),
        "chat_wrong_code": (
            "Koden fungerade inte. En kod gäller en gång, i 15 minuter. Hämta en ny."),
        "chat_too_many_tries": "För många försök. Vänta en timme och hämta sedan en ny kod.",
        "chat_unlinked": (
            "Länken är borttagen. Den här chatten skickar inte längre till hushållets inkorg."),
        "chat_added": "Klart. Det ligger i hushållets inkorg.",
        "chat_added_reading": (
            "Klart. Det ligger i hushållets inkorg och läses nu. Inget läggs till förrän "
            "någon godkänner det."),
        "chat_slow_down": "Det var mycket på en gång. Försök igen om en stund.",
        "chat_what": "Skicka ett foto, en PDF, en länk eller ett meddelande.",
        "chat_too_big": "Filen är större än 20 MB.",
        "chat_only": "Bara foton och PDF:er kan läggas i hushållets inkorg.",
        "chat_no_file": "{service} lämnade inte över filen. Skicka den igen.",
    },
    "ja": {
        "from": "{name}から",
        "for_you": "メッセージがあります",
        "got_it": "了解",
        "doorbell": "チャイム",
        "door": "{place}にどなたかいます。",
        "the_door": "玄関",
        "not_said_over": "その呼び出しは終了しました。玄関では何も流れていません。",
        "not_said_too_soon": "別の返事が流れたばかりです。少し待ってからもう一度お試しください。",
        "not_said_not_allowed": "玄関への返事は許可されていません。何も流れていません。",
        "not_said": "玄関のスピーカーが応答しませんでした。何も流れていません。",
        "missed_call": "{name}からの不在着信。",
        "dinner": "夕食の準備ができました。",
        "records": "家の記録",
        "console_time": "ゲームの時間",
        "internet_time": "インターネットの時間",
        "warranty_today": "保証は今日までです：{name}。",
        "warranty_tomorrow": "保証は明日（{date}）までです：{name}。",
        "warranty_days": "保証はあと{days}日、{date}までです：{name}。",
        "chat_welcome_telegram": (
            "これはある家庭専用のHomeframeボットです。送るには、Homeframeでリンクコードを"
            "取得し、/startとコードをここに送ってください。"),
        "chat_welcome_signal": (
            "これはある家庭専用のHomeframeの番号です。送るには、Homeframeでリンクコードを"
            "取得し、コードをここに送ってください。"),
        "chat_linked": (
            "{name}としてリンクしました。ここに送った写真、PDF、リンク、メッセージは家庭の"
            "受信箱に入ります。解除するには/stopと送ってください。"),
        "chat_wrong_code": (
            "そのコードは使えませんでした。コードは15分間、1回だけ有効です。新しいコードを"
            "取得してください。"),
        "chat_too_many_tries": (
            "試行回数が多すぎます。1時間待ってから新しいコードを取得してください。"),
        "chat_unlinked": "リンクを解除しました。このチャットから家庭の受信箱には届きません。",
        "chat_added": "受け取りました。家庭の受信箱に入りました。",
        "chat_added_reading": (
            "受け取りました。家庭の受信箱に入り、読み取り中です。誰かが承認するまで何も追加"
            "されません。"),
        "chat_slow_down": "一度に多すぎます。しばらくしてからお試しください。",
        "chat_what": "写真、PDF、リンク、メッセージのいずれかを送ってください。",
        "chat_too_big": "そのファイルは20 MBを超えています。",
        "chat_only": "家庭の受信箱に入れられるのは写真とPDFだけです。",
        "chat_no_file": "{service}からファイルを受け取れませんでした。もう一度送ってください。",
    },
    "zh": {
        "from": "来自{name}",
        "for_you": "有一条给你的消息",
        "got_it": "知道了",
        "doorbell": "门铃",
        "door": "{place}有人。",
        "the_door": "门口",
        "not_said_over": "这次门铃已经结束。门口没有播放任何内容。",
        "not_said_too_soon": "门口刚播放了另一条回复。请稍后再试。",
        "not_said_not_allowed": "你不能在门口回复。门口没有播放任何内容。",
        "not_said": "门口的扬声器没有响应。门口没有播放任何内容。",
        "missed_call": "来自{name}的未接来电。",
        "dinner": "开饭了。",
        "records": "家庭档案",
        "console_time": "游戏时间",
        "internet_time": "上网时间",
        "warranty_today": "保修今天到期：{name}。",
        "warranty_tomorrow": "保修明天（{date}）到期：{name}。",
        "warranty_days": "保修还有 {days} 天（{date}）到期：{name}。",
        "chat_welcome_telegram": (
            "这是一个家庭自己的 Homeframe 机器人。要向它发送内容，请先在 Homeframe 中获取"
            "关联码，然后在这里发送 /start 和关联码。"),
        "chat_welcome_signal": (
            "这是一个家庭自己的 Homeframe 号码。要向它发送内容，请先在 Homeframe 中获取"
            "关联码，然后在这里发送关联码。"),
        "chat_linked": (
            "已关联为{name}。你在这里发送的照片、PDF、链接和消息会进入家庭收件箱。"
            "发送 /stop 可取消关联。"),
        "chat_wrong_code": "这个关联码无效。关联码只能用一次，15 分钟内有效。请获取新的。",
        "chat_too_many_tries": "尝试次数太多。请等一小时，再获取新的关联码。",
        "chat_unlinked": "已取消关联。这个聊天不再向家庭收件箱发送内容。",
        "chat_added": "收到。已放入家庭收件箱。",
        "chat_added_reading": "收到。已放入家庭收件箱，正在读取。有人批准之前不会添加任何内容。",
        "chat_slow_down": "一次发得太多了。请过一会儿再试。",
        "chat_what": "请发送照片、PDF、链接或消息。",
        "chat_too_big": "这个文件超过 20 MB。",
        "chat_only": "家庭收件箱只接受照片或 PDF。",
        "chat_no_file": "{service} 没有提供这个文件。请重新发送。",
    },
    "zh-Hant": {
        "from": "來自{name}",
        "for_you": "有一則給你的訊息",
        "got_it": "知道了",
        "doorbell": "門鈴",
        "door": "{place}有人。",
        "the_door": "門口",
        "not_said_over": "這次門鈴已經結束。門口沒有播放任何內容。",
        "not_said_too_soon": "門口剛播放了另一則回覆。請稍後再試。",
        "not_said_not_allowed": "你不能在門口回覆。門口沒有播放任何內容。",
        "not_said": "門口的喇叭沒有回應。門口沒有播放任何內容。",
        "missed_call": "來自{name}的未接來電。",
        "dinner": "晚餐好了。",
        "records": "家庭記錄",
        "console_time": "遊戲時間",
        "internet_time": "上網時間",
        "warranty_today": "保固今天到期：{name}。",
        "warranty_tomorrow": "保固明天（{date}）到期：{name}。",
        "warranty_days": "保固還有 {days} 天（{date}）到期：{name}。",
        "chat_welcome_telegram": (
            "這是一個家庭自己的 Homeframe 機器人。要傳送內容給它，請先在 Homeframe 取得"
            "連結碼，然後在這裡傳送 /start 和連結碼。"),
        "chat_welcome_signal": (
            "這是一個家庭自己的 Homeframe 號碼。要傳送內容給它，請先在 Homeframe 取得"
            "連結碼，然後在這裡傳送連結碼。"),
        "chat_linked": (
            "已連結為{name}。你在這裡傳送的照片、PDF、連結和訊息會進入家庭收件匣。"
            "傳送 /stop 可取消連結。"),
        "chat_wrong_code": "這個連結碼無效。連結碼只能用一次，15 分鐘內有效。請取得新的。",
        "chat_too_many_tries": "嘗試次數太多。請等一小時，再取得新的連結碼。",
        "chat_unlinked": "已取消連結。這個聊天不再傳送內容到家庭收件匣。",
        "chat_added": "收到。已放入家庭收件匣。",
        "chat_added_reading": "收到。已放入家庭收件匣，正在讀取。有人核准之前不會加入任何內容。",
        "chat_slow_down": "一次傳太多了。請過一會兒再試。",
        "chat_what": "請傳送照片、PDF、連結或訊息。",
        "chat_too_big": "這個檔案超過 20 MB。",
        "chat_only": "家庭收件匣只接受照片或 PDF。",
        "chat_no_file": "{service} 沒有提供這個檔案。請重新傳送。",
    },
}

#: What a camera rule's notification says, by what was seen; any other thing
#: Frigate names is in Frigate's own English, so its sentence is too.
CAMERA: dict[str, dict[str, str]] = {
    "de": {"person": "{place}: Jemand ist da", "package": "{place}: Ein Paket ist da"},
    "ar": {"person": "شخص ما عند {place}", "package": "طرد عند {place}"},
    "sv": {"person": "{place}: någon är där", "package": "{place}: ett paket är där"},
    "ja": {"person": "{place}にどなたかいます", "package": "{place}に荷物があります"},
    "zh": {"person": "{place}有人", "package": "{place}有包裹"},
    "zh-Hant": {"person": "{place}有人", "package": "{place}有包裹"},
}

FSI, PDI = "\u2068", "\u2069"


def say(tag: str | None, key: str, **values: object) -> str:
    """One sentence in the tag's language: numbers in its digits, what the
    household wrote as it wrote it (kept in its own direction in Arabic)."""
    text = WORDS[language(tag)].get(key) or WORDS["en"][key]
    return text.format(**{k: _value(v, tag) for k, v in values.items()})


def _value(value: object, tag: str | None) -> str:
    if isinstance(value, int):
        return digits(str(value), tag)
    return f"{FSI}{value}{PDI}" if is_rtl(tag) else str(value)


def house_tag(ctx: Any) -> str:
    """The house's language; US English before it has a look of its own."""
    from homeframe.core.locale import house_locale

    try:
        return house_locale(ctx.appearance.get())
    except Exception:  # noqa: BLE001 - no look saved yet, or a bare app
        return "en-US"


def account_tag(ctx: Any, account: Any) -> str:
    """The language an account chose (Account -> Your language), else the house's."""
    from homeframe.core.languages import is_supported

    own = getattr(account, "locale", None)
    return own if is_supported(own) else house_tag(ctx)


def person_tag(ctx: Any, entity_id: str | None) -> str:
    """The language words on this person's phone are said in: their account's
    (the first that chose one, when several are linked to them), else the house's."""
    from homeframe.core.languages import is_supported

    try:
        for user_id in ctx.users.list_ids() if entity_id else ():
            account = ctx.users.get(user_id)
            if getattr(account, "person_entity_id", None) != entity_id:
                continue
            if is_supported(getattr(account, "locale", None)):
                return account.locale
    except Exception:  # noqa: BLE001 - accounts that cannot be read chose nothing
        log.debug("phone_language_not_read")
    return house_tag(ctx)


def service_tag(ctx: Any, notify_service: str) -> str:
    """The language of whoever's phone a `notify.*` service is (People -> the
    person), else the house's: a group's, or one no person was given."""
    try:
        for person in ctx.people.list():
            if getattr(getattr(person, "push", None), "ha_notify", None) == notify_service:
                return person_tag(ctx, person.entity_id)
    except Exception:  # noqa: BLE001 - no people to read: the house's
        log.debug("phone_language_not_read")
    return house_tag(ctx)


def at_the_door(tag: str | None, place: str, name: str = "") -> str:
    """"Someone is at the front door". `place` is the server's English for the
    door, `name` the door as the household named it ("" when it did not): any
    other language uses that name as it is written."""
    if language(tag) == "en":
        return say(tag, "door", place=place)
    return say(tag, "door", place=name or WORDS[language(tag)]["the_door"])


def not_said(tag: str | None, why: str) -> str:
    """Why a quick reply pressed on the phone was not said at the door."""
    key = f"not_said_{why}"
    return say(tag, key if key in WORDS["en"] else "not_said")


def warranty(tag: str | None, name: str, ends: date, left: int) -> str:
    """"The warranty on the dishwasher ends in 30 days, on January 13."."""
    on = day_and_date(datetime(ends.year, ends.month, ends.day), tag)[1]
    if left <= 0:
        return say(tag, "warranty_today", name=name)
    if left == 1:
        return say(tag, "warranty_tomorrow", name=name, date=on)
    from homeframe.deliveries.words import plural

    form = f"warranty_days_{plural(tag, left)}"
    return say(tag, form if form in WORDS[language(tag)] else "warranty_days",
               name=name, days=left, date=on)


def camera_seen(tag: str | None, label: str, place: str, english: str) -> str:
    """A camera rule's notification title; `english` where there are no words."""
    text = CAMERA.get(language(tag), {}).get(label)
    # `place` is as an English sentence carries it ("front door"): a name again here.
    return text.format(place=_value(place[:1].upper() + place[1:], tag)) if text else english


def time_of_day(ctx: Any, tag: str | None, moment: datetime, english: str) -> str:
    """The time as the language writes it; `english` where that is English."""
    from homeframe.core.locale import hour12

    if language(tag) == "en":
        return english

    try:
        twelve = hour12(ctx.appearance.get(), tag)
    except Exception:  # noqa: BLE001 - no look saved yet: the language's own clock
        from homeframe.models.appearance import Appearance

        twelve = hour12(Appearance(), tag)
    return clock(moment, twelve, tag)
