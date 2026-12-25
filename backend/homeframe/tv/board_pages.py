"""The named pages of a TV's room board, for the TV's Pages row (#309).

A room's board can have named pages (#305): Home, Cameras, Kids. The TV in
that room shows them as a row of page names on its home screen; picking one
shows that page's tiles as buttons, as its quick controls are drawn.

A TV presses one entity at a time (HaClient.kt `press`), so a page here is the
board's tiles that name exactly one entity of a kind a TV can press or read.
A tile of several entities (a group of lights) is left out. A board with fewer
than two pages has no pages to switch between: none are sent, and the TV
draws its home screen as it always has.
"""

from __future__ import annotations

from typing import Any

from homeframe.core import arrange
from homeframe.core.logging import get_logger
from homeframe.panels.basic_face import keyed, named_pages_of, pages_of_keys, tile_entities

log = get_logger(__name__)

#: What a TV's button can press (HaClient.kt `press`) or show as a reading.
TV_DOMAINS = frozenset({
    "light", "switch", "fan", "input_boolean", "scene", "script", "cover", "lock",
    "media_player", "climate", "sensor", "binary_sensor",
})
#: As many tiles a page as two of the TV's control pages hold (TilePages.kt).
MAX_TILES = 12
MAX_LABEL = 40


def _window_tiles(board: Any) -> list[dict[str, Any]]:
    """The board's window tiles as a TV-shaped screen draws them (its `tv`
    layer where the board has one, else the board's own arrangement)."""
    record = board.to_record() if hasattr(board, "to_record") else dict(board)
    layer = arrange.resolve(record.get("arrange"), "tv") if record.get("arrange") else None
    for page in record.get("pages") or []:
        for widget in page.get("widgets") or []:
            if widget.get("type") != "window":
                continue
            config = widget.get("config") or {}
            tiles = [t for t in config.get("tiles") or [] if isinstance(t, dict)]
            return arrange.apply(tiles, layer) if layer else tiles
    return []


def pages_of(board: Any) -> list[dict[str, Any]]:
    """`[{name, tiles: [{entity, label}]}]`: the board's named pages with the
    tiles a TV can show on each, in the board's order; [] for a board of one page."""
    named = named_pages_of(board)
    if not named:
        return []
    all_keyed = keyed(_window_tiles(board))
    on_pages = pages_of_keys([key for key, _tile in all_keyed], named)
    out: list[dict[str, Any]] = [
        {"name": str(page["name"])[:MAX_LABEL], "tiles": []} for page in named
    ]
    for key, tile in all_keyed:
        entities = tile_entities(tile)
        if len(entities) != 1 or entities[0].partition(".")[0] not in TV_DOMAINS:
            continue
        label = str(tile.get("label") or "").strip()[:MAX_LABEL]
        for at in on_pages.get(key, []):
            if len(out[at]["tiles"]) < MAX_TILES:
                out[at]["tiles"].append({"entity": entities[0], "label": label})
    return out


def for_room(ctx: Any, room_id: str) -> list[dict[str, Any]]:
    """The named pages of the board the TV's room shows (Rooms → the room's board)."""
    if ctx is None or not room_id:
        return []
    try:
        room = ctx.panels.get_room(room_id)
        board_id = getattr(room, "board_id", None)
        if not board_id:
            return []
        board = ctx.dashboards.get_published(board_id)
        if board is None:
            return []
        return pages_of(ctx.groups.expand_dashboard(board))
    except Exception:  # noqa: BLE001 - a TV without its room's pages draws its home as before
        log.exception("tv_board_pages_failed")
        return []


def entities_of(pages: list[dict[str, Any]]) -> list[str]:
    """Every entity the pages name, once each."""
    return list(dict.fromkeys(
        str(tile.get("entity")) for page in pages for tile in page.get("tiles") or []
        if isinstance(tile, dict) and tile.get("entity")
    ))
