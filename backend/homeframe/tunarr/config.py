"""The Tunarr connection: its address, nothing secret.

Tunarr has no sign-in by default, so the record is only the address the
server reaches it at (and the version it said when it was saved). The
address goes to the TVs too: they play a channel straight from Tunarr, so it
must be one the TVs can reach as well (docs/help/tunarr.md).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from homeframe.storage.json_store import JsonCollection, RecordNotFound

TUNARR_RECORD_ID = "tunarr"
TUNARR_SCHEMA_VERSION = 1


class TunarrAddressError(ValueError):
    """An address that is not an http(s) URL with a host."""


def clean_address(raw: str) -> str:
    """`http://host:8000` as given, without a trailing slash or a path the
    admin pasted from the browser (`.../web/channels`)."""
    text = str(raw or "").strip()
    if text and "://" not in text:
        text = f"http://{text}"
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise TunarrAddressError("That is not a web address. It looks like http://tunarr.local:8000.")
    path = parts.path.rstrip("/")
    # Tunarr's own pages live under /web; the API is at the root.
    if path.endswith("/web") or "/web/" in path:
        path = path.split("/web", 1)[0]
    return f"{parts.scheme}://{parts.netloc}{path}"


@dataclass(frozen=True)
class TunarrConnection:
    base_url: str
    version: str = ""


class TunarrConfigStore:
    def __init__(self, collection: JsonCollection) -> None:
        self._col = collection

    def get(self) -> TunarrConnection | None:
        try:
            record = self._col.get(TUNARR_RECORD_ID)
        except RecordNotFound:
            return None
        base_url = str(record.get("base_url") or "")
        if not base_url:
            return None
        return TunarrConnection(base_url=base_url, version=str(record.get("version") or ""))

    @property
    def is_configured(self) -> bool:
        return self.get() is not None

    def url(self) -> str:
        found = self.get()
        return found.base_url if found is not None else ""

    def save(self, base_url: str, version: str = "") -> TunarrConnection:
        self._col.put(TUNARR_RECORD_ID, {
            "id": TUNARR_RECORD_ID,
            "base_url": base_url,
            "version": version,
            "schema_version": TUNARR_SCHEMA_VERSION,
        })
        return TunarrConnection(base_url=base_url, version=version)

    def clear(self) -> None:
        try:
            self._col.delete(TUNARR_RECORD_ID)
        except RecordNotFound:
            pass

    def to_public(self) -> dict[str, Any]:
        found = self.get()
        return {
            "configured": found is not None,
            "base_url": found.base_url if found is not None else "",
            "version": found.version if found is not None else "",
        }
