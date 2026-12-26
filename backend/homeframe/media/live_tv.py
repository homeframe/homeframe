"""Live TV's two sources side by side (#314): the antenna (an HDHomeRun,
hdhomerun/) first, then the house's own channels (Tunarr, tunarr/).

Either works on its own; a source that is not connected is left out. Each
channel carries its `source` ("antenna" or "tunarr") and an id unique across
both (an antenna channel's is "antenna:<number>"), so one tap names one
channel. What a group says is its reader's own view (`configured`, `channels`,
`read_at`, `error`, ...), so a screen draws both alike.
"""

from __future__ import annotations

import time
from typing import Any

#: The groups, in the order the screens show them.
SOURCES: tuple[str, ...] = ("antenna", "tunarr")


def readers(ctx: Any) -> list[tuple[str, Any]]:
    from homeframe.hdhomerun.service import hdhomerun_of
    from homeframe.tunarr.service import tunarr_of

    return [("antenna", hdhomerun_of(ctx)), ("tunarr", tunarr_of(ctx))]


def _group(source: str, reader: Any, *, streams: bool) -> dict[str, Any]:
    view = reader.view(streams=streams)
    view["channels"] = [{**c, "source": source} for c in view["channels"]]
    return {"id": source, **view}


def groups_of(pairs: list[tuple[str, Any]], *, streams: bool = False) -> list[dict[str, Any]]:
    """Each connected source's group, antenna first."""
    return [_group(s, r, streams=streams) for s, r in pairs if r.config.is_configured]


def view(ctx: Any, *, streams: bool = False) -> dict[str, Any]:
    groups = groups_of(readers(ctx), streams=streams)
    return {"configured": bool(groups), "groups": groups, "now": int(time.time() * 1000)}


def find(ctx: Any, channel_id: str) -> dict[str, Any] | None:
    """One channel, from whichever source has it, with its stream address."""
    for source, reader in readers(ctx):
        if not reader.config.is_configured:
            continue
        for channel in reader.channels(streams=True):
            if channel["id"] == channel_id:
                return {**channel, "source": source}
    return None


def any_configured(ctx: Any) -> bool:
    return any(r.config.is_configured for _, r in readers(ctx))
