"""What a picked e-ink layout shows beyond the day's face (#398, eink/extras.py)."""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from homeframe.eink import extras
from homeframe.eink.data import Gathered
from homeframe.eink.face import Chore, Event, PersonChores, Photo, sample_face
from homeframe.eink.models import EinkDisplay
from homeframe.eink.refresh import Presence

NOW = datetime(2026, 10, 31, 12, 0)
TODAY = NOW.date()


def _display(**extra) -> EinkDisplay:
    return EinkDisplay(id="hall", name="Hall", protocol="trmnl", model="trmnl_og", width=800,
                       height=480, room_id="hall", **extra)


def test_the_week_is_seven_days_with_each_days_events() -> None:
    raw = [
        {"summary": "Later", "start": "2026-10-31T18:00:00", "end": "2026-10-31T19:00:00"},
        {"summary": "Swim", "start": "2026-10-31T15:30:00", "end": "2026-10-31T16:30:00"},
        {"summary": "swim ", "start": "2026-10-31T15:30:00", "end": "2026-10-31T16:30:00"},
        {"summary": "Over", "start": "2026-10-31T09:00:00", "end": "2026-10-31T10:00:00"},
        {"summary": "Holiday", "start": "2026-10-30", "end": "2026-11-02"},
        {"summary": "Party", "start": "2026-11-03T20:00:00", "end": "2026-11-04T00:00:00"},
        {"summary": "Night train", "start": "2026-11-05T22:00:00", "end": "2026-11-06T07:00:00"},
        {"summary": "Next week", "start": "2026-11-07", "end": "2026-11-08"},
        {"summary": "Broken", "start": None},
    ]
    week = extras.week_from(raw, NOW, hour12=True)
    assert [(d.name, d.number) for d in week] == [
        ("Sat", "31"), ("Sun", "1"), ("Mon", "2"), ("Tue", "3"), ("Wed", "4"), ("Thu", "5"),
        ("Fri", "6")]
    assert week[0].events == [Event("", "Holiday"), Event("3:30 pm", "Swim"),
                              Event("6 pm", "Later")]
    assert week[1].events == [Event("", "Holiday")]
    assert week[2].events == []
    # Ends at midnight: not on the day it ends.
    assert week[3].events == [Event("8 pm", "Party")] and week[4].events == []
    # Overnight: with its time on the day it starts, without one on the next.
    assert week[5].events == [Event("10 pm", "Night train")]
    assert week[6].events == [Event("", "Night train")]
    assert extras.week_from(raw, NOW, hour12=False)[0].events[1].when == "15:30"


def test_chores_by_person_and_the_ones_for_anyone_once() -> None:
    grab = {"id": "bins", "name": "Bins out", "state": "due", "open": True}
    offered = {"id": "x", "name": "Somebody else's", "state": "due", "from": "sam"}
    view = {"people": [
        {"name": "Alex", "away": False, "grabs": [grab, offered],
         "routines": [{"name": "Morning", "done": True}],
         "chores": [{"name": "Dishes", "state": "due"}]},
        {"name": "Sam", "away": True, "grabs": [grab], "routines": [],
         "chores": [{"name": "Beds", "state": "due"}]},
        {"name": "Robin", "away": False, "grabs": [grab], "routines": [], "chores": []},
    ]}
    assert extras.chores_from(view) == [
        PersonChores("Alex", [Chore("Dishes"), Chore("Morning", True)]),
        PersonChores("Anyone", [Chore("Bins out")]),
    ]
    assert extras.chores_from({"people": []}) == []


def test_dinners_from_tonight_on() -> None:
    entries = [
        {"date": "2026-10-31", "slot": "lunch", "title": "Soup"},
        {"date": "2026-10-31", "slot": "dinner", "title": "Lasagna"},
        {"date": "2026-11-01", "slot": "dinner", "title": "Roast"},
        {"date": "2026-11-03", "slot": "dinner", "title": "Tacos"},
        {"date": "2026-11-09", "slot": "dinner", "title": "Too far"},
    ]
    assert extras.dinners_from(entries, TODAY) == [
        Event("Tonight", "Lasagna"), Event("Tomorrow", "Roast"), Event("Tue", "Tacos")]


