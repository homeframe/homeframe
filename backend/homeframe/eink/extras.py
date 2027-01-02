"""What a picked layout shows beyond the day's face (#398, eink/layouts.py):

  week      the calendar events already read, sorted into seven days
  chores    the chores page's list for today, each person's (chores/service.py)
  dinners   the meal plan's week (Mealie, or Homeframe's own)
  photo     one photo a day from the photos its room's screens show
            (core/frames.py `photo_plan`), people left out as there

Only for the display's own picture and only what its layout draws, so a
display on the usual layout costs nothing more. Each can fail on its own and
the picture is drawn without it, as in eink/data.py.

A Guest profile on a screen in the display's room (permissions/, #142) is a
guest's room: the picked layouts then show the day, the weather and the notes,
and nothing of the household's: no calendar, chores, meals, photos or doors.
"""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import replace
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from homeframe.core.logging import get_logger
from homeframe.eink.data import Gathered, _day_word, _parse_start
from homeframe.eink.face import Chore, Day, Event, Face, PersonChores, Photo, clock
from homeframe.eink.models import EinkDisplay
from homeframe.eink.words import digits, short_day, word

log = get_logger(__name__)

DAYS = 7
#: A display waits for its picture: a photo that takes longer is for next time.
PHOTO_TIMEOUT = 8.0
#: How many photos are tried when one will not open.
PHOTO_TRIES = 3


def week_from(raw: list[dict], now: datetime, hour12: bool, locale: str = "en-US") -> list[Day]:
    """Today and the six days after it with their events: all-day ones first,
    then by the clock. One over several days is on each of them; what is over
    today is left off, and the same event on two calendars is one (#81)."""
    today = now.date()
    last = today + timedelta(days=DAYS - 1)
    rows: dict[date, list[tuple[datetime | None, Event]]] = {
        today + timedelta(days=at): [] for at in range(DAYS)
    }
    seen: set[tuple] = set()
    for event in raw:
        title = str(event.get("summary") or "").strip() or word(locale, "busy")
        moment, day = _parse_start(event.get("start"))
        end_moment, end_day = _parse_start(event.get("end"))
        same = (title.casefold(), moment or day, end_moment or end_day)
        if same in seen:
            continue
        seen.add(same)
        if moment is not None:
            over = end_moment or moment + timedelta(hours=1)
            if over <= now:
                continue
            first = moment.date()
            # One that ends at midnight is not on the day it ends.
            until = max(first, (over - timedelta(seconds=1)).date())
        elif day is not None:
            first, until = day, max(day, (end_day or day + timedelta(days=1)) - timedelta(days=1))
        else:
            continue
        at = max(first, today)
        while at <= min(until, last):
            starts = moment if moment is not None and at == first else None
            when = clock(starts, hour12, locale) if starts is not None else ""
            rows[at].append((starts, Event(when, title)))
            at += timedelta(days=1)
    return [
        Day(
            short_day(datetime.combine(day, datetime.min.time()), locale),
            digits(str(day.day), locale),
            [e for _, e in sorted(events, key=lambda row: (row[0] is not None,
                                                           row[0] or datetime.min))],
        )
        for day, events in rows.items()
    ]


def chores_from(view: dict[str, Any], locale: str = "en-US") -> list[PersonChores]:
    """The chores page's day as the board lists it: each person's chores and
    routines, then the ones for anyone. Somebody away, or with none, is left off."""
    out: list[PersonChores] = []
    anyone: dict[str, Chore] = {}
    for person in view.get("people") or []:
        for row in person.get("grabs") or []:
            if row.get("open"):
                anyone.setdefault(str(row["id"]), Chore(row["name"], row.get("state") == "done"))
        if person.get("away"):
            continue
        chores = [Chore(r["name"], bool(r.get("done"))) for r in person.get("routines") or []]
        chores += [Chore(c["name"], c.get("state") == "done") for c in person.get("chores") or []]
        if chores:
            # What is left first: a short panel shows the top of the list.
            out.append(PersonChores(str(person.get("name") or ""),
                                    sorted(chores, key=lambda chore: chore.done)))
    if anyone:
        out.append(PersonChores(word(locale, "eink_anyone"), list(anyone.values())))
    return out


async def chores_for(ctx, locale: str) -> list[PersonChores] | None:
    """Today's chores, or None for a house that does not use them."""
    try:
        from homeframe.chores.service import chores_of
        from homeframe.features.gates import feature_on

        if not feature_on(ctx, "chores"):
            return None
        return chores_from(await asyncio.to_thread(chores_of(ctx).today), locale)
    except Exception as exc:  # noqa: BLE001 - a board without the chores is still a board
        log.info("eink_chores_unread", error=str(exc))
        return None


