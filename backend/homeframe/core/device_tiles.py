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
#: Another: what is on Tunarr's live channels now (#310); a tap puts one on a TV.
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
