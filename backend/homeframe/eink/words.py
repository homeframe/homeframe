"""The words an e-ink face says itself, and its dates, times and digits.

The screens say their words from the frontend's catalogs (frontend/src/i18n);
the server draws an e-ink face on its own, with no browser and no Intl, so the
few words that face writes itself live here, per language, beside the date
and the clock in that language's own order.

English is the house's own: its output is unchanged ("Saturday", "October 31"
or "31 October", "2:05 pm"). Arabic follows what Intl gives for the same tag
under current CLDR (48): a bare "ar" writes Western digits, "ar-EG" and the
other Mashriq regions Arabic-Indic ones, and "-u-nu-arab" / "-u-nu-latn" pick
either for any region. The months are the Egyptian/MSA names, the Levant's own
for Iraq, Jordan, Lebanon, Palestine and Syria.

The Arabic words are Homeframe's own, not a catalog's: the frontend has none
yet for these.

German ("de") is machine-drafted, informal "du", waiting for a native
speaker's review (docs/TRANSLATING.md). It writes "Samstag", "31. Oktober"
("Jänner" in Austria) and the 24-hour clock its houses get from the language.

Swedish ("sv") is native Swedish, written by a Swedish speaker: it writes
"lördag", "31 oktober" and the 24-hour clock its houses get from the language.

Simplified Chinese ("zh"), Traditional Chinese ("zh-Hant": Taiwan, Hong Kong,
Macau or the Hant script) and Japanese ("ja") are machine translations,
shipped so those houses see their own language on the ESP32 screens (#270)
and not English; a native speaker has not read them yet (docs/TRANSLATING.md
invites corrections). They write dates as 10月31日 and the clock with the
12-hour mark first (下午2:05, 午後2:05). The e-ink renderer's fonts have no CJK
glyphs, so e-ink faces keep saying English for these languages (`eink_tag`).
"""

from __future__ import annotations

from datetime import datetime

from homeframe.core.languages import canonical, direction, is_traditional_chinese

# Where Intl's "ar-<region>" writes Arabic-Indic digits (CLDR 48 defaultNumberingSystem).
_ARAB_DIGIT_REGIONS = frozenset(
    "BH DJ EG ER IL IQ JO KM KW LB MR OM PS QA SA SD SO SS SY TD YE".split()
)
# Where Arabic names the months the Levant's way (كانون الثاني, …).
_LEVANT_REGIONS = frozenset({"IQ", "JO", "LB", "PS", "SY"})
# Where English writes the month first ("December 1"); elsewhere "1 December".
_MONTH_FIRST_REGIONS = frozenset({"US", "CA", "PH", "PR", "GU", "VI", "AS", "UM", "MP"})

_WESTERN = "0123456789"
_ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"
_TO_ARABIC_INDIC = str.maketrans(_WESTERN + "%", _ARABIC_INDIC + "٪")

_ZH_DAYS = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
_ZH_SHORT = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
_ZHT_SHORT = ("週一", "週二", "週三", "週四", "週五", "週六", "週日")
_JA_DAYS = ("月曜日", "火曜日", "水曜日", "木曜日", "金曜日", "土曜日", "日曜日")
_JA_SHORT = ("月", "火", "水", "木", "金", "土", "日")

_DE_DAYS = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
_DE_SHORT = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
_DE_MONTHS = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
              "September", "Oktober", "November", "Dezember")
# Austria says "Jänner" (CLDR de-AT).
_DE_MONTHS_AT = ("Jänner",) + _DE_MONTHS[1:]

_SV_DAYS = ("måndag", "tisdag", "onsdag", "torsdag", "fredag", "lördag", "söndag")
_SV_SHORT = ("mån", "tis", "ons", "tors", "fre", "lör", "sön")
_SV_MONTHS = ("januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti",
              "september", "oktober", "november", "december")

_AR_DAYS = ("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")
_AR_MONTHS = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس",
              "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")
_AR_MONTHS_LEVANT = ("كانون الثاني", "شباط", "آذار", "نيسان", "أيار", "حزيران", "تموز",
                     "آب", "أيلول", "تشرين الأول", "تشرين الثاني", "كانون الأول")

