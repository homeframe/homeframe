"""A room's window board, worked out from Home Assistant and published from the admin.

  GET /api/window/templates         the board templates (core/board_templates.py)
  GET /api/window/rooms/{room_id}   the candidates (core/window_plan.py), the current
                                    pick (from the room's window board, if any; with
                                    `?template=` the template's pick instead), the
                                    room's panels and the template its name suggests
  PUT /api/window/rooms/{room_id}   build the board from a pick, publish it through the
                                    same validation and reload path as any board, and
                                    optionally put the room's wall panels on it

Rooms are HA areas (core/rooms.py), so a new area in Home Assistant is a new
room here, and its window is a few taps in the admin rather than a script.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from homeframe.api.dashboards import _live_entity_ids, _validate, publish_dashboard, refuse_grid
from homeframe.auth.deps import get_context, require_admin
from homeframe.auth.users import User
from homeframe.core import board_templates
from homeframe.core.context import AppContext
from homeframe.core.device_tiles import (
    DEVICE_KINDS,
    ENERGY_KIND,
    LIVE_TV_KIND,
    appliance_ends,
    kinds_of,
)
from homeframe.core.logging import get_logger
from homeframe.core.window_plan import (
    Candidate,
    build_config,
    house_context,
    list_candidates,
    plan_room,
)
from homeframe.ha import vehicles
from homeframe.ha.cameras import frigate_twin, house_cameras
from homeframe.hdhomerun.service import hdhomerun_of
from homeframe.models.dashboard import (
    ENTITY_ID_RE,
    LINK_URL_MAX,
    MAX_BOARD_TILES,
    MAX_TILES,
    Background,
    Dashboard,
    Page,
    WidgetInstance,
    canonical_link_url,
    collect_entity_ids,
)
from homeframe.models.panel import Room
from homeframe.tunarr.service import tunarr_of
from homeframe.tv import store as tv_db

log = get_logger(__name__)

router = APIRouter(prefix="/api/window", tags=["window"])


def _has_pets(ctx: AppContext) -> bool:
    """Whether the house has a pet (a People record; chores/service.py moves
    one written into the chores setup before that)."""
    from homeframe.chores.service import chores_of

    try:
        return bool(chores_of(ctx).pets())
    except Exception:  # noqa: BLE001 - the room's tiles do not wait on the chores
        return False


def _has_teams(ctx: AppContext) -> bool:
    """Whether the household follows a team (sports/service.py)."""
    from homeframe.sports.service import sports_of

    try:
        return bool(sports_of(ctx).teams())
    except Exception:  # noqa: BLE001 - the room's tiles do not wait on the teams
        return False


def _has_guest_wifi(ctx: AppContext) -> bool:
    """Whether the guests' Wi-Fi is set and switched on (moments/wifi.py)."""
    from homeframe.moments import wifi

    try:
        return wifi.feature_on(ctx) and wifi.configured(ctx)
    except Exception:  # noqa: BLE001 - the room's tiles do not wait on the Wi-Fi
        return False


def _packages_on(ctx: AppContext) -> bool:
    """Whether Packages is on (deliveries/service.py)."""
    from homeframe.features.gates import feature_on

    try:
        return feature_on(ctx, "packages")
    except Exception:  # noqa: BLE001 - the room's tiles do not wait on the switches
        return False


