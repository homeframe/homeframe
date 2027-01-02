"""Small ESP32 touchscreens as room screens (#58; homeframe/esp).

The admin (Screens → Add a screen → Small touchscreen):

  GET    /api/esp/screens                    every screen, and the boards with a config
  POST   /api/esp/screens                    add one: its keys (once) and its ESPHome config
  PATCH  /api/esp/screens/{id}               name, room, board, language, how it is mounted
  DELETE /api/esp/screens/{id}
  POST   /api/esp/screens/{id}/key?server=   a new key, shown once
  GET    /api/esp/screens/{id}/config.yaml?server=   its config again (keys as !secret)

The screen itself, once a minute, with its key in `X-Homeframe-Key`:

  GET    /api/esp/device/{id}/state          the date, the weather line, the alert, night;
                                             and what goes on the page, when that changed
  POST   /api/esp/device/{id}/press          a button: checked against the room's controls

The config is pasted into ESPHome once. A screen that runs one (#398) says so in
`X-Homeframe-Config`, and in `X-Homeframe-Slots` which document it shows: its
state then brings the room's controls, names, language, colors, brightness and
rest time as data (esp/slots.py) whenever they differ. A screen with an older
config sends neither and is answered as it always was.
"""

from __future__ import annotations

import asyncio
import base64
import re
import secrets
from dataclasses import replace
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from homeframe import __version__
from homeframe.air.service import air_of
from homeframe.air.words import glyphs as air_glyphs
from homeframe.auth.deps import get_context, require_admin
from homeframe.auth.users import User
from homeframe.core.context import AppContext
from homeframe.core.locale import hour12 as clock_hour12
from homeframe.core.logging import get_logger
from homeframe.core.ratelimit import RateLimiter
from homeframe.core.timezone import house_zone_name
from homeframe.deliveries.service import deliveries_of
from homeframe.deliveries.words import glyphs as packages_glyphs
from homeframe.eink.data import board_for, room_name, window_config
from homeframe.eink.sports import has_sports_tile
from homeframe.esp import config as esp_config
from homeframe.esp import slots
from homeframe.esp.boards import BOARDS, ESPHOME_VERSION
from homeframe.esp.controls import controls_for
from homeframe.esp.models import ID_PATTERN, EspScreen
from homeframe.esp.spec import Controls, Palette, Spec, tiles_of
from homeframe.esp.state import (
    read_state,
    screen_locale,
    screen_words,
    shown_locale,
    words_missing,
)
from homeframe.esp.store import EspStore
from homeframe.esp.text import cjk_missing
from homeframe.ha.service import ServiceCallError
from homeframe.themes import color as theme_color

log = get_logger(__name__)

router = APIRouter(tags=["esp-screens"])

