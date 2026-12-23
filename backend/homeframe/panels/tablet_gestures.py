"""Hand gestures in front of a screen (#241; models/panel.py `TabletGestures`).

A tablet's app looks for a hand on its front camera, on the tablet only, and
says which gesture it saw (`POST /api/agent/gesture`). A wall screen (a Pi or
a PC with a camera) does the same in its page's browser while its agent gives
the page the camera (agent camera.py `GestureCamera`, frontend
runtime/gestures.js), and says it with the page's token
(`POST /api/screen/gestures/heard`, api/screen_gestures.py). Here that becomes
what the admin mapped it to on the picked media player, and always a
`homeframe_gesture` event in Home Assistant, so people can automate on it:

    event_type: homeframe_gesture
    event_data: {panel, panel_name, gesture, action, media_player, server}

The screen already holds a gesture back until it counts and cools down
(Gestures.kt `GestureTracker`, runtime/gesture-tracker.js); this side drops one that comes again too
soon after the last ([REPEAT_SECONDS]), and any from a screen with gestures
off. The last one heard is kept in memory for the admin (`gesture_status`).

A wall's page measures what each look costs its processor and, when that is
too much for the screen, stops and says so (`too_slow`): gestures are turned
off for that screen, with the reason kept for the admin (`stopped`).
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


def can_see(panel: Panel) -> bool:
    """A tablet running the app, or a wall screen (a Pi or a PC) whose page
    can open its camera."""
    from homeframe.panels.av import is_wall

    return panel.platform == "android" or is_wall(panel)


def settings(panel: Panel) -> TabletGestures:
    current = getattr(panel, "tablet_gestures", None) or {}
    if isinstance(current, TabletGestures):
        return current
    return TabletGestures.model_validate(current)


def agent_settings(panel: Panel) -> dict[str, Any]:
    """`gestures` in the screen's agent config: on or off. What each one does
    stays here; the screen only tells."""
    return {"enabled": settings(panel).enabled}


def status(ctx: Any, panel: Panel) -> dict[str, Any] | None:
    """The last gesture heard, for the admin: `{gesture, action, at}`, or
    `None` while off or before the first."""
    if not can_see(panel) or not settings(panel).enabled:
        return None
    return (getattr(ctx, "av", None) or {}).get(panel.id, {}).get("tablet_gesture")


def set_gestures(
    ctx: AppContext, panel_id: str, sent: dict[str, Any], *, actor: str = "admin",
    request: Any = None,
) -> dict[str, Any]:
    """Change a screen's gestures: on or off, the media player, the actions
    (whole: a gesture left out does nothing but the event). Turned on, a
    stop the screen made by itself (`stopped`) is forgotten."""
    panel = ctx.panels.get(panel_id)
    if panel is None:
        raise NotFound("Panel not found")
    if not can_see(panel):
        raise Invalid("Only a tablet running the Homeframe app or a wall screen with a camera"
                      " can see hand gestures")
    merged = settings(panel).model_dump(mode="json")
    for key in ("enabled", "media_player", "actions"):
        if key in sent:
            merged[key] = sent[key]
    if merged.get("enabled") is None:
        merged["enabled"] = False
    if sent.get("enabled") is True:
        merged["stopped"] = None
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
    if not can_see(panel) or not cfg.enabled:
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


def too_slow(ctx: AppContext, panel: Panel, ms: int) -> dict[str, Any]:
    """A wall's page found one look takes too much of its processor (#241,
    runtime/gestures.js): gestures go off for that screen, and the admin
    says why. Already off: nothing changes."""
    cfg = settings(panel)
    if not can_see(panel) or not cfg.enabled:
        return {"ignored": "off"}
    stop = {"why": "too_slow", "ms": max(0, min(int(ms), 60_000)), "at": utcnow_iso()}
    updated = cfg.model_copy(update={"enabled": False}).model_dump(mode="json")
    updated["stopped"] = stop
    try:
        ctx.panels.update(panel.id, {"tablet_gestures": updated})
    except RecordNotFound as exc:
        raise NotFound("Panel not found") from exc
    ctx.audit.record(actor=f"panel:{panel.id}", action="panel.gestures.too_slow",
                     target=panel.id, detail=stop, request=None)
    log.info("gestures_too_slow", panel=panel.id, ms=stop["ms"])
    ctx.directives.send(panel.id, {"type": "agent_config"})
    return {"stopped": stop}