def dinners_from(entries: list[dict], today: date, locale: str = "en-US") -> list[Event]:
    """The planned dinners from today on: "Tonight", "Tomorrow", then the day."""
    from homeframe.mealie.mealplan import dinner_on

    out = []
    for at in range(DAYS):
        day = today + timedelta(days=at)
        dish = str((dinner_on(entries, day) or {}).get("title") or "").strip()
        if dish:
            out.append(Event(word(locale, "eink_tonight") if at == 0
                             else _day_word(day, today, locale), dish))
    return out


async def dinners_for(ctx, today: date, locale: str) -> list[Event] | None:
    """The week's dinners, or None for a house with no meal plan."""
    from homeframe.eink.data import HA_TIMEOUT

    try:
        from homeframe.features.gates import feature_on
        from homeframe.mealie import home_plan
        from homeframe.mealie.mealplan import entries_of

        last = today + timedelta(days=DAYS - 1)
        if home_plan.in_use(ctx):
            return dinners_from(home_plan.plan_of(ctx).entries(today, last), today, locale)
        if not ctx.mealie_config.is_configured or not feature_on(ctx, "meal_plan"):
            return None
        body = await asyncio.wait_for(
            ctx.mealie.mealplans(today.isoformat(), last.isoformat()), HA_TIMEOUT
        )
        return dinners_from(entries_of(body), today, locale)
    except Exception as exc:  # noqa: BLE001 - a board without the meals is still a board
        log.info("eink_dinners_unread", error=str(exc))
        return None


def photos_of_the_day(refs: list[str], day: date, salt: str = "") -> list[str]:
    """`refs` in the day's order: the same all day, on every wake, whatever
    photos are added meanwhile to the end of an album; another first tomorrow."""
    return sorted(dict.fromkeys(refs), key=lambda ref: hashlib.sha256(
        f"{day.isoformat()}|{salt}|{ref}".encode()).digest())


async def _photo(ctx, display: EinkDisplay, day: date) -> Photo | None:
    from homeframe.core.frames import photo_plan
    from homeframe.eink.layouts import photo_ready
    from homeframe.pictures import focus, library, shape
    from homeframe.pictures import rules as photo_rules

    # The display as a screen of its room with no photos of its own.
    screen = SimpleNamespace(id=display.id, room_id=display.room_id, screensaver_id=None,
                             frame=None, photos_from=None)
    plan = photo_plan(ctx, screen)
    refs = await library.album_items(list(plan.albums))
    refs = await library.leave_out(refs, plan.options.leave_out)
    cache = library.cache_dir()
    if plan.options.rules.filters:
        shapes = await asyncio.to_thread(shape.shapes_for, cache, refs)
        refs = photo_rules.keep(refs, shapes, plan.options.rules)
    for ref in photos_of_the_day(refs, day, display.room_id or "")[:PHOTO_TRIES]:
        kind, _, name = ref.partition("/")
        path = await library.image_path(kind, name, "hd")
        if not path:
            continue
        photo = Photo(path, focus.known(cache, ref) or Photo.focus)
        if await asyncio.to_thread(photo_ready, photo) is not None:
            return photo
    return None


async def photo_for(ctx, display: EinkDisplay, day: date) -> Photo | None:
    try:
        return await asyncio.wait_for(_photo(ctx, display, day), PHOTO_TIMEOUT)
    except Exception as exc:  # noqa: BLE001 - the day without its photo (layouts.py)
        log.info("eink_photo_unread", display_id=display.id, error=str(exc) or type(exc).__name__)
        return None


def guest_in(ctx, room_id: str | None, today: date) -> bool:
    """Whether a screen in the room has a Guest profile now. One that cannot
    be read counts as one: what a guest may not see stays off the glass."""
    if not room_id:
        return False
    try:
        from homeframe.moments.guest import guest_rooms

        return room_id in guest_rooms(ctx, today)
    except Exception as exc:  # noqa: BLE001
        log.info("eink_guest_unread", error=str(exc))
        return True


def for_guest(face: Face) -> Face:
    """The face with nothing of the household's on it."""
    return replace(face, guest=True, events=[], people=[], states=[], named=[], trip=None,
                   trash=None, packages=None, problem=None, week=[], chores=None, dinners=None,
                   photo=None)


async def fill(ctx, display: EinkDisplay, gathered: Gathered, now: datetime) -> Face:
    """The gathered face with what the display's layout adds."""
    face, locale = gathered.face, gathered.face.locale
    guest = guest_in(ctx, display.room_id, now.date())
    if display.layout == "day" and not guest:
        return face
    low = (display.battery_percent is not None and not display.charging
           and display.battery_percent <= display.refresh.low_battery)
    face = replace(face, battery_low=low)
    if guest:
        return for_guest(face)
    if display.layout == "week":
        return replace(face, week=week_from(gathered.calendar, now, face.hour12, locale))
    if display.layout == "family":
        chores, dinners = await asyncio.gather(chores_for(ctx, locale),
                                               dinners_for(ctx, now.date(), locale))
        return replace(face, chores=chores, dinners=dinners)
    if display.layout == "photo":
        return replace(face, photo=await photo_for(ctx, display, now.date()))
    return face
