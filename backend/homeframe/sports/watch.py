"""Put the game on the TV (#311): which TV app carries a game, and opening it.

ESPN names where a game is on (espn.py `broadcasts`: "CBS", "Fox", "ESPN+",
"Prime Video", "Apple TV", "NFL Net", a local station). Each name is matched
here to the apps that carry that network or service (`NETWORKS`), and each app
to the packages and names a TV reports it by (`SERVICES`; a TV sends its
installed apps with every report, tv/tvs.py). A screen is offered only the apps
a TV in the house has; with none, it is told which app would carry the game.

What this never does: say the game will be on. Opening Paramount+ on a TV is
opening the app; whether the household's plan has CBS, and finding the game in
it, are the app's. The live-TV services (YouTube TV and the like) are listed
for the broadcast and cable networks they generally carry, with the same
caveat. A local station or a regional sports network has no app here.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeframe.core.logging import get_logger

log = get_logger(__name__)

#: A game can be put on from this long before it starts...
WATCH_BEFORE = timedelta(minutes=30)
#: ...until it is final, or this long after its start if it never says so.
WATCH_AFTER = timedelta(hours=6)

_PACKAGE_RE = re.compile(r"^[A-Za-z0-9_.]{1,200}$")


@dataclass(frozen=True)
class Service:
    id: str
    name: str
    #: Android TV, Google TV and Fire TV package names.
    packages: tuple[str, ...] = ()
    #: The app's name as a TV lists it (case ignored), for a build whose package differs.
    labels: tuple[str, ...] = ()

    def matches(self, app: dict[str, str]) -> bool:
        if app.get("package") in self.packages:
            return True
        label = str(app.get("label") or "").strip().lower()
        return bool(label) and label in self.labels


SERVICES: dict[str, Service] = {
    s.id: s
    for s in (
        Service("espn", "ESPN", ("com.espn.gtv", "com.espn.score_center"), ("espn",)),
        Service(
            "paramount",
            "Paramount+",
            ("com.cbs.ott", "com.cbs.app", "com.cbs.ca"),
            ("paramount+", "paramount plus"),
        ),
        Service("peacock", "Peacock", ("com.peacocktv.peacockandroid",), ("peacock",)),
        Service(
            "prime",
            "Prime Video",
            (
                "com.amazon.amazonvideo.livingroom",
                "com.amazon.avod.thirdpartyclient",
                "com.amazon.avod",
            ),
            ("prime video", "amazon prime video"),
        ),
        Service(
            "apple_tv",
            "Apple TV",
            ("com.apple.atve.androidtv.appletv", "com.apple.atve.amazon.appletv"),
            ("apple tv",),
        ),
        Service(
            "netflix", "Netflix", ("com.netflix.ninja", "com.netflix.mediaclient"), ("netflix",)
        ),
        Service("max", "HBO Max", ("com.wbd.stream", "com.hbo.hbonow"), ("hbo max", "max")),
        Service("fox", "FOX One", (), ("fox one", "fox sports")),
        Service("nfl", "NFL", ("com.gotv.nflgamecenter.us.lite",), ("nfl", "nfl+")),
        Service("nba", "NBA", ("com.nbaimd.gametime.nba2011",), ("nba",)),
        Service("mlb", "MLB", ("com.bamnetworks.mobile.android.gameday.atbat",), ("mlb",)),
        Service(
            "youtube",
            "YouTube",
            ("com.google.android.youtube.tv", "com.amazon.firetv.youtube"),
            ("youtube",),
        ),
        Service(
            "youtube_tv", "YouTube TV", ("com.google.android.youtube.tvunplugged",), ("youtube tv",)
        ),
        Service("sling", "Sling TV", ("com.sling",), ("sling", "sling tv")),
        Service("fubo", "Fubo", ("com.fubo.firetv.screen", "com.fubotv.android"), ("fubo",)),
        Service(
            "directv",
            "DIRECTV",
            ("com.att.tv", "com.att.tv.openvideo"),
            ("directv", "directv stream"),
        ),
    )
}

#: The live-TV services, after a network's own app, for the networks they carry.
_LIVE = ("youtube_tv", "fubo", "directv")
_LIVE_CABLE = ("youtube_tv", "sling", "fubo", "directv")

#: ESPN's name for a network (lower case, matched whole) -> the apps that carry it, best first.
NETWORKS: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = tuple(
    (re.compile(pattern), services)
    for pattern, services in (
        (r"cbs", ("paramount", *_LIVE)),
        (r"paramount\+?", ("paramount",)),
        (r"cbs sports( network|net)?|cbssn", _LIVE),
        (r"fox|fox one", ("fox", *_LIVE)),
        (r"fs1|fs2|fox sports [12]|big ten network|btn", ("fox", *_LIVE_CABLE)),
        (r"nbc", ("peacock", *_LIVE)),
        (r"peacock", ("peacock",)),
        (r"usa( net(work)?)?", _LIVE_CABLE),
        (r"espn\+", ("espn",)),
        (
            r"espn|espn2|espnu|espnews|espn deportes|sec network|secn|acc network|accn",
            ("espn", *_LIVE_CABLE),
        ),
        (r"abc", ("espn", *_LIVE)),
        (r"tnt|tbs|trutv|tnt sports", ("max", *_LIVE_CABLE)),
        (r"max|hbo max", ("max",)),
        (r"prime video|amazon prime video|prime", ("prime",)),
        (r"netflix", ("netflix",)),
        (r"apple tv\+?|mls season pass|apple tv mls season pass", ("apple_tv",)),
        (r"nfl net(work)?|nfln", ("nfl", *_LIVE_CABLE)),
        (r"nfl\+|nfl redzone|redzone", ("nfl",)),
        (r"nba tv", ("nba", *_LIVE_CABLE)),
        (r"nba league pass", ("nba",)),
        (r"mlb network|mlbn", ("mlb", *_LIVE_CABLE)),
        (r"mlb\.tv", ("mlb",)),
        (r"nhl network", _LIVE_CABLE),
        (r"youtube", ("youtube",)),
        (r"youtube tv", ("youtube_tv",)),
    )
)


def services_for(network: str) -> tuple[str, ...]:
    """The apps that carry one of ESPN's network names; none for a local station."""
    name = " ".join(str(network or "").lower().split())
    for pattern, services in NETWORKS:
        if pattern.fullmatch(name):
            return services
    return ()