async def _inputs(ctx: AppContext, room_id: str) -> dict[str, Any]:
    room = ctx.panels.get_room(room_id)
    area = ctx.registry.get_area(room_id)
    if room is None and area is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown room")
    name = (area.name if area else None) or room.name
    try:
        raw = await ctx.ha.send_command("get_states")
    except Exception as exc:  # noqa: BLE001 - the plan needs HA; say so
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Home Assistant is not reachable"
        ) from exc
    states = {s["entity_id"]: s for s in raw if isinstance(s, dict) and "entity_id" in s}
    # Frigate's cameras; without Frigate, Home Assistant's (ha/cameras.py).
    cameras, names = await house_cameras(ctx, raw)
    try:
        tv_rooms = {row["room"] for row in tv_db.q("select room from tvs")}
    except Exception:  # noqa: BLE001
        tv_rooms = set()
    registry = dict(ctx.registry.snapshot.entities)
    panel_rooms = {p.room_id for p in ctx.panels.list() if p.room_id}
    plan = plan_room(
        area_id=room_id,
        area_name=name,
        area_entities=ctx.registry.entities_in_area(room_id) if area else [],
        states=states,
        frigate_cameras=cameras,
        tv_rooms=tv_rooms,
        registry=registry,
        panel_rooms=panel_rooms,
        camera_names=names,
        # The room's screens' own relays and readings (#148).
        own_entities=[
            entity
            for panel in ctx.panels.list()
            if (panel.room_id or "") == room_id
            for entity in panel.own_entities
        ],
    )
    if await _has_energy(ctx):
        # Today's energy (HA's energy dashboard): one house-wide tile, offered
        # once Home Assistant has a grid source, and never picked for anybody.
        energy = Candidate("energy", ENERGY_KIND, "Energy", default=False)
        plan["_objects"].append(energy)
        plan["candidates"].append(energy.to_dict())
    if tunarr_of(ctx).config.is_configured or hdhomerun_of(ctx).config.is_configured:
        # Live channels, Tunarr's (#310) and the antenna's (#314): one "On TV now"
        # tile, offered once either is connected, and never picked for anybody.
        live = Candidate("live_tv", LIVE_TV_KIND, "On TV now", default=False)
        plan["_objects"].append(live)
        plan["candidates"].append(live.to_dict())
    if _has_pets(ctx):
        # The house's pets (#157): one "Pets fed" tile, offered once there is
        # a pet, and never picked for anybody.
        pets = Candidate("pets", "pets", "Pets fed", default=False)
        plan["_objects"].append(pets)
        plan["candidates"].append(pets.to_dict())
    if _has_teams(ctx):
        # The household's teams (#306): one Sports tile, offered once a team
        # is followed, and never picked for anybody.
        sports = Candidate("sports", "sports", "Sports", default=False)
        plan["_objects"].append(sports)
        plan["candidates"].append(sports.to_dict())
    if _has_guest_wifi(ctx):
        # The guests' Wi-Fi (#351): one Guest Wi-Fi tile, offered once it is
        # set, and never picked for anybody. It is drawn only on the screens
        # that show the card (moments/wifi.py), whatever board it is on.
        wifi = Candidate("wifi", "wifi", "Guest Wi-Fi", default=False)
        plan["_objects"].append(wifi)
        plan["candidates"].append(wifi.to_dict())
    if _packages_on(ctx):
        # Packages (#348): one tile, offered once the feature is on, and never
        # picked for anybody.
        packages = Candidate("packages", "packages", "Packages", default=False)
        plan["_objects"].append(packages)
        plan["candidates"].append(packages.to_dict())
    # The house's shopping and to-do lists (#398): a tile any board may have,
    # with or without Home Assistant, never picked for anybody.
    for listed in list_candidates(states):
        plan["_objects"].append(listed)
        plan["candidates"].append(listed.to_dict())
    return {
        "name": name,
        "plan": plan,
        # For a device picked from the list (`device:<entity>`, device_candidate).
        "states": states,
        # The cameras the boards offer: Frigate's names with Frigate in use (a
        # picked Home Assistant camera becomes its Frigate twin), else Home
        # Assistant's entity ids.
        "cameras": cameras,
        "registry": registry,
        "context": house_context(
            states,
            cameras,
            registry,
            {a.area_id: a.name for a in ctx.registry.list_areas()},
            camera_names=names,
            sleep_entity=ctx.appearance.get().sleep_entity,
            asleep_states=ctx.appearance.get().asleep_states,
            drowsy_states=ctx.appearance.get().drowsy_states,
            car=vehicles.house_car(ctx.registry),
        ),
    }


async def _has_energy(ctx: AppContext) -> bool:
    """Whether Home Assistant's energy dashboard has a grid source (api/ha.py
    `energy_summary` reads the same)."""
    try:
        prefs = await ctx.ha.send_command("energy/get_prefs")
    except Exception:  # noqa: BLE001 - no energy dashboard is no energy tile
        return False
    from homeframe.api.ha import _grid_flows

    return isinstance(prefs, dict) and bool(_grid_flows(prefs))


#: A device picked from the list, not one of the room's own candidates.
DEVICE_PREFIX = "device:"
#: A new open tile from the tile editor, before the board has one.
OPEN_PREFIX = "open:"


