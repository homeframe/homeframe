"""Custom links (#339): pages opened full screen from a board's tiles.

The links themselves are the board's (`Dashboard.links`,
models/dashboard.py), saved, published and rolled back with it, and handed
to a screen in its hello only while the feature is on (api/panel_ws/hello.py)
and, on a Kid or Guest screen, only where the household ticked them
(permissions/service.py `board_for`). Two routes here:

- `GET /api/links/framing`: whether one of a board's links may be shown in a
  frame on the asking screen (core/framing.py), read from the page's own
  headers. The screen names the board and the link, never an address, so the
  server only ever reads pages the household put on a board; nothing of the
  page is passed on, only True, False or None. Answers are kept a few minutes.
- `POST /api/links/check`: the same answer for an address an admin is
  writing (#398), asked as the board editor keeps a link shown as a tile or a
  page, so a site that refuses to be framed is said there, plainly, with the
  menu offered instead. Admins only, and only an address a link may hold
  (`check_link_url`): never a way around a site's refusal, only a reading of it.
- `GET /api/links/ha-panels`: Home Assistant's sidebar pages (its dashboards,
  add-ons' and integrations' own pages), offered in the board editor beside a
  typed address. Never a token in the address: a page of Home Assistant's
  signs in the way it does in any browser.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from homeframe.auth.deps import caller_of, get_context, require_admin, require_viewer
from homeframe.auth.users import User
from homeframe.core import framing
from homeframe.core.context import AppContext
from homeframe.core.logging import get_logger
from homeframe.features.gates import feature_on
from homeframe.ha.errors import HAError, HANotConnected
from homeframe.ha.urls import is_supervisor
from homeframe.models.dashboard import LINK_URL_MAX, canonical_link_url, check_link_url

log = get_logger(__name__)

router = APIRouter(prefix="/api/links", tags=["custom-links"])

FEATURE = "custom_links"
#: How long a page has to answer the framing check before the screen just shows it.
CHECK_TIMEOUT_S = 4.0
#: How long an answer is kept, per address and screen origin.
CHECK_KEEP_S = 300.0
_KEPT_MAX = 256
_kept: dict[tuple[str, str], tuple[float, bool | None]] = {}

#: Home Assistant's own pages that are no app of the household's: its settings,
#: tools and the built-in views. Everything else in its sidebar is offered.
_HA_OWN = frozenset(
    {
        "config",
        "developer-tools",
        "profile",
        "hassio",
        "logbook",
        "history",
        "map",
        "energy",
        "media-browser",
        "todo",
        "calendar",
        "lovelace",
        "notfound",
        "light",
        "security",
        "climate",
        "safe-mode",
        "my",
        "onboarding",
        "home",
    }
)
#: Where a browser usually finds Home Assistant when it says nothing of its own.
DEFAULT_HA_URL = "http://homeassistant.local:8123"


def enabled(ctx: Any) -> bool:
    try:
        return feature_on(ctx, FEATURE)
    except Exception:  # noqa: BLE001 - unknown is off: this feature is opt-in
        log.exception("custom_links_switch_unreadable")
        return False


def _require_on(ctx: AppContext) -> None:
    if not enabled(ctx):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Custom links are switched off")


async def _headers_of(url: str) -> tuple[str, list[str], list[str]] | None:
    """The final address and its frame headers, read without the page's body
    (redirects followed, as the frame would). None when it does not answer."""
    try:
        async with (
            httpx.AsyncClient(
                timeout=CHECK_TIMEOUT_S, follow_redirects=True, max_redirects=5
            ) as client,
            client.stream("GET", url, headers={"Accept": "text/html"}) as reply,
        ):
            return (
                str(reply.url),
                reply.headers.get_list("content-security-policy"),
                reply.headers.get_list("x-frame-options"),
            )
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        log.info("custom_link_unreachable", error=type(exc).__name__)
        return None


async def framing_of(url: str, origin: str | None) -> bool | None:
    key = (url, origin or "")
    now = time.monotonic()
    kept = _kept.get(key)
    if kept is not None and now - kept[0] < CHECK_KEEP_S:
        return kept[1]
    try:
        found = await asyncio.wait_for(_headers_of(url), CHECK_TIMEOUT_S + 1)
    except TimeoutError:
        found = None
    answer = None if found is None else framing.may_frame(found[1], found[2], found[0], origin)
    if len(_kept) >= _KEPT_MAX:
        _kept.clear()
    _kept[key] = (now, answer)
    return answer


def _open_tile_urls(dashboard: Any) -> set[str]:
    """Every outside page an `open` tile on the board names, in the canonical
    form the screen asks about (dashboard.py `canonical_link_url`). Both the
    window's tiles and the tablet's handheld tiles are checked."""
    if dashboard is None:
        return set()
    urls: set[str] = set()
    for page in dashboard.pages:
        for widget in page.widgets:
            if not isinstance(widget.config, dict):
                continue
            tile_lists = [widget.config.get("tiles")]
            handheld = widget.config.get("handheld")
            if isinstance(handheld, dict):
                tile_lists.append(handheld.get("tiles"))
            for tiles in tile_lists:
                if not isinstance(tiles, list):
                    continue
                for tile in tiles:
                    if (
                        isinstance(tile, dict)
                        and tile.get("kind") == "open"
                        and isinstance(tile.get("url"), str)
                    ):
                        try:
                            urls.add(canonical_link_url(tile["url"]))
                        except ValueError:
                            continue
    return urls


@router.get("/framing")
async def link_framing(
    board: str = Query(min_length=1, max_length=64),
    link: str | None = Query(default=None, min_length=1, max_length=32),
    url: str | None = Query(default=None, min_length=1, max_length=2048),
    origin: str | None = Query(default=None, max_length=300),
    tile: bool = Query(default=False),
    ctx: AppContext = Depends(get_context),
    viewer: User | object = Depends(require_viewer),
) -> dict[str, bool | None]:
    """Whether a board's link, or an outside page named by one of its `open`
    tiles, may be shown in a frame on `origin` (the asking screen's): `frames`
    is true, false (the page refuses: the screen says so with its address) or
    null (it could not be told: the screen shows it). A `url` is only checked
    when one of the board's own open tiles names that address (both compared in
    canonical form), so the server never reads a page the caller chose.

    A page opened from an open tile (its own `url`, or `tile=1` for a board
    link its `path` names) must also have its host in the server-owned
    `allowed_embed_hosts` list: `allowed` says whether it is, before `frames`
    is asked. Every page opened from a tile is gated by that list; the house
    menu shows only Homeframe's own pages."""
    if link is None and url is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Give a link or a url")
    if link is not None and url is not None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Give a link or a url, not both"
        )
    _require_on(ctx)
    if origin is not None and not framing.ORIGIN_RE.match(origin):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Not an origin")
    # The published board's, else its draft's (the board editor's preview).
    boards = (ctx.dashboards.get_published(board), ctx.dashboards.get_draft(board))
    permissions = getattr(ctx, "permissions", None)
    policies = permissions.policies_for(caller_of(viewer)) if permissions is not None else None
    if url is not None:
        try:
            wanted = canonical_link_url(url)
        except ValueError:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No such link") from None
        if not any(wanted in _open_tile_urls(found) for found in boards):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No such link")
        # What this caller's screen may not show, it may not ask about either.
        if permissions is not None and policies:
            sample = {
                "pages": [
                    {
                        "widgets": [
                            {"type": "window", "config": {"tiles": [
                                {"kind": "open", "url": wanted}
                            ]}}
                        ]
                    }
                ]
            }
            shown = permissions.board_for(policies, sample)
            kept = shown["pages"][0]["widgets"][0]["config"]["tiles"]
            if not kept or kept[0].get("url") != wanted:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "No such link")
        if not framing.host_listed(wanted, ctx.settings.allowed_embed_hosts_list):
            return {"allowed": False}
        return {"allowed": True, "frames": await framing_of(wanted, origin)}
    entry = None
    for found in boards:
        entry = next((one for one in (found.links if found else []) if one.id == link), None)
        if entry is not None:
            break
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such link")
    # What this caller's screen may not show, it may not ask about either.
    if permissions is not None and policies:
        shown = permissions.board_for(policies, {"links": [entry.model_dump()]})
        if not shown.get("links"):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No such link")
    if tile:
        if not framing.host_listed(entry.url, ctx.settings.allowed_embed_hosts_list):
            return {"allowed": False}
        return {"allowed": True, "frames": await framing_of(entry.url, origin)}
    return {"frames": await framing_of(entry.url, origin)}


