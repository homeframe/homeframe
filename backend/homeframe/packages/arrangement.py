"""A board's arrangement (#121, #149) in a shared file, and back.

An arrangement names tiles by key (core/arrange.py `tile_keys`), and a key is
the sharer's own entity (`camera:front_door`). A shared file has roles instead
(packages/schema.py): so going out, each key becomes the role of the tile it
names; coming in, each role becomes the key of the tile the importer bound it
to. What an arrangement says about *how* tiles sit travels (order, sizes, pins,
hidden tiles, tiles shown twice, a time of day, a phone's or a TV's own
arrangement); what a rule *watches* (a light, a person, a room's sensor) never
does, and is counted in `left_out` without being named.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any

from homeframe.core.arrange import SHAPES, tile_keys
from homeframe.models.dashboard import MAX_TILE_COPIES, Arrange, NamedPages

_LAYER = ("order", "tiles", "copies")


def _shared_names(
    layer: Mapping[str, Any], role_of: Mapping[str, str]
) -> tuple[dict[str, str], dict[str, str]]:
    """Each tile key's name in the file (a role, or a copy's own name), and
    the copies the file carries (name -> role)."""
    copies: dict[str, str] = {}
    names = dict(role_of)
    made: dict[str, int] = {}
    for copy in sorted(layer.get("copies") or {}):
        role = role_of.get((layer["copies"] or {})[copy])
        if role is None:
            continue
        made[role] = made.get(role, 0) + 1
        name = f"{role}_c{made[role]}"[:24]
        if name in role_of.values() or name in copies:
            continue
        copies[name] = role
        names[copy] = name
    return names, copies


def _share_layer(
    layer: Mapping[str, Any], role_of: Mapping[str, str], counts: dict[str, int]
) -> dict[str, Any] | None:
    names, copies = _shared_names(layer, role_of)
    tiles: dict[str, Any] = {}
    for key, own in (layer.get("tiles") or {}).items():
        name = names.get(key)
        if name is None:
            continue
        out: dict[str, Any] = {}
        if own.get("size"):
            out["size"] = own["size"]
        if own.get("pinned"):
            out["pinned"] = True
        if own.get("hidden"):
            out["hidden"] = True
        when = own.get("when") or {}
        for gate in ("after", "before"):
            if when.get(gate):
                out[gate] = when[gate]
        if any(when.get(gate) for gate in ("presence", "entity")):
            counts["rules"] += 1
        if out:
            tiles[name] = out
    order = [names[k] for k in layer.get("order") or [] if k in names]
    shared: dict[str, Any] = {}
    if order:
        shared["order"] = order
    if tiles:
        shared["tiles"] = tiles
    if copies:
        shared["copies"] = copies
    return shared or None


def share(
    arrange: Mapping[str, Any] | None,
    tiles: Sequence[Mapping[str, Any]],
    role_of_index: Mapping[int, str],
) -> tuple[dict[str, Any] | None, list[str]]:
    """The arrangement as a shared one: `tiles` are the board's own, and
    `role_of_index` says which of them (by place) the file carries and as which
    role. Returns the layout's `arrange` (None when it says nothing) and what
    stayed home, in words."""
    if not arrange:
        return None, []
    keys = tile_keys(list(tiles))
    role_of = {keys[i]: role for i, role in role_of_index.items() if i < len(keys)}
    counts = {"rules": 0}
    out = _share_layer(arrange, role_of, counts) or {}
    shapes = {}
    for shape in SHAPES:
        own = (arrange.get("shapes") or {}).get(shape)
        shared = _share_layer(own, role_of, counts) if own else None
        if shared:
            shapes[shape] = shared
    if shapes:
        out["shapes"] = shapes
    left_out = []
    if counts["rules"]:
        n = counts["rules"]
        left_out.append(
            f"{n} “only show when…” rule{'s' if n != 1 else ''} that "
            f"{'watch' if n != 1 else 'watches'} one of your own things "
            "(its time of day, if it has one, is kept)"
        )
    return out or None, left_out


def _copy_key(source: str, taken: set[str]) -> str:
    n = 2
    while f"{source}~{n}" in taken:
        n += 1
    return f"{source}~{n}"


def _own_names(
    shared: Mapping[str, Any], key_of: Mapping[str, str]
) -> tuple[dict[str, str], dict[str, str]]:
    """Each name in the file's key here (a role's tile, or a copy's own key),
    and the copies made (key -> the key it copies)."""
    names = dict(key_of)
    taken = set(key_of.values())
    copies: dict[str, str] = {}
    for copy in sorted(shared.get("copies") or {}):
        source = key_of.get(shared["copies"][copy])
        if source is None or len(copies) >= MAX_TILE_COPIES:
            continue
        key = _copy_key(source, taken)
        taken.add(key)
        copies[key] = source
        names[copy] = key
    return names, copies


def _own_layer(shared: Mapping[str, Any], key_of: Mapping[str, str]) -> dict[str, Any]:
    names, copies = _own_names(shared, key_of)
    tiles: dict[str, Any] = {}
    for name, own in (shared.get("tiles") or {}).items():
        key = names.get(name)
        if key is None:
            continue
        place = {k: own[k] for k in ("size", "pinned", "hidden") if own.get(k)}
        when = {k: own[k] for k in ("after", "before") if own.get(k)}
        if when:
            place["when"] = when
        if place:
            tiles[key] = place
    out: dict[str, Any] = {
        "order": [names[n] for n in shared.get("order") or [] if n in names],
        "tiles": tiles,
    }
    if copies:
        out["copies"] = copies
    return out


def adopt(
    shared: Mapping[str, Any] | None,
    tiles: Sequence[Mapping[str, Any]],
    role_of_index: Mapping[int, str],
) -> Arrange | None:
    """The importer's arrangement from a shared one: `tiles` are the board just
    built, `role_of_index` the role each was bound for (by place). A role left
    unbound is a tile that is not there; its place, and its copies, are not kept."""
    if not shared:
        return None
    keys = tile_keys(list(tiles))
    key_of = {role: keys[i] for i, role in role_of_index.items() if i < len(keys)}
    own = _own_layer(shared, key_of)
    shapes = {
        shape: _own_layer(layer, key_of)
        for shape, layer in (shared.get("shapes") or {}).items()
        if shape in SHAPES
    }
    if shapes:
        own["shapes"] = shapes
    if not any(own.get(k) for k in _LAYER) and not shapes:
        return None
    return Arrange.model_validate(own)


def roles_by_kind(
    roles: Sequence[tuple[str, str]], keys: Sequence[str], aliases: Mapping[str, Sequence[str]]
) -> dict[int, str]:
    """The role each picked tile stands for, by place, when nobody bound them
    one by one (a room's window made from an installed template, #200): the
    n-th role of a kind is the n-th picked tile of that kind. `roles` are
    (role, kind) in the file's order, `keys` the picks' candidate keys
    (`lights`, `camera:front_door`: the kind is the part before the colon)."""
    kinds = [str(key).split(":", 1)[0] for key in keys]
    taken: set[int] = set()
    out: dict[int, str] = {}
    for role, kind in roles:
        accepts = aliases.get(kind, (kind,))
        index = next((i for i, k in enumerate(kinds) if k in accepts and i not in taken), None)
        if index is not None:
            taken.add(index)
            out[index] = role
    return out


def plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def says(shared: Mapping[str, Any] | None) -> list[str]:
    """What a shared arrangement carries, in words, for the privacy preview."""
    if not shared:
        return []
    layers = [shared, *((shared.get("shapes") or {}).values())]
    sized = sum(1 for layer in layers for t in (layer.get("tiles") or {}).values() if t.get("size"))
    copies = sum(len(layer.get("copies") or {}) for layer in layers)
    hidden = sum(
        1 for layer in layers for t in (layer.get("tiles") or {}).values() if t.get("hidden")
    )
    timed = sum(
        1
        for layer in layers
        for t in (layer.get("tiles") or {}).values()
        if t.get("after") or t.get("before")
    )
    parts = []
    if any(layer.get("order") for layer in layers):
        parts.append("the tiles’ order")
    if sized:
        parts.append(plural(sized, "tile size"))
    if hidden:
        parts.append(f"{hidden} hidden")
    if copies:
        parts.append(plural(copies, "tile") + " shown twice")
    if timed:
        parts.append(plural(timed, "time of day"))
    shapes = [s for s in (shared.get("shapes") or {})]
    if shapes:
        parts.append("its own for " + " and ".join(shapes))
    return ["Arrangement: " + (", ".join(parts) or "which tiles lead")]



def share_pages(
    named: Mapping[str, Any] | None,
    arrange: Mapping[str, Any] | None,
    tiles: Sequence[Mapping[str, Any]],
    role_of_index: Mapping[int, str],
) -> dict[str, Any] | None:
    """A board's named pages (#305) as shared ones: each page's tiles by role
    (a copy by the name the shared arrangement gives it); a tile the file does
    not carry leaves its page, and the page stays. Fewer than two pages is
    none, as on a screen."""
    pages = list((named or {}).get("pages") or [])
    if len(pages) < 2:
        return None
    keys = tile_keys(list(tiles))
    role_of = {keys[i]: role for i, role in role_of_index.items() if i < len(keys)}
    names, _copies = _shared_names(arrange or {}, role_of)
    out = []
    for page in pages:
        shared: dict[str, Any] = {"name": page["name"]}
        if page.get("icon"):
            shared["icon"] = page["icon"]
        said = [names[key] for key in page.get("tiles") or [] if key in names]
        if said:
            shared["tiles"] = list(dict.fromkeys(said))
        out.append(shared)
    return {"nav": (named or {}).get("nav") or "tabs", "pages": out}


def adopt_pages(
    shared: Mapping[str, Any] | None,
    arrange: Mapping[str, Any] | None,
    tiles: Sequence[Mapping[str, Any]],
    role_of_index: Mapping[int, str],
) -> NamedPages | None:
    """The importer's named pages from shared ones, on the board just built:
    each role becomes the key of the tile bound to it (a copy, the key
    `adopt` gave it from the same shared arrangement). A role left unbound
    leaves its page; the page stays, Home holds the rest as ever."""
    if not shared or len(shared.get("pages") or []) < 2:
        return None
    keys = tile_keys(list(tiles))
    key_of = {role: keys[i] for i, role in role_of_index.items() if i < len(keys)}
    names, _copies = _own_names(arrange or {}, key_of)
    taken: list[str] = []
    pages = []
    for page in shared["pages"]:
        base = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", page["name"]).lower())
        base = base.strip("-")[:24] or "page"
        page_id, n = base, 2
        while page_id in taken:
            page_id, n = f"{base}-{n}", n + 1
        taken.append(page_id)
        pages.append({
            "id": page_id,
            "name": page["name"],
            "icon": page.get("icon"),
            "tiles": [names[name] for name in page.get("tiles") or [] if name in names],
        })
    return NamedPages.model_validate({"nav": shared.get("nav") or "tabs", "pages": pages})


def says_pages(shared: Mapping[str, Any] | None) -> list[str]:
    """What shared named pages carry, in words, for the privacy preview: the
    pages' names are words the sharer typed."""
    pages = (shared or {}).get("pages") or []
    if len(pages) < 2:
        return []
    return ["Named pages: " + ", ".join(f"“{page['name']}”" for page in pages)]
