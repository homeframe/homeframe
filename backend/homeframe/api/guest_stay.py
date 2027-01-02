"""Guest staying over (#410, guest_stay/service.py).

  GET /api/guest-stay               a screen or a signed-in phone: the rooms it shows
                                    the switch for, each with its stay
  PUT /api/guest-stay/{room}        turn a room's stay on (with its end) or off; a
                                    room's screen only its own room
  GET /api/guest-stay/admin         admin: which rooms offer it, every room, the stays
  PUT /api/guest-stay/admin/rooms   admin: which rooms offer it

The screens are told of a change as a `guest_stay` directive; these routes are
for the switch itself and for a screen that wants to ask again.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from homeframe.auth.deps import current_panel, get_context, require_admin, require_viewer
from homeframe.auth.users import User
from homeframe.core.context import AppContext
from homeframe.guest_stay.service import MAX_ROOMS, StayError, guest_stays_of

router = APIRouter(prefix="/api/guest-stay", tags=["guest-stay"])


class StayBody(BaseModel):
    on: bool
    #: When it ends by itself; None: the next morning at 11.
    until: datetime | None = None
    #: No end: until somebody turns it off.
    open_ended: bool = False


class RoomsBody(BaseModel):
    rooms: list[str] = Field(default_factory=list, max_length=MAX_ROOMS)


def _key(viewer: Any, panel: Any) -> str:
    from homeframe.rules.presence import viewer_key

    if panel is not None:
        return str(panel.id)
    return viewer_key(str(getattr(viewer, "id", "")))


def _by(viewer: Any, panel: Any) -> str:
    return f"panel:{panel.id}" if panel is not None else f"user:{getattr(viewer, 'id', '')}"


def _refused(exc: StayError) -> HTTPException:
    return HTTPException(exc.status, {"error": exc.message, "code": exc.code})


@router.get("")
def rooms(
    ctx: AppContext = Depends(get_context),
    viewer=Depends(require_viewer),
    panel=Depends(current_panel),
) -> dict[str, Any]:
    return {"rooms": guest_stays_of(ctx).view_for(_key(viewer, panel))}


@router.put("/{room}")
async def set_stay(
    room: str,
    body: StayBody,
    request: Request,
    ctx: AppContext = Depends(get_context),
    viewer=Depends(require_viewer),
    panel=Depends(current_panel),
) -> dict[str, Any]:
    stays = guest_stays_of(ctx)
    if not stays.may_change(room, panel=panel):
        raise HTTPException(403, {"error": "A room's screen switches its own room only.",
                                  "code": "other_room"})
    by = _by(viewer, panel)
    try:
        if body.on:
            view = stays.start(room, by=by, until=body.until, open_ended=body.open_ended)
        else:
            view = stays.end(room, by=by)
    except StayError as exc:
        raise _refused(exc) from exc
    ctx.audit.record(actor=by, action="guest_stay.on" if body.on else "guest_stay.off",
                     target=room, detail={"until": view.get("until")}, request=request)
    return view


@router.get("/admin")
def admin_view(
    ctx: AppContext = Depends(get_context), _admin: User = Depends(require_admin)
) -> dict[str, Any]:
    stays = guest_stays_of(ctx)
    return {
        "offered": stays.offered(),
        "rooms": [{"id": r.id, "name": r.name}
                  for r in sorted(ctx.panels.list_rooms(), key=lambda r: r.name.lower())],
        "stays": stays.view(),
    }


@router.put("/admin/rooms")
async def save_rooms(
    body: RoomsBody,
    request: Request,
    ctx: AppContext = Depends(get_context),
    admin: User = Depends(require_admin),
) -> dict[str, Any]:
    try:
        guest_stays_of(ctx).set_offered(body.rooms, by=f"user:{admin.id}")
    except StayError as exc:
        raise _refused(exc) from exc
    ctx.audit.record(actor=admin.id, action="guest_stay.rooms", target=None,
                     detail={"rooms": body.rooms}, request=request)
    return admin_view(ctx, admin)
