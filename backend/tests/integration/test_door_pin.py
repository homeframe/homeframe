"""A door from a shared wall is an adult's PIN, whatever the board says.

Two taps on a wall's Locks sheet unlocked the front door for anyone in the hall:
the server only asked for a PIN where the board's tile did. Opening a lock, a
garage door, a gate or the alarm from a screen in a room now asks for an adult's
PIN; locking, closing and arming stay one tap.

No real lock is touched: the house is the mock Home Assistant.
"""

from __future__ import annotations

import pytest

from tests.integration import test_permissions_enforcement as enforcement
from tests.integration.test_permissions_who_tapped import wall

ha = enforcement.ha
house = enforcement.house

PIN = "4821"
LOCK = "lock.front_door"
GARAGE = "cover.garage_door"
ALARM = "alarm_control_panel.home"


@pytest.mark.adversarial
def test_unlocking_from_a_shared_wall_asks_for_a_pin_the_board_never_asked_for(house, ha) -> None:
    admin, token = house
    assert admin.put("/api/auth/pin", json={"pin": PIN}).status_code in (200, 204)
    bare, wrong, right = wall(admin, token, [
        ("lock", "unlock", LOCK, {}),
        ("lock", "unlock", LOCK, {"pin": "1357"}),
        ("lock", "unlock", LOCK, {"pin": PIN}),
    ])
    assert bare["code"] == "pin_required" and wrong["code"] == "pin_wrong"
    assert right["success"] is True, right
    assert [(c.domain, c.service) for c in ha.service_calls] == [("lock", "unlock")]


@pytest.mark.adversarial
@pytest.mark.parametrize("domain,service,entity", [
    ("lock", "open", LOCK),
    ("cover", "open_cover", GARAGE),
    ("cover", "toggle", GARAGE),
    ("homeassistant", "toggle", GARAGE),
    ("alarm_control_panel", "alarm_disarm", ALARM),
])
def test_every_way_of_opening_is_asked(house, ha, domain, service, entity) -> None:
    admin, token = house
    assert admin.put("/api/auth/pin", json={"pin": PIN}).status_code in (200, 204)
    [result] = wall(admin, token, [(domain, service, entity, {})])
    assert result["success"] is False and result["code"] == "pin_required", result
    assert not ha.service_calls


def test_locking_closing_and_arming_stay_one_tap(house, ha) -> None:
    admin, token = house
    assert admin.put("/api/auth/pin", json={"pin": PIN}).status_code in (200, 204)
    results = wall(admin, token, [
        ("lock", "lock", LOCK, {}),
        ("cover", "close_cover", GARAGE, {}),
        ("alarm_control_panel", "alarm_arm_away", ALARM, {}),
        ("light", "turn_on", "light.kitchen_main", {}),
    ])
    assert all(r["success"] for r in results), results


@pytest.mark.adversarial
def test_with_no_pin_set_a_wall_opens_nothing_and_says_so(house, ha) -> None:
    admin, token = house
    [result] = wall(admin, token, [("lock", "unlock", LOCK, {})])
    assert result["success"] is False and result["code"] == "pin_not_configured", result
    assert not ha.service_calls


@pytest.mark.adversarial
def test_wrong_pins_from_a_wall_wait_and_say_for_how_long(house, ha) -> None:
    """Five wrong PINs from one wall and its guarded controls wait, the right
    PIN too, and the refusal says how long (seconds) without the PIN in it.
    None typed is asked, never counted, so a canceled pad is no wrong try."""
    from homeframe.auth.pin_lockout import PinLockoutSettings

    admin, token = house
    assert admin.put("/api/auth/pin", json={"pin": PIN}).status_code in (200, 204)
    allowed = PinLockoutSettings().tries
    results = wall(admin, token, [("lock", "unlock", LOCK, {})] * 3
                   + [("lock", "unlock", LOCK, {"pin": "1357"})] * allowed
                   + [("lock", "unlock", LOCK, {"pin": PIN}), ("lock", "unlock", LOCK, {})])
    codes = [r["code"] for r in results]
    assert codes == (["pin_required"] * 3 + ["pin_wrong"] * (allowed - 1)
                     + ["pin_locked"] * 3), codes
    for locked in results[-3:]:
        assert locked["success"] is False
        assert 0 < locked["retry_after"] <= PinLockoutSettings().minutes * 60
        assert PIN not in str(locked) and "1357" not in str(locked)
    assert not ha.service_calls


def test_the_right_pin_starts_the_count_over(house, ha) -> None:
    from homeframe.auth.pin_lockout import PinLockoutSettings

    admin, token = house
    assert admin.put("/api/auth/pin", json={"pin": PIN}).status_code in (200, 204)
    allowed = PinLockoutSettings().tries
    wrong = [("lock", "unlock", LOCK, {"pin": "1357"})] * (allowed - 1)
    results = wall(admin, token, wrong + [("lock", "unlock", LOCK, {"pin": PIN})] + wrong)
    assert results[allowed - 1]["success"] is True
    assert [r["code"] for r in results[allowed:]] == ["pin_wrong"] * (allowed - 1)


# --- a person's own PIN in their own app (#400) -----------------------------

@pytest.mark.adversarial
def test_only_their_own_pin_is_marked_and_changing_it_changes_the_mark(house, ha, app) -> None:
    """The iPhone app may keep its person's PIN behind Face ID. It is told of a
    mark only when the PIN typed was that person's own; the mark it polls goes
    with the PIN, and a PIN kept from before is as wrong as any other."""
    from tests.conftest import without_session

    admin, token = house
    ctx = app.state.ctx
    ctx.users.set_pin(ctx.users.get("sam"), PIN)

    def light(pin: str) -> dict:
        [result] = wall(admin, token, [("light", "turn_on", "light.kitchen_main",
                                        {"pin": pin, "require_pin": True})])
        return result

    def poll() -> dict:
        with without_session(admin) as raw:
            return raw.get("/api/agent/personal", headers={"X-Panel-Token": token}).json()

    # A screen in a room: whoever typed it, it is offered no place to stay.
    on_wall = light(PIN)
    assert on_wall["success"] is True and "own_pin" not in on_wall
    assert "own_pin" not in poll()

    ctx.panels.save(ctx.panels.get("kitchen").model_copy(
        update={"use": "personal", "user_id": "sam"}))
    mine = light(PIN)
    mark = mine["own_pin"]
    assert mark and PIN not in mark and mark == poll()["own_pin"]
    assert ctx.users.get("sam").pin_hash not in str(mine)

    # Changed: another mark, and the PIN kept from before is a wrong one.
    ctx.users.set_pin(ctx.users.get("sam"), "7310")
    assert poll()["own_pin"] not in (None, mark)
    stale = light(PIN)
    assert stale["success"] is False and stale["code"] == "pin_wrong" and "own_pin" not in stale

    # Another adult's PIN typed on this phone works, and is not this person's.
    other = admin.post("/api/users", json={
        "id": "robin", "name": "Robin", "password": "a-long-enough-password",
        "person_entity_id": "person.robin"})
    assert other.status_code == 201, other.text
    ctx.users.set_pin(ctx.users.get("robin"), "9042")
    theirs = light("9042")
    assert theirs["success"] is True and "own_pin" not in theirs

    # Removed: no mark, so the phone lets go of what it kept.
    ctx.users.clear_pin(ctx.users.get("sam"))
    assert poll()["own_pin"] is None
