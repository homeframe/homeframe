"""An HDHomeRun's channels and SiliconDust's guide as the screens show them.

Pure functions over the tuner's and the guide's own shapes (client.py), so the
tests feed them recorded answers. A channel comes out in the same shape as a
Tunarr channel (tunarr/guide.py), with its program in the same shape too, so
the TV row, the On TV now tile and the guide draw both alike:

    {"id": "antenna:7.1", "number": "7.1", "name": "KCCC", "source": "antenna",
     "affiliate": "CBS", "hd": true, "video": "MPEG2", "audio": "AC3"}
    program: {"kind": "content", "title", "subtitle", "start", "stop" (epoch ms),
              "season", "episode"}

A channel the tuner marks DRM (an ATSC 3.0 station with encryption) is left
out: nothing but SiliconDust's own app can play it.
"""

from __future__ import annotations

import re
from typing import Any

from homeframe.tunarr.guide import now_next  # noqa: F401 - the same "on now, and next"

ID_PREFIX = "antenna:"
_EPISODE = re.compile(r"^S(\d+)E(\d+)$")
_CALL_SIGN = re.compile(r"^[KW][A-Z]{2,3}$")


def _text(value: Any) -> str:
    return str(value).strip() if isinstance(value, (str, int, float)) and value != "" else ""


def channel_id(number: str) -> str:
    return f"{ID_PREFIX}{number}"


def _order(number: str) -> tuple[int, ...]:
    """7.1 before 7.10 before 13.1: by each part as a number."""
    try:
        return tuple(int(part) for part in number.split("."))
    except ValueError:
        return (1 << 30,)


def channel_list(lineup: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The channels the screens show, by number, with the tuner's own stream address."""
    out = []
    seen: set[str] = set()
    for channel in lineup:
        if channel.get("DRM") in (1, True, "1"):
            continue
        number = _text(channel.get("GuideNumber"))
        url = _text(channel.get("URL"))
        if not number or not url or number in seen:
            continue
        seen.add(number)
        out.append({
            "id": channel_id(number),
            "number": number,
            "name": _text(channel.get("GuideName")) or number,
            "source": "antenna",
            "affiliate": "",
            "hd": channel.get("HD") in (1, True, "1"),
            "video": _text(channel.get("VideoCodec")),
            "audio": _text(channel.get("AudioCodec")),
            "stream": url,
        })
    return sorted(out, key=lambda c: _order(c["number"]))


def program_of(item: dict[str, Any]) -> dict[str, Any] | None:
    """One guide item as {kind, title, subtitle, start, stop, ...}; None when it has no times."""
    start, stop = item.get("StartTime"), item.get("EndTime")
    if not isinstance(start, (int, float)) or not isinstance(stop, (int, float)) or stop <= start:
        return None
    out: dict[str, Any] = {
        "kind": "content",
        "start": int(start * 1000),
        "stop": int(stop * 1000),
        "title": _text(item.get("Title")),
        "subtitle": _text(item.get("EpisodeTitle")),
    }
    found = _EPISODE.match(_text(item.get("EpisodeNumber")))
    if found:
        out["season"], out["episode"] = int(found.group(1)), int(found.group(2))
    return out


def guide_by_number(guide: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """SiliconDust's guide by channel number: its network and its programs in order."""
    out: dict[str, dict[str, Any]] = {}
    for channel in guide:
        number = _text(channel.get("GuideNumber"))
        if not number:
            continue
        items = channel.get("Guide") if isinstance(channel.get("Guide"), list) else []
        programs = [p for p in (program_of(i) for i in items if isinstance(i, dict)) if p]
        out[number] = {
            "affiliate": _text(channel.get("Affiliate")),
            "programs": sorted(programs, key=lambda p: p["start"]),
        }
    return out


def key_of(network: str) -> str:
    """A network's name for matching: "Fox" and "FOX" are one network."""
    return re.sub(r"[^A-Z0-9+]", "", str(network or "").upper())


def _plays_everywhere(channel: dict[str, Any]) -> bool:
    # ATSC 1.0 (MPEG-2, H.264) plays on any TV; ATSC 3.0's HEVC and AC-4 on few.
    return channel.get("video", "").upper() not in ("HEVC", "H265") and \
        channel.get("audio", "").upper() != "AC4"


def networks_found(channels: list[dict[str, Any]]) -> dict[str, str]:
    """Each network the guide names, and the channel it is on: the lowest
    number, one that plays on any TV first (7.1 before its ATSC 3.0 107.1)."""
    out: dict[str, str] = {}
    best: dict[str, tuple[bool, tuple[int, ...]]] = {}
    for channel in channels:
        name = channel.get("affiliate") or ""
        key = key_of(name)
        if not key:
            continue
        rank = (not _plays_everywhere(channel), _order(channel["number"]))
        if key not in best or rank < best[key]:
            best[key] = rank
            out[key] = channel["number"]
    return out


def network_map(channels: list[dict[str, Any]], picks: dict[str, str]) -> dict[str, str]:
    """The network -> channel number the sports cards use: the guide's, with the
    admin's own picks over it ("" = that network is not on the antenna)."""
    found = networks_found(channels)
    numbers = {c["number"] for c in channels}
    for name, number in picks.items():
        key = key_of(name)
        if not key:
            continue
        if number and number in numbers:
            found[key] = number
        else:
            found.pop(key, None)
    return found


def _call_sign(name: str) -> str:
    """A channel's call sign from its name: KCCC-HD, KCCCDT2 -> KCCC."""
    word = re.split(r"[^A-Za-z]", name.strip(), maxsplit=1)[0].upper()
    word = re.sub(r"DT\d*$", "", word) if len(word) > 4 else word
    return word if _CALL_SIGN.match(word) else ""


def channel_for(
    names: list[str], channels: list[dict[str, Any]], networks: dict[str, str]
) -> dict[str, Any] | None:
    """The antenna channel a game is on, from its broadcasts' names in order:
    a network ("CBS") through the network map, or a local station named by its
    call sign ("KCCC 7"). None when none of them is on the antenna."""
    by_number = {c["number"]: c for c in channels}
    for name in names:
        number = networks.get(key_of(name))
        if number and number in by_number:
            return by_number[number]
        sign = _call_sign(name)
        if sign:
            for channel in channels:
                if _call_sign(channel["name"]) == sign and _plays_everywhere(channel):
                    return channel
    return None
