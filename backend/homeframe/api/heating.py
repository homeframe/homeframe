"""The heating schedules (#398; heating/).

  GET  /api/heating/settings                 the admin's view: the schedules, the lock, away
  PUT  /api/heating/settings                 the admin saves them
  GET  /api/heating/thermostats/{entity_id}  what a screen shows under a thermostat's controls
  PUT  /api/heating/thermostats/{entity_id}  a screen or phone changes that thermostat's schedule

Off until a person turns on the `heating_schedule` feature: a screen is told
`{"enabled": false}` and a change is refused.

**Who may change it on a screen.** Whoever may set that thermostat already:
the same profile check a tap on its − and + goes through (docs/PERMISSIONS.md;
a Kid profile may not, unless the admin allowed heating and cooling). With
the lock on `pin`, a shared screen also needs a grown-up's PIN, counted
against the screen like every other PIN (auth/pin_guard.py); an adult on
their own phone is not asked. With `hide_from_kids`, a Kid screen or a Kid's
own app is not shown the schedule at all. A screen sees only the thermostats
its boards show (auth/deps.py `entity_scope`).
"""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, ValidationError

from homeframe.auth.deps import (
    caller_of,
    entity_scope,
    get_context,
    require_admin,
    require_viewer,
)
from homeframe.auth.pin_guard import guard_of, locked_detail
from homeframe.auth.users import User
from homeframe.core.context import AppContext
from homeframe.core.logging import get_logger
from homeframe.heating.model import (
    BOUNDS,
    CHANGES_MAX,
    FEATURE,
    SCHEDULES_MAX,
    STEP,
    Change,
    HeatingSettings,
    Schedule,
    default_schedule,
    store_of,
)

log = get_logger(__name__)

router = APIRouter(prefix="/api/heating", tags=["heating"])


def _feature_on(ctx: Any) -> bool:
    from homeframe.features.gates import feature_on

    try:
        return feature_on(ctx, FEATURE)
    except Exception:  # noqa: BLE001 - unreadable switches: off
        return False


def _refuse(code: int, words: str, name: str, **extra: Any) -> HTTPException:
    return HTTPException(code, detail={"error": words, "code": name, **extra})


def _service(ctx: Any):
    from homeframe.heating.service import heating_of

    return heating_of(ctx)


def _name(ctx: Any, entity_id: str) -> str:
    """The thermostat's name, from its live state or else Home Assistant's registry."""
    state = ctx.states.get(entity_id) if getattr(ctx, "states", None) else None
    said = ((state or {}).get("attributes") or {}).get("friendly_name")
    if said:
        return str(said)
    from homeframe.chores.house import entity_name

    try:
        return entity_name(ctx, entity_id)
    except Exception:  # noqa: BLE001 - no registry yet: the id
        return entity_id


def _unprocessable(error: ValidationError | ValueError) -> HTTPException:
    if isinstance(error, ValidationError):
        first = error.errors()[0] if error.errors() else {}
        words = str(first.get("msg") or "That schedule cannot be saved")
        words = words.removeprefix("Value error, ")
    else:
        words = str(error)
    return _refuse(status.HTTP_422_UNPROCESSABLE_CONTENT, words, "invalid")


# --- the admin ---------------------------------------------------------------------


class ScheduleBody(BaseModel):
    entity_id: str = Field(max_length=255)
    on: bool = True
    by_day: bool | None = None
    days: dict[str, list[Change]] | None = None


class SettingsBody(BaseModel):
    lock: Literal["anyone", "pin"] = "anyone"
    hide_from_kids: bool = True
    away: Literal["keep", "skip", "temp"] = "keep"
    away_temp: float
    away_entity: str = Field(default="", max_length=255)
    schedules: list[ScheduleBody] = Field(default_factory=list, max_length=SCHEDULES_MAX)


def _admin_view(ctx: Any, settings: HeatingSettings) -> dict[str, Any]:
    service = _service(ctx)
    unit = settings.unit
    return {
        **settings.model_dump(),
        "feature_on": _feature_on(ctx),
        "step": STEP[unit],
        "min": BOUNDS[unit][0],
        "max": BOUNDS[unit][1],
        "names": {s.entity_id: _name(ctx, s.entity_id) for s in settings.schedules},
        "status": {s.entity_id: service.status(s.entity_id, settings) for s in settings.schedules},
    }


