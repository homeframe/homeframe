"""The sandboxed frame a game package plays in: the custom tiles' own
(tiles/frame.py `compose`), with the game's message rules (assets/game.js)
added to Homeframe's half of it.

- `runs(package)`: for the shared screen that hosts the game. The package's
  two scripts run in the tile's worker, under the tile's policy and keeper.
- `draws()`: for a phone. Homeframe's renderer alone: there is no script of
  any package in it, and its policy starts no worker. It is the same document
  for every game and every phone, so it says nothing about either.
"""

from __future__ import annotations

from functools import lru_cache
from importlib import resources
from typing import TYPE_CHECKING

from homeframe.tiles import frame as tile_frame

if TYPE_CHECKING:
    # As in tiles/frame.py: only its bytes are read, so the browser test can
    # build the real documents with plain Python.
    from homeframe.games.packages.package import GamePackage

headers = tile_frame.headers


@lru_cache(maxsize=4)
def _asset(name: str) -> str:
    return resources.files("homeframe.games.packages").joinpath("assets", name).read_text("utf-8")


def runs(package: GamePackage) -> tuple[str, str]:
    """`(html, content_security_policy)` for the screen that hosts `package`."""
    code = b"\n;\n".join((
        tile_frame._asset("worker.js").encode("utf-8"),
        _asset("api.js").encode("utf-8"),
        package.screen,
        package.phone,
    ))
    return tile_frame.compose(code, bridge=_asset("game.js"), css=_asset("game.css"))


def draws() -> tuple[str, str]:
    """`(html, content_security_policy)` for a phone: a renderer and nothing to run."""
    return tile_frame.compose(None, bridge=_asset("game.js"), css=_asset("game.css"))
