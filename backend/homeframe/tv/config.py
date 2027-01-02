"""Per-TV configuration: the generic starting point and the shape the app reads.

The hub is the source of truth; each TV gets its config pushed over its
WebSocket and caches it, so a TV keeps its layout with the hub down.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from homeframe.core.errors import Invalid
from homeframe.core.languages import validate_screen_locale

LAYOUTS = ["frame", "panel", "minimal"]
THEMES = ["night", "frost", "warm", "mono"]
#: The home screen's rows a TV can order (#310): New in Plex, Live TV, its apps.
HOME_ROWS = ("plex", "live_tv", "apps")
#: What a TV's screensaver can be on its own (#312): photos, or a clock face
#: (models/clock_face.py); "" follows its screensaver profile.
TV_CLOCK_FACES = ("photos", "classic", "big", "analog", "word", "flip", "night")


def clock_face_of(value: Any) -> str:
    """A TV's own screensaver pick, or "" (its screensaver's) for anything else."""
    return value if isinstance(value, str) and value in TV_CLOCK_FACES else ""


def home_rows_of(value: Any) -> list[str]:
    """The rows in the TV's order: each known one once, then any it left out."""
    listed = value if isinstance(value, list) else []
    picked = [r for r in listed if isinstance(r, str) and r in HOME_ROWS]
    ordered = list(dict.fromkeys(picked))
    return ordered + [r for r in HOME_ROWS if r not in ordered]


def home_rows_for(own: Any, house: Any) -> list[str]:
    """A TV's row order: its own where it set one, else the house's (Screens → The TV
    app, models/appearance.py `tv_home_rows`)."""
    return home_rows_of(own if isinstance(own, list) else house)


def qa(label: str, action: str, icon: str = "") -> dict[str, str]:
    return {"label": label, "action": action, "icon": icon}


