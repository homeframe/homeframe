"""A TV among photo screens side by side (#412): what the walls and Frames do
(core/frames.py, core/photo-pace.js), for the photo screensaver of an Android TV.

- **Change its photos later by** is the TV's own `photo_offset_seconds`.
- **Spread pictures across the room's Frames** counts in the room's TVs that
  rest on photos: each has its place in the turn and its share of the photos.

Both ride in the config a TV is sent anyway (tv/tv_api.py `bundle_for`); the
TV asks for nothing. A share is dealt by the day and among the screens there
are, so at every look of the standalone refresh loop (`PhotoTurns.tick`) a TV
whose turn is not the one it was last sent gets its config again.

An Apple TV has no photo screensaver, and takes no turn.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from homeframe.core import frames
from homeframe.core.logging import get_logger
from homeframe.tv import config, platform

log = get_logger(__name__)

#: The turn each TV was last sent: (day, its place, everyone in it), or None for no turn.
_sent: dict[str, tuple | None] = {}


def taker_id(tv_id: str) -> str:
    return f"tv:{tv_id}"


def rests_on_photos(tv: dict[str, Any], cfg: dict[str, Any], profile: Any) -> bool:
    """Whether this TV's screensaver is photos: not a clock (its own pick, else
    its screensaver's), not turned off, and not an Apple TV."""
    face = config.clock_face_of(cfg.get("clock_face"))
    on_clock = face != "photos" if face else getattr(profile, "style", "") == "clock"
    return bool(getattr(profile, "enabled", True)) and not on_clock and not platform.is_apple(tv)


def takers(room_id: str) -> list[frames.Taker]:
    """The room's TVs that take a turn with its Frames."""
    from homeframe.automation.targets import tv_rows
    from homeframe.tv import tv_api

    out = []
    for tv in tv_rows():
        if tv.get("room") != room_id:
            continue
        cfg = json.loads(tv["config"])
        profile = tv_api._screensavers().resolve(cfg.get("screensaver_id"))  # noqa: SLF001
        if rests_on_photos(tv, cfg, profile):
            albums, _leave_out, _rules = tv_api.photo_plan_for(tv)
            out.append(frames.Taker(
                taker_id(tv["id"]), str(tv.get("name") or tv["id"]), tuple(albums),
                memories=bool(getattr(profile, "memories", False))))
    return out


def turn_of(ctx: Any, tv: dict[str, Any]) -> tuple[int, list[frames.Taker]] | None:
    """This TV's place and the screens it takes turns with, or None."""
    if ctx is None:
        return None
    try:
        return frames.turn_in(ctx, tv["room"], taker_id(tv["id"]))
    except Exception:  # noqa: BLE001 - a TV that cannot be given a turn shows all its photos
        log.exception("tv_photo_turn_failed", tv=tv["id"])
        return None


def _key(turn: tuple[int, list[frames.Taker]] | None, day: date) -> tuple | None:
    return (day, turn[0], tuple(t.id for t in turn[1])) if turn else None


def note_sent(tv_id: str, turn: tuple[int, list[frames.Taker]] | None, day: date) -> None:
    _sent[tv_id] = _key(turn, day)


class PhotoTurns:
    def __init__(self, ctx: Any) -> None:
        self._ctx = ctx

    async def tick(self) -> None:
        """Tell the connected TVs whose turn changed: a new day, a screen added,
        renamed or gone, the room's setting."""
        from homeframe.automation.targets import tv_rows
        from homeframe.tv import tvs
        from homeframe.tv.pubsub import hub

        today = date.today()
        for tv in tv_rows():
            # A TV not sent a config yet is sent its turn when it connects.
            if tv["id"] not in _sent or not hub.online(tv["id"]):
                continue
            if _key(turn_of(self._ctx, tv), today) == _sent[tv["id"]]:
                continue
            try:
                await tvs.push_config(tv["id"])
            except Exception:  # noqa: BLE001 - told at the next look, or when it connects
                log.exception("tv_photo_turn_push_failed", tv=tv["id"])
