"""A `Face` from the house: the same sources the wall screens read.

  board     the display's window board (its own pick, else its room's): the
            weather entity, the calendars, the room's tiles, the doors and
            locks, the people and the night entity — so a display in the
            kitchen says what the kitchen's wall says, chosen in one place;
            with no board, the house context the window builder starts from
            (core/window_plan.house_context)
  states    one `get_states` from Home Assistant per picture
  calendar  `calendar.get_events`, the next week, the house's hidden-event
            filter applied (core/calendar_filter.py)
  forecast  `weather.get_forecasts` for today's high and low
  alerts    the alerts the walls show now (alerts/watcher.py), for this room
  note      the family note for this room (tv/notes.py)
  notes     the display's own notes, one a day (`EinkDisplay.notes`)
  trip      the house's next trip, the line every screen says (trips/service.py)
  trash     trash day, from the evening before and on the day (standalone/trash.py)
  packages  a package at the door, else today's, with Packages on (deliveries/, #372)
  air       the most pressing air, pollen or UV line, with the feature on (air/, #371)
  okwake    the ok-to-wake clock of the room (#136, rules/okwake.py): a child's
            who sleeps there, else a screen's own in the same room
  sports    the household's teams, where the board has a Sports tile (#316,
            sports/service.py; worded by eink/sports.py)
  pages     the board's named pages (#305): a house list for each, the first
            the home page (eink/pages.py says which one a picture shows)

The alerts also go back with the face, as `Watched` (eink/refresh.py): what is
live for this room, and which rule alerts are counting down to being live, so
the display's next wake can come sooner for one that matters.

Every source can fail on its own and the face is drawn anyway: a display
that wakes to an error has nothing else to show until it wakes again, so a
missing calendar is a missing section, and an unreachable Home Assistant is
a line on the face, never a blank screen.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from homeframe.alerts.engine import for_screen
from homeframe.core import arrange
from homeframe.core.calendar_filter import shown
from homeframe.core.locale import hour12 as clock_hour12
from homeframe.core.locale import house_locale, weather_units
from homeframe.core.logging import get_logger
from homeframe.eink import sports as sports_lines
from homeframe.eink.face import (
    Event,
    Face,
    NamedList,
    OkWake,
    Person,
    State,
    Weather,
    clock,
    note_of_the_day,
)
from homeframe.eink.models import EinkDisplay
from homeframe.eink.refresh import SEVERITY_RANK, Presence, Watched
from homeframe.eink.words import WORDS, digits, eink_tag, trash_line, weekday, word
from homeframe.ha.local import is_local

log = get_logger(__name__)

HA_TIMEOUT = 10.0
MAX_EVENTS = 8
MAX_STATES = 40

# Home Assistant's weather conditions the face says in words (eink/words.py).
CONDITIONS = {
    key: WORDS["en"][key]
    for key in ("clear-night", "cloudy", "exceptional", "fog", "hail", "lightning",
                "lightning-rainy", "partlycloudy", "pouring", "rainy", "snowy", "snowy-rainy",
                "sunny", "windy", "windy-variant")
}
UNAVAILABLE = ("unavailable", "unknown", None)


@dataclass
class Gathered:
    face: Face
    presence: Presence
    # This display's alerts, live and due, worst first (eink/refresh.py).
    alerts: list[Watched] = field(default_factory=list)
    # When the room's ok-to-wake picture changes next (#136, eink/refresh.py).
    changes: list[tuple[datetime, str | None]] = field(default_factory=list)
    # The household's teams' lines, where the board has a Sports tile (#316):
    # an ESP32 screen shows the first (esp/state.py).
    sports: list[State] = field(default_factory=list)
    # The calendar events the face's list was made from, as Home Assistant has
    # them, for the week layout (eink/extras.py).
    calendar: list[dict] = field(default_factory=list)
    # Home Assistant's states as this was read from them, or None when it did
    # not answer: an ESP32 screen's controls come from the same ones (#398).
    raw: dict[str, Any] | None = None


def _id_of(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, dict) and isinstance(value.get("entity"), str):
        return value["entity"]
    return None


def named_pages_for(ctx, board_id: str | None) -> list[dict[str, Any]]:
    """The board's named pages (#305) as [{id, name, tiles}], or none: fewer
    than two is the board as one set (panels/basic_face.py `named_pages_of`)."""
    if not board_id:
        return []
    board = ctx.dashboards.get_published(board_id)
    named = getattr(board, "named_pages", None) if board is not None else None
    pages = list(named.pages) if named is not None else []
    if len(pages) < 2:
        return []
    return [{"id": page.id, "name": page.name, "tiles": list(page.tiles)} for page in pages]


def window_config(ctx, board_id: str | None) -> dict[str, Any] | None:
    """The window widget's config on a published board, or None."""
    if not board_id:
        return None
    board = ctx.dashboards.get_published(board_id)
    if board is None:
        return None
    for page in board.pages:
        for widget in page.widgets:
            if widget.type == "window":
                config = dict(widget.config or {})
                if board.arrange is not None:
                    # The board's arrangement (#121): its order, pins and hidden
                    # tiles, as its walls draw them; the rules at draw time.
                    # An e-ink display is no phone or TV: the board's own layer (#149).
                    config["tiles"] = arrange.apply(
                        list(config.get("tiles") or []),
                        arrange.resolve(board.arrange.model_dump(mode="json"), None),
                    )
                return config
    return None


