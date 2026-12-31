"""Room controls over any TV app (#398, tv/config.py `room_controls`): off for a
new TV, turned on per TV in the admin with the remote key that opens them, and
anything else refused."""

from __future__ import annotations

import pytest

from homeframe.core.errors import Invalid
from homeframe.tv import config


def test_off_for_a_new_tv() -> None:
    cfg = config.default_config("living_room")
    assert cfg["room_controls"] == {"enabled": False, "key": "KEYCODE_BOOKMARK"}


def test_turned_on_with_a_key() -> None:
    cfg = config.default_config("living_room")
    out = config.merge(cfg, {"room_controls": {"enabled": True, "key": " KEYCODE_PROG_GREEN "}})
    assert out["room_controls"] == {"enabled": True, "key": "KEYCODE_PROG_GREEN"}
    # the default stays untouched (BASE is copied, never shared)
    assert config.BASE["room_controls"] == {"enabled": False, "key": "KEYCODE_BOOKMARK"}


def test_missing_parts_fall_back() -> None:
    out = config.merge({}, {"room_controls": {"enabled": True}})
    assert out["room_controls"] == {"enabled": True, "key": "KEYCODE_BOOKMARK"}
    assert config.merge({}, {"room_controls": None})["room_controls"]["enabled"] is False


@pytest.mark.parametrize("value", [
    "on",
    {"enabled": "yes"},
    {"enabled": True, "key": "BOOKMARK"},
    {"enabled": True, "key": "KEYCODE_x; rm"},
    {"enabled": True, "key": 7},
])
def test_refuses_anything_else(value: object) -> None:
    with pytest.raises(Invalid):
        config.merge({}, {"room_controls": value})


def test_a_tv_cannot_turn_it_on_itself() -> None:
    from homeframe.tv import tv_api

    assert "room_controls" not in tv_api.TV_EDITABLE
