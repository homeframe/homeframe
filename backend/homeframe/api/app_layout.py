"""A person's own app layout (core/app_layout.py, docs/APP-MODE.md).

  GET    /api/app/layout          the asker's layout: their personal app, or their
                                  signed-in phone; 404 for a room's screen
  PUT    /api/app/layout          {layout}: keep their edit (checked, trimmed)
  POST   /api/app/layout/reset    {template}: start again from a starting layout
  GET    /api/app/timers          the house's timers the asker may see (panels/timers.py)
  POST   /api/app/timers/{id}/{action}  add (a minute), pause, resume or cancel one
  GET    /api/app/templates/{id}  a starting layout as a preview draws it
  GET    /api/app/layouts         admin: every person's layout, as kept
  DELETE /api/app/layouts/{key}   admin: reset someone's to their default

A room's screen is a display and has no app layout: only someone's own app
(a personal panel, panels/personal.py) or a signed-in person may ask. The
layout says what the app shows and where; it grants nothing. Every control on
it goes through the same checks as anywhere else.
"""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from homeframe.auth.deps import (
    current_panel,
    current_user,
    get_context,
    require_admin,
    require_viewer,
)
from homeframe.auth.users import User
from homeframe.core import app_layout
from homeframe.core.context import AppContext
from homeframe.core.logging import get_logger
from homeframe.models.person import person_id_for
from homeframe.panels import timers
from homeframe.storage.json_store import RecordNotFound, StorageError

log = get_logger(__name__)

router = APIRouter(tags=["app layout"])

COLLECTION = "app_layouts"
_KEY = re.compile(r"^[a-z0-9_-]{1,80}$")


def _store(ctx: AppContext) -> Any:
    return ctx.store.collection(COLLECTION, current_version=1)


class Owner:
    """Whose app this is: the account, its person (if linked) and the record key."""

    def __init__(self, ctx: AppContext, user: Any) -> None:
        self.user = user
        entity = getattr(user, "person_entity_id", None)
        self.person = ctx.people.get(person_id_for(entity)) if entity else None
        self.key = self.person.id if self.person else f"account-{user.id}"
        # A Guest's or a Kid's account (permissions/boards.py) gets a kid's layout:
        # no doors, cameras, climate or car, and favorites only from its own boards.
        self.kid = _held(ctx, user) or _is_kid(ctx, self.person)
        self.scope = _scope(ctx, user) if self.kid else None
        self.name = (
            (self.person.display_name if self.person else "")
            or getattr(user, "name", "")
            or user.id
        )


def _held(ctx: AppContext, user: Any) -> bool:
    """Whether the account is held to its own boards (a Guest's or a Kid's profile)."""
    from homeframe.permissions.boards import HELD_TO_OWN, profiles_of

    return bool(HELD_TO_OWN & profiles_of(ctx, f"user:{user.id}"))


def _scope(ctx: AppContext, user: Any) -> set[str] | None:
    """The entities a held account may read about; an empty set when unreadable."""
    from homeframe.permissions.boards import entity_scope_for_user

    try:
        return entity_scope_for_user(ctx, user)
    except Exception:  # noqa: BLE001 - unreadable: held, never widened
        log.exception("app_layout_scope_unread", user=user.id)
        return set()


def _trim(owner: Owner, layout: dict[str, Any]) -> dict[str, Any]:
    """Favorites a held account may not read about are dropped, as kept and as sent."""
    if owner.scope is not None:
        layout["favorites"] = [f for f in layout.get("favorites", []) if f in owner.scope]
    return layout


def _is_kid(ctx: AppContext, person: Any) -> bool:
    if person is None:
        return False
    if getattr(person, "kid", False):
        return True
    permissions = getattr(ctx, "permissions", None)
    if permissions is None:
        return False
    try:
        return permissions.person_assignment(person.id).profile == "kid"
    except Exception:  # noqa: BLE001 - unreadable permissions: not a kid by default
        log.exception("app_layout_profile_unread", person=person.id)
        return False


def opens_apart(ctx: AppContext, user: Any) -> bool:
    """Whether this person's app opens on another tab while they are away: then
    their `person.*` is worth watching (rules/presence_switch.py)."""
    kept = _kept(ctx, Owner(ctx, user).key)
    first = ((kept or {}).get("layout") or {}).get("first") or {}
    return first.get("home") != first.get("away")


