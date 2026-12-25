"""Sports (#306): the household's teams and their games (sports/).

  GET    /api/sports                        any screen: per team, what the tile
                                            shows now (sports/service.py `view`),
                                            when to ask again, and the house's
                                            time zone; a game on an antenna
                                            channel says which (`game.antenna`, #314)
  GET    /api/sports/leagues                the admin: the leagues a team is picked from
  GET    /api/sports/leagues/{league}/teams the admin: that league's teams, ESPN's list
                                            and the ones TeamTracker follows in
                                            Home Assistant
  GET    /api/sports/teams                  the admin: the household's teams, each
                                            with where its games come from now
  POST   /api/sports/teams                  the admin: follow a team from a list
                                            (`{"league", "team_id"}`)
  DELETE /api/sports/teams/{key}            the admin: stop following one
  GET    /api/sports/watch/{key}            any screen: "Watch on <TV>" for the team's
                                            game while it is on (sports/watch.py): per
                                            TV, the apps on it that carry the game
  POST   /api/sports/watch                  any screen: wake that TV and open that app
                                            (`{"team", "tv", "package"}`), only an app
                                            the GET offered; the same `media` rule as
                                            the TV's remote (permissions/http.py)
  GET    /api/sports/tv                     on the TVs' listener, a TV by its device
                                            token: the teams on now or playing today,
                                            for its home screen's info card

Following a first team turns the feature on, following none turns it off
(features/gates.py `switch_on_use`). With the feature off a screen is told
there are no teams, and nothing is read from outside.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field

from homeframe.auth.deps import get_context, require_admin, require_viewer
from homeframe.core.context import AppContext
from homeframe.core.logging import get_logger
from homeframe.sports import leagues, watch
from homeframe.sports.service import sports_of

log = get_logger(__name__)

router = APIRouter(prefix="/api/sports", tags=["sports"])


def _on(ctx: AppContext) -> bool:
    from homeframe.features.gates import feature_on

    return feature_on(ctx, "sports")


@router.get("")
async def games(
    ctx: AppContext = Depends(get_context),
    _viewer: Any = Depends(require_viewer),
) -> dict[str, Any]:
    from homeframe.core.timezone import house_zone_name

    # The house's zone, for the tile's "Today" and its times on the house's clock.
    zone = house_zone_name()
    if not _on(ctx):
        return {"teams": [], "live": False, "ask_again": 300, "zone": zone, "on": False}
    view = await sports_of(ctx).view()
    return {**view, "teams": _with_antenna(ctx, view["teams"]), "zone": zone, "on": True}


def _with_antenna(ctx: AppContext, teams: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each game's antenna channel (#314), when an HDHomeRun has the network it
    is on: `game.antenna` = {"id", "number", "name"} ("Patriots on CBS: channel
    7.1"), by the network map (Connections -> HDHomeRun). Copies: the poller's
    own view is left as it is."""
    from homeframe.hdhomerun.service import hdhomerun_of

    antenna = hdhomerun_of(ctx)
    if not antenna.config.is_configured:
        return teams
    out = []
    for team in teams:
        game = team.get("game")
        found = antenna.channel_for_game(game) if isinstance(game, dict) else None
        out.append({**team, "game": {**game, "antenna": found}} if found else team)
    return out


@router.get("/leagues")
def list_leagues(_admin: Any = Depends(require_admin)) -> dict[str, Any]:
    return {"leagues": [league.public() for league in leagues.LEAGUES]}


