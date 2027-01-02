"""A game package's manifest (docs/GAME-PACKAGES.md): what the game is called,
who made it and how many play. There is nothing to ask for: no entity, no
permission, no payout. A field this file does not know is refused, so a
manifest that says "pays" or "entities" is not a manifest."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from homeframe.games.contract import MAX_PLAYERS
from homeframe.tiles.manifest import (
    ID_PATTERN,
    LOCALE_PATTERN,
    MAX_MANIFEST_BYTES,
    MAX_TRANSLATIONS,
    VERSION_PATTERN,
    ManifestError,
    plain_text,
    read_object,
    sentence,
)

SCHEMA = "homeframe-game/v1"
#: The game API this server's screens speak (assets/api.js).
API_VERSIONS = (1,)

__all__ = ["API_VERSIONS", "MAX_MANIFEST_BYTES", "SCHEMA", "Manifest", "ManifestError", "parse"]


class Words(BaseModel):
    """The game's name, description and what is new, in one more language."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=40)
    description: str | None = Field(default=None, max_length=280)
    changes: str | None = Field(default=None, max_length=280)

    @field_validator("name", "description", "changes")
    @classmethod
    def _text(cls, value: str | None) -> str | None:
        return None if value is None else plain_text(value)


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_: Literal["homeframe-game/v1"] = Field(alias="schema")
    id: str = Field(pattern=ID_PATTERN, min_length=3, max_length=40)
    name: str = Field(min_length=1, max_length=40)
    version: str = Field(pattern=VERSION_PATTERN)
    api: int = Field(ge=1, strict=True)
    description: str = Field(default="", max_length=280)
    author: str = Field(default="", max_length=80)
    license: str = Field(default="", max_length=40)
    min_players: int = Field(default=1, ge=1, le=MAX_PLAYERS, strict=True)
    max_players: int = Field(default=MAX_PLAYERS, ge=1, le=MAX_PLAYERS, strict=True)
    #: The languages the game's own words are in, on the screen and the phones
    #: (`translations` is only what the admin and the game list say of it).
    languages: list[str] = Field(default_factory=list, max_length=MAX_TRANSLATIONS)
    #: What is new in this version, shown before it takes an older one's place.
    changes: str = Field(default="", max_length=280)
    translations: dict[str, Words] = Field(default_factory=dict, max_length=MAX_TRANSLATIONS)

    @field_validator("name", "description", "author", "license", "changes")
    @classmethod
    def _text(cls, value: str) -> str:
        return plain_text(value)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A game needs a name")
        return value

    @field_validator("api")
    @classmethod
    def _api(cls, value: int) -> int:
        if value not in API_VERSIONS:
            raise ValueError(
                f"This game was written for game API {value}; this Homeframe speaks "
                f"{', '.join(str(v) for v in API_VERSIONS)}. Update Homeframe to use it."
            )
        return value

    @field_validator("languages")
    @classmethod
    def _languages(cls, value: list[str]) -> list[str]:
        for tag in value:
            if not LOCALE_PATTERN.fullmatch(tag):
                raise ValueError(f"Not a language tag: {tag!r} (say it as `ar` or `pt-BR`)")
        if len(set(value)) != len(value):
            raise ValueError("languages names one twice")
        return value

    @field_validator("translations")
    @classmethod
    def _translations(cls, value: dict[str, Words]) -> dict[str, Words]:
        for tag in value:
            if not LOCALE_PATTERN.fullmatch(tag):
                raise ValueError(f"Not a language tag: {tag!r} (say it as `ar` or `pt-BR`)")
        return value

    @model_validator(mode="after")
    def _table(self) -> Manifest:
        if self.max_players < self.min_players:
            raise ValueError("max_players is below min_players")
        return self

    def to_json(self) -> dict[str, Any]:
        out = self.model_dump(mode="json", by_alias=True, exclude={"translations"})
        out["translations"] = {
            tag: words.model_dump(mode="json", exclude_none=True)
            for tag, words in self.translations.items()
        }
        return out


def parse(raw: bytes) -> Manifest:
    """The manifest, checked; ManifestError says what is wrong in one sentence."""
    found = read_object(raw, SCHEMA)
    try:
        return Manifest.model_validate(found)
    except ValidationError as exc:
        raise ManifestError(f"manifest.json: {sentence(exc)}") from exc
