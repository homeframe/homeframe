"""A wall screen's page about the hand gestures it sees (#241,
docs/help/hand-gestures.md).

  POST /api/screen/gestures/heard     the page saw a gesture: its action and
                                      the `homeframe_gesture` event
  POST /api/screen/gestures/too-slow  one look took too much of the screen's
                                      processor: gestures go off for it

On a wall (a Pi or a PC), the page's browser looks for a hand while the
screen's agent gives it the camera (agent camera.py `GestureCamera`,
frontend runtime/gestures.js); the frames stay in the browser, and only the
gesture's name comes here. Panel token only (the page's cookie, with its
CSRF token); a screen that is not a wall is refused (a tablet's app says it
with its own token, `POST /api/agent/gesture`).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from homeframe.auth.deps import require_csrf

router = APIRouter(prefix="/api/screen/gestures", tags=["gestures"])


class Heard(BaseModel):
    gesture: str = Field(max_length=32)


class TooSlow(BaseModel):
    #: The average milliseconds one look took.
    ms: int = Field(ge=0, le=60_000)


async def _wall(request: Request):
    from homeframe.api.panels import authenticate_panel_async
    from homeframe.panels.av import is_wall

    panel = await authenticate_panel_async(request, request.app.state.ctx)
    if panel is None:
        raise HTTPException(status_code=401, detail="Not a screen.")
    if not is_wall(panel):
        raise HTTPException(status_code=409, detail="Only a wall screen's page says this.")
    return panel


@router.post("/heard")
async def heard(body: Heard, request: Request, _csrf: None = Depends(require_csrf)) -> dict:
    from homeframe.panels import tablet_gestures

    panel = await _wall(request)
    return await tablet_gestures.heard(request.app.state.ctx, panel, body.gesture)


@router.post("/too-slow")
async def too_slow(body: TooSlow, request: Request, _csrf: None = Depends(require_csrf)) -> dict:
    from homeframe.panels import tablet_gestures

    panel = await _wall(request)
    return tablet_gestures.too_slow(request.app.state.ctx, panel, body.ms)