@router.get("/leagues/{league_id}/teams")
async def league_teams(
    league_id: str,
    ctx: AppContext = Depends(get_context),
    _admin: Any = Depends(require_admin),
) -> dict[str, Any]:
    try:
        return await sports_of(ctx).catalog(league_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


async def _listing(ctx: AppContext) -> dict[str, Any]:
    from homeframe.core.timezone import house_zone_name

    service = sports_of(ctx)
    view = await service.view() if service.teams() else {"teams": []}
    return {
        "teams": [
            {
                "key": t["key"],
                "league": t["league"],
                "name": t["name"],
                "short": t["short"],
                "source": t["source"],
                "error": t["error"],
                "show": t["show"],
                "game": t["game"],
                "next": t["next"],
            }
            for t in view["teams"]
        ],
        "on": _on(ctx),
        # The house's zone: the admin says game times on the house's clock (#311).
        "zone": house_zone_name(),
    }


@router.get("/teams")
async def list_teams(
    ctx: AppContext = Depends(get_context),
    _admin: Any = Depends(require_admin),
) -> dict[str, Any]:
    return await _listing(ctx)


class TeamPick(BaseModel):
    league: str = Field(max_length=16)
    team_id: str = Field(max_length=32, pattern=r"^[0-9A-Za-z_-]+$")


@router.post("/teams")
async def add_team(
    body: TeamPick,
    ctx: AppContext = Depends(get_context),
    _admin: Any = Depends(require_admin),
) -> dict[str, Any]:
    try:
        await sports_of(ctx).add(body.league, body.team_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return await _listing(ctx)


@router.delete("/teams/{key}")
async def remove_team(
    key: str,
    ctx: AppContext = Depends(get_context),
    _admin: Any = Depends(require_admin),
) -> dict[str, Any]:
    if not sports_of(ctx).remove(key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That team is not followed.")
    return await _listing(ctx)


# --- put the game on the TV (#311) ------------------------------------------------------


def _tvs(room: str | None = None) -> list[dict[str, Any]]:
    """The TVs that ever ran the app, the asking screen's room first."""
    from homeframe.tv import platform as tv_platform
    from homeframe.tv import store as db
    from homeframe.tv.pubsub import hub

    rows = db.q("select * from tvs order by name")
    found = [
        {**row, "apple": tv_platform.is_apple(row), "online": hub.online(row["id"])}
        for row in rows
        if row.get("app_version") or float(row.get("last_seen") or 0) > 0
    ]
    return sorted(found, key=lambda tv: bool(room) and tv.get("room") != room) if room else found


async def _watchable(ctx: AppContext, key: str) -> dict[str, Any]:
    if not _on(ctx):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That team is not followed.")
    team = await sports_of(ctx).team_view(key)
    if team is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That team is not followed.")
    return team


@router.get("/watch/{key}")
async def watch_offers(
    key: str,
    ctx: AppContext = Depends(get_context),
    viewer: Any = Depends(require_viewer),
) -> dict[str, Any]:
    team = await _watchable(ctx, key)
    game = team["game"] if team.get("watch") else None
    if game is None:
        return {"key": key, "on": False, "network": None, "tvs": [], "services": [], "missing": []}
    offered = watch.offers(game, _tvs(getattr(viewer, "room_id", None)))
    for tv in offered["tvs"]:
        tv.pop("room", None)
    return {"key": key, "on": True, "network": game.get("network"), **offered}


class WatchPick(BaseModel):
    team: str = Field(max_length=64)
    tv: str = Field(max_length=64)
    package: str = Field(max_length=200, pattern=r"^[A-Za-z0-9_.]+$")


@router.post("/watch")
async def watch_game(
    body: WatchPick,
    ctx: AppContext = Depends(get_context),
    _viewer: Any = Depends(require_viewer),
) -> dict[str, Any]:
    from homeframe.tv import tvs as tv_hub
    from homeframe.tv.watch_link import TvWatchLink

    team = await _watchable(ctx, body.team)
    game = team["game"] if team.get("watch") else None
    if game is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That game isn't on now.")
    tv = next((t for t in _tvs() if t["id"] == body.tv), None)
    if tv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That TV isn't set up.")
    # Only an app the TV itself listed, that carries this game: the package
    # goes to the TV (and, as a last resort, into an ADB shell command).
    if not watch.allowed(game, tv, body.package):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That app doesn't carry this game.")
    link = TvWatchLink()
    woke = await link.wake(tv["id"])
    reached = await tv_hub.command(tv["id"], "open_app", {"package": body.package})
    if not reached:
        problem = await watch.open_over_adb(tv, body.package)
        if problem:
            raise HTTPException(status.HTTP_409_CONFLICT, problem)
    log.info("sports_watch", team=body.team, tv=tv["id"], package=body.package, woke=woke is None)
    return {"ok": True}


# The TVs' own listener (tv/server.py `create_tv_app`), a TV by its device
# token; its context is bound there at startup (`tv_ctx`).
tv_ctx: Any = None
tv_router = APIRouter(prefix="/api/sports", tags=["sports"])


@tv_router.get("/tv")
async def for_tv(x_device_token: str | None = Header(None)) -> dict[str, Any]:
    """A TV's home screen: the followed teams that are on or play today (sports/tv.py)."""
    from homeframe.core.timezone import house_zone_name
    from homeframe.sports.tv import today
    from homeframe.tv.tv_api import tv_for_token

    tv_for_token(x_device_token)
    zone = house_zone_name()
    ctx = tv_ctx
    if ctx is None or not _on(ctx):
        return {"teams": [], "ask_again": 900, "zone": zone}
    service = sports_of(ctx)
    view = await service.view()
    return {
        "teams": today(view, zone, service.now()),
        "ask_again": view["ask_again"],
        "zone": zone,
    }
