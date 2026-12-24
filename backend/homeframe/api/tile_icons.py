"""A tile's icon, changed on the screen itself (#307, models/tile_icons.py).

  PUT /api/panels/{id}/tile-icon   {board, key, icon, everywhere}: this screen's
                                   icon for one tile (null: the usual one); with
                                   `everywhere`, the board's for all its screens

A screen sets only its own (its token, never another screen's), as it does its
volume (api/screen_av.py); a signed-in admin may set any screen's. A screen
whose profile may not change its settings (a kid's, a guest's) is refused, and
is never offered the menu (hello's `access.settings`). The screens showing the
board are told to reload when the board's icon changes; this one has drawn it.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from homeframe.auth.deps import get_context, require_viewer
from homeframe.auth.users import User
from homeframe.core.context import AppContext
from homeframe.core.logging import get_logger
from homeframe.ha.config import CONFIG_COLLECTION, HA_SCHEMA_VERSION
from homeframe.models.dashboard import ID_PATTERN, TILE_KEY_PATTERN
from homeframe.models.tile_icons import (
    MAX_BOARDS,
    MAX_ICONS,
    TILE_ICONS_RECORD,
    BoardIcons,
    BoardTileIcons,
    TileIcon,
)
from homeframe.storage.json_store import RecordNotFound, StorageError

log = get_logger(__name__)

router = APIRouter(prefix="/api/panels", tags=["tile-icons"])

class TileIconBody(BaseModel):
    board: str = Field(pattern=ID_PATTERN)
    key: str = Field(pattern=TILE_KEY_PATTERN)
    # None: the tile's usual icon again.
    icon: TileIcon | None = None
    everywhere: bool = False


def _collection(ctx: AppContext):
    return ctx.store.collection(CONFIG_COLLECTION, current_version=HA_SCHEMA_VERSION)


def board_icons(ctx: AppContext) -> BoardTileIcons:
    """Every board's icons for all its screens; empty before any was changed."""
    try:
        return BoardTileIcons.model_validate(_collection(ctx).get(TILE_ICONS_RECORD))
    except (RecordNotFound, StorageError, ValueError):
        return BoardTileIcons()


def icons_for(ctx: AppContext, panel: Any, board_id: str) -> dict[str, str]:
    """The icons a screen draws on this board: the board's, then its own over them."""
    shared = board_icons(ctx).boards.get(board_id)
    own = (getattr(panel, "tile_icons", None) or {}).get(board_id) or {}
    return {**(shared.icons if shared else {}), **own}


def _may(ctx: AppContext, who: Any, panel_id: str) -> None:
    if isinstance(who, User):
        if who.role != "admin":
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "Only an admin sets another screen's tiles"
            )
        return
    if getattr(who, "id", None) != panel_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "A screen sets only its own tiles")
    permissions = getattr(ctx, "permissions", None)
    policies = permissions.policies_for(f"panel:{panel_id}") if permissions is not None else []
    if any(not policy.settings for policy in policies):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Ask an adult")


def _tell_the_others(ctx: AppContext, board_id: str, panel_id: str) -> int:
    """The other screens showing this board reload, and draw the new icon."""
    told = 0
    for other in ctx.panels.list():
        if other.id == panel_id:
            continue
        try:
            showing = ctx.presence.choose_for_panel(other).entry_id
        except Exception:  # noqa: BLE001 - a screen that cannot say is left as it is
            log.debug("tile_icon_screen_unknown", panel=other.id)
            continue
        if showing == board_id:
            told += ctx.directives.reload(other.id)
    return told


@router.put("/{panel_id}/tile-icon")
def put_tile_icon(
    panel_id: str,
    body: TileIconBody,
    ctx: AppContext = Depends(get_context),
    who: Any = Depends(require_viewer),
) -> dict[str, Any]:
    _may(ctx, who, panel_id)
    panel = ctx.panels.get(panel_id)
    if panel is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such screen")
    if ctx.dashboards.get_published(body.board) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such board")
    own = {board: dict(icons) for board, icons in (panel.tile_icons or {}).items()}
    mine = own.get(body.board, {})
    if body.everywhere:
        record = board_icons(ctx)
        shared = dict(record.boards.get(body.board, BoardIcons()).icons)
        if body.icon is None:
            shared.pop(body.key, None)
        else:
            if body.key not in shared and len(shared) >= MAX_ICONS:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Too many changed icons")
            shared[body.key] = body.icon
        boards = dict(record.boards)
        if shared:
            boards[body.board] = BoardIcons(icons=shared)
        else:
            boards.pop(body.board, None)
        saved = BoardTileIcons(boards=boards)
        _collection(ctx).put(TILE_ICONS_RECORD, saved.model_dump(mode="json"))
        # Everywhere means this screen too: its own choice for the tile gives way.
        mine.pop(body.key, None)
    elif body.icon is None:
        mine.pop(body.key, None)
    else:
        if body.key not in mine and len(mine) >= MAX_ICONS:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Too many changed icons")
        mine[body.key] = body.icon
    if mine:
        own[body.board] = mine
    else:
        own.pop(body.board, None)
    if len(own) > MAX_BOARDS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Too many boards")
    if own != (panel.tile_icons or {}):
        panel = ctx.panels.update(panel_id, {"tile_icons": own})
    told = _tell_the_others(ctx, body.board, panel_id) if body.everywhere else 0
    log.info("tile_icon_changed", panel=panel_id, board=body.board, everywhere=body.everywhere,
             cleared=body.icon is None, told=told)
    return {"icons": icons_for(ctx, panel, body.board)}
