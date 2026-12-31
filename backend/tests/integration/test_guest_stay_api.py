"""A guest staying over (#410) through the server: the admin picks the rooms,
a room's wall switches its own room (and no other), a signed-in person any
room, Home Assistant's integration reads and switches it, voice says it, and
the screens are told."""

from __future__ import annotations

import pytest

from homeframe.models.panel import Room
from tests.conftest import AdminClient, without_session


@pytest.fixture
def rooms(app, admin_client: AdminClient):
    ctx = app.state.ctx
    for room_id, name in (("office", "Office"), ("kitchen", "Kitchen"), ("hall", "Hall")):
        ctx.panels.save_room(Room(id=room_id, name=name))
    return ctx


def _on(admin: AdminClient) -> None:
    response = admin.put("/api/features/guest_staying", json={"enabled": True})
    assert response.status_code == 200, response.text


def _panel(admin: AdminClient, panel_id: str, room: str) -> str:
    created = admin.post("/api/panels", json={"id": panel_id, "name": panel_id, "room_id": room})
    assert created.status_code == 201, created.text
    return admin.post(f"/api/panels/{panel_id}/token").json()["token"]


def _token(admin: AdminClient) -> dict[str, str]:
    made = admin.post("/api/integration/tokens", json={"name": "Home Assistant"})
    assert made.status_code == 201, made.text
    return {"Authorization": f"Bearer {made.json()['token']}"}


def test_off_by_default_and_the_admin_picks_the_rooms(admin_client, rooms) -> None:
    assert admin_client.put("/api/guest-stay/office", json={"on": True}).status_code == 409
    _on(admin_client)
    assert admin_client.put("/api/guest-stay/office", json={"on": True}).status_code == 404
    saved = admin_client.put("/api/guest-stay/admin/rooms", json={"rooms": ["office"]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["offered"] == ["office"]
    assert admin_client.put("/api/guest-stay/admin/rooms",
                            json={"rooms": ["attic"]}).status_code == 404

    on = admin_client.put("/api/guest-stay/office", json={"on": True})
    assert on.status_code == 200, on.text
    assert on.json()["on"] is True and on.json()["until"]
    assert admin_client.get("/api/guest-stay/admin").json()["stays"][0]["on"] is True
    off = admin_client.put("/api/guest-stay/office", json={"on": False}).json()
    assert off == {"id": "office", "name": "Office", "on": False, "until": None}


def test_a_wall_switches_its_own_room_only_and_is_told(app, admin_client, rooms) -> None:
    _on(admin_client)
    admin_client.put("/api/guest-stay/admin/rooms", json={"rooms": ["office", "hall"]})
    office = _panel(admin_client, "office-wall", "office")
    kitchen = _panel(admin_client, "kitchen-wall", "kitchen")
    seen: list[dict] = []
    rooms.directives.subscribe("office-wall", seen.append, kind="browser")
    # The screen's own token (its page sends the CSRF pair too, as the admin client does).
    mine = admin_client.put("/api/guest-stay/office", json={"on": True},
                            headers={"X-Panel-Token": office})
    other = admin_client.put("/api/guest-stay/office", json={"on": False},
                             headers={"X-Panel-Token": kitchen})
    listed = admin_client.get("/api/guest-stay", headers={"X-Panel-Token": office}).json()
    nothing = admin_client.get("/api/guest-stay", headers={"X-Panel-Token": kitchen}).json()
    assert mine.status_code == 200, mine.text
    assert other.status_code == 403
    assert [r["id"] for r in listed["rooms"]] == ["office"]
    assert nothing == {"rooms": []}
    pushed = [d for d in seen if d.get("type") == "guest_stay"]
    assert pushed and pushed[-1]["rooms"][0]["on"] is True


def test_home_assistant_reads_and_switches_it(admin_client, rooms) -> None:
    _on(admin_client)
    admin_client.put("/api/guest-stay/admin/rooms", json={"rooms": ["office"]})
    bearer = _token(admin_client)
    with without_session(admin_client) as ha:
        before = ha.get("/api/integration/v1/screens", headers=bearer).json()["guest_stay"]
        on = ha.post("/api/integration/v1/guest_stay", headers=bearer,
                     json={"room": "office", "on": True})
        after = ha.get("/api/integration/v1/screens", headers=bearer).json()["guest_stay"]
        unknown = ha.post("/api/integration/v1/guest_stay", headers=bearer,
                          json={"room": "kitchen", "on": True})
    assert before == [{"id": "office", "name": "Office", "on": False, "until": None}]
    assert on.status_code == 200, on.text
    assert after[0]["on"] is True
    assert unknown.status_code == 404


def test_by_voice(admin_client, rooms) -> None:
    _on(admin_client)
    admin_client.put("/api/guest-stay/admin/rooms", json={"rooms": ["office"]})
    bearer = _token(admin_client)

    def say(**body):
        with without_session(admin_client) as ha:
            answer = ha.post("/api/integration/v1/voice/action", headers=bearer,
                             json={"action": "guest_stay", **body})
        assert answer.status_code == 200, answer.text
        return answer.json()

    on = say(state="on", room="the office", text="guest mode on in the office")
    assert on["ok"] is True and "guest staying in the office until" in on["speech"]
    assert rooms._guest_stays.held_rooms() == {"office"}  # noqa: SLF001
    two = say(state="on", room="office", duration="two nights")
    assert two["ok"] is True
    off = say(state="off", room="office")
    assert off == {"handled": True, "ok": True,
                   "speech": "Okay, guest staying is off in the office."}
    assert say(state="on", room="kitchen")["speech"] == (
        "The kitchen doesn't have Guest staying. An admin can add it.")
    assert say(state="on", room="attic")["speech"] == "I couldn't find a room called attic."
    assert say(state="on")["speech"] == "Which room is the guest staying in?"