@router.get("/settings")
def admin_settings(ctx: AppContext = Depends(get_context),
                   _user: User = Depends(require_admin)) -> dict:
    return _admin_view(ctx, store_of(ctx).get())


@router.put("/settings")
def save_admin_settings(body: SettingsBody, request: Request,
                        ctx: AppContext = Depends(get_context),
                        user: User = Depends(require_admin)) -> dict:
    from homeframe.features.gates import switch_on_use

    store = store_of(ctx)
    before = store.get()
    schedules: list[Schedule] = []
    try:
        for row in body.schedules:
            kept = before.schedule(row.entity_id)
            if row.days is not None:
                schedule = Schedule(entity_id=row.entity_id, on=row.on,
                                    by_day=bool(row.by_day), days=row.days)
            elif kept is not None and (row.by_day is None or row.by_day == kept.by_day):
                schedule = kept.model_copy(update={"on": row.on})
            else:
                schedule = default_schedule(row.entity_id, before.unit, by_day=bool(row.by_day))
                schedule.on = row.on
            schedules.append(schedule)
        settings = HeatingSettings(
            unit=before.unit, schedules=schedules, lock=body.lock,
            hide_from_kids=body.hide_from_kids, away=body.away, away_temp=body.away_temp,
            away_entity=body.away_entity.strip(),
        )
    except (ValidationError, ValueError) as exc:
        raise _unprocessable(exc) from exc
    store.save(settings)
    # The first schedule set up here switches the feature on (features/gates.py).
    if settings.schedules and not before.schedules:
        switch_on_use(ctx, FEATURE, True)
    ctx.audit.record(actor=f"user:{user.id}", action="heating.settings", request=request,
                     target="", detail={"schedules": len(settings.schedules),
                                        "lock": settings.lock, "away": settings.away})
    _service(ctx).poke()
    return _admin_view(ctx, settings)


# --- a screen -----------------------------------------------------------------------


def _policies(ctx: Any, caller: str) -> list[Any]:
    from homeframe.permissions.service import permissions_of

    perms = permissions_of(ctx)
    if perms is None:
        return []
    try:
        return perms.policies_for(caller)
    except Exception:  # noqa: BLE001 - unreadable profiles: none
        log.exception("heating_policies_unread")
        return []


def _refusal(ctx: Any, caller: str, entity_id: str) -> Any:
    """Why this caller may not set this thermostat, or None; asked without
    writing a refusal down (a screen only looks)."""
    from homeframe.permissions.policy import check_call
    from homeframe.permissions.service import _now, permissions_of

    policies = _policies(ctx, caller)
    perms = permissions_of(ctx)
    if not policies or perms is None:
        return None
    return check_call(policies, "climate", "set_temperature", {entity_id},
                      facts=perms.facts, now=_now())


def _adult_here(ctx: Any, who: Any) -> bool:
    """An adult on their own phone or signed-in session: never asked for a PIN."""
    from homeframe.chores.household import is_adult
    from homeframe.panels.personal import owner

    mine = owner(ctx, who) if not isinstance(who, User) else who
    return isinstance(mine, User) and is_adult(ctx, mine)


def _check_entity(entity_id: str, scope: set[str] | None) -> None:
    if not entity_id.startswith("climate.") or (scope is not None and entity_id not in scope):
        raise _refuse(status.HTTP_404_NOT_FOUND, "That thermostat is not on this screen.",
                      "not_found")


def _screen_view(ctx: Any, entity_id: str, who: Any) -> dict[str, Any]:
    if not _feature_on(ctx):
        return {"enabled": False}
    settings = store_of(ctx).get()
    caller = caller_of(who)
    if settings.hide_from_kids and any(p.profile == "kid" for p in _policies(ctx, caller)):
        return {"enabled": True, "visible": False}
    refusal = _refusal(ctx, caller, entity_id)
    schedule = settings.schedule(entity_id)
    unit = settings.unit
    return {
        "enabled": True,
        "visible": True,
        "can_edit": refusal is None,
        "refusal": refusal.reason if refusal is not None else None,
        "needs_pin": settings.lock == "pin" and not _adult_here(ctx, who),
        "unit": unit,
        "step": STEP[unit],
        "min": BOUNDS[unit][0],
        "max": BOUNDS[unit][1],
        "changes_max": CHANGES_MAX,
        "away": {"mode": settings.away, "temp": settings.away_temp},
        "schedule": schedule.model_dump(exclude={"entity_id"}) if schedule else None,
        "status": _service(ctx).status(entity_id, settings) if schedule else None,
    }


