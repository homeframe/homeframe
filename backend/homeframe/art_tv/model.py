"""The Frame TVs an admin added (#398), and what Homeframe put on each.

Two records in the config collection:

- **the TVs** (`RECORD_ID`): each one's address, as an admin typed it and the
  TV confirmed it; the id the TV gives itself, so a different TV that later
  gets the address is left alone; whose photos it shows, and how often they
  change.
- **what was done** (`STATE_ID`), per TV: the pictures Homeframe added (`ours`),
  when the last change was, and why it is waiting or has stopped.

A TV's token is neither: it is in the encrypted secret store, under
`token_key`, and no route returns it.

**Whose pictures are whose.** A picture on the TV is Homeframe's only when its
id is in `ours` *and* the TV lists it with the date Homeframe sent it with,
to the second. An id alone is not enough: a TV that was reset hands the same
ids out again, and the next "MY_F0001" can be one the household put there.
"""

from __future__ import annotations

import ipaddress
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from homeframe.ha.config import CONFIG_COLLECTION, HA_SCHEMA_VERSION
from homeframe.pictures.rotation import person_ids
from homeframe.pictures.rules import ALBUM_ID, PhotoRules
from homeframe.storage.json_store import RecordNotFound

FEATURE = "frame_tv_art"
RECORD_ID = "art_tvs"
STATE_ID = "art_tvs_state"
TVS_MAX = 8
TV_ID = r"^[a-z0-9]{8,32}$"
#: Hours a picture stays. 24 is "one a day", changed at the turn of the day.
Every = Literal[3, 6, 12, 24]


def home_address(raw: str) -> str:
    """The TV's own IPv4 address on the home network, or ValueError. Not a
    name, a URL or a port: an address is what the TV shows in its settings,
    and nothing else can be reached by typing here."""
    try:
        address = ipaddress.IPv4Address(raw.strip())
    except ValueError as exc:
        raise ValueError("Type the TV's IP address, as its network settings show it.") from exc
    if (not address.is_private or address.is_loopback or address.is_link_local
            or address.is_multicast or address.is_unspecified or address.is_reserved):
        raise ValueError("That is not an address on a home network.")
    return str(address)


class ArtTv(BaseModel):
    id: str = Field(pattern=TV_ID)
    name: str = Field(min_length=1, max_length=64)
    host: str
    #: What the TV said of itself when it was added.
    device_id: str = Field(default="", max_length=128)
    model: str = Field(default="", max_length=64)
    year: int = 0
    on: bool = True
    every: Every = 24
    #: The same photos as this room's (core/frames.py `room_plan`).
    room_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
    #: Its own albums. Neither these nor a room: the photos the house's
    #: screens rest on.
    albums: list[str] = Field(default_factory=list, max_length=32)
    leave_out: list[str] = Field(default_factory=list, max_length=32)
    rules: PhotoRules = Field(default_factory=PhotoRules)
    #: A 2025 or later Frame says "standby" both in Art Mode and when it is
    #: off. Off: it is left alone then. On: its art service is believed.
    trust_standby: bool = False

    @field_validator("host")
    @classmethod
    def _host(cls, value: str) -> str:
        return home_address(value)

    @field_validator("albums")
    @classmethod
    def _albums(cls, albums: list[str]) -> list[str]:
        for album in albums:
            if not ALBUM_ID.fullmatch(album):
                raise ValueError(f"{album!r} is not an album id")
        return list(dict.fromkeys(albums))

    @field_validator("leave_out")
    @classmethod
    def _people(cls, ids: list[str]) -> list[str]:
        return person_ids(ids)


class Ours(BaseModel):
    """One picture Homeframe put on a TV."""

    id: str
    #: The date it was sent with, "2027:01:02 08:00:13": unique per picture.
    date: str
    ref: str
    shown: bool = False


class ArtState(BaseModel):
    ours: list[Ours] = Field(default_factory=list)
    #: Pictures sent whose arrival the TV has not confirmed (`id` is ""): one
    #: that turns up later is known by its date.
    unconfirmed: list[Ours] = Field(default_factory=list)
    #: The Art Mode picture before Homeframe's first one, put back at the end.
    before: str = ""
    changed_at: float | None = None
    checked_at: float | None = None
    #: The last look's outcome (service.py `OUTCOMES`).
    outcome: str = ""
    #: Set when only a person can start it again: "not_paired", "left_art",
    #: "cannot_delete".
    stopped: str = ""

    def mine(self, listed: dict[str, str]) -> list[Ours]:
        """The pictures on the TV that are certainly Homeframe's."""
        return [one for one in self.ours if one.date and listed.get(one.id) == one.date]


#: The settings that say which photos a TV shows.
WHOSE = ("room_id", "albums", "leave_out", "rules")


def same_photos(one: ArtTv, other: ArtTv) -> bool:
    return all(getattr(one, field) == getattr(other, field) for field in WHOSE)


def token_key(tv_id: str) -> str:
    return f"art_tv.{tv_id}.token"


class ArtTvStore:
    def __init__(self, ctx: Any) -> None:
        self._secrets = ctx.secrets
        self._col = ctx.store.collection(CONFIG_COLLECTION, current_version=HA_SCHEMA_VERSION)

    def _read(self, record: str) -> dict[str, Any]:
        try:
            return dict(self._col.get(record))
        except RecordNotFound:
            return {}

    def tvs(self) -> list[ArtTv]:
        out = []
        for row in self._read(RECORD_ID).get("tvs") or []:
            try:
                out.append(ArtTv.model_validate(row))
            except ValueError:  # one unreadable TV does not take the others with it
                continue
        return out

    def get(self, tv_id: str) -> ArtTv | None:
        return next((tv for tv in self.tvs() if tv.id == tv_id), None)

    def put(self, tv: ArtTv) -> ArtTv:
        tvs = self.tvs()
        if any(one.id == tv.id for one in tvs):
            tvs = [tv if one.id == tv.id else one for one in tvs]
        else:
            tvs.append(tv)
        self._col.put(RECORD_ID, {"tvs": [one.model_dump(mode="json") for one in tvs]})
        return tv

    def remove(self, tv_id: str) -> None:
        tvs = [one.model_dump(mode="json") for one in self.tvs() if one.id != tv_id]
        self._col.put(RECORD_ID, {"tvs": tvs})
        states = self._states()
        if states.pop(tv_id, None) is not None:
            self._col.put(STATE_ID, {"states": states})
        if self._secrets.has(token_key(tv_id)):
            self._secrets.delete(token_key(tv_id))

    def _states(self) -> dict[str, Any]:
        held = self._read(STATE_ID).get("states")
        return dict(held) if isinstance(held, dict) else {}

    def state(self, tv_id: str) -> ArtState:
        try:
            return ArtState.model_validate(self._states().get(tv_id) or {})
        except ValueError:
            return ArtState()

    def save_state(self, tv_id: str, state: ArtState) -> None:
        if self.get(tv_id) is None:  # removed while it was being looked at
            return
        states = self._states()
        states[tv_id] = state.model_dump(mode="json")
        self._col.put(STATE_ID, {"states": states})

    def token(self, tv_id: str) -> str:
        return self._secrets.get(token_key(tv_id)) or ""

    def save_token(self, tv_id: str, token: str) -> None:
        if token and token != self.token(tv_id):
            self._secrets.set(token_key(tv_id), token)


def store_of(ctx: Any) -> ArtTvStore:
    held = getattr(ctx, "_art_tv_store", None)
    if held is None:
        held = ArtTvStore(ctx)
        ctx._art_tv_store = held  # noqa: SLF001
    return held
