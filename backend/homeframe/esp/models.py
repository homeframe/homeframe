"""A room screen's record: which board it is, which room it is in, and what it
last said about itself.

Like the e-ink displays (eink/models.py) these keep their own records (the
`esp_screens` collection, `kind: "esp"`) rather than joining the panels: a
panel loads a board in a browser, and this is a microcontroller with one page
that ESPHome compiled. Only its key's hash is stored; the key is said once.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from homeframe.core.languages import validate_screen_locale
from homeframe.esp.boards import BOARDS
from homeframe.esp.slots import cjk_mark, read_tag

ESP_COLLECTION = "esp_screens"
ESP_SCHEMA_VERSION = 1
ID_PATTERN = r"^[a-z0-9][a-z0-9_-]{0,63}$"
KEY_BYTES = 32
KEPT_BUILDS = 4


class EspScreen(BaseModel):
    id: str = Field(pattern=ID_PATTERN)
    name: str = Field(min_length=1, max_length=128)
    kind: Literal["esp"] = "esp"
    model: str = Field(max_length=64)
    room_id: str | None = Field(default=None, max_length=64)
    # The window board whose weather it reads. None: the room's.
    board_id: str | None = Field(default=None, max_length=64)
    # The language of its date and weather line; None uses the house's.
    locale: str | None = Field(default=None, max_length=35)

    # How it is mounted: 0 as it comes, 180 upside down.
    rotation: int = 0

    # The backlight in percent: in use, left alone by day, in use at night; and
    # how many seconds without a touch before it rests (dim by day, dark at night).
    light_day: int = Field(default=85, ge=5, le=100)
    light_idle: int = Field(default=35, ge=0, le=100)
    light_night: int = Field(default=15, ge=1, le=100)
    idle_seconds: int = Field(default=30, ge=10, le=3600)

    token_hash: str | None = None
    token_created_at: str | None = None
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())

    # What the screen last said about itself.
    last_seen: str | None = None
    firmware: str | None = Field(default=None, max_length=64)
    rssi: int | None = None
    # What its firmware was built with, in its own words (esp/slots.py
    # `config_tag`); None for a config from before #398, which says nothing and
    # takes a change only when it is installed again.
    installed: str | None = Field(default=None, max_length=160)
    # The Chinese, Japanese and Korean characters of the configs written for it
    # last, by the mark the firmware says they go under (`cjk_mark`).
    builds: dict[str, str] = Field(default_factory=dict)
    # A name or its language needs characters its firmware does not have.
    needs_letters: bool = False
    schema_version: int = ESP_SCHEMA_VERSION

    @field_validator("model")
    @classmethod
    def _model(cls, value: str) -> str:
        if value not in BOARDS:
            raise ValueError("unknown board")
        return value

    @model_validator(mode="after")
    def _rotation(self) -> EspScreen:
        if self.rotation not in BOARDS[self.model].rotations:
            raise ValueError("that board cannot be mounted that way")
        return self

    @field_validator("locale", mode="before")
    @classmethod
    def _language(cls, value: object) -> str | None:
        return validate_screen_locale(value)  # type: ignore[arg-type]

    @property
    def live(self) -> bool:
        """Its config takes changes while it runs (#398)."""
        return self.installed is not None

    @property
    def held(self) -> str:
        """The Chinese, Japanese and Korean characters its firmware has."""
        return self.builds.get((read_tag(self.installed) or {}).get("cjk", ""), "")

    def with_build(self, cjk: str) -> EspScreen:
        """A config was written for it, with these characters."""
        mark = cjk_mark(cjk)
        builds = {k: v for k, v in self.builds.items() if k != mark}
        running = (read_tag(self.installed) or {}).get("cjk")
        if cjk:
            builds[mark] = cjk
        # The last few it may be running or about to, never the one it runs.
        while len(builds) > KEPT_BUILDS:
            del builds[next(k for k in builds if k != running)]
        return self.model_copy(update={"builds": builds})

    def to_record(self) -> dict[str, Any]:
        return self.model_dump(mode="json")

    def public(self) -> dict[str, Any]:
        """What the admin sees: never the key's hash."""
        data = self.model_dump(mode="json", exclude={"token_hash", "builds", "installed"})
        board = BOARDS[self.model]
        data["has_key"] = self.token_hash is not None
        data["model_name"] = board.name
        data["width"], data["height"] = board.width, board.height
        return data


def new_key() -> str:
    return "hfs_" + secrets.token_urlsafe(KEY_BYTES)