# The face's own words. A language without an entry says the English.
WORDS: dict[str, dict[str, str]] = {
    "en": {
        "coming_up": "Coming up",
        "home": "Home",
        "updated": "Updated {time}",
        "battery": "Battery {percent}%",
        "note": "Note",
        "nothing_on": "Nothing on the calendar",
        "more": "+{count} more",
        "high": "H {value}",
        "low": "L {value}",
        "today": "Today",
        "tomorrow": "Tomorrow",
        "now": "Now",
        "busy": "Busy",
        "am": "am",
        "pm": "pm",
        "lights": "Lights",
        "lights_on": "{count} on",
        "off": "Off",
        "on": "On",
        "heating": "Heating",
        "blinds": "Blinds",
        "open": "Open",
        "closed": "Closed",
        "fan": "Fan",
        "playing": "Playing",
        # A team's game (eink/sports.py, #316): at home, or away.
        "sports_vs": "{team} vs {other}",
        "sports_at": "{team} at {other}",
        "unlocked": "Unlocked",
        "doors_locks": "Doors & locks",
        "all_secure": "All secure",
        "ha_unreachable": "Home Assistant is not reachable",
        "calendar_unread": "The calendar could not be read",
        # The e-ink layouts' own (eink/layouts.py, #398): the chores and the
        # dinners on the family board, and a battery that wants charging.
        "eink_chores": "Chores",
        "eink_dinner": "Dinner",
        "eink_tonight": "Tonight",
        "eink_all_done": "All done",
        "eink_no_chores": "No chores today",
        "eink_no_dinner": "Nothing planned",
        "eink_anyone": "Anyone",
        "eink_battery_low": "Low battery {percent}%",
        "eink_left": "{count} left",
        "clear-night": "Clear",
        "cloudy": "Cloudy",
        "exceptional": "Unusual weather",
        "fog": "Fog",
        "hail": "Hail",
        "lightning": "Thunder",
        "lightning-rainy": "Thunderstorms",
        "partlycloudy": "Partly cloudy",
        "pouring": "Heavy rain",
        "rainy": "Rain",
        "snowy": "Snow",
        "snowy-rainy": "Sleet",
        "sunny": "Sunny",
        "windy": "Windy",
        "windy-variant": "Windy",
        # A small ESP32 touchscreen's (esp/state.py `screen_words`, #270): a
        # light, a scene, the thermostat and the speaker when the screen cannot
        # draw their own names, and an alert whose words it cannot draw.
        "esp_light": "Light {number}",
        "esp_scene": "Scene {number}",
        "esp_heat": "Heat",
        "esp_music": "Music",
        "esp_alert": "Alert",
        # The calendar feed's (core/calendar_feed.py, #173): its name in a
        # phone's calendar app, and what it calls a dinner, a chore and
        # somebody's shift.
        "feed_calendar": "Homeframe",
        "feed_dinner": "Dinner: {title}",
        "feed_chore": "Chore: {name}",
        "feed_chore_for": "Chore for {person}: {name}",
        "feed_shift_for": "{person}: {label}",
        # The basic face's (panels/basic_face.py, #77): the small page an old
        # iPad shows, sent with its words already said.
        "basic_title": "Basic view",
        "basic_reconnecting": "Reconnecting…",
        "basic_unpaired": "This screen is no longer paired.",
        "basic_no_board": (
            "This screen doesn’t have a board yet. Pick one in the admin, under Screens."
        ),
        "basic_unavailable": "Unavailable",
        "basic_not_allowed": "Not allowed on this screen",
        "basic_pin_not_set": "Needs an adult’s PIN: set one under Account in the admin",
        "basic_failed": "That didn’t work. Try again.",
        # Trash day (#157, standalone/trash.py) and the ok-to-wake clock
        # (#136, rules/okwake.py), on e-ink and the basic face.
        "trash_tomorrow": "Trash goes out tomorrow",
        "trash_tomorrow_recycling": "Trash and recycling go out tomorrow",
        "trash_today": "Trash day today",
        "trash_today_recycling": "Trash and recycling day today",
        "trash_moved": "{line}, moved for a holiday",
        "okwake_night": "Still sleep time · up at {time}",
        "okwake_almost": "Almost time to get up · {time}",
        "okwake_ok": "OK to get up",
        "basic_pin_title": "Enter the PIN",
        "basic_pin_wrong": "Wrong PIN: nothing changed",
        "basic_pin_locked": "Too many wrong PINs: try again later",
        "basic_pin_locked_minutes": "Too many wrong PINs: try again in {n} min",
        "basic_pin_locked_hours": "Too many wrong PINs: try again in {n} h",
        "basic_pin_ok": "OK",
        "basic_pin_cancel": "Cancel",
        "basic_pin_delete": "Delete",
        "basic_battery_low": "Low",
        "basic_battery_ok": "Normal",
        # The pairing page's and the "too old" page's (api/pages.py `said`): the
        # English here is the text in pages/pair.html, pages/pair.js and
        # pages/unsupported.html, character for character; another language's
        # takes its place when the page is served (tests/unit/test_page_words.py).
        "pair_title": "Pair this screen",
        "login_wall": "This is a wall screen: show a code",
        # The signed-in and account pages (#385, api/pages.py `signed_in_page`).
        "me_title": "Signed in · Homeframe",
        "me_signed_in": "You’re signed in as <strong>__NAME__</strong>.",
        "me_no_board": (
            "Ask whoever runs Homeframe to pick a board for you. "
            "It opens here by itself once they have."
        ),
        "me_not_admin": "The admin is for whoever runs Homeframe.",
        "me_open_board": "Open your board",
        "me_account": "Your account",
        "me_admin_pick": (
            "Pick one for yourself under <strong>People → Accounts</strong>"
            " in the admin."
        ),
        "me_open_admin": "Open the admin",
        "acct_title": "Account · Homeframe",
        "acct_current": "Current password",
        "acct_new": "New password",
        "acct_again": "Type it again",
        "acct_hint": "At least 12 characters.",
        "acct_change": "Change password",
        "acct_sign_out": "Sign out",
        "acct_short": "Use at least 12 characters.",
        "acct_mismatch": "The two new passwords don’t match.",
        "acct_changed": "Password changed. Your other devices are signed out.",
        "acct_wrong": "That isn’t your current password.",
        "acct_failed": "That password wasn’t accepted. Try another.",
        "acct_offline": "Couldn’t reach Homeframe. Try again.",
        "pair_new": "new screen",
        "pair_sub": (
            "On the computer or phone where you manage Homeframe, this screen appears by "
            "itself, in setup and under <strong>Screens → Add a screen</strong>. Press "
            "<strong>Set it up</strong> there, or type this code."
        ),
        "pair_asking": "Asking the server for a code…",
        "pair_basic": (
            "This browser is too old for the full boards, so this screen will show the "
            "basic view: the time, the weather and the room’s lights."
        ),
        "pair_waiting": "Waiting for the admin… This code works for {time} more.",
        "pair_refused": "The server said no.",
        "pair_unreachable": "Could not reach the server.",
        "pair_retry": "Trying again shortly…",
        "pair_paired": "Paired. Opening this screen’s board…",
        "pair_lost": "Lost the server for a moment.",
        "pair_too_old": (
            "This browser is too old for Homeframe. The boards need Safari 15.4 or later "
            "(an iPad Air 2, iPad mini 4 or newer can update to iPadOS 15.8 in Settings → "
            "General → Software Update) or Chrome 93 or later. The basic view needs iOS 12 "
            "or later."
        ),
        "old_title": "This browser is too old",
        "old_this": "this screen",
        "old_sub": "This browser is too old to show a Homeframe board.",
        "old_needs": (
            "Homeframe needs <strong>Safari 15.4</strong> or later (iOS or iPadOS 15.4), "
            "or <strong>Chrome 93</strong> or later."
        ),
        "old_newer": (
            "<strong>iPad Air 2, iPad mini 4, and newer:</strong> update in Settings → "
            "General → Software Update (they can go to iPadOS 15.8 or later), then open "
            "this page again."
        ),
        "old_older": (
            "<strong>iPad Air (first generation), iPad mini 2 and 3:</strong> these stop at "
            "iOS 12 and can’t run the full boards. As a screen they show the basic view "
            "(the time, the weather and the room’s lights): "
            "<a href=\"../pair\">pair this iPad as a screen</a>."
        ),
        "old_android": (
            "<strong>Android:</strong> update Chrome or Android System WebView from the "
            "Play Store."
        ),
        "old_after": "After updating, open this screen’s address again.",
        # Console time (#341, consoles/service.py): the heads-up and the end.
        "console_warn": "{person}: {minutes} min of console time left",
        "console_warn_say": "Save the game soon. The {console} has {minutes} min left today.",
        "console_up": "{person}: console time is up",
        "console_up_say": "Time to save and stop playing the {console}.",
        "console_up_off": "Save now. The {console} turns off in a minute.",
        "console_chores": "{person}: chores first, then the {console}",
        "console_chores_say": "Finish today’s chores first. Then the {console} is yours.",
        "console_bedtime": "{person}: bedtime, console time is over",
        "console_bedtime_say": "It’s bedtime. Time to save and stop playing the {console}.",
        # Internet time (#345, internet/service.py): the heads-up on the kid's phone.
        "internet_warn": "{person}: {minutes} min of internet time left",
        "internet_warn_say": "Wrap up soon. Your internet time ends in {minutes} min.",
        "internet_up": "{person}: internet time is up",
        "internet_up_say": "Time to get off the internet for today.",
        "internet_up_off": "Wrap up now. The internet goes off in a minute.",
        "internet_chores": "{person}: chores first, then the internet",
        "internet_chores_say": "Finish today’s chores first. Then the internet is yours.",
        "internet_chores_off": (
            "Finish today’s chores first. The internet goes off in a "
            "minute until they’re done."),
        "internet_bedtime": "{person}: bedtime, the internet is off",
        "internet_bedtime_say": "It’s bedtime. Time to get off the internet.",
        "internet_bedtime_off": "It’s bedtime. The internet goes off in a minute.",
        "internet_paused": "{person}: the internet is paused",
        "internet_paused_say": "A grown-up paused your internet.",
        "internet_back": "{person}: the internet is back on",
        "internet_back_say": "A grown-up turned your internet back on.",
    },
    "ar": {
        "coming_up": "القادم",
        "home": "المنزل",
        "updated": "آخر تحديث {time}",
        "battery": "البطارية {percent}%",
        "note": "ملاحظة",
        "nothing_on": "لا شيء في التقويم",
        "more": "+{count} أخرى",
        "high": "العظمى {value}",
        "low": "الصغرى {value}",
        "today": "اليوم",
        "tomorrow": "غدًا",
        "now": "الآن",
        "busy": "مشغول",
        "am": "ص",
        "pm": "م",
        "lights": "الأضواء",
        "lights_on": "{count} مضاءة",
        "off": "مطفأ",
        "on": "يعمل",
        "heating": "التدفئة",
        "blinds": "الستائر",
        "open": "مفتوح",
        "closed": "مغلق",
        "fan": "المروحة",
        "playing": "قيد التشغيل",
        "sports_vs": "{team} ضد {other}",
        "sports_at": "{team} في ملعب {other}",
        "unlocked": "غير مقفل",
        "doors_locks": "الأبواب والأقفال",
        "all_secure": "كلها مؤمّنة",
        "ha_unreachable": "تعذّر الوصول إلى Home Assistant",
        "calendar_unread": "تعذّرت قراءة التقويم",
        "eink_chores": "المهام",
        "eink_dinner": "العشاء",
        "eink_tonight": "الليلة",
        "eink_all_done": "اكتملت كلها",
        "eink_no_chores": "لا مهام اليوم",
        "eink_no_dinner": "لا شيء مخطط",
        "eink_anyone": "لأي شخص",
        "eink_battery_low": "البطارية منخفضة {percent}%",
        "eink_left": "المتبقي {count}",
        "clear-night": "صافٍ",
        "cloudy": "غائم",
        "exceptional": "طقس غير معتاد",
        "fog": "ضباب",
        "hail": "بَرَد",
        "lightning": "رعد",
        "lightning-rainy": "عواصف رعدية",
        "partlycloudy": "غائم جزئيًا",
        "pouring": "أمطار غزيرة",
        "rainy": "مطر",
        "snowy": "ثلج",
        "snowy-rainy": "مطر وثلج",
        "sunny": "مشمس",
        "windy": "عاصف",
        "windy-variant": "عاصف",
        "esp_light": "ضوء {number}",
        "esp_scene": "مشهد {number}",
        "esp_heat": "التدفئة",
        "esp_music": "الموسيقى",
        "esp_alert": "تنبيه",
        "feed_calendar": "تقويم المنزل",
        "feed_dinner": "العشاء: {title}",
        "feed_chore": "مهمة: {name}",
        "feed_chore_for": "مهمة {person}: {name}",
        "feed_shift_for": "{person}: {label}",
        "basic_title": "العرض الأساسي",
        "basic_reconnecting": "جارٍ إعادة الاتصال…",
        "basic_unpaired": "هذه الشاشة لم تعد مقترنة.",
        "basic_no_board": (
            "لا توجد لوحة لهذه الشاشة بعد. اختر واحدة من الإدارة، ضمن الشاشات."
        ),
        "basic_unavailable": "غير متاح",
        "basic_not_allowed": "غير مسموح على هذه الشاشة",
        "basic_pin_not_set": "يحتاج إلى رمز PIN لشخص بالغ: عيّنه من الحساب في لوحة الإدارة",
        "basic_failed": "لم ينجح ذلك. حاول مرة أخرى.",
        "trash_tomorrow": "تُخرَج النفايات غدًا",
        "trash_tomorrow_recycling": "تُخرَج النفايات والمواد القابلة لإعادة التدوير غدًا",
        "trash_today": "اليوم يوم النفايات",
        "trash_today_recycling": "اليوم يوم النفايات وإعادة التدوير",
        "trash_moved": "{line}، مؤجَّل يومًا بسبب عطلة",
        "okwake_night": "ما زال وقت النوم · الاستيقاظ {time}",
        "okwake_almost": "اقترب وقت الاستيقاظ · {time}",
        "okwake_ok": "حان وقت الاستيقاظ",
        "basic_pin_title": "أدخل رمز PIN",
        "basic_pin_wrong": "رمز PIN خاطئ: لم يتغيّر شيء",
        "basic_pin_locked": "محاولات خاطئة كثيرة: حاول لاحقًا",
        "basic_pin_locked_minutes": "محاولات خاطئة كثيرة: حاول مرة أخرى بعد {n} دقيقة",
        "basic_pin_locked_hours": "محاولات خاطئة كثيرة: حاول مرة أخرى بعد {n} ساعة",
        "basic_pin_ok": "موافق",
        "basic_pin_cancel": "إلغاء",
        "basic_pin_delete": "حذف",
        "basic_battery_low": "منخفضة",
        "basic_battery_ok": "طبيعية",
        "pair_title": "إقران هذه الشاشة",
        "login_wall": "هذه شاشة حائط: اعرض رمزًا",
        # The signed-in and account pages (#385, api/pages.py `signed_in_page`).
        "me_title": "تم تسجيل الدخول - Homeframe",
        "me_signed_in": "أنت مسجل الدخول باسم <strong>__NAME__</strong>.",
        "me_no_board": (
            "اطلب من الشخص الذي يدير Homeframe أن يختار لوحة لك. "
            "ستفتح هنا تلقائيا بعد ذلك."
        ),
        "me_not_admin": "لوحة الإدارة مخصصة لمن يدير Homeframe.",
        "me_open_board": "افتح لوحتك",
        "me_account": "حسابك",
        "me_admin_pick": (
            "اختر لوحة لنفسك من <strong>الحسابات</strong>"
            " ضمن الأشخاص في لوحة الإدارة."
        ),
        "me_open_admin": "افتح لوحة الإدارة",
        "acct_title": "الحساب - Homeframe",
        "acct_current": "كلمة المرور الحالية",
        "acct_new": "كلمة المرور الجديدة",
        "acct_again": "اكتبها مرة أخرى",
        "acct_hint": "12 حرفا على الأقل.",
        "acct_change": "تغيير كلمة المرور",
        "acct_sign_out": "تسجيل الخروج",
        "acct_short": "استخدم 12 حرفا على الأقل.",
        "acct_mismatch": "كلمتا المرور الجديدتان غير متطابقتين.",
        "acct_changed": "تم تغيير كلمة المرور. تم تسجيل خروج أجهزتك الأخرى.",
        "acct_wrong": "هذه ليست كلمة المرور الحالية.",
        "acct_failed": "لم تقبل كلمة المرور هذه. جرب كلمة أخرى.",
        "acct_offline": "تعذر الوصول إلى Homeframe. حاول مرة أخرى.",
        "pair_new": "شاشة جديدة",
        "pair_sub": (
            "على الكمبيوتر أو الهاتف الذي تدير منه Homeframe تظهر هذه الشاشة من تلقاء "
            "نفسها، في الإعداد وضمن <strong>الشاشات ← إضافة شاشة</strong>. اضغط "
            "<strong>إعداد</strong> هناك، أو اكتب هذا الرمز."
        ),
        "pair_asking": "جارٍ طلب رمز من الخادم…",
        "pair_basic": (
            "هذا المتصفح أقدم من أن يعرض اللوحات الكاملة، لذا ستعرض هذه الشاشة العرض "
            "الأساسي: الوقت والطقس وأضواء الغرفة."
        ),
        "pair_waiting": "في انتظار المسؤول… يبقى هذا الرمز صالحًا لمدة {time}.",
        "pair_refused": "رفض الخادم الطلب.",
        "pair_unreachable": "تعذّر الوصول إلى الخادم.",
        "pair_retry": "ستُعاد المحاولة بعد قليل…",
        "pair_paired": "تم الإقران. جارٍ فتح لوحة هذه الشاشة…",
        "pair_lost": "انقطع الاتصال بالخادم للحظة.",
        "pair_too_old": (
            "هذا المتصفح أقدم من أن يشغّل Homeframe. تحتاج اللوحات إلى Safari 15.4 أو أحدث "
            "(يمكن تحديث iPad Air 2 و iPad mini 4 وما بعدهما إلى iPadOS 15.8 من الإعدادات ← "
            "عام ← تحديث البرامج) أو Chrome 93 أو أحدث. يحتاج العرض الأساسي إلى iOS 12 "
            "أو أحدث."
        ),
        "old_title": "هذا المتصفح قديم جدًا",
        "old_this": "هذه الشاشة",
        "old_sub": "هذا المتصفح أقدم من أن يعرض لوحة Homeframe.",
        "old_needs": (
            "يحتاج Homeframe إلى <strong>Safari 15.4</strong> أو أحدث (iOS أو iPadOS 15.4)، "
            "أو <strong>Chrome 93</strong> أو أحدث."
        ),
        "old_newer": (
            "<strong>iPad Air 2 و iPad mini 4 وما بعدهما:</strong> حدّث من الإعدادات ← عام ← "
            "تحديث البرامج (تصل إلى iPadOS 15.8 أو أحدث)، ثم افتح هذه الصفحة مرة أخرى."
        ),
        "old_older": (
            "<strong>iPad Air (الجيل الأول) و iPad mini 2 و 3:</strong> تتوقف عند iOS 12 "
            "ولا تستطيع تشغيل اللوحات الكاملة. كشاشة تعرض العرض الأساسي (الوقت والطقس "
            "وأضواء الغرفة): <a href=\"../pair\">أقرن هذا الـ iPad كشاشة</a>."
        ),
        "old_android": (
            "<strong>Android:</strong> حدّث Chrome أو Android System WebView من متجر Play."
        ),
        "old_after": "بعد التحديث، افتح عنوان هذه الشاشة مرة أخرى.",
        "console_warn": "{person}: بقي {minutes} دقيقة من وقت اللعب",
        "console_warn_say": "احفظ اللعبة قريبًا. بقي لـ {console} اليوم {minutes} دقيقة.",
        "console_up": "{person}: انتهى وقت اللعب",
        "console_up_say": "حان وقت حفظ اللعبة والتوقف عن اللعب على {console}.",
        "console_up_off": "احفظ الآن. سيُطفأ {console} بعد دقيقة.",
        "console_chores": "{person}: المهام أولًا، ثم {console}",
        "console_chores_say": "أنهِ مهام اليوم أولًا. بعدها يصبح {console} لك.",
        "console_bedtime": "{person}: حان وقت النوم، انتهى وقت اللعب",
        "console_bedtime_say": "حان وقت النوم. احفظ اللعبة وتوقف عن اللعب على {console}.",
        "internet_warn": "{person}: بقي {minutes} دقيقة من وقت الإنترنت",
        "internet_warn_say": "أنهِ ما تفعله قريبًا. ينتهي وقت الإنترنت بعد {minutes} دقيقة.",
        "internet_up": "{person}: انتهى وقت الإنترنت",
        "internet_up_say": "حان وقت ترك الإنترنت لهذا اليوم.",
        "internet_up_off": "أنهِ ما تفعله الآن. ينقطع الإنترنت بعد دقيقة.",
        "internet_chores": "{person}: المهام أولًا، ثم الإنترنت",
        "internet_chores_say": "أنهِ مهام اليوم أولًا. بعدها يصبح الإنترنت لك.",
        "internet_chores_off": "أنهِ مهام اليوم أولًا. ينقطع الإنترنت بعد دقيقة حتى تنتهي منها.",
        "internet_bedtime": "{person}: وقت النوم، الإنترنت متوقف",
        "internet_bedtime_say": "حان وقت النوم. حان وقت ترك الإنترنت.",
        "internet_bedtime_off": "حان وقت النوم. ينقطع الإنترنت بعد دقيقة.",
        "internet_paused": "{person}: الإنترنت متوقف مؤقتًا",
        "internet_paused_say": "أوقف أحد البالغين الإنترنت لديك مؤقتًا.",
        "internet_back": "{person}: عاد الإنترنت",
        "internet_back_say": "أعاد أحد البالغين تشغيل الإنترنت لديك.",
    },
    # Simplified Chinese: a MACHINE TRANSLATION no native speaker has read yet
    # (docs/TRANSLATING.md invites corrections).
    "zh": {
        "coming_up": "接下来",
        "home": "家",
        "updated": "更新于 {time}",
        "battery": "电量 {percent}%",
        "note": "备注",
        "nothing_on": "日历上没有安排",
        "more": "另有 {count} 项",
        "high": "高 {value}",
        "low": "低 {value}",
        "today": "今天",
        "tomorrow": "明天",
        "now": "现在",
        "busy": "忙碌",
        "am": "上午",
        "pm": "下午",
        "lights": "灯光",
        "lights_on": "{count} 盏亮着",
        "off": "关",
        "on": "开",
        "heating": "供暖",
        "blinds": "窗帘",
        "open": "已打开",
        "closed": "已关闭",
        "fan": "风扇",
        "playing": "播放中",
        "sports_vs": "{team} 对 {other}",
        "sports_at": "{team} 客场对 {other}",
        "unlocked": "未上锁",
        "doors_locks": "门和门锁",
        "all_secure": "全部已锁好",
        "ha_unreachable": "无法连接 Home Assistant",
        "calendar_unread": "无法读取日历",
        "eink_chores": "家务",
        "eink_dinner": "晚餐",
        "eink_tonight": "今晚",
        "eink_all_done": "全部完成",
        "eink_no_chores": "今天没有家务",
        "eink_no_dinner": "还没有安排",
        "eink_anyone": "任何人",
        "eink_battery_low": "电量低 {percent}%",
        "eink_left": "还剩 {count} 项",
        "clear-night": "晴",
        "cloudy": "多云",
        "exceptional": "异常天气",
        "fog": "雾",
        "hail": "冰雹",
        "lightning": "雷电",
        "lightning-rainy": "雷暴",
        "partlycloudy": "局部多云",
        "pouring": "大雨",
        "rainy": "雨",
        "snowy": "雪",
        "snowy-rainy": "雨夹雪",
        "sunny": "晴",
        "windy": "大风",
        "windy-variant": "大风",
        "esp_light": "灯 {number}",
        "esp_scene": "场景 {number}",
        "esp_heat": "供暖",
        "esp_music": "音乐",
        "esp_alert": "警报",
        "feed_calendar": "家庭日历",
        "feed_dinner": "晚餐：{title}",
        "feed_chore": "家务：{name}",
        "feed_chore_for": "{person}的家务：{name}",
        "feed_shift_for": "{person}：{label}",
        "basic_title": "基本视图",
        "basic_reconnecting": "正在重新连接…",
        "basic_unpaired": "此屏幕已不再配对。",
        "basic_no_board": "此屏幕还没有看板。请在管理页的“屏幕”中选择一个。",
        "basic_unavailable": "不可用",
        "basic_not_allowed": "此屏幕不允许",
        "basic_pin_not_set": "需要成人的 PIN：请在管理后台的 Account 中设置",
        "basic_failed": "没有成功，请再试一次。",
        "trash_tomorrow": "明天倒垃圾",
        "trash_tomorrow_recycling": "明天倒垃圾和回收物",
        "trash_today": "今天倒垃圾",
        "trash_today_recycling": "今天倒垃圾和回收物",
        "trash_moved": "{line}，因假日顺延",
        "okwake_night": "还在睡眠时间 · {time}起床",
        "okwake_almost": "快到起床时间了 · {time}",
        "okwake_ok": "可以起床了",
        "basic_pin_title": "输入 PIN 码",
        "basic_pin_wrong": "PIN 错误：未作更改",
        "basic_pin_locked": "PIN 错误次数过多：请稍后再试",
        "basic_pin_locked_minutes": "PIN 错误次数过多：请 {n} 分钟后再试",
        "basic_pin_locked_hours": "PIN 错误次数过多：请 {n} 小时后再试",
        "basic_pin_ok": "好",
        "basic_pin_cancel": "取消",
        "basic_pin_delete": "删除",
        "basic_battery_low": "电量低",
        "basic_battery_ok": "正常",
        "pair_title": "配对此屏幕",
        "login_wall": "这是墙面屏幕：显示代码",
        # The signed-in and account pages (#385, api/pages.py `signed_in_page`).
        "me_title": "已登录 · Homeframe",
        "me_signed_in": "你已以 <strong>__NAME__</strong> 的身份登录。",
        "me_no_board": "请让管理 Homeframe 的人为你选一个面板。选好后它会自动在这里打开。",
        "me_not_admin": "管理后台供管理 Homeframe 的人使用。",
        "me_open_board": "打开你的面板",
        "me_account": "你的账户",
        "me_admin_pick": "在管理后台的<strong>People → Accounts</strong>中为自己选一个。",
        "me_open_admin": "打开管理后台",
        "acct_title": "账户 · Homeframe",
        "acct_current": "当前密码",
        "acct_new": "新密码",
        "acct_again": "再输入一次",
        "acct_hint": "至少 12 个字符。",
        "acct_change": "更改密码",
        "acct_sign_out": "退出登录",
        "acct_short": "请至少使用 12 个字符。",
        "acct_mismatch": "两次输入的新密码不一致。",
        "acct_changed": "密码已更改。你的其他设备已退出登录。",
        "acct_wrong": "这不是你当前的密码。",
        "acct_failed": "该密码未被接受，请换一个。",
        "acct_offline": "无法连接 Homeframe，请重试。",
        "pair_new": "新屏幕",
        "pair_sub": (
            "在你管理 Homeframe 的电脑或手机上，此屏幕会自动出现在设置向导和"
            "<strong>屏幕 → 添加屏幕</strong>中。在那里按<strong>"
            "设置</strong>，或输入此代码。"
        ),
        "pair_asking": "正在向服务器请求代码…",
        "pair_basic": (
            "此浏览器太旧，无法显示完整看板，因此这块屏幕将显示基本视图"
            "：时间、天气和房间的灯光。"
        ),
        "pair_waiting": "正在等待管理员… 此代码还可使用 {time}。",
        "pair_refused": "服务器拒绝了请求。",
        "pair_unreachable": "无法连接服务器。",
        "pair_retry": "稍后重试…",
        "pair_paired": "已配对。正在打开此屏幕的看板…",
        "pair_lost": "与服务器的连接中断了片刻。",
        "pair_too_old": (
            "此浏览器太旧，无法运行 Homeframe。看板需要 Safari 15.4 或"
            "更高版本（iPad Air 2、iPad mini 4 及更新的机型可在“设置 → "
            "通用 → 软件更新”中升级到 iPadOS 15.8），或 Chrome 93 或更"
            "高版本。基本视图需要 iOS 12 或更高版本。"
        ),
        "old_title": "此浏览器太旧",
        "old_this": "此屏幕",
        "old_sub": "此浏览器太旧，无法显示 Homeframe 看板。",
        "old_needs": (
            "Homeframe 需要 <strong>Safari 15.4</strong> 或更高版本（iO"
            "S 或 iPadOS 15.4），或 <strong>Chrome 93</strong> 或更高版"
            "本。"
        ),
        "old_newer": (
            "<strong>iPad Air 2、iPad mini 4 及更新的机型：</strong>请"
            "在“设置 → 通用 → 软件更新”中更新（可升级到 iPadOS 15.8 或"
            "更高版本），然后重新打开此页面。"
        ),
        "old_older": (
            "<strong>iPad Air（第一代）、iPad mini 2 和 3：</strong>这"
            "些机型最高只能升级到 iOS 12，无法运行完整看板。作为屏幕，"
            "它们会显示基本视图（时间、天气和房间的灯光）：<a href=\"../pair\""
            ">将此 iPad 配对为屏幕</a>。"
        ),
        "old_android": (
            "<strong>Android：</strong>请在 Play 商店中更新 Chrome 或 A"
            "ndroid System WebView。"
        ),
        "old_after": "更新后，请重新打开此屏幕的地址。",
        "console_warn": "{person}：游戏机时间还剩 {minutes} 分钟",
        "console_warn_say": "请尽快存档。{console} 今天还剩 {minutes} 分钟。",
        "console_up": "{person}：游戏机时间到了",
        "console_up_say": "该存档并停止玩 {console} 了。",
        "console_up_off": "现在存档。{console} 将在一分钟后关闭。",
        "console_chores": "{person}：先做家务，再玩 {console}",
        "console_chores_say": "先完成今天的家务，然后就可以玩 {console}。",
        "console_bedtime": "{person}：该睡觉了，游戏机时间结束",
        "console_bedtime_say": "该睡觉了。存档并停止玩 {console}。",
        "internet_warn": "{person}：上网时间还剩 {minutes} 分钟",
        "internet_warn_say": "请尽快收尾。上网时间 {minutes} 分钟后结束。",
        "internet_up": "{person}：上网时间到了",
        "internet_up_say": "今天该下网了。",
        "internet_up_off": "请现在收尾。一分钟后断网。",
        "internet_chores": "{person}：先做家务，再上网",
        "internet_chores_say": "先完成今天的家务，然后就可以上网了。",
        "internet_chores_off": "先完成今天的家务。一分钟后断网，直到做完为止。",
        "internet_bedtime": "{person}：该睡觉了，网络已关闭",
        "internet_bedtime_say": "该睡觉了，下网吧。",
        "internet_bedtime_off": "该睡觉了。一分钟后断网。",
        "internet_paused": "{person}：网络已暂停",
        "internet_paused_say": "家长暂停了你的网络。",
        "internet_back": "{person}：网络已恢复",
        "internet_back_say": "家长恢复了你的网络。",
    },
    # Traditional Chinese (Taiwan, Hong Kong, Macau): a MACHINE TRANSLATION no
    # native speaker has read yet.
    "zh-Hant": {
        "coming_up": "接下來",
        "home": "家",
        "updated": "更新於 {time}",
        "battery": "電量 {percent}%",
        "note": "備註",
        "nothing_on": "行事曆上沒有安排",
        "more": "另有 {count} 項",
        "high": "高 {value}",
        "low": "低 {value}",
        "today": "今天",
        "tomorrow": "明天",
        "now": "現在",
        "busy": "忙碌",
        "am": "上午",
        "pm": "下午",
        "lights": "燈光",
        "lights_on": "{count} 盞亮著",
        "off": "關",
        "on": "開",
        "heating": "暖氣",
        "blinds": "窗簾",
        "open": "已開啟",
        "closed": "已關閉",
        "fan": "風扇",
        "playing": "播放中",
        "sports_vs": "{team} 對 {other}",
        "sports_at": "{team} 客場對 {other}",
        "unlocked": "未上鎖",
        "doors_locks": "門和門鎖",
        "all_secure": "全部已鎖好",
        "ha_unreachable": "無法連線到 Home Assistant",
        "calendar_unread": "無法讀取行事曆",
        "eink_chores": "家事",
        "eink_dinner": "晚餐",
        "eink_tonight": "今晚",
        "eink_all_done": "全部完成",
        "eink_no_chores": "今天沒有家事",
        "eink_no_dinner": "還沒有安排",
        "eink_anyone": "任何人",
        "eink_battery_low": "電量低 {percent}%",
        "eink_left": "還剩 {count} 項",
        "clear-night": "晴",
        "cloudy": "多雲",
        "exceptional": "異常天氣",
        "fog": "霧",
        "hail": "冰雹",
        "lightning": "雷電",
        "lightning-rainy": "雷雨",
        "partlycloudy": "局部多雲",
        "pouring": "大雨",
        "rainy": "雨",
        "snowy": "雪",
        "snowy-rainy": "雨夾雪",
        "sunny": "晴",
        "windy": "大風",
        "windy-variant": "大風",
        "esp_light": "燈 {number}",
        "esp_scene": "情境 {number}",
        "esp_heat": "暖氣",
        "esp_music": "音樂",
        "esp_alert": "警報",
        "feed_calendar": "家庭行事曆",
        "feed_dinner": "晚餐：{title}",
        "feed_chore": "家事：{name}",
        "feed_chore_for": "{person}的家事：{name}",
        "feed_shift_for": "{person}：{label}",
        "basic_title": "基本檢視",
        "basic_reconnecting": "正在重新連線…",
        "basic_unpaired": "此螢幕已不再配對。",
        "basic_no_board": "此螢幕還沒有看板。請在管理頁的「螢幕」中選擇一個。",
        "basic_unavailable": "無法使用",
        "basic_not_allowed": "此螢幕不允許",
        "basic_pin_not_set": "需要成人的 PIN：請在管理後台的 Account 中設定",
        "basic_failed": "沒有成功，請再試一次。",
        "trash_tomorrow": "明天倒垃圾",
        "trash_tomorrow_recycling": "明天倒垃圾和回收物",
        "trash_today": "今天倒垃圾",
        "trash_today_recycling": "今天倒垃圾和回收物",
        "trash_moved": "{line}，因假日順延",
        "okwake_night": "還在睡眠時間 · {time}起床",
        "okwake_almost": "快到起床時間了 · {time}",
        "okwake_ok": "可以起床了",
        "basic_pin_title": "輸入 PIN 碼",
        "basic_pin_wrong": "PIN 錯誤：未變更",
        "basic_pin_locked": "PIN 錯誤次數過多：請稍後再試",
        "basic_pin_locked_minutes": "PIN 錯誤次數過多：請 {n} 分鐘後再試",
        "basic_pin_locked_hours": "PIN 錯誤次數過多：請 {n} 小時後再試",
        "basic_pin_ok": "好",
        "basic_pin_cancel": "取消",
        "basic_pin_delete": "刪除",
        "basic_battery_low": "電量低",
        "basic_battery_ok": "正常",
        "pair_title": "配對此螢幕",
        "login_wall": "這是牆面螢幕：顯示代碼",
        # The signed-in and account pages (#385, api/pages.py `signed_in_page`).
        "me_title": "已登入 · Homeframe",
        "me_signed_in": "你已以 <strong>__NAME__</strong> 的身分登入。",
        "me_no_board": "請讓管理 Homeframe 的人為你選一個面板。選好後它會自動在這裡開啟。",
        "me_not_admin": "管理後台供管理 Homeframe 的人使用。",
        "me_open_board": "開啟你的面板",
        "me_account": "你的帳戶",
        "me_admin_pick": "在管理後台的<strong>People → Accounts</strong>中為自己選一個。",
        "me_open_admin": "開啟管理後台",
        "acct_title": "帳戶 · Homeframe",
        "acct_current": "目前密碼",
        "acct_new": "新密碼",
        "acct_again": "再輸入一次",
        "acct_hint": "至少 12 個字元。",
        "acct_change": "變更密碼",
        "acct_sign_out": "登出",
        "acct_short": "請至少使用 12 個字元。",
        "acct_mismatch": "兩次輸入的新密碼不一致。",
        "acct_changed": "密碼已變更。你的其他裝置已登出。",
        "acct_wrong": "這不是你目前的密碼。",
        "acct_failed": "這個密碼未被接受，請換一個。",
        "acct_offline": "無法連線到 Homeframe，請再試一次。",
        "pair_new": "新螢幕",
        "pair_sub": (
            "在你管理 Homeframe 的電腦或手機上，此螢幕會自動出現在設定精靈和"
            "<strong>螢幕 → 新增螢幕</strong>中。在那裡按<strong>"
            "設定</strong>，或輸入此代碼。"
        ),
        "pair_asking": "正在向伺服器要求代碼…",
        "pair_basic": (
            "此瀏覽器太舊，無法顯示完整看板，因此這塊螢幕將顯示基本檢視"
            "：時間、天氣和房間的燈光。"
        ),
        "pair_waiting": "正在等待管理員… 此代碼還可使用 {time}。",
        "pair_refused": "伺服器拒絕了要求。",
        "pair_unreachable": "無法連線到伺服器。",
        "pair_retry": "稍後重試…",
        "pair_paired": "已配對。正在開啟此螢幕的看板…",
        "pair_lost": "與伺服器的連線中斷了片刻。",
        "pair_too_old": (
            "此瀏覽器太舊，無法執行 Homeframe。看板需要 Safari 15.4 或"
            "更新版本（iPad Air 2、iPad mini 4 及更新的機型可在「設定 →"
            " 一般 → 軟體更新」中升級到 iPadOS 15.8），或 Chrome 93 或"
            "更新版本。基本檢視需要 iOS 12 或更新版本。"
        ),
        "old_title": "此瀏覽器太舊",
        "old_this": "此螢幕",
        "old_sub": "此瀏覽器太舊，無法顯示 Homeframe 看板。",
        "old_needs": (
            "Homeframe 需要 <strong>Safari 15.4</strong> 或更新版本（iO"
            "S 或 iPadOS 15.4），或 <strong>Chrome 93</strong> 或更新版"
            "本。"
        ),
        "old_newer": (
            "<strong>iPad Air 2、iPad mini 4 及更新的機型：</strong>請"
            "在「設定 → 一般 → 軟體更新」中更新（可升級到 iPadOS 15.8 "
            "或更新版本），然後重新開啟此頁面。"
        ),
        "old_older": (
            "<strong>iPad Air（第一代）、iPad mini 2 和 3：</strong>這"
            "些機型最高只能升級到 iOS 12，無法執行完整看板。作為螢幕，"
            "它們會顯示基本檢視（時間、天氣和房間的燈光）：<a href=\"../pair\""
            ">將此 iPad 配對為螢幕</a>。"
        ),
        "old_android": (
            "<strong>Android：</strong>請在 Play 商店中更新 Chrome 或 A"
            "ndroid System WebView。"
        ),
        "old_after": "更新後，請重新開啟此螢幕的網址。",
        "console_warn": "{person}：遊戲機時間還剩 {minutes} 分鐘",
        "console_warn_say": "請盡快存檔。{console} 今天還剩 {minutes} 分鐘。",
        "console_up": "{person}：遊戲機時間到了",
        "console_up_say": "該存檔並停止玩 {console} 了。",
        "console_up_off": "現在存檔。{console} 將在一分鐘後關閉。",
        "console_chores": "{person}：先做家務，再玩 {console}",
        "console_chores_say": "先完成今天的家務，然後就可以玩 {console}。",
        "console_bedtime": "{person}：該睡覺了，遊戲機時間結束",
        "console_bedtime_say": "該睡覺了。存檔並停止玩 {console}。",
        "internet_warn": "{person}：上網時間還剩 {minutes} 分鐘",
        "internet_warn_say": "請盡快收尾。上網時間 {minutes} 分鐘後結束。",
        "internet_up": "{person}：上網時間到了",
        "internet_up_say": "今天該下線了。",
        "internet_up_off": "請現在收尾。一分鐘後斷網。",
        "internet_chores": "{person}：先做家事，再上網",
        "internet_chores_say": "先完成今天的家事，然後就可以上網了。",
        "internet_chores_off": "先完成今天的家事。一分鐘後斷網，直到做完為止。",
        "internet_bedtime": "{person}：該睡覺了，網路已關閉",
        "internet_bedtime_say": "該睡覺了，下線吧。",
        "internet_bedtime_off": "該睡覺了。一分鐘後斷網。",
        "internet_paused": "{person}：網路已暫停",
        "internet_paused_say": "家長暫停了你的網路。",
        "internet_back": "{person}：網路已恢復",
        "internet_back_say": "家長恢復了你的網路。",
    },
    # Japanese: a MACHINE TRANSLATION no native speaker has read yet.
    "ja": {
        "coming_up": "今後の予定",
        "home": "ホーム",
        "updated": "{time} 更新",
        "battery": "電池 {percent}%",
        "note": "メモ",
        "nothing_on": "予定はありません",
        "more": "ほか {count} 件",
        "high": "最高 {value}",
        "low": "最低 {value}",
        "today": "今日",
        "tomorrow": "明日",
        "now": "今",
        "busy": "予定あり",
        "am": "午前",
        "pm": "午後",
        "lights": "照明",
        "lights_on": "{count} 灯オン",
        "off": "オフ",
        "on": "オン",
        "heating": "暖房",
        "blinds": "ブラインド",
        "open": "開いています",
        "closed": "閉まっています",
        "fan": "ファン",
        "playing": "再生中",
        "sports_vs": "{team} 対 {other}",
        "sports_at": "{team} @ {other}",
        "unlocked": "施錠されていません",
        "doors_locks": "ドアと鍵",
        "all_secure": "すべて施錠済み",
        "ha_unreachable": "Home Assistant に接続できません",
        "calendar_unread": "カレンダーを読み込めませんでした",
        "eink_chores": "お手伝い",
        "eink_dinner": "夕食",
        "eink_tonight": "今夜",
        "eink_all_done": "すべて完了",
        "eink_no_chores": "今日のお手伝いはありません",
        "eink_no_dinner": "予定なし",
        "eink_anyone": "だれでも",
        "eink_battery_low": "電池残量低下 {percent}%",
        "eink_left": "残り {count} 件",
        "clear-night": "晴れ",
        "cloudy": "曇り",
        "exceptional": "異常気象",
        "fog": "霧",
        "hail": "雹",
        "lightning": "雷",
        "lightning-rainy": "雷雨",
        "partlycloudy": "晴れ時々曇り",
        "pouring": "大雨",
        "rainy": "雨",
        "snowy": "雪",
        "snowy-rainy": "みぞれ",
        "sunny": "晴れ",
        "windy": "強風",
        "windy-variant": "強風",
        "esp_light": "照明 {number}",
        "esp_scene": "シーン {number}",
        "esp_heat": "暖房",
        "esp_music": "音楽",
        "esp_alert": "警告",
        "feed_calendar": "家のカレンダー",
        "feed_dinner": "夕食：{title}",
        "feed_chore": "家事：{name}",
        "feed_chore_for": "{person}の家事：{name}",
        "feed_shift_for": "{person}：{label}",
        "basic_title": "基本表示",
        "basic_reconnecting": "再接続しています…",
        "basic_unpaired": "この画面はペアリングが解除されました。",
        "basic_no_board": (
            "この画面にはまだボードがありません。管理画面の「画面」で選"
            "んでください。"
        ),
        "basic_unavailable": "利用できません",
        "basic_not_allowed": "この画面では許可されていません",
        "basic_pin_not_set": "大人のPINが必要です。管理画面の Account で設定してください",
        "basic_failed": "うまくいきませんでした。もう一度お試しください。",
        "trash_tomorrow": "明日はごみの日です",
        "trash_tomorrow_recycling": "明日はごみと資源ごみの日です",
        "trash_today": "今日はごみの日です",
        "trash_today_recycling": "今日はごみと資源ごみの日です",
        "trash_moved": "{line}（祝日のため変更）",
        "okwake_night": "まだ就寝時間 · {time} に起床",
        "okwake_almost": "もうすぐ起きる時間 · {time}",
        "okwake_ok": "起きてOK",
        "basic_pin_title": "PIN を入力",
        "basic_pin_wrong": "PINが違います。変更されていません",
        "basic_pin_locked": "PINの間違いが多すぎます。しばらくしてからお試しください",
        "basic_pin_locked_minutes": "PINの間違いが多すぎます。{n}分後にお試しください",
        "basic_pin_locked_hours": "PINの間違いが多すぎます。{n}時間後にお試しください",
        "basic_pin_ok": "OK",
        "basic_pin_cancel": "キャンセル",
        "basic_pin_delete": "削除",
        "basic_battery_low": "残りわずか",
        "basic_battery_ok": "正常",
        "pair_title": "この画面をペアリング",
        "login_wall": "これは壁の画面です：コードを表示",
        # The signed-in and account pages (#385, api/pages.py `signed_in_page`).
        "me_title": "サインイン済み · Homeframe",
        "me_signed_in": "<strong>__NAME__</strong> としてサインインしています。",
        "me_no_board": (
            "Homeframe を管理している人に、"
            "ボードを選んでもらってください。選ばれると、ここに自動で開きます。"
        ),
        "me_not_admin": "管理画面は Homeframe を管理する人のためのものです。",
        "me_open_board": "自分のボードを開く",
        "me_account": "自分のアカウント",
        "me_admin_pick": "管理画面の<strong>People → Accounts</strong>で自分用に選んでください。",
        "me_open_admin": "管理画面を開く",
        "acct_title": "アカウント · Homeframe",
        "acct_current": "現在のパスワード",
        "acct_new": "新しいパスワード",
        "acct_again": "もう一度入力",
        "acct_hint": "12 文字以上。",
        "acct_change": "パスワードを変更",
        "acct_sign_out": "サインアウト",
        "acct_short": "12 文字以上にしてください。",
        "acct_mismatch": "新しいパスワードが一致しません。",
        "acct_changed": "パスワードを変更しました。ほかのデバイスはサインアウトされました。",
        "acct_wrong": "現在のパスワードが違います。",
        "acct_failed": "そのパスワードは使えません。別のものを試してください。",
        "acct_offline": "Homeframe に接続できません。もう一度お試しください。",
        "pair_new": "新しい画面",
        "pair_sub": (
            "Homeframe を管理しているパソコンやスマートフォンで、セットアップと"
            "<strong>画面 → 画面を追加</strong>にこの画面が自動で表示され"
            "ます。そこで<strong>セットアップ</strong>を押すか、このコードを"
            "入力してください。"
        ),
        "pair_asking": "サーバーにコードを要求しています…",
        "pair_basic": (
            "このブラウザーは古いため、フルボードを表示できません。この"
            "画面は基本表示（時刻、天気、部屋の照明）になります。"
        ),
        "pair_waiting": "管理者の操作を待っています… このコードはあと {time} 有効です。",
        "pair_refused": "サーバーに拒否されました。",
        "pair_unreachable": "サーバーに接続できませんでした。",
        "pair_retry": "まもなく再試行します…",
        "pair_paired": "ペアリングしました。この画面のボードを開いています…",
        "pair_lost": "サーバーとの接続が一時的に切れました。",
        "pair_too_old": (
            "このブラウザーは古いため、Homeframe を実行できません。ボー"
            "ドには Safari 15.4 以降（iPad Air 2、iPad mini 4 以降は「"
            "設定 → 一般 → ソフトウェアアップデート」で iPadOS 15.8 に"
            "更新できます）または Chrome 93 以降が必要です。基本表示に"
            "は iOS 12 以降が必要です。"
        ),
        "old_title": "このブラウザーは古すぎます",
        "old_this": "この画面",
        "old_sub": "このブラウザーは古いため、Homeframe のボードを表示できません。",
        "old_needs": (
            "Homeframe には <strong>Safari 15.4</strong> 以降（iOS また"
            "は iPadOS 15.4）、または <strong>Chrome 93</strong> 以降が"
            "必要です。"
        ),
        "old_newer": (
            "<strong>iPad Air 2、iPad mini 4 以降：</strong>「設定 → 一"
            "般 → ソフトウェアアップデート」で更新してください（iPadOS "
            "15.8 以降に更新できます）。その後、このページをもう一度開"
            "いてください。"
        ),
        "old_older": (
            "<strong>iPad Air（第 1 世代）、iPad mini 2 と 3：</strong>"
            "これらは iOS 12 までで、フルボードを実行できません。画面と"
            "しては基本表示（時刻、天気、部屋の照明）になります：<a href=\"../pair\""
            ">この iPad を画面としてペアリング</a>。"
        ),
        "old_android": (
            "<strong>Android：</strong>Play ストアで Chrome または Andr"
            "oid System WebView を更新してください。"
        ),
        "old_after": "更新後、この画面のアドレスをもう一度開いてください。",
        "console_warn": "{person}：ゲーム時間はあと {minutes} 分",
        "console_warn_say": "そろそろセーブしてね。{console} は今日あと {minutes} 分です。",
        "console_up": "{person}：ゲーム時間は終わりです",
        "console_up_say": "セーブして {console} をやめる時間です。",
        "console_up_off": "今すぐセーブしてね。{console} は1分後に切れます。",
        "console_chores": "{person}：先にお手伝い、それから {console}",
        "console_chores_say": "まず今日のお手伝いを終わらせてね。そのあと {console} で遊べます。",
        "console_bedtime": "{person}：寝る時間です。ゲーム時間は終わり",
        "console_bedtime_say": "寝る時間です。セーブして {console} をやめましょう。",
        "internet_warn": "{person}：インターネット時間はあと {minutes} 分",
        "internet_warn_say": (
            "そろそろ終わりにしましょう。"
            "インターネット時間はあと {minutes} 分です。"),
        "internet_up": "{person}：インターネット時間は終わりです",
        "internet_up_say": "今日のインターネットはおしまいです。",
        "internet_up_off": "今すぐ終わりにしましょう。1 分後にインターネットが止まります。",
        "internet_chores": "{person}：お手伝いが先、インターネットはその後",
        "internet_chores_say": (
            "まず今日のお手伝いを終わらせましょう。"
            "そのあとインターネットが使えます。"),
        "internet_chores_off": (
            "まず今日のお手伝いを終わらせましょう。"
            "終わるまで 1 分後にインターネットが止まります。"),
        "internet_bedtime": "{person}：寝る時間、インターネットは止まっています",
        "internet_bedtime_say": "寝る時間です。インターネットはおしまいです。",
        "internet_bedtime_off": "寝る時間です。1 分後にインターネットが止まります。",
        "internet_paused": "{person}：インターネットは一時停止中",
        "internet_paused_say": "大人がインターネットを一時停止しました。",
        "internet_back": "{person}：インターネットが戻りました",
        "internet_back_say": "大人がインターネットを再開しました。",
    },
    "de": {
        # German, machine-drafted (informal "du"); native review welcome
        # (docs/TRANSLATING.md). Dates "Samstag, 31. Oktober", 24-hour clock.
        "coming_up": "Demnächst",
        "home": "Zuhause",
        "updated": "Aktualisiert {time}",
        "battery": "Akku {percent} %",
        "note": "Notiz",
        "nothing_on": "Nichts im Kalender",
        "more": "+{count} weitere",
        "high": "H {value}",
        "low": "T {value}",
        "today": "Heute",
        "tomorrow": "Morgen",
        "now": "Jetzt",
        "busy": "Belegt",
        "am": "AM",
        "pm": "PM",
        "lights": "Licht",
        "lights_on": "{count} an",
        "off": "Aus",
        "on": "An",
        "heating": "Heizt",
        "blinds": "Rollos",
        "open": "Offen",
        "closed": "Zu",
        "fan": "Lüfter",
        "playing": "Läuft",
        "sports_vs": "{team} gegen {other}",
        "sports_at": "{team} bei {other}",
        "unlocked": "Entriegelt",
        "doors_locks": "Türen & Schlösser",
        "all_secure": "Alles gesichert",
        "ha_unreachable": "Home Assistant ist nicht erreichbar",
        "calendar_unread": "Der Kalender konnte nicht gelesen werden",
        "eink_chores": "Aufgaben",
        "eink_dinner": "Abendessen",
        "eink_tonight": "Heute Abend",
        "eink_all_done": "Alles erledigt",
        "eink_no_chores": "Heute keine Aufgaben",
        "eink_no_dinner": "Nichts geplant",
        "eink_anyone": "Wer mag",
        "eink_battery_low": "Akku schwach {percent} %",
        "eink_left": "{count} offen",
        "clear-night": "Klar",
        "cloudy": "Bewölkt",
        "exceptional": "Ungewöhnliches Wetter",
        "fog": "Nebel",
        "hail": "Hagel",
        "lightning": "Gewitter",
        "lightning-rainy": "Gewitterregen",
        "partlycloudy": "Teils bewölkt",
        "pouring": "Starkregen",
        "rainy": "Regen",
        "snowy": "Schnee",
        "snowy-rainy": "Schneeregen",
        "sunny": "Sonnig",
        "windy": "Windig",
        "windy-variant": "Windig",
        "esp_light": "Licht {number}",
        "esp_scene": "Szene {number}",
        "esp_heat": "Heizung",
        "esp_music": "Musik",
        "esp_alert": "Hinweis",
        "feed_calendar": "Homeframe",
        "feed_dinner": "Abendessen: {title}",
        "feed_chore": "Aufgabe: {name}",
        "feed_chore_for": "Aufgabe für {person}: {name}",
        "feed_shift_for": "{person}: {label}",
        "basic_title": "Einfache Ansicht",
        "basic_reconnecting": "Verbindet neu…",
        "basic_unpaired": "Dieser Bildschirm ist nicht mehr gekoppelt.",
        "basic_no_board": (
            "Dieser Bildschirm hat noch kein Board. Wähle eines in der Verwaltung "
            "unter Bildschirme."
        ),
        "basic_unavailable": "Nicht verfügbar",
        "basic_not_allowed": "Auf diesem Bildschirm nicht erlaubt",
        "basic_pin_not_set": (
            "Braucht die PIN eines Erwachsenen: lege im Admin unter Konto eine fest"
        ),
        "basic_failed": "Das hat nicht geklappt. Versuch es noch mal.",
        "trash_tomorrow": "Morgen Müll rausstellen",
        "trash_tomorrow_recycling": "Morgen Müll und Wertstoffe rausstellen",
        "trash_today": "Heute Mülltag",
        "trash_today_recycling": "Heute Müll- und Wertstofftag",
        "trash_moved": "{line}, wegen Feiertag verschoben",
        "okwake_night": "Noch Schlafenszeit · auf um {time}",
        "okwake_almost": "Gleich aufstehen · {time}",
        "okwake_ok": "Aufstehen okay",
        "basic_pin_title": "PIN eingeben",
        "basic_pin_wrong": "Falsche PIN: nichts geändert",
        "basic_pin_locked": "Zu viele falsche PINs: versuch es später noch mal",
        "basic_pin_locked_minutes": "Zu viele falsche PINs: versuch es in {n} Min. noch mal",
        "basic_pin_locked_hours": "Zu viele falsche PINs: versuch es in {n} Std. noch mal",
        "basic_pin_ok": "OK",
        "basic_pin_cancel": "Abbrechen",
        "basic_pin_delete": "Löschen",
        "basic_battery_low": "Schwach",
        "basic_battery_ok": "Normal",
        "pair_title": "Diesen Bildschirm koppeln",
        "login_wall": "Das ist ein Wandbildschirm: Code anzeigen",
        # The signed-in and account pages (#385, api/pages.py `signed_in_page`).
        "me_title": "Angemeldet · Homeframe",
        "me_signed_in": "Du bist als <strong>__NAME__</strong> angemeldet.",
        "me_no_board": (
            "Bitte die Person, die Homeframe einrichtet, dir ein Board auszuwählen. "
            "Danach öffnet es sich hier von selbst."
        ),
        "me_not_admin": "Die Verwaltung ist für die Person, die Homeframe einrichtet.",
        "me_open_board": "Dein Board öffnen",
        "me_account": "Dein Konto",
        "me_admin_pick": (
            "Wähle dir eins unter <strong>Personen → Konten</strong>"
            " in der Verwaltung."
        ),
        "me_open_admin": "Verwaltung öffnen",
        "acct_title": "Konto · Homeframe",
        "acct_current": "Aktuelles Passwort",
        "acct_new": "Neues Passwort",
        "acct_again": "Noch einmal eingeben",
        "acct_hint": "Mindestens 12 Zeichen.",
        "acct_change": "Passwort ändern",
        "acct_sign_out": "Abmelden",
        "acct_short": "Verwende mindestens 12 Zeichen.",
        "acct_mismatch": "Die beiden neuen Passwörter stimmen nicht überein.",
        "acct_changed": "Passwort geändert. Deine anderen Geräte sind abgemeldet.",
        "acct_wrong": "Das ist nicht dein aktuelles Passwort.",
        "acct_failed": "Dieses Passwort wurde nicht angenommen. Versuch ein anderes.",
        "acct_offline": "Homeframe ist nicht erreichbar. Versuch es noch einmal.",
        "pair_new": "neuer Bildschirm",
        "pair_sub": (
            "Auf dem Computer oder Handy, mit dem du Homeframe verwaltest, erscheint "
            "dieser Bildschirm von selbst, in der Einrichtung und unter "
            "<strong>Bildschirme → Bildschirm hinzufügen</strong>. Drück dort auf "
            "<strong>Einrichten</strong> oder gib diesen Code ein."
        ),
        "pair_asking": "Code wird vom Server angefordert…",
        "pair_basic": (
            "Dieser Browser ist zu alt für die vollen Boards, daher zeigt dieser Bildschirm die "
            "einfache Ansicht: Uhrzeit, Wetter und das Licht im Raum."
        ),
        "pair_waiting": "Warte auf die Verwaltung… Dieser Code gilt noch {time}.",
        "pair_refused": "Der Server hat abgelehnt.",
        "pair_unreachable": "Der Server war nicht erreichbar.",
        "pair_retry": "Gleich neuer Versuch…",
        "pair_paired": "Gekoppelt. Das Board dieses Bildschirms wird geöffnet…",
        "pair_lost": "Verbindung zum Server kurz verloren.",
        "pair_too_old": (
            "Dieser Browser ist zu alt für Homeframe. Die Boards brauchen Safari 15.4 oder neuer "
            "(ein iPad Air 2, iPad mini 4 oder neuer lässt sich unter Einstellungen → Allgemein → "
            "Softwareupdate auf iPadOS 15.8 aktualisieren) oder Chrome 93 oder neuer. Die einfache "
            "Ansicht braucht iOS 12 oder neuer."
        ),
        "old_title": "Dieser Browser ist zu alt",
        "old_this": "dieser Bildschirm",
        "old_sub": "Dieser Browser ist zu alt, um ein Homeframe-Board zu zeigen.",
        "old_needs": (
            "Homeframe braucht <strong>Safari 15.4</strong> oder neuer (iOS oder iPadOS 15.4) "
            "oder <strong>Chrome 93</strong> oder neuer."
        ),
        "old_newer": (
            "<strong>iPad Air 2, iPad mini 4 und neuer:</strong> Aktualisiere unter "
            "Einstellungen → Allgemein → Softwareupdate (sie können auf iPadOS 15.8 oder "
            "neuer), dann öffne diese Seite noch mal."
        ),
        "old_older": (
            "<strong>iPad Air (erste Generation), iPad mini 2 und 3:</strong> Diese bleiben bei "
            "iOS 12 und können die vollen Boards nicht zeigen. Als Bildschirm zeigen sie die "
            "einfache Ansicht (Uhrzeit, Wetter und das Licht im Raum): "
            "<a href=\"../pair\">dieses iPad als Bildschirm koppeln</a>."
        ),
        "old_android": (
            "<strong>Android:</strong> Aktualisiere Chrome oder Android System WebView im "
            "Play Store."
        ),
        "old_after": "Öffne nach dem Update die Adresse dieses Bildschirms noch mal.",
        "console_warn": "{person}: noch {minutes} Min. Konsolenzeit",
        "console_warn_say": "Speichere bald. Die {console} hat heute noch {minutes} Min.",
        "console_up": "{person}: Die Konsolenzeit ist um",
        "console_up_say": "Zeit zum Speichern und Aufhören an der {console}.",
        "console_up_off": "Speichere jetzt. Die {console} geht in einer Minute aus.",
        "console_chores": "{person}: Erst die Aufgaben, dann die {console}",
        "console_chores_say": "Mach erst die Aufgaben von heute. Dann gehört die {console} dir.",
        "console_bedtime": "{person}: Schlafenszeit, die Konsolenzeit ist um",
        "console_bedtime_say": "Es ist Schlafenszeit. Speichere und hör auf an der {console}.",
        "internet_warn": "{person}: noch {minutes} Min. Internetzeit",
        "internet_warn_say": "Komm bald zum Ende. Deine Internetzeit endet in {minutes} Min.",
        "internet_up": "{person}: Die Internetzeit ist vorbei",
        "internet_up_say": "Für heute ist Schluss mit dem Internet.",
        "internet_up_off": "Komm jetzt zum Ende. Das Internet geht in einer Minute aus.",
        "internet_chores": "{person}: Erst die Aufgaben, dann das Internet",
        "internet_chores_say": (
            "Erledige erst die Aufgaben von heute. Dann gehört "
            "das Internet dir."),
        "internet_chores_off": (
            "Erledige erst die Aufgaben von heute. Das Internet geht in einer "
            "Minute aus, bis sie erledigt sind."),
        "internet_bedtime": "{person}: Schlafenszeit, das Internet ist aus",
        "internet_bedtime_say": "Es ist Schlafenszeit. Schluss mit dem Internet.",
        "internet_bedtime_off": "Es ist Schlafenszeit. Das Internet geht in einer Minute aus.",
        "internet_paused": "{person}: Das Internet ist pausiert",
        "internet_paused_say": "Ein Erwachsener hat dein Internet pausiert.",
        "internet_back": "{person}: Das Internet ist wieder an",
        "internet_back_say": "Ein Erwachsener hat dein Internet wieder eingeschaltet.",
    },
    "sv": {
        # Swedish, native: informal "du", 24-hour clock, dates "lördag", "31 oktober".
        "coming_up": "På gång",
        "home": "Hemma",
        "updated": "Uppdaterad {time}",
        "battery": "Batteri {percent} %",
        "note": "Anteckning",
        "nothing_on": "Inget i kalendern",
        "more": "+{count} fler",
        "high": "H {value}",
        "low": "L {value}",
        "today": "I dag",
        "tomorrow": "I morgon",
        "now": "Nu",
        "busy": "Upptagen",
        "am": "fm",
        "pm": "em",
        "lights": "Lampor",
        "lights_on": "{count} på",
        "off": "Av",
        "on": "På",
        "heating": "Värmer",
        "blinds": "Persienner",
        "open": "Öppen",
        "closed": "Stängd",
        "fan": "Fläkt",
        "playing": "Spelar",
        "sports_vs": "{team} mot {other}",
        "sports_at": "{team} hos {other}",
        "unlocked": "Olåst",
        "doors_locks": "Dörrar & lås",
        "all_secure": "Allt säkrat",
        "ha_unreachable": "Home Assistant går inte att nå",
        "calendar_unread": "Kalendern kunde inte läsas",
        "eink_chores": "Sysslor",
        "eink_dinner": "Middag",
        "eink_tonight": "Ikväll",
        "eink_all_done": "Allt klart",
        "eink_no_chores": "Inga sysslor idag",
        "eink_no_dinner": "Inget planerat",
        "eink_anyone": "Vem som helst",
        "eink_battery_low": "Lågt batteri {percent} %",
        "eink_left": "{count} kvar",
        "clear-night": "Klart",
        "cloudy": "Mulet",
        "exceptional": "Ovanligt väder",
        "fog": "Dimma",
        "hail": "Hagel",
        "lightning": "Åska",
        "lightning-rainy": "Åskväder",
        "partlycloudy": "Delvis mulet",
        "pouring": "Kraftigt regn",
        "rainy": "Regn",
        "snowy": "Snö",
        "snowy-rainy": "Snöblandat regn",
        "sunny": "Soligt",
        "windy": "Blåsigt",
        "windy-variant": "Blåsigt",
        "esp_light": "Lampa {number}",
        "esp_scene": "Scen {number}",
        "esp_heat": "Värme",
        "esp_music": "Musik",
        "esp_alert": "Varning",
        "feed_calendar": "Homeframe",
        "feed_dinner": "Middag: {title}",
        "feed_chore": "Syssla: {name}",
        "feed_chore_for": "Syssla för {person}: {name}",
        "feed_shift_for": "{person}: {label}",
        "basic_title": "Enkel vy",
        "basic_reconnecting": "Återansluter…",
        "basic_unpaired": "Den här skärmen är inte längre parkopplad.",
        "basic_no_board": (
            "Den här skärmen har ingen tavla än. Välj en i admin under Skärmar."
        ),
        "basic_unavailable": "Inte tillgänglig",
        "basic_not_allowed": "Inte tillåtet på den här skärmen",
        "basic_pin_not_set": "Kräver en vuxens PIN-kod: ställ in en under Konto i admin",
        "basic_failed": "Det gick inte. Försök igen.",
        "trash_tomorrow": "Soporna går ut i morgon",
        "trash_tomorrow_recycling": "Sopor och återvinning går ut i morgon",
        "trash_today": "Sopdag i dag",
        "trash_today_recycling": "Sopor och återvinning i dag",
        "trash_moved": "{line}, flyttad för helgdag",
        "okwake_night": "Fortfarande sovtid · upp {time}",
        "okwake_almost": "Nästan dags att gå upp · {time}",
        "okwake_ok": "Dags att gå upp",
        "basic_pin_title": "Ange PIN-koden",
        "basic_pin_wrong": "Fel PIN-kod: inget ändrades",
        "basic_pin_locked": "För många fel PIN-koder: försök igen senare",
        "basic_pin_locked_minutes": "För många fel PIN-koder: försök igen om {n} min",
        "basic_pin_locked_hours": "För många fel PIN-koder: försök igen om {n} tim",
        "basic_pin_ok": "OK",
        "basic_pin_cancel": "Avbryt",
        "basic_pin_delete": "Radera",
        "basic_battery_low": "Lågt",
        "basic_battery_ok": "Normalt",
        "pair_title": "Parkoppla den här skärmen",
        "login_wall": "Det här är en väggskärm: visa en kod",
        # The signed-in and account pages (#385, api/pages.py `signed_in_page`).
        "me_title": "Inloggad · Homeframe",
        "me_signed_in": "Du är inloggad som <strong>__NAME__</strong>.",
        "me_no_board": (
            "Be den som sköter Homeframe att välja en tavla åt dig. "
            "Den öppnas här av sig själv när det är gjort."
        ),
        "me_not_admin": "Administrationen är för den som sköter Homeframe.",
        "me_open_board": "Öppna din tavla",
        "me_account": "Ditt konto",
        "me_admin_pick": (
            "Välj en åt dig själv under <strong>People → Accounts</strong>"
            " i administrationen."
        ),
        "me_open_admin": "Öppna administrationen",
        "acct_title": "Konto · Homeframe",
        "acct_current": "Nuvarande lösenord",
        "acct_new": "Nytt lösenord",
        "acct_again": "Skriv det igen",
        "acct_hint": "Minst 12 tecken.",
        "acct_change": "Byt lösenord",
        "acct_sign_out": "Logga ut",
        "acct_short": "Använd minst 12 tecken.",
        "acct_mismatch": "De två nya lösenorden stämmer inte överens.",
        "acct_changed": "Lösenordet är bytt. Dina andra enheter är utloggade.",
        "acct_wrong": "Det är inte ditt nuvarande lösenord.",
        "acct_failed": "Lösenordet godtogs inte. Prova ett annat.",
        "acct_offline": "Kunde inte nå Homeframe. Försök igen.",
        "pair_new": "ny skärm",
        "pair_sub": (
            "På datorn eller telefonen där du hanterar Homeframe dyker den här skärmen upp "
            "av sig själv, i installationen och under <strong>Skärmar → Lägg till "
            "skärm</strong>. Tryck på <strong>Ställ in den</strong> där, eller skriv den "
            "här koden."
        ),
        "pair_asking": "Ber servern om en kod…",
        "pair_basic": (
            "Den här webbläsaren är för gammal för de fulla tavlorna, så skärmen visar "
            "den enkla vyn: tiden, vädret och rummets lampor."
        ),
        "pair_waiting": "Väntar på admin… Koden gäller i {time} till.",
        "pair_refused": "Servern sa nej.",
        "pair_unreachable": "Kunde inte nå servern.",
        "pair_retry": "Försöker igen strax…",
        "pair_paired": "Parkopplad. Öppnar skärmens tavla…",
        "pair_lost": "Tappade kontakten med servern en stund.",
        "pair_too_old": (
            "Den här webbläsaren är för gammal för Homeframe. Tavlorna kräver Safari 15.4 "
            "eller senare (en iPad Air 2, iPad mini 4 eller nyare kan uppdateras till "
            "iPadOS 15.8 i Inställningar → Allmänt → Programuppdatering) eller Chrome 93 "
            "eller senare. Den enkla vyn kräver iOS 12 eller senare."
        ),
        "old_title": "Den här webbläsaren är för gammal",
        "old_this": "den här skärmen",
        "old_sub": "Den här webbläsaren är för gammal för att visa en Homeframe-tavla.",
        "old_needs": (
            "Homeframe kräver <strong>Safari 15.4</strong> eller senare (iOS eller iPadOS "
            "15.4) eller <strong>Chrome 93</strong> eller senare."
        ),
        "old_newer": (
            "<strong>iPad Air 2, iPad mini 4 och nyare:</strong> uppdatera i Inställningar → "
            "Allmänt → Programuppdatering (de kan gå till iPadOS 15.8 eller senare) och "
            "öppna sedan den här sidan igen."
        ),
        "old_older": (
            "<strong>iPad Air (första generationen), iPad mini 2 och 3:</strong> de stannar "
            "på iOS 12 och kan inte visa de fulla tavlorna. Som skärm visar de den enkla "
            "vyn (tiden, vädret och rummets lampor): "
            "<a href=\"../pair\">parkoppla den här iPaden som skärm</a>."
        ),
        "old_android": (
            "<strong>Android:</strong> uppdatera Chrome eller Android System WebView från "
            "Play Butik."
        ),
        "old_after": "Öppna skärmens adress igen efter uppdateringen.",
        "console_warn": "{person}: {minutes} min speltid kvar",
        "console_warn_say": "Spara spelet snart. {console} har {minutes} min kvar i dag.",
        "console_up": "{person}: speltiden är slut",
        "console_up_say": "Dags att spara och sluta spela på {console}.",
        "console_up_off": "Spara nu. {console} stängs av om en minut.",
        "console_chores": "{person}: sysslor först, sedan {console}",
        "console_chores_say": "Gör klart dagens sysslor först. Sedan är {console} din.",
        "console_bedtime": "{person}: läggdags, speltiden är slut",
        "console_bedtime_say": "Det är läggdags. Dags att spara och sluta spela på {console}.",
        # Internet time (#345, internet/service.py): the heads-up on the kid's phone.
        "internet_warn": "{person}: {minutes} min internettid kvar",
        "internet_warn_say": "Runda av snart. Din internettid tar slut om {minutes} min.",
        "internet_up": "{person}: internettiden är slut",
        "internet_up_say": "Dags att sluta med internet för i dag.",
        "internet_up_off": "Runda av nu. Internet stängs av om en minut.",
        "internet_chores": "{person}: sysslor först, sedan internet",
        "internet_chores_say": "Gör klart dagens sysslor först. Sedan är internet ditt.",
        "internet_chores_off": (
            "Gör klart dagens sysslor först. Internet stängs av om en minut "
            "tills de är klara."
        ),
        "internet_bedtime": "{person}: läggdags, internet är avstängt",
        "internet_bedtime_say": "Det är läggdags. Dags att sluta med internet.",
        "internet_bedtime_off": "Det är läggdags. Internet stängs av om en minut.",
        "internet_paused": "{person}: internet är pausat",
        "internet_paused_say": "En vuxen har pausat ditt internet.",
        "internet_back": "{person}: internet är tillbaka",
        "internet_back_say": "En vuxen har satt på ditt internet igen.",
    },
}


