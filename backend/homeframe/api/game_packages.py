"""Game packages (#355, docs/GAME-PACKAGES.md): adding them, and the sandboxed
frames they play in.

  GET    /api/games/packages                 the games added here (admin)
  POST   /api/games/packages/inspect         a file (raw body): what it is; adds nothing
  POST   /api/games/packages                 add that file, in place of an older version
  DELETE /api/games/packages/{id}            remove a game; a round of it ends
  GET    /api/games/packages/export/{id}     the package as a file to share
  GET    /api/games/packages/run/{session}   the frame that runs a game, for the screens of
                                             that game: they hold its key
  GET    /api/games/packages/draw            the frame a phone draws in: Homeframe's own
                                             renderer, nothing of any game, so no sign-in

A package only ever arrives as a file an admin chose, or as a reviewed game an
admin chose in the community gallery (api/gallery.py, which answers with
`looked` and adds with `keep`, as a file does here). The feature is off until
an admin switches it on (Features → Games people made), and needs Games on too.
"""

from __future__ import annotations

import hmac
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response, status

from homeframe.auth.deps import get_context, require_admin
from homeframe.auth.users import User
from homeframe.core.context import AppContext
from homeframe.games.packages import frame
from homeframe.games.packages import package as packages
from homeframe.games.packages.package import GamePackage, PackageRefused
from homeframe.games.packages.store import GameStore, enabled, packages_of
from homeframe.games.sessions import games_of
from homeframe.tiles.manifest import ID_PATTERN

router = APIRouter(prefix="/api/games/packages", tags=["games"])


def require_on(ctx: AppContext = Depends(get_context)) -> None:
    if not enabled(ctx):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Games people made are switched off. Switch them on under Features first.",
        )


def _out(package: GamePackage) -> dict[str, Any]:
    return {**package.manifest.to_json(), "hash": package.hash,
            "bytes": len(package.screen) + len(package.phone)}


def _added(store: GameStore, package: GamePackage) -> dict[str, Any]:
    return {**_out(package), "problem": store.problem(package.manifest.id),
            # Reviewed only while the gallery's signature on exactly this verifies.
            "reviewed": store.reviewed(package), "revoked": store.revoked(package.hash)}


def looked(ctx: AppContext, package: GamePackage) -> dict[str, Any]:
    """What a package is, beside what is here already. Adds nothing."""
    store = packages_of(ctx)
    held = store.get(package.manifest.id, revoked=True)
    return {"game": _out(package),
            "installed": held is not None and held.hash == package.hash,
            # The gallery withdrew exactly this one: it can't be added.
            "revoked": store.revoked(package.hash),
            # Another version of a game with this id: adding this one replaces it.
            "replaces": {**_out(held), "reviewed": store.reviewed(held)}
            if held is not None and held.hash != package.hash else None}


def keep(ctx: AppContext, package: GamePackage, admin: User, *,
         signature: dict[str, str] | None = None) -> dict[str, Any]:
    """Add what the admin looked at; from the gallery, with its signature."""
    store = packages_of(ctx)
    try:
        new = store.install(package)
    except PackageRefused as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    if signature is not None:
        store.keep_signature(package, signature)
    ctx.audit.record(actor=admin.id, action="games.package_add", target=package.manifest.id,
                     detail={"hash": package.hash, "version": package.manifest.version,
                             "new": new, "source": "file" if signature is None else "gallery"})
    return {"game": _added(store, package), "new": new}


@router.get("")
def list_games(ctx: AppContext = Depends(get_context),
               _admin: User = Depends(require_admin)) -> dict[str, Any]:
    store = packages_of(ctx)
    return {"enabled": enabled(ctx), "file_bytes": packages.MAX_ZIP_BYTES,
            "games": [_added(store, package) for package in store.list(revoked=True)]}


async def _read(request: Request) -> GamePackage:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > packages.MAX_ZIP_BYTES:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE,
                f"This file is bigger than {packages.MAX_ZIP_BYTES // 1024} KB, "
                "the most a game can be.",
            )
    try:
        return packages.read(bytes(data))
    except PackageRefused as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error


@router.post("/inspect")
async def inspect(request: Request, ctx: AppContext = Depends(get_context),
                  _admin: User = Depends(require_admin),
                  _on: None = Depends(require_on)) -> dict[str, Any]:
    return looked(ctx, await _read(request))


@router.post("", status_code=status.HTTP_201_CREATED)
async def install(request: Request, hash: str = Query(max_length=64),  # noqa: A002 - the query's own word
                  ctx: AppContext = Depends(get_context), admin: User = Depends(require_admin),
                  _on: None = Depends(require_on)) -> dict[str, Any]:
    package = await _read(request)
    if not hmac.compare_digest(package.hash.encode(), hash.encode()):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "This is not the file you looked at. Choose it again.")
    return keep(ctx, package, admin)


@router.delete("/{game_id}")
async def remove(game_id: str = Path(pattern=ID_PATTERN, max_length=40),
                 ctx: AppContext = Depends(get_context),
                 admin: User = Depends(require_admin)) -> dict[str, Any]:
    # Also while the feature is off: what was added can always be taken away.
    if not packages_of(ctx).remove(game_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such game.")
    games_of(ctx).end_package(game_id)
    ctx.audit.record(actor=admin.id, action="games.package_remove", target=game_id, detail={})
    return {"ok": True}


@router.get("/export/{game_id}")
def export(game_id: str = Path(pattern=ID_PATTERN, max_length=40),
           ctx: AppContext = Depends(get_context),
           _admin: User = Depends(require_admin)) -> Response:
    package = packages_of(ctx).get(game_id)
    if package is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such game.")
    name = f"{game_id}-{package.manifest.version}{packages.EXTENSION}"
    return Response(package.to_zip(), media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{name}"',
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    })


def _page(document: tuple[str, str]) -> Response:
    body, policy = document
    return Response(body, media_type="text/html; charset=utf-8", headers=frame.headers(policy))


@router.get("/draw")
def draw_document(ctx: AppContext = Depends(get_context)) -> Response:
    """What a phone draws in. The policy it carries is the sandbox, also when
    this address is opened by hand: an opaque origin, no network, no worker."""
    if not enabled(ctx):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return _page(frame.draws())


@router.get("/run/{session_id}")
def run_document(session_id: str = Path(max_length=32), k: str = Query("", max_length=64),
                 ctx: AppContext = Depends(get_context)) -> Response:
    """The game, as the page of its sandboxed frame, for that game's screens.
    A phone never holds the key: the game's script can hold the answers."""
    session = games_of(ctx).sessions.get(session_id) if enabled(ctx) else None
    if (session is None or session.packaged is None
            or not hmac.compare_digest(session.face_key.encode(), k.encode())):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return _page(frame.runs(session.packaged.package))
