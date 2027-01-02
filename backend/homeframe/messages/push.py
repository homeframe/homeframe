"""A message to a person, as a notification on their phone (docs/MESSAGES.md,
"Notifications on their phone").

Homeframe's own app checks for messages on its own (panels/personal.py); this
is the instant path, through a notification service the person picked under
People → the person (models/person.py `PersonPush`), one or both of:

- **the Home Assistant app**: its `notify.mobile_app_<device>` service, over
  Home Assistant's own push (no Firebase of ours). The notification has a
  **Got it** button (Home Assistant fires `mobile_app_notification_action`,
  heard here) and taps through to Homeframe;
- **ntfy**: a topic on the house's ntfy server or ntfy.sh, with an optional
  access token kept in the secret store. Its **Got it** is an HTTP action
  straight to Homeframe.

A message goes out when route.py first sends it to their phone (a `push`
delivery), once: `Message.pushed` survives a restart. Whether it may is their
"Send to the phone" choice (`PersonPush.when`, route.py `push_allowed`):
always, only while they are away, or only an urgent one; one sent to their
phone on purpose always may. Its words are always
in it: the phone is theirs (the privacy setting is for shared screens). An
urgent one is sent at high priority. Seen anywhere, the Home Assistant
notification is taken off the phone (`clear_notification`).

The doorbell's message also carries the door camera's picture and the quick
replies (door.py has what and why; here is how it is sent). The words never
wait on the picture's way to the phone: the Home Assistant app is sent the
words, then the same notification again, quietly, with the picture (an iPhone
shows nothing until it has read the picture, which away from home may be half
a minute of trying). An ntfy server is given one message with both when the
camera and the server are quick (`PICTURE_GRACE` and `UPLOAD_GRACE`, two
seconds at most), else the words, then the picture in their place.

Tapping it opens their Homeframe app when one is paired to them (a
`homeframe://message/<id>` link the app marks seen), else the house's public
address through a signed link that marks it seen and goes on to their board.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Awaitable, Callable, Coroutine
from typing import TYPE_CHECKING, Any

from homeframe.core.logging import get_logger
from homeframe.messages import door, words, world

if TYPE_CHECKING:
    from homeframe.messages import route as router
    from homeframe.messages.model import Message

log = get_logger(__name__)

ACTION_EVENT = "mobile_app_notification_action"
ACTION_PREFIX = "HOMEFRAME_SEEN_"
#: A quick reply at the door: this, the message's id, `_` and the button's key.
REPLY_PREFIX = "HOMEFRAME_DOOR_"
#: Only these carry a picture and replies: one person's phone, not a group's.
PHONE_SERVICE = "notify.mobile_app_"
TAG_PREFIX = "homeframe-msg-"
LINK_KEY = "messages.link_key"
APP_PACKAGE = "app.homeframe.tablet"
NTFY_TOKEN_KEY = "people.{person_id}.ntfy_token"  # noqa: S105 - a key name, not a secret
NTFY_TIMEOUT = 10.0
#: How long ntfy's words wait for the door's picture, and then for the server
#: to take it, before they go without.
PICTURE_GRACE = 1.0
UPLOAD_GRACE = 1.0

# (url, json body, headers) -> HTTP status; tests swap in a fake ntfy.
NtfyPost = Callable[[str, dict[str, Any], dict[str, str]], Awaitable[int]]
# (url, a file's bytes, headers) -> HTTP status.
NtfyPut = Callable[[str, bytes, dict[str, str]], Awaitable[int]]


def ntfy_token_key(person_id: str) -> str:
    return NTFY_TOKEN_KEY.format(person_id=person_id)


async def _post(url: str, body: dict[str, Any], headers: dict[str, str]) -> int:
    import httpx

    async with httpx.AsyncClient(timeout=NTFY_TIMEOUT, follow_redirects=False) as client:
        response = await client.post(url, json=body, headers=headers)
        return response.status_code


async def _put(url: str, body: bytes, headers: dict[str, str]) -> int:
    import httpx

    async with httpx.AsyncClient(timeout=NTFY_TIMEOUT, follow_redirects=False) as client:
        response = await client.put(url, content=body, headers=headers)
        return response.status_code


def link_key(ctx: Any) -> str:
    """The key that signs the "opened" links (made on first use)."""
    store = ctx.secrets
    key = store.get(LINK_KEY)
    if not key:
        key = secrets.token_urlsafe(32)
        store.set(LINK_KEY, key)
    return key


def sign(ctx: Any, message_id: str) -> str:
    return hmac.new(link_key(ctx).encode(), message_id.encode(), hashlib.sha256).hexdigest()[:32]


def signed(ctx: Any, message_id: str, given: str) -> bool:
    return bool(given) and hmac.compare_digest(sign(ctx, message_id), given)


def public_base(ctx: Any) -> str | None:
    """The house's public address (core/public_url.py), else None."""
    from homeframe.core.public_url import public_url

    settings = getattr(ctx, "settings", None)
    return public_url(settings) if settings is not None else None


