"""Air quality, pollen and UV (air/, #350).

GET /api/air/now       any screen: `{"air": [notice, ...]}`, the lines worth
                       saying now (air/levels.py `notices`); [] with the feature
                       off or the air, pollen and UV all fine. A kid's screen or
                       phone (the Kid profile) gets `{"kind": "outside", "hint"}`
                       first, in place of the outside, pollen and UV lines (#371):
                       "inside", "sun", "pollen", or "" with nothing to say
GET /api/air/readings  any screen: the air quality screen's readings, one group
                       each for outdoor air, pollen, UV and indoor air with its
                       value and band (null when missing), the notices now, and
                       `on: false` with the feature off
GET /api/air       the admin: the settings, every sensor found with its
                   reading, and the lines now
PUT /api/air       the admin: the settings (a whole `AirSettings`), and `on`
                   to switch the feature on or off from its own page
                   (features/gates.py `switch_on_use`), then as GET
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from homeframe.air import settings as air_settings
from homeframe.air.service import FEATURE, air_of
from homeframe.auth.deps import get_context, require_admin, require_viewer
from homeframe.auth.users import User
from homeframe.core.context import AppContext
from homeframe.core.logging import get_logger

log = get_logger(__name__)

#: A kid's screen says these in one "outside today" hint instead (#371).
OUTSIDE_KINDS = frozenset({"outdoor", "pollen", "uv"})

router = APIRouter(prefix="/api/air", tags=["air"])


class AirBody(air_settings.AirSettings):
    #: Show the air on the screens: the feature's switch, from its own page.
    on: bool | None = None


def is_kid(ctx: AppContext, viewer: Any) -> bool:
    """Whether the caller is a kid's screen or a kid's own phone or account."""
    permissions = getattr(ctx, "permissions", None)
    if permissions is None:
        return False
    caller = (
        f"user:{viewer.id}"
        if isinstance(viewer, User)
        else f"panel:{getattr(viewer, 'id', '')}"
    )
    try:
        policies = permissions.policies_for(caller)
    except Exception:  # noqa: BLE001 - unreadable: the grown-ups' lines, never none
        log.info("air_profile_unread", caller=caller)
        return False
    return any(getattr(p, "profile", "") == "kid" for p in policies or [])


@router.get("/now")
async def air_now(
    ctx: AppContext = Depends(get_context),
    viewer: Any = Depends(require_viewer),
) -> dict[str, Any]:
    service = air_of(ctx)
    said = await service.now()
    if service.on() and is_kid(ctx, viewer):
        rest = [notice for notice in said if notice.get("kind") not in OUTSIDE_KINDS]
        said = [{"kind": "outside", "hint": service.outside_today()}, *rest]
    return {"air": said}


@router.get("/readings")
async def air_readings(
    ctx: AppContext = Depends(get_context),
    _viewer: Any = Depends(require_viewer),
) -> dict[str, Any]:
    return await air_of(ctx).screen()


@router.get("")
async def air_overview(
    ctx: AppContext = Depends(get_context),
    _admin: User = Depends(require_admin),
) -> dict[str, Any]:
    service = air_of(ctx)
    await service.refresh()
    return service.overview()


@router.put("")
async def save_air(
    body: AirBody,
    request: Request,
    ctx: AppContext = Depends(get_context),
    admin: User = Depends(require_admin),
) -> dict[str, Any]:
    from homeframe.features.gates import switch_on_use

    air_settings.save(ctx, air_settings.AirSettings.model_validate(body.model_dump(exclude={"on"})))
    service = air_of(ctx)
    was_on = service.on()
    if body.on is not None:
        switch_on_use(ctx, FEATURE, body.on)
        if service.on() != was_on:
            ctx.directives.reload_all()
    await service.refresh()
    await service.tick()
    ctx.audit.record(
        actor=admin.id,
        action="air.settings",
        target=None,
        detail={"on": body.on, "alert": body.alert, "sensors": len(body.sensors)},
        request=request,
        outcome="ok",
    )
    return service.overview()
