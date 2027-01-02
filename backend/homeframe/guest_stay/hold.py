"""What every automatic light path asks while a guest stays over (#410).

`lights_left_on(ctx, lights, why=...)`: the lights of `lights` Homeframe may
turn on by itself now, that is all but those in a room where a guest is
staying. A light's room is its Home Assistant area (the device's when the
entity has none, ha/registry.py). A light group that holds a held room's light
is opened up into its other members, so "every light" in a group named for
the whole house still leaves the guest's room dark.

`room_held(ctx, room)`: for a path that works a room at a time (the morning's
lights, a guest's evening lights, a wake-up light in a room).

Only for what Homeframe does on its own, and for "all lights on" said or
pressed for a room or the house. A light asked for by name, from its own tile
or switch, and every "off", never come here.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from homeframe.core.logging import get_logger

log = get_logger(__name__)


def held_rooms(ctx: Any) -> set[str]:
    from homeframe.guest_stay.service import guest_stays_of

    try:
        return guest_stays_of(ctx).held_rooms()
    except Exception:  # noqa: BLE001 - an unreadable stay holds nothing back
        log.exception("guest_stay_unreadable")
        return set()


def room_held(ctx: Any, room: str | None) -> bool:
    return bool(room) and room in held_rooms(ctx)


def _area(ctx: Any, entity_id: str) -> str | None:
    registry = getattr(ctx, "registry", None)
    snapshot = getattr(registry, "snapshot", None)
    entities = getattr(snapshot, "entities", None) or {}
    info = entities.get(entity_id)
    return getattr(info, "area_id", None) if info is not None else None


def _members(ctx: Any, entity_id: str) -> list[str]:
    """A light group's lights (its state's `entity_id`), none for a light."""
    states = getattr(ctx, "states", None)
    try:
        state = states.get(entity_id) if states is not None else None
    except Exception:  # noqa: BLE001 - an unreadable state is a plain light
        return []
    members = ((state or {}).get("attributes") or {}).get("entity_id")
    return [m for m in members if isinstance(m, str)] if isinstance(members, list) else []


def lights_left_on(ctx: Any, lights: Iterable[str], *, why: str) -> list[str]:
    """`lights` without those in a room a guest is staying in. Order kept."""
    lights = list(lights)
    held = held_rooms(ctx) if lights else set()
    if not held:
        return lights
    kept: list[str] = []
    left: list[str] = []
    for entity_id in lights:
        if _area(ctx, entity_id) in held:
            left.append(entity_id)
            continue
        members = _members(ctx, entity_id)
        if members and any(_area(ctx, m) in held for m in members):
            # A group with the guest's light in it: its other members instead.
            left.append(entity_id)
            kept.extend(m for m in members if _area(ctx, m) not in held and m not in kept)
            continue
        if entity_id not in kept:
            kept.append(entity_id)
    if left:
        log.info("guest_stay_lights_left_off", why=why, left=left[:16], rooms=sorted(held))
    return kept


#: The callers that are Homeframe acting by itself (ha/service.py `caller`):
#: the moments, game mode, alarms and their wake-up light, the OK-to-wake
#: light, rules, a TV's alert flash on another input, a chore's unlock and the
#: cook timer. A screen (`panel:`), a TV (`tv:<id>`), a person (`user:`), the
#: integration and an API key are people asking.
AUTOMATIC = ("moments:", "game_mode", "alarms", "okwake:", "rule:", "tv:other-input",
             "chores:", "cook")
#: The calls that turn a light on.
_ON = frozenset({("light", "turn_on"), ("light", "toggle"),
                 ("homeassistant", "turn_on"), ("homeassistant", "toggle")})


def automatic(caller: str) -> bool:
    return any(caller == p.rstrip(":") or caller.startswith(p) for p in AUTOMATIC)


def _listed(value: Any) -> list[str] | None:
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)]
    return None


def _all_lights(ctx: Any) -> list[str]:
    registry = getattr(ctx, "registry", None)
    entities = getattr(getattr(registry, "snapshot", None), "entities", None) or {}
    return sorted(e for e in entities if e.startswith("light."))


def _state(ctx: Any, entity_id: str) -> str:
    states = getattr(ctx, "states", None)
    try:
        return str(((states.get(entity_id) if states is not None else None) or {})
                   .get("state") or "")
    except Exception:  # noqa: BLE001
        return ""


def _scene_lights(ctx: Any, scene: str) -> list[str]:
    return [m for m in _members(ctx, scene) if m.startswith("light.")]


def hold_call(ctx: Any, caller: str, domain: str, service: str, service_data: dict,
              target: dict, *, wide: bool = False) -> tuple[dict, dict] | None:
    """A service call with the lights of a room a guest is staying in taken
    out, when Homeframe makes it by itself; None when nothing is left of it.
    A person's call goes as it came, but for "all lights on" (`_wide`); so
    does every call that turns nothing on. `wide`: a person's all-lights call."""
    if not wide and not automatic(caller):
        return _wide(ctx, caller, domain, service, service_data, target)
    turns_on = (domain, service) in _ON
    scene = domain == "scene" and service in ("turn_on", "apply")
    if not (turns_on or scene):
        return service_data, target
    held = held_rooms(ctx)
    if not held:
        return service_data, target
    data, aim = dict(service_data), dict(target)
    if scene and service == "apply":
        # scene.apply: the lights are the keys of its `entities`.
        entities = data.get("entities")
        if isinstance(entities, dict):
            keep = set(lights_left_on(ctx, [e for e in entities if e.startswith("light.")],
                                      why=caller))
            data["entities"] = {e: v for e, v in entities.items()
                                if not e.startswith("light.") or e in keep}
            return (data, aim) if data["entities"] else None
        return data, aim
    named = False
    left = False
    for where in (aim, data):
        ids = _listed(where.get("entity_id"))
        if ids is None:
            continue
        named = True
        if scene:
            # A scene is one thing: with a guest's light in it, it waits.
            kept = [s for s in ids if not any(_area(ctx, m) in held
                                              for m in _scene_lights(ctx, s))]
        else:
            if ids == ["all"] and domain == "light":
                ids = _all_lights(ctx)
            lights = [e for e in ids if e.startswith("light.")]
            left_on = lights_left_on(ctx, lights, why=caller)
            allowed = set(left_on)
            if service == "toggle":
                # A toggle of a held light that is on turns it off: that may go.
                allowed |= {e for e in lights if _state(ctx, e) == "on"}
            expanded = [e for e in left_on if e not in lights]
            kept = [e for e in ids if not e.startswith("light.") or e in allowed] + expanded
        left = left or kept != ids
        if kept:
            where["entity_id"] = kept
        else:
            where.pop("entity_id", None)
    areas = _listed(aim.get("area_id"))
    if areas is not None:
        named = True
        kept_areas = [a for a in areas if a not in held]
        left = left or kept_areas != areas
        if kept_areas:
            aim["area_id"] = kept_areas
        else:
            aim.pop("area_id", None)
    if not named or not left:
        return service_data, target
    if not any(aim.get(k) for k in ("entity_id", "area_id", "device_id", "floor_id", "label_id")) \
            and not data.get("entity_id"):
        return None
    return data, aim