def _owner(ctx: AppContext, user: Any, panel: Any) -> Owner:
    """The app's owner, or 404: a room's screen is a display, not an app."""
    if panel is not None:
        from homeframe.panels import personal

        account = personal.owner(ctx, panel)
        if account is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "A room's screen has no app layout.")
        return Owner(ctx, account)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in first.")
    return Owner(ctx, user)


def _kept(ctx: AppContext, key: str) -> dict[str, Any] | None:
    try:
        return dict(_store(ctx).get(key))
    except (RecordNotFound, StorageError):
        return None


def _layout_of(ctx: AppContext, owner: Owner) -> tuple[dict[str, Any], bool]:
    """Their layout as kept (checked again: a kid stays a kid), else their default."""
    kept = _kept(ctx, owner.key)
    if kept and isinstance(kept.get("layout"), dict):
        try:
            return _trim(owner, app_layout.validate(kept["layout"], kid=owner.kid)), True
        except app_layout.LayoutError:
            log.warning("app_layout_unreadable", key=owner.key)
    return app_layout.default_layout(kid=owner.kid), False


def _out(ctx: AppContext, owner: Owner, panel: Any = None) -> dict[str, Any]:
    from homeframe.panels import phone_where

    layout, stored = _layout_of(ctx, owner)
    # Not somebody Home Assistant says it for by now: the board has them.
    told = [] if owner.kid else [
        one for one in phone_where.household(ctx)
        if phone_where.word(ctx.states.get(one.entity_id) if one.entity_id else None) is None
    ]
    return {
        "layout": layout,
        # Which of `first` it opens on (#400); None: not known, the board says.
        "where": phone_where.where_of(ctx, owner.user),
        # Who is home by their own phones (the board has Home Assistant's people),
        # by name; not for a Guest's or a Kid's app, which shows no such line.
        "house": [
            {"name": one.name, "where": one.where,
             **({"me": True} if one.user_id == owner.user.id else {})}
            for one in told
        ],
        # Somebody else's whereabouts are not known: "Nobody's home" is not said.
        "unsure": bool(told) and phone_where.unsure(ctx, ctx.states.get),
        # The house's timers (#400), so the app opens with them and asks nothing more.
        "timers": timers.listed(ctx, owner.user, _asker(owner, panel)),
        "stored": stored,
        "person": {"key": owner.key, "name": owner.name, "kid": owner.kid},
        "templates": app_layout.templates_out(),
        "sections": [
            s for s in app_layout.SECTIONS if not (owner.kid and s in app_layout.KID_REFUSED)
        ],
        "tab_kinds": [
            k for k in app_layout.TAB_KINDS
            if not (owner.kid and k in app_layout.KID_REFUSED_TABS)
        ],
        "max_tabs": app_layout.MAX_TABS,
    }


def _keep(ctx: AppContext, owner: Owner, layout: dict[str, Any], by: str) -> None:
    _store(ctx).put(owner.key, {"layout": layout, "user_id": owner.user.id, "by": by})


def answer_for(ctx: AppContext, user: Any, panel: Any) -> dict[str, Any] | None:
    """What GET /api/app/layout answers this caller, or None where it refuses (a
    room's screen, nobody signed in): handed to a phone in its page
    (api/runtime.py `phone_boot`, #327), so its first boot does not wait for it."""
    try:
        return _out(ctx, _owner(ctx, user, panel), panel)
    except HTTPException:
        return None


@router.get("/api/app/layout")
def get_layout(
    ctx: AppContext = Depends(get_context),
    _viewer: Any = Depends(require_viewer),
    user: User | None = Depends(current_user),
    panel: Any = Depends(current_panel),
) -> dict[str, Any]:
    return _out(ctx, _owner(ctx, user, panel), panel)


@router.get("/api/app/timers")
def get_timers(
    ctx: AppContext = Depends(get_context),
    _viewer: Any = Depends(require_viewer),
    user: User | None = Depends(current_user),
    panel: Any = Depends(current_panel),
) -> dict[str, Any]:
    """Every timer of the house this person may see (#400), Home Assistant's on
    the boards' Timer tiles with the kitchen's (panels/timers.py)."""
    owner = _owner(ctx, user, panel)
    return timers.listed(ctx, owner.user, _asker(owner, panel))


@router.post("/api/app/timers/{timer_id}/{action}")
async def press_timer(
    timer_id: str,
    action: str,
    ctx: AppContext = Depends(get_context),
    _viewer: Any = Depends(require_viewer),
    user: User | None = Depends(current_user),
    panel: Any = Depends(current_panel),
) -> dict[str, Any]:
    owner = _owner(ctx, user, panel)
    return await timers.pressed(ctx, owner.user, _asker(owner, panel), timer_id, action)


