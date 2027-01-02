"""The doorbell's message on a phone: the camera's picture, and the quick
replies as buttons (#400, docs/MESSAGES.md "The doorbell on a phone").

`moments/doorbell.py` makes one `DoorNote` for each phone it tells; `push.py`
sends the words as it always has, and with the note adds what the phone's
service can carry. Kept in memory only: a ring is a few minutes' matter, and
a restart leaves no picture behind and no button that does anything.

**The picture** (`RingPicture`) is read once for a ring, however many phones
it goes to, as the bell rings. A camera that only takes a picture now and then
(a battery doorbell) can still have yesterday's: one taken before this ring is
not sent, and the camera is asked again for a few seconds. How it travels:

- *the Home Assistant app*: as Home Assistant's own address for the camera
  (`/api/camera_proxy/camera.x`, as the camera rule sends it), which the app
  opens with its own sign-in. Nothing is put anywhere. Only for a camera Home
  Assistant does not have (Frigate without its integration) is it a link to
  this server (`PictureLinks`): 256 random bits, for that one message, good
  for five minutes and a few reads, gone when the message is;
- *ntfy*: its bytes, to the person's own ntfy server, and only where an admin
  said so for that server (`PersonPush.ntfy_doorbell`).

**A button** says one of the door's quick replies at its speaker, and nothing
else: it names a reply by a random key made for that button, never an entity
or a service. One press counts for a message, for `REPLY_SECONDS`.

Nothing here logs a picture, its address or a button's key.
"""

from __future__ import annotations

import asyncio
import hmac
import re
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from homeframe.core.logging import get_logger

log = get_logger(__name__)

#: How long a reply's button works after the ring.
REPLY_SECONDS = 180.0
#: Replies offered on a phone: Android and ntfy show three buttons, and Got it
#: is one of them.
REPLIES_ON_PHONE = 2
#: The picture's height, in pixels: a phone's width, well under ntfy.sh's 2 MB.
PICTURE_HEIGHT = 720
#: The largest picture sent on (ntfy.sh takes 2 MB).
PICTURE_MAX_BYTES = 2 * 1024 * 1024
#: The camera is asked again, this far apart, until this long after the ring.
PICTURE_EVERY_SECONDS = 2.5
PICTURE_WITHIN_SECONDS = 12.0
#: A picture taken this long before the press is still of whoever rang.
PICTURE_BEFORE_SECONDS = 60.0
#: A picture's link works this long, and for this many reads (an iPhone reads
#: it again when the notification is opened).
LINK_SECONDS = 300.0
LINK_READS = 6

_KINDS = {"image/jpeg": "jpg", "image/png": "png", "image/gif": "gif"}


@dataclass(frozen=True)
class Still:
    body: bytes = field(repr=False)
    kind: str

    @property
    def suffix(self) -> str:
        return _KINDS[self.kind]


class RingPicture:
    """The door camera's picture of one ring, read once for all its phones."""

    def __init__(self, ctx: Any, camera: str, *, clock: Callable[[], float] = time.time) -> None:
        self._ctx = ctx
        self._camera = camera
        self._clock = clock
        self._rang_at = clock()
        self._still: asyncio.Task[Still | None] | None = None
        self._entity: asyncio.Task[str | None] | None = None
        self.every = PICTURE_EVERY_SECONDS
        self.within = PICTURE_WITHIN_SECONDS

    async def still(self, within: float | None = None) -> Still | None:
        """The picture; None when there is none, or not `within` seconds (it
        is still being read then, for whoever asks next)."""
        if self._still is None:
            self._still = asyncio.get_running_loop().create_task(
                self._until(self._read_still))
        done, _waiting = await asyncio.wait({self._still}, timeout=within)
        return self._still.result() if done else None

    async def ha_entity(self) -> str | None:
        """The `camera.*` the Home Assistant app can open for it, once Home
        Assistant has shown it has a picture from it now; None: it has none."""
        if self._entity is None:
            self._entity = asyncio.get_running_loop().create_task(self._read_entity())
        await asyncio.wait({self._entity})
        return self._entity.result()

    async def _until(self, read: Callable[[], Awaitable[Any]]) -> Any:
        """`read` until it has one: a counted number of times, so that it ends
        whatever the clock does, and never past `within`."""
        ends = time.monotonic() + self.within
        for left in reversed(range(max(1, int(self.within / self.every)))):
            try:
                found = await asyncio.wait_for(read(), max(ends - time.monotonic(), 0.1))
            except Exception as exc:  # noqa: BLE001 - no picture is the words alone
                log.debug("doorbell_picture_not_read", error=type(exc).__name__)
                found = None
            if found is not None:
                return found
            if not left or ends - time.monotonic() <= self.every:
                break
            await asyncio.sleep(self.every)
        return None

    async def _read_still(self) -> Still | None:
        if self._camera.startswith("camera."):
            return await self._from_ha(self._camera)
        body, kind = await self._ctx.frigate.snapshot(self._camera, height=PICTURE_HEIGHT)
        return _checked(body, kind)

    async def _from_ha(self, entity_id: str) -> Still | None:
        from homeframe.ha.cameras import cameras_of

        service = cameras_of(self._ctx)
        # Read again: when its picture was taken is in the camera's state.
        await service.cameras(fresh=True)
        body, kind, taken = await service.still_taken(entity_id, height=PICTURE_HEIGHT)
        if taken < self._rang_at - PICTURE_BEFORE_SECONDS:
            return None  # the last visitor's, not this one's
        return _checked(body, kind)

    async def _read_entity(self) -> str | None:
        if self._camera.startswith("camera."):
            return self._camera if await self.still() is not None else None
        entity_id = ha_twin(self._ctx, self._camera)
        if entity_id is None:
            return None

        async def once() -> str | None:
            return entity_id if await self._from_ha(entity_id) is not None else None

        try:
            # Once: Frigate's picture is there to send instead.
            return await asyncio.wait_for(once(), self.every)
        except Exception as exc:  # noqa: BLE001 - Frigate's own picture then
            log.debug("doorbell_picture_not_in_ha", error=type(exc).__name__)
            return None


