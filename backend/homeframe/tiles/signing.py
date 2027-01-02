"""Signatures on reviewed gallery tiles (docs/CUSTOM-TILES.md, "Sharing a tile").

A maintainer reviews a tile submitted to the gallery, then signs it with the
project's tile-signing key (Ed25519; the private key is kept offline and never
in the repository). What is signed is not the zip but what the tile *is*:

    homeframe-tile-signature/v1\\n<id>\\n<version>\\n<fingerprint>\\n

so a signature vouches for exactly one id, one version and one content hash
(package.content_hash), and for nothing else: not for a renamed copy, not for
another version, not as a signature on any other kind of message (the first
line keeps it apart from everything else the key could ever sign).

A game somebody wrote (games/packages/, docs/GAME-PACKAGES.md) is signed the
same way with the same key, over a first line of its own
(`homeframe-game-signature/v1`): `kind` says which everywhere below, and a
signature on a tile is never one on a game, whatever their ids.

The public keys this Homeframe trusts are in `TRUSTED_KEYS`, in the source.
There is no setting that adds one: a house trusts what the release it runs
trusts. A fork that publishes its own gallery replaces the key here.

A signature says "this is the file a maintainer reviewed", not "this is safe":
the sandbox and the admin's grant stay the defense.

The maintainer's side, from `backend/`:

    python -m homeframe.tiles.signing keygen KEYFILE        a new key; prints its public line
    python -m homeframe.tiles.signing sign KEYFILE gallery/<id>   writes gallery/<id>/signature.json
    python -m homeframe.tiles.signing verify gallery/<id>
    python -m homeframe.tiles.signing revoke KEYFILE FINGERPRINT REASON   adds a signed
                                                    withdrawal to gallery/revoked-tiles.json
    python -m homeframe.tiles.signing revoke --game KEYFILE FINGERPRINT REASON   the same
                                                    for a game: gallery/revoked-games.json

`sign` and `verify` read from the entry's gallery.json whether it is a tile or a game.

A withdrawal is signed the same way, over its own message
(`homeframe-tile-revocation/v1\\n<fingerprint>\\n<reason>\\n`; a game's starts
`homeframe-game-revocation/v1`): a Homeframe
honors only withdrawals whose signature verifies, so whoever can change the
list on its way to a house cannot switch that house's tiles off.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from homeframe.core.safepath import inside
from homeframe.tiles.manifest import ID_PATTERN, VERSION_PATTERN

SIGNATURE_FORMAT = "homeframe-tile-signature/v1"
SIGNATURE_FILE = "signature.json"
#: A withdrawal is signed too, as its own kind of message: a list someone
#: tampered with can't withdraw a tile from a house.
REVOCATION_FORMAT = "homeframe-tile-revocation/v1"
#: What the gallery holds that is code, and so is signed.
Kind = Literal["tile", "game"]
#: The first line of each kind's messages: what keeps one from passing as another.
SIGNATURE_FORMATS: dict[str, str] = {
    "tile": SIGNATURE_FORMAT, "game": "homeframe-game-signature/v1",
}
REVOCATION_FORMATS: dict[str, str] = {
    "tile": REVOCATION_FORMAT, "game": "homeframe-game-revocation/v1",
}
#: The gallery's list of each kind's withdrawals, and that file's format.
REVOKED_LISTS: dict[str, tuple[str, str]] = {
    "tile": ("revoked-tiles.json", "homeframe-tile-revocations/v1"),
    "game": ("revoked-games.json", "homeframe-game-revocations/v1"),
}
#: Why a tile was withdrawn: a closed list, so nothing the gallery writes is
#: ever shown to the admin as text (tiles/store.py keeps the same list).
REVOKE_REASONS = ("security", "broken", "withdrawn")

#: The project's tile-signing keys: key id -> raw Ed25519 public key, base64.
#: A key id is the first 16 hex digits of the sha256 of the raw key.
TRUSTED_KEYS: dict[str, str] = {
    "66bafdc9deeabee8": "KpAGhpIYWECVQBraXmiYG5MbN+93AauGYz0a+2CG1fA=",
}

_ID = re.compile(ID_PATTERN)
_VERSION = re.compile(VERSION_PATTERN)
_HASH = re.compile(r"^[0-9a-f]{64}$")
_KEY_ID = re.compile(r"^[0-9a-f]{16}$")
_B64_SIG = re.compile(r"^[A-Za-z0-9+/]{86}==$")


def message(tile_id: str, version: str, fingerprint: str, kind: Kind = "tile") -> bytes:
    """The exact bytes a signature covers. Refuses anything malformed, so a
    newline or a space can never make two different tiles one message."""
    if not (_ID.fullmatch(tile_id) and len(tile_id) <= 40):
        raise ValueError(f"not a {kind} id")
    if not _VERSION.fullmatch(version):
        raise ValueError(f"not a {kind} version")
    if not _HASH.fullmatch(fingerprint):
        raise ValueError("not a fingerprint")
    return f"{SIGNATURE_FORMATS[kind]}\n{tile_id}\n{version}\n{fingerprint}\n".encode("ascii")


def revocation_message(fingerprint: str, reason: str, kind: Kind = "tile") -> bytes:
    """The exact bytes a withdrawal's signature covers."""
    if not _HASH.fullmatch(fingerprint):
        raise ValueError("not a fingerprint")
    if reason not in REVOKE_REASONS:
        raise ValueError("not a reason")
    return f"{REVOCATION_FORMATS[kind]}\n{fingerprint}\n{reason}\n".encode("ascii")


