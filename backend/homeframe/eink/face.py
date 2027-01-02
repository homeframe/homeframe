"""What an e-ink display shows, as plain data (no Pillow, no Home Assistant).

`eink/data.py` fills a `Face` from the house — the same window board, states,
calendars, alerts and notes the wall screens read — and `eink/render.py` draws
it. Keeping the two apart is what makes the drawing testable to the pixel: a
test builds a `Face` by hand and checks the image, with no server around it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from homeframe.eink import words


@dataclass(frozen=True)
class Weather:
    # "12°", already in the house's unit: the face never converts.
    temperature: str
    # "Partly cloudy": Home Assistant's condition, said in words.
    condition: str
    # Home Assistant's condition id ("partlycloudy"), which picks the icon.
    icon: str = ""
    high: str | None = None
    low: str | None = None


@dataclass(frozen=True)
class Event:
    # "Today 18:30", "Tomorrow", "Sat 09:00": worked out by data.py.
    when: str
    title: str


@dataclass(frozen=True)
class Person:
    name: str
    home: bool


@dataclass(frozen=True)
class State:
    """One line of the house: "Front door  Open", "Lights  2 on"."""

    label: str
    value: str
    # Wants a look: drawn inverted (white on black), so it reads across a room.
    attention: bool = False


@dataclass(frozen=True)
class NamedList:
    """One of the board's named pages (#305) as an e-ink face lists it: its
    name over the house list, and the lines of its tiles (eink/pages.py)."""

    name: str
    states: list[State] = field(default_factory=list)


@dataclass(frozen=True)
class Day:
    """One day of the week layout (#398)."""

    # "Sat" and "31", in the house's language and digits.
    name: str
    number: str
    # `when` is the time alone ("3:30 pm"), empty for an all-day event.
    events: list[Event] = field(default_factory=list)


@dataclass(frozen=True)
class Chore:
    text: str
    done: bool = False


@dataclass(frozen=True)
class PersonChores:
    """One person's chores and routines today, on the family board (#398)."""

    name: str
    chores: list[Chore] = field(default_factory=list)

    @property
    def left(self) -> int:
        return sum(1 for chore in self.chores if not chore.done)


@dataclass(frozen=True)
class Photo:
    """The day's photo (#398): a picture file on the server, and the point to
    crop around, in percent (pictures/focus.py)."""

    path: str
    focus: tuple[float, float] = (50.0, 42.0)


@dataclass(frozen=True)
class OkWake:
    """The room's ok-to-wake clock (#136, rules/okwake.py) while it has its say."""

    # "night", "almost" or "ok": which picture goes beside the words.
    stage: str
    # "Still sleep time · up at 7:00 am", "OK to get up".
    text: str


@dataclass(frozen=True)
class Face:
    # The room's name, or "Home" for a display with no room.
    title: str
    # When this image was drawn: the face says "Updated 14:05", because an
    # e-ink clock that only changes every quarter of an hour would lie.
    drawn_at: datetime
    hour12: bool = True
    # The house's language (core/locale.py), any tag with a catalog: "December 1",
    # "1 December" or "1 ديسمبر", and right to left for Arabic (eink/words.py).
    locale: str = "en-US"
    weather: Weather | None = None
    events: list[Event] = field(default_factory=list)
    people: list[Person] = field(default_factory=list)
    states: list[State] = field(default_factory=list)
    alerts: list[str] = field(default_factory=list)
    note: str | None = None
    # The display's own line along the bottom: one of its notes for the day
    # (`note_of_the_day`), centered in italics above the footer.
    daily_note: str | None = None
    # The house's next trip, as every screen says it (trips/): "Vietnam in 4
    # days", "Vietnam · day 3 of 15". Under the date in the header.
    trip: str | None = None
    # Trash day, as every screen says it (standalone/trash.py): "Trash goes
    # out tomorrow". Under the date, with the trip.
    trash: str | None = None
    # Packages (#348, #372), as the TVs say them (deliveries/words.py `line`):
    # "A package is at the door", "2 packages today". Under the date, after trash.
    packages: str | None = None
    # The air, pollen and UV (#371), the TVs' line (air/words.py `line`):
    # "Tree pollen high today". Under the date, after packages.
    air: str | None = None
    # The room's ok-to-wake clock (#136): a moon or a sun and its words,
    # first under the date: in a child's room it is what matters.
    okwake: OkWake | None = None
    # The display's own battery, when it said (TRMNL's headers, ESPHome's ADC).
    battery: int | None = None
    # Why the face is thin: "Home Assistant is not reachable".
    problem: str | None = None
    # Which page of the house list this is, and of how many (eink/pages.py):
    # "2/3" on the list's heading. None: the list is one page.
    page: tuple[int, int] | None = None
    # The board's named pages (#305), when it has two or more: the house list
    # of each, the first (`states` too) the home page. A picture shows one at a
    # time (eink/render.py `render_paged`), its name over the list.
    named: list[NamedList] = field(default_factory=list)
    # The name over the house list ("Home" unless a named page says).
    list_name: str | None = None
    # --- what only some layouts draw (eink/layouts.py, #398) ---
    # Today and the six days after it.
    week: list[Day] = field(default_factory=list)
    # Today's chores by person; None when the house does not use chores.
    chores: list[PersonChores] | None = None
    # The next dinners: `when` is "Tonight", "Tomorrow" or "Tue". None when the
    # house has no meal plan.
    dinners: list[Event] | None = None
    photo: Photo | None = None
    # The battery is at the display's own "low" and not charging.
    battery_low: bool = False
    # A guest has the display's room: nothing of the household's is drawn.
    guest: bool = False


def note_of_the_day(notes: Sequence[str], override: str | None, day: date) -> str | None:
    """The display's note for `day`: the override while one is set, else the
    notes in turn, one a local day — the same all day, on every wake, and the
    next one tomorrow. None when there are none."""
    if override and override.strip():
        return override.strip()
    usable = [note for note in notes if note.strip()]
    if not usable:
        return None
    return usable[day.toordinal() % len(usable)].strip()


def clock(moment: datetime, hour12: bool, locale: str | None = None) -> str:
    """"2:05 pm", "6 pm" or "18:00": how the face says a time ("2:05 م" in Arabic)."""
    return words.clock(moment, hour12, locale)


# A sample scene shipped with Homeframe (pictures/library.py SAMPLES_DIR).
SAMPLE_PHOTO = Path(__file__).parent.parent / "pictures" / "samples" / "02-still-lake.jpg"


def _sample_week(drawn_at: datetime) -> list[Day]:
    days = [
        [Event("3:30 pm", "Swimming lesson"), Event("6:30 pm", "Dinner with the neighbors")],
        [Event("", "Trash out")],
        [Event("8:15 am", "Dentist — Sam"), Event("4 pm", "Piano")],
        [Event("7 pm", "Book club at the library, bring the long novel")],
        [],
        [Event("", "School closed"), Event("10 am", "Zoo with Robin"), Event("5 pm", "Practice")],
        [Event("6 pm", "Movie night")],
    ]
    out = []
    for offset, events in enumerate(days):
        moment = drawn_at + timedelta(days=offset)
        out.append(Day(words.short_day(moment, "en-US"), str(moment.day), events))
    return out


def sample_face(drawn_at: datetime) -> Face:
    """A made-up household for previews before Home Assistant is connected,
    the docs' sample images and the renderer's tests. Neutral names only."""
    return Face(
        title="Kitchen",
        drawn_at=drawn_at,
        weather=Weather("12°", "Partly cloudy", "partlycloudy", high="14°", low="6°"),
        events=[
            Event("Today 3:30 pm", "Swimming lesson"),
            Event("Today 6:30 pm", "Dinner with the neighbors"),
            Event("Tomorrow", "Trash out"),
            Event("Mon 8:15 am", "Dentist — Sam"),
            Event("Tue 7 pm", "Book club at the library, bring the long novel"),
        ],
        people=[Person("Alex", True), Person("Sam", False), Person("Robin", True)],
        states=[
            State("Front door", "Locked"),
            State("Garage", "Open", attention=True),
            State("Kitchen lights", "2 on"),
            State("Heating", "20.5°"),
        ],
        alerts=["Freezer door open — 12 min"],
        note="Pick up milk and bread on the way home",
        trip="Lisbon in 12 days",
        battery=82,
        week=_sample_week(drawn_at),
        chores=[
            PersonChores("Alex", [Chore("Feed the cat", True), Chore("Empty the dishwasher")]),
            PersonChores("Sam", [Chore("Homework"), Chore("Tidy the playroom"),
                                 Chore("Pack the swim bag")]),
            PersonChores("Robin", [Chore("Water the plants", True)]),
        ],
        dinners=[
            Event("Tonight", "Vegetable lasagna"),
            Event("Tomorrow", "Roast chicken"),
            Event(words.weekday(drawn_at + timedelta(days=2), "en-US"), "Tomato soup and toast"),
            Event(words.weekday(drawn_at + timedelta(days=3), "en-US"), "Tacos"),
        ],
        photo=Photo(str(SAMPLE_PHOTO)),
    )
