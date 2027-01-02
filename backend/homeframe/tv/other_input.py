"""Alerts while a TV is on another input (#340): a console, a cable box, another HDMI device.

A TV chip (`show_alert`) is drawn by the Homeframe app on the TV's box. While the set
shows another input, that chip is on a picture nobody sees, and a doorbell reached only
the phones. Each TV can now name where its alerts go while Homeframe isn't the picture
(its config's `other_input`, edited on the admin's TV page):

    other_input: {
      enabled: bool,
      entity: "",          # optional: a Home Assistant entity that says the source
      attribute: "",       # read this attribute ("source" of a media_player); "" its state
      values: [],          # what that value is when another source is on...
      match: "other",      # ...or, "homeframe": the values of Homeframe's own input,
                           #    and anything else is another source
      notify: [],          # notify entities or notify services (a webOS TV's pop-up)
      speaker: "",         # media_player.* (said by tts.speak) or assist_satellite.*
      tts: "",             # the tts entity for a media player ("": the first one)
      flash: [],           # light.* flashed briefly, for urgent alerts only
      phones: [],          # person.* whose phones are told (messages/, deliver=phone)
      non_urgent: "hold",  # hold | phones | popup: what a non-urgent alert does
    }

**Is Homeframe the picture?** (`picture`), per TV, when an alert is sent to it:

1. The set is known to be off (tv/screen_watch.py `current` False): "off", nobody to tell.
2. The entity, when set and Home Assistant has it: a media_player that is off is "off";
   a value that means another source is "other". Homeframe's own input goes on to 3.
3. The app is connected and awake: "homeframe". Its chip shows (over another app on the
   same box too: the app draws over other apps, and tv/acks.py brings it up when not).
4. The app is asleep or not connected but the set is on (screen_watch says so): the set
   shows something else, "other". A Google TV box that slept while a console plays.
5. Anything else: "unknown", nothing sent (most likely the set is off).

Only "other" uses the fallbacks, so a TV showing Homeframe never gets the same alert
twice. **By level** (`urgent`, the house_alert severities): `alert` / `critical`, or the
kinds that are always urgent (doorbell, smoke, leak), go to every target chosen; any other
alert goes where `non_urgent` says: nowhere (held: the chip waits on the TV for when
Homeframe is back), the phones, or only the TV pop-up (`popup`). The speaker and the
lights are never used for a non-urgent one.

Each target hears an alert once (`REPEAT_S`), however many TVs in the room have it, and
again only once it was cleared and raised again.

**While it is still up** (#363): each TV's alerts are kept until cleared or their time
runs out (`seconds`, else `KEEP_S`). One raised while Homeframe was the picture is looked
at again every `RECHECK_S`, so a TV switched to a console a minute later still gets it
through its fallbacks, once. A chip the hub could not deliver (the app offline) to a TV
with the setting on is sent again when that app says hello, marked `resend` (on its home
screen, no pop-up over what plays): a "hold" alert is on the TV when Homeframe is back.

**Its words** are the TV's language (its own, else the house's): a ring of Homeframe's own
says "Someone is at …" in that language (voice/action_words.py `tv_alert.*`), as the TV
app's chip does; what the household or Home Assistant wrote is said as written.
"""

from __future__ import annotations

import asyncio
import math
import time
import uuid
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any

from homeframe.core.errors import Invalid
from homeframe.core.logging import get_logger

log = get_logger(__name__)

#: The config key.
KEY = "other_input"
MATCHES = ("other", "homeframe")
NON_URGENT = ("hold", "phones", "popup")
#: Kinds that are urgent whatever their severity.
URGENT_KINDS = frozenset({"doorbell", "smoke", "leak"})
#: house_alert's severities (and the panels' `critical`) that are urgent.
URGENT_SEVERITIES = frozenset({"alert", "critical"})
#: One target hears one alert once in this long, unless it was cleared in between.
REPEAT_S = 600.0
#: The caller every fallback call is made as (ha/service.py's audit trail).
CALLER = "tv:other-input"
#: A media player in these states is off (as tv/screen_watch.py reads one).
_OFF = {"off", "unavailable", "standby"}
_MAX_LIST = 16
_MAX_TEXT = 255
#: An alert with no time of its own is kept this long for the checks below at most.
KEEP_S = 3600.0
#: How often a TV's alerts still up are looked at again (the picture may have changed).
RECHECK_S = 10.0

