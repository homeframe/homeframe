"""Pages on an e-ink display: a house list longer than the face has room for,
and a board's named pages (#305).

The wall screens draw a board with more tiles than its row holds a page at a
time (frontend pages/window-pages.js); an e-ink face does the same with its
house list (the board's tiles as lines, eink/data.py `states_from`). The
renderer knows how many lines fit (eink/render.py `render_paged`); this says
which page a display shows now. Pure: no clock of its own, no store.

A board with named pages ("Home", "Kids", "Outside") gives the face a list per
page, under its name (eink/data.py `named_lists`): the pages here are those in
turn, each a page at a time when it is long. An e-ink picture is static, so a
named page is reached the same two ways as a long list's next page.

How the page changes:

- **A button**, where the display has one that wakes it (a TRMNL: its
  `Update-Source` header says `button`; a reTerminal E1001 on Homeframe's
  ESPHome config: its `X-Wake` header). A press shows the next page, after the
  last the first again.
- **On its own**, every `minutes` (the display's `page_minutes`; 0 is never),
  at the first wake after that long: a display only changes when it wakes, so
  the turn waits for one, and never costs a wake of its own.

The first page is home: the lines that want a look are on it (attention
first), and a display a press moved on goes back to it at its next wake that
is not a press.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

#: What a display's firmware says when its button woke it (TRMNL's
#: `Update-Source`: GPIO wake on the original, EXT0/EXT1 on an ESP32-S3).
BUTTON_SOURCES = frozenset({"button", "ext0", "ext1"})


@dataclass(frozen=True)
class PageState:
    #: The page shown (0 is home).
    index: int = 0
    #: How many pages its last picture had (1: it all fits).
    count: int = 1
    #: When this page was first shown.
    since: datetime | None = None
    #: A press put it here: the next wake that is not a press goes home.
    pressed: bool = False


def woke_by_button(source: str | None) -> bool:
    return (source or "").strip().lower() in BUTTON_SOURCES


def turn(state: PageState, *, pressed: bool, minutes: int, now: datetime) -> PageState:
    """The page for this wake, from the one shown before it."""
    if state.count <= 1:
        return PageState(0, state.count, state.since or now, False)
    if pressed:
        return PageState((state.index + 1) % state.count, state.count, now, True)
    if state.pressed:
        return PageState(0, state.count, now, False)
    since = state.since or now
    if minutes > 0 and now - since >= timedelta(minutes=minutes):
        return PageState((state.index + 1) % state.count, state.count, now, False)
    return replace(state, since=since)


def drawn(state: PageState, count: int, now: datetime) -> PageState:
    """The state once a picture of `count` pages is drawn: a page that no
    longer exists (the list got shorter) is home again."""
    count = max(1, count)
    if state.index >= count:
        return PageState(0, count, now, False)
    return replace(state, count=count)
