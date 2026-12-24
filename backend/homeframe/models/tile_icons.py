"""A tile's own icon, changed on a screen (#307): press and hold a tile, then
Change icon (frontend/src/pages/window-tile-icon.js).

Two places keep it. A screen's own (`Panel.tile_icons`, the default): this
screen only, by board and tile key, like the screen's other settings. And the
board's, for every screen that shows it (`BoardTileIcons`, one record in the
config collection): kept apart from the board itself, so a change made on a
wall never touches the board's draft, its versions or what an editor has open.
A screen's own wins over the board's; neither changes what a tile does.

Tiles are named by key (core/arrange.py `tile_keys`), so a regenerated board
keeps its icons. The icons are picked from a list on the screen, never typed.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from homeframe.models.dashboard import ID_PATTERN, TILE_KEY_PATTERN

#: The icons a tile can wear (frontend/src/core/icons.js names them; the
#: screen's picker offers exactly these, pages/window-tile-icon.js `TILE_ICONS`).
TileIcon = Literal[
    "home", "light", "switch", "power", "flash", "fan", "climate", "temperature", "fire",
    "snowflake", "humidity", "humidifier", "waterPercent", "cover", "window", "door", "garage",
    "lock", "shieldHome", "camera", "mediaPlayer", "speaker", "music", "timer", "food",
    "autorenew", "vacuum", "car", "battery", "sleep", "person", "calendar", "weather", "motion",
    "wifi", "phone", "airplane", "sensor",
]

#: A board's id, as models/dashboard.py names them.
BOARD_ID = ID_PATTERN
#: Icons one screen or one board keeps; a board holds 24 tiles.
MAX_ICONS = 32
#: Boards one screen keeps icons for (its own, a presence rule's, an away board).
MAX_BOARDS = 8

TILE_ICONS_RECORD = "tile_icons"


def _icons(value: dict[str, str]) -> dict[str, str]:
    for key in value:
        if not re.fullmatch(TILE_KEY_PATTERN, key):
            raise ValueError(f"Not a tile key: {key!r}")
    return value


class BoardIcons(BaseModel):
    """One board's icons by tile key."""

    icons: dict[str, TileIcon] = Field(default_factory=dict, max_length=MAX_ICONS)

    @field_validator("icons")
    @classmethod
    def _keys(cls, value: dict[str, str]) -> dict[str, str]:
        return _icons(value)


class BoardTileIcons(BaseModel):
    """Every board's icons for all its screens, by board id."""

    id: str = TILE_ICONS_RECORD
    boards: dict[str, BoardIcons] = Field(default_factory=dict, max_length=256)

    @field_validator("boards")
    @classmethod
    def _boards(cls, value: dict[str, BoardIcons]) -> dict[str, BoardIcons]:
        for board in value:
            if not re.fullmatch(BOARD_ID, board):
                raise ValueError(f"Not a board: {board!r}")
        return value


def screen_icons_valid(value: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    """A screen's own icons (`Panel.tile_icons`): board id -> tile key -> icon."""
    if len(value) > MAX_BOARDS:
        raise ValueError("Too many boards")
    for board, icons in value.items():
        if not re.fullmatch(BOARD_ID, board):
            raise ValueError(f"Not a board: {board!r}")
        BoardIcons(icons=icons)  # the keys and the icons, as a board's
    return value