def verify_revocation(
    fingerprint: Any, reason: Any, key: Any, signature: Any,
    *, kind: Kind = "tile", trusted: dict[str, str] | None = None,
) -> bool:
    """Whether a withdrawal carries the project's signature. False for
    anything malformed, unknown or wrong."""
    if not isinstance(signature, str) or not _B64_SIG.fullmatch(signature):
        return False
    if not isinstance(fingerprint, str) or not isinstance(reason, str):
        return False
    public = _public(key, trusted)
    if public is None:
        return False
    try:
        public.verify(
            base64.b64decode(signature, validate=True),
            revocation_message(fingerprint, reason, kind),
        )
    except (ValueError, binascii.Error, InvalidSignature):
        return False
    return True


def sign_revocation(
    private: Ed25519PrivateKey, fingerprint: str, reason: str, kind: Kind = "tile"
) -> dict[str, str]:
    """A withdrawal as gallery/revoked-tiles.json (a game's: revoked-games.json)
    and the index hold it."""
    return {
        "fingerprint": fingerprint,
        "reason": reason,
        "key": key_id(private.public_key()),
        "signature": base64.b64encode(
            private.sign(revocation_message(fingerprint, reason, kind))
        ).decode(),
    }


def key_id(public: Ed25519PublicKey) -> str:
    raw = public.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return hashlib.sha256(raw).hexdigest()[:16]


def _public(key: str, trusted: dict[str, str] | None = None) -> Ed25519PublicKey | None:
    keys = TRUSTED_KEYS if trusted is None else trusted
    encoded = keys.get(key) if isinstance(key, str) and _KEY_ID.fullmatch(key) else None
    if not encoded:
        return None
    try:
        public = Ed25519PublicKey.from_public_bytes(base64.b64decode(encoded, validate=True))
    except (ValueError, binascii.Error):
        return None
    # The id must be this key's own: a list that names a key under another id is wrong.
    return public if key_id(public) == key else None


def verify(
    tile_id: str,
    version: str,
    fingerprint: str,
    key: Any,
    signature: Any,
    *,
    kind: Kind = "tile",
    trusted: dict[str, str] | None = None,
) -> bool:
    """Whether `signature` is the project's on exactly this tile (or game). Anything
    malformed, unknown or wrong is simply False: never an exception, never
    "probably fine"."""
    if not isinstance(signature, str) or not _B64_SIG.fullmatch(signature):
        return False
    public = _public(key, trusted)
    if public is None:
        return False
    try:
        signed = message(tile_id, version, fingerprint, kind)
        public.verify(base64.b64decode(signature, validate=True), signed)
    except (ValueError, binascii.Error, InvalidSignature):
        return False
    return True


def sign(
    private: Ed25519PrivateKey, tile_id: str, version: str, fingerprint: str,
    kind: Kind = "tile",
) -> dict[str, str]:
    """A signature record, as signature.json and the gallery's index hold it."""
    return {
        "format": SIGNATURE_FORMATS[kind],
        "key": key_id(private.public_key()),
        "signature": base64.b64encode(
            private.sign(message(tile_id, version, fingerprint, kind))
        ).decode(),
    }


