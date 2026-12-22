"""Which tile a device makes (core/device_tiles.py); the screens read the same
cases (frontend/src/core/device-tiles.test.js)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from homeframe.core.device_tiles import kinds_for, kinds_of

CASES = json.loads(
    (Path(__file__).parent.parent / "fixtures" / "device_tile_cases.json").read_text()
)


@pytest.mark.parametrize("case", CASES["kinds"], ids=lambda c: f"{c['domain']}-{c['device_class']}")
def test_kinds(case: dict) -> None:
    assert kinds_for(case["domain"], case["device_class"], case["unit"]) == case["kinds"]


def test_the_class_and_unit_come_from_the_registry_or_the_state() -> None:
    entry = SimpleNamespace(device_class="power", unit_of_measurement=None)
    assert kinds_of("sensor.plug", entry, {"attributes": {}})[0] == "power"
    kilowatts = {"attributes": {"unit_of_measurement": "kW"}}
    assert kinds_of("sensor.plug", None, kilowatts)[0] == "power"
    running = {"attributes": {"device_class": "running"}}
    assert kinds_of("binary_sensor.washer", None, running)[0] == "appliance"