def board_for(ctx, display: EinkDisplay) -> str | None:
    if display.board_id:
        return display.board_id
    room = ctx.panels.get_room(display.room_id) if display.room_id else None
    return room.board_id if room else None


def room_name(ctx, room_id: str | None) -> str:
    if not room_id:
        return "Home"
    area = ctx.registry.get_area(room_id)
    if area is not None and area.name:
        return area.name
    room = ctx.panels.get_room(room_id)
    return room.name if room else room_id.replace("_", " ").title()


def _name(states: dict, entity_id: str) -> str:
    attrs = (states.get(entity_id) or {}).get("attributes") or {}
    name = attrs.get("friendly_name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    words = entity_id.split(".", 1)[-1].replace("_", " ")
    return words[:1].upper() + words[1:]


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _degrees(value: Any, *, tenths: bool = False) -> str | None:
    """Weather in whole degrees; a room's temperature to a tenth when it has one."""
    number = _number(value)
    if number is None:
        return None
    if tenths and abs(number - round(number)) >= 0.05:
        return f"{number:.1f}°"
    return f"{int(round(number))}°"


def _day_word(day: date, today: date, locale: str = "en-US") -> str:
    if day == today:
        return word(locale, "today")
    if day == today + timedelta(days=1):
        return word(locale, "tomorrow")
    return weekday(datetime.combine(day, datetime.min.time()), locale)


def _parse_start(value: Any) -> tuple[datetime | None, date | None]:
    """An event's start: (local datetime, None) when timed, (None, date) all day."""
    if isinstance(value, dict):
        value = value.get("dateTime") or value.get("date")
    if not isinstance(value, str) or not value:
        return None, None
    if len(value) == 10:
        try:
            return None, date.fromisoformat(value)
        except ValueError:
            return None, None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None, None
    if moment.tzinfo is not None:
        moment = moment.astimezone().replace(tzinfo=None)
    return moment, None


def events_from(raw: list[dict], now: datetime, hour12: bool,
                locale: str = "en-US") -> list[Event]:
    """Upcoming events, soonest first, said the way a person reads a fridge."""
    rows: list[tuple[datetime, Event]] = []
    today = now.date()
    # An event on several people's calendars is one line (#81): the same title
    # at the same moments, however each calendar wrote its time zone.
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
            if end_moment is not None and end_moment <= now:
                continue
            if end_moment is None and moment < now - timedelta(hours=1):
                continue
            when = f"{_day_word(moment.date(), today, locale)} {clock(moment, hour12, locale)}"
            if moment <= now:
                when = word(locale, "now")
            rows.append((moment, Event(when, title)))
        elif day is not None:
            if end_day is not None and end_day <= today:
                continue
            shown_day = max(day, today)
            rows.append((datetime.combine(shown_day, datetime.min.time()), Event(
                _day_word(shown_day, today, locale), title)))
    rows.sort(key=lambda row: row[0])
    return [event for _, event in rows][:MAX_EVENTS]


def weather_from(states: dict, entity_id: str | None, forecast: list[dict],
                 locale: str = "en-US") -> Weather | None:
    if not entity_id:
        return None
    state = states.get(entity_id)
    if not state or state.get("state") in UNAVAILABLE:
        return None
    attrs = state.get("attributes") or {}
    condition = str(state.get("state") or "")
    temperature = _degrees(attrs.get("temperature"))
    if temperature is None:
        return None
    high = low = None
    if forecast:
        today = forecast[0] or {}
        high = _degrees(today.get("temperature"))
        low = _degrees(today.get("templow"))
    said = (
        word(locale, condition) if condition in CONDITIONS
        else condition.replace("-", " ").capitalize()
    )
    return Weather(
        temperature=digits(temperature, locale),
        condition=said,
        icon=condition,
        high=digits(high, locale) if high else high,
        low=digits(low, locale) if low else low,
    )


def in_screen_units(states: dict, entity_id: str | None, forecast: list[dict],
                    appearance: Any, locale: str) -> tuple[dict, list[dict]]:
    """Homeframe's own weather in the units this display's language implies,
    when the house left the units to the language (#95). Home Assistant's
    weather, and units the house chose, are as they are."""
    from homeframe.standalone.weather_units import (
        FOLLOWS,
        convert_forecast,
        convert_state,
        units_of,
    )

    state = states.get(entity_id) if entity_id else None
    attrs = (state or {}).get("attributes") or {}
    source = units_of(attrs)
    if not state or not attrs.get(FOLLOWS) or source is None:
        return states, forecast
    target = weather_units(appearance, locale=locale)
    if target == source:
        return states, forecast
    return ({**states, entity_id: convert_state(state, target)},
            convert_forecast(forecast, source, target))


def people_from(states: dict, entities: list[str]) -> list[Person]:
    out = []
    for entity_id in entities:
        state = states.get(entity_id)
        if not state:
            continue
        name = _name(states, entity_id).split(" ")[0]
        out.append(Person(name, state.get("state") == "home"))
    return out


def _tile_state(states: dict, tile: dict, locale: str = "en-US") -> State | None:
    kind = tile.get("kind")
    label = str(tile.get("label") or "").strip()
    entity = tile.get("entity")
    entities = [e for e in (tile.get("entities") or [entity]) if isinstance(e, str)]
    known = [
        states[e] for e in entities if e in states and states[e].get("state") not in UNAVAILABLE
    ]
    if not known:
        return None
    def say(key: str, **values: object) -> str:
        return word(locale, key, **values)

    if kind == "light":
        on = sum(1 for s in known if s.get("state") == "on")
        return State(label or say("lights"), say("lights_on", count=on) if on else say("off"))
    if kind == "climate":
        attrs = known[0].get("attributes") or {}
        current = _degrees(attrs.get("current_temperature"), tenths=True)
        return State(label or say("heating"),
                     digits(current, locale) if current
                     else str(known[0].get("state")).capitalize())
    if kind == "cover":
        is_open = any(s.get("state") in ("open", "opening") for s in known)
        return State(label or say("blinds"), say("open") if is_open else say("closed"))
    if kind == "fan":
        running = known[0].get("state") == "on"
        return State(label or say("fan"), say("on") if running else say("off"))
    if kind == "media":
        value = str(known[0].get("state"))
        if value in ("off", "standby", "idle"):
            return None
        title = ((known[0].get("attributes") or {}).get("media_title") or "")
        return State(label or say("playing"), str(title) or value.capitalize())
    return None


def doors_from(states: dict, locks: dict | None, locale: str = "en-US") -> list[State]:
    """The doors and locks that want a look; or one line saying none does."""
    entities = [e for e in ((locks or {}).get("entities") or []) if isinstance(e, str)]
    if not entities:
        return []
    problems = []
    for entity_id in entities:
        state = states.get(entity_id)
        value = (state or {}).get("state")
        if value in UNAVAILABLE:
            continue
        domain = entity_id.split(".", 1)[0]
        if domain == "lock" and value not in ("locked", "locking"):
            problems.append(State(_name(states, entity_id), word(locale, "unlocked"),
                                  attention=True))
        elif domain == "cover" and value in ("open", "opening"):
            problems.append(State(_name(states, entity_id), word(locale, "open"), attention=True))
        elif domain == "binary_sensor" and value == "on":
            problems.append(State(_name(states, entity_id), word(locale, "open"), attention=True))
    return problems or [State(word(locale, "doors_locks"), word(locale, "all_secure"))]


def tile_lines(
    states: dict, config: dict, locale: str = "en-US", now: datetime | None = None,
    sports: list[State] | None = None,
) -> list[tuple[str, list[State]]]:
    """The board's tiles that make a line, in its order, by tile key (the
    arrangement's, else the generated one, as the walls key them): a Sports
    tile is the household's teams (`sports`), the others one line or none."""
    tiles = [t for t in config.get("tiles") or [] if isinstance(t, dict)]
    keys = arrange.tile_keys(tiles)
    # "Only show when..." (#121), decided as the walls decide it.
    visible = {id(t) for t in arrange.visible(tiles, states, now or datetime.now())}
    out: list[tuple[str, list[State]]] = []
    for generated, tile in zip(keys, tiles, strict=True):
        if id(tile) not in visible:
            continue
        key = str(tile.get("key") or generated)
        if tile.get("kind") == "sports":
            if sports:
                out.append((key, list(sports)))
            continue
        line = _tile_state(states, tile, locale)
        if line is not None:
            out.append((key, [line]))
    return out


def _attention_first(lines: list[State]) -> list[State]:
    # The ones wanting a look first, the rest in the board's order.
    return sorted(lines, key=lambda line: not line.attention)[:MAX_STATES]


def states_from(
    states: dict, config: dict, locale: str = "en-US", now: datetime | None = None,
    sports: list[State] | None = None,
) -> list[State]:
    out = doors_from(states, config.get("locks"), locale)
    for _key, lines in tile_lines(states, config, locale, now, sports):
        out.extend(lines)
    return _attention_first(out)


def named_lists(
    states: dict, config: dict, pages: list[dict[str, Any]], locale: str = "en-US",
    now: datetime | None = None, sports: list[State] | None = None,
    only: str | None = None,
) -> list[NamedList]:
    """A house list per named page (#305): each page's tiles; a tile no page
    names is on the first, as on the walls (core/named-pages.js). The first
    is home: the doors and locks are on it, and so is every line on another
    page that wants a look, so the home page never hides an open door. A page
    with no line to draw (only cameras, say) is left out.

    `only`: a display that shows one page (#353, `EinkDisplay.named_page`)
    gets that page alone, under its name, with every line elsewhere that
    wants a look (an open door) as home has them; even with nothing of its
    own to draw, it is the page asked for. A page the board no longer has:
    every page, as without."""
    at_only = next((at for at, page in enumerate(pages) if only and page.get("id") == only), None)
    keyed = tile_lines(states, config, locale, now, sports)
    claimed = {key for page in pages for key in page["tiles"]}
    lists: list[list[State]] = [[] for _ in pages]
    for key, lines in keyed:
        for at, page in enumerate(pages):
            if key in page["tiles"] or (at == 0 and key not in claimed):
                lists[at].extend(lines)
    doors = doors_from(states, config.get("locks"), locale)
    if at_only is not None and at_only > 0:
        own = list(lists[at_only])
        own += [line for other in [doors, *lists[:at_only], *lists[at_only + 1:]]
                for line in other if line.attention and line not in own]
        return [NamedList(pages[at_only]["name"], _attention_first(own))]
    home = doors + lists[0]
    home += [line for other in lists[1:] for line in other
             if line.attention and line not in home]
    if at_only == 0:
        return [NamedList(pages[0]["name"], _attention_first(home))]
    out = [NamedList(pages[0]["name"], _attention_first(home))]
    out += [NamedList(page["name"], _attention_first(lines))
            for page, lines in zip(pages[1:], lists[1:], strict=True) if lines]
    return out


async def sports_for(ctx, config: dict, now: datetime, hour12: bool, locale: str) -> list[State]:
    """The teams' lines for a board with a Sports tile (#316); none without
    one, or when the scores cannot be had right now."""
    if not sports_lines.has_sports_tile(config):
        return []
    try:
        from homeframe.sports.service import sports_of

        view = await asyncio.wait_for(sports_of(ctx).view(), HA_TIMEOUT)
    except Exception as exc:  # noqa: BLE001 - no scores is no lines, never a blank face
        log.info("eink_sports_unread", error=str(exc))
        return []
    return sports_lines.lines(view, now, hour12, locale)


def _for_room(alert: dict, room_id: str | None) -> bool:
    """An alert with no rooms is for every screen; else for those rooms'."""
    rooms = [str(r).lower() for r in alert.get("rooms") or []]
    return not rooms or (room_id or "").lower() in rooms


def _key(alert: dict) -> str:
    return f"{alert.get('rule_id') or ''}|{alert.get('entity_id') or ''}"


def alerts_for(ctx, room_id: str | None, screen_id: str | None = None) -> list[Watched]:
    """This room's alerts, live now (worst first), then the rule alerts due
    soon (soonest first). An alert read that fails is no alerts, not a blank
    face. One ticked for some screens only (AlertRule.screens) is for those."""
    watcher = getattr(ctx, "alert_watcher", None)
    if watcher is None:
        return []
    try:
        current = watcher.current()
        upcoming = watcher.upcoming() if hasattr(watcher, "upcoming") else []
    except Exception as exc:  # noqa: BLE001 - an alert read is not worth a blank face
        log.info("eink_alerts_unread", error=str(exc))
        return []
    if screen_id is not None:
        current, upcoming = for_screen(current, screen_id), for_screen(upcoming, screen_id)
    live = []
    for alert in current:
        if not _for_room(alert, room_id):
            continue
        text = str(alert.get("text") or alert.get("name") or "").strip()
        if text:
            live.append(Watched(_key(alert), text, str(alert.get("severity") or "info")))
    live += official_for(ctx, current)
    live.sort(key=lambda a: -SEVERITY_RANK.get(a.severity, -1))
    due = [
        Watched(_key(alert), str(alert.get("text") or "").strip() or _key(alert),
                str(alert.get("severity") or "info"), int(alert["due_in"]))
        for alert in upcoming
        if _for_room(alert, room_id) and isinstance(alert.get("due_in"), int)
    ]
    return live + due


#: An official weather alert's severity (CAP) as the alert band's.
_OFFICIAL_SEVERITY = {"extreme": "critical", "severe": "warning"}


def official_for(ctx, current: list[dict]) -> list[Watched]:
    """The official weather alerts in effect (standalone/weather_alerts.py), by
    their event's name, for the alert band: the house's news, so every room's.
    One already on the attention card (`current`) is not said twice."""
    local = getattr(ctx, "local", None)
    if local is None or not hasattr(local, "official_alerts"):
        return []
    try:
        official = list(local.official_alerts())
    except Exception as exc:  # noqa: BLE001 - as an alert read: not worth a blank face
        log.info("eink_weather_alerts_unread", error=str(exc))
        return []
    told = {
        str(alert.get("name") or "").casefold()
        for alert in current
        if alert.get("kind") == "weather"
    }
    return [
        Watched(f"weather|{alert['id']}", alert["event"],
                _OFFICIAL_SEVERITY.get(alert["severity"], "info"))
        for alert in official
        if alert.get("event") and alert["event"].casefold() not in told
    ]


async def trip_for(ctx) -> str | None:
    """The trip countdown's line ("Vietnam in 4 days"), or None; never raises."""
    try:
        from homeframe.trips.service import trips_of

        trip = await trips_of(ctx).next()
    except Exception as exc:  # noqa: BLE001 - a face without the trip is still a face
        log.info("eink_trip_unread", error=str(exc))
        return None
    return (trip or {}).get("text") or None


def note_for(room_id: str | None) -> str | None:
    try:
        from homeframe.tv import notes

        live = notes.for_room(room_id)
    except Exception as exc:  # noqa: BLE001 - the TV store may not be there yet
        log.debug("eink_notes_unread", error=str(exc))
        return None
    return live[0]["text"] if live else None


def trash_for(ctx, now: datetime, locale: str) -> str | None:
    """Trash day as every screen says it ("Trash goes out tomorrow"), or None."""
    try:
        from homeframe.features.gates import feature_on
        from homeframe.standalone import trash

        day = ctx.local.config().trash
        if day.weekday is None or not feature_on(ctx, "trash_day"):
            return None
        return trash_line(locale, trash.showing(day, now))
    except Exception as exc:  # noqa: BLE001 - a face without trash day is still a face
        log.info("eink_trash_unread", error=str(exc))
        return None


def packages_for(ctx, locale: str) -> str | None:
    """Packages as the TVs say them ("A package is at the door", "2 packages
    today"), with the feature on and something to say; else None."""
    try:
        from homeframe.deliveries.service import deliveries_of

        said = deliveries_of(ctx).tv_line(locale)
    except Exception as exc:  # noqa: BLE001 - a face without packages is still a face
        log.info("eink_packages_unread", error=str(exc))
        return None
    return said["text"] if said else None


def air_for(ctx, locale: str) -> str | None:
    """The air, pollen and UV as the TVs say them ("Tree pollen high today"),
    with the feature on and something to say; else None."""
    try:
        from homeframe.air.service import air_of

        said = air_of(ctx).line(locale)
    except Exception as exc:  # noqa: BLE001 - a face without the air is still a face
        log.info("eink_air_unread", error=str(exc))
        return None
    return said["text"] if said else None


def _okwake_policy(ctx, room_id: str | None):
    """The room's ok-to-wake clock as a screen policy (#136): a child's who
    sleeps there, else the clock of a screen in the room; None without one."""
    if not room_id:
        return None
    from homeframe.models.panel import ScreenPolicy
    from homeframe.rules import okwake

    wake = okwake.wake_for_room(room_id, ctx.people.list())
    if wake is not None:
        return okwake.with_wake(ScreenPolicy(), wake)
    return next((p.screen for p in ctx.panels.list()
                 if p.room_id == room_id and p.screen.ok_to_wake.enabled), None)


def okwake_for(ctx, room_id: str | None, now: datetime, locale: str,
               hour12: bool) -> OkWake | None:
    """The room's ok-to-wake clock in words while it has its say (#136): a
    child's who sleeps there, else the clock of a screen in the room."""
    try:
        from homeframe.rules import okwake

        policy = _okwake_policy(ctx, room_id)
        if policy is None:
            return None

        def say(stage: str, at: datetime | None) -> str:
            return word(locale, f"okwake_{stage}",
                        time=clock(at, hour12, locale) if at is not None else "")

        found = okwake.line(policy, now, say)
    except Exception as exc:  # noqa: BLE001 - a face without the clock is still a face
        log.info("eink_okwake_unread", error=str(exc))
        return None
    return OkWake(stage=found["stage"], text=found["text"]) if found else None


def okwake_changes(ctx, room_id: str | None, now: datetime) -> list[tuple[datetime, str | None]]:
    """When the room's ok-to-wake picture next changes (rules/okwake.py
    `changes`), so the display wakes for it (eink/refresh.py)."""
    try:
        from homeframe.rules import okwake

        policy = _okwake_policy(ctx, room_id)
        return okwake.changes(policy, now) if policy is not None else []
    except Exception as exc:  # noqa: BLE001 - its usual pace, then
        log.info("eink_okwake_unread", error=str(exc))
        return []


async def _service(ctx, domain: str, service: str, target: dict, data: dict) -> dict:
    result = await asyncio.wait_for(
        ctx.ha.send_command(
            "call_service",
            domain=domain,
            service=service,
            target=target,
            service_data=data,
            return_response=True,
        ),
        HA_TIMEOUT,
    )
    return (result or {}).get("response", {}) if isinstance(result, dict) else {}


def presence_from(ctx, states: dict, config: dict, room_id: str | None) -> Presence:
    people = [e for e in ((config.get("people") or {}).get("entities") or []) if e in states]
    if not people:
        people = [e for e in states if e.startswith("person.")]
    someone_home = any(states[p].get("state") == "home" for p in people) if people else None
    in_room = None
    room = ctx.panels.get_room(room_id) if room_id else None
    if room is not None and room.occupancy_sources:
        known = [states.get(e) for e in room.occupancy_sources if e in states]
        if known:
            in_room = any((s or {}).get("state") == "on" for s in known)
    asleep = None
    night = config.get("night") or {}
    # The board's own night entity, else the house's (Setup → Look → Night).
    night_entity = _id_of(night) or ctx.appearance.get().sleep_entity
    if night_entity and night_entity in states:
        asleep_states = night.get("states") or ctx.appearance.get().asleep_states
        asleep = states[night_entity].get("state") in asleep_states
    return Presence(someone_home=someone_home, in_room=in_room, asleep=asleep)


async def gather(ctx, display: EinkDisplay, now: datetime | None = None, *,
                 cjk: bool = False) -> Gathered:
    """Everything the face needs, from wherever it can be had right now.

    `cjk`: the screen can draw Chinese and Japanese (an ESP32 touchscreen's
    config carries the glyphs); an e-ink face's fonts cannot, so it says
    English there (eink/words.py `eink_tag`)."""
    now = now or datetime.now()
    appearance = ctx.appearance.get()
    locale = house_locale(appearance, screen=display.locale)
    if not cjk:
        locale = eink_tag(locale)
    hour12 = clock_hour12(appearance, locale)
    title = room_name(ctx, display.room_id)
    battery = display.battery_percent
    watched = alerts_for(ctx, display.room_id, display.id)
    alerts = [a.title for a in watched if a.due_in is None]
    note = note_for(display.room_id)
    daily = note_of_the_day(display.notes, display.note_override, now.date())
    trip = await trip_for(ctx)
    trash = trash_for(ctx, now, locale)
    packages = packages_for(ctx, locale)
    air = air_for(ctx, locale)
    wake = okwake_for(ctx, display.room_id, now, locale, hour12)
    changes = okwake_changes(ctx, display.room_id, now)

    try:
        raw = await asyncio.wait_for(ctx.ha.send_command("get_states"), HA_TIMEOUT)
    except Exception as exc:  # noqa: BLE001 - say it on the face, draw the rest
        log.info("eink_states_unread", display_id=display.id, error=str(exc))
        face = Face(title=title, drawn_at=now, hour12=hour12, locale=locale,
                    alerts=alerts, note=note,
                    daily_note=daily, trip=trip, trash=trash, packages=packages, air=air,
                    okwake=wake,
                    battery=battery, problem=word(locale, "ha_unreachable"))
        return Gathered(face, Presence(), watched, changes)
    states = {s["entity_id"]: s for s in raw or [] if isinstance(s, dict) and "entity_id" in s}

    as_read = states
    board_id = board_for(ctx, display)
    config = window_config(ctx, board_id)
    if config is None:
        from homeframe.core.window_plan import house_context
        from homeframe.ha import vehicles

        config = house_context(
            states,
            [],
            dict(ctx.registry.snapshot.entities),
            {a.area_id: a.name for a in ctx.registry.list_areas()},
            car=vehicles.house_car(ctx.registry),
        )

    weather_id = _id_of(config.get("weather")) or next(
        # Home Assistant's own first: Homeframe's (`weather.homeframe`) is the fallback.
        iter(sorted((k for k in states if k.startswith("weather.")),
                    key=lambda k: (is_local(k), k))), None
    )
    calendars = [c for c in (config.get("calendars") or []) if isinstance(c, str)][:10]

    async def forecast() -> list[dict]:
        if not weather_id:
            return []
        response = await _service(ctx, "weather", "get_forecasts", {"entity_id": weather_id},
                                  {"type": "daily"})
        return list((response.get(weather_id) or {}).get("forecast") or [])

    async def calendar() -> list[dict]:
        if not calendars:
            return []
        response = await _service(
            ctx, "calendar", "get_events", {"entity_id": calendars},
            {"start_date_time": (now - timedelta(hours=1)).astimezone().isoformat(),
             "end_date_time": (now + timedelta(days=7)).astimezone().isoformat()},
        )
        hide = appearance.calendar_hide
        return [
            event
            for payload in (response or {}).values()
            for event in (payload or {}).get("events", [])
            if shown(event, hide)
        ]

    got_forecast, got_events = await asyncio.gather(forecast(), calendar(), return_exceptions=True)
    problem = None
    if isinstance(got_events, BaseException):
        log.info("eink_calendar_unread", display_id=display.id, error=str(got_events))
        got_events, problem = [], word(locale, "calendar_unread")
    if isinstance(got_forecast, BaseException):
        got_forecast = []
    states, got_forecast = in_screen_units(states, weather_id, got_forecast, appearance, locale)
    teams = await sports_for(ctx, config, now, hour12, locale)
    pages = named_pages_for(ctx, board_id)
    named = (named_lists(states, config, pages, locale, now, teams, only=display.named_page)
             if pages else [])

    face = Face(
        title=title,
        drawn_at=now,
        hour12=hour12,
        locale=locale,
        weather=weather_from(states, weather_id, got_forecast, locale),
        events=events_from(got_events, now, hour12, locale),
        people=people_from(states, (config.get("people") or {}).get("entities") or []),
        states=named[0].states if named else states_from(states, config, locale, now, teams),
        named=named,
        alerts=alerts,
        note=note,
        daily_note=daily,
        trip=trip,
        trash=trash,
        packages=packages,
        air=air,
        okwake=wake,
        battery=battery,
        problem=problem,
    )
    return Gathered(face, presence_from(ctx, states, config, display.room_id), watched,
                    changes, teams, got_events, as_read)