def read_record(raw: Any, kind: Kind = "tile") -> dict[str, str] | None:
    """A signature record's two values, if it has the right shape."""
    if not isinstance(raw, dict) or raw.get("format") != SIGNATURE_FORMATS[kind]:
        return None
    key, signature = raw.get("key"), raw.get("signature")
    if not isinstance(key, str) or not isinstance(signature, str):
        return None
    return {"key": key, "signature": signature}


# --- the maintainer's commands -------------------------------------------------------


def _load_private(path: Path) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit(f"{path} is not an Ed25519 private key")
    return key


def _entry_code(folder: Path) -> tuple[Kind, str, str, str]:
    """A gallery entry's kind, and its package's id, version and fingerprint."""
    from homeframe.games.packages import package as games  # noqa: PLC0415 - the CLI only
    from homeframe.tiles import package as tiles  # noqa: PLC0415 - the CLI only

    meta = json.loads((folder / "gallery.json").read_text("utf-8"))
    kind = meta.get("kind")
    if kind not in SIGNATURE_FORMATS:
        raise SystemExit(f"{folder.name} is not a tile or a game")
    data = Path(inside(folder, str(meta["package"]))).read_bytes()
    found = games.read(data) if kind == "game" else tiles.read(data)
    return kind, found.manifest.id, found.manifest.version, found.hash


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m homeframe.tiles.signing")
    sub = parser.add_subparsers(dest="command", required=True)
    keygen = sub.add_parser("keygen", help="make a new signing key (keep it offline)")
    keygen.add_argument("keyfile", type=Path)
    sign_p = sub.add_parser("sign", help="sign a reviewed gallery tile or game")
    sign_p.add_argument("keyfile", type=Path)
    sign_p.add_argument("entry", type=Path)
    verify_p = sub.add_parser("verify", help="check a gallery tile's or game's signature")
    verify_p.add_argument("entry", type=Path)
    revoke_p = sub.add_parser("revoke", help="withdraw a published tile or game (signed)")
    revoke_p.add_argument("--game", action="store_true", help="the fingerprint is a game's")
    revoke_p.add_argument("keyfile", type=Path)
    revoke_p.add_argument("fingerprint")
    revoke_p.add_argument("reason", choices=REVOKE_REASONS)
    revoke_p.add_argument("--gallery", type=Path, default=Path("../gallery"))
    args = parser.parse_args(argv)

    if args.command == "revoke":
        what: Kind = "game" if args.game else "tile"
        name, list_format = REVOKED_LISTS[what]
        path = args.gallery / name
        doc = (
            json.loads(path.read_text("utf-8")) if path.exists()
            else {"format": list_format, "revoked": []}
        )
        items = [i for i in doc["revoked"] if i.get("fingerprint") != args.fingerprint]
        items.append(
            sign_revocation(_load_private(args.keyfile), args.fingerprint, args.reason, what)
        )
        doc["revoked"] = sorted(items, key=lambda i: i["fingerprint"])
        path.write_text(json.dumps(doc, indent=2) + "\n", "utf-8")
        print(f"withdrew {args.fingerprint[:12]}… ({args.reason})")
        return 0

    if args.command == "keygen":
        if args.keyfile.exists():
            print(f"{args.keyfile} exists; not replaced", file=sys.stderr)
            return 1
        private = Ed25519PrivateKey.generate()
        pem = private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        fd = os.open(args.keyfile, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(pem)
        raw = private.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        print("Add this line to TRUSTED_KEYS in homeframe/tiles/signing.py:")
        print(f'    "{key_id(private.public_key())}": "{base64.b64encode(raw).decode()}",')
        return 0
    if args.command == "sign":
        kind, tile_id, version, fingerprint = _entry_code(args.entry)
        record = sign(_load_private(args.keyfile), tile_id, version, fingerprint, kind)
        (args.entry / SIGNATURE_FILE).write_text(json.dumps(record, indent=2) + "\n", "utf-8")
        print(f"signed {tile_id} {version} ({fingerprint[:12]}…) with key {record['key']}")
        return 0
    kind, tile_id, version, fingerprint = _entry_code(args.entry)
    try:
        record = read_record(json.loads((args.entry / SIGNATURE_FILE).read_text("utf-8")), kind)
    except (OSError, ValueError):
        record = None
    ok = record is not None and verify(tile_id, version, fingerprint, record["key"],
                                       record["signature"], kind=kind)
    print(f"{'ok  ' if ok else 'FAIL'} {tile_id} {version} {fingerprint[:12]}…")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(_main())
