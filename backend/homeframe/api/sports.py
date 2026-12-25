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

Following a first team turns the feature on, following none turns it off
(features/gates.py `switch_on_use`). With the feature off a screen is told
there are no teams, and nothing is read from outside.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from homeframe.auth.deps import get_context, require_admin, require_viewer
from homeframe.core.context import AppContext
from homeframe.sports import leagues
from homeframe.sports.service import sports_of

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
