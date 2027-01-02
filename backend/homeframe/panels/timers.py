"""The house's timers for someone's own app (#400): on their phone's lock
screen, in its notifications and in the app's Timers.

Nothing is kept here. The house has two kinds of timers, and both stay where
they are:

- the kitchen's (cook/service.py): a recipe's, and any started under Timers on
  a screen, in the app or by an AI assistant;
- Home Assistant's `timer.*` that a board shows on a Timer tile
  (alerts/ha_timers.py). One that only drives an automation is nobody's pasta
  and is left out, as the walls leave it out.

A timer set by voice through Home Assistant's assistant lives on the speaker or
tablet that heard it. Home Assistant tells nobody else about it, so it is not here.

Who sees what is the walls' rule: any screen shows and stops the kitchen's
timers, a child's and a guest's too. Home Assistant's are for who may see the
board they are on, and pressing one goes through the service funnel as any tap
does (docs/PERMISSIONS.md). A guest whose stay is over gets none.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime
from typing import Any

from homeframe.core.logging import get_logger

log = get_logger(__name__)

ADD_SECONDS = 60
ACTIONS = ("add", "pause", "resume", "cancel")
#: How long a press waits for Home Assistant to say the timer changed.
SETTLE_S = 1.5
_HA = "timer."
#: The Home Assistant service behind each press. It has none that makes a timer
#: longer than it was set for (`timer.change`), so those offer no extra minute.
_SERVICES = {"pause": "pause", "resume": "start", "cancel": "cancel"}


class Refused(Exception):
    """Not this one, in words for the person, with the status for the API."""

    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.status = status


def _over(ctx: Any, caller: str) -> bool:
    """A guest's stay that has ended: nothing of the house is theirs to see."""
    permissions = getattr(ctx, "permissions", None)
    if permissions is None:
        return False
    try:
        return any(getattr(p, "ended", False) for p in permissions.policies_for(caller))
    except Exception:  # noqa: BLE001 - unreadable: held, never widened
        log.exception("personal_timers_policies_unread", caller=caller)
        return True


def _seconds(value: Any) -> int | None:
    """`0:10:00`, as Home Assistant writes a duration."""
    try:
        hours, minutes, seconds = str(value).split(":")
        return int(hours) * 3600 + int(minutes) * 60 + int(float(seconds))
    except ValueError:
        return None


def _may(ctx: Any, caller: str, entity_id: str, action: str) -> bool:
    from homeframe.ha.service import ServiceCallError

    try:
        ctx.services.check(caller, "timer", _SERVICES[action], {}, {"entity_id": entity_id})
    except ServiceCallError:
        return False
    return True


def _ha_timers(ctx: Any, account: Any) -> set[str]:
    """The Timer tiles' timers this person may see."""
    from homeframe.alerts.ha_timers import tile_timers
    from homeframe.permissions.boards import entity_scope_for_user

    try:
        found = tile_timers(ctx.dashboards.list_published())
        scope = entity_scope_for_user(ctx, account) if found else None
    except Exception:  # noqa: BLE001 - unreadable: the kitchen's own are still shown
        log.exception("personal_timers_boards_unreadable")
        return set()
    return found if scope is None else found & scope


def _ha_item(ctx: Any, caller: str, entity_id: str) -> dict[str, Any] | None:
    from homeframe.alerts.ha_timers import alert_key

    state = ctx.states.get(entity_id) or {}
    attributes = state.get("attributes") or {}
    now = time.time()
    item = {
        "id": entity_id,
        "label": str(attributes.get("friendly_name") or "")[:80],
        "recipe": "",
        "seconds": _seconds(attributes.get("duration")) or 0,
        "state": "",
        "ends_at": None,
        "remaining": 0,
        "mine": False,
        "add": False,
    }
    if state.get("state") == "active":
        try:
            ends_at = datetime.fromisoformat(str(attributes.get("finishes_at"))).timestamp()
        except ValueError:
            return None
        item |= {"state": "running", "ends_at": ends_at, "remaining": max(0, round(ends_at - now))}
    elif state.get("state") == "paused":
        item |= {"state": "paused", "remaining": _seconds(attributes.get("remaining")) or 0}
    elif alert_key(entity_id) in getattr(getattr(ctx, "house", None), "alerts", {}):
        item |= {"state": "done"}
    else:
        return None
    item["pause"] = item["state"] != "done" and _may(ctx, caller, entity_id, "pause")
    # One that went off is stopped by its alert, which any screen may do.
    item["stop"] = item["state"] == "done" or _may(ctx, caller, entity_id, "cancel")
    return item


