"""Tunarr: live TV channels (#310).

    GET    /api/tunarr/config     the connection (admin)
    PUT    /api/tunarr/config     connect: the address is saved only once Tunarr says its version
    DELETE /api/tunarr/config     disconnect
    PUT    /api/tunarr/options    convert the channels' sound for the TVs, or not (tunarr/sound.py)
    GET    /api/tunarr/channels   each channel with what is on now and next (screens)
    POST   /api/tunarr/watch      put a channel on a Homeframe TV (screens)

The TVs read the same channels, with their stream addresses, at
/api/tv/live (tv/tv_api.py). Channels are read from Tunarr by one shared
reader (tunarr/service.py), never per screen.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from homeframe.api.media import _targets
from homeframe.auth.deps import caller_of, get_context, require_admin, require_viewer
from homeframe.auth.users import User
from homeframe.core.context import AppContext
from homeframe.core.logging import get_logger
from homeframe.media.watch import WatchConfigError, WatchInProgress
from homeframe.tunarr import sound
from homeframe.tunarr.client import TunarrError
from homeframe.tunarr.config import TunarrAddressError, clean_address
from homeframe.tunarr.service import TunarrService, tunarr_of

log = get_logger(__name__)

router = APIRouter(prefix="/api/tunarr", tags=["tunarr"])


class TunarrConfigIn(BaseModel):
    base_url: str = Field(min_length=1, max_length=512)


class TunarrOptionsIn(BaseModel):
    convert_sound: bool | None = None


def _public(service: TunarrService) -> dict:
    """The connection, and whether this server can convert sound (it has ffmpeg)."""
    return {**service.config.to_public(), "sound_available": sound.available()}


class TunarrWatchIn(BaseModel):
    target: str = Field(min_length=1, max_length=128)
    channel: str = Field(min_length=1, max_length=128)


@router.get("/config")
def read_config(
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_admin),
) -> dict:
    return _public(tunarr_of(ctx))


@router.put("/config")
async def write_config(
    body: TunarrConfigIn,
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_admin),
) -> dict:
    """Saved only once the address answers as Tunarr: a typo never saves."""
    service = tunarr_of(ctx)
    try:
        address = clean_address(body.base_url)
        version = await service.client.version(base=address)
    except TunarrAddressError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except TunarrError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    service.config.save(address, version)
    await service.refresh()
    service.wake()
    log.info("tunarr_connected", version=version, channels=len(service.channels()))
    return {**_public(service), "channels": len(service.channels())}


@router.delete("/config")
async def clear_config(
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_admin),
) -> dict:
    service = tunarr_of(ctx)
    service.config.clear()
    await service.refresh()
    service.wake()
    return _public(service)


@router.put("/options")
def write_options(
    body: TunarrOptionsIn,
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_admin),
) -> dict:
    """Takes effect at a TV's next read of the channels (about a minute)."""
    service = tunarr_of(ctx)
    if service.config.set_options(convert_sound=body.convert_sound) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tunarr is not connected")
    log.info("tunarr_options", convert_sound=service.config.convert_sound)
    return _public(service)


@router.get("/channels")
def read_channels(
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_viewer),
) -> dict:
    """What a screen's "On TV now" shows; nothing about Tunarr's address."""
    return tunarr_of(ctx).view()


@router.post("/watch")
async def watch_channel(
    body: TunarrWatchIn,
    ctx: AppContext = Depends(get_context),
    user: User = Depends(require_viewer),
) -> dict:
    """Put a channel on a TV: the Watch on TV chain, through the TV's own app."""
    service = tunarr_of(ctx)
    channel = next((c for c in service.channels() if c["id"] == body.channel), None)
    if channel is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That channel is not on Tunarr any more")
    target = next((t for t in _targets(ctx, user) if t.name == body.target and t.tv_id), None)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That TV can't play live channels")
    try:
        ok, steps = await ctx.watch.watch_live(target, channel, caller=caller_of(user))
    except WatchInProgress as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except WatchConfigError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    log.info("tunarr_watch", target=target.name, ok=ok, by=user.id)
    return {"ok": ok, "steps": [step.to_public() for step in steps]}
