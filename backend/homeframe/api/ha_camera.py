"""Cameras from Home Assistant, for the screens (ha/cameras.py).

The Frigate routes' twins (api/frigate.py), for a camera named by its entity id:
the list, a still, refreshing stills (MJPEG), live video (MSE) and WebRTC's
signaling (a socket the screen holds while it plays). Read paths
are `require_viewer`, as Frigate's are: a kitchen screen shows a camera without
admin rights. A profile that may not see cameras (permissions/http.py) is
refused these as it is Frigate's.

Every name is checked against Home Assistant's own camera list before it is
read; the Home Assistant token stays on this server.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.responses import StreamingResponse

from homeframe.auth.deps import get_context, require_viewer, ws_origin_allowed
from homeframe.core.context import AppContext
from homeframe.core.logging import get_logger
from homeframe.ha.cameras import (
    MJPEG_INTERVAL,
    STILL_SECONDS,
    HACameraError,
    cameras_of,
    is_ha_camera,
)

log = get_logger(__name__)

router = APIRouter(prefix="/api/ha-camera", tags=["cameras"])


def _fail(exc: HACameraError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail={"error": str(exc), "code": exc.code})


@router.get("/cameras")
async def list_cameras(
    ctx: AppContext = Depends(get_context),
    _user=Depends(require_viewer),
) -> dict:
    """Home Assistant's cameras: id, name, whether it can stream. Never an
    error: no Home Assistant is no cameras, as no Frigate is."""
    try:
        cameras = await cameras_of(ctx).listed()
    except HACameraError as exc:
        # Only the error's code (a fixed word, "unreachable"), never its text (#106 code scanning).
        return {"cameras": [], "error": exc.code}
    return {"cameras": cameras}


@router.get("/snapshot/{entity_id}")
async def snapshot(
    entity_id: str,
    h: int | None = Query(default=None, ge=1, le=4320),
    ctx: AppContext = Depends(get_context),
    _user=Depends(require_viewer),
) -> Response:
    try:
        body, kind = await cameras_of(ctx).still(entity_id, height=h)
    except HACameraError as exc:
        raise _fail(exc) from exc
    return Response(content=body, media_type=kind,
                    headers={"Cache-Control": f"private, max-age={int(STILL_SECONDS)}"})


@router.get("/mjpeg/{entity_id}")
async def mjpeg(
    entity_id: str,
    request: Request,
    interval: float = Query(default=MJPEG_INTERVAL, ge=0.5, le=10),
    ctx: AppContext = Depends(get_context),
    _user=Depends(require_viewer),
) -> StreamingResponse:
    """Refreshing stills, the last rung (Frigate's MJPEG's twin): flows
    through this server, so it is reached only when live video cannot start."""
    caller = request.client.host if request.client else "unknown"
    if not ctx.stream_limiter.check(caller):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many stream negotiations; slow down")
    try:
        kind, body = await cameras_of(ctx).mjpeg(entity_id, interval)
    except HACameraError as exc:
        raise _fail(exc) from exc
    return StreamingResponse(body, media_type=kind, headers={"Cache-Control": "no-store"})


@router.websocket("/mse")
async def mse(websocket: WebSocket, stream: str = Query(..., max_length=128)) -> None:
    """Live video: Home Assistant's HLS as the MSE the screens' player speaks
    (ha/cameras.py `relay_mse`). Authenticated as Frigate's socket is."""
    from homeframe.api.frigate import _authenticate_ws

    ctx: AppContext = websocket.app.state.ctx
    if not ws_origin_allowed(websocket):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Origin not allowed")
        return
    user = await _authenticate_ws(websocket, ctx)
    if user is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Unauthorized")
        return
    permissions = getattr(ctx, "permissions", None)
    if permissions is not None and permissions.get().restricts_anything:
        caller = user if user.startswith("panel:") else f"user:{user}"
        if permissions.check_route(caller, ["cameras"], "/api/ha-camera/mse") is not None:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Not permitted")
            return
    if not is_ha_camera(stream):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Unknown stream")
        return
    service = cameras_of(ctx)
    try:
        await service.camera(stream)
    except HACameraError:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Unknown stream")
        return
    await websocket.accept()
    try:
        await service.relay_mse(stream, websocket.send_text, websocket.send_bytes)
    except (WebSocketDisconnect, RuntimeError):
        pass
    except HACameraError as exc:
        log.info("ha_camera_mse_ended", entity_id=stream, error=str(exc))
    finally:
        with contextlib.suppress(Exception):
            await websocket.close()


async def _ws_caller(websocket: WebSocket, ctx: AppContext) -> tuple[str, Any] | None:
    """Who is on the socket: its caller key (`panel:<id>`, a user's id) and the
    person or screen itself, for the intercom's rules. None: nobody."""
    cookie = websocket.cookies.get(ctx.settings.session_cookie_name)
    if cookie:
        session = ctx.sessions.verify(cookie)
        if session is not None:
            user = ctx.users.get(session.user_id)
            if user is not None and user.token_version == session.token_version:
                return user.id, user
    from homeframe.api.panels import authenticate_panel_async

    panel = await authenticate_panel_async(websocket, ctx)
    return (f"panel:{panel.id}", panel) if panel is not None else None


