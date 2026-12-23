"""Cameras from Home Assistant, for the screens (ha/cameras.py).

The Frigate routes' twins (api/frigate.py), for a camera named by its entity id:
the list, a still, refreshing stills (MJPEG) and live video (MSE). Read paths
are `require_viewer`, as Frigate's are: a kitchen screen shows a camera without
admin rights. A profile that may not see cameras (permissions/http.py) is
refused these as it is Frigate's.

Every name is checked against Home Assistant's own camera list before it is
read; the Home Assistant token stays on this server.
"""

from __future__ import annotations

import contextlib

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
        cameras = await cameras_of(ctx).cameras()
    except HACameraError as exc:
        # Only the error's code (a fixed word, "unreachable"), never its text (#106 code scanning).
        return {"cameras": [], "error": exc.code}
    return {"cameras": [camera.to_dict() for camera in cameras]}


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
