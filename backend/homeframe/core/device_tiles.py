"""Tiles for any device: which tile a Home Assistant entity can make.

A household picks a device from a list (Rooms -> a room -> Tiles & scenes) and
gets the tile its kind of thing wants: a sensor's number, a switch, a lock, a
plug's power now, a washer that says "Done", a vacuum, an alarm keypad. The
admin offers `kinds_for(...)`, the sensible kind first; the server takes a pick
only as one of them (api/window.py). The screens draw them
(frontend/src/pages/window-tiles.js) and say which kinds an entity can be by
the same rule (frontend/src/core/device-tiles.js `kindsFor`); both are tested
against backend/tests/fixtures/device_tile_cases.json.
"""

from __future__ import annotations

#: The tile kinds this adds to a board, beside the room's own.
DEVICE_KINDS: tuple[str, ...] = (
    "sensor", "switch", "lock", "appliance", "power", "vacuum", "alarm",
)
#: A house-wide tile with no entity of its own: today's energy (HA's energy dashboard).
ENERGY_KIND = "energy"
#: Another: what is on the live channels now, the antenna's (#314) and Tunarr's
#: (#310); a tap puts one on a TV.
LIVE_TV_KIND = "live_tv"

_POWER_UNITS = frozenset({"W", "kW", "MW"})
_RUNNING_CLASSES = frozenset({"running", "power", "plug", "vibration", "moving"})
_STATE_DOMAINS = frozenset({
    "input_number", "input_select", "input_text", "input_datetime", "number", "select", "counter",
    "update",
})
_ROOM_KINDS = {
    "light": "light", "cover": "cover", "fan": "fan", "climate": "climate",
    "media_player": "media", "timer": "timer", "scene": "scene",
}


def is_power(device_class: str | None, unit: str | None) -> bool:
    return device_class == "power" or (unit or "") in _POWER_UNITS


def kinds_for(domain: str, device_class: str | None = None, unit: str | None = None) -> list[str]:
    """The tile kinds an entity can be, the sensible one first; empty when it
    makes no tile (a button, an event)."""
    if domain == "sensor":
        if is_power(device_class, unit):
            return ["power", "appliance", "sensor"]
        if device_class == "enum" or not unit:
            return ["sensor", "appliance"]
        return ["sensor"]
    if domain == "binary_sensor":
        return ["appliance", "sensor"] if (device_class or "") in _RUNNING_CLASSES else ["sensor"]
    if domain in ("switch", "input_boolean"):
        return ["switch"]
    if domain == "lock":
        return ["lock"]
    if domain == "vacuum":
        return ["vacuum"]
    if domain == "alarm_control_panel":
        return ["alarm"]
    if domain in _ROOM_KINDS:
        return [_ROOM_KINDS[domain]]
    if domain in _STATE_DOMAINS:
        return ["sensor"]
    return []


def kinds_of(entity_id: str, registry_entry: object | None, state: dict | None) -> list[str]:
    """`kinds_for` from what Home Assistant says of one entity: the registry's
    class, else the state's; the state's unit."""
    attrs = (state or {}).get("attributes") or {}
    device_class = getattr(registry_entry, "device_class", None) or attrs.get("device_class")
    unit = attrs.get("unit_of_measurement") or getattr(registry_entry, "unit_of_measurement", None)
    return kinds_for(entity_id.split(".", 1)[0], device_class, unit)


#: Words in a sensor's id or name that say when a machine finishes, or how long it has left.
_END_WORDS = frozenset({"finish", "finished", "completion", "complete", "end", "ends", "done"})
_LEFT_WORDS = frozenset({"remaining", "remain", "left"})
_DURATION_UNITS = frozenset({"s", "min", "h", "d"})


def _tokens(entry: object) -> set[str]:
    import re

    oid = str(getattr(entry, "entity_id", "")).split(".", 1)[-1]
    words = f"{oid} {getattr(entry, 'name', '') or ''}".lower()
    return set(re.split(r"[^a-z0-9]+", words)) - {""}


def appliance_ends(entity_id: str, registry: dict[str, object]) -> str | None:
    """The sensor on the same device that says when this washer or dryer is done
    (#307): its finish time (a timestamp) first, else its time left (a duration).
    What the clock's "Dryer 14 min" counts down from; None when the device has
    neither, and the line then reads the machine's own attributes."""
    own = registry.get(entity_id)
    device = getattr(own, "device_id", None)
    if not device:
        return None
    best: tuple[int, str] | None = None
    for other_id, entry in registry.items():
        if other_id == entity_id or getattr(entry, "device_id", None) != device:
            continue
        if getattr(entry, "domain", other_id.split(".", 1)[0]) != "sensor":
            continue
        if getattr(entry, "disabled", False):
            continue
        words = _tokens(entry)
        device_class = getattr(entry, "device_class", None)
        unit = getattr(entry, "unit_of_measurement", None)
        if device_class == "timestamp" and words & (_END_WORDS | _LEFT_WORDS):
            rank = 0
        elif (device_class == "duration" or unit in _DURATION_UNITS) and words & _LEFT_WORDS:
            rank = 1
        else:
            continue
        if best is None or (rank, other_id) < best:
            best = (rank, other_id)
    return best[1] if best else None
