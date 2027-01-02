"""The game packages added here, on disk under the data directory:

    <data>/game_packages/<id>/manifest.json, screen.js, phone.js, added.json

    <data>/game_packages/revoked.json

One version of each: adding another replaces it, and a round being played
keeps the one it started with. A package only ever arrives as a file an admin
chose, or one the gallery signed that an admin chose; nothing here fetches
anything. The hash the admin was shown is kept in added.json, and a folder
whose files no longer match it is not played.

As with custom tiles (tiles/store.py): a game added from the gallery keeps the
signature it came with (in added.json), and counts as reviewed only while that
verifies, against this release's keys, for exactly this id, version and hash.
What the gallery withdrew (`revoked.json`, tiles/withdrawn.py) is kept for
good: such a game is not played, exported or added again, and the admin sees
it marked, with why, until they remove it.
"""

from __future__ import annotations

import json
import re
import shutil
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from homeframe.core.logging import get_logger
from homeframe.core.safepath import PathEscape, inside
from homeframe.games.packages.package import GamePackage, PackageRefused, build
from homeframe.tiles import signing
from homeframe.tiles.manifest import ID_PATTERN
from homeframe.tiles.withdrawn import Withdrawn

log = get_logger(__name__)

MAX_GAMES = 40
#: Why a screen stopped a game: a closed list (frontend core/custom-tiles.js `REASONS`).
REASONS = ("load", "unresponsive", "flood", "protocol", "navigation")
_ID = re.compile(ID_PATTERN)
_KEPT = ("manifest.json", "screen.js", "phone.js", "added.json")


