"""Photos on a Samsung Frame TV (#398), from the admin to a pretend TV: paired
with its own Allow, one photo at a time at the TV's size, everything the
household has on it kept, and nothing done to a TV that is off, being watched
or not the one that was added."""

from __future__ import annotations

import io
import time
from collections.abc import Iterator

import pytest
from PIL import Image

from homeframe.art_tv import client as art_client
from homeframe.art_tv import service as art_service
from homeframe.art_tv.model import store_of, token_key
from tests.conftest import AdminClient, without_session
from tests.doubles.fake_frame_tv import TOKEN, FakeFrameTv, threaded_frame_tv

HOST = "10.0.0.40"
THEIRS = {"MY_F0001", "SAM-F0206"}


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(art_client, "TLS_SOCKET_DELAY", 0.0)
    monkeypatch.setattr(art_client, "REPLY_TIMEOUT", 0.5)
    monkeypatch.setattr(art_client, "ADDED_TIMEOUT", 0.5)
    monkeypatch.setattr(art_client, "PAIR_TIMEOUT", 1.0)
    monkeypatch.setattr(art_service, "SETTLE_SECONDS", 0.01)


@pytest.fixture
def tv(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeFrameTv]:
    with threaded_frame_tv(knows=set()) as fake:
        monkeypatch.setattr(art_service, "connect", fake.client)
        yield fake


@pytest.fixture
def admin(admin_client: AdminClient, app, monkeypatch: pytest.MonkeyPatch) -> AdminClient:
    # The clock is driven by hand: saving a TV would otherwise start a change
    # on the app's own loop beside the one a test asks for.
    monkeypatch.setattr(art_service.art_tvs_of(app.state.ctx), "poke", lambda _tv="": None)
    return admin_client


def _album(admin: AdminClient, colors: list[str], size: tuple[int, int] = (1600, 900)) -> str:
    album = admin.post("/api/tv-hub/albums", json={"name": "Trips"}).json()["id"]
    for color in colors:
        data = io.BytesIO()
        Image.new("RGB", size, color).save(data, "JPEG")
        sent = admin.post(f"/api/tv-hub/albums/{album}/images",
                          files=[("files", (f"{color}.jpg", data.getvalue(), "image/jpeg"))])
        assert sent.status_code == 200, sent.text
    return album


def _add(admin: AdminClient, albums: list[str], **extra) -> dict:
    added = admin.post("/api/art-tvs", json={"host": HOST})
    assert added.status_code == 200, added.text
    row = added.json()["tvs"][0]
    return _save(admin, row, on=True, albums=albums, **extra)


def _save(admin: AdminClient, row: dict, **extra) -> dict:
    body = {k: row[k] for k in ("name", "on", "every", "room_id", "albums", "leave_out",
                                "rules", "trust_standby")}
    saved = admin.put(f"/api/art-tvs/{row['id']}", json={**body, **extra})
    assert saved.status_code == 200, saved.text
    return saved.json()["tvs"][0]


def _change(admin: AdminClient, row: dict) -> str:
    said = admin.post(f"/api/art-tvs/{row['id']}/change")
    assert said.status_code == 200, said.text
    return said.json()["outcome"]


def _ours(tv: FakeFrameTv) -> set[str]:
    return set(tv.pictures) - THEIRS


def test_off_until_a_tv_is_added_and_the_token_is_never_told(admin, app, tv) -> None:
    assert admin.get("/api/art-tvs").json() == {"feature_on": False, "tvs": [], "rooms": []}
    added = admin.post("/api/art-tvs", json={"host": HOST})
    view = added.json()
    assert view["feature_on"] is True
    row = view["tvs"][0]
    assert (row["paired"], row["on"], row["year"]) == (True, False, 2022)
    assert TOKEN not in added.text and TOKEN not in admin.get("/api/art-tvs").text
    ctx = app.state.ctx
    assert ctx.secrets.get(token_key(row["id"])) == TOKEN
    assert TOKEN not in str(store_of(ctx).tvs())
    assert tv.prompts == 1 and tv.keys == []
    assert admin.post("/api/art-tvs", json={"host": HOST}).json()["detail"]["code"] == "known"


@pytest.mark.parametrize("host", [
    "8.8.8.8", "127.0.0.1", "169.254.169.254", "tv.local", "10.0.0.40:8002",
    "http://10.0.0.40", "224.0.0.1", "0.0.0.0", "::1",
])
def test_only_an_address_on_a_home_network(admin, tv, host: str) -> None:
    refused = admin.post("/api/art-tvs", json={"host": host})
    assert refused.status_code == 422
    assert refused.json()["detail"]["code"] == "address"
    assert tv.channels == []


