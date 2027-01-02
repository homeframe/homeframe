"""Home or away, said by someone's own phone (#400, docs/APP-MODE.md "Home and away").

Off until a person turns it on in the Homeframe app on their own phone. That
phone then decides by itself whether it is home (its home network, and on an
iPhone its location if they allow it) and says one word here: `home` or
`away`. There is no field for a place, a distance or a time, so none can be
sent; the last word replaces the one before it, and nothing else is kept.

Whose phone it is comes from the app's own key (the panel's token) and the
account the panel belongs to, never from the request: nobody can turn it on,
or speak, for somebody else, an admin included.

**Home Assistant first.** For a person Home Assistant already reports (their
`person.*` is home or in a zone), the phone is not asked and not listened to:
one source each.

**What it is used for, all of it:** the tab that person's app opens on
(api/app_layout.py), and who is home on the household's phones. It is never an
entity: no rule, alert, automation, board choice or permission reads it, so it
can't open, unlock or disarm anything or stand in for a PIN
(tests/integration/test_phone_where.py holds it to that).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, NamedTuple

from homeframe.core.logging import get_logger
from homeframe.storage.json_store import RecordNotFound, StorageError

log = get_logger(__name__)

COLLECTION = "phone_where"
Where = Literal["home", "away"]

#: A phone that has not checked in for this long is not known to be anywhere.
QUIET = timedelta(hours=12)
#: With no address away from home the phone can't say that it left, so its
#: silence is believed much sooner.
QUIET_NO_PUBLIC = timedelta(hours=2)

_UNKNOWN = (None, "", "unknown", "unavailable")


class Refused(Exception):
    """Why this phone can't be the one that says it: words for its person."""


def _store(ctx: Any) -> Any:
    return ctx.store.collection(COLLECTION, current_version=1)


def _record(ctx: Any, user_id: str) -> dict[str, Any] | None:
    try:
        return _store(ctx).get(user_id)
    except (RecordNotFound, StorageError):
        return None


def _valid(ctx: Any, user_id: str, record: dict[str, Any]) -> Any | None:
    """The phone behind a record, or None when it is no longer that person's own app."""
    panel = ctx.panels.get(str(record.get("panel_id") or ""))
    if panel is None or panel.use != "personal" or panel.user_id != user_id:
        return None
    return panel if ctx.users.get(user_id) is not None else None


def sweep(ctx: Any) -> None:
    """Delete what is held for a phone that was removed, became a room's
    screen or is somebody else's now."""
    store = _store(ctx)
    for user_id in store.list_ids():
        record = _record(ctx, user_id)
        if record is not None and _valid(ctx, user_id, record) is None:
            store.delete(user_id)


def _fresh(ctx: Any, panel: Any) -> bool:
    from homeframe.core.public_url import public_url

    try:
        seen = datetime.fromisoformat(str(panel.personal_last_seen))
    except ValueError:
        return False
    if seen.tzinfo is None:
        seen = seen.replace(tzinfo=UTC)
    quiet = QUIET if public_url(getattr(ctx, "settings", None)) else QUIET_NO_PUBLIC
    return datetime.now(UTC) - seen < quiet


def said(ctx: Any, user: Any) -> Where | None:
    """What this person's phone last said, while it still checks in; else None."""
    record = _record(ctx, user.id)
    panel = _valid(ctx, user.id, record) if record else None
    if record is None or panel is None or not _fresh(ctx, panel):
        return None
    state = record.get("state")
    return state if state in ("home", "away") else None


def word(state: dict[str, Any] | None) -> Where | None:
    """What a `person.*` state says: home, away (any other zone), or nothing."""
    value = (state or {}).get("state")
    return None if value in _UNKNOWN else "home" if value == "home" else "away"


def where_of(ctx: Any, user: Any) -> Where | None:
    """Home or away for the tab their app opens on: the admin's test of it,
    then Home Assistant's person, then their phone. None: not known."""
    forced = ctx.presence.forced_away(user.id)
    if forced is not None:
        return "away" if forced else "home"
    entity_id = getattr(user, "person_entity_id", None)
    return (word(ctx.states.get(entity_id)) if entity_id else None) or said(ctx, user)