def has_app(ctx: Any, entity_id: str) -> bool:
    """A Homeframe app is paired as theirs (#90)."""
    from homeframe.rules.presence import VIEWER_KEY_PREFIX

    keys = world.phones_of(ctx).get(entity_id, [])
    return any(not key.startswith(VIEWER_KEY_PREFIX) for key in keys)


def opened_link(ctx: Any, message_id: str) -> str | None:
    base = public_base(ctx)
    if base is None:
        return None
    return f"{base}/api/messages/{message_id}/opened?k={sign(ctx, message_id)}"


def tap_targets(ctx: Any, message: Message) -> dict[str, str | None]:
    """Where a tap goes: their app (for Home Assistant's notification as an
    Android intent, for ntfy as the link), else the signed public link."""
    if has_app(ctx, message.to):
        deep = f"homeframe://message/{message.id}"
        intent = f"intent://message/{message.id}#Intent;scheme=homeframe;package={APP_PACKAGE};end"
        return {"ha": intent, "ntfy": deep, "ios": opened_link(ctx, message.id)}
    link = opened_link(ctx, message.id)
    return {"ha": link, "ntfy": link, "ios": link}


def title_of(ctx: Any, message: Message) -> str:
    """The notification's title, in the language of the person it is for."""
    tag = words.person_tag(ctx, message.to)
    return words.say(tag, "from", name=message.sender) if message.sender \
        else words.say(tag, "for_you")


def got_it(ctx: Any, message: Message) -> str:
    return words.say(words.person_tag(ctx, message.to), "got_it")


def ha_payload(ctx: Any, message: Message, note: door.DoorNote | None = None) -> dict[str, Any]:
    """The `notify.mobile_app_*` call's data (Home Assistant Companion); with
    `note`, the door's quick replies before Got it."""
    tap = tap_targets(ctx, message)
    data: dict[str, Any] = {
        "tag": f"{TAG_PREFIX}{message.id}",
        "group": "homeframe-messages",
        "actions": [
            *({"action": f"{REPLY_PREFIX}{message.id}_{key}", "title": reply}
              for key, reply in (note.replies if note is not None else ())),
            {"action": f"{ACTION_PREFIX}{message.id}", "title": got_it(ctx, message)},
        ],
    }
    if tap["ha"]:
        data["clickAction"] = tap["ha"]
    if tap["ios"]:
        data["url"] = tap["ios"]
    if message.urgent:
        data.update(
            {"priority": "high", "ttl": 0, "push": {"interruption-level": "time-sensitive"}}
        )
    return {"title": title_of(ctx, message), "message": message.text, "data": data}


def quietly(payload: dict[str, Any], **more: Any) -> dict[str, Any]:
    """The same notification again, in place of the one on the phone (its tag),
    with `more` in it and no second sound: `alert_once` is Android's way,
    `passive` and no sound an iPhone's."""
    data = {**payload["data"], "alert_once": True,
            "push": {"interruption-level": "passive", "sound": "none"}, **more}
    return {**payload, "data": data}


def ntfy_payload(ctx: Any, message: Message, topic: str,
                 note: door.DoorNote | None = None) -> dict[str, Any]:
    """ntfy's JSON publish body (https://docs.ntfy.sh/publish/#publish-as-json);
    with `note`, the door's quick replies before Got it, and a sequence id, so
    the picture can take its place."""
    tap = tap_targets(ctx, message)
    body: dict[str, Any] = {
        "topic": topic,
        "title": title_of(ctx, message),
        "message": message.text,
        "priority": 5 if message.urgent else 3,
        "tags": ["speech_balloon"],
    }
    if tap["ntfy"]:
        body["click"] = tap["ntfy"]
    seen = opened_link(ctx, message.id)
    if seen:
        body["actions"] = [
            {"action": "http", "label": got_it(ctx, message), "url": seen, "method": "POST",
             "clear": True}
        ]
    if note is not None:
        body["sequence_id"] = f"{TAG_PREFIX}{message.id}"
        base = public_base(ctx)
        if base is not None and note.replies:
            body["actions"] = [
                *({"action": "http", "label": reply, "method": "POST", "clear": True,
                   "url": f"{base}/api/messages/{message.id}/reply?k={key}"}
                  for key, reply in note.replies),
                *body.get("actions", []),
            ]
    return body