def test_only_an_admin(admin, tv) -> None:
    with without_session(admin) as nobody:
        assert nobody.get("/api/art-tvs").status_code in (401, 403)


def test_a_tv_that_is_off_is_not_asked_to_pair(admin, tv) -> None:
    tv.power = "standby"
    assert admin.post("/api/art-tvs", json={"host": HOST}).json()["detail"]["code"] == "standby"
    tv.power, tv.answer = "on", "deny"
    assert admin.post("/api/art-tvs", json={"host": HOST}).json()["detail"]["code"] == "not_paired"
    assert admin.get("/api/art-tvs").json()["tvs"] == []


def test_a_photo_a_day_at_the_tvs_size_and_the_households_pictures_kept(
    admin, app, tv, monkeypatch
) -> None:
    row = _add(admin, [_album(admin, ["red", "green", "blue"])])
    seen = []
    # A day apart, as on a wall. Within one second, the date of a picture that
    # was already taken off the TV may be used again.
    start = time.time()
    for day in range(3):
        monkeypatch.setattr(art_service.art_tvs_of(app.state.ctx), "_clock",
                            lambda at=start + day * 86400: at)
        assert _change(admin, row) == "changed"
        assert len(_ours(tv)) == 1, "the last one is taken off once the new one shows"
        assert tv.showing in _ours(tv)
        picture = Image.open(io.BytesIO(tv.files[tv.showing]))
        assert (picture.format, picture.size) == ("JPEG", (3840, 2160))
        assert not picture.getexif()
        seen.append(picture.getpixel((1900, 1000)))
    assert len({max(range(3), key=color.__getitem__) for color in seen}) == 3, "no repeats"
    assert len(set(tv.sent_dates)) == 3, "each known by a date of its own"
    assert set(tv.pictures) >= THEIRS
    # And at the end, the TV as it was.
    gone = admin.delete(f"/api/art-tvs/{row['id']}").json()
    assert (gone["left"], gone["tvs"]) == (0, [])
    assert set(tv.pictures) == THEIRS and tv.showing == "SAM-F0206"
    assert tv.keys == []


def test_a_tall_photo_is_shown_whole(admin, tv) -> None:
    row = _add(admin, [_album(admin, ["white"], size=(900, 1600))])
    assert _change(admin, row) == "changed"
    picture = Image.open(io.BytesIO(tv.files[tv.showing])).convert("L")
    assert picture.size == (3840, 2160)
    assert picture.getpixel((1920, 5)) > 245 and picture.getpixel((1920, 2154)) > 245
    assert picture.getpixel((100, 1000)) < 200, "a dimmed fill beside it"


@pytest.mark.parametrize(("state", "outcome"), [
    ({"art_on": False}, "watching"),
    ({"power": "standby"}, "off"),
    ({"slideshow": "180"}, "slideshow"),
    ({"rotation": 2}, "upright"),
    ({"device_id": "uuid:another-tv"}, "other_tv"),
])
def test_left_alone(admin, tv, state: dict, outcome: str) -> None:
    row = _add(admin, [_album(admin, ["red"])])
    for name, value in state.items():
        setattr(tv, name, value)
    tv.asked.clear()
    tv.channels.clear()
    assert _change(admin, row) == outcome
    assert not {"send_image", "select_image", "delete_image_list"} & set(tv.asked)
    assert set(tv.pictures) == THEIRS and tv.showing == "SAM-F0206"
    if outcome in ("off", "other_tv"):
        assert tv.channels == [], "its art service is not even asked"


def test_a_2025_frame_on_standby_is_left_alone_until_an_admin_says_so(admin, tv) -> None:
    tv.year = 2025
    row = _add(admin, [_album(admin, ["red"])])
    assert row["standby_in_art"] is True
    tv.power = "standby"
    assert _change(admin, row) == "unsure"
    assert _ours(tv) == set()
    _save(admin, row, trust_standby=True)
    assert _change(admin, row) == "changed"


def test_somebody_sitting_down_to_watch_is_not_interrupted(admin, tv) -> None:
    row = _add(admin, [_album(admin, ["red"])])
    tv.watched_after_upload = True
    assert _change(admin, row) == "watching"
    assert "select_image" not in tv.asked
    # The photo is there already: back in Art Mode, it is used, not sent again.
    tv.watched_after_upload, tv.art_on = False, True
    assert _change(admin, row) == "changed"
    assert tv.asked.count("send_image") == 1
    assert len(_ours(tv)) == 1


