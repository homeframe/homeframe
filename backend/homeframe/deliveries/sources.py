"""Where the house's packages are read from: Home Assistant's sensors, found on their own.

Homeframe asks no carrier, shop or mailbox for anything: a house that tracks
its deliveries does so in Home Assistant, and these are the sensors it gets.

- **Mail and Packages** (HACS, `mail_and_packages`): it reads the house's own
  email in Home Assistant and keeps a count per carrier for today, reset each
  night: `sensor.mail_<carrier>_delivering` (coming today, not yet there) and
  `sensor.mail_<carrier>_delivered`, Amazon's as `sensor.mail_amazon_packages`
  and `..._delivered`, and the day's totals `sensor.mail_packages_in_transit`
  and `sensor.mail_packages_delivered`. The totals are the counts when Home
  Assistant has them; the carriers say whose they are.
- **17TRACK** (`seventeentrack`): a count per status for every package on the
  account (`sensor.17track_in_transit`, `..._delivered`, ...). It knows no
  "today": in transit is "on the way", and a delivered count that grows is a
  delivery now (service.py remembers the day's). An older 17TRACK sensor
  also lists its packages (`packages`), whose names are used when it does.
- **A package at the door**: a binary sensor that says a camera sees a
  package. Frigate's integration makes `binary_sensor.<camera>_package_occupancy`;
  Frigate makes one for each zone too (`<zone>_package_occupancy`), which is
  the camera's that has the zone; UniFi Protect, Reolink and others name
  theirs with "package" too.
- **One picked by hand** (Household → Packages): any sensor whose number is
  packages coming today or delivered today, or any binary sensor that is on
  while a package is at the door.

Everything here is pure: the registry's entities and their states in, what
to watch and what it says out.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

# What a sensor counts.
COMING = "coming"        # coming today, not yet delivered
DELIVERED = "delivered"  # delivered today (17TRACK: still on the account)
ON_THE_WAY = "on_the_way"  # in transit, no day known (17TRACK)
PORCH = "porch"          # on while a package is at the door
ROLES = (COMING, DELIVERED, ON_THE_WAY, PORCH)
PICKABLE = (COMING, DELIVERED, PORCH)

MAIL_AND_PACKAGES = "mail_and_packages"
SEVENTEENTRACK = "seventeentrack"
FRIGATE = "frigate"

# Mail and Packages' carriers, as its sensors name them, and as a person does.
CARRIERS = {
    "usps": "USPS", "ups": "UPS", "fedex": "FedEx", "dhl": "DHL", "amazon": "Amazon",
    "capost": "Canada Post", "royal": "Royal Mail", "auspost": "Australia Post",
    "poczta_polska": "Poczta Polska", "inpost_pl": "InPost", "dpd_com_pl": "DPD",
    "gls": "GLS", "hermes": "Hermes", "evri": "Evri", "dpd": "DPD", "post_nl": "PostNL",
    "post_de": "Deutsche Post", "post_at": "Österreichische Post",
    "bonshaw_distribution_network": "BDN",
    "purolator": "Purolator", "intelcom": "Intelcom", "walmart": "Walmart", "ontrac": "OnTrac",
}
_MP_TOTAL = {"mail_packages_in_transit": COMING, "mail_packages_delivered": DELIVERED}
_MP_CARRIER = re.compile(
    r"^mail_(?P<carrier>[a-z_]+?)_(?P<what>delivering|delivered|packages|packages_delivered)$")
_17_STATUS = {
    "in_transit": ON_THE_WAY, "delivered": DELIVERED,
    "ready_to_be_picked_up": ON_THE_WAY, "out_for_delivery": COMING,
}
_17_PREFIX = re.compile(r"^(?:17track|seventeentrack)_(?:packages_)?")
_UNKNOWN = frozenset({"", "unknown", "unavailable", "none"})
# A package sensor's device classes that are not "a package is here".
_NOT_PRESENT = frozenset({"battery", "connectivity", "problem", "tamper", "update", "power"})


@dataclass(frozen=True)
class Source:
    entity_id: str
    role: str
    #: Whose it is ("UPS", "17TRACK", "Front door"): what a delivered line names.
    name: str
    #: Where it comes from: mail_and_packages, seventeentrack, frigate, or the
    #: platform of a camera's own sensor; "picked" for one the household chose.
    kind: str
    #: A day's total (Mail and Packages' `mail_packages_*`), not one carrier's.
    total: bool = False
    #: For a package at the door: the camera that sees it, as the screens name
    #: it (Frigate's name, or Home Assistant's `camera.x`); "" none known.
    camera: str = ""

    def public(self) -> dict[str, Any]:
        return {"entity_id": self.entity_id, "role": self.role, "name": self.name,
                "kind": self.kind, "camera": self.camera}


def _tokens(object_id: str) -> list[str]:
    return object_id.lower().split("_")


def _mail_and_packages(info: Any) -> Source | None:
    if info.domain != "sensor":
        return None
    object_id = info.entity_id.split(".", 1)[1].lower()
    if object_id in _MP_TOTAL:
        return Source(info.entity_id, _MP_TOTAL[object_id], "", MAIL_AND_PACKAGES, total=True)
    found = _MP_CARRIER.match(object_id)
    if not found:
        return None
    carrier, what = found["carrier"], found["what"]
    if what.startswith("packages"):
        # Amazon's: `mail_amazon_packages` (today) and `..._packages_delivered`.
        if carrier != "amazon":
            return None
        what = "delivered" if what == "packages_delivered" else "delivering"
    if carrier not in CARRIERS:
        return None
    role = DELIVERED if what == "delivered" else COMING
    return Source(info.entity_id, role, CARRIERS[carrier], MAIL_AND_PACKAGES)


def _seventeentrack(info: Any) -> Source | None:
    if info.domain != "sensor":
        return None
    object_id = _17_PREFIX.sub("", info.entity_id.split(".", 1)[1].lower())
    role = _17_STATUS.get(object_id)
    return Source(info.entity_id, role, "17TRACK", SEVENTEENTRACK) if role else None


def is_porch_sensor(info: Any) -> bool:
    """A binary sensor that is on while a camera sees a package."""
    if info.domain != "binary_sensor" or getattr(info, "disabled", False):
        return False
    if (getattr(info, "platform", "") or "") == MAIL_AND_PACKAGES:
        return False
    if (info.device_class or "") in _NOT_PRESENT:
        return False
    return "package" in _tokens(info.entity_id.split(".", 1)[1]) or "packages" in _tokens(
        info.entity_id.split(".", 1)[1])


def _porch_camera(info: Any, cameras: list[Any], frigate: Iterable[str],
                 zones: Mapping[str, str] | None = None) -> str:
    """The camera at a package sensor, as the screens name it: Frigate's camera
    for Frigate's sensor (`front_door_package_occupancy` → `front_door`), or
    the camera with the zone for a zone's (`porch_area_package_occupancy` →
    the camera that has `porch_area`); else Home Assistant's camera on the
    same device, `camera.x`; else none."""
    object_id = info.entity_id.split(".", 1)[1]
    frigate = list(frigate)
    if (getattr(info, "platform", "") or "") == FRIGATE:
        base = re.sub(r"_package(s)?(_occupancy|_detected|_present)?$", "", object_id)
        if base in frigate:
            return base
        if zones and base in zones:
            return zones[base]
        if not frigate:
            return base
    device = getattr(info, "device_id", None)
    same = [c for c in cameras if device and getattr(c, "device_id", None) == device
            and not getattr(c, "disabled", False)]
    if same:
        name = same[0].entity_id.split(".", 1)[1]
        return name if name in frigate else same[0].entity_id
    return ""


def _place(info: Any) -> str:
    """"Front door", from the sensor's device or area or name, as the house named it."""
    for value in (getattr(info, "device_name", None), getattr(info, "area_name", None)):
        if value:
            return str(value)
    words = re.sub(r"(?i)\b(package(s)?|occupancy|detected|present)\b", " ", str(info.name or ""))
    return " ".join(words.split()).strip(" -_")


