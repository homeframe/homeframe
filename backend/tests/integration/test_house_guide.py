"""The house guide end to end: connecting Homedocs, what a TV is sent over its
socket (tv/ha_proxy.py `tv_guide`, `tv_guide_page`), and who may read it.
Homedocs is a stand-in (doubles/fake_homedocs.py)."""

from __future__ import annotations

import asyncio
import json
import time

import pytest

from homeframe.house_guide.client import HomedocsClient
from homeframe.house_guide.service import FRESH_SECONDS, guide_of
from homeframe.integrations.services import Homedocs
from homeframe.tv import ha_proxy, tv_api
from homeframe.tv import store as tv_store
from homeframe.tv.access import access_for
from tests.conftest import AdminClient, without_session
from tests.doubles.fake_homedocs import LINK, TOKEN, FakeHomedocs


@pytest.fixture(autouse=True)
def tv_data(tmp_path, monkeypatch):
    monkeypatch.setenv("HOMEFRAME_TV_DATA", str(tmp_path / "tv"))


@pytest.fixture
def clock() -> list[float]:
    return [1000.0]


@pytest.fixture
def fake(app, clock) -> FakeHomedocs:
    stand_in = FakeHomedocs()
    service = guide_of(app.state.ctx)
    service.client = HomedocsClient(transport=stand_in.transport())
    service._clock = lambda: clock[0]
    return stand_in


def connect(client: AdminClient, link: str = LINK):
    return client.put("/api/house-guide/config", json={"link": link})


def _ask(app, kind: str, **msg) -> dict:
    ha_proxy.bind(app.state.ctx)
    sent: list[dict] = []

    async def send(message: dict) -> None:
        sent.append(message)

    asyncio.run(ha_proxy.TvHaSession("den", send).handle_tv({"type": kind, "id": 7, **msg}))
    [answer] = sent
    assert answer["type"] == "tv_answer" and answer["id"] == 7
    return answer


def _assign(admin: AdminClient, profile: str) -> None:
    current = admin.get("/api/permissions").json()["config"]
    response = admin.put("/api/permissions", json={
        **current, "screens": {"tv:den": {"profile": profile}}})
    assert response.status_code == 200, response.text


def _access(app) -> dict:
    ctx = app.state.ctx
    return access_for(ctx.permissions, ctx, {"id": "den", "room": ""}, {})


def test_connecting_reads_the_folder_and_never_returns_the_link(admin_client, app, fake) -> None:
    assert admin_client.get("/api/house-guide/config").json() == {
        "configured": False, "base_url": "", "guests": False, "kids": False}
    assert _access(app)["guide"] is False
    saved = connect(admin_client)
    assert saved.status_code == 200, saved.text
    assert saved.json() == {
        "configured": True, "base_url": "http://homedocs.test:8098", "guests": False,
        "kids": False, "pages": 5}
    assert TOKEN not in saved.text
    assert TOKEN not in admin_client.get("/api/house-guide/config").text
    assert _access(app)["guide"] is True
    gone = admin_client.delete("/api/house-guide/config")
    assert gone.json() == {"configured": False, "base_url": "", "guests": False, "kids": False}
    assert _access(app)["guide"] is False
    assert _ask(app, "tv_guide")["ok"] is False


def test_a_link_that_does_not_work_never_saves(admin_client, fake) -> None:
    assert connect(admin_client, "http://homedocs.test:8098").status_code == 422
    fake.down = True
    down = connect(admin_client)
    assert down.status_code == 502 and "not answering" in down.json()["detail"]
    assert TOKEN not in down.text
    fake.down, fake.other = False, True
    assert "not as Homedocs" in connect(admin_client).json()["detail"]
    fake.other, fake.off = False, True
    assert "does not share that" in connect(admin_client).json()["detail"]
    assert admin_client.get("/api/house-guide/config").json()["configured"] is False


@pytest.mark.adversarial
def test_only_an_admin_connects_it(admin_client, fake) -> None:
    with without_session(admin_client) as anon:
        assert anon.get("/api/house-guide/config").status_code == 401
        assert anon.put("/api/house-guide/config", json={"link": LINK}).status_code in (401, 403)
        assert anon.put("/api/house-guide/options", json={"guests": True}).status_code in (
            401, 403)
        assert anon.delete("/api/house-guide/config").status_code in (401, 403)