BASE: dict[str, Any] = {
    "layout": "frame",
    "theme": "night",
    "accent": "#FFFFFF",
    "font": "inter",
    # Filled from Home Assistant when the TV is added (tv/defaults.py).
    "weather_entity": "",
    "calendars": [],
    # The usual Android TV apps; a tile only shows if the app is installed, so both
    # HBO Max packages (Max and the older HBO app) are listed.
    "favorites": [
        {"package": "com.google.android.youtube.tv", "icon": "glyph"},
        {"package": "com.plexapp.android", "icon": "glyph"},
        {"package": "com.apple.atve.androidtv.appletv", "icon": "glyph"},
        {"package": "com.silicondust.view", "icon": "glyph"},
        {"package": "com.netflix.ninja", "icon": "glyph"},
        {"package": "com.disney.disneyplus", "icon": "glyph"},
        {"package": "com.hulu.livingroomplus", "icon": "glyph"},
        {"package": "com.spotify.tv.android", "icon": "glyph"},
        {"package": "com.wbd.stream", "icon": "glyph"},
        {"package": "com.hbo.hbonow", "icon": "glyph"},
    ],
    "hidden_apps": [],
    "climate_entity": "",
    # This TV's own hidden calendar words, on top of the house's (Setup → Look).
    "calendar_hide": [],
    "camera_alert_mode": "pip",
    # How the TV reaches Home Assistant: its own token ("direct") or this server's socket
    # ("proxy", Phase 4). Set per TV in the admin; the app falls back to direct after 60 s.
    "ha_transport": "direct",
    "alerts": True,
    # Official weather alerts (tv/weather_alerts.py, #240), each off until the
    # TV's editor turns it on: the alert in effect said on the home screen's
    # alerts line and on the weather screen; the TV woken for a Severe or
    # Extreme one; and, for Extreme ones only, in its quiet hours too.
    "weather_alerts": False,
    "wake_for_weather": False,
    "wake_for_weather_at_night": False,
    "info_panel": [
        "alerts",
        "now_playing",
        "timers",
        "packages",
        "doors",
        "leave_by",
        "sun",
    ],
    "sensor_chips": [],
    "quick_controls": [],
    # Which cameras the TV shows (CAMERA_MODES): all of Frigate's, followed each time
    # a config is sent, or only the ones in `cameras`. Their addresses are not stored
    # either: they are FROM_FRIGATE, worked out when sent.
    "cameras_mode": "all",
    "cameras": [],
    # The cameras favourited on this TV (long-press a tile), in the order they were:
    # they come first in its grid, then the rest in Frigate's order.
    "camera_favorites": [],
    "wallpaper": {
        "albums": ["bundled"],
        "rotate_minutes": 30,
        "evening_albums": [],
        "evening_dim": True,
    },
    "calendar_names": {},
    "calendar_styles": {},
    "screensaver": {
        "albums": ["bundled"],
        "interval_seconds": 20,
        "effect": "crossfade_pan",
        "timeout_minutes": 10,
        "show_weather": True,
        "show_next_event": True,
        "memories": False,
    },
    "bedtime": {"enabled": False, "after": "22:00", "until": "06:00"},
    "guest_hide_personal": True,
    "watchlist_card": False,
    # A content row, off unless the TV turns it on in the editor.
    "new_in_plex": False,
    # The Jellyfin and Emby rows (#354): off unless the TV turns them on, like Plex's.
    "library_rows": False,
    # Titles requested in Overseerr/Seerr and not in Plex yet: a tab in the Plex row.
    "coming_soon": False,
    # The Live TV row (Tunarr's channels, #310): on, so connecting Tunarr is
    # all it takes; a TV with no Tunarr connected has no row to show.
    "live_tv": True,
    # Twitch's Live now row (#343): the followed channels streaming now, from Home
    # Assistant's Twitch integration. Off unless the TV turns it on; it sits with the
    # Live TV row in the row order (HomeRows.LIVE) and is hidden while nobody is live.
    "twitch_live": False,
    # A followed team's game in the home screen's info card (#311): on, a TV can hide it.
    "show_sports": True,
    # Its screensaver (#312): "" as its screensaver profile says (photos, or the
    # profile's clock face), "photos", or a clock face of its own (CLOCK_FACES).
    "clock_face": "",
    # "Change its photos later by" (#412): how much longer than the usual pace the
    # first photo change of its screensaver waits, in seconds.
    "photo_offset_seconds": 0,
    # Not "home_rows": the order of the home screen's rows (#310) is the house's
    # (models/appearance.py `tv_home_rows`) until a TV sets its own, top first
    # (`home_rows_for`); a row it leaves out keeps its place after them.
    "color_keys": {"red": "show_cameras"},
    "notes": True,
    # Room controls over any app (#398): a remote key opens a small panel of this
    # room's lights, scenes, speaker volume and thermostat over whatever plays.
    # Off unless the TV's editor turns it on; needs "Display over other apps".
    "room_controls": {"enabled": False, "key": "KEYCODE_BOOKMARK"},
    # The morning brief's and the night board's rotating line, one picked a day
    # ("{pets}" becomes the house's pet names). Empty: the app's own neutral lines.
    "morning_notes": [],
    "night_notes": [],
    "text_scale": 1.0,
    # The language this TV says its words in ("Language on this screen", #95);
    # None: the house's (core/languages.py `screen_choice`).
    "locale": None,
    "sounds": False,
    "resume_prompt": True,
    # Goodnight from this TV runs at once, so it asks first (the house's bedtime
    # script counts down from other rooms); off, it says it will count down.
    "goodnight_now": False,
    # The morning screen's check (health.py): `expected` is an entity that is on on
    # mornings it should show (a workday sensor, say; empty: never missed), and
    # `off_after` says the house turns this TV off once the screen's time is up.
    "morning_check": {"expected": "", "off_after": False},
}

# Read from Home Assistant each time a config is sent, unless the TV has its own
# (defaults.room_settings): the music card's speakers, the Music Assistant server
# they are on, and whether the room has a voice assistant.
DISCOVERED = ("music_players", "ma_entry", "voice_search")

# Worked out from the Frigate connection each time a config is sent
# (defaults.camera_addresses), so a TV follows a change of address: where it
# loads camera snapshots and where it plays their streams. A TV's own address
# wins; an empty one is no address of its own (TVs made before this stored an
# empty one each), and an empty address sent means no Frigate: no cameras.
FROM_FRIGATE = ("camera_stream_base", "camera_snapshot_base")
# Said on a TV's camera screens when it has no camera connection: why ("Cameras
# need Frigate: ..."), worked out with the addresses and never the TV's own.
CAMERA_MESSAGE = "camera_message"
# The same reason as a key the TV words in its own language ("no_frigate"; "" none).
CAMERA_MESSAGE_KEY = "camera_message_key"