def _parts(tag: str | None) -> tuple[str, str | None, str | None]:
    """(language, region, numbering system) of a tag, as far as it says them."""
    parts = canonical(tag or "en-US").split("-")
    region = nu = None
    for i, part in enumerate(parts[1:], start=1):
        if part == "u":
            rest = parts[i + 1:]
            if len(rest) >= 2 and rest[0] == "nu":
                nu = rest[1]
            break
        if (len(part) == 2 and part.isalpha()) or (len(part) == 3 and part.isdigit()):
            region = part
    return parts[0], region, nu


def language(tag: str | None) -> str:
    """The language whose words the face says: one in WORDS, else English.
    Chinese is "zh" (Simplified) or "zh-Hant" (Traditional)."""
    lang = _parts(tag)[0]
    if lang == "zh" and is_traditional_chinese(tag):
        return "zh-Hant"
    return lang if lang in WORDS else "en"


#: The languages written with Chinese characters: the date reads 10月31日 and
#: the 12-hour clock puts its mark first.
CJK_LANGUAGES = frozenset({"zh", "zh-Hant", "ja"})


def is_cjk(tag: str | None) -> bool:
    return language(tag) in CJK_LANGUAGES


def eink_tag(tag: str | None) -> str:
    """The tag an e-ink face says its words in: a Chinese or Japanese house
    keeps its region but says English, because the e-ink fonts have no CJK
    glyphs (the ESP32 screens carry them, in their configs)."""
    if not is_cjk(tag):
        return tag or "en-US"
    region = _parts(tag)[1]
    return f"en-{region}" if region else "en"