def test_a_tv_reads_the_pages_and_one_page(admin_client, app, fake) -> None:
    connect(admin_client)
    answer = _ask(app, "tv_guide")
    assert answer["ok"] is True and answer["title"] == "Our house"
    assert [(p["title"], p["depth"]) for p in answer["pages"]] == [
        ("Our house", 0), ("Rooms", 0), ("Kitchen", 1), ("Heating", 0), ("Water leaks", 0)]
    page = _ask(app, "tv_guide_page", page="guide/rooms/kitchen.md")["page"]
    assert page == {
        "id": "guide/rooms/kitchen.md", "title": "Kitchen",
        "blocks": [{"kind": "text", "runs": [{"text": "The heating is by the door."}]}],
        "links": [{"page": "guide/heating.md", "label": "heating"}]}


@pytest.mark.adversarial
def test_a_page_the_link_does_not_share_is_never_asked_for(admin_client, app, fake) -> None:
    connect(admin_client)
    fake.pages["private/safe.md"] = "the code"
    for page in ("private/safe.md", "../private/safe.md", "", None, 5):
        answer = _ask(app, "tv_guide_page", page=page)
        assert answer["ok"] is False and "code\"" not in str(answer)
    assert not any(path.endswith("/doc") for path in fake.asked)


@pytest.mark.adversarial
@pytest.mark.parametrize("profile", ["guest", "kid"])
def test_a_guest_or_kid_tv_has_no_guide(admin_client, app, fake, profile) -> None:
    connect(admin_client)
    _assign(admin_client, profile)
    asked = len(fake.asked)
    assert _access(app)["guide"] is False
    assert _ask(app, "tv_guide")["code"] == "not_permitted"
    assert _ask(app, "tv_guide_page", page="guide/heating.md")["code"] == "not_permitted"
    assert len(fake.asked) == asked
    _assign(admin_client, "simple")
    assert _access(app)["guide"] is True
    assert _ask(app, "tv_guide")["ok"] is True


@pytest.mark.parametrize(("profile", "option", "other"), [
    ("guest", "guests", "kids"), ("kid", "kids", "guests")])
def test_the_house_may_let_a_guest_or_kid_tv_read_it(
    admin_client, app, fake, profile, option, other
) -> None:
    def allow(**options: bool):
        return admin_client.put("/api/house-guide/options", json=options)

    assert allow(**{option: True}).status_code == 409  # nothing connected yet
    connect(admin_client)
    _assign(admin_client, profile)
    allow(**{other: True})  # the other profile's choice is not this one's
    assert _access(app)["guide"] is False
    both = allow(**{option: True}).json()
    assert both["guests"] is True and both["kids"] is True
    assert _access(app)["guide"] is True
    assert _ask(app, "tv_guide")["ok"] is True
    assert _ask(app, "tv_guide_page", page="guide/heating.md")["ok"] is True
    # Turning it off takes the guide away at once, and leaves the other as it was.
    off = allow(**{option: False}).json()
    assert off[option] is False and off[other] is True
    assert _access(app)["guide"] is False
    assert _ask(app, "tv_guide")["code"] == "not_permitted"
    # Disconnecting forgets it.
    allow(**{option: True})
    admin_client.delete("/api/house-guide/config")
    assert connect(admin_client).json()[option] is False


@pytest.mark.adversarial
@pytest.mark.parametrize("link", [
    "http://homedocs.test:8098/s/other.signature", "http://elsewhere.test:8098/s/" + TOKEN])
def test_another_link_turns_guests_and_kids_off_again(
    admin_client, app, fake, monkeypatch, link
) -> None:
    connect(admin_client)
    admin_client.put("/api/house-guide/options", json={"guests": True, "kids": True})
    again = connect(admin_client).json()  # the same link
    assert again["guests"] is True and again["kids"] is True
    # A link that does not work changes nothing.
    fake.off = True
    assert connect(admin_client, link).status_code == 502
    fake.off = False
    assert admin_client.get("/api/house-guide/config").json()["guests"] is True
    monkeypatch.setattr("tests.doubles.fake_homedocs.TOKEN", link.rsplit("/", 1)[1])
    other = connect(admin_client, link).json()
    assert other["configured"] is True
    assert other["guests"] is False and other["kids"] is False
    _assign(admin_client, "guest")
    assert _access(app)["guide"] is False


