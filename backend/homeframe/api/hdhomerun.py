"""HDHomeRun: antenna channels from a network tuner (#314). The admin's side.

    GET    /api/hdhomerun/config    the connection, its channels to pick from, and the networks
    PUT    /api/hdhomerun/config    connect: saved only once the address answers as an HDHomeRun
    DELETE /api/hdhomerun/config    disconnect
    POST   /api/hdhomerun/find      tuners found on the network, each checked, to pick from
    POST   /api/hdhomerun/test      ask the tuner now: tuners (how many free), channels, guide
    PUT    /api/hdhomerun/options   the guide on or off, and the admin's network -> channel picks

What the screens read is both Live TV sources at once (api/live_tv.py); the
TVs read the same, with stream addresses, at /api/tv/live (tv/tv_api.py). The
tuner is read by one shared reader (hdhomerun/service.py), never per screen,
and nothing here ever starts a channel scan or changes a tuner setting.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from homeframe.auth.deps import get_context, require_admin
from homeframe.auth.users import User
from homeframe.core.context import AppContext
from homeframe.core.logging import get_logger
from homeframe.hdhomerun import guide
from homeframe.hdhomerun.client import HdhrError
from homeframe.hdhomerun.config import HdhrAddressError, clean_address
from homeframe.hdhomerun.service import hdhomerun_of

log = get_logger(__name__)

router = APIRouter(prefix="/api/hdhomerun", tags=["hdhomerun"])

#: The networks the admin is offered a pick for, beside any the guide names:
#: the ones a game is broadcast on over the air.
BROADCAST_NETWORKS: tuple[str, ...] = (
    "ABC", "CBS", "FOX", "NBC", "CW", "PBS", "ION", "MyNetworkTV", "Telemundo", "Univision",
)


class HdhrConfigIn(BaseModel):
    base_url: str = Field(min_length=1, max_length=512)


class HdhrOptionsIn(BaseModel):
    guide: bool | None = None
    networks: dict[str, str] | None = None


def _count(discover: dict[str, Any]) -> int:
    count = discover.get("TunerCount")
    return count if isinstance(count, int) and not isinstance(count, bool) else 0


def _detail(ctx: AppContext) -> dict[str, Any]:
    """The connection, the channels (number and name) to pick from, and each
    broadcast network with the channel it is on: the admin's pick, else the guide's."""
    service = hdhomerun_of(ctx)
    public = service.config.to_public()
    channels = service.channels()
    picks = public["networks"]
    found = guide.networks_found(channels)
    mapped = service.networks()
    names = list(BROADCAST_NETWORKS)
    for name in picks:
        if guide.key_of(name) not in {guide.key_of(n) for n in names}:
            names.append(name)
    rows = []
    for name in names:
        key = guide.key_of(name)
        picked = next((v for k, v in picks.items() if guide.key_of(k) == key), None)
        rows.append({
            "network": name,
            "number": mapped.get(key, ""),
            "from_guide": picked is None and key in found,
            "picked": picked is not None,
        })
    return {
        **public,
        "channels": [{"number": c["number"], "name": c["name"]} for c in channels],
        "network_channels": rows,
        "error": service.error,
        "guide_error": service.guide_error,
    }


@router.get("/config")
def read_config(
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_admin),
) -> dict:
    return _detail(ctx)


@router.put("/config")
async def write_config(
    body: HdhrConfigIn,
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_admin),
) -> dict:
    """Saved only once the address answers as an HDHomeRun: a typo never saves."""
    service = hdhomerun_of(ctx)
    try:
        address = clean_address(body.base_url)
        found = await service.client.discover(base=address)
    except HdhrAddressError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except HdhrError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    service.config.save(address, found)
    await service.refresh()
    service.wake()
    log.info("hdhomerun_connected", model=str(found.get("ModelNumber") or ""),
             tuners=found.get("TunerCount"), channels=len(service.channels()))
    return _detail(ctx)


@router.delete("/config")
async def clear_config(
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_admin),
) -> dict:
    service = hdhomerun_of(ctx)
    service.config.clear()
    await service.refresh()
    service.wake()
    return _detail(ctx)


@router.post("/find")
async def find_tuners(
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_admin),
) -> dict:
    """Tuners to pick from: each address found is asked for its discover.json first."""
    client = hdhomerun_of(ctx).client

    async def check(base: str) -> dict[str, Any] | None:
        try:
            found = await client.discover(base=base)
        except HdhrError:
            return None
        return {
            "base_url": base,
            "name": str(found.get("FriendlyName") or "HDHomeRun"),
            "model": str(found.get("ModelNumber") or ""),
            "tuner_count": _count(found),
            "device": str(found.get("DeviceID") or ""),
        }

    answers = await asyncio.gather(*(check(b) for b in await client.find()))
    seen: set[str] = set()
    tuners = []
    for answer in answers:
        # One tuner found twice (by its address and by its name) is offered once.
        if answer is None or answer["device"] in seen:
            continue
        seen.add(answer.pop("device"))
        tuners.append(answer)
    return {"tuners": tuners}


@router.post("/test")
async def test_tuner(
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_admin),
) -> dict:
    """Ask the tuner now: how many tuners and how many free, how many channels
    (and how many left out for DRM), and whether the guide answers."""
    service = hdhomerun_of(ctx)
    found = service.config.get()
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No HDHomeRun is connected")
    try:
        discover = await service.client.discover()
        lineup = await service.client.lineup()
        tuners = await service.client.status()
    except HdhrError as exc:
        return {"ok": False, "error": str(exc)}
    channels = guide.channel_list(lineup)
    result: dict[str, Any] = {
        "ok": True,
        "model": str(discover.get("ModelNumber") or ""),
        "tuner_count": _count(discover),
        "free_tuners": sum(1 for t in tuners if not t.get("VctNumber")),
        "channels": len(channels),
        "drm_skipped": len(lineup) - len(channels),
        "guide": "off",
    }
    if found.guide:
        try:
            await service.client.guide(str(discover.get("DeviceAuth") or ""))
            result["guide"] = "ok"
        except HdhrError as exc:
            result["guide"] = "failed"
            result["guide_error"] = str(exc)
    return result


@router.put("/options")
async def write_options(
    body: HdhrOptionsIn,
    ctx: AppContext = Depends(get_context),
    _user: User = Depends(require_admin),
) -> dict:
    service = hdhomerun_of(ctx)
    if service.config.set_options(guide=body.guide, networks=body.networks) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No HDHomeRun is connected")
    if body.guide is not None:
        await service.refresh()
    return _detail(ctx)
