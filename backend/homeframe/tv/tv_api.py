"""What the TVs talk to (LAN listener, port 8520). Every request carries the TV's token.

Ported from the Homeframe hub byte-for-byte on the wire: same paths, same
messages, same status codes. A TV cannot tell which server it reached.

    WS  /api/tv/ws            the TV's persistent connection (pub/sub, see pubsub.py)
    GET /api/tv/config        config fallback for a TV that can't hold a socket
    GET /api/tv/images?for=wallpaper|screensaver   image refs for this TV
    GET /img/{ref}?size=4k|hd photo (u/<id>, i/<immich asset>, b/<bundled file>)
    GET /icon/{package}       custom app icon
    GET /plex/poster/{key}    a seasonal row's poster (seasons/), relayed from Plex once
    GET /plex/image/{key}/{kind}  a publisher row's poster or backdrop (seasons/feeds.py)
    GET /api/tv/plex/feed/{name}  the Plex rows / search results (seasons/feeds.py)
    GET /api/tv/live              the Live TV row: Tunarr's channels, now and next (tunarr/),
                                  and `groups`: the antenna's (hdhomerun/) then Tunarr's (#314)
    GET /api/tv/live/guide        the Live TV guide grid: each channel's next hours (tunarr/)
    GET /api/tv/live/sound/{id}.m3u8?t=   a Tunarr channel through Homeframe, its sound made
                                  AC-3 so every TV plays it (tunarr/sound.py)
    GET /api/tv/live/sound/{id}/segment.ts?src=&t=   one program of it, from one ffmpeg
    GET /seerr/poster/{file}  a request tile's poster, relayed from Overseerr's image proxy
    POST /api/tv/request      request a seasonal row's suggested title (seasons/requests.py)
    GET  /api/tv/seerr/search?q=      Search's "Not in your library · Request it"
                                      (overseerr/requesting.py)
    GET  /api/tv/seerr/show/{tmdb_id} a show's seasons, for "Which seasons?"
    POST /api/tv/seerr/request        request a title a search showed this TV

    POST /api/bridge/command   HA / voice brain -> TVs (X-Bridge-Token, a separate secret)
    POST /api/bridge/note      "leave a note on the TVs" by voice
"""

from __future__ import annotations

import asyncio
import copy
import datetime
import hashlib
import hmac
import json
import os
import re
import time
import uuid
from typing import Any