@pytest.mark.adversarial
def test_a_redirect_is_not_followed(admin_client, fake) -> None:
    fake.moved = f"http://elsewhere.test/api/share/{TOKEN}"
    assert connect(admin_client).status_code == 502
    assert fake.hosts == ["homedocs.test"]


@pytest.mark.adversarial
def test_an_answer_over_1_mb_is_refused(admin_client, fake) -> None:
    fake.huge = True
    refused = connect(admin_client)
    assert refused.status_code == 502 and "too big" in refused.json()["detail"]


@pytest.mark.adversarial
def test_a_server_that_never_finishes_its_answer_is_given_up_on(
    admin_client, app, fake, clock, monkeypatch
) -> None:
    connect(admin_client)
    monkeypatch.setattr("homeframe.house_guide.client.TOTAL_TIMEOUT", 0.1)
    fake.slow = True
    clock[0] += FRESH_SECONDS + 1
    answer = _ask(app, "tv_guide_page", page="guide/heating.md")
    assert answer["ok"] is False and "in time" in answer["error"]


@pytest.mark.adversarial
def test_the_link_s_token_never_reaches_a_tv(
    admin_client, app, fake, clock, monkeypatch
) -> None:
    connect(admin_client)
    tv_store.x(
        "insert into tvs (id, room, name, token_hash, config, created) values (?,?,?,?,?,?)",
        "den", "den", "Den TV", "hash", json.dumps({}), time.time(),
    )
    ctx = app.state.ctx
    for part in ("permissions", "appearance", "screensavers"):
        monkeypatch.setattr(tv_api, part, getattr(ctx, part))
    [row] = tv_store.q("select * from tvs where id = ?", "den")
    pushed = asyncio.run(tv_api.bundle_for(row))
    assert pushed["access"]["guide"] is True
    answers = [_ask(app, "tv_guide"), _ask(app, "tv_guide_page", page="guide/heating.md")]
    assert all(a["ok"] for a in answers)
    fake.down = True
    clock[0] += FRESH_SECONDS + 1
    answers.append(_ask(app, "tv_guide_page", page="guide/water-leaks.md"))
    assert answers[-1]["ok"] is False
    for sent in (pushed, *answers):
        assert TOKEN not in json.dumps(sent) and "homedocs.test" not in json.dumps(sent)


def test_an_edit_shows_within_a_minute_and_a_read_page_outlives_homedocs(
    admin_client, app, fake, clock
) -> None:
    connect(admin_client)

    def text() -> str:
        return _ask(app, "tv_guide_page", page="guide/heating.md")["page"]["blocks"][0][
            "runs"][0]["text"]

    assert text() == "Leave it alone."
    asked = len(fake.asked)
    fake.pages["guide/heating.md"] = "Set it to 68."
    assert text() == "Leave it alone." and len(fake.asked) == asked
    clock[0] += FRESH_SECONDS + 1
    assert text() == "Set it to 68."
    # Homedocs stops: what was read is still there, and it is not asked on every press.
    fake.down = True
    clock[0] += FRESH_SECONDS + 1
    assert text() == "Set it to 68."
    asked = len(fake.asked)
    assert text() == "Set it to 68." and len(fake.asked) == asked
    unread = _ask(app, "tv_guide_page", page="guide/water-leaks.md")
    assert unread["ok"] is False and TOKEN not in str(unread)


def test_its_card_says_how_the_last_read_went(admin_client, app, fake, clock) -> None:
    ctx, card = app.state.ctx, Homedocs()
    assert card.set_up(ctx) is False
    connect(admin_client)
    assert card.set_up(ctx) is True and card.address(ctx) == "http://homedocs.test:8098"
    assert card.secrets(ctx) == (TOKEN,)
    assert asyncio.run(card.probe(ctx)).state == "ok"
    fake.off = True
    clock[0] += FRESH_SECONDS + 1
    assert asyncio.run(card.probe(ctx)).state == "problem"


def test_home_assistant_opens_a_page_of_it(app) -> None:
    from homeframe.automation.tv import TV_COMMANDS
    from homeframe.tv.tv_api import BRIDGE_COMMANDS

    assert "show_guide" in TV_COMMANDS and "show_guide" in BRIDGE_COMMANDS