def listed(ctx: Any, account: Any, caller: str) -> dict[str, Any]:
    """`{timers, now}`: what runs, is paused or has gone off, soonest first.

    `caller` is who asks (`panel:<id>` for the app, `user:<id>` for a phone's
    browser): `mine` says it was started there, which is what a phone that
    shows only its own timers goes by. `add`, `pause` and `stop` say what may
    be pressed."""
    from homeframe.cook.service import cook_of

    if _over(ctx, caller):
        return {"timers": [], "now": time.time()}
    cook = cook_of(ctx)
    state = cook.state()
    mine = {caller, f"user:{account.id}"}
    timers = [
        {
            **{k: t.get(k) for k in ("id", "label", "recipe", "seconds", "state", "ends_at",
                                     "remaining")},
            "mine": cook.started_by(t["id"]) in mine,
            "add": True, "pause": t["state"] != "done", "stop": True,
        }
        for t in state["timers"]
    ]
    for entity_id in sorted(_ha_timers(ctx, account)):
        item = _ha_item(ctx, caller, entity_id)
        if item is not None:
            timers.append(item)
    timers.sort(key=lambda t: (t["state"] == "done", t["remaining"]))
    return {"timers": timers, "now": state["now"]}


async def press(ctx: Any, account: Any, caller: str, timer_id: str, action: str) -> dict[str, Any]:
    """`add` a minute, `pause`, `resume` or `cancel` one; the list as it is after.
    Raises `Refused`, or `RuntimeError` when Home Assistant does not answer."""
    from homeframe.cook.service import CookError, cook_of

    if action not in ACTIONS:
        raise Refused("Not a timer action", 404)
    if _over(ctx, caller):
        raise Refused("Guest access has ended.", 403)
    if timer_id.startswith(_HA):
        await _press_ha(ctx, account, caller, timer_id, action)
        return listed(ctx, account, caller)
    cook = cook_of(ctx)
    try:
        if action == "add":
            await cook.add(timer_id, ADD_SECONDS, caller=caller)
        elif action == "cancel":
            await cook.cancel(timer_id, caller=caller)
        else:
            (cook.pause if action == "pause" else cook.resume)(timer_id)
    except CookError as exc:
        raise Refused(str(exc), exc.status) from exc
    return listed(ctx, account, caller)


async def pressed(
    ctx: Any, account: Any, caller: str, timer_id: str, action: str
) -> dict[str, Any]:
    """`press`, with its refusals as the API answers them."""
    from fastapi import HTTPException

    try:
        return await press(ctx, account, caller, timer_id, action)
    except Refused as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    except RuntimeError as exc:
        log.info("personal_timer_failed", caller=caller, error=str(exc))
        raise HTTPException(503, "Home Assistant did not answer.") from exc


async def _press_ha(ctx: Any, account: Any, caller: str, entity_id: str, action: str) -> None:
    from homeframe.alerts.ha_timers import alert_key
    from homeframe.ha.service import ServiceCallError

    item = _ha_item(ctx, caller, entity_id) if entity_id in _ha_timers(ctx, account) else None
    if item is None:
        raise Refused("No such timer", 404)
    if item["state"] == "done" and action == "cancel":
        await ctx.house.dismiss(alert_key(entity_id), caller=caller)
        return
    if action not in _SERVICES or item["state"] == "done":
        raise Refused("That timer can't do that.")
    try:
        result = await ctx.services.call(
            "timer", _SERVICES[action], target={"entity_id": entity_id}, caller=caller)
    except ServiceCallError as exc:
        raise Refused(exc.message, 403) from exc
    if not result.ok:
        raise RuntimeError(result.error or "Home Assistant did not answer.")
    # Its new state arrives by itself; the answer waits a moment for it.
    until = time.monotonic() + SETTLE_S
    while time.monotonic() < until:
        now = _ha_item(ctx, caller, entity_id)
        if now is None or now["state"] != item["state"]:
            return
        await asyncio.sleep(0.05)