async def _by_home_assistant(ctx: Any, user: Any) -> bool:
    from homeframe.panels.quick import _state

    entity_id = getattr(user, "person_entity_id", None)
    return bool(entity_id) and word(await _state(ctx, entity_id)) is not None


async def status(ctx: Any, panel: Any, user: Any) -> dict[str, Any]:
    """What this phone is told about itself: whether it is the one that says
    it, what it last said, and whether Home Assistant says it instead (then
    anything held here is deleted)."""
    record = _record(ctx, user.id)
    if await _by_home_assistant(ctx, user):
        if record is not None:
            _store(ctx).delete(user.id)
        return {"on": False, "state": None, "by": "home_assistant"}
    if record is None or record.get("panel_id") != panel.id:
        return {"on": False, "state": None, "by": None}
    return {"on": True, "state": record.get("state"), "by": "phone"}


async def turn_on(ctx: Any, panel: Any, user: Any) -> dict[str, Any]:
    """This phone says it from now on (in place of another phone of theirs)."""
    now = await status(ctx, panel, user)
    if now["by"] == "home_assistant":
        raise Refused("Home Assistant already says whether you're home.")
    if not now["on"]:
        _store(ctx).put(user.id, {"panel_id": panel.id, "state": None})
    return await status(ctx, panel, user)


def turn_off(ctx: Any, panel: Any, user: Any) -> None:
    """Everything held for them through this phone is deleted."""
    record = _record(ctx, user.id)
    if record is not None and record.get("panel_id") == panel.id:
        _store(ctx).delete(user.id)


async def report(ctx: Any, panel: Any, user: Any, state: Where) -> dict[str, Any]:
    """One word from the phone; `on: False` tells a phone that isn't the one
    (any more) to stop. The change is deliberately not logged or audited."""
    now = await status(ctx, panel, user)
    if now["on"] and now["state"] != state:
        _store(ctx).put(user.id, {"panel_id": panel.id, "state": state})
        now["state"] = state
    return now


class Told(NamedTuple):
    """Somebody whose own phone says where they are."""

    user_id: str
    #: Their `person.*`, if they have one.
    entity_id: str | None
    name: str
    where: Where


def household(ctx: Any) -> list[Told]:
    """Everyone whose own phone says where they are, by name."""
    out: list[Told] = []
    for user_id in _store(ctx).list_ids():
        user = ctx.users.get(user_id)
        state = said(ctx, user) if user is not None else None
        if state is not None:
            out.append(Told(user_id, getattr(user, "person_entity_id", None),
                            name_of(ctx, user), state))
    return sorted(out, key=lambda told: told.name.casefold())


def unsure(ctx: Any, state_of: Callable[[str], dict[str, Any] | None]) -> bool:
    """Whether somebody of the house is not known to be home or away: then
    "Nobody's home" would be a guess, and the phones don't say it. Only asked
    where phones speak at all or no Home Assistant person does."""
    told = household(ctx)
    names = {one.name.casefold() for one in told}
    entities = {one.entity_id for one in told if one.entity_id}

    def known(name: str, entity_id: str | None) -> bool:
        return (entity_id in entities or name.casefold() in names
                or (entity_id is not None and word(state_of(entity_id)) is not None))

    for user in filter(None, map(ctx.users.get, ctx.users.list_ids())):
        name = name_of(ctx, user)
        if not known(name, getattr(user, "person_entity_id", None)):
            return True
        names.add(name.casefold())
    # And somebody without an account: a child, say.
    return not all(
        known(person.display_name, person.entity_id or None) for person in ctx.people.list())


def name_of(ctx: Any, user: Any) -> str:
    from homeframe.models.person import person_id_for

    entity_id = getattr(user, "person_entity_id", None)
    person = ctx.people.get(person_id_for(entity_id)) if entity_id else None
    return str((person.display_name if person else "") or user.name or user.id)[:80]
