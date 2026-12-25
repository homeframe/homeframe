"""The HDHomeRun connection: the tuner's address and what it said about itself.

Nothing secret is kept: the tuner has no sign-in, and its DeviceAuth (the key
for SiliconDust's guide) is read fresh from the tuner each time (client.py).

    base_url     where the tuner answers (http://<tuner>), as the admin typed or picked it
    device_id    the tuner's own id, model, tuner count, firmware: what it said when saved
    guide        read now/next from SiliconDust's guide (on unless turned off)
    networks     network name -> antenna channel number, the admin's own picks
                 for the sports cards ("CBS" -> "7.1"); "" means "not on the antenna"

The stream addresses go to the TVs: they play a channel straight from the tuner,
so the address must be one the TVs reach too (docs/help/hdhomerun.md).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from homeframe.storage.json_store import JsonCollection, RecordNotFound

HDHR_RECORD_ID = "hdhomerun"
HDHR_SCHEMA_VERSION = 1
#: The most networks the admin can name, and the longest name.
MAX_NETWORKS = 40
MAX_NETWORK_NAME = 40


class HdhrAddressError(ValueError):
    """An address that is not an http(s) URL with a host."""


def clean_address(raw: str) -> str:
    """`http://host` as given, without a trailing slash or a path the admin
    pasted from the tuner's own page (`.../discover.json`, `.../lineup.html`)."""
    text = str(raw or "").strip()
    if text and "://" not in text:
        text = f"http://{text}"
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise HdhrAddressError("That is not a web address. It looks like http://hdhomerun.local.")
    return f"{parts.scheme}://{parts.netloc}"


def clean_networks(raw: Any) -> dict[str, str]:
    """The admin's network picks: names trimmed, numbers like 7.1 or "" (none)."""
    out: dict[str, str] = {}
    if not isinstance(raw, dict):
        return out
    for name, number in list(raw.items())[:MAX_NETWORKS]:
        key = str(name or "").strip()[:MAX_NETWORK_NAME]
        value = str(number or "").strip()[:16]
        if key:
            out[key] = value
    return out


@dataclass(frozen=True)
class HdhrConnection:
    base_url: str
    device_id: str = ""
    model: str = ""
    name: str = ""
    firmware: str = ""
    tuner_count: int = 0
    guide: bool = True
    networks: dict[str, str] = field(default_factory=dict)


class HdhrConfigStore:
    def __init__(self, collection: JsonCollection) -> None:
        self._col = collection

    def get(self) -> HdhrConnection | None:
        try:
            record = self._col.get(HDHR_RECORD_ID)
        except RecordNotFound:
            return None
        base_url = str(record.get("base_url") or "")
        if not base_url:
            return None
        count = record.get("tuner_count")
        return HdhrConnection(
            base_url=base_url,
            device_id=str(record.get("device_id") or ""),
            model=str(record.get("model") or ""),
            name=str(record.get("name") or ""),
            firmware=str(record.get("firmware") or ""),
            tuner_count=count if isinstance(count, int) and not isinstance(count, bool) else 0,
            guide=record.get("guide") is not False,
            networks=clean_networks(record.get("networks")),
        )

    @property
    def is_configured(self) -> bool:
        return self.get() is not None

    def url(self) -> str:
        found = self.get()
        return found.base_url if found is not None else ""

    def _put(self, found: HdhrConnection) -> HdhrConnection:
        self._col.put(HDHR_RECORD_ID, {
            "id": HDHR_RECORD_ID,
            "base_url": found.base_url,
            "device_id": found.device_id,
            "model": found.model,
            "name": found.name,
            "firmware": found.firmware,
            "tuner_count": found.tuner_count,
            "guide": found.guide,
            "networks": dict(found.networks),
            "schema_version": HDHR_SCHEMA_VERSION,
        })
        return found

    def save(self, base_url: str, discover: dict[str, Any]) -> HdhrConnection:
        """Connect: the address, and what the tuner's discover.json said (never DeviceAuth)."""
        before = self.get()
        count = discover.get("TunerCount")
        return self._put(HdhrConnection(
            base_url=base_url,
            device_id=str(discover.get("DeviceID") or ""),
            model=str(discover.get("ModelNumber") or ""),
            name=str(discover.get("FriendlyName") or ""),
            firmware=str(discover.get("FirmwareVersion") or ""),
            tuner_count=count if isinstance(count, int) and not isinstance(count, bool) else 0,
            # A reconnect keeps the admin's choices.
            guide=before.guide if before is not None else True,
            networks=dict(before.networks) if before is not None else {},
        ))

    def set_options(self, *, guide: bool | None = None,
                    networks: dict[str, str] | None = None) -> HdhrConnection | None:
        found = self.get()
        if found is None:
            return None
        return self._put(HdhrConnection(
            **{**found.__dict__,
               "guide": found.guide if guide is None else bool(guide),
               "networks": found.networks if networks is None else clean_networks(networks)},
        ))

    def clear(self) -> None:
        try:
            self._col.delete(HDHR_RECORD_ID)
        except RecordNotFound:
            pass

    def to_public(self) -> dict[str, Any]:
        found = self.get()
        if found is None:
            return {"configured": False, "base_url": "", "model": "", "name": "", "firmware": "",
                    "tuner_count": 0, "guide": True, "networks": {}}
        return {
            "configured": True,
            "base_url": found.base_url,
            "model": found.model,
            "name": found.name,
            "firmware": found.firmware,
            "tuner_count": found.tuner_count,
            "guide": found.guide,
            "networks": dict(found.networks),
        }
