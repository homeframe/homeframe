"""The feature routers the app includes (app.py, `create_app`).

A new feature registers its router here: the name of its module in this
package, on a line of its own, in alphabetical order. Two branches that each
add a line rarely touch the same place, where every branch adding an import
and an `include_router` line to app.py conflicted with every other.

The order of this list must never matter: no two routers here may have a
route that answers the same request (tests/unit/test_api_routers.py holds
that, and the alphabetical order). A router that has to come before or after
another (a catch-all, a versioned API, the static mounts) stays in app.py,
where the order is written out.
"""

from __future__ import annotations

from importlib import import_module

from fastapi import APIRouter, FastAPI

NAMES: tuple[str, ...] = (
    "access",
    "activity",
    "admin_events",
    "admin_test",
    "air",
    "alarms",
    "alerts",
    "allowance",
    "android",
    "app_layout",
    "appearance",
    "arrange",
    "art_tvs",
    "assistant_access",
    "basic",
    "board_proposals",
    "brief",
    "briefs",
    "bundle",
    "calendar_feed",
    "chores",
    "connections",
    "cook",
    "custom_links",
    "custom_tiles",
    "dashboards",
    "deliveries",
    "dependency_status",
    "device_health",
    "energy",
    "esp_screens",
    "features",
    "frames",
    "frigate",
    "gallery",
    "game_packages",
    "games",
    "groceries",
    "groups",
    "guest_stay",
    "ha",
    "ha_camera",
    "ha_data",
    "ha_hooks",
    "hdhomerun",
    "health",
    "heating",
    "house_guide",
    "house_records",
    "household_report",
    "ignored",
    "inbox",
    "inbox_phone",
    "inbox_settings",
    "inbox_wall",
    "integrations",
    "intercom",
    "kiosk",
    "kroger",
    "leave",
    "limits",
    "live_tv",
    "login",
    "mealie",
    "mealplan",
    "media",
    "media_servers",
    "messages",
    "moments",
    "music",
    "music_youtube",
    "oauth",
    "oidc",
    "owned_devices",
    "packages",
    "pairing",
    "panels",
    "people",
    "permissions",
    "photos",
    "pictures",
    "pin_lockout",
    "playing",
    "problem_report",
    "provision",
    "provision_guide",
    "proxy_signin",
    "rules",
    "screen_av",
    "screen_gestures",
    "screen_support",
    "screen_updates",
    "screensavers",
    "send",
    "setup",
    "sleep",
    "speaker_talk",
    "sports",
    "standalone",
    "starter",
    "status",
    "themes",
    "tile_icons",
    "trips",
    "tunarr",
    "tv_remote",
    "updates",
    "users",
    "voice",
    "voice_realtime",
    "voice_screen",
    "wallpapers",
    "wallwatch",
    "where",
    "window",
    "youtube",
)

#: Imported with this module, as app.py's own imports were.
ROUTERS: tuple[APIRouter, ...] = tuple(
    import_module(f"{__package__}.{name}").router for name in NAMES
)


def include_all(app: FastAPI) -> None:
    for router in ROUTERS:
        app.include_router(router)
