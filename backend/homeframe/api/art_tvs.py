"""The household's photos on a Samsung Frame TV in Art Mode (#398; art_tv/).

  GET    /api/art-tvs              the TVs, what each last did, the rooms with photos
  POST   /api/art-tvs              pair with the TV at an address and add it
  PUT    /api/art-tvs/{id}         its settings
  POST   /api/art-tvs/{id}/pair    ask the TV to let Homeframe in again
  POST   /api/art-tvs/{id}/change  change the picture now, by the same rules
  DELETE /api/art-tvs/{id}         take Homeframe's pictures off it and forget it

Admins only. Pairing waits while somebody presses Allow on the TV, and is the
only thing here that puts anything on a TV that is not in Art Mode; the TV has
to be on already. The token it gives is kept in the secret store and is in no
answer: `paired` says whether there is one.
"""

from __future__ import annotations

import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from homeframe.art_tv import service as art_service
from homeframe.art_tv.client import About, FrameTvError
from homeframe.art_tv.model import (
    FEATURE,
    TVS_MAX,
    ArtTv,
    Every,
    home_address,
    same_photos,
    store_of,
)
from homeframe.art_tv.picture import screen_id
from homeframe.auth.deps import get_context, require_admin
from homeframe.auth.users import User
from homeframe.core.context import AppContext
from homeframe.pictures import shown
from homeframe.pictures.rules import PhotoRules

router = APIRouter(prefix="/api/art-tvs", tags=["art-tvs"])


def _refuse(code: int, words: str, name: str) -> HTTPException:
    return HTTPException(code, detail={"error": words, "code": name})


_WHY = {
    "unreachable": "Nothing answered at that address. Check that the TV is on and on the "
                   "same network as Homeframe.",
    "not_paired": "The TV did not let Homeframe in. Choose Allow on the TV when it asks.",
    "standby": "Turn the TV on first, so it can ask you to allow Homeframe.",
    "no_art": "That TV does not have an Art Mode Homeframe can use.",
    "other_tv": "A different TV answers at that address now.",
    "known": "That TV is already here.",
    "full": "That is as many TVs as Homeframe keeps.",
    "off": "Photos on Samsung Frame TVs is off. Turn it on under Features first.",
}


def _no(name: str, code: int = status.HTTP_409_CONFLICT) -> HTTPException:
    return _refuse(code, _WHY[name], name)


def _tv(ctx: Any, tv_id: str) -> ArtTv:
    tv = store_of(ctx).get(tv_id)
    if tv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such TV")
    return tv


def _view(ctx: Any) -> dict[str, Any]:
    store = store_of(ctx)
    rows = []
    for tv in store.tvs():
        state = store.state(tv.id)
        rows.append({
            **tv.model_dump(mode="json", exclude={"device_id"}),
            "paired": bool(store.token(tv.id)),
            # Only on the models where "standby" can mean Art Mode.
            "standby_in_art": tv.year >= art_service.STANDBY_IN_ART_FROM,
            "status": {"outcome": state.outcome, "stopped": state.stopped,
                       "changed_at": state.changed_at, "checked_at": state.checked_at,
                       "pictures": len(state.ours) + len(state.unconfirmed)},
        })
    return {
        "feature_on": art_service.art_tvs_of(ctx).on(),
        "tvs": rows,
        "rooms": [{"id": room.id, "name": room.name}
                  for room in sorted(ctx.panels.list_rooms(), key=lambda r: r.name.lower())
                  if room.photos is not None and room.photos.set],
    }


@router.get("")
def art_tvs(ctx: AppContext = Depends(get_context),
            _admin: User = Depends(require_admin)) -> dict[str, Any]:
    return _view(ctx)


async def _pair(host: str) -> tuple[About, str]:
    """The TV at `host` and the token it gave, once somebody pressed Allow."""
    client = art_service.connect(host, "")
    try:
        about = await client.about()
        if about.power != "on":
            # The prompt would be asked of a dark screen, or wake it.
            raise _no("standby")
        token = await client.pair()
    except FrameTvError as exc:
        raise _no("unreachable" if exc.code == "unreachable" else "not_paired",
                  status.HTTP_502_BAD_GATEWAY) from exc
    try:
        async with client.art() as art:
            await art.showing_art()
            usable = await art.version() >= art_service.ART_VERSION_LEAST
    except FrameTvError as exc:
        raise _no("no_art") from exc
    if not usable:
        raise _no("no_art")
    return about, client.token or token


class NewTv(BaseModel):
    host: str = Field(max_length=64)
    name: str = Field(default="", max_length=64)