def device_candidate(
    inputs: dict[str, Any], entity_id: str, kind: str | None, label: str | None = None
) -> Candidate:
    """A tile for any device (`device:<entity>`): the kind asked for when the
    entity can be one (core/device_tiles.py), else the one it suits best. An
    entity Home Assistant does not have, or one that makes no tile, is refused."""
    states = inputs.get("states") or {}
    if not ENTITY_ID_RE.match(entity_id) or entity_id not in states:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "That device is not in Home Assistant any more. Pick it again from the list.",
        )
    kinds = kinds_of(entity_id, (inputs.get("registry") or {}).get(entity_id), states[entity_id])
    if not kinds:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "That device cannot be a tile."
        )
    if kind is not None and kind not in kinds:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "That kind of tile does not suit that device."
        )
    chosen = kind or kinds[0]
    attrs = states[entity_id].get("attributes") or {}
    name = str(attrs.get("friendly_name") or "") or entity_id.split(".", 1)[1].replace(
        "_", " "
    ).capitalize()
    camera = chosen == "camera"
    # A camera tile names its camera, a Home Assistant one by its entity id
    # (ha/cameras.py); every other tile its entity. With Frigate in use, Home
    # Assistant's camera that is one of Frigate's is Frigate's (#366): its
    # picture and video, as the room's own cameras are.
    shown = (frigate_twin(entity_id, inputs.get("cameras") or []) or entity_id) if camera else None
    return Candidate(
        f"{DEVICE_PREFIX}{entity_id}",
        chosen,
        label or name,
        entity=None if camera else entity_id,
        camera=shown,
        entities=[entity_id] if chosen in ("light", "cover") else [],
        default=False,
        kinds=kinds,
        # A light of its own, whichever room's lights also hold it (#366).
        picked=chosen == "light",
        ends_entity=(
            appliance_ends(entity_id, inputs.get("registry") or {})
            if chosen == "appliance"
            else None
        ),
    )


def _window_of(dashboard: Dashboard | None) -> dict[str, Any] | None:
    if dashboard is None:
        return None
    for page in dashboard.pages:
        for widget in page.widgets:
            if widget.type == "window":
                return widget.config or {}
    return None


def _room_panels(ctx: AppContext, room_id: str) -> list:
    # Walls and the tablet; a phone is a user, not a panel of a room.
    return [p for p in ctx.panels.list() if (p.room_id or "") == room_id]


def _board_for(ctx: AppContext, room_id: str) -> str:
    """The room's board; before it had one, the window board its panels use;
    else `<room>-window`."""
    room = ctx.panels.get_room(room_id)
    if room is not None and room.board_id:
        return room.board_id
    for panel in _room_panels(ctx, room_id):
        if (
            panel.dashboard_id
            and _window_of(ctx.dashboards.get_published(panel.dashboard_id)) is not None
        ):
            return panel.dashboard_id
    return f"{room_id.replace('_', '')}-window"


def _room_board(ctx: AppContext, room_id: str) -> Dashboard | None:
    """The published board a panel of this room shows now, the settings a new window starts from."""
    for panel in _room_panels(ctx, room_id):
        entry = ctx.presence.choose_for_panel(panel).entry_id
        board = ctx.dashboards.get_published(entry) if entry else None
        if board is not None:
            return board
    return None