# Which cameras a TV shows (`effective_cameras`). "all": every camera Frigate has on,
# in Frigate's order, so a camera added to Frigate reaches every TV without anyone
# editing them. "chosen": only the ones in its `cameras`, still in Frigate's order.
# A TV stored before the choice existed has no mode, and its list is kept as chosen
# (`camera_mode`): a list copied from Frigate when the TV was made and one a person
# narrowed look the same.
CAMERA_MODES = ("all", "chosen")


def camera_mode(cfg: dict[str, Any]) -> str:
    mode = cfg.get("cameras_mode")
    return mode if mode in CAMERA_MODES else "chosen"


def effective_cameras(cfg: dict[str, Any], frigate: list[str] | None) -> list[str]:
    """The cameras a TV shows, in its order: its favorites first, as it favourited them,
    then the rest in Frigate's order. `frigate` is the cameras Frigate has on, in its
    order (None: not known just now, Frigate unreachable since the server started). A
    chosen camera or a favorite Frigate no longer has, or has turned off, is left out
    while Frigate can say so; a favorite the TV does not show is not shown for it."""
    if camera_mode(cfg) == "all":
        shown = list(frigate or [])
    else:
        chosen = _names(cfg.get("cameras"))
        shown = chosen if frigate is None else [c for c in frigate if c in chosen]
    favorites = [c for c in _names(cfg.get("camera_favorites")) if c in shown]
    return favorites + [c for c in shown if c not in favorites]


def _names(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(c for c in value if isinstance(c, str) and c))


def clean_cameras(key: str, value: Any) -> list[str]:
    """A list of camera names, each once; anything else is refused."""
    if not isinstance(value, list) or not all(isinstance(c, str) for c in value):
        raise Invalid(f"{key} must be a list of camera names")
    if len(value) > MAX_CAMERAS:
        raise Invalid(f"{key}: at most {MAX_CAMERAS} cameras")
    return _names([c.strip()[:128] for c in value])


MAX_CAMERAS = 256


# What a TV keeps for its own room; everything else can come from another TV.
ROOM_KEYS = ("quick_actions", "music_player", "room_lights", "quick_controls", "climate_entity")


def default_config(room: str, facts: dict[str, Any] | None = None) -> dict[str, Any]:
    """A new TV's config: the generic base, then what the house has (tv/defaults.py)."""
    cfg = copy.deepcopy(BASE)
    cfg["quick_actions"] = []
    cfg["music_player"] = ""
    cfg["room_lights"] = []
    for key, value in (facts or {}).items():
        if value:
            cfg[key] = copy.deepcopy(value)
    return cfg


def copied_config(source: dict[str, Any], facts: dict[str, Any] | None = None) -> dict[str, Any]:
    """Another TV's settings for a new one, with this room's own bits from the house."""
    cfg = copy.deepcopy(source)
    fresh = default_config("", facts)
    for key in ROOM_KEYS:
        cfg[key] = fresh.get(key, cfg.get(key))
    # Not the other TV's own row order (#315): the new one follows the house's
    # (`home_rows_for`) until it picks one.
    cfg.pop("home_rows", None)
    # Nor its photos' start (#412): it is what keeps two screens apart.
    cfg["photo_offset_seconds"] = 0
    return cfg


