"""A person's own app layout over HTTP (api/app_layout.py)."""

from __future__ import annotations

from tests.conftest import AdminClient, without_session


def test_a_signed_in_person_gets_the_home_layout_until_they_change_it(
    admin_client: AdminClient,
) -> None:
    got = admin_client.get("/api/app/layout")
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["stored"] is False
    assert body["layout"]["template"] == "home"
    assert {t["id"] for t in body["templates"]} == {"home", "away", "quick", "cameras", "kid"}

    mine = body["layout"]
    mine["tabs"] = [mine["tabs"][2], mine["tabs"][0]]
    mine["favorites"] = ["light.kitchen", "lock.front_door"]
    put = admin_client.put("/api/app/layout", json={"layout": mine})
    assert put.status_code == 200, put.text
    kept = admin_client.get("/api/app/layout").json()
    assert kept["stored"] is True
    assert [t["kind"] for t in kept["layout"]["tabs"]] == ["music", "home"]
    assert kept["layout"]["favorites"] == ["light.kitchen"]


def test_a_layout_that_cannot_be_kept_is_refused_with_a_sentence(admin_client: AdminClient) -> None:
    bad = admin_client.put("/api/app/layout", json={"layout": {"version": 1, "tabs": []}})
    assert bad.status_code == 422
    assert "at least one tab" in bad.text


def test_start_again_from_a_template_and_the_admin_can_reset_it(admin_client: AdminClient) -> None:
    reset = admin_client.post("/api/app/layout/reset", json={"template": "cameras"})
    assert reset.status_code == 200, reset.text
    assert reset.json()["layout"]["first"]["home"] == "cameras"
    listed = admin_client.get("/api/app/layouts").json()["layouts"]
    mine = next(entry for entry in listed if entry["stored"])
    assert mine["template"] == "cameras"
    gone = admin_client.delete(f"/api/app/layouts/{mine['key']}")
    assert gone.json() == {"ok": True, "reset": True}
    assert admin_client.get("/api/app/layout").json()["stored"] is False


def test_nobody_signed_in_has_no_layout(admin_client: AdminClient) -> None:
    with without_session(admin_client) as raw:
        assert raw.get("/api/app/layout").status_code == 401


def test_a_starting_layout_for_a_preview_is_nobodys(admin_client: AdminClient) -> None:
    kid = admin_client.get("/api/app/templates/kid").json()
    assert kid["person"]["kid"] is True
    assert "security" not in kid["sections"]
    assert admin_client.get("/api/app/templates/spaceship").status_code == 404