def _keep_unmatched(
    plan: dict[str, Any], current: dict[str, Any] | None, inputs: dict[str, Any] | None = None
) -> None:
    """A tile the current board has and HA's area does not explain (the kitchen's
    blinds are the living room's in HA) stays offered as it is: hand-tuned
    choices are never dropped silently. Keys are the tile's place on the board."""
    if not current:
        return
    for index, tile in enumerate(current.get("tiles") or []):
        if any(_matches(c, tile) for c in plan["candidates"]):
            continue
        entity = tile.get("entity")
        key = f"{DEVICE_PREFIX}{entity}"
        if (
            (tile.get("kind") in DEVICE_KINDS or tile.get("picked"))
            and isinstance(entity, str)
            and not any(c["key"] == key for c in plan["candidates"])
        ):
            # A device picked from the list: offered again under its own key.
            states = (inputs or {}).get("states") or {}
            kinds = (
                kinds_of(entity, (inputs or {}).get("registry", {}).get(entity), states[entity])
                if entity in states
                else []
            )
            device = Candidate(
                key, str(tile["kind"]), str(tile.get("label") or entity), entity=entity,
                entities=list(tile.get("entities") or []),
                default=False, kinds=kinds or [str(tile["kind"])],
                picked=bool(tile.get("picked")),
                ends_entity=(
                    appliance_ends(entity, (inputs or {}).get("registry") or {})
                    if tile.get("kind") == "appliance" else None
                ),
            )
            plan["_objects"].append(device)
            plan["candidates"].append(device.to_dict())
            continue
        kept = Candidate(
            key=f"kept:{index}",
            kind=str(tile.get("kind") or "entity"),
            label=str(tile.get("label") or tile.get("entity") or "Tile"),
            entity=tile.get("entity"),
            entities=list(tile.get("entities") or []),
            camera=tile.get("camera"),
            tv_room=tile.get("tv_room"),
            picked=bool(tile.get("picked")),
            # An `open` tile's part of the wall (a first board's shopping list):
            # without it, a republish kept a tile that opened nothing.
            path=tile.get("path") if isinstance(tile.get("path"), str) else None,
            # An `open` tile's outside page, kept when the room's tiles are made again.
            url=tile.get("url") if isinstance(tile.get("url"), str) else None,
            status_entity=(
                tile.get("status_entity")
                if isinstance(tile.get("status_entity"), str)
                else None
            ),
            icon=tile.get("icon") if isinstance(tile.get("icon"), str) else None,
        )
        plan["_objects"].append(kept)
        plan["candidates"].append(kept.to_dict())


def _matches(candidate: dict[str, Any], tile: dict[str, Any]) -> bool:
    """Is this board tile that candidate? Lights by kind (a room has one lights
    tile, whichever light leads it); blinds by their members; cameras by
    camera; everything else by entity."""
    kind = tile.get("kind")
    if candidate["kind"] != kind:
        return False
    if kind == "camera":
        return candidate.get("camera") == tile.get("camera")
    if candidate["key"] == "lights":
        # A light picked from the list is its own tile, even one the room's
        # lights hold too (#366: marked `picked`). One the room's lights do not
        # hold is one too (another room's lamp, #357, or a board from before
        # the mark).
        if tile.get("picked"):
            return False
        members = tile.get("entities") or [tile.get("entity")]
        return not (
            len(members) == 1
            and members[0] not in {candidate.get("entity"), *candidate.get("entities", [])}
        )
    if kind == "light" and bool(candidate.get("picked")) != bool(tile.get("picked")):
        # A picked light is its own tile, never the room's Lights led by the same light.
        return False
    if candidate["key"] == "blinds":
        return bool(
            set(candidate.get("entities", [])) & set(tile.get("entities") or [tile.get("entity")])
        )
    if kind == "open":
        # Two open tiles on one board (two board links, two outside pages) are
        # two tiles: they are told apart by what they open and their label, not
        # by an entity neither of them has.
        label = str(tile.get("label") or tile.get("entity") or "Tile")
        return (
            candidate.get("path") == tile.get("path")
            and candidate.get("url") == tile.get("url")
            and candidate.get("label") == label
        )
    return candidate.get("entity") == tile.get("entity")


def _pick_from(
    config: dict[str, Any] | None, candidates: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[str]]:
    """The current board's tiles as candidate keys, in its order (and the labels of
    any it has that no candidate matches); else the defaults."""
    if config and config.get("tiles"):
        picks, unmatched = [], []
        for tile in config["tiles"]:
            match = next(
                (
                    c
                    for c in candidates
                    if _matches(c, tile) and not any(p["key"] == c["key"] for p in picks)
                ),
                None,
            )
            if match:
                picked = {"key": match["key"], "label": tile.get("label")}
                if match.get("kind") == "open":
                    # The tile's own state travels with the pick: the editor
                    # shows it, and a save keeps it even when the board no
                    # longer holds the tile.
                    for name in ("path", "icon", "status_entity", "url"):
                        if isinstance(tile.get(name), str):
                            picked[name] = tile[name]
                picks.append(picked)
            else:
                unmatched.append(tile.get("label") or tile.get("entity") or tile.get("kind"))
        if picks:
            return picks, unmatched
    defaults = [
        {"key": c["key"], "label": c["label"]} for c in candidates if c.get("default", True)
    ]
    # A new board starts with one page; the household adds the rest.
    return defaults[:MAX_TILES], []


