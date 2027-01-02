"""A person's favorites outside the app (#400): the iPhone app's Favorites
widgets, its controls (Control Center, the Lock Screen, the Action button) and
Siri and Shortcuts.

The favorites are the ones pinned in the app (core/app_layout.py); nothing is
chosen a second time. Which of them leave the app is decided here, at every ask
and again at every press, never by the phone:

- only what the app's own board lets it command (`control_scope`, as its socket
  has it: api/panel_ws/services.py `_permits`), less what only a custom tile was
  given;
- never what that board guards with a PIN, and never a lock, a door, a gate, the
  garage, the alarm or a car's remote start (permissions/policy.py
  `is_sensitive`, and for scenes and scripts the tile's own rule,
  panels/personal.py `tile_refusal`): a button on a lock screen asks nobody
  anything, so these stay in the app, with its confirms;
- only what the person's profile allows (docs/PERMISSIONS.md), through the
  service funnel as any press of theirs.
"""

from __future__ import annotations

import time
from typing import Any

from homeframe.core.logging import get_logger

log = get_logger(__name__)

#: What pressing a favorite does, by its domain.
KINDS = {
    "light": "toggle", "switch": "toggle", "fan": "toggle", "input_boolean": "toggle",
    "cover": "toggle", "media_player": "toggle", "scene": "run", "script": "run",
}
#: The service for on and for off, where it is not turn_on and turn_off.
_SERVICES = {
    "cover": ("open_cover", "close_cover"),
    "media_player": ("media_play", "media_pause"),
}
_ON = frozenset({"on", "open", "opening", "playing"})
#: Refused now and not for good: still shown, and a press says why.
_PASSING = frozenset({"media_time"})

#: How long a scene or script stays known without reading the whole house again
#: (`listed`; an open app asks every minute). A press always reads.
RUNS_KNOWN_S = 600.0

GONE = "That is not one of your favorites anymore."
NOT_HERE = "Open Homeframe for that one."


class Refused(Exception):
    """Not this one, in words for the person."""


def _service(entity_id: str, on: bool) -> tuple[str, str]:
    domain = entity_id.partition(".")[0]
    if KINDS[domain] == "run":
        return domain, "turn_on"
    return domain, _SERVICES.get(domain, ("turn_on", "turn_off"))[0 if on else 1]


def _pinned(ctx: Any, panel: Any) -> list[str]:
    from homeframe.api.app_layout import Owner, _layout_of
    from homeframe.panels.personal import owner

    account = owner(ctx, panel)
    if account is None:
        return []
    layout, _stored = _layout_of(ctx, Owner(ctx, account))
    return list(layout.get("favorites") or [])


def _reach(ctx: Any, panel: Any) -> set[str]:
    """What this app's board lets it command with no PIN."""
    from homeframe.models.dashboard import control_scope, custom_tile_only

    board_id = ctx.presence.resolve_for_panel(panel)
    board = ctx.dashboards.get_published(board_id) if board_id else None
    board = ctx.groups.expand_dashboard(board) if board is not None else None
    if board is None:
        return set()
    allowed, guarded = control_scope(board)
    return allowed - custom_tile_only(board) - guarded


def _fact(ctx: Any, states: dict[str, dict[str, Any]], entity_id: str) -> Any:
    """What the house knows of it: the registry's, else this answer's own state."""
    from homeframe.permissions.policy import Fact

    permissions = getattr(ctx, "permissions", None)
    known = permissions.facts(entity_id) if permissions is not None else None
    attributes = (states.get(entity_id) or {}).get("attributes") or {}
    name = str(attributes.get("friendly_name") or "")
    if known is not None and (known.device_class or not attributes.get("device_class")):
        return known
    return Fact(domain=entity_id.partition(".")[0],
                area_id=known.area_id if known is not None else None,
                device_class=attributes.get("device_class"),
                name=(known.name if known is not None and known.name else name))


def _guarded(ctx: Any, states: dict[str, dict[str, Any]], entity_id: str) -> bool:
    from homeframe.panels.personal import tile_refusal
    from homeframe.permissions.policy import is_sensitive

    if is_sensitive(entity_id, _fact(ctx, states, entity_id)):
        return True
    return (KINDS[entity_id.partition(".")[0]] == "run"
            and tile_refusal(states, entity_id) is not None)


def _refusal(ctx: Any, panel: Any, entity_id: str) -> str | None:
    """Why this person's profile says no for good, or None."""
    from homeframe.ha.service import ServiceCallError

    domain, service = _service(entity_id, True)
    try:
        ctx.services.check(f"panel:{panel.id}", domain, service, {}, {"entity_id": entity_id})
    except ServiceCallError as exc:
        return None if getattr(exc, "reason", None) in _PASSING else exc.message
    return None


