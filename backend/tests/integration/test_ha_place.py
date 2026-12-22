"""The admin's "Home Assistant's location and time zone look unset" row reads
GET /api/server/ha-place (core/timezone.py ha_place, #296)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from homeframe.core import timezone
from tests.conftest import AdminClient, without_session


def test_signed_in_reads_what_home_assistant_said(admin_client: AdminClient, monkeypatch) -> None:
    monkeypatch.setattr(timezone, "_ha_zone", "Europe/Amsterdam")
    monkeypatch.setattr(timezone, "_ha_place", timezone.HA_DEFAULT_PLACE)
    body = admin_client.get("/api/server/ha-place").json()
    assert body["ha_time_zone"] == "Europe/Amsterdam"
    assert body["default_zone"] is True and body["default_location"] is True


def test_signed_out_is_refused(admin_client: AdminClient) -> None:
    with without_session(admin_client) as anon:
        assert isinstance(anon, TestClient)
        assert anon.get("/api/server/ha-place").status_code == 401