@router.get("/thermostats/{entity_id}")
def thermostat_schedule(entity_id: str, ctx: AppContext = Depends(get_context),
                        who=Depends(require_viewer),
                        scope: set[str] | None = Depends(entity_scope)) -> dict:
    _check_entity(entity_id, scope)
    return _screen_view(ctx, entity_id, who)


class ScreenBody(BaseModel):
    on: bool = True
    by_day: bool = False
    #: None with no schedule yet: the plain start (model.py `default_schedule`).
    days: dict[str, list[Change]] | None = None
    pin: str = Field(default="", max_length=12)


async def _pin_ok(ctx: Any, who: Any, pin: str) -> User:
    from homeframe.chores.household import adult_by_pin

    key = caller_of(who)
    if not pin:
        raise _refuse(status.HTTP_403_FORBIDDEN, "A grown-up's PIN is needed for this",
                      "pin_required")
    tries = guard_of(ctx)
    if wait := tries.locked_for(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail=locked_detail(wait))
    adult = await asyncio.to_thread(adult_by_pin, ctx, pin)
    if adult is None:
        wait = tries.failed(key)
        log.warning("heating_pin_rejected", by=key)
        if wait:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail=locked_detail(wait))
        raise _refuse(status.HTTP_403_FORBIDDEN, "That PIN is not a grown-up's", "pin_wrong")
    tries.reset(key)
    return adult


@router.put("/thermostats/{entity_id}")
async def save_thermostat_schedule(
    entity_id: str, body: ScreenBody, request: Request,
    ctx: AppContext = Depends(get_context), who=Depends(require_viewer),
    scope: set[str] | None = Depends(entity_scope),
) -> dict:
    from homeframe.ha.service import NotPermitted

    _check_entity(entity_id, scope)
    if not _feature_on(ctx):
        raise _refuse(status.HTTP_403_FORBIDDEN, "The heating schedule is off.", "off")
    store = store_of(ctx)
    settings = store.get()
    caller = caller_of(who)
    if settings.hide_from_kids and any(p.profile == "kid" for p in _policies(ctx, caller)):
        raise _refuse(status.HTTP_403_FORBIDDEN, "The heating schedule is off.", "off")
    try:
        # The same check a tap on the thermostat goes through, written down when refused.
        ctx.services.check(caller, "climate", "set_temperature", {}, {"entity_id": entity_id})
    except NotPermitted as exc:
        raise _refuse(status.HTTP_403_FORBIDDEN, exc.message, "not_permitted",
                      reason=exc.reason) from exc
    actor = caller
    if settings.lock == "pin" and not _adult_here(ctx, who):
        actor = f"user:{(await _pin_ok(ctx, who, body.pin)).id}"
    kept = settings.schedule(entity_id)
    if kept is None and len(settings.schedules) >= SCHEDULES_MAX:
        raise _refuse(status.HTTP_409_CONFLICT,
                      f"At most {SCHEDULES_MAX} thermostats have a schedule.", "full")
    try:
        if body.days is None:
            schedule = default_schedule(entity_id, settings.unit, by_day=body.by_day)
            schedule.on = body.on
        else:
            schedule = Schedule(entity_id=entity_id, on=body.on, by_day=body.by_day,
                                days=body.days)
        others = [s for s in settings.schedules if s.entity_id != entity_id]
        settings = HeatingSettings.model_validate(
            {**settings.model_dump(), "schedules": [*(s.model_dump() for s in others),
                                                     schedule.model_dump()]})
    except (ValidationError, ValueError) as exc:
        raise _unprocessable(exc) from exc
    store.save(settings)
    ctx.audit.record(actor=actor, action="heating.schedule", request=request,
                     target=entity_id, detail={"on": schedule.on, "by_day": schedule.by_day,
                                               "by": caller})
    service = _service(ctx)
    # Set what is due now before answering, so the screen's "now" is already true.
    try:
        await service.tick()
    except Exception:  # noqa: BLE001 - the clock tries again on its own
        log.exception("heating_tick_after_save_failed")
    service.poke()
    return _screen_view(ctx, entity_id, who)