def test_one_photo_a_day_that_a_new_photo_does_not_change() -> None:
    refs = [f"u/{at}" for at in range(50)]
    first = extras.photos_of_the_day(refs, TODAY, "hall")
    assert sorted(first) == sorted(refs)
    assert extras.photos_of_the_day(list(reversed(refs)), TODAY, "hall") == first
    days = {extras.photos_of_the_day(refs, date(2026, 11, at), "hall")[0] for at in range(1, 15)}
    assert len(days) > 5


@pytest.mark.asyncio
async def test_a_display_on_the_usual_face_asks_for_nothing_more() -> None:
    gathered = Gathered(sample_face(NOW), Presence())
    # A context with nothing on it: any read would raise or change the face.
    assert await extras.fill(SimpleNamespace(), _display(), gathered, NOW) is gathered.face


@pytest.mark.asyncio
async def test_each_layout_gets_only_its_own(monkeypatch) -> None:
    async def chores(_ctx, _locale):
        return []

    async def dinners(_ctx, _today, _locale):
        return [Event("Tonight", "Soup")]

    async def photo(_ctx, _display, _day):
        return Photo("/a.webp")

    monkeypatch.setattr(extras, "chores_for", chores)
    monkeypatch.setattr(extras, "dinners_for", dinners)
    monkeypatch.setattr(extras, "photo_for", photo)
    monkeypatch.setattr(extras, "guest_in", lambda *_: False)
    from dataclasses import replace

    bare = replace(sample_face(NOW), week=[], chores=None, dinners=None, photo=None)
    gathered = Gathered(bare, Presence())
    week = await extras.fill(None, _display(layout="week"), gathered, NOW)
    assert len(week.week) == 7 and week.chores is None and week.photo is None
    family = await extras.fill(None, _display(layout="family"), gathered, NOW)
    assert family.chores == [] and family.dinners == [Event("Tonight", "Soup")]
    assert (await extras.fill(None, _display(layout="photo"), gathered, NOW)).photo
    low = _display(layout="glance", battery_percent=20, charging=False)
    assert (await extras.fill(None, low, gathered, NOW)).battery_low
    plugged = _display(layout="glance", battery_percent=20, charging=True)
    assert not (await extras.fill(None, plugged, gathered, NOW)).battery_low


def _permissions(**assigned):
    return SimpleNamespace(
        get=lambda: SimpleNamespace(screens={"panel:spare": SimpleNamespace(**assigned)}),
        screen_room=lambda _key: "hall",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("assigned", "guest"),
    [({"profile": "guest", "expires": None}, True),
     ({"profile": "guest", "expires": TODAY}, True),
     ({"profile": "guest", "expires": date(2026, 10, 30)}, False),
     ({"profile": "kid", "expires": None}, False)],
)
@pytest.mark.parametrize("layout", ["day", "week"])
async def test_a_guests_room_keeps_the_household_off_the_glass(assigned, guest: bool,
                                                               layout: str) -> None:
    ctx = SimpleNamespace(permissions=_permissions(**assigned))
    gathered = Gathered(sample_face(NOW), Presence())
    face = await extras.fill(ctx, _display(layout=layout), gathered, NOW)
    assert face.guest is guest
    if guest:
        assert not (face.events or face.week or face.chores or face.dinners or face.photo
                    or face.states or face.people or face.trip)
        assert face.weather and face.note


def test_a_guest_profile_that_cannot_be_read_counts_as_one() -> None:
    class Broken:
        def get(self):
            raise RuntimeError("store")

    assert extras.guest_in(SimpleNamespace(permissions=Broken()), "hall", TODAY)
    assert not extras.guest_in(SimpleNamespace(permissions=Broken()), None, TODAY)


@pytest.mark.asyncio
async def test_a_source_that_fails_is_left_off() -> None:
    nothing = SimpleNamespace()
    assert await extras.chores_for(nothing, "en-US") is None
    assert await extras.dinners_for(nothing, TODAY, "en-US") is None
    assert await extras.photo_for(nothing, _display(layout="photo"), TODAY) is None
