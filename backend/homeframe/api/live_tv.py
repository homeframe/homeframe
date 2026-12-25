"""Live TV, both sources at once (#314): the antenna (HDHomeRun) and the house's channels (Tunarr).

    GET  /api/live-tv/channels   the groups, antenna first, each channel with now and next (screens)
    POST /api/live-tv/watch      put any channel on a Homeframe TV (screens)

A group is left out until its source is connected (media/live_tv.py). The
TVs read the same groups, with stream addresses, at /api/tv/live.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from homeframe.api.media import _targets
from homeframe.auth.deps import caller_of, get_context, require_viewer
from homeframe.auth.users import User
from homeframe.core.context import AppContext
from homeframe.core.logging import get_logger
from homeframe.media import live_tv
from homeframe.media.watch import WatchConfigError, WatchInProgress

log = get_logger(__name__)

router = APIRouter(prefix="/api/live-tv", tags=["live_tv"])


class LiveWatchIn(BaseModel):
    target: str = Field(min_length=1, max_length=128)
    channel: str = Field(min_length=1, max_length=128)


@router.get("/channels")
def read_channels(
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_viewer),
) -> dict:
    """What a screen's "On TV now" shows: no stream or source addresses."""
    return live_tv.view(ctx)


@router.post("/watch")
async def watch_channel(
    body: LiveWatchIn,
    ctx: AppContext = Depends(get_context),
    user: User = Depends(require_viewer),
) -> dict:
    """Put a channel on a TV: the Watch on TV chain, through the TV's own app,
    which plays it straight from the tuner or from Tunarr."""
    channel = live_tv.find(ctx, body.channel)
    if channel is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That channel is not there any more")
    target = next((t for t in _targets(ctx, user) if t.name == body.target and t.tv_id), None)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That TV can't play live channels")
    try:
        ok, steps = await ctx.watch.watch_live(target, channel, caller=caller_of(user))
    except WatchInProgress as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except WatchConfigError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    log.info("live_tv_watch", target=target.name, source=channel["source"], ok=ok, by=user.id)
    return {"ok": ok, "steps": [step.to_public() for step in steps]}
