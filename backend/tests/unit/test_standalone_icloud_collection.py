"""iCloud shared albums from iOS 27 (standalone/icloud_collection.py). No network."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image

from homeframe.pictures import remote
from homeframe.standalone import icloud_album, icloud_collection

ALBUM = "0a1ExampleAlbumId_-000000"
LINK = f"https://photos.icloud.com/shared/album/{ALBUM}"
ZONE = {"zoneName": "SharedCollection-EXAMPLE", "ownerRecordName": "_owner", "zoneType": "X"}


def _words(text: str) -> dict[str, Any]:
    return {"value": base64.b64encode(text.encode()).decode(), "type": "ENCRYPTED_BYTES"}


def _rendition(size: str, checksum: str, width: int, height: int, kind: str = "public.jpeg",
               host: str = "cvws.icloud-content.com") -> dict[str, Any]:
    return {
        f"res{size}Res": {"value": {"fileChecksum": checksum, "size": 1,
                                    "downloadURL": f"https://{host}/B/{checksum}/${{f}}?e=1"}},
        f"res{size}FileType": {"value": kind},
        f"res{size}Width": {"value": width},
        f"res{size}Height": {"value": height},
    }


def _master(name: str, *renditions: dict[str, Any]) -> dict[str, Any]:
    fields = {key: value for item in renditions for key, value in item.items()}
    return {"recordName": name, "recordType": "CPLMaster", "fields": fields}


def _asset(name: str, master: str, *renditions: dict[str, Any], **fields: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"masterRef": {"value": {"recordName": master}}, **fields}
    for item in renditions:
        out.update(item)
    return {"recordName": name, "recordType": "CPLAsset", "fields": out}


PLAIN = [
    _asset("a1", "m1", captionEnc=_words("Pumpkin patch"), assetDate={"value": 1_790_000_000_000},
           duration={"value": 0}),
    _master("m1", _rendition("Original", "heic", 4032, 3024, "public.heic"),
            _rendition("JPEGFull", "full", 4032, 3024),
            _rendition("JPEGLarge", "large", 2048, 1536),
            _rendition("JPEGThumb", "thumb", 480, 360)),
]


def _resolved(**changes: Any) -> dict[str, Any]:
    result = {
        "zoneID": ZONE,
        "share": {"fields": {"cloudkit.title": {"value": "Family frame"}}},
        "anonymousPublicAccess": {"token": "se+cret/=",
                                  "databasePartition": "https://p71-ckdatabasews.icloud.com:443"},
        **changes,
    }
    return {"results": [result]}


def _apple(pages: list[list[dict[str, Any]]], asked: list[httpx.Request] | None = None,
           **changes: Any) -> httpx.MockTransport:
    def answer(request: httpx.Request) -> httpx.Response:
        if asked is not None:
            asked.append(request)
        if request.url.path.endswith("/public/records/resolve"):
            return httpx.Response(200, json=_resolved(**changes))
        at = int(json.loads(request.content).get("continuationMarker", 0))
        page: dict[str, Any] = {"records": pages[at]}
        if at + 1 < len(pages):
            page["continuationMarker"] = str(at + 1)
        return httpx.Response(200, json=page)

    return httpx.MockTransport(answer)


def test_both_kinds_of_link_are_taken_and_told_apart() -> None:
    for link in (LINK, f" {LINK}/ ", f"{LINK}?x=1", f"{LINK}#Family", ALBUM,
                 LINK.removeprefix("https://"),
                 f"https://www.icloud.com/photos/#/sc,{ALBUM}/"):
        assert icloud_album.token_from_link(link) == ALBUM
    older = "https://www.icloud.com/sharedalbum/#B0aG6XBubG3Rt2Z"
    assert icloud_collection.album_id(older) is None
    for bad in (f"https://photos.icloud.com.example.com/shared/album/{ALBUM}",
                "https://photos.icloud.com/shared/album/", f"{LINK}/../x", f"{LINK}abc"):
        with pytest.raises(icloud_album.AlbumError):
            icloud_album.token_from_link(bad)


async def test_an_album_is_resolved_and_read_page_by_page() -> None:
    asked: list[httpx.Request] = []
    # The photo's two records on different pages: they still find each other.
    album = await icloud_album.read_album(LINK, transport=_apple([PLAIN[:1], PLAIN[1:]], asked))
    assert album["name"] == "Family frame"
    assert album["photos"] == [{
        "guid": "a1", "checksum": "large", "width": 2048, "height": 1536,
        "url": "https://cvws.icloud-content.com/B/large/photo.jpg?e=1",
        "caption": "Pumpkin patch", "taken": "2026-09-21T14:13:20Z",
    }]
    assert [r.url.host for r in asked] == ["ckdatabasews.icloud.com"] + [
        "p71-ckdatabasews.icloud.com"] * 2
    assert json.loads(asked[0].content) == {"shortGUIDs": [{"value": ALBUM}]}
    assert asked[1].url.params["publicAccessAuthToken"] == "se+cret/="
    assert json.loads(asked[1].content)["zoneID"] == ZONE


def test_an_edited_photo_is_shown_as_edited() -> None:
    records = [_asset("a1", "m1", _rendition("JPEGFull", "edit-heic", 3000, 2000, "public.heic"),
                      _rendition("JPEGMed", "edit", 1200, 800)), PLAIN[1]]
    assert [p["checksum"] for p in icloud_collection.parse_records(records)] == ["edit"]


def test_what_cannot_be_shown_is_skipped() -> None:
    poster = _rendition("JPEGMed", "poster", 640, 480)
    records = [
        _asset("film", "m2", duration={"value": 12}), _master("m2", poster),
        _asset("film2", "m3"),
        _master("m3", poster, {"resOriginalFileType": {"value": "com.apple.quicktime-movie"}}),
        _asset("no-master", "gone"),
        _asset("only-heic", "m4"), _master("m4", _rendition("Original", "h", 9, 9, "public.heic")),
        _asset("elsewhere", "m5"),
        _master("m5", _rendition("JPEGMed", "x", 9, 9, host="icloud-content.com.example.com")),
        _asset("small", "m6"), _master("m6", _rendition("Original", "small", 800, 600)),
        "not a record",
    ]
    assert [p["guid"] for p in icloud_collection.parse_records(records)] == ["small"]


@pytest.mark.parametrize("changes", [
    {"anonymousPublicAccess": None},
    {"serverErrorCode": "ACCESS_DENIED"},
    {"serverErrorCode": "NOT_FOUND", "zoneID": None, "anonymousPublicAccess": None},
])
async def test_an_album_not_open_to_everyone_says_so(changes: dict[str, Any]) -> None:
    with pytest.raises(icloud_album.AlbumError) as caught:
        await icloud_album.read_album(LINK, transport=_apple([PLAIN], **changes))
    assert caught.value.code == "not_public"


async def test_a_server_that_is_not_apples_is_refused() -> None:
    for elsewhere in ("https://evil.example.com", "http://p71-ckdatabasews.icloud.com",
                      "https://icloud.com.example.com"):
        asked: list[httpx.Request] = []
        access = {"token": "t", "databasePartition": elsewhere}
        with pytest.raises(icloud_album.AlbumError):
            await icloud_album.read_album(
                LINK, transport=_apple([PLAIN], asked, anonymousPublicAccess=access))
        assert len(asked) == 1


async def test_no_error_carries_the_token() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/resolve"):
            return httpx.Response(200, json=_resolved())
        raise httpx.ConnectError(f"could not reach {request.url}", request=request)

    with pytest.raises(icloud_album.AlbumError) as caught:
        await icloud_album.read_album(LINK, transport=httpx.MockTransport(answer))
    assert str(caught.value) == "Could not reach iCloud: ConnectError"
    assert caught.value.__suppress_context__


async def test_a_picture_whose_link_expired_gets_a_new_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(remote, "cache_dir", lambda: str(tmp_path))
    for kept in (remote._index, remote._albums, remote._sources, remote._renewed):
        kept.clear()
    reads: list[str] = []

    async def read_album(link: str) -> dict[str, Any]:
        reads.append(link)
        return {"photos": [{"guid": g, "checksum": "c",
                            "url": f"https://cvws.icloud-content.com/{g}?e={len(reads)}"}
                           for g in ("one", "two", "gone")]}

    monkeypatch.setattr(icloud_album, "read_album", read_album)
    picture = io.BytesIO()
    Image.new("RGB", (40, 30)).save(picture, "JPEG")

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.params["e"] == "1" or request.url.path == "/gone":
            return httpx.Response(400)
        return httpx.Response(200, content=picture.getvalue())

    transport = httpx.MockTransport(answer)
    one, two, gone = await remote.album_keys({"id": "ic", "kind": "icloud", "source": LINK})
    assert await remote.image_path(one, transport=transport)
    assert await remote.image_path(two, transport=transport)
    assert len(reads) == 2  # read once more, for both
    assert await remote.image_path(gone, transport=transport) is None
    assert len(reads) == 2  # and not again for one that stays gone
