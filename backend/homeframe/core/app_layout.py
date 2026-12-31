"""A person's own app layout (app mode, docs/APP-MODE.md).

The Homeframe app on someone's phone, set up **As my personal app**, is an
app, not a display: a bottom tab bar, pages that drill down, list rows with
switches. Which tabs it has, what is on each and what is pinned to the top is
the person's own, kept here as a small versioned JSON document:

    {
      "version": 1,
      "template": "home",                      the starting layout it came from
      "tabs": [                                 1 to MAX_TABS, in tab-bar order
        {"id": "home", "kind": "home", "title": "", "sections": ["favorites", "rooms"]},
        {"id": "music", "kind": "music", "title": "", "sections": ["nowplaying", "speakers"]}
      ],
      "favorites": ["light.kitchen", "scene.movie"],   pinned to the top of Home
      "first": {"home": "home", "away": "home"}         the tab it opens on, by where they are
    }

A display (a room's screen, an old phone on a wall) never reads this: it is a
board like any other. The templates below are the ready-made starting layouts
(Home, Away, Quick, Cameras, Kid); the person edits theirs in the app, and an
admin can see it and reset it.

A kid's layout never holds what a kid may not use (docs/PERMISSIONS.md: lights,
switches, fans, blinds, media and lists): no doors, cameras, thermostats or
car, whatever was sent. That is a convenience on top of the server's own
checks, never in place of them: every control still goes through them.
"""

from __future__ import annotations

import copy
import re
from typing import Any

VERSION = 1
MAX_TABS = 5
MAX_SECTIONS = 12
MAX_FAVORITES = 24
MAX_TITLE = 24

#: What a tab can be. Each kind has its own icon and title in the app; a
#: `custom` tab is only its sections, under the title the person gave it.
TAB_KINDS: tuple[str, ...] = ("home", "rooms", "music", "cameras", "security", "inbox", "custom")

#: What a tab can hold, in the order the app offers them.
SECTIONS: tuple[str, ...] = (
    "status",
    "favorites",
    "rooms",
    "lights",
    "climate",
    "security",
    "cameras",
    "nowplaying",
    "speakers",
    "queue",
    "browse",
    "quick",
    "today",
    "chores",
    "inbox",
    "message",
    "car",
)

#: Never on a kid's app: what a kid may not control or see (docs/PERMISSIONS.md).
KID_REFUSED: frozenset[str] = frozenset({"security", "cameras", "climate", "car"})
KID_REFUSED_TABS: frozenset[str] = frozenset({"security", "cameras"})
#: A favorite a kid may pin: the domains a kid may use.
KID_DOMAINS: frozenset[str] = frozenset(
    {"light", "switch", "fan", "cover", "media_player", "scene", "todo", "input_boolean"}
)
#: Never a favorite for anybody: a door is opened with its confirm, from Security.
REFUSED_FAVORITE_DOMAINS: frozenset[str] = frozenset({"lock", "alarm_control_panel"})

_TAB_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,23}$")
_ENTITY = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")

#: The music tab, the same in every layout that has one: what plays, the rooms
#: and speakers it plays in, what is next, and finding something.
MUSIC_TAB: dict[str, Any] = {
    "id": "music",
    "kind": "music",
    "title": "",
    "sections": ["nowplaying", "speakers", "queue", "browse"],
}

TEMPLATES: dict[str, dict[str, Any]] = {
    "home": {
        "name": "Home",
        "description": "Your favorites, the rooms with a switch for each light, heating and "
        "cooling, and what is playing. Music, cameras and messages have tabs of their own.",
        "tabs": [
            {
                "id": "home",
                "kind": "home",
                "title": "",
                "sections": ["status", "favorites", "climate", "quick"],
            },
            {"id": "rooms", "kind": "rooms", "title": "", "sections": ["rooms"]},
            MUSIC_TAB,
            {"id": "cameras", "kind": "cameras", "title": "", "sections": ["cameras"]},
            {"id": "inbox", "kind": "inbox", "title": "", "sections": ["today", "inbox"]},
        ],
        "first": {"home": "home", "away": "home"},
    },
    "away": {
        "name": "Away",
        "description": "The doors, the garage and the alarm first, with the house's own "
        "confirms and PIN; then the cameras, then anything left on.",
        "tabs": [
            {
                "id": "home",
                "kind": "home",
                "title": "",
                "sections": ["status", "security", "lights", "climate", "car"],
            },
            {"id": "cameras", "kind": "cameras", "title": "", "sections": ["cameras"]},
            {"id": "rooms", "kind": "rooms", "title": "", "sections": ["rooms"]},
            MUSIC_TAB,
        ],
        "first": {"home": "home", "away": "home"},
    },
    "quick": {
        "name": "Quick",
        "description": "Your favorites as a short list you can reach with your thumb, and "
        "nothing else in the way.",
        "tabs": [
            {"id": "home", "kind": "home", "title": "", "sections": ["status", "favorites"]},
            {"id": "rooms", "kind": "rooms", "title": "", "sections": ["rooms"]},
            MUSIC_TAB,
        ],
        "first": {"home": "home", "away": "home"},
    },
    "cameras": {
        "name": "Cameras",
        "description": "Every camera full width, one after another; tap one for it live.",
        "tabs": [
            {"id": "cameras", "kind": "cameras", "title": "", "sections": ["cameras"]},
            {"id": "home", "kind": "home", "title": "", "sections": ["status", "security"]},
            {"id": "rooms", "kind": "rooms", "title": "", "sections": ["rooms"]},
        ],
        "first": {"home": "cameras", "away": "cameras"},
    },
    "kid": {
        "name": "Kid",
        "description": "Big, simple rows: their chores, their lights, music, and a way to "
        "reach a grown-up.",
        "tabs": [
            {
                "id": "home",
                "kind": "home",
                "title": "",
                "sections": ["chores", "favorites", "message"],
            },
            {"id": "rooms", "kind": "rooms", "title": "", "sections": ["rooms"]},
            MUSIC_TAB,
        ],
        "first": {"home": "home", "away": "home"},
    },
}

