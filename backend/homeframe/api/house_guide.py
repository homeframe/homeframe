"""The house guide's connection: a Homedocs share link (house_guide/).

    GET    /api/house-guide/config   whether one is connected, and where (admin)
    PUT    /api/house-guide/config   connect: saved only once the link answers with pages
    DELETE /api/house-guide/config   disconnect
    PUT    /api/house-guide/options  whether a Guest TV, or a Kid one, may show the guide

The TVs read the guide over their own socket (tv/ha_proxy.py `tv_guide`),
where their profile is checked. The link's token is never returned.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from homeframe.auth.deps import get_context, require_admin
from homeframe.auth.users import User
from homeframe.core.context import AppContext
from homeframe.core.logging import get_logger
from homeframe.house_guide.client import HomedocsError
from homeframe.house_guide.config import GuideConnection, GuideLinkError, split_link
from homeframe.house_guide.service import guide_of, pages_in

log = get_logger(__name__)

router = APIRouter(prefix="/api/house-guide", tags=["house_guide"])


class GuideConfigIn(BaseModel):
    link: str = Field(min_length=1, max_length=1024)


class GuideOptionsIn(BaseModel):
    """What is left out stays as it was."""

    guests: bool | None = None
    kids: bool | None = None


async def _tell_tvs() -> None:
    """Every TV's Guide button comes or goes at once."""
    from homeframe.tv import tvs

    try:
        await tvs.push_all()
    except Exception:  # noqa: BLE001 - the connection is saved; a TV reads it when it reconnects
        log.exception("house_guide_push_failed")


@router.get("/config")
def read_config(
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_admin),
) -> dict:
    return guide_of(ctx).config.to_public()


@router.put("/config")
async def write_config(
    body: GuideConfigIn,
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_admin),
) -> dict:
    """Saved only once Homedocs answers with at least one page."""
    service = guide_of(ctx)
    try:
        base_url, token = split_link(body.link)
        pages = pages_in(await service.client.share(GuideConnection(base_url, token)))
    except GuideLinkError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except HomedocsError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    if not pages:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That link shares no pages yet")
    service.config.save(base_url, token)
    service.forget()
    await _tell_tvs()
    log.info("house_guide_connected", pages=len(pages))
    return {**service.config.to_public(), "pages": len(pages)}


@router.delete("/config")
async def clear_config(
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_admin),
) -> dict:
    service = guide_of(ctx)
    service.config.clear()
    service.forget()
    await _tell_tvs()
    return service.config.to_public()


@router.put("/options")
async def write_options(
    body: GuideOptionsIn,
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_admin),
) -> dict:
    config = guide_of(ctx).config
    if not config.set_readers(guests=body.guests, kids=body.kids):
        raise HTTPException(status.HTTP_409_CONFLICT, "Connect Homedocs first")
    await _tell_tvs()
    found = config.to_public()
    log.info("house_guide_options", guests=found["guests"], kids=found["kids"])
    return found