def merge(cfg: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Shallow-merge an editor patch, validating the enums."""
    out = {**cfg, **patch}
    if out.get("layout") not in LAYOUTS:
        out["layout"] = "frame"
    if out.get("theme") not in THEMES:
        out["theme"] = "night"
    if "cameras_mode" in patch and patch["cameras_mode"] not in CAMERA_MODES:
        raise Invalid(f"cameras_mode must be one of {', '.join(CAMERA_MODES)}")
    for key in ("cameras", "camera_favorites"):
        if key in patch:
            out[key] = clean_cameras(key, patch[key])
    if "entities" in patch:
        out["entities"] = clean_entities(patch["entities"])
    for key in NOTE_LISTS:
        if key in patch:
            out[key] = clean_notes(key, patch[key])
    if "home_rows" in patch:
        # None: back to the house's order; a list: the TV's own, each row once.
        if patch["home_rows"] is None:
            out.pop("home_rows", None)
        elif isinstance(patch["home_rows"], list):
            out["home_rows"] = home_rows_of(patch["home_rows"])
        else:
            raise Invalid("home_rows must be a list of rows, or null for the house's order")
    for key in WEATHER_SWITCHES:
        if key in patch and not isinstance(patch[key], bool):
            raise Invalid(f"{key} must be true or false")
    if "photo_offset_seconds" in patch:
        out["photo_offset_seconds"] = clean_photo_offset(patch["photo_offset_seconds"])
    if "room_controls" in patch:
        out["room_controls"] = clean_room_controls(patch["room_controls"])
    if "other_input" in patch:
        # Alerts while another input is on (#340): None takes the setting away.
        from homeframe.tv import other_input

        cleaned = other_input.clean(patch["other_input"])
        if cleaned is None:
            out.pop("other_input", None)
        else:
            out["other_input"] = cleaned
    if "game_mode" in patch:
        # Game mode (#342): a scene while a console in the room plays; None takes it away.
        from homeframe.consoles import game_mode

        cleaned = game_mode.clean(patch["game_mode"])
        if cleaned is None:
            out.pop("game_mode", None)
        else:
            out["game_mode"] = cleaned
    if "locale" in patch:
        try:
            out["locale"] = validate_screen_locale(patch["locale"])
        except (TypeError, ValueError) as exc:
            raise Invalid(str(exc)) from exc
    return out


def clean_photo_offset(value: Any) -> int:
    """Seconds its first photo change waits (#412), as a screen's own
    (`Panel.photo_offset_seconds`); None is none."""
    if value is None:
        return 0
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 3600:
        raise Invalid("photo_offset_seconds must be a whole number of seconds from 0 to 3600")
    return value


#: A remote key Android names (KEYCODE_BOOKMARK, KEYCODE_PROG_RED, KEYCODE_F1, ...).
KEY_NAME = re.compile(r"KEYCODE_[A-Z0-9_]{1,40}")


def clean_room_controls(value: Any) -> dict[str, Any]:
    """Room controls over any app (#398): on or off, and the remote key that opens them."""
    if value is None:
        return copy.deepcopy(BASE["room_controls"])
    if not isinstance(value, dict):
        raise Invalid("room_controls must be an object")
    enabled = value.get("enabled", False)
    if not isinstance(enabled, bool):
        raise Invalid("room_controls.enabled must be true or false")
    key = value.get("key", BASE["room_controls"]["key"])
    if not isinstance(key, str) or not KEY_NAME.fullmatch(key.strip()):
        raise Invalid("room_controls.key must be a remote key name such as KEYCODE_BOOKMARK")
    return {"enabled": enabled, "key": key.strip()}


# The official weather alert switches (BASE): on or off, nothing else.
WEATHER_SWITCHES = ("weather_alerts", "wake_for_weather", "wake_for_weather_at_night")

# The morning and night notes a TV can be given (BASE): how many, and how long each.
NOTE_LISTS = ("morning_notes", "night_notes")
MAX_NOTES = 50
MAX_NOTE_CHARS = 200


def clean_notes(key: str, value: Any) -> list[str]:
    """A list of notes, trimmed, blank lines dropped; too many or too long is refused."""
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise Invalid(f"{key} must be a list of text lines")
    notes = [v.strip() for v in value if v.strip()]
    if len(notes) > MAX_NOTES:
        raise Invalid(f"{key}: at most {MAX_NOTES} notes")
    if any(len(v) > MAX_NOTE_CHARS for v in notes):
        raise Invalid(f"{key}: a note can be at most {MAX_NOTE_CHARS} characters")
    return notes


# --- the house's entities, by role ------------------------------------------------
#
# What the TV's info lines, morning and night briefs and one-press buttons read
# ("entities" in a TV's config). Every household names these differently, so none
# is built in: a role that is not set hides its line or button on the TV. A new
# TV starts from what Home Assistant has (tv/defaults.py, house_entities), and a
# TV made before the roles existed gets the same discovery filled in each time
# its config is sent (`effective_entities`), without rewriting what is stored.

# role -> its shape: "id" an entity id, "ids" a list of them, "text" free text,
# "rooms" a list of room ids, "map" {id: text}, or a dict of sub-fields (each an
# id, or "text") — "leave_by" is a list of those.
CAR_FIELDS = {"name": "text", "range": "id", "level": "id", "cable": "id", "charging": "id"}
BEDTIME_FIELDS = {"timer": "id", "lights_off_timer": "id", "room": "id"}
LEAVE_BY_FIELDS = {"sensor": "id", "works_today": "id", "person": "id", "name": "text"}
ENTITY_ROLES: dict[str, Any] = {
    "people": "ids",
    "person_rooms": "map",
    "alarms": "ids",
    "leave_by": [LEAVE_BY_FIELDS],
    "travel": "ids",
    "car": CAR_FIELDS,
    "packages": "id",
    "pets_fed": "id",
    "pets_fed_by": "id",
    "pet_names": "text",
    "front_lock": "id",
    "garage_door": "id",
    "door_sensors": "ids",
    "timers": "ids",
    # The timer the "10-minute timer" button starts (actions.room_timer).
    "quick_timer": "id",
    "laundry": "ids",
    "severe_weather": "id",
    "guest_mode": "id",
    "plex_new": "id",
    "plex_watchlist": "id",
    "room_lights_map": "id",
    "bedtime": BEDTIME_FIELDS,
    "names": "map",
    # Optional: a sensor a house's own YAML writes Home Assistant's TV commands
    # into, for a TV that cannot hear them from this server. Empty: none (the
    # server forwards `homeframe_command` events and the integration's services).
    "command_sensor": "id",
}


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _id(value: Any) -> str:
    value = _text(value)
    return value if "." in value else ""


def _list(value: Any, item: Any) -> list[Any]:
    if isinstance(value, (str, dict)):
        value = [value]
    if not isinstance(value, list):
        return []
    out: list[Any] = []
    for entry in (item(v) for v in value):
        if entry and entry not in out:
            out.append(entry)
    return out


def _fields(value: Any, fields: dict[str, str]) -> dict[str, str]:
    if not isinstance(value, dict):
        value = {}
    return {k: (_text if kind == "text" else _id)(value.get(k)) for k, kind in fields.items()}


def _leave_by(value: Any) -> dict[str, str] | None:
    entry = _fields({"sensor": value} if isinstance(value, str) else value, LEAVE_BY_FIELDS)
    return entry if entry["sensor"] else None


def _role(kind: Any, value: Any) -> Any:
    if kind == "id":
        return _id(value)
    if kind == "text":
        return _text(value)
    if kind == "ids":
        return _list(value, _id)
    if kind == "rooms":
        return _list(value, _text)
    if kind == "map":
        if not isinstance(value, dict):
            return {}
        return {str(k): _text(v) for k, v in value.items() if _text(v)}
    if isinstance(kind, list):
        return _list(value, _leave_by)
    return _fields(value, kind)


def normalize_entities(raw: Any) -> dict[str, Any]:
    """Every role, in the shape the TV parses (a wrong shape would cost it the whole config)."""
    raw = raw if isinstance(raw, dict) else {}
    out = {role: _role(kind, raw.get(role)) for role, kind in ENTITY_ROLES.items()}
    return out


def clean_entities(raw: Any) -> dict[str, Any]:
    """What an editor saved, in shape: only the roles it names (the rest stay discovered)."""
    raw = raw if isinstance(raw, dict) else {}
    return {
        role: _role(ENTITY_ROLES[role], value)
        for role, value in raw.items()
        if role in ENTITY_ROLES
    }


def effective_settings(cfg: dict[str, Any], found: dict[str, Any] | None) -> dict[str, Any]:
    """The config with what the house has now for the DISCOVERED settings it has not set
    (one set to empty counts: the house cleared it), and Frigate's addresses unless the TV
    has its own (FROM_FRIGATE)."""
    found = found or {}
    out = {**cfg, **{k: v for k, v in found.items() if k in DISCOVERED and k not in cfg}}
    for key in FROM_FRIGATE:
        out[key] = str(cfg.get(key) or found.get(key) or "")
    own_address = any(cfg.get(key) for key in FROM_FRIGATE)
    out[CAMERA_MESSAGE] = "" if own_address else str(found.get(CAMERA_MESSAGE) or "")
    out[CAMERA_MESSAGE_KEY] = "" if own_address else str(found.get(CAMERA_MESSAGE_KEY) or "")
    return out


def effective_entities(stored: Any, found: dict[str, Any] | None) -> dict[str, Any]:
    """A TV's roles: the ones it has set (an empty one counts: the house cleared it),
    and for the rest what Home Assistant has now."""
    stored = stored if isinstance(stored, dict) else {}
    return normalize_entities({**(found or {}), **stored})
