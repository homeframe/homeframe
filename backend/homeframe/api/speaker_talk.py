"""Push to talk to speakers (#313): hold a button on a screen, speak, let go,
and what was said plays on the speakers picked.

  GET  /api/speaker-talk              whether this screen may, and the speakers
                                      it may talk on: Music Assistant's first
  POST /api/speaker-talk?to=<entity>  the clip, a WAV of 20 seconds or less
       (&to=... again for more)       (the intercom's recorder makes it): played
                                      on those speakers through Home Assistant's
                                      `media_player.play_media`, as an
                                      announcement where the speaker can (it
                                      ducks what plays and resumes it)
  GET  /api/speaker-talk/clips/<token>.wav
                                      no sign-in, because the speaker fetches
                                      it: random, single-clip, and deleted once
                                      it has played (its length and a minute)

Grown-ups only, by default: a screen whose profile may not change its
settings (a kid's, a guest's) is refused and never offered it; of the signed-in
accounts, an admin only (a viewer account looks and does not speak). A speaker
must be a real `media_player` Home Assistant has. Nothing is kept: the clip is
in memory until it has played.
"""

from __future__ import annotations

import re
import secrets
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from homeframe.auth.deps import get_context, require_viewer
from homeframe.auth.users import User
from homeframe.core.context import AppContext
from homeframe.core.logging import get_logger
from homeframe.intercom.calls import MAX_CLIP_BYTES

log = get_logger(__name__)

router = APIRouter(prefix="/api/speaker-talk", tags=["speaker-talk"])

#: The most speakers one clip goes to (a house's worth, not a broadcast list).
MAX_SPEAKERS = 12
#: After the clip's own length: how long a speaker has to fetch it.
KEEP_AFTER_SECONDS = 60
#: Home Assistant's `MediaPlayerEntityFeature.MEDIA_ANNOUNCE`.
ANNOUNCE_FEATURE = 1 << 20

_TOKEN = re.compile(r"^[0-9a-f]{32}$")
_ENTITY = re.compile(r"^media_player\.[a-z0-9_]{1,120}$")

#: token -> (wav bytes, when it is deleted: monotonic seconds).
_clips: dict[str, tuple[bytes, float]] = {}


def _now() -> float:
    return time.monotonic()


def _sweep(now: float | None = None) -> None:
    now = _now() if now is None else now
    for token, (_, until) in list(_clips.items()):
        if until < now:
            _clips.pop(token, None)


def may_talk(ctx: AppContext, who: Any) -> bool:
    """A grown-up's screen or an admin's account; never a kid's or a guest's."""
    if isinstance(who, User):
        return who.role == "admin"
    panel_id = getattr(who, "id", None)
    if not panel_id:
        return False
    permissions = getattr(ctx, "permissions", None)
    policies = permissions.policies_for(f"panel:{panel_id}") if permissions is not None else []
    return all(policy.settings for policy in policies)


def speakers(ctx: AppContext) -> list[dict[str, Any]]:
    """The house's speakers by name, Music Assistant's first (they announce
    over what plays and pick it up again), then the rest; no TVs."""
    registry = getattr(ctx, "registry", None)
    if registry is None:
        return []
    out = []
    for entity in registry.search(domains=["media_player"]):
        if entity.device_class == "tv":
            continue
        out.append({
            "entity_id": entity.entity_id,
            "name": entity.name,
            "room": entity.area_name,
            "music_assistant": entity.platform == "music_assistant",
        })
    out.sort(key=lambda s: (not s["music_assistant"], str(s["name"]).lower(), s["entity_id"]))
    return out


def _wav_seconds(wav: bytes) -> float:
    """How long a PCM WAV plays, from its header (bytes a second); 20 s if unsure."""
    try:
        rate = int.from_bytes(wav[28:32], "little")
        return max(0.0, (len(wav) - 44) / rate) if rate > 0 else 20.0
    except (ValueError, IndexError):
        return 20.0


@router.get("")
def overview(ctx: AppContext = Depends(get_context), who: Any = Depends(require_viewer)) -> dict:
    if not may_talk(ctx, who):
        return {"allowed": False, "speakers": []}
    return {"allowed": True, "speakers": speakers(ctx)}


@router.post("")
async def talk(
    request: Request,
    to: list[str] | None = Query(default=None),
    ctx: AppContext = Depends(get_context),
) -> dict:
    # The tablet app's device token, a wall's cookie or a phone's session, as
    # the intercom's walkie-talkie message (api/intercom.py).
    from homeframe.alarms import effects
    from homeframe.api.intercom import _clip_sender

    who = await _clip_sender(request, ctx)
    if not may_talk(ctx, who):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Ask an adult")
    picked = list(dict.fromkeys(to or []))
    if not picked or len(picked) > MAX_SPEAKERS or not all(_ENTITY.match(e) for e in picked):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Pick the speakers to talk on")
    known = {s["entity_id"] for s in speakers(ctx)}
    unknown = [e for e in picked if e not in known]
    if unknown:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such speaker")
    wav = await request.body()
    if not wav or len(wav) > MAX_CLIP_BYTES or wav[:4] != b"RIFF" or wav[8:12] != b"WAVE":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "Send a WAV of 20 seconds or less")
    base = effects.speaker_base(ctx.settings)
    if base is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Speakers can't reach Homeframe: add this server's local IP address and port to "
            "Allowed hosts under Settings → Network.",
        )
    _sweep()
    token = secrets.token_hex(16)
    _clips[token] = (wav, _now() + _wav_seconds(wav) + KEEP_AFTER_SECONDS)
    url = f"{base}/api/speaker-talk/clips/{token}.wav"
    # An announcement where the speaker says it can (Music Assistant's do):
    # it ducks what plays and resumes it. Elsewhere the clip plays as media.
    store = getattr(ctx, "states", None)
    announce, plain = [], []
    for entity_id in picked:
        state = (store.get(entity_id) if store is not None else None) or {}
        features = int((state.get("attributes") or {}).get("supported_features") or 0)
        (announce if features & ANNOUNCE_FEATURE else plain).append(entity_id)
    caller = f"speaker_talk:{'user:' + who.id if isinstance(who, User) else 'panel:' + who.id}"
    played: list[str] = []
    for group, extra in ((announce, {"announce": True}), (plain, {})):
        if not group:
            continue
        result = await ctx.services.call(
            "media_player", "play_media",
            service_data={"media_content_id": url, "media_content_type": "music", **extra},
            target={"entity_id": group},
            caller=caller,
        )
        if getattr(result, "ok", False):
            played.extend(group)
    log.info("speaker_talk", caller=caller, speakers=len(picked), played=len(played),
             seconds=round(_wav_seconds(wav), 1))
    if not played:
        _clips.pop(token, None)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "The speakers didn't take it")
    return {"played": played}


@router.get("/clips/{name}")
def clip_file(name: str) -> Response:
    token = name.removesuffix(".wav")
    _sweep()
    found = _clips.get(token) if _TOKEN.match(token) else None
    if found is None:
        raise HTTPException(status_code=404, detail="Not found")
    return Response(found[0], media_type="audio/wav", headers={"Cache-Control": "no-store"})
