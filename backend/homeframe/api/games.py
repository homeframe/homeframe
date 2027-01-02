"""Games on the TV with phones as controllers (#355, games/): the pages, the
joins and the game socket.

- `GET /play`: the phone's page (the runtime's own bundle, surface `play`):
  for any phone's browser, no app, no account. It joins with the QR code's
  secret (`?j=`) or a typed code.
- `GET /games/screen`: Homeframe for TV's game page (surface `game-screen`),
  opened in the TV app's web view with a one-use ticket from the TV's own
  socket (tv/tv_api.py `tv_game`). A wall opens the same screen from its menu,
  inside its board (frontend pages/games/).
- `POST /api/games/screens`: a screen pass, for a wall's or a signed-in
  browser's own identity, or for a TV's ticket.
- `POST /api/games/join`: a phone into a game: its person when it is a
  signed-in Homeframe phone, else a guest with the name typed.
- `WS /api/games/ws`: the game itself. The first frame says who: `{"type":
  "hello", "screen": <pass>}` or `{"type": "hello", "player": <token>}`.
- `GET /api/games/faces/...`: a member player's face, for the screens of
  that game only.
- `GET /api/games/photos/...`: a photos game's picture, for the screens of
  that game only (never a phone).
- `GET|PUT /api/games/settings`: what the Kids' quiz pays, each kid's level
  (the admin).

Everything answers 404 while the feature is off.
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
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from homeframe.api.runtime import (
    CONFIG_PLACEHOLDER,
    _set_csrf_cookie,
    build_id,
    root_assets,
    runtime_available,
)
from homeframe.auth.csrf import CSRF_COOKIE_NAME, CSRF_HEADER_NAME, tokens_match
from homeframe.auth.deps import current_user, get_context, require_admin, ws_origin_allowed
from homeframe.auth.ingress import ingress_path
from homeframe.auth.users import User
from homeframe.core.context import AppContext
from homeframe.core.logging import get_logger
from homeframe.core.ratelimit import RateLimiter
from homeframe.games import FEATURE, store
from homeframe.games.model import GameSettings
from homeframe.games.packages.rules import MAX_UPDATE_FRAME
from homeframe.games.sessions import GameError, Games, Session, Who, games_of

log = get_logger(__name__)

router = APIRouter(tags=["games"])

#: Typed codes: a few tries a phone, then a pause (a code is short).
CODE_LIMITER = RateLimiter(max_events=10, window_seconds=300)
#: Every join, code or link: enough for a party, not for a scan.
JOIN_LIMITER = RateLimiter(max_events=30, window_seconds=300)
#: A frame from a phone or a screen is small.
MAX_FRAME = 4096


def _on(ctx: AppContext) -> bool:
    try:
        from homeframe.features.gates import feature_on

        return feature_on(ctx, FEATURE)
    except Exception:  # noqa: BLE001 - unreadable switches: off
        return False


def _need_on(ctx: AppContext) -> None:
    if not _on(ctx):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")


def _refuse(error: GameError) -> HTTPException:
    return HTTPException(error.status, detail={"code": error.code})


def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# --- the pages ---------------------------------------------------------------------


def _page(request: Request, ctx: AppContext, surface: str, title: str) -> Response:
    if not _on(ctx):
        return HTMLResponse(_OFF_HTML, status_code=404, headers={"Cache-Control": "no-store"})
    if not runtime_available(ctx.settings):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Runtime bundle is not built")
    page = (ctx.settings.resolved_runtime_dir / "index.html").read_text(encoding="utf-8")
    config = {"surface": surface, "build": build_id(ctx.settings)}
    blob = f'<script type="application/json" id="hd-config">{json.dumps(config)}</script>\n    '
    page = page.replace(CONFIG_PLACEHOLDER, blob + CONFIG_PLACEHOLDER, 1)
    page = root_assets(page, ingress_path(request.scope))
    page = page.replace("<title>Dashboard</title>", f"<title>{title}</title>", 1)
    response = HTMLResponse(page, headers={
        "Cache-Control": "no-store",
        # The join secret or the ticket is in this page's address: never sent on.
        "Referrer-Policy": "no-referrer",
    })
    _set_csrf_cookie(response, request, ctx)
    return response


_OFF_HTML = (
    "<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
    "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
    "<title>Games are off</title>"
    "<style>html,body{margin:0;height:100%;background:#0b0f14;color:#c9d1d9;"
    "font:20px/1.5 system-ui,sans-serif;display:grid;place-items:center;text-align:center}"
    "p{max-width:32em;padding:0 1em}</style></head>"
    "<body><p>Games are turned off in this house.</p></body></html>"
)


@router.get("/play", response_class=HTMLResponse, include_in_schema=False)
def play_page(request: Request, ctx: AppContext = Depends(get_context)) -> Response:
    return _page(request, ctx, "play", "Play")


@router.get("/games/screen", response_class=HTMLResponse, include_in_schema=False)
def screen_page(request: Request, ctx: AppContext = Depends(get_context)) -> Response:
    return _page(request, ctx, "game-screen", "Games")


# --- screens and joins ---------------------------------------------------------------


class ScreenBody(BaseModel):
    ticket: str | None = Field(default=None, max_length=128)


@router.post("/api/games/screens")
async def screen_pass(body: ScreenBody, request: Request,
                      ctx: AppContext = Depends(get_context),
                      user: User | None = Depends(current_user)) -> dict[str, Any]:
    """A screen pass. With a TV's ticket, for that TV (no cookie involved);
    without, for this browser's own identity: a wall's device token or a
    signed-in person, with the CSRF check every cookie-borne call has."""
    _need_on(ctx)
    games = games_of(ctx)
    if body.ticket:
        host = games.redeem(body.ticket)
        if host is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail={"code": "ticket"})
    else:
        _csrf(request)
        from homeframe.api.panels import authenticate_panel_async

        panel = await authenticate_panel_async(request, ctx)
        if panel is not None:
            host = f"panel:{panel.id}"
        elif user is not None:
            host = f"user:{user.id}"
        else:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required")
    token = games.screen_pass(host)
    passed = games.screen(token)
    await games.warm(passed)
    return {"token": token, "games": games.catalog(passed)}


def _csrf(request: Request) -> None:
    if not tokens_match(request.cookies.get(CSRF_COOKIE_NAME),
                        request.headers.get(CSRF_HEADER_NAME)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF token missing or invalid")


class JoinBody(BaseModel):
    secret: str | None = Field(default=None, max_length=64)
    code: str | None = Field(default=None, max_length=12)
    name: str | None = Field(default=None, max_length=80)


async def _who(request: Request, ctx: AppContext, user: User | None) -> Who:
    """A household member when this is their signed-in phone or their own
    app; nobody otherwise (a room's screen is nobody's)."""
    from homeframe.api.panels import authenticate_panel_async
    from homeframe.chores.household import household
    from homeframe.models.person import person_id_for
    from homeframe.panels.personal import owner

    panel = await authenticate_panel_async(request, ctx)
    account = owner(ctx, panel) if panel is not None else user
    entity = getattr(account, "person_entity_id", None) if account is not None else None
    if not entity:
        return Who()
    person = person_id_for(entity)
    for member in household(ctx):
        if member.id == person:
            return Who(person=member.id, name=member.name, kid=member.kid,
                       colour=member.colour, photo=member.photo_url is not None)
    return Who()


@router.post("/api/games/join")
async def join(body: JoinBody, request: Request, ctx: AppContext = Depends(get_context),
               user: User | None = Depends(current_user)) -> dict[str, Any]:
    _need_on(ctx)
    _csrf(request)
    client = _client(request)
    if not JOIN_LIMITER.check(client) or (body.code and not CODE_LIMITER.check(client)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail={"code": "slow_down"})
    games = games_of(ctx)
    session = games.find(secret=body.secret) if body.secret else (
        games.find(code=body.code) if body.code else None)
    if session is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"code": "no_game"})
    who = await _who(request, ctx, user)
    try:
        player, token = games.join(session, who, body.name or "")
    except GameError as error:
        raise _refuse(error) from error
    await games.push(session)
    return {"session": session.id, "player": player.id, "token": token,
            "name": player.name, "guest": player.guest}


# --- the socket ----------------------------------------------------------------------


@router.websocket("/api/games/ws")
async def game_socket(websocket: WebSocket) -> None:
    ctx: AppContext = websocket.app.state.ctx
    if not ws_origin_allowed(websocket):
        await websocket.close(code=4403)
        return
    if not _on(ctx):
        await websocket.close(code=4404)
        return
    await websocket.accept()
    games = games_of(ctx)
    try:
        hello = await asyncio.wait_for(_frame(websocket), timeout=10)
    except (TimeoutError, WebSocketDisconnect, ValueError):
        await _close(websocket, 4401)
        return
    if hello.get("type") != "hello":
        await _close(websocket, 4401)
        return
    try:
        if hello.get("screen"):
            # Whether this page can run a game somebody else wrote (games/packages/):
            # said by a page that knows of them, its sandbox checked there.
            runs = hello.get("packages")
            await _as_screen(websocket, games, str(hello["screen"]),
                             None if runs is None else runs is True)
        elif hello.get("player"):
            await _as_player(websocket, games, str(hello["player"]))
        else:
            await _close(websocket, 4401)
    except WebSocketDisconnect:
        pass


async def _frame(websocket: WebSocket, limit: int = MAX_FRAME) -> dict[str, Any]:
    text = await websocket.receive_text()
    if len(text) > limit:
        raise ValueError("frame too big")
    try:
        data = json.loads(text)
    except RecursionError as exc:  # brackets nested to take the reader down
        raise ValueError("nested too deep") from exc
    if not isinstance(data, dict):
        raise ValueError("not an object")
    return data


async def _close(websocket: WebSocket, code: int) -> None:
    with contextlib.suppress(Exception):
        await websocket.close(code=code)


async def _as_screen(websocket: WebSocket, games: Games, token: str,
                     runs: bool | None = None) -> None:
    passed = games.screen(token)
    if passed is None:
        await _close(websocket, 4401)
        return
    session = games.hosted(passed.host)

    async def tell() -> None:
        if session is not None and session.id in games.sessions:
            await games.push(session)
        else:
            await games.warm(passed)
            await websocket.send_json({"type": "idle", "games": games.catalog(passed, runs=runs)})

    if session is not None:
        session.join_screen(websocket, runs=bool(runs))
    try:
        await tell()
        while True:
            try:
                msg = await _frame(websocket, MAX_UPDATE_FRAME if runs else MAX_FRAME)
            except ValueError:
                continue
            kind = msg.get("type")
            if games.screen(token) is None:
                await _close(websocket, 4401)
                return
            try:
                if kind == "open":
                    if session is not None:
                        session.drop_screen(websocket)
                    session = games.open(passed, str(msg.get("game") or ""),
                                         msg.get("options") if isinstance(msg.get("options"), dict)
                                         else None, runs=bool(runs))
                    session.join_screen(websocket, runs=bool(runs))
                elif session is None or session.id not in games.sessions:
                    session = None
                elif kind == "game":
                    await games.update(session, websocket, msg)
                    continue  # the phones it changed were told; the screen knows
                elif kind == "stopped":
                    if (websocket is not session.runner or session.phase != "playing"
                            or msg.get("round") != session.round):
                        continue
                    games.stopped(session, str(msg.get("reason") or "protocol"))
                elif kind == "start":
                    if session.phase == "results":
                        games.again(session)
                    await games.prepare(session)
                    games.start(session)
                elif kind == "next":
                    games.advance(session)
                elif kind == "again":
                    games.again(session)
                elif kind == "kick":
                    games.leave(session, str(msg.get("player") or ""))
                elif kind == "end":
                    games.end(session)
                    session = None
                if session is not None:
                    session.error = None
            except GameError as error:
                if session is not None:
                    session.error = error.code
                else:
                    await websocket.send_json({"type": "refused", "code": error.code})
            await tell()
    finally:
        if session is not None:
            session.drop_screen(websocket)
            # The phones see the screen go (and come back).
            with contextlib.suppress(Exception):
                await games.push(session)


async def _as_player(websocket: WebSocket, games: Games, token: str) -> None:
    found = games.player(token)
    if found is None:
        # A game that ended, or a token that was never one: the phone starts over.
        await websocket.send_json({"type": "ended"})
        await _close(websocket, 4410)
        return
    session, player = found
    player.sockets.add(websocket)
    try:
        await games.push(session)
        while True:
            try:
                msg = await _frame(websocket)
            except ValueError:
                continue
            if games.player(token) is None:
                await websocket.send_json({"type": "ended"})
                await _close(websocket, 4410)
                return
            kind = msg.get("type")
            if kind == "move" and isinstance(msg.get("move"), dict):
                if session.packaged is not None:
                    # To the screen that runs the game; nobody's view changed yet.
                    await games.press(session, player, msg["move"])
                    continue
                # A move the rules refused (a drawing past its limits, too
                # fast) changes nothing, and nobody is sent anything for it.
                if not games.move(session, player, msg["move"]):
                    continue
            elif kind == "start" and games.may_start(session, player):
                try:
                    if session.phase == "results":
                        games.again(session)
                    await games.prepare(session)
                    games.start(session)
                except GameError as error:
                    session.error = error.code
            elif kind == "leave":
                games.leave(session, player.id)
                await games.push(session)
                return
            else:
                continue  # nothing a phone may say: nobody is sent anything for it
            await games.push(session)
    finally:
        player.sockets.discard(websocket)
        if session.id in games.sessions:
            with contextlib.suppress(Exception):
                await games.push(session)


# --- faces and settings ----------------------------------------------------------------


@router.get("/api/games/faces/{session_id}/{player_id}")
def face(session_id: str, player_id: str, k: str = Query("", max_length=64),
         ctx: AppContext = Depends(get_context)) -> Response:
    """A member player's face, for that game's screens: they hold its key."""
    _need_on(ctx)
    import hmac

    session: Session | None = games_of(ctx).sessions.get(session_id)
    player = session.players.get(player_id) if session else None
    if (session is None or player is None or not player.person
            or not hmac.compare_digest(session.face_key, k)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    person = ctx.people.get(player.person)
    data = ctx.people.read_photo(person) if person and person.photo else None
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return Response(content=data, media_type=person.photo.content_type, headers={
        "Cache-Control": "private, no-store",
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "X-Content-Type-Options": "nosniff",
    })


@router.get("/api/games/photos/{session_id}/{n}")
async def photo(session_id: str, n: int, k: str = Query("", max_length=64),
                ctx: AppContext = Depends(get_context)) -> Response:
    """A photos game's picture (games/photos.py), for that game's screens:
    they hold its key. The phones never get it."""
    _need_on(ctx)
    import hmac

    from fastapi.responses import FileResponse

    from homeframe.pictures import library

    session: Session | None = games_of(ctx).sessions.get(session_id)
    if (session is None or not 0 <= n < len(session.photo_refs)
            or not hmac.compare_digest(session.face_key, k)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    kind, _, ref = session.photo_refs[n].partition("/")
    path = await library.image_path(kind, ref, "hd")
    if not path:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return FileResponse(path, headers={"Cache-Control": "private, no-store",
                                       "X-Content-Type-Options": "nosniff"})


@router.get("/api/games/settings")
def get_settings(ctx: AppContext = Depends(get_context),
                 _admin: User = Depends(require_admin)) -> dict[str, Any]:
    return store.settings(ctx).model_dump(mode="json")


class SettingsBody(BaseModel):
    points_per_right: int = Field(default=0, ge=0, le=10)
    daily_points: int = Field(default=10, ge=0, le=100)
    tv_minutes: int = Field(default=0, ge=0, le=120)
    pass_percent: int = Field(default=80, ge=50, le=100)
    levels: dict[str, int] = Field(default_factory=dict, max_length=64)
    counts_as_tv_time: bool = False


@router.put("/api/games/settings")
async def put_settings(body: SettingsBody, ctx: AppContext = Depends(get_context),
                       admin: User = Depends(require_admin)) -> dict[str, Any]:
    try:
        value = GameSettings(**body.model_dump(), set_by=admin.id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    before = store.settings(ctx).counts_as_tv_time
    saved = store.save(ctx, value)
    ctx.audit.record(actor=admin.id, action="games.settings", target="games",
                     detail={"points_per_right": saved.points_per_right,
                             "daily_points": saved.daily_points, "tv_minutes": saved.tv_minutes,
                             "counts_as_tv_time": saved.counts_as_tv_time})
    if saved.counts_as_tv_time != before:
        await _tvs_follow()
    return saved.model_dump(mode="json")


async def _tvs_follow() -> None:
    """Whether games count as TV time is in each TV's config (`games_tv_time`):
    every TV gets it again now."""
    try:
        from homeframe.tv import tvs

        await tvs.push_all()
    except Exception:  # noqa: BLE001 - a TV gets it on its next connect
        log.exception("games_tv_push_failed")