def is_rtl(tag: str | None) -> bool:
    return direction(tag) == "rtl"


def numbering(tag: str | None) -> str:
    """"arab" (Arabic-Indic digits) or "latn", as Intl picks for `tag`."""
    lang, region, nu = _parts(tag)
    if nu in ("arab", "latn"):
        return nu
    if lang == "ar" and region in _ARAB_DIGIT_REGIONS:
        return "arab"
    return "latn"


def digits(text: str, tag: str | None) -> str:
    """`text` with its digits (and a decimal point between two, and %) in the
    tag's numbering system; unchanged for Western digits.

    Western digits in a right-to-left language keep their % or ° on their
    right, as Intl does, with a left-to-right mark either side of it.
    """
    if not text:
        return text
    if numbering(tag) != "arab":
        if not is_rtl(tag):
            return text
        out = []
        for i, ch in enumerate(text):
            if ch in "%°" and i and text[i - 1].isdigit():
                out.append(f"\u200e{ch}\u200e")
            else:
                out.append(ch)
        return "".join(out)
    out = []
    for i, ch in enumerate(text):
        if ch == "." and 0 < i < len(text) - 1 and text[i - 1].isdigit() and text[i + 1].isdigit():
            out.append("٫")
        else:
            out.append(ch)
    return "".join(out).translate(_TO_ARABIC_INDIC)