from fastapi import (
    APIRouter,
    Header,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from homeframe.core import asked_restarts
from homeframe.core.discovery import discovery_secret, proof
from homeframe.core.errors import Invalid
from homeframe.core.locale import house_locale, screen_language
from homeframe.core.logging import get_logger
from homeframe.core.screensavers import tv_block
from homeframe.core.timezone import house_zone_name
from homeframe.frigate.config import camera_label
from homeframe.media.live_tv import groups_of
from homeframe.models.appearance import Appearance
from homeframe.models.panel import clean_last_restart, clean_restarts, sane_vital
from homeframe.models.screensaver import Screensaver
from homeframe.overseerr.client import OverseerrError
from homeframe.pictures import library
from homeframe.pictures.rules import PhotoRules
from homeframe.tunarr import sound as live_sound
from homeframe.tunarr.client import TunarrError
from homeframe.tunarr.service import HALF_HOUR_MS as TUNARR_HALF_HOUR_MS
from homeframe.tunarr.service import stream_url as tunarr_stream_url
from homeframe.tv import (
    activity,
    config,
    defaults,
    ha_proxy,
    handover,
    health,
    icons,
    migrate,
    notes,
)
from homeframe.tv import platform as tv_platform
from homeframe.tv import store as db
from homeframe.tv.acks import acks
from homeframe.tv.pubsub import hub

router = APIRouter()
log = get_logger(__name__)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# What a TV may change about itself from its own Settings screen and app menus.
TV_EDITABLE = {
    "favorites",
    "hidden_apps",
    "layout",
    "theme",
    "accent",
    "wallpaper",
    # Not "screensaver": it is the TV's profile (models/screensaver.py), shared
    # with other screens and set in the admin; a TV's own edit would be
    # overwritten on its next config, or change every screen on the profile.
    "new_in_plex",
    "library_rows",
    "coming_soon",
    "live_tv",
    # Twitch's Live now row (#343): off unless turned on, like the Plex row.
    "twitch_live",
    "show_sports",
    # Its own screensaver face (#312): "" its screensaver's, "photos", or a clock face.
    "clock_face",
    # The order of its home screen's rows (#310): Plex, Live TV, apps. Set on the
    # TV, it is the TV's own from then on (config.py `home_rows_for`).
    "home_rows",
    "bedtime",
    "info_panel",
    "calendars",
    "watchlist_card",
    "notes",
    "camera_alert_mode",
    "alerts",
    "room_lights",
    "calendar_hide",
    "sleep_keys",
    "quick_actions",
    "text_scale",
    "sounds",
    "resume_prompt",
    "calendar_names",
    "calendar_styles",
    # Long-press a camera tile: its favorites lead this TV's grid (config.effective_cameras).
    "camera_favorites",
}


def activity_webhook_file() -> str:
    return db.path("activity-webhook")


def bridge_token_file() -> str:
    return db.path("bridge-token")


def _deep(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Nested dicts (wallpaper, screensaver, bedtime) merge key by key."""
    out = dict(patch)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            out[k] = {**base[k], **v}
    return out


def tv_for_token(token: str | None) -> dict[str, Any]:
    if not token:
        raise HTTPException(401, "missing device token")
    presented = token_hash(token)
    # Its token, or one handed over and not yet used (promoted on this first use:
    # tv/handover.py), so a hand-over that never reached the TV can't lock it out.
    row = handover.match(presented)
    if row is None and (moving := migrate.tv_for_pending(presented)):
        # The new app of a TV moving to the current app id (migrate.py).
        row = next(iter(db.q("select * from tvs where id = ?", moving)), None)
    if row is None:
        raise HTTPException(401, "unknown device token")
    return row


def cameras_allowed(tv: dict[str, Any], path: str | None = None) -> bool:
    """Whether this TV's profile includes the cameras (a Guest TV's does not, as a
    Guest screen is refused /api/frigate/: permissions/http.py). With `path`, a
    refusal is written down as the screens' routes are (Permissions.check_route)."""
    if permissions is None:
        return True
    caller = f"tv:{tv['id']}"
    try:
        if path is not None:
            return permissions.check_route(caller, ["cameras"], path) is None
        return all(policy.cameras for policy in permissions.policies_for(caller))
    except Exception:  # noqa: BLE001 - an unreadable profile shows no camera
        log.exception("tv_camera_access_unread", tv=tv["id"])
        return False


#: What a TV is told about the cameras; all of it left empty for one that may not see them.
CAMERA_KEYS_EMPTY: dict[str, Any] = {
    "cameras": [], "camera_favorites": [], "camera_stream_base": "",
    "camera_snapshot_base": "", "camera_live_base": "",
}


def notes_for(room: str) -> list[dict[str, Any]]:
    return notes.for_room(room)


# The screensaver profiles (storage/screensavers.py), bound at startup by
# tv/server.py; a bare TV app (tests) gets the built-in default.
screensavers: Any = None
# The house's appearance record (calendar_hide), bound at startup.
appearance: Any = None
# What a TV is told about finding this server (tv/connection.py) and the
# install's discovery secret (core/discovery.py), bound at startup.
connection: Any = None
secret_store: Any = None
# The seasonal Plex rows (seasons/service.SeasonalRows), bound at startup; none in a bare TV app.
seasonal: Any = None
# Seerr search and requests for the TVs' Search (overseerr/requesting.MediaRequests), bound at
# startup; none in a bare TV app, whose Search then has no request section.
seerr: Any = None
# The house's profiles (permissions/service.py), bound at startup: what music a
# Guest TV may use (#106). None in a bare TV app: every TV has full music.
permissions: Any = None
# The house publisher's Plex rows and their artwork (seasons/feeds.PlexFeeds), bound at startup.
plex_feeds: Any = None
# Who fills those rows, and this server building them (seasons/rows_source.PlexRowsSource).
plex_rows: Any = None
# Jellyfin and Emby (#354, mediaserver/service.MediaServers), bound at startup; none in a
# bare TV app, whose TVs then have no library rows.
media_servers: Any = None
# Tunarr's live channels (tunarr/service.TunarrService), bound at startup; none in a bare TV app.
live_tv: Any = None
# Who of the followed Twitch channels is live (#343, media/twitch.TwitchLive), from Home
# Assistant's Twitch sensors; bound at startup, none in a bare TV app.
twitch: Any = None
# The antenna's channels (hdhomerun/service.HdhrService), bound at startup: the
# row's first group (#314).
antenna: Any = None
# The household's camera names (Connections → Camera names), bound at startup.
camera_names: Any = None
# The names given under People, by entity id (`named_people`), bound at startup.
people_names: Any = None
# The theme library (themes/store.py), bound at startup: the world this TV
# wears (its own "tv:<id>", else its room's, else the house's), in its bundle.
themes: Any = None
# The cameras each TV was last sent (tvs.push_camera_changes): a change to Frigate's
# list is sent to the TVs it changes.
cameras_sent: dict[str, list[str]] = {}


# The morning brief for a TV's room (brief/service.py `for_room`), bound at
# startup; a bare TV app (tests) has none and its TVs get no brief.
morning_brief: Any = None
# How long a config push waits for the brief before going without it.
BRIEF_SECONDS = 5.0


def _free_mb(value: Any) -> float | None:
    """A TV's free storage in MB, or None when it did not say a usable number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < 1e8:
        return None
    return round(float(value), 1)


async def brief_for(tv: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any] | None:
    """The brief this TV's morning screen shows: the one person in its room
    (where is everyone), else the house's (brief/assemble.py, who sees whose)."""
    if morning_brief is None:
        return None
    try:
        calendars = list(cfg.get("calendars") or [])
        weather = cfg.get("weather_entity") or None
        return await asyncio.wait_for(morning_brief(tv["room"], calendars, weather), BRIEF_SECONDS)
    except Exception:  # noqa: BLE001 - the TV draws its own morning without it
        log.info("tv_brief_failed", tv=tv["id"])
        return None


# The trip countdown (trips/service.py `next`), bound at startup; a bare TV app
# (tests) has none and its TVs get no countdown.
trip_countdown: Any = None
# The official weather alerts a TV's config carries (tv/weather_alerts.py
# `for_tv`, #240): [] for a TV that does not show them. Bound at startup.
weather_alerts: Any = None
# Trash day as the screens say it now (standalone/trash.py `showing`, with its
# words in a language: `trash_now(tag)`), bound at startup; None in a bare app.
trash_now: Any = None


def trash_for(cfg: dict[str, Any], tag: str | None) -> dict[str, Any] | None:
    """Trash day for a TV that shows it on its info card (#136): an opt-in
    line, `trash` in `info_panel`; None for every other TV."""
    if trash_now is None or "trash" not in (cfg.get("info_panel") or []):
        return None
    try:
        return trash_now(tag)
    except Exception:  # noqa: BLE001 - a config without trash day is still a config
        log.info("tv_trash_failed")
        return None


# Packages as the screens say them now (deliveries/service.py `tv_line(tag)`:
# `{text, porch}` or None), bound at startup; None in a bare app.
packages_now: Any = None


def packages_for(cfg: dict[str, Any], tag: str | None) -> dict[str, Any] | None:
    """Packages for a TV whose info card shows them (#348), `packages` in
    `info_panel`: the server's own line with the feature on, None otherwise
    (the TV then reads the older packages entity, if it has one)."""
    if packages_now is None or "packages" not in (cfg.get("info_panel") or []):
        return None
    try:
        return packages_now(tag)
    except Exception:  # noqa: BLE001 - a config without packages is still a config
        log.info("tv_packages_failed")
        return None


# Energy on the screens (energy/service.py `tv_line(tag)`, #347): the home
# screen's line in a language, bound at startup; None in a bare app.
energy_now: Any = None


def energy_for(cfg: dict[str, Any], tag: str | None) -> dict[str, Any] | None:
    """Energy's line for a TV that shows it on its info card: `energy` in
    `info_panel`; None for every other TV, with the feature off, or with
    nothing worth saying (the car done charging, a good time to run the
    dishwasher, a day well over normal)."""
    if energy_now is None or "energy" not in (cfg.get("info_panel") or []):
        return None
    try:
        return energy_now(tag)
    except Exception:  # noqa: BLE001 - a config without energy is still a config
        log.info("tv_energy_failed")
        return None


# Air quality, pollen and UV (air/service.py `line(tag)`, #371): the most
# pressing line in a language, bound at startup; None in a bare app.
air_now: Any = None


def air_for(cfg: dict[str, Any], tag: str | None) -> dict[str, Any] | None:
    """The air's line for a TV that shows it on its info card: `air` in
    `info_panel`; None for every other TV, with the feature off, or with the
    air, pollen and UV all fine."""
    if air_now is None or "air" not in (cfg.get("info_panel") or []):
        return None
    try:
        return air_now(tag)
    except Exception:  # noqa: BLE001 - a config without the air is still a config
        log.info("tv_air_failed")
        return None


async def trip_for() -> dict[str, Any] | None:
    """The house's next trip, as every screen says it, or None."""
    if trip_countdown is None:
        return None
    try:
        return await asyncio.wait_for(trip_countdown(), BRIEF_SECONDS)
    except Exception:  # noqa: BLE001 - a config without the countdown is still a config
        log.info("tv_trip_failed")
        return None


def _screensavers() -> Any:
    if screensavers is None:
        class _Default:
            def resolve(self, _id: str | None) -> Screensaver:
                return Screensaver(id="default", name="Default", albums=["bundled"], style="frame",
                                   interval_seconds=20, start_after_minutes=10)
        return _Default()
    return screensavers


#: Enough of the family's own photos that they lead the show.
MEMORIES_LEAD = 6


def mix_memories(memories: list[str], albums: list[str]) -> list[str]:
    """The screensaver's order. With enough photos from around this date, they lead:
    two of them, then one from the albums. With only a few, the albums lead and a
    memory comes every third photo, so a handful is not looped on its own."""
    if not memories:
        return albums
    if not albums:
        return memories
    mixed: list[str] = []
    if len(memories) >= MEMORIES_LEAD:
        for i, ref in enumerate(memories):
            mixed.append(ref)
            if i % 2 == 1:
                mixed.append(albums[(i // 2) % len(albums)])
        return mixed
    for i, ref in enumerate(albums):
        mixed.append(ref)
        if i % 2 == 1:
            mixed.append(memories[(i // 2) % len(memories)])
    return mixed


def access_for(tv: dict[str, Any], cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """What this TV may use, as a wall's hello says it: the music (#106, #67),
    `music` full, queue or none, and `play_next` (queue only's one option);
    and what it may switch (#66, tv/access.py): `profile`, `doors` "status"
    or "full", `blocked` (things it may never switch) and `ask`. The server
    refuses the rest whatever the TV draws; this is so it doesn't draw it."""
    from homeframe.tv import access

    if permissions is None:
        return {"music": "full", "play_next": True, **access.OPEN}
    said = permissions.music_access(f"tv:{tv['id']}")
    ctx = getattr(permissions, "ctx", None)
    return {"music": said["level"], "play_next": bool(said["play_next"]),
            **access.access_for(permissions, ctx, tv, cfg or {})}


def world_for(tv: dict[str, Any]) -> dict[str, Any] | None:
    if themes is None:
        return None
    try:
        return themes.for_tv(tv_id=tv["id"], room_id=tv["room"])
    except Exception:  # noqa: BLE001 - a TV without its theme still gets its config
        log.exception("tv_world_failed", tv=tv["id"])
        return None


def _room_photos(tv: dict[str, Any]) -> Any:
    """The photos of this TV's room (#122), or None: the room has none, or
    this is a bare TV app with no rooms to ask."""
    ctx = getattr(permissions, "ctx", None)
    if ctx is None:
        return None
    try:
        from homeframe.core import frames

        return frames.room_plan(ctx, tv["room"])
    except Exception:  # noqa: BLE001 - a TV without its room's photos shows its own
        log.exception("tv_room_photos_failed")
        return None


def _board_pages(tv: dict[str, Any]) -> list[dict[str, Any]]:
    """The named pages of this TV's room board (tv/board_pages.py), or []."""
    ctx = getattr(permissions, "ctx", None)
    if ctx is None:
        return []
    from homeframe.tv import board_pages

    return board_pages.for_room(ctx, str(tv.get("room") or ""))


def named_people() -> dict[str, str]:
    """What the house calls its people (People → the name), for those it renamed;
    the rest go by Home Assistant's name."""
    return people_names() if people_names is not None else {}


def photo_plan_for(tv: dict[str, Any]) -> tuple[list[str], list[str], PhotoRules]:
    """(album ids, people left out, photo rules) of a TV's screensaver, its
    room's photos where the room has some: the photos it shows (`bundle_for`),
    for a game that asks about them (games/photos.py)."""
    cfg = json.loads(tv["config"])
    profile = _screensavers().resolve(cfg.get("screensaver_id"))
    block = tv_block(profile, cfg.get("screensaver"))
    albums = list(block.get("albums") or ["bundled"])
    leave_out = list(block.get("leave_out") or [])
    rules = getattr(profile, "rules", None) or PhotoRules()
    room_photos = _room_photos(tv)
    if room_photos is not None:
        albums = list(room_photos.albums) or ["bundled"]
        leave_out = list(room_photos.options.leave_out)
        rules = room_photos.options.rules
    return albums, leave_out, rules


async def bundle_for(tv: dict[str, Any]) -> dict[str, Any]:
    """Everything a TV needs to draw itself: config + resolved image lists + notes."""
    cfg = json.loads(tv["config"])
    # The TV's screensaver is its profile (models/screensaver.py), not its own block.
    profile = _screensavers().resolve(cfg.get("screensaver_id"))
    cfg["screensaver"] = tv_block(profile, cfg.get("screensaver"))
    # The house's time zone for its clock faces (#312), as every screen's clock;
    # "" when nobody chose one, and the TV keeps its own.
    cfg["screensaver"]["time_zone"] = house_zone_name() or ""
    cfg["clock_face"] = config.clock_face_of(cfg.get("clock_face"))
    # Its row order, or the house's (Screens → The TV app) where it has none of its own.
    house_rows = appearance.get().tv_home_rows if appearance is not None else None
    # The TV's Settings → Row order shows "House default" (and which order that is)
    # while it has none of its own (#315).
    cfg["home_rows_own"] = isinstance(cfg.get("home_rows"), list)
    cfg["house_home_rows"] = config.home_rows_of(house_rows)
    cfg["home_rows"] = config.home_rows_for(cfg.get("home_rows"), house_rows)
    # Its photo filters (favorites only, a rating, archived left out: #122),
    # and its room's photos where the room has some (core/frames.py `room_plan`).
    photo_rules = getattr(profile, "rules", None) or PhotoRules()
    room_photos = _room_photos(tv)
    if room_photos is not None:
        cfg["screensaver"]["albums"] = list(room_photos.albums) or ["bundled"]
        cfg["screensaver"]["leave_out"] = list(room_photos.options.leave_out)
        photo_rules = room_photos.options.rules
    # The house's hidden calendar words (Setup → Look) on top of this TV's own.
    if appearance is not None:
        house = appearance.get().calendar_hide
        cfg["calendar_hide"] = list(dict.fromkeys([*house, *(cfg.get("calendar_hide") or [])]))
    # The house's entities by role; the ones this TV has not set, from what HA has now
    # (a TV made before the roles existed keeps its stored config as it was).
    # New in Plex is this server's own entity while it builds the Plex rows (rows_source.py).
    found = defaults.found_entities()
    if plex_rows is not None:
        found = plex_rows.tv_entities(found)
    cfg["entities"] = config.effective_entities(cfg.get("entities"), found)
    # Its people by the names under People, as every other screen says them; a name this
    # TV has of its own still wins. Sent, not stored, so a rename is never left behind.
    named = named_people()
    cfg["entities"]["names"] = {
        **{p: named[p] for p in cfg["entities"]["people"] if p in named},
        **cfg["entities"]["names"],
    }
    cfg = config.effective_settings(cfg, defaults.found_settings(tv["room"]))
    # Its room board's named pages (#309): the home screen's Pages row; none for a
    # board of one page. Sent, not stored, so a change on the board shows at once.
    cfg["pages"] = _board_pages(tv)
    # A Kid or Guest TV (#66): without the quick controls and buttons it may never use.
    from homeframe.tv import access as tv_access

    cfg = tv_access.shape_config(permissions, tv, cfg)
    # ... and through this server to Home Assistant, never its own token (#113).
    cfg = tv_access.guard_transport(permissions, tv, cfg)
    # The house's own words: its sleep entity (Setup → Look → Night) and its camera names.
    if appearance is not None:
        look = appearance.get()
        cfg["sleep_entity"] = look.sleep_entity or ""
        cfg["asleep_states"] = list(look.asleep_states)
        cfg["drowsy_states"] = list(look.drowsy_states)
    # Its language and units (#95): its own, else the house's; the app sets it as its own.
    language = screen_language(appearance.get() if appearance is not None else Appearance(),
                               cfg.get("locale"))
    # Its cameras: Frigate's, or the ones it chose of them (config.CAMERA_MODES), each by
    # the household's name (Connections → Camera names) else Frigate's made readable,
    # so the grid, the alert pop-ups and a camera the voice opens all say the same.
    frigate = await defaults.house_cameras()
    cfg["cameras_mode"] = config.camera_mode(cfg)
    cfg["cameras"] = config.effective_cameras(cfg, frigate)
    cameras_sent[tv["id"]] = cfg["cameras"]
    # Live video as HLS through this server, for a TV that plays nothing else (tvOS).
    cfg["camera_live_base"] = defaults.live_base()
    names = camera_names() if camera_names is not None else {}
    cfg["camera_names"] = {
        **names, **{c: camera_label(c, names) for c in [*(frigate or []), *cfg["cameras"]]}
    }
    if not cameras_allowed(tv):
        # A profile without the cameras (Guest): no camera, and no address to reach one
        # (the RTSP base can carry go2rtc's login).
        cfg.update(copy.deepcopy(CAMERA_KEYS_EMPTY))
        cfg["camera_names"] = {}
        cameras_sent[tv["id"]] = []
    # Optional: a Home Assistant webhook the TV also posts what it is doing to, for a
    # house whose own YAML reads it (tv/activity.py has the built-in way).
    webhook = _setting("activity_webhook", activity_webhook_file())
    if webhook:
        cfg["activity_webhook"] = "homeframe_activity_" + webhook
    # The house's own scripts for the TV's actions (ha/hooks.py, tv/actions.py): the
    # TV shows the buttons only a hook makes possible, and calls a hook itself
    # when this server cannot be reached.
    hooks = ha_hooks() if ha_hooks is not None else {}
    cfg["hooks"] = {k: v for k, v in hooks.items() if k.startswith("tv_")}
    # Plex search and Mark watched / Hide without the house's scripts: answered here
    # (tv/actions.py), so the TV gets a stand-in name that turns its menu items on.
    if plex_rows is not None:
        cfg["hooks"] = plex_rows.tv_hooks(cfg["hooks"])
    # "Ask the speaker" needs only a voice assistant in the room: the TV asks this
    # server (api/voice.py, a bounded search listen) and gets the words back itself.
    # It no longer needs the house's `tv_listen` script, whose full assistant listen
    # ran ~18 s on silence (2026-11-27).
    cfg["voice_search"] = bool(cfg.get("voice_search"))
    brief = await brief_for(tv, cfg)
    world = world_for(tv)
    trip = await trip_for()
    house_look = appearance.get() if appearance is not None else Appearance()
    trash = trash_for(cfg, house_locale(house_look, screen=cfg.get("locale")))
    packages = packages_for(cfg, house_locale(house_look, screen=cfg.get("locale")))
    energy = energy_for(cfg, house_locale(house_look, screen=cfg.get("locale")))
    air = air_for(cfg, house_locale(house_look, screen=cfg.get("locale")))
    saver = await library.album_items(cfg.get("screensaver", {}).get("albums", ["bundled"]))
    # What each captioned picture's line says (pictures/captions.py): the TV app
    # words it in its own language; `screensaver_captions` is the English line
    # for an app too old to (#240).
    captions: dict[str, dict[str, Any]] = {}
    if cfg.get("screensaver", {}).get("memories"):
        # Photos from around this date in past years, captioned with when.
        mems = await library.immich_memories()
        captions = dict(mems)
        saver = mix_memories([r for r, _ in mems], saver)
    # The people this screensaver leaves out (#83), memories included.
    saver = await library.leave_out(saver, cfg.get("screensaver", {}).get("leave_out") or [])
    # The kids' drawings among them (an album marked "Drawings by", #240).
    from homeframe.core import frames
    from homeframe.pictures import captions as caption_facts
    from homeframe.pictures import drawings, shape, tv_show
    from homeframe.pictures import rules as rules_of
    from homeframe.tv import photo_turns

    drawn = await drawings.of_albums(cfg.get("screensaver", {}).get("albums", ["bundled"]))
    arranged = bool(photo_rules.favor_recent or photo_rules.leads or drawn)
    shapes: dict[str, Any] = {}
    if photo_rules.filters or arranged:
        shapes = await asyncio.to_thread(shape.shapes_for, library.cache_dir(), saver)
    if photo_rules.filters:
        # They judge photos; a drawing is left alone.
        passed = set(rules_of.keep([ref for ref in saver if ref not in drawn], shapes,
                                   photo_rules))
        saver = [ref for ref in saver if ref in drawn or ref in passed]
    # In a room that spreads its photos (#412, photo_turns.py): its own share of them,
    # unless that leaves it nothing to change to, and its place among the screens.
    day = datetime.date.today()
    turn = photo_turns.turn_of(getattr(permissions, "ctx", None), tv)
    if turn is not None:
        mine = await frames.turn_share(*turn, day.toordinal())
        share = [ref for ref in saver if ref in mine]
        if len(set(share)) >= 2:
            saver = share
    photo_turns.note_sent(tv["id"], turn, day)
    kept = set(saver)
    captions = {ref: words for ref, words in captions.items() if ref in kept}
    show: dict[str, Any] = {}
    if photo_rules.no_repeats or arranged:
        # The order the photo rules ask for, as a wall gets it (pictures/tv_show.py).
        today = day
        birthdays = (await library.immich_birthdays(
            today, tuple(cfg.get("screensaver", {}).get("leave_out") or ()))
            if photo_rules.birthdays else {})
        saver, said, show = tv_show.arrange(
            saver, shapes, photo_rules, today=today,
            salt=f"tv:{tv['id']}:{today.isoformat()}", birthdays=birthdays, who=drawn)
        captions = {**captions, **said}
    # When its photos change (#412), as a wall's manifest says it: so long after it
    # starts, or its place in the turn by the server's clock (said here too).
    if turn is not None:
        show = {**show, "turn": {"place": turn[0], "of": len(turn[1])},
                "at_ms": int(time.time() * 1000)}
    elif offset := int(cfg.get("photo_offset_seconds") or 0):
        show = {**show, "offset_seconds": offset}
    official = weather_alerts(cfg) if weather_alerts is not None else []
    return {
        "type": "config",
        "tv": {"id": tv["id"], "room": tv["room"], "name": tv["name"]},
        # Where this server is now, so a TV follows a change of address while
        # it can still reach the old one, and the secret a server it finds on
        # the network must prove it holds before the TV moves to it.
        "hub_url": connection.hub_url() if connection is not None else "",
        "discovery_secret": discovery_secret(secret_store) if secret_store is not None else "",
        "config": cfg,
        "language": language,
        "wallpapers": await library.album_items(
            cfg.get("wallpaper", {}).get("albums", ["bundled"])
        ),
        "wallpapers_evening": await library.album_items(
            cfg.get("wallpaper", {}).get("evening_albums") or []
        ),
        "screensaver": saver,
        "screensaver_captions": {
            ref: caption_facts.words(parts) for ref, parts in captions.items()
        },
        "screensaver_caption_parts": captions,
        # How to walk it (#240): no repeats, the server's order, the pictures
        # shown whole. Absent, the TV walks it as it always has.
        **({"screensaver_show": show} if show else {}),
        "custom_icons": [r["package"] for r in db.q("select package from icons")],
        "notes": notes_for(tv["room"]) if cfg.get("notes", True) else [],
        # The theme it wears (themes/tv.py), for an app that knows it: an older
        # app reads config.theme/accent as before, and with no `world` (an old
        # server, no theme library) the app draws exactly as it always has.
        **({"world": world} if world else {}),
        # The morning screen's brief (MorningUi.kt); absent, it draws the house's.
        **({"brief": brief} if brief else {}),
        # The house's next trip (trips/): "Vietnam in 4 days", on Up next and the morning screen.
        **({"trip": trip} if trip else {}),
        # Trash day (#136), for a TV whose info card shows it: "Trash goes out tomorrow".
        **({"trash": trash} if trash else {}),
        # Packages (#348), for a TV whose info card shows them: "2 packages today".
        **({"packages": packages} if packages else {}),
        # Energy (#347), for a TV whose info card shows it: "The car is done charging".
        **({"energy": energy} if energy else {}),
        # The air, pollen and UV (#371), for a TV whose info card shows it.
        **({"air": air} if air else {}),
        # Official weather alerts in effect (tv/weather_alerts.py, #240), for a TV
        # that shows them; absent for every other TV and when there is none.
        **({"weather_alerts": official} if official else {}),
        # "For Halloween" and the like: only while a season is on and has the titles for it.
        "seasonal": seasonal.rows() if seasonal is not None else [],
        # The house's Jellyfin and Emby servers (#354): which app opens their titles. A
        # TV shows their rows when its `library_rows` is on (GET /api/tv/library).
        "media_servers": media_servers.servers() if media_servers is not None else [],
        # Home Assistant has Twitch's sensors (#343): the TV's Settings offers the Live now row.
        "twitch": twitch is not None and twitch.has_sensors(),
        # Requested in Overseerr and not in Plex yet, for a TV that shows it.
        "coming_soon": seasonal.coming_soon()
        if seasonal is not None and cfg.get("coming_soon") else [],
        # Search's "Not in your library · Request it": shown only with Seerr set up, and
        # whether this TV may request (a Kid or Guest TV may look, not ask: why, in words).
        "seerr": seerr.for_tv(tv["id"]) if seerr is not None
        else {"search": False, "request": False, "why": ""},
        # The music it may use (#106): a Guest TV sees what plays and the queue, and adds songs.
        "access": access_for(tv, cfg),
        # Its sleep timer (tv/actions.py), and what the other TVs are doing (tv/activity.py).
        "sleep_timer_ends": tv_actions.sleep_ends(tv["id"]) if tv_actions is not None else 0,
        "tv_activity": activity.others(tv["id"]),
        # Who's watching and each kid's TV time today (#344, kid_time.py); only for a
        # TV the admin set to ask.
        **({"kid_time": kids} if (kids := _kid_time(tv)) else {}),
        # The guests' Wi-Fi screen (#370): only on a TV that shows it.
        **({"wifi": True} if _wifi_here(tv) else {}),
        # Games with phones as controllers (#355): a Games button on Home, and
        # whether the house counts games as a kid's TV time (games_tv_time).
        **_games_here(),
    }


def _games_here() -> dict[str, bool]:
    """The TV's Games keys (games/, #355): `games` when the house turned Games
    on (the game page is asked for when it opens, `tv_game`, with a one-use
    ticket), and `games_tv_time` when the house counts the Games screen as a
    kid's TV time (the TV gates and counts it as an app: KidTime.kt). Neither
    when Games is off."""
    ctx = getattr(permissions, "ctx", None)
    if ctx is None:
        return {}
    try:
        from homeframe.api.games import _on
        from homeframe.games import store as games_store

        if not _on(ctx):
            return {}
        return {"games": True,
                **({"games_tv_time": True} if games_store.settings(ctx).counts_as_tv_time else {})}
    except Exception:  # noqa: BLE001 - a TV still gets its config
        log.exception("tv_games_unread")
        return {}


def game_answer(ctx: Any, tv_id: str, host: str | None) -> dict[str, Any]:
    """The answer to a TV's `tv_game`: its game page on the server's web port,
    on the address the TV reached this listener at (so the app's same-host
    check holds), with a one-use ticket for this TV."""
    from homeframe.api.games import _on
    from homeframe.games.sessions import games_of

    if not _on(ctx):
        return {"ok": False, "error": "Games are off"}
    if not host:
        return {"ok": False, "error": "No address"}
    ticket = games_of(ctx).ticket(f"tv:{tv_id}")
    name = f"[{host}]" if ":" in host else host
    return {"ok": True, "url": f"http://{name}:{ctx.settings.port}/games/screen?ticket={ticket}"}


def _wifi_here(tv: dict[str, Any]) -> bool:
    """Whether this TV has the guests' Wi-Fi screen (moments/wifi.py
    `view_for_tv`): the card itself is asked for when it opens (`tv_wifi`), so
    the password is never in the config."""
    ctx = getattr(permissions, "ctx", None)
    if ctx is None:
        return False
    from homeframe.moments import wifi as guest_wifi

    try:
        return guest_wifi.view_for_tv(ctx, tv["id"]) is not None
    except Exception:  # noqa: BLE001 - a TV without its Wi-Fi screen still gets its config
        log.exception("tv_wifi_view_failed", tv=tv["id"])
        return False


def _kid_time(tv: dict[str, Any]) -> dict[str, Any] | None:
    from homeframe.tv import kid_time

    found = kid_time.service()
    if found is None:
        return None
    try:
        return found.block_for(tv["id"])
    except Exception:  # noqa: BLE001 - a config without it is still a config
        log.exception("tv_kid_time_unread", tv=tv["id"])
        return None


def hook_scripts() -> set[str]:
    """The house's scripts for the TVs' actions (ha/hooks.py), which a TV's
    HA-through-the-server calls may run like the old homeframe_* ones."""
    hooks = ha_hooks() if ha_hooks is not None else {}
    return {value.removeprefix("script.") for value in hooks.values()}


@router.websocket("/api/tv/ws")
async def tv_socket(ws: WebSocket) -> None:
    token = ws.query_params.get("token") or ws.headers.get("x-device-token")
    try:
        tv = tv_for_token(token)
    except HTTPException:
        await ws.close(code=4401)
        return
    await ws.accept()
    await hub.attach(tv["id"], ws)
    health.log_event(tv["id"], "connect", ws.client.host if ws.client else "")
    # Home Assistant through the server, for a TV in `proxy` mode (ha_proxy.py).
    ha = ha_proxy.TvHaSession(
        tv["id"], lambda m: hub.send(tv["id"], m), hook_scripts
    )
    try:
        await ws.send_json(await bundle_for(tv))
        # A session already playing (music/mode.py): its state, and music mode
        # opened again when this TV's room is in it, so a TV that reconnects
        # (an app update, a reboot) comes back to what the house is doing.
        if music_mode is not None:
            try:
                await music_mode.resend_tv(tv["id"])
            except Exception:  # noqa: BLE001 - a connect must not fail on music
                log.exception("tv_music_mode_resend_failed", tv=tv["id"])
        while True:
            msg = await ws.receive_json()
            kind = msg.get("type")
            ip = msg.get("ip") or (ws.client.host if ws.client else "")
            if kind in ("hello", "heartbeat"):
                prev = json.loads(
                    db.q("select state from tvs where id = ?", tv["id"])[0]["state"] or "{}"
                )
                was = str(tv.get("app_version") or "")
                now_on = str(msg.get("version") or "")
                version_changed = bool(was and now_on and was != now_on)
                if version_changed:
                    # Whatever updated it (a deploy, Google Play, a hand install):
                    # the Device health page's "last updated" (#123).
                    health.log_event(tv["id"], "version", f"{was} → {now_on}")
                if now_on:
                    # Also a TV's first word of its version: the next change
                    # is compared with it (and is an update, #213).
                    tv["app_version"] = now_on
                if (msg.get("crashes") or 0) > (prev.get("crashes") or 0):
                    health.log_event(tv["id"], "crash", (msg.get("last_crash") or "")[:400])
                    # Kept for a problem report, and said in Activity (system/crashes.py).
                    try:
                        from homeframe.system import crashes

                        crashes.note(
                            ws.app.state.ctx, kind="tv", device_id=tv["id"],
                            name=tv.get("name") or tv["id"],
                            detail=str(msg.get("last_crash") or ""),
                            app_version=str(msg.get("version") or "") or None,
                        )
                    except Exception:  # noqa: BLE001 - a heartbeat never fails on this
                        log.exception("tv_crash_note_failed", tv=tv["id"])
                # Its restarts since the app was installed and the last one (#213),
                # in the panels' shape (models/panel.py). Totals come with every
                # heartbeat, so only one that grew is news: said once in its history,
                # which is where the Device health page counts the week's from.
                restarts = clean_restarts(msg.get("restarts")) or None
                last_restart = clean_last_restart(msg.get("last_restart"))
                # One somebody asked for (an update, Device health's Restart) is
                # not the TV restarting itself (#213, core/asked_restarts.py):
                # kept as a second total, and in its history under another name.
                judged = asked_restarts.Judged(
                    tally=prev.get("restarts_asked")
                    if isinstance(prev.get("restarts_asked"), dict)
                    else None,
                    last_asked=bool(prev.get("last_restart_asked")),
                )
                if restarts and isinstance(prev.get("restarts"), dict):
                    judged = asked_restarts.judge(
                        "tv",
                        tv["id"],
                        before=clean_restarts(prev["restarts"]),
                        totals=restarts,
                        tally=judged.tally,
                        last_asked=judged.last_asked,
                        last_kind=(last_restart or {}).get("kind"),
                        last_reason=(last_restart or {}).get("reason"),
                        version_changed=version_changed,
                    )
                    if judged.own.get("app", 0) > 0:
                        health.log_event(
                            tv["id"], "restart", (last_restart or {}).get("reason") or ""
                        )
                    elif judged.asked.get("app", 0) > 0:
                        health.log_event(tv["id"], "asked_restart", judged.why or "")
                db.x(
                    "update tvs set last_seen = ?, last_ip = ?, adb_port = coalesce(?, adb_port), "
                    "app_version = ?, "
                    "state = ? where id = ?",
                    time.time(),
                    ip,
                    msg.get("adb_port"),
                    msg.get("version", ""),
                    json.dumps(
                        {
                            k: msg.get(k)
                            for k in (
                                "home_visible",
                                "screensaver_active",
                                # On its morning screen (health.morning_showing).
                                "morning",
                                "awake",
                                "foreground",
                                "wallpaper",
                                "ha_connected",
                                "ha_via",
                                "android",
                                # An Apple TV's system ("tvOS 26.2"); Android says `android`.
                                "os",
                                "model",
                                "crashes",
                                "safe_mode",
                                "adb_keeper",
                                "package",
                                # `play`, `amazon`: updated by its store, never by deploy.py
                                "distribution",
                                # Fire OS, and whether it may draw over other apps (#91): the
                                # Device health page says what this TV leaves out.
                                "fire_os",
                                "overlay",
                                # Whether Android says which app is in front: TV time for
                                # kids counts nothing without it (#364).
                                "usage_access",
                                # Whether its short messages show over other apps: the
                                # heads-up's only way there without `overlay`.
                                "notifications",
                                # Whether the remote's key service is bound (KeyService): room
                                # controls over other apps (#398) and the sleep keys need it.
                                "key_service",
                                # Its default input method (tv/keyboards.py): the admin offers
                                # the on-screen keyboard when it is one that draws none.
                                "keyboard",
                                # The pages this app has (#241): `calendar`, `lists`, `guide`. An
                                # older app is sent its morning screen for the calendar.
                                "pages",
                            )
                        }
                        # The TV's vitals for the Device health page (#123), each
                        # checked like a panel's (models/panel.py `sane_vital`).
                        | {
                            k: sane_vital(k, msg.get(k))
                            for k in ("wifi_rssi_dbm", "network", "temp_c", "uptime_s")
                        }
                        | {"storage_free_mb": _free_mb(msg.get("storage_free_mb"))}
                        # Android TV or Apple TV (tv/platform.py): no ADB for the latter.
                        | {"platform": tv_platform.clean(msg.get("platform"))}
                        | {"restarts": restarts, "last_restart": last_restart}
                        | {
                            "restarts_asked": judged.tally,
                            "last_restart_asked": judged.last_asked,
                        }
                    ),
                    tv["id"],
                )
                if kind == "hello":
                    migrate.note_hello(tv["id"], token_hash(token or ""))
                    acks.hello(tv["id"], msg)
                if kind == "hello" and alert_actions is not None:
                    # The rule chips up now: a TV that was away missed them.
                    for chip in alert_actions.chips_for(tv):
                        await hub.send(
                            tv["id"], {"type": "command", "id": uuid.uuid4().hex[:12], **chip}
                        )
                if kind == "hello":
                    # Alerts it missed while offline, for a TV with alerts on another
                    # input set (tv/other_input.py, #363): a held one waits on it.
                    router = getattr(getattr(ws.app.state, "ctx", None), "tv_other_input", None)
                    if router is not None:
                        await router.hello(tv["id"])
                if msg.get("last_crash"):
                    with open(db.path(f"crash-{os.path.basename(tv['room'])}.txt"), "w") as fh:
                        fh.write(msg["last_crash"])
            elif kind == "command_result":
                # what became of a command (tv/acks.py): logged, and brought up over ADB
                # when the app could not put it in front
                acks.result(tv["id"], msg)
            elif kind == "event":
                health.log_event(
                    tv["id"], str(msg.get("kind", ""))[:40], str(msg.get("detail", ""))
                )
            elif kind == "apps":
                db.x(
                    "update tvs set apps = ? where id = ?",
                    json.dumps(msg.get("apps", [])),
                    tv["id"],
                )
            elif kind == "config_patch":
                # Changes made on the TV itself (favorites, layout, theme, ...): the hub stays
                # the source of truth, so merge, save, and echo the result back.
                patch = {k: v for k, v in (msg.get("patch") or {}).items() if k in TV_EDITABLE}
                if patch:
                    row = db.q("select * from tvs where id = ?", tv["id"])[0]
                    try:
                        cfg = config.merge(
                            json.loads(row["config"]), _deep(json.loads(row["config"]), patch)
                        )
                    except Invalid as exc:
                        # A patch in the wrong shape changes nothing; the TV keeps its socket.
                        log.info("tv_config_patch_refused", tv=tv["id"], error=str(exc))
                        continue
                    db.x("update tvs set config = ? where id = ?", json.dumps(cfg), tv["id"])
                    await ws.send_json(
                        await bundle_for(db.q("select * from tvs where id = ?", tv["id"])[0])
                    )
            elif kind == "get_config":
                await ws.send_json(
                    await bundle_for(db.q("select * from tvs where id = ?", tv["id"])[0])
                )
            elif kind in ("alert_action", "alert_dismiss", "door_reply"):
                # A chip's button or Back, from the remote (tv/alert_actions.py).
                if alert_actions is not None:
                    alert_actions.handle(tv, msg)
            elif kind == "tv_action":
                # A button, the music card, the sleep timer (tv/actions.py).
                if tv_actions is not None:
                    tv_actions.handle(tv, msg)
            elif kind == "kid_time":
                # Who's watching, time used, a grown-up's PIN (#344, kid_time.py).
                from homeframe.tv import kid_time

                if (found := kid_time.service()) is not None:
                    found.handle(tv, msg)
            elif kind == "tv_game":
                # Games (#355): the game page's address with a one-use ticket.
                answer = game_answer(ws.app.state.ctx, tv["id"], ws.url.hostname)
                await ws.send_json({"type": "tv_answer", "id": msg.get("id"), **answer})
            elif kind == "activity":
                # What the TV is doing, for HA and the other TVs (tv/activity.py).
                activity.note(tv, msg)
            elif isinstance(kind, str) and kind.startswith("ha_"):
                await ha.handle(msg)
            elif kind in ("tv_lists", "tv_list_check", "tv_list_update",
                          "tv_guide", "tv_guide_page", "tv_wifi"):
                # The lists page (#241), the guide page and the guests' Wi-Fi
                # screen (#370), in either mode (ha_proxy.py).
                await ha.handle_tv(msg)
    except WebSocketDisconnect:
        pass
    finally:
        await ha.close()
        if await hub.detach(tv["id"], ws):
            health.log_event(tv["id"], "disconnect")


@router.get("/api/tv/config")
async def tv_config(x_device_token: str | None = Header(None)) -> dict[str, Any]:
    return await bundle_for(tv_for_token(x_device_token))


@router.get("/api/tv/identity")
async def tv_identity(nonce: str = Query(..., pattern=r"^[0-9a-f]{32,64}$"),
                      host: str | None = Header(None)) -> dict[str, Any]:
    """What a TV asks a server it found on the network before moving to it:
    HMAC(discovery secret, nonce + newline + the address it was reached at),
    the same proof the Pi agents check (api/agent.py `agent_identity`)."""
    if secret_store is None:
        raise HTTPException(503, "not ready")
    return {"proof": proof(discovery_secret(secret_store), nonce, host or "")}


@router.get("/img/{kind}/{ref}")
async def image(
    kind: str,
    ref: str,
    size: str = Query("4k"),
    t: str | None = None,
    x_device_token: str | None = Header(None),
):
    tv_for_token(x_device_token or t)
    # The TVs default to the 4k rendition; everyone else to hd.
    path = await library.image_path(kind, ref, "hd" if size == "hd" else "4k")
    if not path:
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "public, max-age=604800, immutable"})


@router.get("/api/tv/kid-time/photo/{person}")
async def kid_photo(person: str, x_device_token: str | None = Header(None)):
    """A kid's face for the "Who's watching?" picker (#364, kid_time.py): only
    for a TV that asks, and only a kid's. The address carries the photo's
    revision, so it caches hard."""
    from homeframe.tv import kid_time

    tv = tv_for_token(x_device_token)
    found = kid_time.service()
    if found is None or tv["id"] not in found.setup().tvs:
        raise HTTPException(404)
    picture = await asyncio.to_thread(found.photo, person)
    if picture is None:
        raise HTTPException(404)
    data, content_type = picture
    return Response(content=data, media_type=content_type, headers={
        "Cache-Control": "private, max-age=31536000, immutable",
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "X-Content-Type-Options": "nosniff",
    })


@router.get("/icon/{package}")
async def icon(package: str, t: str | None = None, x_device_token: str | None = Header(None)):
    tv_for_token(x_device_token or t)
    path = icons.icon_path(package)
    if not (path and os.path.exists(path)):
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "public, max-age=3600"})


@router.get("/plex/poster/{rating_key}")
async def plex_poster(
    rating_key: str, t: str | None = None, x_device_token: str | None = Header(None)
):
    """A seasonal row's poster: fetched from Plex the first time, then from disk."""
    tv_for_token(x_device_token or t)
    path = await seasonal.poster(rating_key) if seasonal is not None else None
    if path is None:
        raise HTTPException(404)
    return FileResponse(
        path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800"}
    )


@router.get("/plex/image/{rating_key}/{kind}")
async def plex_image(
    rating_key: str, kind: str, t: str | None = None, x_device_token: str | None = Header(None)
):
    """A publisher row's poster or backdrop (`poster` / `art`): from Plex once, then from disk."""
    tv_for_token(x_device_token or t)
    path = await plex_feeds.image(rating_key, kind) if plex_feeds is not None else None
    if path is None:
        raise HTTPException(404)
    return FileResponse(
        path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"}
    )


@router.get("/api/tv/plex/feed/{name}")
async def plex_feed(name: str, x_device_token: str | None = Header(None)) -> Response:
    """The Plex feed `name` (rows, new, search-<id>), built here or sent by a publisher."""
    tv_for_token(x_device_token)
    body = plex_feeds.get(name) if plex_feeds is not None else None
    if body is None:
        raise HTTPException(404)
    return Response(body, media_type="application/json", headers={"Cache-Control": "no-store"})


@router.get("/api/tv/twitch")
async def twitch_live(x_device_token: str | None = Header(None)) -> dict[str, Any]:
    """Twitch's Live now row (#343): the followed channels streaming now, from Home
    Assistant's Twitch sensors. Empty for a TV that has the row off."""
    tv = tv_for_token(x_device_token)
    if twitch is None or not json.loads(tv.get("config") or "{}").get("twitch_live"):
        return {"live": []}
    return {"live": await twitch.live()}


# Before Jellyfin's and Emby's /media/{kind}/image/...: "twitch" is not one of their kinds.
@router.get("/media/twitch/image/{channel}/{which}")
async def twitch_image(
    channel: str, which: str, t: str | None = None, x_device_token: str | None = Header(None),
):
    """A live channel's stream thumbnail (`thumb`) or picture (`avatar`), through this
    server: a TV never needs Home Assistant's address or token."""
    tv_for_token(x_device_token or t)
    if twitch is None or not re.fullmatch(r"[0-9a-f]{16}", channel):
        raise HTTPException(404)
    found = await twitch.picture(channel, which)
    if found is None:
        raise HTTPException(404)
    body, kind = found
    return Response(body, media_type=kind, headers={"Cache-Control": "private, max-age=300"})


@router.get("/api/tv/library")
async def library_rows(x_device_token: str | None = Header(None)) -> dict[str, Any]:
    """The Jellyfin and Emby rows (#354): each server set up, its New, Continue
    watching, Next up and Favorites, as last read (mediaserver/service.py)."""
    tv_for_token(x_device_token)
    if media_servers is None:
        return {"servers": []}
    return media_servers.tv_view()


@router.get("/media/{kind}/image/{item_id}/{which}")
async def media_server_image(
    kind: str, item_id: str, which: str, t: str | None = None,
    x_device_token: str | None = Header(None),
):
    """A Jellyfin or Emby poster or backdrop (`poster` / `art`): from the server once,
    then from disk. A TV never holds the server's API key."""
    tv_for_token(x_device_token or t)
    path = await media_servers.image(kind, item_id, which) if media_servers is not None else None
    if path is None:
        raise HTTPException(404)
    return FileResponse(
        path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"}
    )


@router.get("/api/tv/library/search")
async def library_search(
    q: str = Query(min_length=1, max_length=80), x_device_token: str | None = Header(None)
) -> dict[str, Any]:
    """The TV search's Jellyfin and Emby part: movies and shows, one card each."""
    tv_for_token(x_device_token)
    if media_servers is None:
        return {"results": []}
    return {"results": await media_servers.search(q)}


class LibraryAction(BaseModel):
    server: str = Field(pattern="^(jellyfin|emby)$")
    rating_key: str = Field(min_length=1, max_length=64, pattern="^[A-Za-z0-9-]+$")
    action: str = Field(pattern="^(watched|unwatched)$")


@router.post("/api/tv/library/action")
async def library_action(
    body: LibraryAction, x_device_token: str | None = Header(None)
) -> dict[str, Any]:
    """A Jellyfin or Emby poster's Mark watched / unwatched, for the user whose rows
    they are. The rows are read again at once; the TV reads them back a moment later."""
    tv = tv_for_token(x_device_token)
    if media_servers is None or not media_servers.config.configured(body.server):
        raise HTTPException(404, "that server is not set up")
    from homeframe.mediaserver.client import MediaServerError

    try:
        await media_servers.action(body.server, body.rating_key, body.action)
    except MediaServerError as exc:
        log.info("tv_library_action_failed", tv=tv["id"], code=exc.code)
        raise HTTPException(502, "the server did not take it") from exc
    return {"ok": True}


def _converting() -> bool:
    """Tunarr's channels go through this server, their sound converted (tunarr/sound.py)."""
    return live_tv is not None and live_tv.config.convert_sound and live_sound.available()


def _with_sound(view: dict[str, Any], request: Request, token: str) -> dict[str, Any]:
    """`view` with each Tunarr channel's stream on this server, when converting."""
    if not _converting():
        return view
    return {**view, "channels": live_sound.with_sound(
        view.get("channels") or [], str(request.base_url), token)}


@router.get("/api/tv/live")
async def live_channels(
    request: Request, x_device_token: str | None = Header(None)
) -> dict[str, Any]:
    """The Live TV row (#310): each Tunarr channel, what is on now and next, and
    where to play it. Empty, `configured: false`, with no Tunarr connected.

    `groups` (#314): every connected source, the antenna first, each in the same
    shape, with each channel's `source` and stream address (the tuner's own: the
    TV plays it straight from the tuner). A Tunarr channel's address is this
    server's, its sound converted, unless the admin turned that off. The top-level
    fields stay Tunarr's, for a TV app from before the antenna. The contract:
    docs/LIVE-TV-API.md."""
    tv_for_token(x_device_token)
    token = x_device_token or ""
    now = int(time.time() * 1000)
    pairs = [(s, r) for s, r in (("antenna", antenna), ("tunarr", live_tv)) if r is not None]
    groups = [_with_sound(g, request, token) if g["id"] == "tunarr" else g
              for g in groups_of(pairs, streams=True)]
    if live_tv is None:
        return {"configured": False, "channels": [], "read_at": 0, "error": "",
                "now": now, "groups": groups}
    return {**_with_sound(live_tv.view(streams=True), request, token), "groups": groups}


@router.get("/api/tv/live/guide")
async def live_guide(
    request: Request, hours: float = 3.0, x_device_token: str | None = Header(None)
) -> dict[str, Any]:
    """The Live TV guide grid (#310): each channel's programs from the start of
    this half hour for `hours` (up to the twelve Tunarr's reader keeps; the
    antenna's guide covers what SiliconDust sends, a few hours), from the
    guides already read; asking costs Tunarr and the tuner nothing. The antenna's
    channels first (#314), then Tunarr's, each with its `source`."""
    tv_for_token(x_device_token)
    token = x_device_token or ""
    if live_tv is None and antenna is None:
        return {"configured": False, "channels": [], "start": 0, "end": 0, "now": 0}
    now_ms = int(time.time() * 1000)
    if live_tv is not None:
        view = _with_sound(live_tv.guide_view(hours=hours, streams=True), request, token)
    else:
        start = now_ms - now_ms % TUNARR_HALF_HOUR_MS
        span = max(TUNARR_HALF_HOUR_MS, min(int(hours * 3600_000), 12 * 3600_000))
        view = {"configured": False, "channels": [], "start": start, "end": start + span,
                "now": now_ms}
    rows = antenna.guide_rows(view["start"], view["end"], streams=True) if antenna else []
    if rows:
        view = {**view, "configured": True, "channels": rows + list(view["channels"])}
    return view


def _tunarr_channel(channel_id: str) -> str:
    """Tunarr's address, once `channel_id` is one of its channels."""
    base = live_tv.config.url() if live_tv is not None else ""
    if not base or not any(c["id"] == channel_id for c in live_tv.channels()):
        raise HTTPException(404, "That channel is not on Tunarr any more")
    return base


@router.get("/api/tv/live/sound/{channel_id}.m3u8")
async def live_sound_playlist(
    channel_id: str, t: str | None = None, x_device_token: str | None = Header(None)
) -> Response:
    """A Tunarr channel's playlist, each program in it converted here. With
    converting turned off since the TV last read, Tunarr's own playlist."""
    tv_for_token(x_device_token or t)
    base = _tunarr_channel(channel_id)
    source = tunarr_stream_url(base, channel_id)
    if not _converting():
        return RedirectResponse(source, status_code=307)
    try:
        text = await live_tv.client.playlist(channel_id)
    except TunarrError as exc:
        raise HTTPException(502, str(exc)) from exc
    body = live_sound.rewrite_playlist(
        text, playlist_url=source, channel_id=channel_id, token=x_device_token or t or "")
    return Response(
        body, media_type=live_sound.PLAYLIST_TYPE, headers={"Cache-Control": "no-store"})


@router.get("/api/tv/live/sound/{channel_id}/segment.ts")
async def live_sound_segment(
    channel_id: str, src: str = "", t: str | None = None,
    x_device_token: str | None = Header(None),
) -> Response:
    """One program of a channel, its picture as it is and its sound AC-3: one
    ffmpeg for this TV, ended when the TV leaves. With every conversion slot
    taken (or converting turned off), Tunarr's own segment, sound as it is."""
    tv = tv_for_token(x_device_token or t)
    base = _tunarr_channel(channel_id)
    path = live_sound.clean_source(src)
    if path is None:
        raise HTTPException(400, "Not a Tunarr segment")
    source = f"{base.rstrip('/')}{path}"
    if not _converting():
        return RedirectResponse(source, status_code=307)
    try:
        return await live_sound.CONVERTER.open(source, channel=channel_id)
    except live_sound.ConversionsFull:
        log.warning("live_sound_direct", tv=tv["id"], channel=channel_id)
        return RedirectResponse(source, status_code=307)
    except live_sound.ConversionFailed as exc:
        raise HTTPException(502, str(exc)) from exc


@router.get("/seerr/poster/{name}")
async def seerr_poster(name: str, t: str | None = None, x_device_token: str | None = Header(None)):
    """A request tile's poster, from Overseerr's image proxy: a TV never reaches TMDB."""
    tv_for_token(x_device_token or t)
    requests = getattr(seasonal, "requests", None)
    if requests is None or not requests.configured:
        raise HTTPException(404)
    try:
        body, content_type = await requests.poster(os.path.basename(name))
    except OverseerrError as exc:
        raise HTTPException(404) from exc
    return Response(body, media_type=content_type,
                    headers={"Cache-Control": "public, max-age=604800"})


class TitleRequest(BaseModel):
    tmdb_id: int = Field(ge=1)


@router.post("/api/tv/request")
async def tv_request(
    body: TitleRequest, x_device_token: str | None = Header(None)
) -> dict[str, Any]:
    """OK on a seasonal row's request tile. Only a title the TVs were offered can be
    requested (not any id a caller names), as a movie, through the server's Overseerr."""
    tv = tv_for_token(x_device_token)
    if seasonal is None or getattr(seasonal, "requests", None) is None:
        raise HTTPException(503, "requests are not set up")
    if not seasonal.requests.offered(body.tmdb_id):
        raise HTTPException(404, "not a title the TVs were offered")
    try:
        state = await seasonal.request(body.tmdb_id)
    except OverseerrError as exc:
        log.warning("tv_request_failed", tv=tv["id"], tmdb_id=body.tmdb_id, code=exc.code)
        raise HTTPException(502, str(exc)) from exc
    log.info("tv_requested", tv=tv["id"], tmdb_id=body.tmdb_id)
    # Every TV's tile says "Requested" now, not just this one's.
    from homeframe.tv import tvs

    await seasonal.changed(tvs.push_all)
    return {"ok": True, "request": state}


def _seerr_or_404() -> Any:
    if seerr is None or not seerr.configured:
        raise HTTPException(404, "Seerr is not set up")
    return seerr


def _seerr_fail(tv: dict[str, Any], exc: OverseerrError, what: str) -> HTTPException:
    log.warning("tv_seerr_failed", tv=tv["id"], what=what, code=exc.code)
    if exc.code == "not_offered":
        return HTTPException(404, "not a title this TV was shown")
    return HTTPException(502, str(exc))


@router.get("/api/tv/seerr/search")
async def tv_seerr_search(
    q: str = Query(min_length=1, max_length=200), x_device_token: str | None = Header(None)
) -> dict[str, Any]:
    """Seerr's movies and shows for a search, with where each stands. The TV leaves out
    the ones its Plex results already show."""
    tv = tv_for_token(x_device_token)
    found = _seerr_or_404()
    try:
        results = await found.tv_search(q)
    except OverseerrError as exc:
        raise _seerr_fail(tv, exc, "search") from exc
    return {"results": results, **found.for_tv(tv["id"])}


@router.get("/api/tv/seerr/show/{tmdb_id}")
async def tv_seerr_show(tmdb_id: int, x_device_token: str | None = Header(None)) -> dict[str, Any]:
    """A show's seasons and where each stands, for "Which seasons?"."""
    tv = tv_for_token(x_device_token)
    found = _seerr_or_404()
    try:
        return {"seasons": await found.tv_seasons(tmdb_id)}
    except OverseerrError as exc:
        raise _seerr_fail(tv, exc, "show") from exc


class SeerrRequest(BaseModel):
    media_type: str = Field(pattern="^(movie|tv)$")
    tmdb_id: int = Field(ge=1)
    # A show's seasons; none: every season not in Plex or asked for already.
    seasons: list[int] | None = Field(default=None, max_length=100)


@router.post("/api/tv/seerr/request")
async def tv_seerr_request(
    body: SeerrRequest, x_device_token: str | None = Header(None)
) -> dict[str, Any]:
    """OK on "Request <title>?" in Search. Refused, in the profile's words, on a Kid
    or Guest TV (docs/PERMISSIONS.md); only a title a search showed a TV."""
    tv = tv_for_token(x_device_token)
    found = _seerr_or_404()
    try:
        reply = await found.tv_request(tv["id"], body.media_type, body.tmdb_id, body.seasons)
    except OverseerrError as exc:
        raise _seerr_fail(tv, exc, "request") from exc
    if reply.get("refused"):
        raise HTTPException(403, {"error": reply["why"], "code": "not_permitted"})
    log.info("tv_seerr_requested", tv=tv["id"], media_type=body.media_type,
             tmdb_id=body.tmdb_id, outcome=reply.get("outcome"))
    return reply


@router.get("/clip/{name}")
async def clip(name: str, t: str | None = None, x_device_token: str | None = Header(None)):
    """Morning-brief background loops (Mixkit free license, see clips/SOURCES.txt)."""
    tv_for_token(x_device_token or t)
    path = db.path("clips", f"{os.path.basename(name)}.mp4")
    if not os.path.exists(path):
        raise HTTPException(404)
    return FileResponse(
        path, media_type="video/mp4", headers={"Cache-Control": "public, max-age=604800"}
    )


# -- bridge: Home Assistant and the voice brain -------------------------------------
BRIDGE_COMMANDS = {
    "next_wallpaper",
    "start_screensaver",
    "show_message",
    "show_cameras",
    "show_camera",
    "show_weather",
    "search",
    "play_plex",
    "show_morning",
    "show_night",
    "show_calendar",
    "show_lists",
    "show_guide",
    "show_alert",
    "announce",
    "go_home",
    "open_app",
    "close_overlay",
    "set_wallpaper",
}


# The panels' half of the display bus (plan Phase 3): the voice brain's
# bridge commands that make sense on a wall panel reach the panels in the
# same rooms too. Bound at startup to HouseContracts.display; None in a bare
# TV app (tests), where only TVs exist.
panel_display: Any = None
# Rooms, their speakers and the cameras' names (core/window_plan.house_directory),
# bound at startup like panel_display.
house_directory: Any = None
house_alerts: Any = None
# A TV's own actions (tv/actions.TvActions) and the house's hooks for them
# (ha/hooks.py, hook -> script entity id), bound at startup.
tv_actions: Any = None
ha_hooks: Any = None

# A chip's buttons and Back from the remote (tv/alert_actions.AlertActions),
# bound at startup like panel_display; None in a bare TV app (tests).
alert_actions: Any = None
# Every screen re-reads its notes (tv/notes.changed), bound at startup.
notes_changed: Any = None
# Music mode (music/mode.py), bound by tv/server.py.
music_mode: Any = None


def _to_panels(action: str, data: dict[str, Any], room: str) -> list[str]:
    """Translate a TV command into a panel display request, where one exists."""
    if panel_display is None:
        return []
    rooms = room or "all"
    if action == "show_camera" and data.get("camera"):
        request = {"what": "camera", "camera": data.get("camera"), "seconds": data.get("seconds")}
    elif action in ("show_message", "announce"):
        request = {"what": "message", "title": data.get("title") or "",
                   "message": data.get("message") or data.get("text") or "",
                   "seconds": data.get("seconds")}
    elif action == "close_overlay":
        request = {"what": "clear"}
    else:
        return []  # TV-only: go_home, open_app, play_plex, wallpapers, the morning screen...
    try:
        return list(panel_display({**request, "rooms": rooms}))
    except Exception:  # noqa: BLE001 - the TVs already have it; a panel miss is logged
        log.exception("bridge_panel_display_failed", action=action)
        return []


def _setting(name: str, legacy_file: str) -> str:
    """A TV setting from Setup → TVs (tv/connection.py); the old hand-made
    file only when there is no store (a bare TV app) or nothing saved yet."""
    value = getattr(connection, name)() if connection is not None else ""
    if value:
        return value
    try:
        with open(legacy_file) as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _bridge_ok(token: str | None) -> None:
    expected = _setting("bridge_token", bridge_token_file())
    if not expected or not token or not hmac.compare_digest(token, expected):
        raise HTTPException(401, "bad bridge token")


@router.post("/api/bridge/command")
async def bridge_command(
    body: dict[str, Any], x_bridge_token: str | None = Header(None)
) -> dict[str, Any]:
    _bridge_ok(x_bridge_token)
    action = body.get("action", "")
    if action not in BRIDGE_COMMANDS:
        raise HTTPException(400, f"unknown action {action}")
    room = body.get("room") or "all"
    msg = {
        "type": "command",
        "id": uuid.uuid4().hex[:12],
        "action": action,
        "data": body.get("data") or {},
    }
    sent = await hub.broadcast(msg, None if room == "all" else [room])
    # "sent" stays the TVs, as the hub answered; the panels are reported beside it.
    return {"sent": sent, "panels": _to_panels(action, body.get("data") or {}, room)}


@router.post("/api/bridge/note")
async def bridge_note(
    body: dict[str, Any], x_bridge_token: str | None = Header(None)
) -> dict[str, Any]:
    _bridge_ok(x_bridge_token)
    text = str(body.get("text", "")).strip()[:300]
    if not text:
        raise HTTPException(400, "empty note")
    notes.add(text, body.get("rooms") or ["all"], float(body.get("hours", 24)))
    if notes_changed is not None:
        await notes_changed()
    else:  # a bare TV app (tests): only TVs exist
        for tv in db.q("select * from tvs"):
            await hub.send(tv["id"], await bundle_for(tv))
    return {"ok": True}


@router.get("/api/bridge/directory")
async def bridge_directory(x_bridge_token: str | None = Header(None)) -> dict[str, Any]:
    """Rooms with their speakers, and the cameras by the household's names: the voice
    brain reads this instead of keeping its own maps."""
    _bridge_ok(x_bridge_token)
    if house_directory is None:
        raise HTTPException(503, "no directory here")
    return await house_directory()


@router.get("/api/bridge/alerts")
async def bridge_alerts(x_bridge_token: str | None = Header(None)) -> dict[str, Any]:
    """What is wrong in the house right now, worst first (the panels' list): for the
    voice brain's "what's going on?"."""
    _bridge_ok(x_bridge_token)
    return {"alerts": list(house_alerts() if house_alerts else [])}


@router.get("/api/bridge/status")
async def bridge_status(x_bridge_token: str | None = Header(None)) -> dict[str, Any]:
    """For the nightly self-test: each set-up TV's last check-in, version and crash state."""
    _bridge_ok(x_bridge_token)
    out = []
    for tv in db.q("select * from tvs"):
        state = json.loads(tv["state"] or "{}") if tv["state"] else {}
        out.append(
            {
                "room": tv["room"],
                "last_seen": tv["last_seen"] or 0,
                "version": tv["app_version"] or "",
                "connected": hub.online(tv["id"]),
                "safe_mode": bool(state.get("safe_mode")),
                "crashes": state.get("crashes") or 0,
                "ha_connected": state.get("ha_connected"),
            }
        )
    return {"now": time.time(), "tvs": out}