def _asker(owner: Owner, panel: Any) -> str:
    return f"panel:{panel.id}" if panel is not None else f"user:{owner.user.id}"


@router.get("/api/app/templates/{template_id}")
def get_template(
    template_id: str,
    ctx: AppContext = Depends(get_context),
    _viewer: Any = Depends(require_viewer),
) -> dict[str, Any]:
    """A starting layout, drawn by a preview (the admin's Templates, the board
    editor's phone): nobody's, so nothing of anybody's is in it."""
    kid = template_id == "kid"
    try:
        layout = app_layout.template(template_id, kid=kid)
    except app_layout.LayoutError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from error
    return {
        "layout": layout,
        "stored": False,
        "person": {"key": "", "name": "", "kid": kid},
        "templates": app_layout.templates_out(),
        "sections": [s for s in app_layout.SECTIONS if not (kid and s in app_layout.KID_REFUSED)],
        "tab_kinds": list(app_layout.TAB_KINDS),
        "max_tabs": app_layout.MAX_TABS,
    }


class LayoutBody(BaseModel):
    model_config = {"extra": "forbid"}
    layout: dict[str, Any]


@router.put("/api/app/layout")
def put_layout(
    body: LayoutBody,
    request: Request,
    later: BackgroundTasks,
    ctx: AppContext = Depends(get_context),
    _viewer: Any = Depends(require_viewer),
    user: User | None = Depends(current_user),
    panel: Any = Depends(current_panel),
) -> dict[str, Any]:
    owner = _owner(ctx, user, panel)
    try:
        layout = _trim(owner, app_layout.validate(body.layout, kid=owner.kid))
    except app_layout.LayoutError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    _keep(ctx, owner, layout, owner.user.id)
    later.add_task(ctx.presence_switch.refresh)
    ctx.audit.record(actor=owner.user.id, action="app_layout.update", target=owner.key,
                     detail={"tabs": [t["kind"] for t in layout["tabs"]]}, request=request)
    return _out(ctx, owner, panel)


class ResetBody(BaseModel):
    model_config = {"extra": "forbid"}
    template: str = Field(max_length=24)


@router.post("/api/app/layout/reset")
def reset_layout(
    body: ResetBody,
    request: Request,
    later: BackgroundTasks,
    ctx: AppContext = Depends(get_context),
    _viewer: Any = Depends(require_viewer),
    user: User | None = Depends(current_user),
    panel: Any = Depends(current_panel),
) -> dict[str, Any]:
    owner = _owner(ctx, user, panel)
    try:
        layout = app_layout.template(body.template, kid=owner.kid)
    except app_layout.LayoutError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    _keep(ctx, owner, layout, owner.user.id)
    later.add_task(ctx.presence_switch.refresh)
    ctx.audit.record(actor=owner.user.id, action="app_layout.reset", target=owner.key,
                     detail={"template": body.template}, request=request)
    return _out(ctx, owner, panel)


@router.get("/api/app/layouts")
def list_layouts(
    ctx: AppContext = Depends(get_context), _admin: User = Depends(require_admin)
) -> dict[str, Any]:
    """Every account's app layout: kept, or the default they get."""
    out: list[dict[str, Any]] = []
    for user_id in ctx.users.list_ids():
        account = ctx.users.get(user_id)
        if account is None:
            continue
        owner = Owner(ctx, account)
        layout, stored = _layout_of(ctx, owner)
        out.append({
            "key": owner.key,
            "account": account.id,
            "name": owner.name,
            "kid": owner.kid,
            "stored": stored,
            "template": layout["template"],
            "tabs": [{"kind": t["kind"], "title": t["title"], "sections": t["sections"]}
                     for t in layout["tabs"]],
            "favorites": len(layout["favorites"]),
        })
    return {"layouts": out, "templates": app_layout.templates_out()}


@router.delete("/api/app/layouts/{key}")
def reset_someone(
    key: str,
    request: Request,
    ctx: AppContext = Depends(get_context),
    admin: User = Depends(require_admin),
) -> dict[str, Any]:
    """Their own layout forgotten: the app opens on their default again."""
    if not _KEY.match(key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such layout.")
    if _kept(ctx, key) is None:
        return {"ok": True, "reset": False}
    _store(ctx).delete(key)
    ctx.audit.record(actor=admin.id, action="app_layout.reset", target=key,
                     detail={"by_admin": True}, request=request)
    return {"ok": True, "reset": True}