def discover(
    entities: Iterable[Any],
    *,
    picked: Iterable[Mapping[str, Any]] = (),
    ignored: Iterable[str] = (),
    frigate: Iterable[str] = (),
    zones: Mapping[str, str] | None = None,
) -> list[Source]:
    """Every source in the house: found on their own, less the ignored ones,
    plus the ones picked by hand (a pick wins over what was found for it)."""
    entities = [e for e in entities if not getattr(e, "disabled", False)]
    by_id = {e.entity_id: e for e in entities}
    cameras = [e for e in entities if e.domain == "camera"]
    frigate = list(frigate)
    skip = set(ignored)
    chosen: dict[str, Source] = {}
    for raw in picked:
        entity_id, role = str(raw.get("entity_id") or ""), str(raw.get("role") or "")
        if role not in PICKABLE or "." not in entity_id:
            continue
        info = by_id.get(entity_id)
        name = str(raw.get("name") or "").strip() or (str(info.name) if info and info.name else "")
        camera = (_porch_camera(info, cameras, frigate, zones)
                  if info and role == PORCH else "")
        chosen[entity_id] = Source(entity_id, role, name, "picked", camera=camera)
    found: list[Source] = []
    for info in entities:
        if info.entity_id in skip or info.entity_id in chosen:
            continue
        platform = getattr(info, "platform", "") or ""
        object_id = info.entity_id.split(".", 1)[1].lower()
        source = None
        if platform == MAIL_AND_PACKAGES or (not platform and object_id.startswith("mail_")):
            source = _mail_and_packages(info)
        elif platform == SEVENTEENTRACK or (not platform and _17_PREFIX.match(object_id)):
            source = _seventeentrack(info)
        elif is_porch_sensor(info):
            source = Source(info.entity_id, PORCH, _place(info), platform or "camera",
                            camera=_porch_camera(info, cameras, frigate, zones))
        if source is not None:
            found.append(source)
    return sorted([*found, *chosen.values()], key=lambda s: (ROLES.index(s.role), s.entity_id))