@router.get("/templates")
def list_templates(
    ctx: AppContext = Depends(get_context), _admin: User = Depends(require_admin)
) -> dict:
    """The starting points a room's window can be made from: the built-in ones,
    then the ones installed from shared files (packages/store.py)."""
    from homeframe.packages.store import installed_of

    return {
        "templates": [template.public() for template in board_templates.TEMPLATES]
        + [template.public() for template in installed_of(ctx).templates()]
    }


def _template(ctx: AppContext, template_id: str | None) -> board_templates.BoardTemplate | None:
    if not template_id:
        return None
    from homeframe.packages.store import installed_of

    template = board_templates.get(template_id) or installed_of(ctx).template(template_id)
    if template is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"No board template {template_id!r}"
        )
    return template


def _template_pick(template: board_templates.BoardTemplate, plan: dict[str, Any]) -> dict[str, Any]:
    chosen = board_templates.pick(template, plan["candidates"], plan["scenes"])
    # A room with none of the template's scene words keeps the planner's own.
    return {"tiles": chosen["tiles"], "scenes": chosen["scenes"] or plan["default_scenes"]}


@router.get("/rooms/{room_id}")
async def get_room_window(
    room_id: str,
    ctx: AppContext = Depends(get_context),
    _admin: User = Depends(require_admin),
    template: str | None = None,
) -> dict:
    chosen = _template(ctx, template)
    inputs = await _inputs(ctx, room_id)
    plan = inputs["plan"]
    board_id = _board_for(ctx, room_id)
    current = _window_of(ctx.dashboards.get_published(board_id))
    _keep_unmatched(plan, current, inputs)
    picks, unmatched = _pick_from(current, plan["candidates"])
    scenes = (
        [s["entity"] for s in (current or {}).get("scenes", [])]
        if current
        else plan["default_scenes"]
    )
    if chosen is not None:
        from_template = _template_pick(chosen, plan)
        picks, scenes, unmatched = from_template["tiles"], from_template["scenes"], []
    return {
        "room": {"id": room_id, "name": inputs["name"]},
        "board_id": board_id,
        "exists": current is not None,
        "candidates": plan["candidates"],
        "scenes": plan["scenes"],
        "pick": {"tiles": picks, "scenes": scenes},
        "template": chosen.id if chosen else None,
        # The job the board was last given (board_templates.apply_settings), if any.
        "job": (current or {}).get("job"),
        # What the room's name suggests, for the admin to offer first.
        "suggested_template": board_templates.suggest(inputs["name"], room_id),
        # On the board now and matched by nothing HA offers: publishing drops them.
        "unmatched": unmatched,
        "panels": [
            {
                "id": p.id,
                "name": p.name,
                "dashboard_id": p.dashboard_id,
                # What it shows and why, by the one rule (rules/presence.py).
                "board": (choice := ctx.presence.choose_for_panel(p)).entry_id,
                "reason": choice.reason(),
            }
            for p in _room_panels(ctx, room_id)
        ],
    }


class TilePick(BaseModel):
    key: str = Field(max_length=200)
    label: str | None = Field(default=None, max_length=64)
    # A device picked from the list (`key` is `device:<entity>`): which kind of
    # tile it is (core/device_tiles.py); none, the one it suits best.
    kind: str | None = Field(default=None, max_length=16)
    # An `open` tile's own state; absent leaves it as it was, null clears it.
    path: str | None = Field(default=None, max_length=255)
    icon: str | None = Field(default=None, max_length=64)
    status_entity: str | None = Field(default=None, max_length=255)
    # An `open` tile's outside page; null removes it, absent leaves it as it was.
    url: str | None = Field(default=None, max_length=LINK_URL_MAX)


class WindowPick(BaseModel):
    # More than a row (a second page, core/arrange.py `paginate`).
    tiles: list[TilePick] = Field(default_factory=list, max_length=MAX_BOARD_TILES)
    scenes: list[str] = Field(default_factory=list, max_length=12)
    assign: bool = False
    # A board template (core/board_templates.py): its window settings are
    # applied, and with no tiles given its pick is used.
    template: str | None = Field(default=None, max_length=32)