#: The layout before anybody chose: Home's.
DEFAULT_TEMPLATE = "home"


class LayoutError(ValueError):
    """A layout that cannot be kept, said as a sentence for the person."""


def template(template_id: str, *, kid: bool = False) -> dict[str, Any]:
    """A starting layout, as a person's layout (kid-safe for a kid)."""
    chosen = TEMPLATES.get(template_id)
    if chosen is None:
        raise LayoutError("There is no such starting layout.")
    raw = {
        "version": VERSION,
        "template": template_id,
        "tabs": copy.deepcopy(chosen["tabs"]),
        "favorites": [],
        "first": dict(chosen["first"]),
    }
    return validate(raw, kid=kid)


def default_layout(*, kid: bool = False, away: bool = False) -> dict[str, Any]:
    """The layout of someone who never chose: Kid for a kid, Away from an away board, else Home."""
    return template("kid" if kid else "away" if away else DEFAULT_TEMPLATE, kid=kid)


def templates_out() -> list[dict[str, Any]]:
    """The starting layouts as the app and the admin list them."""
    return [
        {"id": key, "name": value["name"], "description": value["description"],
         "tabs": [tab["kind"] for tab in value["tabs"]]}
        for key, value in TEMPLATES.items()
    ]


def validate(raw: Any, *, kid: bool = False) -> dict[str, Any]:
    """The layout as it is kept: checked, trimmed to what this person may have.

    Unknown sections and favorites a person may not pin are dropped rather than
    refused (a layout made on a newer app still opens); a layout with no tabs,
    too many, or the wrong version is refused with a sentence.
    """
    if not isinstance(raw, dict):
        raise LayoutError("The layout is not readable.")
    if raw.get("version") != VERSION:
        raise LayoutError("This layout is from another version of Homeframe.")
    tabs_in = raw.get("tabs")
    if not isinstance(tabs_in, list) or not tabs_in:
        raise LayoutError("A layout needs at least one tab.")
    if len(tabs_in) > MAX_TABS:
        raise LayoutError(f"A layout has at most {MAX_TABS} tabs.")
    tabs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for tab in tabs_in:
        if not isinstance(tab, dict):
            raise LayoutError("A tab is not readable.")
        kind = tab.get("kind")
        if kind not in TAB_KINDS:
            raise LayoutError("A tab is of a kind Homeframe does not know.")
        if kid and kind in KID_REFUSED_TABS:
            continue
        tab_id = str(tab.get("id") or kind)
        if not _TAB_ID.match(tab_id) or tab_id in seen:
            raise LayoutError("Each tab needs its own short name.")
        seen.add(tab_id)
        title = str(tab.get("title") or "").strip()[:MAX_TITLE]
        if kind == "custom" and not title:
            raise LayoutError("A tab of your own needs a title.")
        sections_in = tab.get("sections") if isinstance(tab.get("sections"), list) else []
        sections: list[str] = []
        for section in sections_in:
            if section in SECTIONS and section not in sections:
                if kid and section in KID_REFUSED:
                    continue
                sections.append(section)
        tabs.append({"id": tab_id, "kind": kind, "title": title,
                     "sections": sections[:MAX_SECTIONS]})
    if not tabs:
        raise LayoutError("A layout needs at least one tab.")
    favorites: list[str] = []
    for item in raw.get("favorites") if isinstance(raw.get("favorites"), list) else []:
        if not isinstance(item, str) or not _ENTITY.match(item) or item in favorites:
            continue
        domain = item.split(".", 1)[0]
        if domain in REFUSED_FAVORITE_DOMAINS or (kid and domain not in KID_DOMAINS):
            continue
        favorites.append(item)
    first_in = raw.get("first") if isinstance(raw.get("first"), dict) else {}
    ids = [tab["id"] for tab in tabs]
    first = {
        where: (first_in.get(where) if first_in.get(where) in ids else ids[0])
        for where in ("home", "away")
    }
    template_id = raw.get("template")
    return {
        "version": VERSION,
        "template": template_id if template_id in TEMPLATES else None,
        "tabs": tabs,
        "favorites": favorites[:MAX_FAVORITES],
        "first": first,
    }
