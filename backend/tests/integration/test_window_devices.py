"""Tiles for any device, and more than a row of them (api/window.py, core/device_tiles.py)."""

from __future__ import annotations

import pytest

from tests.conftest import AdminClient
from tests.doubles.mock_ha import VALID_TOKEN, MockHA, threaded_mock_ha


def _state(eid: str, state: str, **attributes) -> dict:
    return {
        "entity_id": eid,
        "state": state,
        "attributes": attributes,
        "last_changed": "2026-10-28T00:00:00+00:00",
        "last_updated": "2026-10-28T00:00:00+00:00",
        "context": {"id": "01", "parent_id": None, "user_id": None},
    }


DEVICES = {
    "sensor.washer_power": _state(
        "sensor.washer_power", "412", unit_of_measurement="W", device_class="power",
        friendly_name="Washer power",
    ),
    "sensor.kitchen_temperature": _state(
        "sensor.kitchen_temperature", "70.5", unit_of_measurement="°F",
        device_class="temperature", friendly_name="Kitchen temperature",
    ),
    "switch.coffee": _state("switch.coffee", "off", friendly_name="Coffee maker"),
    "lock.back_door": _state("lock.back_door", "locked", friendly_name="Back door"),
    "vacuum.rosie": _state("vacuum.rosie", "docked", friendly_name="Rosie"),
    "alarm_control_panel.house": _state(
        "alarm_control_panel.house", "disarmed", code_format="number", friendly_name="House alarm",
    ),
    "button.restart": _state("button.restart", "unknown", friendly_name="Restart"),
}


@pytest.fixture
def ha() -> MockHA:
    with threaded_mock_ha() as runner:
        server = runner.mock
        server.state.entity_registry.extend(
            [
                {"entity_id": "light.kitchen_group", "original_name": "Kitchen lights",
                 "area_id": "kitchen"},
                {"entity_id": "vacuum.rosie", "original_name": "Rosie", "area_id": "kitchen"},
            ]
        )
        server.state.states.update(
            {
                "light.kitchen_group": _state(
                    "light.kitchen_group", "on", entity_id=["light.kitchen_main"],
                    friendly_name="Kitchen lights",
                ),
                **DEVICES,
            }
        )
        yield server


@pytest.fixture
def connected(admin_client: AdminClient, ha: MockHA) -> AdminClient:
    admin_client.post("/api/setup/ha", json={"base_url": ha.http_url, "token": VALID_TOKEN})
    return admin_client


def _tiles(client: AdminClient) -> list[dict]:
    board = client.get("/api/dashboards/kitchen-window").json()
    return board["pages"][0]["widgets"][0]["config"]["tiles"]


def test_a_rooms_vacuum_is_offered_and_never_picked_for_anybody(connected: AdminClient) -> None:
    body = connected.get("/api/window/rooms/kitchen").json()
    by_key = {c["key"]: c for c in body["candidates"]}
    assert by_key["vacuum:vacuum.rosie"]["kind"] == "vacuum"
    assert "vacuum:vacuum.rosie" not in [p["key"] for p in body["pick"]["tiles"]]


def test_energy_is_offered_once_home_assistant_has_a_grid_source(
    connected: AdminClient, ha: MockHA
) -> None:
    keys = [c["key"] for c in connected.get("/api/window/rooms/kitchen").json()["candidates"]]
    assert "energy" not in keys, "no energy dashboard, no energy tile"
    ha.state.energy_prefs = {
        "energy_sources": [{"type": "grid", "flow_from": [{"stat_energy_from": "sensor.grid"}]}]
    }
    body = connected.get("/api/window/rooms/kitchen").json()
    energy = next(c for c in body["candidates"] if c["key"] == "energy")
    assert energy["kind"] == "energy"
    out = connected.put(
        "/api/window/rooms/kitchen", json={"tiles": [{"key": "lights"}, {"key": "energy"}]}
    )
    assert out.status_code == 200, out.text
    assert [t["kind"] for t in _tiles(connected)] == ["light", "energy"]


def test_any_device_becomes_the_tile_it_suits(connected: AdminClient) -> None:
    pick = {
        "tiles": [
            {"key": "device:sensor.washer_power"},
            {"key": "device:sensor.kitchen_temperature", "label": "Inside"},
            {"key": "device:switch.coffee"},
            {"key": "device:lock.back_door"},
            {"key": "device:alarm_control_panel.house"},
        ]
    }
    out = connected.put("/api/window/rooms/kitchen", json=pick)
    assert out.status_code == 200, out.text
    tiles = _tiles(connected)
    assert [(t["kind"], t["entity"], t["label"]) for t in tiles] == [
        ("power", "sensor.washer_power", "Washer power"),
        ("sensor", "sensor.kitchen_temperature", "Inside"),
        ("switch", "switch.coffee", "Coffee maker"),
        ("lock", "lock.back_door", "Back door"),
        ("alarm", "alarm_control_panel.house", "House alarm"),
    ]
    # Asked again, the room says it has them, each under its own key and kind.
    again = connected.get("/api/window/rooms/kitchen").json()
    assert [p["key"] for p in again["pick"]["tiles"]][:2] == [
        "device:sensor.washer_power", "device:sensor.kitchen_temperature",
    ]
    by_key = {c["key"]: c for c in again["candidates"]}
    assert by_key["device:sensor.washer_power"]["kind"] == "power"


def test_a_devices_kind_can_be_changed_to_another_it_suits(connected: AdminClient) -> None:
    out = connected.put(
        "/api/window/rooms/kitchen",
        json={"tiles": [
            {"key": "device:sensor.washer_power", "kind": "appliance", "label": "Washer"},
        ]},
    )
    assert out.status_code == 200, out.text
    assert [(t["kind"], t["label"]) for t in _tiles(connected)] == [("appliance", "Washer")]
    # Kept on a republish that does not say the kind again.
    connected.put("/api/window/rooms/kitchen",
                  json={"tiles": [{"key": "device:sensor.washer_power", "label": "Washer"}]})
    assert _tiles(connected)[0]["kind"] == "appliance"


@pytest.mark.parametrize(
    ("pick", "words"),
    [
        ({"key": "device:switch.coffee", "kind": "lock"}, "does not suit"),
        ({"key": "device:button.restart"}, "cannot be a tile"),
        ({"key": "device:sensor.not_there"}, "not in Home Assistant"),
    ],
)
def test_a_pick_that_cannot_be_a_tile_is_refused(
    connected: AdminClient, pick: dict, words: str
) -> None:
    out = connected.put("/api/window/rooms/kitchen", json={"tiles": [pick]})
    assert out.status_code == 422
    assert words in out.text


def test_a_board_holds_more_than_a_row(connected: AdminClient) -> None:
    keys = ["lights", *(f"device:{eid}" for eid in DEVICES if not eid.startswith("button."))]
    assert len(keys) > 6
    out = connected.put("/api/window/rooms/kitchen", json={"tiles": [{"key": k} for k in keys]})
    assert out.status_code == 200, out.text
    assert len(_tiles(connected)) == len(keys), "the tiles past the row go to a second page"
    too_many = connected.put(
        "/api/window/rooms/kitchen", json={"tiles": [{"key": "lights"}] * 25}
    )
    assert too_many.status_code == 422