@router.post("")
async def add(body: NewTv, request: Request, ctx: AppContext = Depends(get_context),
              admin: User = Depends(require_admin)) -> dict[str, Any]:
    from homeframe.features.gates import switch_on_use

    store = store_of(ctx)
    try:
        host = home_address(body.host)
    except ValueError as exc:
        raise _refuse(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc), "address") from exc
    if any(tv.host == host for tv in store.tvs()):
        raise _no("known")
    if len(store.tvs()) >= TVS_MAX:
        raise _no("full")
    about, token = await _pair(host)
    if about.id and any(tv.device_id == about.id for tv in store.tvs()):
        raise _no("known")
    first = not store.tvs()
    tv = store.put(ArtTv(
        id=secrets.token_hex(6), host=host, device_id=about.id, model=about.model,
        year=about.year,
        name=body.name.strip() or about.name.strip() or about.model or "Frame TV",
        # Nothing shows until somebody has looked at which photos these are.
        on=False,
    ))
    store.save_token(tv.id, token)
    if first:
        switch_on_use(ctx, FEATURE, True)
    ctx.audit.record(actor=f"user:{admin.id}", action="art_tvs.add", target=tv.id,
                     detail={"model": tv.model}, request=request)
    return _view(ctx)


class TvSettings(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    on: bool
    every: Every
    room_id: str | None = None
    albums: list[str] = Field(default_factory=list, max_length=32)
    leave_out: list[str] = Field(default_factory=list, max_length=32)
    rules: PhotoRules = Field(default_factory=PhotoRules)
    trust_standby: bool = False


@router.put("/{tv_id}")
def save(tv_id: str, body: TvSettings, request: Request,
         ctx: AppContext = Depends(get_context),
         admin: User = Depends(require_admin)) -> dict[str, Any]:
    store = store_of(ctx)
    tv = _tv(ctx, tv_id)
    try:
        new = ArtTv.model_validate({**tv.model_dump(), **body.model_dump()})
    except ValueError as exc:
        raise _refuse(status.HTTP_422_UNPROCESSABLE_CONTENT,
                      "Those settings cannot be saved", "invalid") from exc
    store.put(new)
    if not same_photos(new, tv):
        # Somebody left out, or another album: not tomorrow, at the next look.
        state = store.state(tv_id)
        state.changed_at = None
        store.save_state(tv_id, state)
    ctx.audit.record(actor=f"user:{admin.id}", action="art_tvs.save", target=tv_id,
                     detail={"on": new.on, "every": new.every}, request=request)
    art_service.art_tvs_of(ctx).poke(tv_id)
    return _view(ctx)


@router.post("/{tv_id}/pair")
async def pair_again(tv_id: str, request: Request, ctx: AppContext = Depends(get_context),
                     admin: User = Depends(require_admin)) -> dict[str, Any]:
    store = store_of(ctx)
    tv = _tv(ctx, tv_id)
    about, token = await _pair(tv.host)
    if tv.device_id and about.id != tv.device_id:
        raise _no("other_tv")
    store.save_token(tv_id, token)
    state = store.state(tv_id)
    state.stopped = state.outcome = ""
    store.save_state(tv_id, state)
    ctx.audit.record(actor=f"user:{admin.id}", action="art_tvs.pair", target=tv_id,
                     request=request)
    art_service.art_tvs_of(ctx).poke(tv_id)
    return _view(ctx)


@router.post("/{tv_id}/change")
async def change(tv_id: str, ctx: AppContext = Depends(get_context),
                 _admin: User = Depends(require_admin)) -> dict[str, Any]:
    """Also how a TV Homeframe stopped on is started again."""
    _tv(ctx, tv_id)
    service = art_service.art_tvs_of(ctx)
    if not service.on():
        raise _no("off")
    store = store_of(ctx)
    state = store.state(tv_id)
    if state.stopped and state.stopped != "not_paired":
        if state.stopped == "cannot_delete":
            # Deleted on the TV by now, as the admin asks; any still there is
            # known by its date only while it is in this list.
            state.unconfirmed = []
        state.stopped = ""
        store.save_state(tv_id, state)
    outcome = await service.change(tv_id)
    service.poke(tv_id)
    return {**_view(ctx), "outcome": outcome}


@router.delete("/{tv_id}")
async def remove(tv_id: str, request: Request, ctx: AppContext = Depends(get_context),
                 admin: User = Depends(require_admin)) -> dict[str, Any]:
    tv = _tv(ctx, tv_id)
    left = await art_service.art_tvs_of(ctx).clean(tv_id)
    store_of(ctx).remove(tv_id)
    shown.forget(screen_id(tv))
    ctx.audit.record(actor=f"user:{admin.id}", action="art_tvs.remove", target=tv_id,
                     request=request)
    return {**_view(ctx), "left": left}