def test_a_tv_that_leaves_art_mode_is_stopped_on(admin, app, tv) -> None:
    row = _add(admin, [_album(admin, ["red", "blue"])])
    tv.leaves_art_on_select = True
    assert _change(admin, row) == "left_art"
    status = admin.get("/api/art-tvs").json()["tvs"][0]["status"]
    assert status["stopped"] == "left_art"
    store = store_of(app.state.ctx)
    assert not art_service.is_due(store.get(row["id"]), store.state(row["id"]),
                                  time.time() + 90 * 86400), "nor next month"
    tv.leaves_art_on_select, tv.art_on = False, True
    assert _change(admin, row) == "changed", "a person's Change now starts it again"


def test_a_tv_that_forgot_homeframe_is_not_asked_again(admin, tv) -> None:
    row = _add(admin, [_album(admin, ["red"])])
    tv.knows.clear()
    assert _change(admin, row) == "not_paired"
    assert tv.prompts == 1
    again = admin.post(f"/api/art-tvs/{row['id']}/pair")
    assert again.status_code == 200
    assert tv.prompts == 2
    assert _change(admin, row) == "changed"


def test_a_late_or_unsaid_arrival_is_still_known_as_ours(admin, tv) -> None:
    row = _add(admin, [_album(admin, ["red", "blue"])])
    tv.late_arrival = True
    assert _change(admin, row) == "no_answer"
    assert admin.get("/api/art-tvs").json()["tvs"][0]["status"]["pictures"] == 1
    tv.late_arrival = False
    tv.arrive_late()
    assert _change(admin, row) == "changed"
    assert len(_ours(tv)) == 1, "used, not left behind"


def test_an_id_the_household_got_since_is_not_ours(admin, tv) -> None:
    row = _add(admin, [_album(admin, ["red", "blue"])])
    assert _change(admin, row) == "changed"
    ours = tv.showing
    # The TV was reset and the same id is now a picture of the household's.
    tv.pictures[ours] = {"category_id": "MY-C0002", "image_date": "2026:12:24 18:00:00"}
    assert _change(admin, row) == "changed"
    assert ours in tv.pictures and tv.showing != ours


def test_pictures_that_cannot_be_known_or_deleted_do_not_pile_up(admin, tv) -> None:
    row = _add(admin, [_album(admin, ["red", "blue"])])
    tv.keeps_no_dates = True
    outcomes = [_change(admin, row) for _ in range(art_service.OURS_MOST + 1)]
    assert outcomes[-1] == "cannot_delete"
    assert len(_ours(tv)) == art_service.OURS_MOST
    assert set(tv.pictures) >= THEIRS


def test_the_clock_changes_it_when_due_and_only_with_the_feature_on(admin, app, tv) -> None:
    import anyio

    ctx = app.state.ctx
    row = _add(admin, [_album(admin, ["red", "blue"])], every=3)
    now = [time.time()]
    service = art_service.ArtTvService(ctx, clock=lambda: now[0])

    def tick() -> float:
        return anyio.run(service.tick)

    assert tick() == art_service.TICK_MAX
    first = tv.showing
    assert first in _ours(tv)
    now[0] += 2 * 3600
    tick()
    assert tv.showing == first
    now[0] += 3601
    tv.art_on = False
    assert tick() == pytest.approx(art_service.RETRY_SECONDS, abs=5)
    asked = len(tv.asked)
    now[0] += 60
    tick()
    assert len(tv.asked) == asked, "not asked again at once"
    tv.art_on = True
    now[0] += art_service.RETRY_SECONDS
    tick()
    assert tv.showing not in (first, "SAM-F0206")

    from homeframe.features.gates import switch_on_use

    switch_on_use(ctx, "frame_tv_art", False)
    now[0] += 86400
    asked = len(tv.channels)
    assert tick() == art_service.TICK_MAX
    assert len(tv.channels) == asked
    assert admin.post(f"/api/art-tvs/{row['id']}/change").json()["detail"]["code"] == "off"


def test_an_album_a_frame_tv_shows_cannot_be_deleted(admin, tv) -> None:
    album = _album(admin, ["red"])
    _add(admin, [album])
    refused = admin.delete(f"/api/tv-hub/albums/{album}")
    assert refused.status_code == 409
    assert 'Hall "Frame"' in refused.json()["detail"]


def test_an_empty_album_leaves_the_tv_as_it_is(admin, tv) -> None:
    album = admin.post("/api/tv-hub/albums", json={"name": "Empty"}).json()["id"]
    row = _add(admin, [album])
    assert _change(admin, row) == "no_photos"
    assert set(tv.pictures) == THEIRS