def _item(states: dict[str, dict[str, Any]], entity_id: str) -> dict[str, Any]:
    state = states[entity_id]
    domain = entity_id.partition(".")[0]
    value = str(state.get("state") or "")
    name = str((state.get("attributes") or {}).get("friendly_name") or "")
    return {
        "id": entity_id,
        "name": (name or entity_id.partition(".")[2].replace("_", " "))[:80],
        "domain": domain,
        "kind": KINDS[domain],
        "on": KINDS[domain] == "toggle" and value in _ON,
        # A scene's state is when it last ran, and "unknown" before the first.
        "available": value != "unavailable",
    }


async def _known(ctx: Any, entity_ids: list[str]) -> dict[str, dict[str, Any]]:
    """The states to list these from: the server's own while it holds them all
    (the app's board is open), else the whole house's. Scenes and scripts are
    judged by what they hold, so those come from a whole read, kept a while
    with the verdict already in it (a refused one is left out)."""
    from homeframe.panels.personal import _states

    kept: dict[str, tuple[float, dict[str, Any] | None]] = getattr(ctx, "_favorite_runs", {})
    now = time.monotonic()
    live = frozenset(ctx.states.subscribed_entities)
    out: dict[str, dict[str, Any]] = {}
    for entity_id in entity_ids:
        if KINDS[entity_id.partition(".")[0]] == "run":
            at, state = kept.get(entity_id, (float("-inf"), None))
            if now - at > RUNS_KNOWN_S:
                break
        else:
            state = ctx.states.get(entity_id) if entity_id in live else None
            if state is None:
                break
        if state is not None:
            out[entity_id] = state
    else:
        return out
    states = await _states(ctx)
    ctx._favorite_runs = {  # noqa: SLF001
        **{k: v for k, v in kept.items() if now - v[0] <= RUNS_KNOWN_S},
        **{e: (now, states[e] if e in states and not _guarded(ctx, states, e) else None)
           for e in entity_ids if KINDS[e.partition(".")[0]] == "run"},
    }
    return {e: states[e] for e in entity_ids
            if e in states and not _guarded(ctx, states, e)}


async def listed(ctx: Any, panel: Any) -> list[dict[str, Any]] | None:
    """Their favorites that can be used outside the app, in their order, as
    they are now: `{id, name, domain, kind: toggle|run, on, available}`. None
    when Home Assistant does not answer: what the phone last had still stands."""
    pinned = [e for e in _pinned(ctx, panel) if e.partition(".")[0] in KINDS]
    reach = _reach(ctx, panel) if pinned else set()
    pinned = [e for e in pinned if e in reach]
    if not pinned:
        return []
    try:
        states = await _known(ctx, pinned)
    except Exception as exc:  # noqa: BLE001 - away is not "no favorites"
        log.info("personal_favorites_unread", error=str(exc))
        return None
    return [
        _item(states, entity_id) for entity_id in pinned
        if entity_id in states
        and (KINDS[entity_id.partition(".")[0]] == "run" or not _guarded(ctx, states, entity_id))
        and _refusal(ctx, panel, entity_id) is None
    ]


async def press(ctx: Any, panel: Any, entity_id: str, action: str) -> dict[str, Any]:
    """Press one: `on`, `off`, `toggle` (the other way from how it is now) or
    `run`. Everything `listed` asks is asked again. Raises `Refused`, or
    `RuntimeError` when Home Assistant does not answer."""
    from homeframe.ha.service import ServiceCallError
    from homeframe.panels.personal import _states

    domain = entity_id.partition(".")[0]
    if domain not in KINDS or entity_id not in _pinned(ctx, panel):
        raise Refused(GONE)
    if entity_id not in _reach(ctx, panel):
        raise Refused(NOT_HERE)
    states = await _states(ctx)
    if entity_id not in states:
        raise Refused("Home Assistant does not know that one anymore.")
    if _guarded(ctx, states, entity_id):
        raise Refused(NOT_HERE)
    item = _item(states, entity_id)
    on = not item["on"] if action == "toggle" else action != "off"
    service_domain, service = _service(entity_id, on)
    try:
        result = await ctx.services.call(
            service_domain, service, target={"entity_id": entity_id}, caller=f"panel:{panel.id}")
    except ServiceCallError as exc:
        raise Refused(exc.message) from exc
    if not result.ok:
        raise RuntimeError(result.error or "Home Assistant did not answer.")
    return {**item, "on": on if item["kind"] == "toggle" else False}
