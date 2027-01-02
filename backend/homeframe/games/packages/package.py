"""A game package: a zip of `manifest.json`, `screen.js` and `phone.js`, and
the hash that names exactly that content. Read by the same strict reader as a
custom tile (tiles/package.py `unpack`): those three names and no other, each
under its size, nothing written to disk under a name the zip gave."""

from __future__ import annotations

import hashlib
import io
import zipfile
from dataclasses import dataclass

from homeframe.games.packages.manifest import (
    MAX_MANIFEST_BYTES,
    Manifest,
    ManifestError,
    parse,
)
from homeframe.tiles.package import PackageRefused, unpack

MAX_SCREEN_BYTES = 128 * 1024
MAX_PHONE_BYTES = 64 * 1024
MAX_ZIP_BYTES = 256 * 1024
FILES = ("manifest.json", "screen.js", "phone.js")
LIMITS = dict(zip(FILES, (MAX_MANIFEST_BYTES, MAX_SCREEN_BYTES, MAX_PHONE_BYTES), strict=True))
EXTENSION = ".hfgame"

__all__ = ["EXTENSION", "FILES", "MAX_ZIP_BYTES", "GamePackage", "PackageRefused", "build", "read"]


@dataclass(frozen=True)
class GamePackage:
    manifest: Manifest
    manifest_bytes: bytes
    screen: bytes
    phone: bytes

    @property
    def files(self) -> tuple[tuple[str, bytes], ...]:
        return tuple(zip(FILES, (self.manifest_bytes, self.screen, self.phone), strict=True))

    @property
    def hash(self) -> str:
        """sha256 over what this is and the three files, each led by its name
        and length. The first line keeps it apart from any tile's hash."""
        digest = hashlib.sha256(b"homeframe-game\n")
        for name, data in self.files:
            digest.update(f"{name}:{len(data)}\n".encode())
            digest.update(data)
        return digest.hexdigest()

    def to_zip(self) -> bytes:
        """The package as a file to share: the same game is the same file."""
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, data in self.files:
                info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, data)
        return out.getvalue()


def build(manifest_bytes: bytes, screen: bytes, phone: bytes) -> GamePackage:
    """A package from its three files, checked."""
    try:
        manifest = parse(manifest_bytes)
    except ManifestError as exc:
        raise PackageRefused(str(exc)) from exc
    for name, data in (("screen.js", screen), ("phone.js", phone)):
        if not data.strip():
            raise PackageRefused(f"{name} is empty.")
        if len(data) > LIMITS[name]:
            raise PackageRefused(
                f"{name} is bigger than {LIMITS[name] // 1024} KB, the most it can be."
            )
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise PackageRefused(f"{name} is not UTF-8 text.") from exc
    return GamePackage(manifest=manifest, manifest_bytes=manifest_bytes, screen=screen,
                       phone=phone)


def read(data: bytes) -> GamePackage:
    """A package from an uploaded file."""
    parts = unpack(data, limits=LIMITS, required=FILES, max_zip=MAX_ZIP_BYTES, kind="game")
    return build(*(parts[name] for name in FILES))
