"""Which photo a Frame TV shows next, and that photo made the TV's size (#398).

The photos are chosen as for every other screen: `core/frames.py` `photo_plan`
says whose (the TV's own albums, a room's, or the ones the house's screens
rest on), then the people left out, the photo rules, today's memories first
and the kids' drawings among them, by the same functions a wall's photo list
goes through (api/photos.py). Only still pictures; the ones that fit a wide
screen when there are any. What this TV has shown is remembered (pictures/
shown.py), so a picture does not come back until all have had their turn.

It is sent at exactly the TV's own size: a Frame puts a mat around anything
else, and does not let it be taken away. A photo near the TV's shape is
cropped around its focus; any other is shown whole over a blurred copy of
itself, as a Frame screen does. Written from pixels alone, so no location or
other metadata from the original reaches the TV.
"""

from __future__ import annotations

import asyncio
import io
from dataclasses import replace
from datetime import date
from types import SimpleNamespace
from typing import Any

from PIL import Image, ImageFilter, ImageOps

from homeframe.art_tv.model import ArtTv
from homeframe.core import frames
from homeframe.models.frame import FrameSettings
from homeframe.pictures import drawings, focus, library, shape
from homeframe.pictures import rules as photo_rules

QUALITY = 92
#: The width the blurred copy is made at before it is stretched.
BLUR_WIDTH = 96


def screen_id(tv: ArtTv) -> str:
    """The name its shown photos are remembered under."""
    return f"art-{tv.id}"


def plan_for(ctx: Any, tv: ArtTv) -> frames.PhotoPlan:
    screen = SimpleNamespace(
        id=screen_id(tv), room_id=None, screensaver_id=None,
        photos_from=f"room:{tv.room_id}" if tv.room_id else None,
        frame=FrameSettings(albums=tv.albums, leave_out=tv.leave_out, rules=tv.rules),
    )
    return frames.photo_plan(ctx, screen)


async def choices(ctx: Any, tv: ArtTv, size: tuple[int, int]) -> dict[str, bool]:
    """The pictures this TV may show, the next one first: each one's ref, and
    whether it is a child's drawing (always shown whole)."""
    from homeframe.api.photos import arrange
    from homeframe.core.screensavers import manifest_refs

    plan = plan_for(ctx, tv)
    refs = await library.leave_out(await library.album_items(list(plan.albums)),
                                   plan.options.leave_out)
    refs = [ref for ref in refs if not ref.startswith("v/")]
    if "bundled" not in plan.albums and all(ref.startswith("b/") for ref in refs):
        # The sample scenes a wall falls back on while Immich is down: the TV
        # already has a picture, and keeps it.
        return {}
    shapes = await asyncio.to_thread(shape.shapes_for, library.cache_dir(), refs)
    who = await drawings.of_albums(plan.albums)
    drawn = [ref for ref in refs if ref in who]
    photos = photo_rules.keep([ref for ref in refs if ref not in who], shapes,
                              plan.options.rules)
    # By its shape more than its pixels: judged at half the TV's size, or an
    # album of ten-year-old photos would come down to the few big ones.
    photos = shape.choose(photos, shapes, "prefer", (size[0] // 2, size[1] // 2))
    entries = drawings.mark(manifest_refs(photos + drawn), who, shapes)
    today = date.today()
    birthdays = (await library.immich_birthdays(today, plan.options.leave_out)
                 if plan.options.rules.birthdays else {})
    # One picture at a time, hours apart: always the ones not seen yet first.
    options = replace(plan.options,
                      rules=plan.options.rules.model_copy(update={"no_repeats": True}))
    ordered, _kept, _report = arrange(entries, shapes, options, today=today,
                                      screen=screen_id(tv), birthdays=birthdays)
    return {ref: ref in who for ref in map(photo_rules.ref_of, ordered)}


async def make(ref: str, size: tuple[int, int], *, whole: bool = False) -> bytes | None:
    """This photo as a JPEG of exactly `size`; None when it cannot be read."""
    kind, _, name = ref.partition("/")
    source: bytes | str | None = None
    if kind == "i":
        # A wall's copy of an Immich photo is its preview, soft on a 4K panel.
        source = await library.immich_full_picture(name)
    if source is None:
        source = await library.image_path(kind, name, "4k")
    if source is None:
        return None
    point = focus.known(library.cache_dir(), ref)
    try:
        return await asyncio.to_thread(_render, source, size, point, whole)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def _render(source: bytes | str, size: tuple[int, int],
            point: tuple[float, float] | None, whole: bool = False) -> bytes:
    if isinstance(source, str):
        with open(source, "rb") as handle:
            source = handle.read()
    image = ImageOps.exif_transpose(library.open_picture(source)).convert("RGB")
    at = point or focus.point_of(image)
    ratio = (image.width / image.height) / (size[0] / size[1])
    centering = (at[0] / 100, at[1] / 100)
    if not whole and max(ratio, 1 / ratio) <= shape.FIT_TOLERANCE:
        out = ImageOps.fit(image, size, Image.LANCZOS, centering=centering)
    else:
        small = (BLUR_WIDTH, max(1, round(BLUR_WIDTH * size[1] / size[0])))
        fill = ImageOps.fit(image, small, Image.LANCZOS, centering=centering)
        out = fill.filter(ImageFilter.GaussianBlur(3)).resize(size, Image.BICUBIC)
        out = out.point(lambda value: round(value * 0.7))
        inside = ImageOps.contain(image, size, Image.LANCZOS)
        out.paste(inside, ((size[0] - inside.width) // 2, (size[1] - inside.height) // 2))
    out.info.clear()
    data = io.BytesIO()
    out.save(data, "JPEG", quality=QUALITY, subsampling=0)
    return data.getvalue()