def word(tag: str | None, key: str, **values: object) -> str:
    """One of the face's words in the tag's language, its numbers in its digits."""
    table = WORDS[language(tag)]
    text = table.get(key) or WORDS["en"][key]
    if values:
        text = text.format(**{k: digits(str(v), tag) for k, v in values.items()})
    return digits(text, tag)


def phrase(tag: str | None, key: str, **values: object) -> str:
    """One of the words with what the household wrote put in as it wrote it:
    a dinner's or a chore's name keeps its own digits (the calendar feed)."""
    table = WORDS[language(tag)]
    return (table.get(key) or WORDS["en"][key]).format(**values)


def day_and_date(moment: datetime, tag: str | None) -> tuple[str, str]:
    """("Saturday", "October 31"), ("Saturday", "31 October"), ("Samstag", "31. Oktober")
    or ("السبت", "31 أكتوبر")."""
    _, region, _ = _parts(tag)
    if is_cjk(tag):
        names = _JA_DAYS if language(tag) == "ja" else _ZH_DAYS
        return names[moment.weekday()], f"{moment.month}月{moment.day}日"
    if language(tag) == "ar":
        months = _AR_MONTHS_LEVANT if region in _LEVANT_REGIONS else _AR_MONTHS
        day = digits(str(moment.day), tag)
        return _AR_DAYS[moment.weekday()], f"{day} {months[moment.month - 1]}"
    if language(tag) == "de":
        months = _DE_MONTHS_AT if region == "AT" else _DE_MONTHS
        return _DE_DAYS[moment.weekday()], f"{moment.day}. {months[moment.month - 1]}"
    if language(tag) == "sv":
        return _SV_DAYS[moment.weekday()], f"{moment.day} {_SV_MONTHS[moment.month - 1]}"
    if region is not None and region not in _MONTH_FIRST_REGIONS:
        return moment.strftime("%A"), f"{moment.day} {moment.strftime('%B')}"
    return moment.strftime("%A"), f"{moment.strftime('%B')} {moment.day}"