DEFAULT: dict[str, Any] = {
    "enabled": False,
    "entity": "",
    "attribute": "",
    "values": [],
    "match": "other",
    "notify": [],
    "speaker": "",
    "tts": "",
    "flash": [],
    "phones": [],
    "non_urgent": "hold",
}


# --- the setting ---------------------------------------------------------------------


def _text(value: Any, field: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise Invalid(f"other_input.{field} must be text")
    return value.strip()[:_MAX_TEXT]


def _entity(value: Any, field: str, domains: Iterable[str] | None = None) -> str:
    entity = _text(value, field)
    if not entity:
        return ""
    domain, _, rest = entity.partition(".")
    if not rest or (domains is not None and domain not in domains):
        wanted = " or ".join(f"{d}.*" for d in domains) if domains else "an entity id"
        raise Invalid(f"other_input.{field} must be {wanted}")
    return entity


def _entities(value: Any, field: str, domains: Iterable[str]) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise Invalid(f"other_input.{field} must be a list")
    out = [_entity(v, field, domains) for v in value]
    out = list(dict.fromkeys(e for e in out if e))
    if len(out) > _MAX_LIST:
        raise Invalid(f"other_input.{field}: at most {_MAX_LIST}")
    return out


def clean(value: Any) -> dict[str, Any] | None:
    """The `other_input` setting as stored; None takes it away. Invalid for a wrong shape."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise Invalid("other_input must be an object")
    enabled = value.get("enabled", False)
    if not isinstance(enabled, bool):
        raise Invalid("other_input.enabled must be true or false")
    match = value.get("match") or "other"
    if match not in MATCHES:
        raise Invalid(f"other_input.match must be one of {', '.join(MATCHES)}")
    non_urgent = value.get("non_urgent") or "hold"
    if non_urgent not in NON_URGENT:
        raise Invalid(f"other_input.non_urgent must be one of {', '.join(NON_URGENT)}")
    raw_values = value.get("values") or []
    if not isinstance(raw_values, list) or not all(isinstance(v, str) for v in raw_values):
        raise Invalid("other_input.values must be a list of text")
    values = list(dict.fromkeys(v.strip()[:_MAX_TEXT] for v in raw_values if v.strip()))
    if len(values) > _MAX_LIST:
        raise Invalid(f"other_input.values: at most {_MAX_LIST}")
    return {
        "enabled": enabled,
        "entity": _entity(value.get("entity"), "entity"),
        "attribute": _text(value.get("attribute"), "attribute"),
        "values": values,
        "match": match,
        "notify": _entities(value.get("notify"), "notify", ("notify",)),
        "speaker": _entity(value.get("speaker"), "speaker", ("media_player", "assist_satellite")),
        "tts": _entity(value.get("tts"), "tts", ("tts",)),
        "flash": _entities(value.get("flash"), "flash", ("light",)),
        "phones": _entities(value.get("phones"), "phones", ("person",)),
        "non_urgent": non_urgent,
    }


def setting_of(cfg: dict[str, Any]) -> dict[str, Any] | None:
    """A TV config's setting when it is on, else None."""
    raw = cfg.get(KEY) if isinstance(cfg, dict) else None
    if not isinstance(raw, dict) or raw.get("enabled") is not True:
        return None
    return {**DEFAULT, **raw}


# --- deciding -------------------------------------------------------------------------


def says_other(setting: dict[str, Any], entity_state: dict[str, Any] | None) -> bool | None:
    """What the chosen entity says: True another source, False Homeframe's input; None
    when there is no entity, no values to match, or no word from it."""
    entity = setting.get("entity") or ""
    if not entity or not isinstance(entity_state, dict):
        return None
    attribute = setting.get("attribute") or ""
    if attribute:
        value = (entity_state.get("attributes") or {}).get(attribute)
    else:
        value = entity_state.get("state")
    if value is None or str(value) in ("unknown", "unavailable", ""):
        return None
    listed = {str(v).casefold() for v in setting.get("values") or []}
    if not listed:
        return None
    found = str(value).strip().casefold() in listed
    return found if setting.get("match", "other") == "other" else not found


def picture(
    setting: dict[str, Any],
    *,
    online: bool,
    state: dict[str, Any],
    set_on: bool | None,
    entity_state: dict[str, Any] | None = None,
) -> str:
    """What the TV shows: "homeframe", "other", "off" or "unknown" (see the module)."""
    if set_on is False:
        return "off"
    entity = setting.get("entity") or ""
    if entity.startswith("media_player.") and isinstance(entity_state, dict) \
            and entity_state.get("state") in _OFF:
        return "off"
    if says_other(setting, entity_state) is True:
        return "other"
    if online and state.get("awake") is not False:
        return "homeframe"
    if set_on is True:
        return "other"
    return "unknown"


def urgent(data: dict[str, Any], severity: str = "") -> bool:
    """Whether a chip's alert is urgent: its severity (or the held alert's), or its kind."""
    level = str(data.get("severity") or severity or "").lower()
    return level in URGENT_SEVERITIES or str(data.get("kind") or "").lower() in URGENT_KINDS


def targets(setting: dict[str, Any], is_urgent: bool) -> list[tuple[str, str]]:
    """(kind, target) for an alert at this level: notify, speaker, flash, phone."""
    notify = [("notify", n) for n in setting.get("notify") or []]
    phones = [("phone", p) for p in setting.get("phones") or []]
    if is_urgent:
        speaker = [("speaker", setting["speaker"])] if setting.get("speaker") else []
        flash = [("flash", light) for light in setting.get("flash") or []]
        return notify + speaker + flash + phones
    chosen = setting.get("non_urgent") or "hold"
    if chosen == "phones":
        return phones
    if chosen == "popup":
        return notify
    return []


def _right_to_left(text: str) -> bool:
    import unicodedata

    return any(unicodedata.bidirectional(ch) in ("R", "AL") for ch in text)


def door_place(door: dict[str, Any], language: str) -> str:
    """The door inside "Someone is at …", as the TV app says it (ChipLogic.doorPlace): the
    door's own name in a language other than English when the household wrote it in that
    language (or in its right-to-left script), else the hub's English place."""
    name = str(door.get("name") or "").strip()
    own_lang = str(door.get("lang") or "").split("-")[0].lower()
    rtl = language == "ar"
    if name and language != "en" and (own_lang == language or (rtl and _right_to_left(name))):
        return name
    return str(door.get("place") or "").strip()


def words_of(data: dict[str, Any], language: str = "en") -> tuple[str, str]:
    """(title, the line said) for a chip: its title, and its message when it adds one. A ring
    of Homeframe's own (`door`) is said in `language` (a bare one, "de"); English else."""
    from homeframe.voice.action_words import render

    door = data.get("door") if isinstance(data.get("door"), dict) else None
    if door is not None and door_place(door, language):
        title = render("tv_alert.door", language, {"place": door_place(door, language)})
        if door.get("test"):
            title = render("tv_alert.test", language, {"words": title})
        return title, title
    title = str(data.get("title") or data.get("key") or "Homeframe").strip()[:200]
    message = str(data.get("message") or "").strip()[:300]
    kind = str(data.get("kind") or "").lower()
    line = title
    if message and message.casefold() not in title.casefold() and message.lower() != kind:
        line = f"{title}. {message}"
    return title, line


def phone_line(data: dict[str, Any], tag: str) -> str:
    """The same line on somebody's phone, in their language: the door's ring; an alert's
    own words stay as the house was told them."""
    door = data.get("door") if isinstance(data.get("door"), dict) else None
    if door is not None and not door.get("test") and door.get("place"):
        from homeframe.messages.words import at_the_door

        return at_the_door(tag, str(door["place"]), str(door.get("name") or "").strip())
    return words_of(data, tag.split("-")[0].lower())[1]


def _alert_key(data: dict[str, Any]) -> str:
    from homeframe.tv.pubsub import chip_key

    # A doorbell's words-only chip is the same ring as its camera chip.
    return chip_key(data).removesuffix("-words")


# --- sending --------------------------------------------------------------------------

EntityState = Callable[[str], Awaitable[dict[str, Any] | None]]
TvSend = Callable[[str, dict[str, Any]], Awaitable[bool]]
#: Alerts kept per TV, at most (as the hub's chips).
_MAX_UP = 64


@dataclass
class _Up:
    """An alert still up on one TV."""

    data: dict[str, Any]
    until: float
    # The hub could not deliver its chip (the app offline): sent again on its hello.
    undelivered: bool = False
    # Sent on to the fallbacks (or there is nothing for this TV to do): not looked at again.
    handed: bool = False


class OtherInput:
    """Sends a TV's alerts to its fallbacks while Homeframe isn't the picture."""

    def __init__(
        self,
        ctx: Any,
        *,
        clock: Callable[[], float] = time.monotonic,
        tv_row: Callable[[str], dict[str, Any] | None] | None = None,
        online: Callable[[str], bool] | None = None,
        set_on: Callable[[str], bool | None] | None = None,
        entity_state: EntityState | None = None,
        send_tv: TvSend | None = None,
    ) -> None:
        self._ctx = ctx
        self._clock = clock
        self._tv_row = tv_row or _tv_row
        self._online = online or _online
        self._set_on = set_on or _set_on
        self._entity_state = entity_state or _held_state(ctx)
        self._send_tv = send_tv or _send_tv
        # (target kind, target, alert key) -> when it was told.
        self._told: dict[tuple[str, str, str], float] = {}
        # Each TV's alerts still up (tv id -> alert key -> it), for RECHECK_S and hello.
        self._up: dict[str, dict[str, _Up]] = {}
        self._tasks: set[asyncio.Task] = set()
        self._watching: asyncio.Task | None = None
        self.recheck_s = RECHECK_S
        #: What was sent, newest last: for the tests and the log.
        self.sent: list[dict[str, Any]] = []

    # The hub's `after_command` (tv/server.py): each command a broadcast was for.
    def after_command(self, tv_id: str, message: dict[str, Any], delivered: bool) -> None:
        action = message.get("action")
        data = message.get("data") if isinstance(message.get("data"), dict) else {}
        if action == "clear_alert":
            self.cleared(_alert_key(data))
        elif action == "show_alert":
            self.consider(tv_id, data, undelivered=not delivered)

    def cleared(self, key: str) -> None:
        for told in [k for k in self._told if k[2] == key]:
            del self._told[told]
        for ups in self._up.values():
            ups.pop(key, None)

    def consider(self, tv_id: str, data: dict[str, Any], *, undelivered: bool = False) -> None:
        """An alert chip for this TV: sent on to its fallbacks if it needs them (a task),
        and kept while it is up (the TV may switch to another input later)."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._keep(tv_id, data, undelivered)
        task = loop.create_task(self.handle(tv_id, data))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _watch_soon(self) -> None:
        """Look again every RECHECK_S while an alert is left to look at (one task)."""
        if self._watching is not None and not self._watching.done():
            return
        try:
            self._watching = asyncio.get_running_loop().create_task(self._watch())
        except RuntimeError:
            return

    def close(self) -> None:
        """Stop looking again (the server stopping; a test's end)."""
        for task in [*self._tasks, *([self._watching] if self._watching else [])]:
            task.cancel()

    def _keep(self, tv_id: str, data: dict[str, Any], undelivered: bool) -> None:
        if data.get("resend"):
            return  # a chip sent again on a hello: already kept, or nothing new
        now = self._clock()
        seconds = data.get("seconds")
        life = float(seconds) if isinstance(seconds, int | float) and seconds > 0 else KEEP_S
        ups = self._up.setdefault(tv_id, {})
        key = _alert_key(data)
        had = ups.pop(key, None)
        ups[key] = _Up(data=dict(data), until=now + life, undelivered=undelivered,
                       handed=bool(had and had.handed))
        while len(ups) > _MAX_UP:
            ups.pop(next(iter(ups)))

    def _prune(self) -> None:
        now = self._clock()
        for tv_id in list(self._up):
            ups = {k: up for k, up in self._up[tv_id].items() if up.until > now}
            if ups:
                self._up[tv_id] = ups
            else:
                del self._up[tv_id]

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(self.recheck_s)
            if not await self.recheck():
                return

    async def recheck(self) -> bool:
        """Look again at each alert still up that no fallback has had yet: a TV switched to
        a console since. True while any is left to look at."""
        self._prune()
        for tv_id, ups in list(self._up.items()):
            for up in list(ups.values()):
                if not up.handed:
                    await self.handle(tv_id, up.data)
        return any(not up.handed for ups in self._up.values() for up in ups.values())

    async def hello(self, tv_id: str) -> list[str]:
        """The TV's app said hello: the chips the hub could not give it while it was offline,
        sent again (`resend`), when its setting is on. The keys sent. Never raises."""
        try:
            return await self._hello(tv_id)
        except Exception:  # noqa: BLE001 - a hello never fails on this
            log.exception("tv_other_input_hello_failed", tv=tv_id)
            return []

    async def _hello(self, tv_id: str) -> list[str]:
        from homeframe.tv.pubsub import chip_key

        self._prune()
        missed = [up for up in (self._up.get(tv_id) or {}).values() if up.undelivered]
        if not missed:
            return []
        row = self._tv_row(tv_id)
        if not row or setting_of(row.get("config") or {}) is None:
            return []
        # The alert rules' chips go to every TV on its hello already (tv_api.py).
        watcher = getattr(self._ctx, "alert_watcher", None)
        ruled = {chip_key(c.get("data") or {}) for c in watcher.tv_chips()} \
            if watcher is not None and hasattr(watcher, "tv_chips") else set()
        now = self._clock()
        sent: list[str] = []
        for up in missed:
            data = {**up.data, "resend": True}
            key = chip_key(data)
            if key in ruled:
                up.undelivered = False
                continue
            if isinstance(data.get("seconds"), int | float) and data["seconds"] > 0:
                data["seconds"] = max(1, math.ceil(up.until - now))
            message = {"type": "command", "id": uuid.uuid4().hex[:12],
                       "action": "show_alert", "data": data}
            if await self._send_tv(tv_id, message):
                up.undelivered = False
                sent.append(key)
        if sent:
            log.info("tv_other_input_resent", tv=tv_id, keys=sent)
        return sent

    async def handle(self, tv_id: str, data: dict[str, Any]) -> list[tuple[str, str]]:
        """Decide and send; the (kind, target) pairs told. Never raises."""
        try:
            seen, told = await self._handle(tv_id, data)
        except Exception:  # noqa: BLE001 - the chip went to the TV regardless
            log.exception("tv_other_input_failed", tv=tv_id)
            return []
        up = (self._up.get(tv_id) or {}).get(_alert_key(data))
        if up is not None:
            if seen in ("other", "none"):
                up.handed = True
            else:
                self._watch_soon()
        return told

    async def _handle(self, tv_id: str,
                      data: dict[str, Any]) -> tuple[str, list[tuple[str, str]]]:
        row = self._tv_row(tv_id)
        if not row:
            return "none", []
        setting = setting_of(row.get("config") or {})
        if setting is None:
            return "none", []
        entity = setting.get("entity") or ""
        entity_state = await self._entity_state(entity) if entity else None
        seen = picture(
            setting,
            online=self._online(tv_id),
            state=row.get("state") or {},
            set_on=self._set_on(tv_id),
            entity_state=entity_state,
        )
        if seen != "other":
            log.debug("tv_other_input_not_needed", tv=tv_id, picture=seen)
            return seen, []
        key = _alert_key(data)
        is_urgent = urgent(data, self._held_severity(str(data.get("key") or "")))
        now = self._clock()
        self._told = {k: t for k, t in self._told.items() if now - t < REPEAT_S}
        told: list[tuple[str, str]] = []
        language = self.language_of(row)
        title, line = words_of(data, language)
        for kind, target in targets(setting, is_urgent):
            if (kind, target, key) in self._told:
                continue
            self._told[(kind, target, key)] = now
            if await self._send(kind, target, setting, title, line, is_urgent, language,
                                phone=lambda tag: phone_line(data, tag)):
                told.append((kind, target))
                self.sent.append({"tv": tv_id, "key": key, "kind": kind, "target": target})
        log.info("tv_other_input_alert", tv=tv_id, key=key, urgent=is_urgent,
                 told=[f"{k}:{t}" for k, t in told])
        return seen, told

    def language_of(self, row: dict[str, Any]) -> str:
        """The language a TV's alerts are said in, bare ("de"): its own, else the house's."""
        from homeframe.voice.action_words import language_of

        try:
            from homeframe.core.locale import house_locale

            appearance = getattr(self._ctx, "appearance", None)
            if appearance is None:
                return "en"
            cfg = row.get("config") or {}
            screen = cfg.get("locale") if isinstance(cfg.get("locale"), str) else None
            return language_of(house_locale(appearance.get(), screen=screen)) or "en"
        except Exception:  # noqa: BLE001 - English, as before
            log.debug("tv_other_input_language_failed", tv=row.get("id"))
            return "en"

    async def try_it(self, tv_id: str, setting: dict[str, Any]) -> list[dict[str, Any]]:
        """A short test through every target chosen (the admin's Try it): each one once,
        as an urgent alert would reach it. What each did."""
        row = self._tv_row(tv_id) or {"id": tv_id}
        language = self.language_of(row)
        from homeframe.voice.action_words import render

        name = str(row.get("name") or row.get("room") or tv_id)
        title = render("tv_alert.try.title", language, {})
        line = render("tv_alert.try.line", language, {"tv": name})
        out = []
        for kind, target in targets({**DEFAULT, **setting}, True):
            ok = await self._send(
                kind, target, setting, title, line, False, language,
                phone=lambda tag: render("tv_alert.try.line", tag.split("-")[0], {"tv": name}))
            out.append({"kind": kind, "target": target, "ok": ok})
        log.info("tv_other_input_tried", tv=tv_id,
                 told=[f"{o['kind']}:{o['target']}:{'ok' if o['ok'] else 'failed'}" for o in out])
        return out

    def _held_severity(self, key: str) -> str:
        """The severity of the house alert this chip is for (a chip from Home Assistant
        names only its kind)."""
        house = getattr(self._ctx, "house", None)
        alert = getattr(house, "alerts", {}).get(key) if house is not None else None
        return str(getattr(alert, "severity", "") or "")

    async def _send(self, kind: str, target: str, setting: dict[str, Any], title: str,
                    line: str, is_urgent: bool, language: str = "en", *,
                    phone: Callable[[str], str] | None = None) -> bool:
        try:
            if kind == "notify":
                return await self._notify(target, title, line)
            if kind == "speaker":
                from homeframe.moments.doorbell import speak

                why = await speak(self._ctx, target, setting.get("tts") or "", line,
                                  caller=CALLER, what="other-input", language=language)
                return why is None
            if kind == "flash":
                return await self._call("light", "turn_on", {"flash": "short"},
                                        {"entity_id": target})
            if kind == "phone":
                from homeframe.messages import words
                from homeframe.messages.service import messages_of

                # Their phone: their language, not the TV's.
                if phone is not None:
                    line = phone(words.person_tag(self._ctx, target))
                messages_of(self._ctx).send(text=line, person=target, deliver="phone",
                                            hours=1, urgent=is_urgent, sender="Homeframe")
                return True
        except Exception as exc:  # noqa: BLE001 - one target is not the others
            log.info("tv_other_input_target_failed", kind=kind, target=target,
                     error=str(exc)[:200])
        return False

    async def _notify(self, target: str, title: str, line: str) -> bool:
        """A notify entity (`notify.send_message`) or a notify service, as Home Assistant
        has it: LG webOS's `notify.<tv>` shows a pop-up over any input."""
        name = target.removeprefix("notify.")
        registry = getattr(self._ctx, "registry", None)
        services = (getattr(registry, "services", None) or {}).get("notify") or ()
        get_entity = getattr(registry, "get_entity", None)
        is_entity = name not in services and get_entity is not None \
            and get_entity(target) is not None
        if is_entity:
            return await self._call("notify", "send_message",
                                    {"title": title, "message": line}, {"entity_id": target})
        return await self._call("notify", name, {"title": title, "message": line}, None)

    async def _call(self, domain: str, service: str, data: dict[str, Any],
                    target: dict[str, Any] | None) -> bool:
        services = getattr(self._ctx, "services", None)
        if services is None:
            return False
        result = await services.call(domain, service, service_data=data, target=target,
                                     caller=CALLER)
        if not getattr(result, "ok", False):
            log.info("tv_other_input_call_failed", service=f"{domain}.{service}",
                     error=str(getattr(result, "error", ""))[:200])
            return False
        return True


def _tv_row(tv_id: str) -> dict[str, Any] | None:
    from homeframe.tv import store as db

    rows = db.q("select * from tvs where id = ?", tv_id)
    return db.tv_row(rows[0]) if rows else None


def _online(tv_id: str) -> bool:
    from homeframe.tv.pubsub import hub

    return hub.online(tv_id)


def _set_on(tv_id: str) -> bool | None:
    from homeframe.tv import screen_watch

    return screen_watch.current.get(tv_id)


async def _send_tv(tv_id: str, message: dict[str, Any]) -> bool:
    from homeframe.tv.pubsub import hub

    return await hub.send(tv_id, message)


def _held_state(ctx: Any) -> EntityState:
    """An entity's full state from the live state store, streaming from the first ask."""
    held: set[str] = set()

    async def state(entity_id: str) -> dict[str, Any] | None:
        states = getattr(ctx, "states", None)
        ha = getattr(ctx, "ha", None)
        if states is None or not getattr(ha, "is_connected", False):
            return None
        if entity_id not in held:
            await states.acquire([entity_id], wait_timeout=0.5)
            held.add(entity_id)
        return states.get(entity_id)

    return state