def _ordered(game: dict[str, Any]) -> list[dict[str, str]]:
    """The game's broadcasts, the one the tile names (`network`) first, national
    before local, then as ESPN listed them. Radio is not watched."""
    found = [b for b in game.get("broadcasts") or [] if b.get("type") != "radio"]
    shown = game.get("network")
    rank = {"national": 0, "home": 1, "away": 1, "": 2}
    return sorted(
        found,
        key=lambda b: (b.get("name") != shown, rank.get(b.get("market") or "", 2)),
    )


def carriers(game: dict[str, Any] | None) -> list[str]:
    """The ids of the apps that carry the game, best first (SERVICES)."""
    out: list[str] = []
    for b in _ordered(game or {}):
        for sid in services_for(b.get("name") or ""):
            if sid not in out:
                out.append(sid)
    return out


def _at(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def watchable(game: dict[str, Any] | None, now: datetime) -> bool:
    """Whether the game is on, or about to start: what "Watch on" is offered for."""
    if not game or not game.get("start"):
        return False
    if game.get("state") == "in":
        return True
    if game.get("state") != "pre" or game.get("time_known") is False:
        return False
    start = _at(game["start"])
    return start - WATCH_BEFORE <= now <= start + WATCH_AFTER


def summary(game: dict[str, Any] | None, now: datetime) -> dict[str, Any] | None:
    """What a team's tile needs to offer "Watch on": the apps' names; None when it can't."""
    if not watchable(game, now):
        return None
    return {"services": [SERVICES[s].name for s in carriers(game)]}


# --- the TVs ---------------------------------------------------------------------------


def apps_of(tv: dict[str, Any]) -> list[dict[str, str]]:
    """The apps a TV last reported (its `apps` column), well formed only."""
    try:
        apps = json.loads(tv.get("apps") or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(apps, list):
        return []
    return [
        {"package": str(a.get("package", "")), "label": str(a.get("label", ""))}
        for a in apps
        if isinstance(a, dict) and _PACKAGE_RE.match(str(a.get("package", "")))
    ]


def offers(game: dict[str, Any] | None, tvs: list[dict[str, Any]]) -> dict[str, Any]:
    """Per TV, the apps on it that carry the game, best first; and the apps
    that would (`missing`), when no TV has any of them.

    `tvs`: rows of the TVs table (tv/store.py), with `online`. An Apple TV is
    left out: apps there are not opened from Homeframe.
    """
    wanted = carriers(game)
    out: list[dict[str, Any]] = []
    for tv in tvs:
        if tv.get("apple"):
            continue
        apps = apps_of(tv)
        picked: list[dict[str, str]] = []
        for sid in wanted:
            app = next((a for a in apps if SERVICES[sid].matches(a)), None)
            if app is not None and all(p["package"] != app["package"] for p in picked):
                picked.append(
                    {"package": app["package"], "service": sid, "name": SERVICES[sid].name}
                )
        if picked:
            out.append(
                {
                    "tv": tv["id"],
                    "name": tv.get("name") or "",
                    "room": tv.get("room") or "",
                    "online": bool(tv.get("online")),
                    "apps": picked,
                }
            )
    return {
        "tvs": out,
        "services": [SERVICES[s].name for s in wanted],
        "missing": [] if out else [SERVICES[s].name for s in wanted[:3]],
    }


def allowed(game: dict[str, Any] | None, tv: dict[str, Any], package: str) -> bool:
    """Whether `package` is an app on `tv` that carries the game (what `offers` offered)."""
    for row in offers(game, [tv])["tvs"]:
        return any(a["package"] == package for a in row["apps"])
    return False


async def open_over_adb(tv: dict[str, Any], package: str) -> str | None:
    """Open the app over ADB, for a TV whose app is not connected; None, or what went wrong.

    `package` has been checked against the TV's own list (`allowed`) before it
    reaches the shell. A TV's launcher row is LEANBACK_LAUNCHER; a Fire TV app
    may have only LAUNCHER.
    """
    from homeframe.tv import adb

    if tv.get("apple"):
        return "Apps on an Apple TV can't be opened from Homeframe."
    if not tv.get("last_ip") or not _PACKAGE_RE.match(package):
        return "The TV hasn't reported an address yet."
    try:
        target = await adb.connect(tv["last_ip"], int(tv.get("adb_port") or 5555))
        for category in ("LEANBACK_LAUNCHER", "LAUNCHER"):
            out = await adb.shell(
                target, f"monkey -p {package} -c android.intent.category.{category} 1", timeout=15
            )
            if "No activities found" not in str(out):
                return None
    except Exception as exc:  # noqa: BLE001 - AdbError, a timeout: said, not raised
        log.warning("sports_watch_adb_failed", tv=tv.get("id"), error=str(exc))
        return "The TV didn't answer. Is it on the network?"
    return "The TV couldn't open that app."