def _count(state: Mapping[str, Any] | None) -> int | None:
    """A sensor's whole number of packages; None when it has none to say."""
    raw = str((state or {}).get("state") or "").strip().lower()
    if raw in _UNKNOWN:
        return None
    try:
        return max(0, int(float(raw)))
    except ValueError:
        return None


def _on(state: Mapping[str, Any] | None) -> bool:
    return str((state or {}).get("state") or "").lower() == "on"


def changed_at(state: Mapping[str, Any] | None) -> float | None:
    """When a state last changed, in seconds since the epoch."""
    raw = (state or {}).get("last_changed")
    if isinstance(raw, (int, float)):
        return float(raw)
    if isinstance(raw, str) and raw:
        from datetime import datetime

        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def package_names(state: Mapping[str, Any] | None) -> list[str]:
    """An older 17TRACK sensor's packages, by the name given to each (else its number)."""
    out = []
    for item in ((state or {}).get("attributes") or {}).get("packages") or []:
        if isinstance(item, dict):
            name = str(item.get("friendly_name") or item.get("tracking_number") or "").strip()
            if name:
                out.append(name[:60])
    return out


@dataclass(frozen=True)
class Reading:
    """What the sensors say now (before the day's memory of 17TRACK's deliveries)."""

    #: Coming today and not yet delivered; None when no source knows today's.
    coming: int | None
    #: Delivered today, per name ("UPS": 1); the day's sources only.
    delivered: dict[str, int]
    #: Delivered today in all, when a day's total says it (Mail and Packages).
    delivered_total: int | None
    #: On the way, no day known (17TRACK); None with no such source.
    on_the_way: int | None
    #: 17TRACK's delivered counts, by entity: service.py tells a new delivery by them.
    tracked: dict[str, int]
    #: The package sensors that are on: (source, since).
    porch: list[tuple[Source, float | None]]


def read(sources: Iterable[Source], states: Mapping[str, Mapping[str, Any] | None]) -> Reading:
    coming_total: int | None = None
    coming_sum: int | None = None
    delivered_total: int | None = None
    delivered: dict[str, int] = {}
    on_the_way: int | None = None
    tracked: dict[str, int] = {}
    porch: list[tuple[Source, float | None]] = []
    for source in sources:
        state = states.get(source.entity_id)
        if source.role == PORCH:
            if _on(state):
                porch.append((source, changed_at(state)))
            continue
        count = _count(state)
        if count is None:
            continue
        if source.kind == SEVENTEENTRACK:
            if source.role == DELIVERED:
                tracked[source.entity_id] = count
            elif source.role == ON_THE_WAY:
                on_the_way = (on_the_way or 0) + count
            elif source.role == COMING:
                coming_sum = (coming_sum or 0) + count
            continue
        if source.role == COMING:
            if source.total:
                coming_total = (coming_total or 0) + count
            else:
                coming_sum = (coming_sum or 0) + count
        elif source.role == DELIVERED:
            if source.total:
                delivered_total = (delivered_total or 0) + count
            elif count:
                name = source.name or "Package"
                delivered[name] = delivered.get(name, 0) + count
    coming = coming_total if coming_total is not None else coming_sum
    return Reading(coming, delivered, delivered_total, on_the_way, tracked, porch)