@router.put("/rooms/{room_id}")
async def put_room_window(
    room_id: str,
    body: WindowPick,
    request: Request,
    ctx: AppContext = Depends(get_context),
    admin: User = Depends(require_admin),
) -> dict:
    chosen, inputs, board_id, dashboard, config = await _compose_pick(ctx, room_id, body)
    ctx.dashboards.save_draft(dashboard)
    published = await publish_dashboard(board_id, ctx=ctx, _admin=admin, force=False)
    if any(tile.get("kind") == "pets" for tile in config["tiles"]):
        # Putting the Pets fed tile on a board is turning the feature on (#157):
        # a house whose pets were set up under Chores never added one under People.
        from homeframe.features.gates import switch_on_use

        switch_on_use(ctx, "pets_fed")
    assigned = []
    if body.assign:
        # The board becomes the room's, and the room's screens follow it: a
        # screen's own pick is cleared rather than set, so the next window
        # publish or a new screen in the room needs nothing more.
        room = ctx.panels.get_room(room_id) or Room(id=room_id, name=inputs["name"])
        if room.board_id != board_id:
            ctx.panels.save_room(room.model_copy(update={"board_id": board_id}))
        for panel in _room_panels(ctx, room_id):
            if panel.dashboard_id:
                ctx.panels.update(panel.id, {"dashboard_id": None})
            resolved = ctx.presence.resolve(board_id)
            if ctx.presence.currently_shown().get(panel.id) != resolved:
                ctx.presence.note_shown(panel.id, resolved)
                ctx.directives.reassign(panel.id, resolved)
                assigned.append(panel.id)
    ctx.audit.record(
        actor=admin.id,
        action="window.publish",
        target=board_id,
        detail={
            "room": room_id,
            "tiles": len(config["tiles"]),
            "assigned": assigned,
            "template": chosen.id if chosen else None,
        },
        request=request,
    )
    log.info("window_published", room=room_id, board=board_id, assigned=assigned)
    return {
        "ok": True,
        "board_id": board_id,
        "version": published["version"],
        "panels_reloaded": published.get("panels_reloaded"),
        "assigned": assigned,
        "warnings": published.get("warnings", []),
    }



async def _compose_pick(
    ctx: AppContext, room_id: str, body: WindowPick
) -> tuple[board_templates.BoardTemplate | None, dict[str, Any], str, Dashboard, dict[str, Any]]:
    """The room's board from a pick, as Publish makes it, and not saved: the
    publish (put_room_window) and the admin's preview of it (preview_room_window)
    are the same build, so the preview is what Publish would put on the glass."""
    chosen = _template(ctx, body.template)
    inputs = await _inputs(ctx, room_id)
    board_id = _board_for(ctx, room_id)
    tiles, scenes = body.tiles, body.scenes
    if chosen is not None and not tiles:
        from_template = _template_pick(chosen, inputs["plan"])
        tiles = [TilePick(**tile) for tile in from_template["tiles"]]
        scenes = from_template["scenes"]
    dashboard, config = await compose_board(
        ctx, room_id, inputs, board_id=board_id, tiles=tiles, scenes=scenes, chosen=chosen
    )
    return chosen, inputs, board_id, _arranged_as(chosen, dashboard, config, tiles), config


@router.post("/rooms/{room_id}/preview")
async def preview_room_window(
    room_id: str,
    body: WindowPick,
    ctx: AppContext = Depends(get_context),
    _admin: User = Depends(require_admin),
) -> dict:
    """The room's board with tiles and scenes picked and not published yet, for
    the admin's preview beside them (#332, admin RoomWindow.tsx).

    Composed exactly as Publish composes it, then thrown away: nothing is saved
    (the board's draft, which the board editor may be working on, is untouched),
    nothing is published, no screen is told. The admin posts the answer to its
    own framed draft preview (`?draft=1&arrange=draft`, runtime/preview-arrange.js),
    which only an admin's session can load; `entity_ids` are what that frame
    asks its socket for (`preview_watch`), so a tile new to the board has a state.
    `assign` is ignored: a preview assigns nothing."""
    _, _, board_id, dashboard, config = await _compose_pick(ctx, room_id, body)
    drawn = dashboard.model_dump(mode="json", include={"arrange", "named_pages"})
    return {
        "board_id": board_id,
        "window": config,
        "arrange": drawn.get("arrange"),
        "named_pages": drawn.get("named_pages"),
        "entity_ids": sorted(collect_entity_ids(dashboard)),
    }