ROOM = Field(default=None, max_length=64, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
HA_TIMEOUT = 8.0
# Wrong keys per client address.
_failures = RateLimiter(max_events=20, window_seconds=60.0)


def store_of(ctx: AppContext) -> EspStore:
    return EspStore(ctx.store)


def with_home_assistant(ctx: AppContext) -> bool:
    """Whether a screen here gets controls: only Home Assistant can be called
    from an ESPHome device."""
    return bool(ctx.ha_config.is_configured)


def _screen(ctx: AppContext, screen_id: str) -> EspScreen:
    screen = store_of(ctx).get(screen_id)
    if screen is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such screen")
    return screen


def _check_room_board(ctx: AppContext, room_id: str | None, board_id: str | None) -> None:
    if room_id and ctx.panels.get_room(room_id) is None and ctx.registry.get_area(room_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown room")
    if board_id and ctx.dashboards.get_published(board_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That board is not published")


def _server(url: str) -> str:
    try:
        return esp_config.valid_server(url)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


# --- the theme, as six colors --------------------------------------------------------


def _hex(value: Any, fallback: int) -> int:
    """A theme's color (`oklch(...)`, as themes say them, or `#rrggbb`) as 0xRRGGBB."""
    text = str(value or "").strip()
    if not text:
        return fallback
    try:
        if not text.startswith("#"):
            text = theme_color.hex_of(text)
        m = re.fullmatch(r"#([0-9a-fA-F]{6})(?:[0-9a-fA-F]{2})?", text)
    except Exception:  # noqa: BLE001 - a color nobody can read keeps the house's
        return fallback
    return int(m.group(1), 16) if m else fallback


def palette_of(theme: dict | None) -> Palette:
    """A compiled theme (themes/derive.py) as the screen wears it: its day
    stage's paper, card, ink and accent, and its corner. Anything the theme
    does not say as a plain color keeps the house's."""
    house = Palette()
    if not isinstance(theme, dict):
        return house
    day = (theme.get("stages") or {}).get("day") or {}
    radius = re.search(r"(\d+(?:\.\d+)?)px", str((theme.get("base") or {}).get("--hd-radius")))
    return Palette(
        bg=_hex(day.get("--hd-bg"), house.bg),
        surface=_hex(day.get("--hd-surface"), house.surface),
        text=_hex(day.get("--hd-text"), house.text),
        dim=_hex(day.get("--hd-text-dim"), house.dim),
        accent=_hex(day.get("--hd-accent"), house.accent),
        accent_ink=_hex(day.get("--hd-accent-ink"), house.accent_ink),
        alert=_hex(day.get("--hd-alert"), house.alert),
        alert_ink=_hex(day.get("--hd-alert-ink"), house.alert_ink),
        warn=house.warn,
        radius=min(24, round(float(radius.group(1)))) if radius else house.radius,
    )


def palette_for(ctx: AppContext, screen: EspScreen) -> Palette:
    themes = getattr(ctx, "themes", None)
    if themes is None:
        return Palette()
    try:
        return palette_of(themes.for_panel(panel_id=screen.id, room_id=screen.room_id))
    except Exception:  # noqa: BLE001 - a theme problem must never cost a config
        log.exception("esp: theme for %s could not be resolved", screen.id)
        return Palette()


# --- the config ----------------------------------------------------------------------


async def _states(ctx: AppContext) -> dict[str, Any]:
    raw = await asyncio.wait_for(ctx.ha.send_command("get_states"), HA_TIMEOUT)
    return {s["entity_id"]: s for s in raw or [] if isinstance(s, dict) and "entity_id" in s}


async def spec_for(ctx: AppContext, screen: EspScreen, server: str) -> Spec:
    """The screen's config, from the house as it is now."""
    states: dict[str, Any] = {}
    if with_home_assistant(ctx) and screen.room_id:
        try:
            states = await _states(ctx)
        except Exception as exc:  # noqa: BLE001 - the room's controls need Home Assistant
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "Home Assistant is not reachable, and the config is written from the room's "
                "lights and scenes there. Try again when it is back.",
            ) from exc
    return _spec(ctx, screen, server, states, screen_locale(ctx, screen))


def _spec(ctx: AppContext, screen: EspScreen, server: str, states: dict[str, Any],
          locale: str) -> Spec:
    with_ha = with_home_assistant(ctx)
    words = screen_words(locale)
    # The air's line (#371) with the feature on; in a Chinese or Japanese house
    # its words' characters go in the font as well.
    air = air_of(ctx).on()
    # Packages (#372) say their line on the same one.
    packages = deliveries_of(ctx).on()
    if (air or packages) and words.glyphs:
        more = set(words.glyphs)
        if air:
            more |= set(air_glyphs(locale))
        if packages:
            more |= set(packages_glyphs(locale))
        words = replace(words, glyphs="".join(sorted(more)))
    controls = Controls()
    if with_ha and screen.room_id:
        controls = controls_for(ctx, screen.room_id, screen.board_id, states, words)
    return Spec(
        id=screen.id, name=screen.name, model=screen.model, server=server,
        room=room_name(ctx, screen.room_id), hour12=clock_hour12(ctx.appearance.get(), locale),
        home_assistant=with_ha, controls=controls, palette=palette_for(ctx, screen),
        version=__version__, timezone=house_zone_name(), words=words, rotation=screen.rotation,
        sports=has_sports_tile(window_config(ctx, board_for(ctx, screen))),
        air=air, packages=packages,
        brightness=(screen.light_day, screen.light_idle, screen.light_night),
        idle_seconds=screen.idle_seconds,
    )


# --- what a running screen is told (#398) --------------------------------------------


def _public(ctx: AppContext, screen: EspScreen) -> dict[str, Any]:
    """The screen as the admin sees it, with what its installed config takes:
    `config` is none (it has never checked in), older (from before #398: every
    change needs an install) or current; `needs_install` says why installing
    again would bring something, a word for each reason (esp/slots.py `reasons`)."""
    out = screen.public()
    if not screen.last_seen:
        return {**out, "config": "none", "needs_install": []}
    now = Spec(id=screen.id, name=screen.name, model=screen.model, server="",
               home_assistant=with_home_assistant(ctx), timezone=house_zone_name(),
               rotation=screen.rotation)
    return {**out, "config": "current" if screen.live else "older",
            "needs_install": slots.reasons(now, screen.installed, screen.needs_letters)}


def _slots(ctx: AppContext, screen: EspScreen,
           states: dict[str, Any] | None) -> tuple[dict[str, Any] | None, bool]:
    """The document for a running screen, and whether the house asks for
    characters its firmware lacks. None while Home Assistant does not answer:
    the screen keeps the one it has."""
    if states is None:
        if with_home_assistant(ctx) and screen.room_id:
            return None, screen.needs_letters
        states = {}
    spec = slots.drawn(_spec(ctx, screen, "", states, shown_locale(ctx, screen)))
    letters = words_missing(screen, screen_locale(ctx, screen)) or cjk_missing(
        slots.cjk_of(spec), screen.held)
    document = slots.document(slots.as_it_can_draw(spec, screen.held))
    if slots.size_of(document) > slots.MAX_BYTES:
        log.warning("esp_slots_too_long", screen_id=screen.id, size=slots.size_of(document))
        return None, letters
    return document, letters


def summary(ctx: AppContext, screen: EspScreen, spec: Spec) -> dict[str, Any]:
    """What the config puts on the screen, for the admin to say in words."""
    controls = spec.controls if spec.home_assistant else Controls()
    lights, scenes, media = tiles_of(controls)
    return {
        "home_assistant": spec.home_assistant,
        "lights": len(controls.lights),
        "light_tiles": [x.label for x in lights],
        "scenes": [x.label for x in scenes],
        "climate": controls.climate.label if controls.climate else None,
        "media": media.label if media else None,
        "controls": bool(controls),
    }


async def _config(ctx: AppContext, screen: EspScreen, server: str) -> tuple[str, dict[str, Any]]:
    spec = await spec_for(ctx, screen, server)
    # Which characters its fonts bring, so the running screen can say which it has.
    store = store_of(ctx)
    built = (store.get(screen.id) or screen).with_build(slots.cjk_of(slots.drawn(spec)))
    if built.builds != screen.builds:
        store.save(built)
    return esp_config.config_yaml(spec), summary(ctx, screen, spec)


def _listing(ctx: AppContext) -> dict[str, Any]:
    return {
        "screens": [_public(ctx, s) for s in store_of(ctx).list()],
        "boards": [
            {"id": b.id, "name": b.name, "width": b.width, "height": b.height, "note": b.note,
             "rotations": list(b.rotations),
             "sources": [{"title": s.title, "url": s.url} for s in b.sources]}
            for b in BOARDS.values()
        ],
        "home_assistant": with_home_assistant(ctx),
        "esphome_version": ESPHOME_VERSION,
    }


@router.get("/api/esp/screens")
def list_screens(
    ctx: AppContext = Depends(get_context), _admin: User = Depends(require_admin)
) -> dict:
    return _listing(ctx)


class Placement(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    room_id: str | None = ROOM
    board_id: str | None = Field(default=None, max_length=64, pattern=ID_PATTERN)
    locale: str | None = Field(default=None, max_length=35)
    rotation: int | None = None
    light_day: int | None = Field(default=None, ge=5, le=100)
    light_idle: int | None = Field(default=None, ge=0, le=100)
    light_night: int | None = Field(default=None, ge=1, le=100)
    idle_seconds: int | None = Field(default=None, ge=10, le=3600)


class AddScreen(Placement):
    name: str = Field(min_length=1, max_length=128)
    model: str = Field(max_length=64)
    server: str = Field(min_length=8, max_length=200)


@router.post("/api/esp/screens", status_code=status.HTTP_201_CREATED)
async def add_screen(
    body: AddScreen,
    request: Request,
    ctx: AppContext = Depends(get_context),
    admin: User = Depends(require_admin),
) -> dict:
    if body.model not in BOARDS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown board")
    _check_room_board(ctx, body.room_id, body.board_id)
    server = _server(body.server)
    try:
        draft = EspScreen(id="draft", **body.model_dump(exclude={"server"}, exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    # The config first: a house whose Home Assistant is down adds nothing.
    await spec_for(ctx, draft, server)
    screen, key = store_of(ctx).create(
        **body.model_dump(exclude={"server"}, exclude_none=True),
    )
    text, said = await _config(ctx, screen, server)
    ctx.audit.record(actor=admin.id, action="esp.add", target=screen.id, request=request,
                     detail={"model": body.model})
    # ESPHome's API key (32 random bytes): made here, shown once, never kept.
    api_key = base64.b64encode(secrets.token_bytes(32)).decode() if said["home_assistant"] else None
    return {
        "screen": _public(ctx, screen),
        "key": key,
        "secrets": esp_config.secrets_lines(screen.id, key, api_key),
        "yaml": text,
        "summary": said,
    }


class ScreenPatch(Placement):
    clear_room: bool = False
    clear_board: bool = False


@router.patch("/api/esp/screens/{screen_id}")
def patch_screen(
    screen_id: str,
    body: ScreenPatch,
    ctx: AppContext = Depends(get_context),
    _admin: User = Depends(require_admin),
) -> dict:
    screen = _screen(ctx, screen_id)
    _check_room_board(ctx, body.room_id, body.board_id)
    update = body.model_dump(exclude={"clear_room", "clear_board"}, exclude_none=True)
    if body.clear_room:
        update["room_id"] = None
    if body.clear_board:
        update["board_id"] = None
    try:
        changed = EspScreen.model_validate({**screen.to_record(), **update})
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    # Said at once; the rest of what needs letters is known when it next checks in.
    changed.needs_letters = words_missing(changed, screen_locale(ctx, changed)) or (
        changed.needs_letters and changed.locale == screen.locale)
    store_of(ctx).save(changed)
    return {"screen": _public(ctx, changed)}


@router.delete("/api/esp/screens/{screen_id}")
def delete_screen(
    screen_id: str,
    request: Request,
    ctx: AppContext = Depends(get_context),
    admin: User = Depends(require_admin),
) -> dict:
    _screen(ctx, screen_id)
    store_of(ctx).delete(screen_id)
    ctx.audit.record(actor=admin.id, action="esp.remove", target=screen_id, request=request)
    return {"deleted": screen_id}


@router.post("/api/esp/screens/{screen_id}/key")
async def new_key(
    screen_id: str,
    request: Request,
    server: str = Query(..., min_length=8, max_length=200),
    ctx: AppContext = Depends(get_context),
    admin: User = Depends(require_admin),
) -> dict:
    screen = _screen(ctx, screen_id)
    server = _server(server)
    text, said = await _config(ctx, screen, server)
    screen, key = store_of(ctx).rotate_key(_screen(ctx, screen_id))
    ctx.audit.record(actor=admin.id, action="esp.key", target=screen.id, request=request)
    return {
        "screen": _public(ctx, screen),
        "key": key,
        # Its Home Assistant API key is ESPHome's and stays as it is.
        "secrets": esp_config.secrets_lines(screen.id, key, None),
        "yaml": text,
        "summary": said,
    }


@router.get("/api/esp/screens/{screen_id}/config.yaml")
async def config_yaml(
    screen_id: str,
    server: str = Query(..., min_length=8, max_length=200),
    ctx: AppContext = Depends(get_context),
    _admin: User = Depends(require_admin),
) -> Response:
    screen = _screen(ctx, screen_id)
    text, _said = await _config(ctx, screen, _server(server))
    return Response(text, media_type="text/yaml; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{esp_config.device_name(screen.id)}.yaml"',
        "Cache-Control": "no-store",
    })


# --- the screen's own endpoint -------------------------------------------------------


def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _rssi(value: str | None) -> int | None:
    try:
        number = int(float(value)) if value else None
    except ValueError:
        return None
    return number if number is not None and -127 <= number <= 0 else None


def _checked(ctx: AppContext, screen_id: str, request: Request) -> EspScreen | JSONResponse:
    """The screen whose key this request has, or the refusal."""
    store = store_of(ctx)
    screen = store.get(screen_id) if re.fullmatch(ID_PATTERN, screen_id) else None
    if screen is not None and store.check_key(screen, request.headers.get(esp_config.KEY_HEADER)):
        return screen
    if not _failures.check(_client(request)):
        return JSONResponse({"detail": "Too many attempts"}, status_code=429)
    log.warning("esp_screen_refused", screen_id=screen_id[:64], client=_client(request))
    return JSONResponse({"detail": "Unknown screen or wrong key"}, status_code=401)


def _installed(request: Request) -> str | None:
    """What the firmware says it was built with, when it says something we read."""
    tag = (request.headers.get(esp_config.CONFIG_HEADER) or "").strip()[:160]
    return tag if slots.read_tag(tag) else None


@router.get("/api/esp/device/{screen_id}/state")
async def device_state(screen_id: str, request: Request,
                       ctx: AppContext = Depends(get_context)) -> Response:
    screen = _checked(ctx, screen_id, request)
    if isinstance(screen, JSONResponse):
        return screen
    store = store_of(ctx)
    firmware = (request.headers.get("x-firmware") or "").strip()[:64] or None
    screen = store.touch(screen, rssi=_rssi(request.headers.get("x-rssi")), firmware=firmware,
                         installed=_installed(request))
    body, states = await read_state(ctx, screen)
    if screen.live:
        try:
            document, letters = _slots(ctx, screen, states)
        except Exception:  # noqa: BLE001 - the page it has is better than no weather
            log.exception("esp_slots_failed", screen_id=screen.id)
            document, letters = None, screen.needs_letters
        latest = store.get(screen.id)
        if latest is not None and letters != latest.needs_letters:
            store.save(latest.model_copy(update={"needs_letters": letters}))
        if document is not None:
            if document["rev"] != request.headers.get(esp_config.SLOTS_HEADER):
                body["slots"] = document
            # For a thermostat the screen does not follow yet (it restarts for that).
            if heat := document.get("climate"):
                body["target"] = _target(states or {}, heat["id"])
    return JSONResponse(body, headers={"Cache-Control": "no-store"})


def _target(states: dict[str, Any], entity_id: str) -> float | None:
    value = ((states.get(entity_id) or {}).get("attributes") or {}).get("temperature")
    return float(value) if isinstance(value, int | float) else None


# --- a press -------------------------------------------------------------------------

#: What a screen can ask for, the kind of thing each is for, and the action it is.
#: Lights, scenes, speakers and thermostats only: never a lock, a door or an alarm.
ACTS: dict[str, tuple[str, str]] = {
    "on": ("light", "turn_on"), "off": ("light", "turn_off"), "toggle": ("light", "toggle"),
    "dim": ("light", "turn_on"), "run": ("scene", "turn_on"),
    "play": ("media_player", "media_play"), "pause": ("media_player", "media_pause"),
    "playpause": ("media_player", "media_play_pause"), "set": ("climate", "set_temperature"),
}
#: The whole room's lights, as the Lights button and the slider name them.
ALL_LIGHTS = "lights"


class Press(BaseModel):
    what: str = Field(min_length=1, max_length=255)
    act: str = Field(max_length=16)
    value: float = Field(default=0, allow_inf_nan=False)


def _refused(code: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=code)


@router.post("/api/esp/device/{screen_id}/press")
async def device_press(screen_id: str, body: Press, request: Request,
                       ctx: AppContext = Depends(get_context)) -> Response:
    """A button on a room screen. What the screen says is only which of its
    controls was pressed: the room's controls are read again here, and anything
    that is not one of them, or an action that is not for its kind, is refused.

    The screen takes a 5xx as "Homeframe or its Home Assistant link is away" and
    asks Home Assistant itself; every other refusal is final."""
    screen = _checked(ctx, screen_id, request)
    if isinstance(screen, JSONResponse):
        return screen
    if body.act not in ACTS:
        return _refused(422, "Unknown action")
    if not with_home_assistant(ctx):
        return _refused(403, "Not one of this screen's controls")
    domain, service = ACTS[body.act]
    room_board = board_for(ctx, screen)
    states: dict[str, Any] = {}
    # A room with no board gets what Home Assistant shows now; a thermostat's
    # range is its own. Everything else is known without asking.
    if domain == "climate" or window_config(ctx, room_board) is None:
        try:
            states = await _states(ctx)
        except Exception:  # noqa: BLE001
            return _refused(503, "Home Assistant is not reachable")
    controls = controls_for(ctx, screen.room_id, screen.board_id, states)
    _lights, scenes, media = tiles_of(controls)
    allowed = {
        "light": [x.entity for x in controls.lights], "scene": [x.entity for x in scenes],
        "media_player": [media.entity] if media else [],
        "climate": [controls.climate.entity] if controls.climate else [],
    }[domain]
    chosen = allowed if (domain, body.what) == ("light", ALL_LIGHTS) else [
        x for x in allowed if x == body.what]
    if not chosen:
        log.warning("esp_press_refused", screen_id=screen.id, what=body.what[:64], act=body.act)
        return _refused(403, "Not one of this screen's controls")
    data: dict[str, Any] = {}
    if body.act == "dim":
        data["brightness_pct"] = max(1, min(100, round(body.value)))
    elif body.act == "set":
        assert controls.climate is not None
        data["temperature"] = round(
            max(controls.climate.low, min(controls.climate.high, body.value)), 2)
    try:
        result = await ctx.services.call(domain, service, service_data=data,
                                         target={"entity_id": chosen}, caller=f"esp:{screen.id}")
    except ServiceCallError as exc:
        return _refused(429 if exc.code == "rate_limited" else 403, exc.message)
    if result.ok:
        return JSONResponse({"ok": True})
    away = {"not_connected": 503, "ha_error": 504}
    return _refused(away.get(result.code or "", 409), result.error or "Refused")