def _may_talk(ctx: AppContext, who: Any) -> bool:
    """Talking through a camera is the intercom's call, as with Frigate (api/frigate.py)."""
    from homeframe.intercom.calls import intercom_of

    service = intercom_of(ctx)
    try:
        return bool(service.caller_ok(who) and service.rights(service.end_of(who))["call"])
    except Exception:  # noqa: BLE001 - rules that cannot be read do not let it
        log.exception("ha_camera_talk_rights_failed")
        return False


#: How long a screen has to send its offer once it has the camera's config.
OFFER_SECONDS = 15.0


@router.websocket("/webrtc")
async def webrtc(websocket: WebSocket, stream: str = Query(..., max_length=128)) -> None:
    """WebRTC through Home Assistant (`camera/webrtc/offer`), the signaling
    only: the media goes from Home Assistant's go2rtc (or the camera's own
    WebRTC) to the screen. Held open for as long as the screen plays; closing
    it ends Home Assistant's session.

    The screen hears `{"type": "config", "iceServers", "two_way_audio"}`,
    sends `{"type": "offer", "sdp"}`, then gets `answer` and `candidate`s and
    sends its own `candidate`s. `{"type": "error", "code"}` ends it: `no_webrtc`
    (the next rung, HLS, is the screen's to try), `no_talk` (an offer with the
    microphone in it, to a camera that takes no sound or from a screen the
    intercom does not let call), `no_answer`, `unreachable`, or Home
    Assistant's own code."""
    from homeframe.api.frigate import offers_audio_upstream

    ctx: AppContext = websocket.app.state.ctx
    if not ws_origin_allowed(websocket):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Origin not allowed")
        return
    found = await _ws_caller(websocket, ctx)
    if found is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Unauthorized")
        return
    caller, who = found
    permissions = getattr(ctx, "permissions", None)
    if permissions is not None and permissions.get().restricts_anything:
        key = caller if caller.startswith("panel:") else f"user:{caller}"
        if permissions.check_route(key, ["cameras"], "/api/ha-camera/webrtc") is not None:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Not permitted")
            return
    host = websocket.client.host if websocket.client else "unknown"
    if not ctx.stream_limiter.check(host):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Slow down")
        return
    if not is_ha_camera(stream):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Unknown stream")
        return
    service = cameras_of(ctx)
    try:
        await service.camera(stream)
    except HACameraError:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Unknown stream")
        return
    await websocket.accept()

    async def fail(code: str) -> None:
        with contextlib.suppress(Exception):
            await websocket.send_text(json.dumps({"type": "error", "code": code}))
            await websocket.close()

    try:
        config = await service.webrtc_config(stream)
    except HACameraError as exc:
        await fail(exc.code)
        return
    session = service.webrtc_session(stream)
    try:
        await websocket.send_text(json.dumps({"type": "config", **config}))
        message = await asyncio.wait_for(websocket.receive_text(), OFFER_SECONDS)
        offer = _message(message)
        sdp = offer.get("sdp") if offer.get("type") == "offer" else None
        if not isinstance(sdp, str) or not sdp.startswith("v=") or len(sdp) > 64 * 1024:
            await fail("bad_offer")
            return
        if offers_audio_upstream(sdp) and not (config["two_way_audio"] and _may_talk(ctx, who)):
            await fail("no_talk")
            return
        await session.offer(sdp)
        await _relay(websocket, session)
    except HACameraError as exc:
        await fail(exc.code)
    except TimeoutError:
        await fail("no_answer")
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        await session.close()
        with contextlib.suppress(Exception):
            await websocket.close()


def _message(text: str) -> dict[str, Any]:
    if len(text) > 70 * 1024:
        return {}
    try:
        value = json.loads(text)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


async def _relay(websocket: WebSocket, session: Any) -> None:
    """Home Assistant's side to the screen and the screen's candidates to Home
    Assistant, until either ends. No answer within ANSWER_SECONDS: TimeoutError."""
    from homeframe.ha.cameras import ANSWER_SECONDS

    first = await session.next(ANSWER_SECONDS)
    while first.get("type") == "candidate":
        # Candidates may come before the answer: the screen holds them.
        await websocket.send_text(json.dumps(first))
        first = await session.next(ANSWER_SECONDS)
    await websocket.send_text(json.dumps(first))
    if first.get("type") == "error":
        return

    async def from_ha() -> None:
        while True:
            said = await session.next()
            await websocket.send_text(json.dumps(said))
            if said.get("type") == "error":
                return

    async def from_screen() -> None:
        while True:
            message = _message(await websocket.receive_text())
            if message.get("type") == "candidate":
                await session.candidate(message.get("candidate"))

    tasks = [asyncio.ensure_future(from_ha()), asyncio.ensure_future(from_screen())]
    try:
        done, _pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