class GameStore:
    def __init__(self, root: Path) -> None:
        self._root = root
        self._withdrawn = Withdrawn(root / "revoked.json")
        self._lock = threading.RLock()
        #: The checked packages by id, each with what its files looked like then
        #: (`_look`): read and hashed again only once one of them changed.
        self._checked: dict[str, tuple[tuple, GamePackage | None]] = {}

    def _old(self, folder: Path) -> Path:
        """Where the version before waits while another takes its place. No id
        starts with a dot, so it is never taken for a game."""
        return self._root / f".{folder.name}.old"

    def _recover(self) -> None:
        """An install that stopped halfway (a crash, a full disk): the version
        before is put back when the new one never got there, else it goes."""
        for old in self._root.glob(".*.old"):
            folder = self._dir(old.name[1:-len(".old")])
            if folder is None:
                continue
            if folder.exists():
                shutil.rmtree(old, ignore_errors=True)
            else:
                old.rename(folder)
                log.warning("game_package_recovered", game=folder.name)

    @staticmethod
    def _look(folder: Path) -> tuple | None:
        """What a folder's files look like from outside: cheap, and different
        after any change to them. None when one is missing."""
        try:
            return tuple((s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
                         for s in ((folder / name).stat() for name in _KEPT))
        except OSError:
            return None

    def _dir(self, game_id: str) -> Path | None:
        """A path only for a well-formed id: nothing a request or a package
        says is ever joined to a path as it came."""
        if not isinstance(game_id, str) or len(game_id) > 40 or not _ID.fullmatch(game_id):
            return None
        try:
            return Path(inside(self._root, game_id))
        except PathEscape:  # the pattern refuses such an id already
            return None

    def _added(self, folder: Path) -> dict[str, Any]:
        try:
            raw = json.loads((folder / "added.json").read_text())
        except (OSError, ValueError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def get(self, game_id: str, *, revoked: bool = False) -> GamePackage | None:
        """The game added here, checked against its hash. One the gallery
        withdrew is None, unless `revoked` (the admin's listing)."""
        package = self._held(game_id)
        if package is not None and not revoked and self.revoked(package.hash) is not None:
            return None
        return package

    def _held(self, game_id: str) -> GamePackage | None:
        folder = self._dir(game_id)
        if folder is None:
            return None
        with self._lock:
            if self._old(folder).exists():
                self._recover()
            look = self._look(folder)
            if look is None:
                self._checked.pop(game_id, None)
                return None
            held = self._checked.get(game_id)
            if held is None or held[0] != look:
                held = self._checked[game_id] = (look, self._read(game_id, folder))
            return held[1]

    def _read(self, game_id: str, folder: Path) -> GamePackage | None:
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

    def list(self, *, revoked: bool = False) -> list[GamePackage]:
        if not self._root.is_dir():
            return []
        with self._lock:
            self._recover()
            return [package for child in sorted(self._root.iterdir())
                    if (package := self.get(child.name, revoked=revoked)) is not None]

    def install(self, package: GamePackage) -> bool:
        """Keep the package, in place of another version; False when exactly
        this one is already here. The version before is moved aside, never
        deleted, until the new one is in its place."""
        with self._lock:
            return self._install(package)

    def _install(self, package: GamePackage) -> bool:
        folder = self._dir(package.manifest.id)
        assert folder is not None
        if self.revoked(package.hash) is not None:
            raise PackageRefused("The community gallery withdrew this game, so it can't be added.")
        held = self.get(package.manifest.id, revoked=True)
        if held is not None and held.hash == package.hash:
            return False
        if held is None and len(self.list(revoked=True)) >= MAX_GAMES:
            raise PackageRefused(f"At most {MAX_GAMES} games can be added.")
        staging = self._root / f".{folder.name}.new"
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)
        for name, data in package.files:
            (staging / name).write_bytes(data)
        (staging / "added.json").write_text(json.dumps({
            "hash": package.hash, "at": datetime.now(UTC).isoformat(timespec="seconds")}))
        old = self._old(folder)
        # Left by an install that stopped: what it held was put back or replaced (`get`).
        shutil.rmtree(old, ignore_errors=True)
        if folder.exists():
            folder.rename(old)
        try:
            staging.rename(folder)
        except OSError:
            self._recover()
            raise
        shutil.rmtree(old, ignore_errors=True)
        self._checked.pop(package.manifest.id, None)
        log.info("game_package_added", game=package.manifest.id, hash=package.hash,
                 version=package.manifest.version)
        return True

    def remove(self, game_id: str) -> bool:
        folder = self._dir(game_id)
        if folder is None:
            return False
        with self._lock:
            if self._old(folder).exists():
                self._recover()
            self._checked.pop(game_id, None)
            if not folder.is_dir():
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
        self._note(folder, added)

    @staticmethod
    def _note(folder: Path, added: dict[str, Any]) -> None:
        tmp = folder / "added.new"
        tmp.write_text(json.dumps(added))
        tmp.replace(folder / "added.json")

    # --- the gallery's signature and its withdrawn games --------------------------

    def keep_signature(self, package: GamePackage, record: dict[str, Any]) -> bool:
        """Keep the gallery's signature with the game added here: only one that
        verifies for exactly this version (else nothing is written)."""
        folder = self._dir(package.manifest.id)
        if folder is None or not _signed(package, record):
            return False
        with self._lock:
            added = self._added(folder)
            if added.get("hash") != package.hash:
                return False
            self._note(folder, {**added, "signature": {k: record[k] for k in ("key", "signature")}})
        return True

    def signature(self, package: GamePackage) -> dict[str, str] | None:
        """The gallery's signature kept with this game, only while it verifies
        now (what a backup carries, api/backup_games.py)."""
        folder = self._dir(package.manifest.id)
        added = self._added(folder) if folder is not None else {}
        record = added.get("signature")
        if added.get("hash") != package.hash or not isinstance(record, dict):
            return None
        return record if _signed(package, record) else None

    def reviewed(self, package: GamePackage) -> bool:
        """Whether this game carries a signature that verifies now."""
        return self.signature(package) is not None

    def revoked(self, digest: str) -> str | None:
        """Why the gallery withdrew this fingerprint, or None."""
        return self._withdrawn.why(digest)

    def revocations(self) -> dict[str, str]:
        return self._withdrawn.all()

    def revoke(self, found: dict[str, str]) -> list[str]:
        """Keep the gallery's withdrawn fingerprints, for good. Returns the
        ones that are new here."""
        new = self._withdrawn.add(found)
        if new:
            log.warning("game_packages_revoked", count=len(new))
        return new


def _signed(package: GamePackage, record: dict[str, Any]) -> bool:
    return signing.verify(package.manifest.id, package.manifest.version, package.hash,
                          record.get("key"), record.get("signature"), kind="game")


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
