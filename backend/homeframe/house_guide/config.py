"""The house guide's connection: a Homedocs share link.

Homedocs (https://github.com/wendevlin/homedocs) shares one page, or one folder
of pages, by a link that needs no sign-in: `<address>/s/<token>`. Whoever has
the link can read the pages, so its token is a secret like any other: it lives
in the encrypted store, and `to_public()` says only that there is one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from homeframe.storage.json_store import JsonCollection, RecordNotFound
from homeframe.storage.secrets import SecretStore

RECORD_ID = "house_guide"
SCHEMA_VERSION = 1
SHARE_TOKEN = "house_guide.share_token"  # noqa: S105 - key name, not a credential

#: `/s/<id>.<signature>`, or the page a browser lands on from it, `/#/s/<...>`.
_SHARE = re.compile(
    r"^(?P<base>.*?)/(?:#/)?s/(?P<token>[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)(?:[/?#].*)?$"
)


class GuideLinkError(ValueError):
    """Not a Homedocs share link."""


def split_link(raw: str) -> tuple[str, str]:
    """A share link as (address, token)."""
    text = str(raw or "").strip()
    if text and "://" not in text:
        text = f"http://{text}"
    parts = urlsplit(text)
    found = _SHARE.match(text)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or not found:
        raise GuideLinkError(
            "That is not a Homedocs share link. In Homedocs, share the guide's folder "
            "and copy the whole link."
        )
    return found["base"].rstrip("/"), found["token"]


@dataclass(frozen=True)
class GuideConnection:
    base_url: str
    token: str
    #: May a Guest TV show the guide? Off unless the house turns it on.
    guests: bool = False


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
        return GuideConnection(base_url, token, record.get("guests") is True)

    @property
    def is_configured(self) -> bool:
        return self.get() is not None

    def _put(self, base_url: str, guests: bool) -> None:
        self._col.put(RECORD_ID, {
            "id": RECORD_ID, "base_url": base_url, "guests": guests,
            "schema_version": SCHEMA_VERSION,
        })

    def save(self, base_url: str, token: str) -> None:
        """A new link; who may read the guide stays as it was."""
        before = self.get()
        self._secrets.set(SHARE_TOKEN, token)
        self._put(base_url, before is not None and before.guests)

    def set_guests(self, guests: bool) -> bool:
        """Whether a Guest TV may show the guide; False when none is connected."""
        found = self.get()
        if found is None:
            return False
        self._put(found.base_url, guests)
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
        }
