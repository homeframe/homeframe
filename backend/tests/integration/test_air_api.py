"""The air's endpoints (api/air.py, #350): off until a person turns it on, the
settings kept and checked, and the screens' lines."""

from __future__ import annotations

from tests.conftest import AdminClient


def _feature_on(admin_client: AdminClient) -> bool:
    listed = admin_client.get("/api/features").json()
    found = [
        f
        for group in listed.values()
        if isinstance(group, list)
        for f in group
        if isinstance(f, dict) and f.get("id") == "air_quality"
    ]
    return bool(found and found[0].get("enabled"))


def test_off_until_turned_on_from_its_own_page(admin_client: AdminClient) -> None:
    assert admin_client.get("/api/air/now").json() == {"air": []}
    first = admin_client.get("/api/air").json()
    assert first["on"] is False
    assert first["settings"]["outdoor_from"] == 101
    assert first["settings"]["alert"] is False
    assert not _feature_on(admin_client)

    saved = admin_client.put(
        "/api/air",
        json={
            **first["settings"],
            "on": True,
            "outdoor_from": 51,
            "pollen_from": "moderate",
            "sensors": {"sensor.porch_pm25": "outdoor"},
        },
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["on"] is True
    assert (body["settings"]["outdoor_from"], body["settings"]["pollen_from"]) == (51, "moderate")
    assert body["settings"]["sensors"] == {"sensor.porch_pm25": "outdoor"}
    assert "on" not in body["settings"]
    assert _feature_on(admin_client)
    # No Home Assistant here: nothing to read, nothing to say.
    assert admin_client.get("/api/air/now").json() == {"air": []}

    off = admin_client.put("/api/air", json={**body["settings"], "on": False})
    assert off.json()["on"] is False
    assert not _feature_on(admin_client)
    # The levels are kept for when it is turned back on.
    assert admin_client.get("/api/air").json()["settings"]["outdoor_from"] == 51


def test_a_bad_setting_is_refused(admin_client: AdminClient) -> None:
    settings = admin_client.get("/api/air").json()["settings"]
    assert admin_client.put("/api/air", json={**settings, "uv_from": 40}).status_code == 422
    assert (
        admin_client.put(
            "/api/air", json={**settings, "sensors": {"not an id": "indoor"}}
        ).status_code
        == 422
    )
    assert (
        admin_client.put(
            "/api/air", json={**settings, "sensors": {"sensor.x": "attic"}}
        ).status_code
        == 422
    )


def test_the_settings_are_for_admins(admin_client: AdminClient) -> None:
    from tests.conftest import without_session

    with without_session(admin_client) as anonymous:
        assert anonymous.get("/api/air").status_code in (401, 403)
        assert anonymous.get("/api/air/now").status_code in (401, 403)
        assert anonymous.get("/api/air/readings").status_code in (401, 403)


def test_the_screen_readings_route_offers_the_four_groups_and_missing_ones(
    admin_client: AdminClient,
) -> None:
    first = admin_client.get("/api/air/readings")
    assert first.status_code == 200, first.text
    assert first.json() == {
        "on": False,
        "outdoor": None,
        "pollen": None,
        "uv": None,
        "indoor": None,
        "notices": [],
    }
    # Turned on with no Home Assistant here: every reading is missing, not an error.
    settings = admin_client.get("/api/air").json()["settings"]
    saved = admin_client.put("/api/air", json={**settings, "on": True})
    assert saved.status_code == 200, saved.text
    body = admin_client.get("/api/air/readings").json()
    assert body == {
        "on": True,
        "outdoor": None,
        "pollen": None,
        "uv": None,
        "indoor": None,
        "notices": [],
    }


def test_a_panel_can_read_the_air_quality_screen(admin_client: AdminClient) -> None:
    from tests.conftest import without_session

    created = admin_client.post("/api/panels", json={"id": "kitchen", "name": "Kitchen"})
    assert created.status_code == 201, created.text
    token = admin_client.post("/api/panels/kitchen/token").json()["token"]
    with without_session(admin_client) as panel:
        response = panel.get("/api/air/readings", headers={"X-Panel-Token": token})
        refused = panel.get("/api/air", headers={"X-Panel-Token": token})
    assert response.status_code == 200, response.text
    assert response.json()["on"] is False
    assert refused.status_code in (401, 403)


def test_switching_air_quality_reloads_screens(
    admin_client: AdminClient, app, monkeypatch
) -> None:
    reloads: list[bool] = []
    monkeypatch.setattr(
        app.state.ctx.directives, "reload_all", lambda **_: reloads.append(True) or 0
    )
    settings = admin_client.get("/api/air").json()["settings"]
    on = admin_client.put("/api/air", json={**settings, "on": True})
    assert on.status_code == 200, on.text
    assert reloads == [True]
    # Saving the settings again with the same switch state does not reload screens.
    same = admin_client.put("/api/air", json={**on.json()["settings"], "on": True})
    assert same.status_code == 200, same.text
    assert reloads == [True]
    off = admin_client.put("/api/air", json={**same.json()["settings"], "on": False})
    assert off.json()["on"] is False
    assert reloads == [True, True]
    # The Features switch does the same.
    for enabled in (True, False):
        switched = admin_client.put("/api/features/air_quality", json={"enabled": enabled})
        assert switched.status_code == 200, switched.text
    assert reloads == [True, True, True, True]