def _rooms_of(ctx: Any, lights: list[str]) -> set[str | None]:
    rooms: set[str | None] = set()
    for entity_id in lights:
        members = _members(ctx, entity_id)
        for light in members or [entity_id]:
            rooms.add(_area(ctx, light))
    return rooms


def _wide(ctx: Any, caller: str, domain: str, service: str, service_data: dict,
          target: dict) -> tuple[dict, dict] | None:
    """A person's "all lights on": one call that turns on lights in more than
    one room (a group tile, a light group named for the house, several areas)
    leaves out a room a guest is staying in. A call for that room's lights
    alone is somebody asking for them, and goes as it came."""
    if (domain, service) not in (("light", "turn_on"), ("homeassistant", "turn_on")):
        return service_data, target
    held = held_rooms(ctx)
    if not held:
        return service_data, target
    aim, data = dict(target), dict(service_data)
    areas = _listed(aim.get("area_id")) or []
    named = {name: [e for e in (_listed(where.get("entity_id")) or []) if e.startswith("light.")]
             for name, where in (("target", aim), ("data", data))}
    if domain == "light" and (_listed(aim.get("entity_id")) == ["all"]
                              or _listed(data.get("entity_id")) == ["all"]):
        rooms: set[str | None] = {None, *held}  # every light in the house
    else:
        rooms = _rooms_of(ctx, named["target"] + named["data"]) | set(areas)
    if len(rooms) < 2 or not rooms & held:
        return service_data, target
    return hold_call(ctx, caller, domain, service, service_data, target, wide=True)


def holder(ctx: Any):
    """The ServiceCaller's `hold` for this context."""
    return lambda caller, domain, service, data, target: hold_call(
        ctx, caller, domain, service, data, target)


__all__ = ["AUTOMATIC", "automatic", "held_rooms", "hold_call", "holder", "lights_left_on",
           "room_held"]
