#!/usr/bin/env python3
"""Pack a custom tile's folder into a .hftile file (docs/CUSTOM-TILES.md), or a
game's into a .hfgame file (docs/GAME-PACKAGES.md).

    python3 scripts/pack-tile.py examples/custom-tiles/big-number [out-dir]
    python3 scripts/pack-tile.py examples/games/only-one [out-dir]

A tile's folder holds manifest.json and tile.js (a tile has no stylesheet:
Homeframe refuses a file with a tile.css); a game's, manifest.json, screen.js
and phone.js. Which it is, the manifest's "schema" says. The file is a zip of
exactly those, and the fingerprint printed is the one the admin shows when the
file is added: sha256 over the files (each led by its name and length), so the
same tile or game always has the same fingerprint. Standard library only;
Homeframe checks the file again when it is added.
"""

from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path

FILES = ("manifest.json", "tile.js", "tile.css")
GAME_SCHEMA = "homeframe-game/v1"
GAME_FILES = ("manifest.json", "screen.js", "phone.js")


def fingerprint(parts: dict[str, bytes], names: tuple[str, ...] = FILES) -> str:
    # A game's starts with what it is (backend games/packages/package.py).
    digest = hashlib.sha256(b"homeframe-game\n" if names == GAME_FILES else b"")
    for name in names:
        data = parts.get(name, b"")
        digest.update(f"{name}:{len(data)}\n".encode())
        digest.update(data)
    return digest.hexdigest()


def pack(folder: Path, out_dir: Path) -> tuple[Path, str]:
    if not (folder / "manifest.json").exists():
        raise SystemExit(f"{folder} has no manifest.json")
    manifest = json.loads((folder / "manifest.json").read_bytes())
    game = manifest.get("schema") == GAME_SCHEMA
    names, required = (GAME_FILES, GAME_FILES) if game else (FILES, FILES[:2])
    parts = {name: (folder / name).read_bytes() for name in names if (folder / name).exists()}
    for name in required:
        if name not in parts:
            raise SystemExit(f"{folder} has no {name}")
    kind = "hfgame" if game else "hftile"
    out = out_dir / f"{manifest['id']}-{manifest['version']}.{kind}"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            if parts.get(name):
                info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, parts[name])
    return out, fingerprint(parts, names)


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        print(__doc__.strip().splitlines()[3].strip(), file=sys.stderr)
        return 2
    folder = Path(argv[1])
    out_dir = Path(argv[2]) if len(argv) == 3 else Path.cwd()
    out_dir.mkdir(parents=True, exist_ok=True)
    out, digest = pack(folder, out_dir)
    print(f"{out}\nfingerprint {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
