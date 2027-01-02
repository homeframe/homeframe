"""Local time is Home Assistant's when nobody chose a time zone (core/timezone.py)."""

from __future__ import annotations

import asyncio
import os
import time

import pytest

from homeframe.core import timezone


@pytest.fixture(autouse=True)
def utc(monkeypatch):
    monkeypatch.setenv("TZ", "Etc/UTC")
    monkeypatch.setattr(timezone, "_set_by_env", False)
    time.tzset()
    yield
    monkeypatch.setenv("TZ", "Etc/UTC")
    time.tzset()


def test_home_assistants_zone_is_adopted() -> None:
    class HA:
        async def send_command(self, kind):
            assert kind == "get_config"
            return {"time_zone": "America/New_York"}

    asyncio.run(timezone.follower(HA())())

    assert os.environ["TZ"] == "America/New_York"
    assert time.tzname[0] in ("EST", "EDT")


def test_a_chosen_zone_wins(monkeypatch) -> None:
    monkeypatch.setattr(timezone, "_set_by_env", True)

    assert timezone.adopt("America/New_York") is False
    assert os.environ["TZ"] == "Etc/UTC"


def test_nonsense_and_failures_change_nothing() -> None:
    assert timezone.adopt("Not/AZone") is False
    assert timezone.adopt(None) is False

    class Down:
        async def send_command(self, kind):
            raise ConnectionError("down")

    asyncio.run(timezone.follower(Down())())
    assert os.environ["TZ"] == "Etc/UTC"


def test_the_day_starts_at_local_midnight_on_a_daylight_saving_change_day(monkeypatch) -> None:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    monkeypatch.setenv("TZ", "America/Los_Angeles")
    time.tzset()
    # 2026-11-01: clocks went back at 2 AM, so 07:45 is PST but midnight was PDT.
    now = datetime(2026, 11, 1, 7, 45).astimezone()
    midnight = datetime(2026, 11, 1).timestamp()
    assert now.replace(hour=0, minute=0).timestamp() != midnight  # the old, hour-off way
    assert timezone.start_of_day(now).timestamp() == midnight
    assert timezone.start_of_day(now, 1).timestamp() == datetime(2026, 11, 2).timestamp()
    zoned = datetime(2026, 11, 1, 7, 45, tzinfo=ZoneInfo("America/Los_Angeles"))
    assert timezone.start_of_day(zoned).timestamp() == midnight
    assert timezone.start_of_day(datetime(2026, 11, 1, 7, 45)) == datetime(2026, 11, 1)


def _config(config: dict):
    class HA:
        async def send_command(self, kind):
            return config
    return HA()


def test_home_assistant_left_at_onboardings_defaults_is_reported(monkeypatch) -> None:
    """The admin's "looks unset" row (#296) reads what Home Assistant said."""
    monkeypatch.setattr(timezone, "_started_in", "America/Chicago")
    asyncio.run(timezone.follower(_config(
        {"time_zone": "UTC", "latitude": 52.3731339, "longitude": 4.8903147}))())
    assert timezone.ha_place() == {
        "ha_time_zone": "UTC", "default_zone": True, "default_location": True,
        "server_time_zone": "America/Chicago",
    }


def test_a_house_that_chose_its_place_is_not_reported(monkeypatch) -> None:
    monkeypatch.setattr(timezone, "_started_in", "")
    asyncio.run(timezone.follower(_config(
        {"time_zone": "America/Denver", "latitude": 39.74, "longitude": -104.99}))())
    place = timezone.ha_place()
    assert place["default_zone"] is False and place["default_location"] is False
    assert place["server_time_zone"] is None


def test_home_assistants_zone_is_kept_and_used_from_the_next_start(tmp_path) -> None:
    """After a power cut the server is up before Home Assistant: it starts on the
    zone Home Assistant gave last, not UTC (#375)."""
    keep = tmp_path / "timezone.json"
    assert timezone.recall(keep) is False  # nothing kept yet: as before
    asyncio.run(timezone.follower(_config({"time_zone": "America/New_York"}), keep)())
    assert '"America/New_York"' in keep.read_text()

    os.environ["TZ"] = "Etc/UTC"  # a new process, Home Assistant not answering yet
    time.tzset()
    assert timezone.recall(keep) is True
    assert os.environ["TZ"] == "America/New_York"
    assert timezone.settled()

    # The house moved: Home Assistant's answer wins, and is kept for next time.
    asyncio.run(timezone.follower(_config({"time_zone": "America/Chicago"}), keep)())
    assert os.environ["TZ"] == "America/Chicago"
    assert '"America/Chicago"' in keep.read_text()


def test_a_chosen_zone_wins_over_the_kept_one(tmp_path, monkeypatch) -> None:
    keep = tmp_path / "timezone.json"
    keep.write_text('{"time_zone": "America/New_York"}')
    monkeypatch.setattr(timezone, "_set_by_env", True)
    assert timezone.recall(keep) is False
    assert os.environ["TZ"] == "Etc/UTC"


def test_a_damaged_or_nonsense_kept_zone_is_ignored_and_replaced(tmp_path) -> None:
    keep = tmp_path / "timezone.json"
    for text in ("{not json", '["America/New_York"]', '{"time_zone": "Not/AZone"}',
                 '{"time_zone": 5}'):
        keep.write_text(text)
        assert timezone.recall(keep) is False
        assert os.environ["TZ"] == "Etc/UTC"
    asyncio.run(timezone.follower(_config({"time_zone": "Europe/Paris"}), keep)())
    assert '"Europe/Paris"' in keep.read_text()
    # Home Assistant away at a connect's read: what was kept stays.
    asyncio.run(timezone.follower(_config({}), keep)())
    assert '"Europe/Paris"' in keep.read_text()


def test_a_new_house_starts_on_the_first_accounts_zone_until_home_assistant_says(tmp_path) -> None:
    """#332: with no Home Assistant and no town yet, "today" and the night were UTC's."""
    kept = tmp_path / "timezone.json"
    assert timezone.start_with("Not/AZone", kept) is False
    assert not kept.exists()
    assert timezone.start_with("Europe/Berlin", kept) is True
    assert os.environ["TZ"] == "Europe/Berlin"
    os.environ["TZ"] = "Etc/UTC"
    assert timezone.recall(kept) is True  # the next start

    class HA:
        async def send_command(self, kind):
            return {"time_zone": "America/New_York"}

    asyncio.run(timezone.follower(HA(), kept)())
    assert os.environ["TZ"] == "America/New_York"
