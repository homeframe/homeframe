"""What the community gallery withdrew, as this house keeps it: a file of
fingerprints and why (custom tiles: tiles/store.py; games: games/packages/store.py).

Each one only with the project's signature on it (signing.py
`verify_revocation`, checked before it reaches `add`), and kept for good once
read: the list is only ever added to, so the gallery dropping a fingerprint
does not bring the thing back.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from homeframe.tiles.signing import REVOKE_REASONS

MAX_WITHDRAWN = 2000
_HASH = re.compile(r"^[0-9a-f]{64}$")


class Withdrawn:
    def __init__(self, path: Path) -> None:
        self._path = path

    def all(self) -> dict[str, str]:
        """Withdrawn fingerprints, and why (REVOKE_REASONS)."""
        try:
            raw = json.loads(self._path.read_text())
        except (OSError, ValueError):
            return {}
        if not isinstance(raw, dict):
            return {}
        return {
            k: v for k, v in raw.items()
            if isinstance(k, str) and _HASH.fullmatch(k) and v in REVOKE_REASONS
        }

    def why(self, digest: str) -> str | None:
        """Why the gallery withdrew this fingerprint, or None."""
        return self.all().get(digest)

    def add(self, found: dict[str, str]) -> list[str]:
        """Add the gallery's withdrawn fingerprints; never removes one.
        Returns the ones that are new here."""
        held = self.all()
        new = [
            digest for digest, why in found.items()
            if _HASH.fullmatch(digest) and why in REVOKE_REASONS and digest not in held
        ]
        if not new:
            return []
        for digest in new:
            if len(held) >= MAX_WITHDRAWN:
                break
            held[digest] = found[digest]
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".new")
        tmp.write_text(json.dumps(held, indent=1, sort_keys=True))
        tmp.replace(self._path)
        return new