def _arranged_as(
    chosen: board_templates.BoardTemplate | None,
    dashboard: Dashboard,
    config: dict[str, Any],
    picks: list[TilePick],
) -> Dashboard:
    """The board with the arrangement of the shared board it was made from
    (#200), on the room's own tiles. A board the household arranged already
    keeps its own: a template is where a room starts, it never undoes work."""
    if chosen is None or not (chosen.arrange or chosen.pages):
        return dashboard
    if len(config.get("tiles") or []) != len(picks):
        return dashboard
    from homeframe.packages import arrangement

    role_of = arrangement.roles_by_kind(
        list(zip(chosen.roles, chosen.tiles, strict=False)),
        [pick.key for pick in picks],
        board_templates.KIND_ALIASES,
    )
    if chosen.arrange and dashboard.arrange is None:
        arranged = arrangement.adopt(chosen.arrange, config["tiles"], role_of)
        if arranged is not None:
            dashboard = dashboard.model_copy(update={"arrange": arranged})
    # Its named pages (#305) too, where the household made none of its own.
    if chosen.pages and dashboard.named_pages is None:
        named = arrangement.adopt_pages(chosen.pages, chosen.arrange, config["tiles"], role_of)
        if named is not None:
            dashboard = dashboard.model_copy(update={"named_pages": named})
    return dashboard


async def compose_board(
    ctx: AppContext,
    room_id: str,
    inputs: dict[str, Any],
    *,
    board_id: str,
    tiles: list[TilePick],
    scenes: list[str],
    chosen: board_templates.BoardTemplate | None,
    name: str | None = None,
) -> tuple[Dashboard, dict[str, Any]]:
    """The room's window board from a pick, checked and not yet saved: the
    room's own window (put_room_window), and a board installed from a shared
    file beside it (api/packages.py), are the same build."""
    plan = inputs["plan"]
    # The draft first: it is the newest word on the board's other settings, and
    # starting from the published copy threw unpublished edits away.
    previous = ctx.dashboards.get_draft(board_id) or ctx.dashboards.get_published(board_id)
    keep = _window_of(previous)
    _keep_unmatched(plan, keep, inputs)
    # A pick that is a tile the board already has keeps that tile's own make-up
    # (its hand-chosen member lights, its camera): the generator proposes, it
    # does not overwrite. Re-publishing the office replaced its three lamps with
    # every light in the area, the presence sensor's LED among them.
    current_tiles = (keep or {}).get("tiles") or []
    for candidate in plan["_objects"]:
        tile = next((t for t in current_tiles if _matches(candidate.to_dict(), t)), None)
        if tile:
            candidate.entity = tile.get("entity") or candidate.entity
            candidate.entities = list(tile.get("entities") or candidate.entities)
            candidate.camera = tile.get("camera") or candidate.camera
            candidate.tv_room = tile.get("tv_room") or candidate.tv_room
    # A device picked from the list (`device:<entity>`), or a kind changed on one.
    objects = {c.key: c for c in plan["_objects"]}
    for pick in tiles:
        if not pick.key.startswith(DEVICE_PREFIX):
            continue
        have = objects.get(pick.key)
        if have is not None and (pick.kind is None or pick.kind == have.kind):
            continue
        made = device_candidate(inputs, pick.key[len(DEVICE_PREFIX):], pick.kind)
        if have is not None:
            plan["_objects"].remove(have)
        plan["_objects"].append(made)
        objects[made.key] = made
    # An `open` tile as the tile editor saved it: its own state travels with
    # the pick. A sent value is kept (the url checked and canonical), null
    # clears it, and a pick the board no longer explains is rebuilt from what
    # the editor saw rather than dropped.
    for pick in tiles:
        sent = [
            field
            for field in ("path", "icon", "status_entity", "url")
            if field in pick.model_fields_set
        ]
        new_open = pick.key.startswith(OPEN_PREFIX)
        if not sent and not new_open:
            continue
        candidate = objects.get(pick.key)
        if candidate is not None and candidate.kind != "open":
            if pick.url is not None:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "Only an open tile can open an outside page",
                )
            continue
        if candidate is None:
            if not new_open and not any(getattr(pick, field) is not None for field in sent):
                continue
            candidate = Candidate(key=pick.key, kind="open", label=pick.label or "Open")
            plan["_objects"].append(candidate)
            objects[pick.key] = candidate
        if "url" in sent:
            if pick.url is None:
                candidate.url = None
            else:
                try:
                    candidate.url = canonical_link_url(pick.url)
                except ValueError as exc:
                    raise HTTPException(
                        status.HTTP_422_UNPROCESSABLE_CONTENT, f"Open tile url: {exc}"
                    ) from exc
        for field in ("path", "icon", "status_entity"):
            if field in sent:
                value = getattr(pick, field)
                setattr(candidate, field, value if isinstance(value, str) and value else None)
    scenes_by_id = {s["entity"]: s for s in plan["scenes"]}
    # When it is night here (a bedroom: from drowsy on): the template chosen, else the one
    # the room's name suggests ("Bedroom", "Primary suite").
    template = chosen or board_templates.get(board_templates.suggest(inputs["name"], room_id))
    config = build_config(
        candidates=plan["_objects"],
        picks=[p.model_dump() for p in tiles],
        scenes=[scenes_by_id[s] for s in scenes if s in scenes_by_id],
        context=inputs["context"],
        keep=keep,
        night_states=template.night_states if template else None,
    )
    if chosen is not None:
        config = board_templates.apply_settings(chosen, config)
    if keep and "calendars" in keep:
        config["calendars"] = keep["calendars"]
    background = (
        previous.background
        if previous and previous.background.kind == "album"
        else Background(kind="album", value=_household_albums())
    )
    # The generator owns the window page and nothing else. Built from scratch, a
    # republish wiped the board's idle screen (weather, calendars, people, the
    # bedroom's night buttons), its night phase, speakers, theme and light sensor
    # (2026-10-28). So the board starts from what it was, or for a new one from
    # the board the room's panels are on now.
    base = previous or _room_board(ctx, room_id)
    settings = (
        base.model_dump(exclude={"id", "name", "pages", "background", "version", "revision",
                                 "updated_at"})
        if base
        else {"profile_id": _profile_for(ctx, room_id)}
    )
    dashboard = Dashboard(
        **settings,
        id=board_id,
        name=name or _board_name(previous, inputs["name"]),
        background=background,
        pages=[
            Page(
                id="home",
                name="Home",
                layout="grid",
                grid_columns=1,
                grid_rows=1,
                widgets=[
                    WidgetInstance(id="window", type="window", x=0, y=0, w=1, h=1, config=config)
                ],
            )
        ],
    )
    # Checked before it replaces anything: a refused publish must leave the
    # draft somebody was working on where it was.
    refuse_grid(dashboard)
    validation = _validate(ctx, board_id, dashboard, await _live_entity_ids(ctx))
    if not validation.ok:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "message": "This window has errors; fix them before publishing",
                "issues": [issue.model_dump() for issue in validation.issues],
            },
        )
    return dashboard, config