def _short_cjk(moment: datetime, tag: str | None) -> str:
    names = {"ja": _JA_SHORT, "zh-Hant": _ZHT_SHORT}.get(language(tag), _ZH_SHORT)
    return names[moment.weekday()]


def short_day(moment: datetime, tag: str | None) -> str:
    """The day's short name: "Sat", "周六", "土"; Arabic (as CLDR) has no shorter than the name."""
    if is_cjk(tag):
        return _short_cjk(moment, tag)
    if language(tag) == "ar":
        return _AR_DAYS[moment.weekday()]
    if language(tag) == "de":
        return _DE_SHORT[moment.weekday()]
    if language(tag) == "sv":
        return _SV_SHORT[moment.weekday()]
    return moment.strftime("%A")[:3]


def weekday(moment: datetime, tag: str | None) -> str:
    """An event's day when it is not today or tomorrow: "Mon", "الاثنين", "周一", "月"."""
    if is_cjk(tag):
        return _short_cjk(moment, tag)
    if language(tag) == "ar":
        return _AR_DAYS[moment.weekday()]
    if language(tag) == "de":
        return _DE_SHORT[moment.weekday()]
    if language(tag) == "sv":
        return _SV_SHORT[moment.weekday()]
    return moment.strftime("%a")


def clock(moment: datetime, hour12: bool, tag: str | None = None) -> str:
    """"2:05 pm", "6 pm" or "18:00": how the face says a time; "2:05 م" in
    Arabic, "下午2:05" in Chinese and "午後2:05" in Japanese (mark first, minutes always)."""
    if hour12 and is_cjk(tag):
        suffix = word(tag, "am" if moment.hour < 12 else "pm")
        return f"{suffix}{moment.hour % 12 or 12}:{moment.minute:02d}"
    if not hour12:
        text = f"{moment.hour:02d}:{moment.minute:02d}"
    else:
        hour = moment.hour % 12 or 12
        suffix = word(tag, "am" if moment.hour < 12 else "pm")
        text = f"{hour} {suffix}" if moment.minute == 0 else f"{hour}:{moment.minute:02d} {suffix}"
    return digits(text, tag)