def _header(value: str) -> str:
    """A header ntfy reads back whole: as it is, or RFC 2047 for anything but
    plain ASCII (https://docs.ntfy.sh/publish/#message-title)."""
    value = " ".join(value.split())
    if value.isascii():
        return value
    return f"=?UTF-8?B?{base64.b64encode(value.encode()).decode()}?="


def ntfy_picture_headers(body: dict[str, Any], still: door.Still, *, quiet: bool) -> dict[str, str]:
    """`ntfy_payload`'s message as the headers of a file sent to the topic
    (https://docs.ntfy.sh/publish/#attach-local-file). `quiet`: the words made
    their sound already."""
    headers = {
        "Title": _header(body["title"]),
        "Message": _header(body["message"]),
        "Priority": "2" if quiet else str(body["priority"]),
        "Tags": ",".join(body["tags"]),
        "Filename": f"door.{still.suffix}",
        "Content-Type": still.kind,
        "X-Sequence-ID": body["sequence_id"],
    }
    if body.get("click"):
        headers["Click"] = body["click"]
    if body.get("actions"):
        headers["Actions"] = json.dumps(body["actions"])
    return headers


class PushService:
    def __init__(self, ctx: Any, service: Any, *, post: NtfyPost | None = None,
                 put: NtfyPut | None = None) -> None:
        self._ctx = ctx
        self._service = service
        self._post: NtfyPost = post or _post
        self._put: NtfyPut = put or _put
        self._clock: Callable[[], float] = time.time
        # The doorbell's messages: what each carries besides its words (door.py).
        self._notes: dict[str, door.DoorNote] = {}
        self.pictures = door.PictureLinks()
        # The last messages a reply was said for: a press heard again is no news.
        self._replied: list[str] = []
        # message id -> the services it went to (or is going to).
        self._sent: dict[str, set[str]] = {}
        self._tasks: set[asyncio.Task] = set()
        self._subscribed = False

    async def start(self) -> None:
        client = getattr(self._ctx, "ha", None)
        if client is None or self._subscribed:
            return
        try:
            await client.subscribe(self.on_action, event_type=ACTION_EVENT)
            self._subscribed = True
        except Exception as exc:  # noqa: BLE001 - notifications still go; Got it waits
            log.info("message_push_watch_failed", error=str(exc))

    async def settle(self) -> None:
        """Wait for every send in flight (tests)."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)
            # Gathering only finished tasks never yields (Python 3.12), and what
            # takes them off the list runs on the loop: this would spin forever.
            await asyncio.sleep(0)

    def _spawn(self, coro: Coroutine[Any, Any, None]) -> None:
        try:
            task = asyncio.get_running_loop().create_task(coro)
        except RuntimeError:
            coro.close()  # no loop (a synchronous caller): nothing can be sent
            return
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # --- the tick's observer -----------------------------------------------------

    def carry(self, message_id: str, note: door.DoorNote) -> None:
        """The doorbell's message carries this too, for as long as it is live."""
        self._notes[message_id] = note

    def observe(self, messages: dict[str, Message], routes: dict[str, router.Route]) -> None:
        self.pictures.sweep()
        for message_id in list(self._notes):
            message = messages.get(message_id)
            if message is None or not message.live:
                del self._notes[message_id]
                self.pictures.forget(message_id)
        for message_id, found in routes.items():
            message = messages.get(message_id)
            if message is None or not found.pushed or message_id in self._sent:
                continue
            if message.pushed:  # sent before a restart
                self._sent[message_id] = set(message.pushed)
                continue
            self._sent[message_id] = set()
            self._spawn(self._send(message))
        for message_id in list(self._sent):
            message = messages.get(message_id)
            if message is not None and message.live:
                continue
            went = self._sent.pop(message_id)
            if message is not None and "ha" in went:
                self._spawn(self._clear(message))

    # --- sending -------------------------------------------------------------------

    def _push_of(self, entity_id: str) -> tuple[Any, Any]:
        record = world.record_of(self._ctx, entity_id)
        return record, getattr(record, "push", None)

    def _live(self, message: Message) -> bool:
        now = self._service.message(message.id)
        return now is not None and now.live

    async def _send(self, message: Message) -> None:
        record, push = self._push_of(message.to)
        if push is None:
            return
        note = self._notes.get(message.id)
        ha_note = note if (push.ha_notify or "").startswith(PHONE_SERVICE) else None
        ntfy_note = note if push.ntfy_door else None
        went: list[str] = []
        if push.ha_notify and await self._send_ha(push.ha_notify, message, ha_note):
            went.append("ha")
            if ha_note is not None and ha_note.picture is not None:
                self._spawn(self._ha_picture(push.ha_notify, message, ha_note))
        if push.ntfy and await self._send_ntfy(record, push, message, ntfy_note):
            went.append("ntfy")
        self._sent.setdefault(message.id, set()).update(went)
        if went:
            log.info("message_pushed", id=message.id, via=went)
            self._service.mark_pushed(message.id, went)

    async def _call_notify(self, service: str, message: Message, data: dict[str, Any]) -> bool:
        ha = getattr(self._ctx, "ha", None)
        if ha is None or not getattr(ha, "is_connected", False):
            log.info("message_push_ha_offline", id=message.id)
            return False
        try:
            await ha.send_command(
                "call_service",
                domain="notify",
                service=service.removeprefix("notify."),
                service_data=data,
            )
        except Exception as exc:  # noqa: BLE001 - the app's own check is the fallback
            log.info("message_push_ha_failed", id=message.id, error=str(exc)[:200])
            return False
        return True

    async def _send_ha(self, service: str, message: Message,
                       note: door.DoorNote | None = None) -> bool:
        return await self._call_notify(service, message, ha_payload(self._ctx, message, note))

    async def _ha_picture(self, service: str, message: Message, note: door.DoorNote) -> None:
        """The notification again with the door's picture in it, once there is
        one and while the message still waits."""
        assert note.picture is not None
        entity_id = await note.picture.ha_entity()
        more: dict[str, Any] = {}
        if entity_id is not None:
            # `image` is the picture on both; `entity_id` an iPhone's live
            # camera when the notification is opened.
            more = {"image": f"/api/camera_proxy/{entity_id}", "entity_id": entity_id}
        else:
            base = public_base(self._ctx)
            still = await note.picture.still() if base is not None else None
            if still is not None and self._live(message):
                name = self.pictures.make(message.id, still)
                more = {"image": f"{base}/api/messages/{message.id}/picture/{name}"}
        if not more or note.pressed or not self._live(message):
            return
        await self._call_notify(
            service, message, quietly(ha_payload(self._ctx, message, note), **more))
        if not self._live(message):
            # Seen while it was on its way: taken off again.
            self.pictures.forget(message.id)
            await self._clear(message)

    async def _send_ntfy(self, record: Any, push: Any, message: Message,
                         note: door.DoorNote | None = None) -> bool:
        headers: dict[str, str] = {}
        token = self._ctx.secrets.get(ntfy_token_key(record.id))
        if token:
            headers["Authorization"] = f"Bearer {token}"
        url = push.ntfy_url.rstrip("/")
        # What Settings -> Integrations says about ntfy (messages/delivery.py).
        health = getattr(self._ctx, "ntfy_health", None)
        topic = f"{url}/{push.ntfy_topic}"
        body = ntfy_payload(self._ctx, message, push.ntfy_topic, note)
        picture = note.picture if note is not None else None
        if picture is not None:
            still = await picture.still(PICTURE_GRACE)
            if still is not None:
                took = await self._ntfy_picture(topic, body, still, headers, UPLOAD_GRACE)
                if took:
                    if health is not None:
                        health.delivered(url, record.id)
                    return True
                if took is False:
                    picture = None  # it takes no files: the words alone
        try:
            status = await self._post(url, body, headers)
        except Exception as exc:  # noqa: BLE001 - the app's own check is the fallback
            log.info("message_push_ntfy_failed", id=message.id, error=type(exc).__name__)
            if health is not None:
                health.failed(url, error=exc, person_id=record.id)
            return False
        if status >= 300:
            log.info("message_push_ntfy_refused", id=message.id, status=status)
            if health is not None:
                health.failed(url, status=status, person_id=record.id)
            return False
        if health is not None:
            health.delivered(url, record.id)
        if picture is not None:
            self._spawn(self._ntfy_picture_late(topic, body, picture, headers, message, note))
        return True

    async def _ntfy_picture(self, topic: str, body: dict[str, Any], still: door.Still,
                            headers: dict[str, str], within: float, *,
                            quiet: bool = False) -> bool | None:
        """The message with its picture, as one. True: taken; False: refused
        (a server without attachments); None: no answer in time."""
        sent = {**headers, **ntfy_picture_headers(body, still, quiet=quiet)}
        try:
            status = await asyncio.wait_for(self._put(topic, still.body, sent), within)
        except Exception as exc:  # noqa: BLE001 - the words go alone
            log.info("message_push_ntfy_picture_failed", error=type(exc).__name__)
            return None
        if status >= 300:
            log.info("message_push_ntfy_picture_refused", status=status)
            return False
        return True

    async def _ntfy_picture_late(self, topic: str, body: dict[str, Any],
                                 picture: door.RingPicture, headers: dict[str, str],
                                 message: Message, note: door.DoorNote | None) -> None:
        still = await picture.still()
        if still is None or not self._live(message) or (note is not None and note.pressed):
            return
        await self._ntfy_picture(topic, body, still, headers, NTFY_TIMEOUT, quiet=True)

    async def _clear(self, message: Message) -> None:
        _record, push = self._push_of(message.to)
        if push is None or not push.ha_notify:
            return
        # Not taken: it stays on the phone, that is all.
        await self._call_notify(push.ha_notify, message, {
            "message": "clear_notification",
            "data": {"tag": f"{TAG_PREFIX}{message.id}"},
        })

    # --- Got it from the phone ------------------------------------------------------

    def on_action(self, event: dict[str, Any]) -> None:
        action = str((event.get("data") or {}).get("action") or "")
        if action.startswith(REPLY_PREFIX):
            message_id, _, key = action.removeprefix(REPLY_PREFIX)[:128].partition("_")
            self._spawn(self._reply_from_ha(message_id, key))
            return
        if not action.startswith(ACTION_PREFIX):
            return
        message_id = action.removeprefix(ACTION_PREFIX)[:32]
        self._spawn(self._acknowledge(message_id, "ha_app"))

    async def reply(self, message_id: str, key: str, via: str) -> str | None:
        """A quick reply's button on the doorbell's message: None when it was
        said at the door (and the message is seen), else why not."""
        note = self._notes.get(message_id)
        if message_id in self._replied:
            return "pressed"
        if note is None:
            return "over"
        why = await note.press(key, self._clock())
        if why is None:
            self._replied = [*self._replied[-31:], message_id]
            await self._acknowledge(message_id, via)
        else:
            log.info("doorbell_phone_reply_not_said", id=message_id, why=why)
        return why

    async def _reply_from_ha(self, message_id: str, key: str) -> None:
        note = self._notes.get(message_id)
        message = self._service.message(message_id)
        why = await self.reply(message_id, key, "ha_app")
        if why is None or why == "pressed" or message is None:
            return
        # The app took the notification away at the press: say it was no use.
        _record, push = self._push_of(message.to)
        if push is None or not (push.ha_notify or "").startswith(PHONE_SERVICE):
            return
        told = message.model_copy(
            update={"text": words.not_said(words.person_tag(self._ctx, message.to), why)})
        again = note if why in door.MAY_TRY_AGAIN and self._live(message) else None
        await self._call_notify(push.ha_notify, message, ha_payload(self._ctx, told, again))

    async def _acknowledge(self, message_id: str, via: str) -> None:
        await self._service.seen_on_phone(message_id, f"push:{via}")


def suggest_ha_notify(ctx: Any, entity_id: str) -> dict[str, Any]:
    """The Home Assistant app's notify services, and the one that is most
    likely this person's: `notify.mobile_app_<x>` for one of their
    `device_tracker.<x>` (their `person.*` lists them)."""
    services = getattr(getattr(ctx, "registry", None), "services", None)
    names = sorted(
        f"notify.{name}"
        for name in ((services or {}).get("notify") or ())
        if str(name).startswith("mobile_app_")
    )
    suggested = None
    states = getattr(ctx, "states", None)
    state = states.get(entity_id) if states is not None else None
    trackers = ((state or {}).get("attributes") or {}).get("device_trackers") or []
    for tracker in trackers if isinstance(trackers, list) else []:
        candidate = f"notify.mobile_app_{str(tracker).removeprefix('device_tracker.')}"
        if candidate in names:
            suggested = candidate
            break
    if suggested is None and len(names) == 1:
        suggested = names[0]
    return {"services": names, "suggested": suggested}
