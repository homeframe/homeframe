"""iCloud Shared Albums made in iOS 27 or later, without an Apple account.

Apple rebuilt Shared Albums in iOS 27. An album made there (or an older one
upgraded to it) has no Public Website and no `#` link. Its link is
`https://photos.icloud.com/shared/album/<id>`, and Apple's old "sharedstreams"
servers (standalone/icloud_album.py) answer 404 for it: the album lives in
CloudKit, Apple's database service. The web page behind the link reads it like
this, and so does Homeframe:

1. `POST https://ckdatabasews.icloud.com/.../public/records/resolve` with the
   id answers with the album's zone and name and, when anyone with the link may
   open the album, `anonymousPublicAccess`: a short-lived token and the server
   that holds the album.
2. `POST https://<that server>/.../shared/records/query` with the token lists
   the photos, a page at a time. Each photo is two records: a `CPLMaster` (the
   picture as it was taken) and a `CPLAsset` that points at it (caption, date
   and, once the photo was edited, the edited picture). Every rendition carries
   its own signed download address, good for some minutes.

Like the older way, none of this is documented by Apple, so it is best-effort
(icloud_album.py says what that means). Videos are skipped. So is a rendition
in HEIC, which this server cannot read; Apple keeps JPEG ones beside it.
"""

from __future__ import annotations

import base64
import binascii
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from homeframe.standalone.icloud_album import MAX_PHOTOS, AlbumError, best_derivative

RESOLVER = "https://ckdatabasews.icloud.com"
DATABASE = "/database/1/com.apple.photos.cloud/production"
#: The query Apple's own page lists an album with, oldest photo first.
QUERY = "CPLAssetAndMasterByAssetDateWithoutHiddenOrDeleted"
#: Records a page, two to a photo.
PAGE = 200
#: Enough pages for MAX_PHOTOS, and some over for pages Apple does not fill.
MAX_PAGES = 4 * MAX_PHOTOS // PAGE

_ID = r"[A-Za-z0-9_-]{25}"
_ID_RE = re.compile(rf"^{_ID}$")
#: The link Photos copies, or the address a browser shows with the album open
#: (`https://www.icloud.com/photos/#/sc,<id>/`).
_LINK_RE = re.compile(
    rf"^(?:https?://)?(?:photos|www)\.icloud\.com/(?:shared/album/|photos/?#/sc,)({_ID})"
    r"/?(?:[?#].*)?$",
    re.IGNORECASE,
)
_SERVER_RE = re.compile(r"^(?:[A-Za-z0-9-]+\.)*icloud\.com$")
_DOWNLOAD_RE = re.compile(r"^(?:[A-Za-z0-9-]+\.)+icloud-content\.com$")
_RENDITION_RE = re.compile(r"^res(.+)Res$")
#: Apple's names for the picture types this server can read.
_READABLE = {"public.jpeg": "photo.jpg", "public.png": "photo.png"}

_VIDEO = ("com.apple.quicktime-movie", "public.mpeg-4", "public.movie")

NOT_PUBLIC = (
    "iCloud does not share this album publicly. "
    "In Photos, let anyone with the link open it."
)


def album_id(link: str) -> str | None:
    """The album's id from its link (or the bare id); None when `link` is not
    one of these albums' links, which leaves it to the older way."""
    link = (link or "").strip()
    if _ID_RE.match(link):
        return link
    found = _LINK_RE.match(link)
    return found.group(1) if found else None


async def _post(client: httpx.AsyncClient, url: str, body: dict[str, Any]) -> dict[str, Any]:
    """POST to CloudKit. No error says the address: it carries the token."""
    try:
        response = await client.post(url, json=body)
    except httpx.HTTPError as exc:
        raise AlbumError(f"Could not reach iCloud: {exc.__class__.__name__}") from None
    if response.status_code in (401, 403, 404):
        raise AlbumError(NOT_PUBLIC, code="not_public")
    if response.status_code != 200:
        raise AlbumError(f"iCloud answered {response.status_code}.")
    try:
        answer = response.json()
    except ValueError:
        answer = None
    if not isinstance(answer, dict):
        raise AlbumError("iCloud's answer could not be read.", code="unreadable")
    return answer


def parse_resolved(answer: dict[str, Any]) -> tuple[str, dict[str, Any], str, str]:
    """(album name, zone, server address, token) from a resolve answer."""
    results = answer.get("results")
    result = results[0] if isinstance(results, list) and results else None
    if not isinstance(result, dict):
        raise AlbumError("iCloud's answer could not be read.", code="unreadable")
    if result.get("serverErrorCode") == "NOT_FOUND":
        raise AlbumError("iCloud has no album at this link. Copy the link again in Photos.",
                         code="not_public")
    access, zone = _dict(result.get("anonymousPublicAccess")), result.get("zoneID")
    token = access.get("token")
    if result.get("serverErrorCode") or not token or not isinstance(zone, dict):
        raise AlbumError(NOT_PUBLIC, code="not_public")
    server = urlsplit(str(access.get("databasePartition") or ""))
    if server.scheme != "https" or not _SERVER_RE.match(server.hostname or ""):
        raise AlbumError("iCloud sent the album somewhere unexpected.", code="unreadable")
    name = _value(_dict(_dict(result.get("share")).get("fields")), "cloudkit.title")
    return str(name or ""), zone, f"https://{server.hostname}", str(token)


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _value(fields: dict[str, Any], name: str) -> Any:
    return _dict(fields.get(name)).get("value")


