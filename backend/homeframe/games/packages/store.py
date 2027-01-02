"""The game packages added here, on disk under the data directory:

    <data>/game_packages/<id>/manifest.json, screen.js, phone.js, added.json

One version of each: adding another replaces it, and a round being played
keeps the one it started with. A package only ever arrives as a file an admin
chose; nothing here fetches anything. The hash the admin was shown is kept in
added.json, and a folder whose files no longer match it is not played.
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from homeframe.core.logging import get_logger
from homeframe.games.packages.package import GamePackage, PackageRefused, build
from homeframe.tiles.manifest import ID_PATTERN

log = get_logger(__name__)

MAX_GAMES = 40
#: Why a screen stopped a game: a closed list (frontend core/custom-tiles.js `REASONS`).
REASONS = ("load", "unresponsive", "flood", "protocol", "navigation")
_ID = re.compile(ID_PATTERN)


class GameStore:
    def __init__(self, root: Path) -> None:
        self._root = root

    def _dir(self, game_id: str) -> Path | None:
        """A path only for a well-formed id: nothing a request or a package
        says is ever joined to a path as it came."""
        if not isinstance(game_id, str) or len(game_id) > 40 or not _ID.fullmatch(game_id):
            return None
        return self._root / game_id

    def _added(self, folder: Path) -> dict[str, Any]:
        try:
            raw = json.loads((folder / "added.json").read_text())
        except (OSError, ValueError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def get(self, game_id: str) -> GamePackage | None:
        folder = self._dir(game_id)
        if folder is None or not folder.is_dir():
            return None
        try:
            package = build(*((folder / name).read_bytes()
                              for name in ("manifest.json", "screen.js", "phone.js")))
        except (OSError, PackageRefused):
            log.warning("game_package_unreadable", game=game_id)
            return None
        if package.manifest.id != game_id or package.hash != self._added(folder).get("hash"):
            log.warning("game_package_hash_mismatch", game=game_id)
            return None
        return package

    def list(self) -> list[GamePackage]:
        if not self._root.is_dir():
            return []
        return [package for child in sorted(self._root.iterdir())
                if child.is_dir() and (package := self.get(child.name)) is not None]

    def install(self, package: GamePackage) -> bool:
        """Keep the package, in place of another version; False when exactly
        this one is already here."""
        folder = self._dir(package.manifest.id)
        assert folder is not None
        held = self.get(package.manifest.id)
        if held is not None and held.hash == package.hash:
            return False
        if held is None and len(self.list()) >= MAX_GAMES:
            raise PackageRefused(f"At most {MAX_GAMES} games can be added.")
        staging = self._root / f".{folder.name}.new"
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)
        for name, data in package.files:
            (staging / name).write_bytes(data)
        (staging / "added.json").write_text(json.dumps({
            "hash": package.hash, "at": datetime.now(UTC).isoformat(timespec="seconds")}))
        shutil.rmtree(folder, ignore_errors=True)
        staging.rename(folder)
        log.info("game_package_added", game=package.manifest.id, hash=package.hash,
                 version=package.manifest.version)
        return True

    def remove(self, game_id: str) -> bool:
        folder = self._dir(game_id)
        if folder is None or not folder.is_dir():
            return False
        shutil.rmtree(folder)
        log.info("game_package_removed", game=game_id)
        return True

    # --- what the screens' watchdogs said ----------------------------------------

    def problem(self, game_id: str) -> dict[str, str] | None:
        """Why a screen last stopped this version, and when; None if none did."""
        folder = self._dir(game_id)
        found = self._added(folder).get("problem") if folder is not None else None
        return found if isinstance(found, dict) and found.get("reason") in REASONS else None

    def stopped(self, package: GamePackage, reason: str) -> None:
        folder = self._dir(package.manifest.id)
        if folder is None or reason not in REASONS:
            return
        added = self._added(folder)
        if added.get("hash") != package.hash:
            return  # removed or replaced since
        added["problem"] = {"reason": reason, "at": datetime.now(UTC).isoformat(timespec="seconds")}
        tmp = folder / "added.new"
        tmp.write_text(json.dumps(added))
        tmp.replace(folder / "added.json")


def packages_of(ctx: Any) -> GameStore:
    store = getattr(ctx, "_game_packages", None)
    if store is None:
        store = GameStore(Path(ctx.settings.data_dir) / "game_packages")
        ctx._game_packages = store  # noqa: SLF001
    return store


def enabled(ctx: Any) -> bool:
    """Whether the house turned packages on (and Games with them)."""
    from homeframe.features.gates import feature_on
    from homeframe.games import FEATURE as GAMES
    from homeframe.games.packages import FEATURE

    try:
        return feature_on(ctx, FEATURE) and feature_on(ctx, GAMES)
    except Exception:  # noqa: BLE001 - unreadable switches: off
        return False
