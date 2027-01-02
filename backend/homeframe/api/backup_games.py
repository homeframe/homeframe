"""The games people made (#355) in the backup, for api/backup.py.

Each one goes in as its own file, the one Export gives (games/packages/package.py
`to_zip`), with the fingerprint an admin saw when adding it. A restore puts that
file through the very reader an import goes through (`read`: the three exact
names, the sizes, the manifest), and keeps the game only when the fingerprint it
computes is the one the backup names. So a backup somebody edited brings in
nothing an import would refuse, and no code under another game's fingerprint.

It only adds or, for a game with the same id, replaces: a game added here and
absent from the backup is left. Whether any of them can be played is still the
feature's own switch.
"""

from __future__ import annotations

import base64
from typing import Any

from homeframe.core.logging import get_logger
from homeframe.games.packages import package as packages
from homeframe.games.packages.package import PackageRefused
from homeframe.games.packages.store import packages_of

log = get_logger(__name__)
#: The longest base64 a file within an import's limit can be.
MAX_TEXT = (packages.MAX_ZIP_BYTES + 2) // 3 * 4


def export_games(ctx: Any) -> list[dict[str, Any]]:
    return [{"id": package.manifest.id, "version": package.manifest.version,
             "hash": package.hash,
             "file": base64.b64encode(package.to_zip()).decode("ascii")}
            for package in packages_of(ctx).list()]


def restore_games(
    ctx: Any, rows: list[dict[str, Any]], counts: dict[str, int], problems: list[str]
) -> None:
    store = packages_of(ctx)
    for row in rows:
        name = row.get("id")
        try:
            text = row["file"]
            if not isinstance(text, str) or len(text) > MAX_TEXT:
                raise PackageRefused("it is bigger than a game can be")
            package = packages.read(base64.b64decode(text, validate=True))
            if package.hash != row.get("hash") or package.manifest.id != name:
                raise PackageRefused(
                    "its code does not match the fingerprint the file names, so it was not added")
            store.install(package)
            counts["game_packages"] += 1
        except (KeyError, TypeError, ValueError) as exc:
            # PackageRefused is a ValueError, and so is bad base64.
            reason = (str(exc) if isinstance(exc, PackageRefused)
                      else "the file's copy is unreadable")
            problems.append(f"game {name!r}: {reason}")
            log.warning("backup_game_skipped", game=name)
