"""The house guide's connection: a Homedocs share link.

Homedocs (https://github.com/wendevlin/homedocs) shares one page, or one folder
of pages, by a link that needs no sign-in: `<address>/s/<token>`. Whoever has
the link can read the pages, so its token is a secret like any other: it lives
in the encrypted store, and `to_public()` says only that there is one.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from homeframe.storage.json_store import JsonCollection, RecordNotFound
from homeframe.storage.secrets import SecretStore

RECORD_ID = "house_guide"
SCHEMA_VERSION = 1
SHARE_TOKEN = "house_guide.share_token"  # noqa: S105 - key name, not a credential

#: `/s/<id>.<signature>`, or the page a browser lands on from it, `/#/s/<...>`.
_TOKEN_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-")
#: A share link is a short address; anything longer is not one.
MAX_LINK = 2048


def _is_token(text: str) -> bool:
    """`<id>.<signature>`: two non-empty runs of letters, digits, `_` and `-`."""
    head, dot, tail = text.partition(".")
    return bool(dot and head and tail) and _TOKEN_CHARS.issuperset(head + tail)


def _share(text: str) -> tuple[str, str] | None:
    """(what is before `/s/`, the token) for the first `/s/<token>` that ends the text or is
    followed by `/` or `?`. A scan, not a pattern: no input can make it go back over itself."""
    at = text.find("/s/")
    while at >= 0:
        rest = text[at + 3:]
        ends = [i for i in (rest.find("/"), rest.find("?")) if i >= 0]
        token = rest[:min(ends)] if ends else rest
        if _is_token(token):
            return text[:at], token
        at = text.find("/s/", at + 1)
    return None


class GuideLinkError(ValueError):
    """Not a Homedocs share link."""


def split_link(raw: str) -> tuple[str, str]:
    """A share link as (address, token)."""
    text = str(raw or "").strip()
    if len(text) > MAX_LINK:
        raise GuideLinkError("That is not a Homedocs share link: it is far too long.")
    if text and "://" not in text:
        text = f"http://{text}"
    refused = GuideLinkError(
        "That is not a Homedocs share link. In Homedocs, share the guide's folder "
        "and copy the whole link."
    )
    try:
        parts = urlsplit(text)
        _ = parts.port  # a port that is not one raises here
    except ValueError as exc:
        raise refused from exc
    if parts.scheme not in ("http", "https") or not parts.hostname or "@" in parts.netloc:
        raise refused
    # The token is in the path, or in the fragment of the page a browser lands on. What is
    # before it is the address, so a query there (or any other fragment) is not a share link.
    found = _share(parts.path)
    base = found[0] if found else ""
    if found is None and not parts.query and parts.fragment.startswith("/s/"):
        base, found = parts.path, _share(parts.fragment)
    if found is None:
        raise refused
    return f"{parts.scheme}://{parts.netloc}{base}".rstrip("/"), found[1]


@dataclass(frozen=True)
class GuideConnection:
    base_url: str
    token: str
    #: May a Guest TV, or a Kid one, show the guide? Off unless the house turns it on.
    guests: bool = False
    kids: bool = False


class GuideConfigStore:
    def __init__(self, collection: JsonCollection, secrets: SecretStore) -> None:
        self._col = collection
        self._secrets = secrets

    def get(self) -> GuideConnection | None:
        try:
            record = self._col.get(RECORD_ID)
        except RecordNotFound:
            return None
        base_url = str(record.get("base_url") or "")
        token = self._secrets.get(SHARE_TOKEN) or ""
        if not base_url or not token:
            return None
        return GuideConnection(base_url, token, record.get("guests") is True,
                               record.get("kids") is True)

    @property
    def is_configured(self) -> bool:
        return self.get() is not None

    def _put(self, base_url: str, *, guests: bool, kids: bool) -> None:
        self._col.put(RECORD_ID, {
            "id": RECORD_ID, "base_url": base_url, "guests": guests, "kids": kids,
            "schema_version": SCHEMA_VERSION,
        })

    def save(self, base_url: str, token: str) -> None:
        """A new link is other pages, which nobody has looked through for a guest or a
        kid: their TVs lose the guide until that is turned on again. The same link
        saved again changes nothing."""
        before = self.get()
        same = before is not None and (before.base_url, before.token) == (base_url, token)
        self._secrets.set(SHARE_TOKEN, token)
        self._put(base_url, guests=same and before.guests, kids=same and before.kids)

    def set_readers(self, *, guests: bool | None = None, kids: bool | None = None) -> bool:
        """Whether a Guest TV, or a Kid one, may show the guide (None: as it was);
        False when no guide is connected."""
        found = self.get()
        if found is None:
            return False
        self._put(found.base_url, guests=found.guests if guests is None else guests,
                  kids=found.kids if kids is None else kids)
        return True

    def clear(self) -> None:
        self._secrets.delete(SHARE_TOKEN)
        try:
            self._col.delete(RECORD_ID)
        except RecordNotFound:
            pass

    def to_public(self) -> dict[str, Any]:
        """What the admin is shown: never the token."""
        found = self.get()
        return {
            "configured": found is not None,
            "base_url": found.base_url if found is not None else "",
            "guests": found is not None and found.guests,
            "kids": found is not None and found.kids,
        }