def _board_name(previous: Dashboard | None, room_name: str) -> str:
    """The room's board's name, "<Room> board". A name somebody gave it in the
    board editor stands; one this made, now or before ("Kitchen (window)"),
    follows the room's name."""
    made = f"{room_name} board"
    if previous is None or not previous.name:
        return made
    if previous.name.endswith((" (window)", " board")):
        return made
    return previous.name


#: What a new room board is drawn for when none of the room's screens has a
#: board yet: the wall screen most houses start with, never the first profile
#: by id (that was the iPad, 1024x1366: a wall board labeled as a tablet).
_WALL_PROFILE = "pi-15in-1080p"


def _profile_for(ctx: AppContext, room_id: str) -> str:
    for panel in _room_panels(ctx, room_id):
        entry = ctx.presence.choose_for_panel(panel).entry_id
        board = ctx.dashboards.get_published(entry) if entry else None
        if board is not None:
            return board.profile_id
    profiles = ctx.profiles.list()
    if not profiles:
        raise HTTPException(status.HTTP_409_CONFLICT, "No device profile exists")
    walls = [p for p in profiles if p.device_class not in ("phone", "tablet", "tv")]
    preferred = next((p for p in profiles if p.id == _WALL_PROFILE), None)
    return (preferred or (walls[0] if walls else profiles[0])).id


def _household_albums() -> str:
    """The household's own albums (uploads, Immich): the built-in set is the TVs'
    abstract gradients, which on a panel read as a blank blue screen."""
    try:
        rows = tv_db.q("select id from albums where kind != 'bundled' order by created")
    except Exception:  # noqa: BLE001
        rows = []
    return ",".join(r["id"] for r in rows) or "bundled"