def _checked(body: bytes, kind: str) -> Still | None:
    kind = kind.split(";")[0].strip().lower()
    if kind not in _KINDS or not body or len(body) > PICTURE_MAX_BYTES:
        return None
    return Still(body, kind)


def ha_twin(ctx: Any, camera: str) -> str | None:
    """The `camera.*` Home Assistant's Frigate integration made of a Frigate
    camera (the same name, as an entity id writes it), or None."""
    entity_id = "camera." + re.sub(r"[^a-z0-9_]+", "_", camera.lower()).strip("_")
    snapshot = getattr(getattr(ctx, "registry", None), "snapshot", None)
    info = (getattr(snapshot, "entities", None) or {}).get(entity_id)
    return entity_id if info is not None and not getattr(info, "disabled", False) else None


# --- the buttons ------------------------------------------------------------------

#: Says one reply at the door: None when it was said, else why not.
Say = Callable[[str], Awaitable[str | None]]


@dataclass
class DoorNote:
    """What one phone's doorbell message carries besides its words."""

    picture: RingPicture | None = None
    #: (key, words) of each reply offered.
    replies: tuple[tuple[str, str], ...] = ()
    say: Say | None = None
    until: float = 0.0
    #: One of the buttons was pressed: none of them counts again.
    pressed: bool = False

    def words_of(self, key: str) -> str | None:
        found = None
        for known, words in self.replies:
            if hmac.compare_digest(known.encode(), key.encode()):
                found = words
        return found

    async def press(self, key: str, now: float) -> str | None:
        """Press a button: None when its reply was said at the door, else why
        not. `pressed`: one already counted (the same press heard twice, or a
        second one), which is nothing to tell anybody."""
        words = self.words_of(key)
        if words is None or self.say is None:
            return "over"
        if self.pressed:
            return "pressed"
        if now > self.until:
            return "over"
        self.pressed = True
        why = await self.say(words)
        if why is not None:
            self.pressed = False  # nothing was said: it may be tried again
        return why


def door_note(picture: RingPicture | None, replies: list[str], say: Say | None,
              now: float) -> DoorNote | None:
    """The note for one phone; None when it has nothing to carry."""
    offered = tuple((secrets.token_urlsafe(12), words) for words in replies[:REPLIES_ON_PHONE]) \
        if say is not None else ()
    if picture is None and not offered:
        return None
    return DoorNote(picture=picture, replies=offered, say=say, until=now + REPLY_SECONDS)


#: What the phone says when a pressed reply was not said at the door.
NOT_SAID = {
    "over": "That ring is over. Nothing was said at the door.",
    "too_soon": "Another reply was just said at the door. Try again in a moment.",
    "not_allowed": "You can't reply at the door. Nothing was said there.",
}
NOT_SAID_ELSE = "The speaker at the door didn't take it. Nothing was said there."
#: Those after which the buttons may be tried again.
MAY_TRY_AGAIN = frozenset({"too_soon", "failed", "speaker_failed"})


# --- a picture's link ----------------------------------------------------------------


@dataclass
class _Link:
    key: str
    still: Still
    until: float
    reads: int = LINK_READS


class PictureLinks:
    """The pictures this server hands to a phone by a link, by message."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._links: dict[str, _Link] = {}

    def make(self, message_id: str, still: Still) -> str:
        """Keep it for that message; the last part of its address."""
        key = secrets.token_urlsafe(32)
        self._links[message_id] = _Link(key, still, self._clock() + LINK_SECONDS)
        return f"{key}.{still.suffix}"

    def read(self, message_id: str, name: str) -> Still | None:
        self.sweep()
        link = self._links.get(message_id)
        key = name.rpartition(".")[0]
        if link is None or not hmac.compare_digest(link.key.encode(), key.encode()):
            return None
        link.reads -= 1
        if link.reads <= 0:
            self._links.pop(message_id, None)
        return link.still

    def forget(self, message_id: str) -> None:
        self._links.pop(message_id, None)

    def sweep(self) -> None:
        now = self._clock()
        for message_id in [m for m, link in self._links.items() if link.until <= now]:
            self._links.pop(message_id, None)
