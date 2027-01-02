"""A room's "Guest staying" switch by voice (#410): "guest mode on in the
office", "a guest is staying in the office", "turn off guest mode".

The integration's `HomeframeGuestStaying` intent lands here through
`voice/action` (`action: guest_stay`, with `state` "on" or "off", the `room`
as said, and a `duration` as said). With no room said it is the room it was
said in. A Kid or Guest screen's voice switches its own room only.
"""

from __future__ import annotations

from typing import Any

from homeframe.core.logging import get_logger
from homeframe.voice.action_words import Said

log = get_logger(__name__)

INTENT = "HomeframeGuestStaying"


def _no(speech: str) -> dict[str, Any]:
    return {"handled": True, "ok": False, "speech": speech}


def _room(ctx: Any, said: str, offered: list[str]) -> str | None:
    """The room `said` names: by its id or name, "the" and "room" or not."""
    words = " ".join(said.casefold().replace("_", " ").split())
    for prefix in ("in the ", "in ", "the ", "my ", "our "):
        words = words.removeprefix(prefix)
    if not words:
        return None
    names = {room.id: room.name for room in ctx.panels.list_rooms()}

    def same(text: str) -> bool:
        text = " ".join(text.casefold().replace("_", " ").split())
        return text == words or f"{text} room" == words or text == f"{words} room"

    found = [r for r, n in names.items() if same(r) or same(str(n))]
    return next((r for r in found if r in offered), found[0] if found else None)


def guest_stay_by_voice(ctx: Any, body: dict[str, Any], caller: Any, *, here: str | None,
                        held: bool) -> dict[str, Any]:
    """Turn the room's stay on or off, or say why not. `here`: the room it was
    said in; `held`: a Kid or Guest screen's voice (its own room only)."""
    from datetime import timedelta

    from homeframe.guest_stay.service import MAX_STAY, StayError, guest_stays_of
    from homeframe.voice.grant import clock
    from homeframe.voice.grant_words import duration
    from homeframe.voice.scoped import _now

    stays = guest_stays_of(ctx)
    if not stays.on():
        return _no(Said("guestStay.off"))
    offered = stays.offered()
    said = " ".join(str(body.get("room") or "").split())
    room = _room(ctx, said, offered) if said else here
    if room is None:
        return _no(Said("guestStay.notFound", room=said) if said else Said("guestStay.which"))
    name = stays.room_view(room)["name"]
    if room not in offered:
        return _no(Said("guestStay.notOffered", room=name))
    if held and room != here:
        return _no(Said("guestStay.ownRoom"))
    on = str(body.get("state") or "on").strip().casefold() not in ("off", "resume")
    by = f"voice:{getattr(caller, 'actor', '') or 'satellite'}"
    try:
        if not on:
            stays.end(room, by=by)
            _audit(ctx, caller, room, "off", None)
            return {"handled": True, "ok": True, "speech": Said("guestStay.ended", room=name)}
        until = None
        length_said = str(body.get("duration") or "").strip()
        if length_said:
            length = duration(length_said)
            if length is None:
                days = _days(length_said)
                length = timedelta(days=days) if days else None
            if length is None:
                return _no(Said("grant.howLong"))
            if length > MAX_STAY:
                return _no(Said("guestStay.tooLong"))
            until = _now() + length
        view = stays.start(room, by=by, until=until)
    except StayError as exc:
        log.info("guest_stay_voice_refused", room=room, code=exc.code)
        return _no(Said("guestStay.failed"))
    _audit(ctx, caller, room, "on", view.get("until"))
    from datetime import datetime

    end = datetime.fromisoformat(view["until"]) if view.get("until") else None
    return {"handled": True, "ok": True, "until": view.get("until"),
            "speech": Said("guestStay.started", room=name, time=clock(end)) if end
            else Said("guestStay.startedOpen", room=name)}


_NUMBERS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
            "seven": 7, "a couple of": 2, "a few": 3}


def _days(words: str) -> int | None:
    """"two nights", "3 days", "a week": how many days, else None."""
    said = " ".join(words.casefold().removeprefix("for ").split())
    if said in ("a week", "one week", "the week"):
        return 7
    for unit in (" nights", " night", " days", " day"):
        if said.endswith(unit):
            count = said[: -len(unit)].strip()
            if count.isdigit():
                return int(count)
            return _NUMBERS.get(count)
    if said in ("tonight", "the night", "overnight"):
        return None
    return None


def _audit(ctx: Any, caller: Any, room: str, state: str, until: str | None) -> None:
    audit = getattr(ctx, "audit", None)
    if audit is None:
        return
    try:
        audit.record(actor=getattr(caller, "actor", "voice"), action=f"guest_stay.{state}",
                     target=room, detail={"via": "voice", "until": until},
                     request=getattr(caller, "request", None))
    except Exception:  # noqa: BLE001 - the trail is never worth a failed answer
        log.exception("voice_guest_stay_audit_failed")