#: The fixed words an ESP32 screen is sent in some form: the date's and the
#: weather's, the clock's marks, and its own labels.
_SCREEN_KEYS = (
    "lights", "am", "pm", "high", "low", "today", "tomorrow", "now", "esp_light", "esp_scene",
    "esp_heat", "esp_music", "esp_alert", "clear-night", "cloudy", "exceptional", "fog", "hail",
    "lightning", "lightning-rainy", "partlycloudy", "pouring", "rainy", "snowy", "snowy-rainy",
    "sunny", "windy", "windy-variant", "sports_vs", "sports_at",
)


def screen_glyphs(tag: str | None) -> str:
    """The non-ASCII characters an ESP32 screen in a Chinese or Japanese house
    may be sent (its days, 月 and 日, the weather and its own labels), sorted, for
    the config's font; empty for every other language."""
    if not is_cjk(tag):
        return ""
    table = WORDS[language(tag)]
    days = _JA_DAYS if language(tag) == "ja" else _ZH_DAYS
    text = "".join(table[key] for key in _SCREEN_KEYS) + "".join(days) + "月日"
    return "".join(sorted({ch for ch in text if ord(ch) > 0x7F}))


def trash_line(tag: str | None, shown: dict | None) -> str | None:
    """Trash day as a line ("Trash goes out tomorrow"), from what
    standalone/trash.py `showing` says; None when nothing is due."""
    when = (shown or {}).get("when")
    if when not in ("today", "tomorrow"):
        return None
    key = f"trash_{when}" + ("_recycling" if shown.get("recycling") else "")
    line = word(tag, key)
    return word(tag, "trash_moved", line=line) if shown.get("moved") else line