def _text(fields: dict[str, Any], name: str) -> str:
    """A field Apple calls encrypted. In a public album it is only base64."""
    try:
        return base64.b64decode(str(_value(fields, name) or "")).decode("utf-8")
    except (binascii.Error, ValueError):
        return ""


def _taken(fields: dict[str, Any]) -> str:
    """When the photo was taken, written as the older albums write it."""
    try:
        when = datetime.fromtimestamp(float(_value(fields, "assetDate")) / 1000, UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        return ""
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def _renditions(fields: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The renditions in a record that this server can read, by Apple's name.

    The type is checked for each one: an original is usually HEIC, and so can
    an edited photo's `JPEGFull` be, whatever its name says."""
    out: dict[str, dict[str, Any]] = {}
    for field in fields:
        match = _RENDITION_RE.match(field)
        if not match:
            continue
        size, asset = match.group(1), _dict(_value(fields, field))
        file_name = _READABLE.get(str(_value(fields, f"res{size}FileType") or ""))
        checksum, url = asset.get("fileChecksum"), str(asset.get("downloadURL") or "")
        if not file_name or not checksum:
            continue
        # Apple leaves the file's name for whoever downloads it to fill in.
        url = url.replace("${f}", file_name)
        address = urlsplit(url)
        if address.scheme != "https" or not _DOWNLOAD_RE.match(address.hostname or ""):
            continue
        out[size] = {
            "checksum": str(checksum),
            "url": url,
            "width": _value(fields, f"res{size}Width"),
            "height": _value(fields, f"res{size}Height"),
        }
    return out


def parse_records(records: list[Any]) -> list[dict[str, Any]]:
    """[{guid, checksum, url, width, height, caption, taken}], in Apple's order."""
    masters: dict[str, dict[str, Any]] = {}
    assets: list[tuple[str, dict[str, Any]]] = []
    for record in records:
        record = _dict(record)
        name, fields = str(record.get("recordName") or ""), _dict(record.get("fields"))
        if record.get("recordType") == "CPLMaster":
            masters[name] = fields
        elif record.get("recordType") == "CPLAsset" and name:
            assets.append((name, fields))
    photos: list[dict[str, Any]] = []
    for guid, asset in assets:
        master = masters.get(str(_dict(_value(asset, "masterRef")).get("recordName") or ""))
        # A video lasts some time. A Live Photo does not: its motion is a
        # rendition of its own, and the photo is shown as a still.
        if (master is None or _value(asset, "duration")
                or _value(master, "resOriginalFileType") in _VIDEO):
            continue
        # An edited photo has its renditions on the asset, and the owner means
        # those: the master still holds the picture from before the edit.
        best = best_derivative({"derivatives": _renditions(asset) or _renditions(master)})
        if best is None:
            continue
        photos.append(
            {
                "guid": guid,
                **best,
                "caption": _text(asset, "captionEnc").strip()[:200],
                "taken": _taken(asset),
            }
        )
        if len(photos) >= MAX_PHOTOS:
            break
    return photos


async def read(client: httpx.AsyncClient, share: str) -> dict[str, Any]:
    """The album's name and photos, as icloud_album.read_album gives them."""
    answer = await _post(client, f"{RESOLVER}{DATABASE}/public/records/resolve?remapEnums=true",
                         {"shortGUIDs": [{"value": share}]})
    name, zone, server, token = parse_resolved(answer)
    query = httpx.QueryParams({"remapEnums": "true", "publicAccessAuthToken": token})
    url = f"{server}{DATABASE}/shared/records/query?{query}"
    body: dict[str, Any] = {
        "query": {
            "recordType": QUERY,
            "filterBy": [
                {
                    "fieldName": "direction",
                    "comparator": "EQUALS",
                    "fieldValue": {"value": "ASCENDING", "type": "STRING"},
                }
            ],
        },
        "zoneID": zone,
        "resultsLimit": PAGE,
    }
    # A photo's two records can land on different pages, so pair them at the end.
    records: list[Any] = []
    for _ in range(MAX_PAGES):
        page = await _post(client, url, body)
        found = page.get("records")
        if not isinstance(found, list):
            raise AlbumError("iCloud's answer could not be read.", code="unreadable")
        records += found
        marker = page.get("continuationMarker")
        if not marker or not found:
            break
        body = {**body, "continuationMarker": marker}
    return {"name": name, "token": share, "photos": parse_records(records)}
