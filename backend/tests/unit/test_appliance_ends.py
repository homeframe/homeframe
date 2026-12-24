"""An appliance tile's finish time or time left, found on its own device (#307,
core/device_tiles.py `appliance_ends`): what the clock's "Dryer 14 min"
counts down from. And the car's remote start counted among the things a
kid's screen never touches (permissions/policy.py `is_sensitive`)."""

from __future__ import annotations

from types import SimpleNamespace

from homeframe.core.device_tiles import appliance_ends
from homeframe.models.dashboard import Dashboard, control_scope
from homeframe.permissions.policy import Fact, is_sensitive
from tests.doubles.boards import window_pages


def ent(entity_id: str, device: str | None = "dev-dryer", device_class: str | None = None,
        unit: str | None = None, name: str = "") -> SimpleNamespace:
    return SimpleNamespace(entity_id=entity_id, domain=entity_id.split(".")[0], device_id=device,
                           device_class=device_class, unit_of_measurement=unit,
                           name=name or entity_id.split(".")[1].replace("_", " "), disabled=False)


def registry(*entries: SimpleNamespace) -> dict:
    return {e.entity_id: e for e in entries}


def test_the_finish_time_first_then_the_time_left() -> None:
    reg = registry(
        ent("sensor.dryer_machine_state", device_class="enum"),
        ent("sensor.dryer_remaining_time", device_class="duration", unit="min"),
        ent("sensor.dryer_completion_time", device_class="timestamp"),
        ent("sensor.dryer_energy", device_class="energy", unit="kWh"),
    )
    assert appliance_ends("sensor.dryer_machine_state", reg) == "sensor.dryer_completion_time"
    del reg["sensor.dryer_completion_time"]
    assert appliance_ends("sensor.dryer_machine_state", reg) == "sensor.dryer_remaining_time"


def test_nothing_on_another_device_and_nothing_without_one() -> None:
    reg = registry(
        ent("sensor.dryer_machine_state", device_class="enum"),
        ent("sensor.washer_remaining_time", device="dev-washer", device_class="duration",
            unit="min"),
        ent("sensor.dryer_last_run", device_class="timestamp"),
    )
    assert appliance_ends("sensor.dryer_machine_state", reg) is None
    loose = registry(ent("binary_sensor.dryer_vibration", device=None))
    assert appliance_ends("binary_sensor.dryer_vibration", loose) is None


def test_a_car_s_remote_start_is_sensitive_and_always_needs_a_pin() -> None:
    assert is_sensitive("button.rover_remote_start", Fact(domain="button", name="Remote start"))
    assert is_sensitive("switch.rover_x", Fact(domain="switch", name="Start engine"))
    charge = Fact(domain="button", name="Start charging")
    assert not is_sensitive("button.rover_start_charging", charge)
    board = Dashboard.model_validate({
        "id": "kitchen", "name": "Kitchen", "profile_id": "pi-15in-1080p",
        "pages": window_pages(
            [], {"car": {"name": "Rover", "remote_start": "button.rover_remote_start"}}),
    })
    allowed, pins = control_scope(board)
    assert "button.rover_remote_start" in allowed
    assert "button.rover_remote_start" in pins
