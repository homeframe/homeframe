"""Hand gestures in front of a tablet (#241; models/panel.py `TabletGestures`).

The app looks for a hand on its front camera, on the tablet only, and says
which gesture it saw (`POST /api/agent/gesture`). Here that becomes what the
admin mapped it to on the picked media player, and always a
`homeframe_gesture` event in Home Assistant, so people can automate on it:

    event_type: homeframe_gesture
    event_data: {panel, panel_name, gesture, action, media_player, server}

The tablet already holds a gesture back until it counts and cools down
(its Gestures.kt `GestureTracker`); this side drops one that comes again too
soon after the last ([REPEAT_SECONDS]), and any from a tablet with gestures
off. The last one heard is kept in memory for the admin (`gesture_status`).
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from homeframe.core.errors import Invalid, NotFound
from homeframe.core.logging import get_logger
from homeframe.models.panel import GESTURES, Panel, TabletGestures, utcnow_iso
from homeframe.storage.json_store import RecordNotFound

if TYPE_CHECKING:  # pragma: no cover
    from homeframe.core.context import AppContext

log = get_logger(__name__)

EVENT = "homeframe_gesture"
#: The same gesture again within this long is the same one.
REPEAT_SECONDS = 1.0

#: Each action as Home Assistant's media_player service.
SERVICES = {
    "play_pause": "media_play_pause",
    "next": "media_next_track",
    "previous": "media_previous_track",
    "volume_up": "volume_up",
    "volume_down": "volume_down",
}

_last: dict[str, tuple[str, float]] = {}


def settings(panel: Panel) -> TabletGestures:
    current = getattr(panel, "tablet_gestures", None) or {}
    if isinstance(current, TabletGestures):
        return current
    return TabletGestures.model_validate(current)


def agent_settings(panel: Panel) -> dict[str, Any]:
    """`gestures` in the tablet's agent config: on or off. What each one does
    stays here; the tablet only tells."""
    return {"enabled": settings(panel).enabled}


def status(ctx: Any, panel: Panel) -> dict[str, Any] | None:
    """The last gesture heard, for the admin: `{gesture, action, at}`, or
    `None` while off or before the first."""
    if panel.platform != "android" or not settings(panel).enabled:
        return None
    return (getattr(ctx, "av", None) or {}).get(panel.id, {}).get("tablet_gesture")


def set_gestures(
    ctx: AppContext, panel_id: str, sent: dict[str, Any], *, actor: str = "admin",
    request: Any = None,
) -> dict[str, Any]:
    """Change a tablet's gestures: on or off, the media player, the actions
    (whole: a gesture left out does nothing but the event)."""
    panel = ctx.panels.get(panel_id)
    if panel is None:
        raise NotFound("Panel not found")
    if panel.platform != "android":
        raise Invalid("Only a tablet running the Homeframe app can see hand gestures")
    merged = settings(panel).model_dump(mode="json")
    for key in ("enabled", "media_player", "actions"):
        if key in sent:
            merged[key] = sent[key]
    if merged.get("enabled") is None:
        merged["enabled"] = False
    try:
        updated = TabletGestures.model_validate(merged)
    except ValueError as exc:
        raise Invalid(_first_error(exc)) from exc
    try:
        ctx.panels.update(panel_id, {"tablet_gestures": updated.model_dump(mode="json")})
    except RecordNotFound as exc:
        raise NotFound("Panel not found") from exc
    ctx.audit.record(actor=actor, action="panel.android.gestures", target=panel_id,
                     detail=updated.model_dump(mode="json"), request=request)
    ctx.directives.send(panel_id, {"type": "agent_config"})
    return updated.model_dump(mode="json")


def _first_error(exc: ValueError) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        for error in errors():
            message = str(error.get("msg", ""))
            return message.removeprefix("Value error, ") or "Invalid gesture settings"
    return "Invalid gesture settings"


async def heard(
    ctx: Any, panel: Panel, gesture: str, *, now: float | None = None
) -> dict[str, Any]:
    """The tablet saw [gesture]: do its action (as the screen: its profile
    applies) and tell Home Assistant.
    Answers what was done (`action`), or why not (`ignored`)."""
    cfg = settings(panel)
    if panel.platform != "android" or not cfg.enabled:
        return {"ignored": "off"}
    if gesture not in GESTURES:
        return {"ignored": "unknown"}
    at = time.monotonic() if now is None else now
    before = _last.get(panel.id)
    if before is not None and before[0] == gesture and at - before[1] < REPEAT_SECONDS:
        return {"ignored": "repeat"}
    _last[panel.id] = (gesture, at)
    action = cfg.actions.get(gesture, "none")
    player = cfg.media_player
    if action != "none" and not player:
        action = "none"
    ctx.av.setdefault(panel.id, {})["tablet_gesture"] = {
        "gesture": gesture, "action": action, "at": utcnow_iso(),
    }
    log.info("tablet_gesture", panel=panel.id, gesture=gesture, action=action)
    ha = getattr(ctx, "ha", None)
    if ha is None or not getattr(ha, "is_connected", False):
        return {"action": action, "home_assistant": False}
    services = getattr(ctx, "services", None)
    if action != "none" and services is not None:
        try:
            result = await services.call(
                "media_player", SERVICES[action], service_data={},
                target={"entity_id": player}, caller=f"panel:{panel.id}",
            )
            if not getattr(result, "ok", True):
                log.info("tablet_gesture_action_failed", panel=panel.id, action=action,
                         error=getattr(result, "error", None))
        except Exception as exc:  # noqa: BLE001 - the event still goes; the log says why
            log.info("tablet_gesture_action_failed", panel=panel.id, action=action, error=str(exc))
    tokens = getattr(ctx, "api_tokens", None)
    try:
        await ha.send_command("fire_event", event_type=EVENT, event_data={
            "panel": panel.id, "panel_name": panel.name, "gesture": gesture,
            "action": action, "media_player": player,
            "server": tokens.server_id() if tokens is not None else "",
        })
    except Exception as exc:  # noqa: BLE001 - advisory
        log.info("tablet_gesture_event_not_sent", panel=panel.id, error=str(exc))
    return {"action": action, "home_assistant": True}