class FramingCheck(BaseModel):
    url: str = Field(min_length=1, max_length=LINK_URL_MAX)
    # The admin page's own origin: the screens are served from it too.
    origin: str | None = Field(default=None, max_length=300)


@router.post("/check")
async def check_framing(
    body: FramingCheck,
    ctx: AppContext = Depends(get_context),
    _admin: User = Depends(require_admin),
) -> dict[str, bool | None]:
    """Whether the page at `url` may be shown in a frame on `origin`: true,
    false (it refuses: the editor says so and offers the menu) or null (it
    could not be told from here: the screen tries it)."""
    _require_on(ctx)
    if body.origin is not None and not framing.ORIGIN_RE.match(body.origin):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Not an origin")
    try:
        url = check_link_url(body.url)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return {"frames": await framing_of(url, body.origin)}


def _browser_base(ctx: AppContext, config: dict[str, Any] | None) -> str:
    """Home Assistant's address as a screen's browser reaches it: the one it
    says it has (its internal, then external URL), else the one Homeframe
    uses unless that is the add-on's own (`supervisor`), else the usual one."""
    for key in ("internal_url", "external_url"):
        value = (config or {}).get(key)
        if isinstance(value, str) and value.startswith(("http://", "https://")):
            return value.rstrip("/")
    connection = ctx.ha_config.get()
    if connection is not None and not is_supervisor(connection.base_url):
        return connection.base_url.rstrip("/")
    return DEFAULT_HA_URL


@router.get("/ha-panels")
async def ha_panels(
    ctx: AppContext = Depends(get_context),
    _admin: User = Depends(require_admin),
) -> dict[str, Any]:
    """Home Assistant's sidebar pages that are an app's or a dashboard's own,
    as links a board could hold: `{title, url, path}`, by title."""
    try:
        panels = await ctx.ha.send_command("get_panels")
    except HANotConnected as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Home Assistant is not connected"
        ) from exc
    except HAError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    try:
        config = await ctx.ha.send_command("get_config")
    except (HANotConnected, HAError):
        config = None
    base = _browser_base(ctx, config if isinstance(config, dict) else None)
    out: list[dict[str, str]] = []
    for path, panel in (panels or {}).items() if isinstance(panels, dict) else ():
        if not isinstance(panel, dict) or not isinstance(path, str) or path in _HA_OWN:
            continue
        title = panel.get("title")
        if not isinstance(title, str) or not title.strip():
            continue
        out.append({"title": title.strip()[:32], "url": f"{base}/{path.strip('/')}", "path": path})
    out.sort(key=lambda one: one["title"].lower())
    return {"panels": out, "base": base}
