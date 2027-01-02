"""Home or away from someone's own phone (#400, panels/phone_where.py).

Pinned down here: off until that person's own phone turns it on; only the word
home or away is taken, only from that phone; one source per person, Home
Assistant first; turning it off, or the phone going, deletes what is held; and
what a phone says never opens, unlocks, disarms or stands in for a PIN.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from homeframe.panels import phone_where
from tests.conftest import AdminClient, without_session
from tests.doubles.mock_ha import MockHA
from tests.integration.test_personal_app import PASSWORD, _board, _pair, _sam
from tests.integration.test_personal_favorites import (  # noqa: F401 - fixtures
    _calls,
    _pin,
    _press,
    ha,
    phone,
)

URL = "/api/agent/personal/where"


def _phone(admin: AdminClient, panel_id: str, user_id: str) -> dict[str, str]:
    paired = _pair(admin, "personal", {
        "id": panel_id, "name": panel_id, "use": "personal", "user_id": user_id})
    return {"X-Panel-Token": paired["delivered"]["token"]}


def _alex(admin: AdminClient) -> None:
    """Somebody of a house without Home Assistant: no `person.*` at all."""
    made = admin.post("/api/users", json={
        "id": "alex", "name": "Alex", "password": PASSWORD, "dashboard_id": "sams-phone"})
    assert made.status_code == 201, made.text


@pytest.fixture
def phones(admin_client: AdminClient) -> tuple[dict[str, str], dict[str, str]]:
    """Sam's and Alex's own phones, in a house with no Home Assistant."""
    _sam(admin_client)
    _alex(admin_client)
    return _phone(admin_client, "sams-phone", "sam"), _phone(admin_client, "alexs-phone", "alex")


def _say(raw: Any, headers: dict[str, str], **body: Any) -> Any:
    return raw.post(URL, headers=headers, json=body)


def _held(app: Any) -> list[dict[str, Any]]:
    return phone_where._store(app.state.ctx).list_all()


def test_it_is_off_until_that_phone_turns_it_on_and_off_deletes_it(
    admin_client: AdminClient, app, phones
) -> None:
    sam, _ = phones
    with without_session(admin_client) as raw:
        assert raw.get(URL, headers=sam).json() == {"on": False, "state": None, "by": None}
        # A word from a phone it was never turned on for is not kept.
        assert _say(raw, sam, state="home").json()["on"] is False
        assert _held(app) == []
        assert _say(raw, sam, on=True).json() == {"on": True, "state": None, "by": "phone"}
        assert _say(raw, sam, state="away").json()["state"] == "away"
        assert raw.get("/api/agent/personal", headers=sam).json()["where"] == {
            "on": True, "state": "away", "by": "phone"}
        assert _say(raw, sam, on=False).json() == {"on": False, "state": None, "by": None}
    assert _held(app) == []


def test_only_the_word_is_taken_and_only_the_last_one_is_kept(
    admin_client: AdminClient, app, phones
) -> None:
    sam, _ = phones
    with without_session(admin_client) as raw:
        _say(raw, sam, on=True)
        for body in ({"state": "home", "latitude": 1.5, "longitude": 2.5},
                     {"state": "home", "distance": 20}, {"state": "home", "user_id": "alex"},
                     {"state": "school"}, {"on": True, "home": [1.5, 2.5]}):
            assert _say(raw, sam, **body).status_code == 422, body
        for state in ("home", "away", "home"):
            _say(raw, sam, state=state)
    (record,) = _held(app)
    assert {k: v for k, v in record.items() if k not in ("id", "schema_version", "revision")} == {
        "panel_id": "sams-phone", "state": "home"}
    # That it was turned on is in the activity log; where they are never is.
    entries = [e for e in admin_client.get("/api/audit?limit=200").json()["entries"]
               if e.get("target") == "sams-phone" and "where" in str(e)]
    assert [(e["action"], e["detail"]) for e in entries] == [("panel.where", {"on": True})]


def test_nobody_says_it_for_somebody_else(admin_client: AdminClient, app, phones) -> None:
    sam, alex = phones
    # An admin's session, or any browser's, is not a person's own phone.
    assert admin_client.post(URL, json={"on": True, "state": "home"}).status_code == 401
    with without_session(admin_client) as raw:
        assert _say(raw, {}, on=True).status_code == 401
        assert _say(raw, {"X-Panel-Token": "made-up"}, on=True).status_code == 401
        _say(raw, sam, on=True, state="away")
        _say(raw, alex, state="home")
        _say(raw, alex, on=False)
    assert [(r["panel_id"], r["state"]) for r in _held(app)] == [("sams-phone", "away")]


def test_a_second_phone_takes_over_and_the_first_is_told_to_stop(
    admin_client: AdminClient, app, phones
) -> None:
    sam, _ = phones
    ipad = _phone(admin_client, "sams-ipad", "sam")
    with without_session(admin_client) as raw:
        _say(raw, sam, on=True, state="away")
        _say(raw, ipad, on=True, state="home")
        assert _say(raw, sam, state="away").json()["on"] is False
        _say(raw, sam, on=False)
        assert raw.get(URL, headers=ipad).json() == {"on": True, "state": "home", "by": "phone"}
    assert len(_held(app)) == 1


@pytest.mark.parametrize("how", ["room", "other", "deleted", "account", "own_switch"])
def test_what_is_held_goes_with_the_phone(admin_client: AdminClient, app, phones, how: str) -> None:
    sam, _ = phones
    with without_session(admin_client) as raw:
        _say(raw, sam, on=True, state="home")
        if how == "own_switch":
            assert raw.post("/api/agent/use", headers=sam, json={"use": "room"}).status_code == 200
    if how == "room":
        admin_client.patch("/api/panels/sams-phone", json={"use": "room"})
    elif how == "other":
        admin_client.patch("/api/panels/sams-phone", json={"user_id": "alex"})
    elif how == "deleted":
        admin_client.delete("/api/panels/sams-phone")
    elif how == "account":
        assert admin_client.delete("/api/users/sam").status_code == 200
    assert _held(app) == []


def test_a_house_without_home_assistant_knows_who_is_home(
    admin_client: AdminClient, app, phones
) -> None:
    sam, alex = phones
    with without_session(admin_client) as raw:
        _say(raw, sam, on=True, state="home")
        _say(raw, alex, on=True, state="away")
        told = raw.get("/api/agent/personal?widgets=household", headers=sam).json()["household"]
        assert (told["home"], told["away"]) == (["Sam"], ["Alex"])
        # Their names and the word, and nothing more.
        assert raw.get("/api/app/layout", headers=sam).json()["house"] == [
            {"name": "Alex", "where": "away"}, {"name": "Sam", "where": "home", "me": True}]


def test_nobodys_home_is_not_said_while_somebody_is_not_known(
    admin_client: AdminClient, app, phones
) -> None:
    sam, alex = phones
    with without_session(admin_client) as raw:
        ask = "/api/agent/personal?widgets=household"
        assert raw.get(ask, headers=sam).json()["household"]["unsure"] is True
        _say(raw, sam, on=True, state="away")
        told = raw.get(ask, headers=sam).json()["household"]
        assert (told["home"], told["away"], told["unsure"]) == ([], ["Sam"], True)
        assert raw.get("/api/app/layout", headers=sam).json()["unsure"] is True
        _say(raw, alex, on=True, state="away")
    # The admin of these tests is somebody too; with them known, everybody is.
    ctx = app.state.ctx
    assert phone_where.unsure(ctx, lambda _id: None) is True
    for user_id in set(ctx.users.list_ids()) - {"sam", "alex"}:
        admin_client.patch(f"/api/users/{user_id}", json={"person_entity_id": "person.admin"})
    assert phone_where.unsure(ctx, lambda _id: {"state": "not_home"}) is False


def test_a_phone_that_only_says_it_has_checked_in(admin_client: AdminClient, app, phones) -> None:
    """iOS starts the app for a crossing alone, with no check beside it."""
    sam, _ = phones
    ctx = app.state.ctx
    with without_session(admin_client) as raw:
        _say(raw, sam, on=True)
        ctx.panels.save(ctx.panels.get("sams-phone").model_copy(update={
            "personal_last_seen": (datetime.now(UTC) - timedelta(days=2)).isoformat()}))
        _say(raw, sam, state="home")
    assert phone_where.said(ctx, ctx.users.get("sam")) == "home"


def test_the_app_opens_on_the_tab_for_where_they_are(
    admin_client: AdminClient, app, phones
) -> None:
    sam, _ = phones
    with without_session(admin_client) as raw:
        assert raw.get("/api/app/layout", headers=sam).json()["where"] is None
        _say(raw, sam, on=True, state="away")
        assert raw.get("/api/app/layout", headers=sam).json()["where"] == "away"


def test_a_phone_gone_quiet_is_not_known_to_be_anywhere(
    admin_client: AdminClient, app, phones, monkeypatch
) -> None:
    sam, _ = phones
    ctx = app.state.ctx
    with without_session(admin_client) as raw:
        raw.get("/api/agent/personal", headers=sam)
        _say(raw, sam, on=True, state="home")
    user = ctx.users.get("sam")

    def quiet_for(hours: float) -> None:
        seen = (datetime.now(UTC) - timedelta(hours=hours)).isoformat()
        ctx.panels.save(ctx.panels.get("sams-phone").model_copy(
            update={"personal_last_seen": seen}))

    quiet_for(1)
    assert phone_where.said(ctx, user) == "home"
    quiet_for(3)
    # No address away from home: it could not have said that it left.
    assert phone_where.said(ctx, user) is None
    monkeypatch.setattr(ctx.settings, "allowed_hosts", "testserver,home.example.com")
    assert phone_where.said(ctx, user) == "home"
    quiet_for(13)
    assert phone_where.said(ctx, user) is None


def test_a_guest_is_not_told_who_is_home_by_phone(
    admin_client: AdminClient, app, phones
) -> None:
    sam, alex = phones
    with without_session(admin_client) as raw:
        _say(raw, alex, on=True, state="home")
        ask = "/api/agent/personal?widgets=household"
        assert raw.get(ask, headers=sam).json()["household"]["home"] == ["Alex"]
    current = admin_client.get("/api/permissions").json()["config"]
    assert admin_client.put("/api/permissions", json={
        **current, "people": {"person_sam": {"profile": "guest"}}}).status_code == 200
    with without_session(admin_client) as raw:
        assert raw.get(ask, headers=sam).json()["household"]["home"] == []
        assert raw.get("/api/app/layout", headers=sam).json()["house"] == []


def test_home_assistants_own_report_is_the_only_one(
    admin_client: AdminClient, app, phone: dict[str, str], ha: MockHA  # noqa: F811
) -> None:
    ctx = app.state.ctx
    with without_session(admin_client) as raw:
        # Home Assistant has the person and nothing that says where they are.
        ha.state.states["person.sam"] = {"entity_id": "person.sam", "state": "unknown",
                                         "attributes": {"friendly_name": "Sam"}}
        ctx._quick_states = None
        assert _say(raw, phone, on=True, state="home").json()["on"] is True
        told = raw.get("/api/agent/personal?widgets=household", headers=phone).json()["household"]
        assert (told["home"], told["away"]) == (["Sam"], ["Alex"]), "said once, by the phone"
        # Its app reports them from now on: the phone is told to stop, and nothing stays.
        ha.state.states["person.sam"]["state"] = "not_home"
        ctx._quick_states = None
        answer = raw.get("/api/agent/personal?widgets=household", headers=phone).json()
        assert answer["where"] == {"on": False, "state": None, "by": "home_assistant"}
        assert answer["household"]["away"] == ["Alex", "Sam"]
        assert _held(app) == []
        refused = _say(raw, phone, on=True)
        assert refused.status_code == 409 and "Home Assistant" in refused.json()["detail"]


def test_it_never_opens_unlocks_disarms_or_skips_a_pin(
    admin_client: AdminClient, app, phone: dict[str, str], ha: MockHA  # noqa: F811
) -> None:
    ctx = app.state.ctx
    _board(admin_client, "sams-away")
    assert admin_client.patch("/api/users/sam", json={
        "away_dashboard_id": "sams-away"}).status_code == 200
    # Nothing but the phone says where Sam is.
    ha.state.states["person.sam"] = {"entity_id": "person.sam", "state": "unknown",
                                     "attributes": {}}
    ctx._quick_states = None
    heard: list[Any] = []
    ctx.states.listen(heard.append)
    with without_session(admin_client) as raw:
        _pin(raw, phone, ["switch.heater", "switch.garage_opener", "light.kitchen"])
        before = ctx.presence.choose_for_panel(ctx.panels.get("sams-iphone"))
        guarded = {"switch.heater": None, "switch.garage_opener": None, "lock.front": None}
        for entity_id in guarded:
            guarded[entity_id] = _press(raw, phone, entity_id).json()
        entity = ctx.states.get("person.sam")
        ha.service_calls.clear()
        for state in ("home", "away", "home"):
            assert _say(raw, phone, on=True, state=state).json()["state"] == state
            # The same board, with the same guards: a phone's word grants nothing.
            assert ctx.presence.choose_for_panel(ctx.panels.get("sams-iphone")) == before
            for entity_id, said in guarded.items():
                refused = _press(raw, phone, entity_id)
                assert refused.status_code == 422 and refused.json() == said, entity_id
    # Nothing was done to the house, and nothing it could act on was told.
    assert _calls(ha) == []
    assert ctx.states.get("person.sam") == entity
    assert not any((changes.get("person.sam") or {}).get("state") in ("home", "not_home", "away")
                   for changes in heard)


def test_nothing_that_acts_on_the_house_reads_it() -> None:
    """Who reads the module at all: the routes, the app's layout, the household
    widget and the clean-up. A rule, an alert, a permission or the service
    funnel reading it would be a way to act on a phone's word."""
    root = Path(phone_where.__file__).resolve().parents[1]
    readers = {
        str(path.relative_to(root)) for path in root.rglob("*.py")
        if "phone_where" in path.read_text(encoding="utf-8")
    }
    assert readers == {"api/agent.py", "api/app_layout.py", "api/backup_more.py",
                       "panels/phone_where.py", "panels/quick.py", "panels/registry.py"}
