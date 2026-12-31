"""Game mode and playing now (#342, opt-in `game_mode`): what the consoles
are playing, a scene on a TV while one plays, and rules that fire on it.

**Which consoles, and are they on?** Console time's own (consoles/model.py):
the consoles set up under Household → Chores → Screen time, each read through
the Home Assistant entity picked for it (`Console.in_use`: a PlayStation or
Xbox media player, a smart plug's switch, its power sensor). Nothing here
detects a console a second way, and nothing talks to one: stock consoles,
the house's own integrations.

**The game.** Read from the console's entity, or the one picked as its
`game_entity` (a gaming PC's Steam sensor), when the integration names it
(`game_of`: `media_title`, Steam's `game`, the PS5 MQTT bridge's
`title_name`). A console with no such integration is "on", without a game.

**A session** starts when a console goes on and ends once it has been off
for `STOP_GRACE_SECONDS` (a power reading that dips for a moment, a console
that naps between games, is the same session). Its entity saying nothing
("unavailable", "unknown": the PS5 bridge drops for minutes at a time) is
no news, for up to `LOST_GRACE_SECONDS` (#367); then it went off when the
news stopped.

- **Playing now** (`rows`): each console in a session, its game, who is
  playing it (console time's player: its default, or who was picked on the
  chart) and since when. On the walls' glance and People sheet, the phones'
  People sheet, and the admin's TV page; pushed as a `playing` directive when
  it changes. Who may see it (`view_for`): a Guest screen sees nothing, a
  kid's own phone only their own play, a Kid screen the consoles and games
  without anybody's name.
- **Game started / stopped** (rules/engine.py `game_event`): "started" once
  the game is known, or after `GAME_WAIT_SECONDS` without one; a new game in
  the same session is the last one stopped and a new one started; "stopped"
  when the session ends. The console and the game are the trigger's fields.
- **Game mode** for each TV that has it on (consoles/game_mode.py): its
  scene when the first of its consoles starts a session, the room as it was
  when the last one ends. What was there is kept in the config collection
  (`SCENES_ID`), so a restart mid-game still puts it back. While a scene is
  on, the TV's non-urgent alert chips wait (`hold`) and are given to it once
  the game stops, if they are still up; console time's heads-up never waits.

With the feature off nothing is read, said or changed; a scene that is on
when it is switched off is undone at the next look.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from homeframe.consoles import game_mode
from homeframe.consoles.model import LOST_GRACE_SECONDS, Console, game_of
from homeframe.core.logging import get_logger
from homeframe.ha.config import CONFIG_COLLECTION, HA_SCHEMA_VERSION
from homeframe.storage.json_store import RecordNotFound, StorageError

log = get_logger(__name__)

FEATURE = "game_mode"
#: Each TV's scene while it is on: what was there before, and what was set.
SCENES_ID = "game_mode_scenes"
TICK_SECONDS = 5.0
#: A console off this long has stopped.
STOP_GRACE_SECONDS = 45.0
#: "Game started" waits this long for the game's name.
GAME_WAIT_SECONDS = 20.0
#: Who calls Home Assistant, as the audit and the permissions see it.
CALLER = "game_mode"
#: Console time's chips (consoles/service.py `raise_alert`): never held.
CONSOLE_TIME_KIND = "console_time"
#: Chips held per TV, at most.
_MAX_HELD = 64


@dataclass
class _Session:
    console: str
    since: float  # the wall clock, for the screens
    on_at: float  # `clock`
    game: str = ""
    # The game "started" was said with ("" none known); None: not said yet.
    told: str | None = None
    off_at: float | None = None
    # Since when its entity has said nothing (`clock`).
    lost_at: float | None = None


@dataclass
class _Held:
    message: dict[str, Any]
    at: float


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat().replace("+00:00", "Z")


def _tv_rows() -> list[dict[str, Any]]:
    from homeframe.tv import store as db

    return [db.tv_row(r) for r in db.q("select * from tvs")]


async def _send_tv(tv_id: str, message: dict[str, Any]) -> bool:
    from homeframe.tv.pubsub import hub

    return await hub.send(tv_id, message)


class GamePlay:
    def __init__(
        self,
        ctx: Any,
        *,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
        tvs: Callable[[], list[dict[str, Any]]] | None = None,
        send_tv: Callable[[str, dict[str, Any]], Any] | None = None,
        feature: Callable[[], bool] | None = None,
    ) -> None:
        self._ctx = ctx
        self._col = ctx.store.collection(CONFIG_COLLECTION, current_version=HA_SCHEMA_VERSION)
        self._clock = clock
        self._wall = wall
        self._tvs = tvs or _tv_rows
        self._send_tv = send_tv or _send_tv
        self._feature = feature
        self._sessions: dict[str, _Session] = {}
        # TV id -> its scene (game_mode.take, with `consoles` and `since`).
        self._scenes: dict[str, dict[str, Any]] = self._read_scenes()
        # Scenes read back at start: not undone before their consoles were looked at.
        self._restored = set(self._scenes)
        self._born = clock()
        # TV id -> chip key -> the chip that waits for the game to stop.
        self._held: dict[str, dict[str, _Held]] = {}
        self._view: list[dict[str, Any]] | None = None
        self._interest: set[str] = set()
        self._unlisten: Callable[[], None] | None = None
        self._task: asyncio.Task | None = None
        self._wake: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._calls: set[asyncio.Task] = set()

    # --- what it reads ----------------------------------------------------------

    def on(self) -> bool:
        if self._feature is not None:
            return self._feature()
        from homeframe.features.gates import feature_on

        try:
            return feature_on(self._ctx, FEATURE)
        except Exception:  # noqa: BLE001 - unreadable switches: off
            log.exception("game_mode_feature_unread")
            return False

    def consoles(self) -> dict[str, Console]:
        from homeframe.consoles.service import console_time_of

        return {c.id: c for c in console_time_of(self._ctx).setup().consoles if c.active}

    def _state(self, entity_id: str) -> dict[str, Any] | None:
        states = getattr(self._ctx, "states", None)
        got = states.get(entity_id) if states is not None and entity_id else None
        return got if isinstance(got, dict) else None

    def _player(self, console: Console) -> str:
        from homeframe.consoles.service import console_time_of

        return console_time_of(self._ctx).player_of(console)

    def _names(self) -> dict[str, str]:
        from homeframe.chores.household import household

        try:
            return {m.id: m.name for m in household(self._ctx)}
        except Exception:  # noqa: BLE001 - nobody's name rather than no list
            log.exception("game_mode_household_unread")
            return {}

    def _read_scenes(self) -> dict[str, dict[str, Any]]:
        try:
            record = self._col.get(SCENES_ID)
        except RecordNotFound:
            return {}
        except StorageError as exc:
            log.error("game_mode_scenes_unreadable", error=str(exc))
            return {}
        scenes = record.get("scenes")
        return {str(k): v for k, v in scenes.items() if isinstance(v, dict)} \
            if isinstance(scenes, dict) else {}

    def _keep_scenes(self) -> None:
        try:
            self._col.put(SCENES_ID, {"scenes": dict(self._scenes)})
        except StorageError as exc:
            log.error("game_mode_scenes_unsaved", error=str(exc))

    # --- looking ----------------------------------------------------------------

    def look(self) -> None:
        """Every console's state now: sessions begun and ended, rules told,
        scenes made and undone, the screens told when playing now changed."""
        if not self.on():
            self._all_off()
            return
        now = self._clock()
        consoles = self.consoles()
        for console in consoles.values():
            self._note(console, now)
        for gone in [cid for cid in self._sessions if cid not in consoles]:
            self._end(self._sessions.pop(gone), None)
        self._follow_scenes(consoles, now)
        self._push()

    def _note(self, console: Console, now: float) -> None:
        state = self._state(console.entity_id)
        value = (state or {}).get("state")
        session = self._sessions.get(console.id)
        if session is not None and console.lost(value):
            if session.lost_at is None:
                session.lost_at = now
            if now - session.lost_at < LOST_GRACE_SECONDS:
                return
            # No news for too long: off since it stopped, so the grace is over too.
            self._end(self._sessions.pop(console.id), console)
            return
        if session is not None:
            session.lost_at = None
        on = console.in_use(value)
        if not on:
            if session is None:
                return
            if session.off_at is None:
                session.off_at = now
            elif now - session.off_at >= STOP_GRACE_SECONDS:
                self._end(self._sessions.pop(console.id), console)
            return
        if session is None:
            session = self._sessions[console.id] = _Session(
                console=console.id, since=self._wall(), on_at=now)
            log.info("game_session_started", console=console.id)
        session.off_at = None
        source = self._state(console.game_entity) if console.game_entity else state
        game = game_of(source)
        if game and game != session.game:
            if session.told:
                # Another game in the same session: that one stopped, this one starts.
                self._tell("game_stopped", console, session.told)
                session.told = None
            session.game = game
        if session.told is None and (session.game or now - session.on_at >= GAME_WAIT_SECONDS):
            session.told = session.game
            self._tell("game_started", console, session.game)

    def _end(self, session: _Session, console: Console | None) -> None:
        log.info("game_session_ended", console=session.console, game=session.game or None)
        if session.told is not None and console is not None:
            self._tell("game_stopped", console, session.told or session.game)

    def _tell(self, kind: str, console: Console, game: str) -> None:
        """A rule trigger: "game_started" or "game_stopped", with its fields."""
        engine = getattr(self._ctx, "engine", None)
        log.info(kind, console=console.id, game=game or None)
        if engine is None or not hasattr(engine, "game_event"):
            return
        player = self._player(console)
        try:
            engine.game_event(kind, console=console.id, console_name=console.name, game=game,
                              person=self._names().get(player, "") if player else "",
                              room=console.room)
        except Exception:  # noqa: BLE001 - a rule never stops the rest
            log.exception("game_rule_failed", kind=kind, console=console.id)

    def _all_off(self) -> None:
        """The feature is off: no sessions, no scenes, nothing held."""
        self._sessions.clear()
        for tv_id in list(self._scenes):
            self._undo(tv_id)
        if self._view:
            self._view = []
            self._push(force=True)

    # --- game mode --------------------------------------------------------------

    def _follow_scenes(self, consoles: dict[str, Console], now: float) -> None:
        playing = {cid: consoles[cid] for cid, s in self._sessions.items() if cid in consoles}
        try:
            rows = self._tvs()
        except Exception:  # noqa: BLE001 - the TVs' store unreadable: change nothing
            log.exception("game_mode_tvs_unread")
            return
        seen: set[str] = set()
        for row in rows:
            tv_id = str(row.get("id") or "")
            seen.add(tv_id)
            setting = game_mode.setting_of(row.get("config") or {})
            room = str(row.get("room") or "")
            active = sorted(cid for cid, c in playing.items()
                            if setting is not None and game_mode.covers(setting, room, c))
            scene = self._scenes.get(tv_id)
            if active and scene is None:
                self._make(tv_id, setting or {}, active)
            elif scene is not None and not active:
                if tv_id in self._restored and now - self._born < STOP_GRACE_SECONDS:
                    continue  # just started: its consoles may not be read yet
                self._undo(tv_id)
            elif scene is not None and scene.get("consoles") != active:
                scene["consoles"] = active
                self._keep_scenes()
            if active:
                self._restored.discard(tv_id)
        for tv_id in [t for t in self._scenes if t not in seen]:
            self._undo(tv_id)  # a TV that was taken away

    def _make(self, tv_id: str, setting: dict[str, Any], consoles: list[str]) -> None:
        # A light another TV's scene already holds is that scene's to put back.
        taken = {e for s in self._scenes.values() for e in (s.get("lights") or {})}
        own = {**setting, "lights": [e for e in setting.get("lights") or [] if e not in taken]}
        scene = game_mode.take(own, self._state)
        scene.update({"consoles": consoles, "since": self._wall(),
                      "hold": bool(setting.get("hold_alerts", True))})
        self._scenes[tv_id] = scene
        self._keep_scenes()
        calls = game_mode.scene_calls(scene)
        log.info("game_mode_on", tv=tv_id, consoles=consoles, lights=sorted(scene["lights"]),
                 input=scene.get("input") or None)
        self._run(calls, tv_id, "on")

    def _undo(self, tv_id: str) -> None:
        scene = self._scenes.pop(tv_id, None)
        self._restored.discard(tv_id)
        if scene is None:
            return
        self._keep_scenes()
        calls, left = game_mode.restore_calls(scene, self._state)
        log.info("game_mode_off", tv=tv_id, restored=len(calls), left_as_set=left)
        self._run(calls, tv_id, "off")
        self._release(tv_id)

    def _run(self, calls: list[tuple], tv_id: str, what: str) -> None:
        services = getattr(self._ctx, "services", None)
        if services is None or not calls:
            return

        async def run() -> None:
            done = 0
            for domain, service, data, target in calls:
                try:
                    result = await services.call(domain, service, service_data=data,
                                                 target=target, caller=CALLER)
                except Exception as exc:  # noqa: BLE001 - one light is not the others
                    log.warning("game_mode_call_failed", tv=tv_id, service=f"{domain}.{service}",
                                error=str(exc)[:200])
                    continue
                if getattr(result, "ok", True):
                    done += 1
                else:
                    log.warning("game_mode_call_failed", tv=tv_id, service=f"{domain}.{service}",
                                error=str(getattr(result, "error", ""))[:200])
            audit = getattr(self._ctx, "audit", None)
            if audit is not None:
                try:
                    audit.record(actor=CALLER, action=f"game_mode.{what}", target=tv_id,
                                 detail={"calls": len(calls), "done": done})
                except Exception:  # noqa: BLE001 - the audit never stops it
                    log.exception("game_mode_audit_failed")

        self._spawn(run())

    def active(self, tv_id: str) -> dict[str, Any] | None:
        return self._scenes.get(tv_id)

    # --- alerts held off a TV while a game is on ----------------------------------

    def hold(self, tv_id: str, message: dict[str, Any]) -> bool:
        """The TV hub's question for each command it broadcasts (tv/pubsub.py):
        True keeps a non-urgent alert chip off this TV until its game stops."""
        if message.get("type") != "command":
            return False
        from homeframe.tv.other_input import urgent
        from homeframe.tv.pubsub import chip_key

        data = message.get("data") if isinstance(message.get("data"), dict) else {}
        action = message.get("action")
        if action == "clear_alert":
            held = self._held.get(tv_id)
            if held:
                held.pop(chip_key(data), None)
            return False
        if action != "show_alert":
            return False
        scene = self._scenes.get(tv_id)
        if scene is None or not scene.get("hold"):
            return False
        # Console time's heads-up is about this very game: "save it soon" can't wait (#367).
        if str(data.get("kind") or "") == CONSOLE_TIME_KIND:
            return False
        house = getattr(self._ctx, "house", None)
        alert = getattr(house, "alerts", {}).get(str(data.get("key") or "")) \
            if house is not None else None
        if urgent(data, str(getattr(alert, "severity", "") or "")):
            return False
        held = self._held.setdefault(tv_id, {})
        key = chip_key(data)
        held.pop(key, None)
        held[key] = _Held(message=message, at=self._clock())
        while len(held) > _MAX_HELD:
            held.pop(next(iter(held)))
        log.info("game_mode_alert_held", tv=tv_id, key=key)
        return True

    def held(self, tv_id: str) -> int:
        return len(self._held.get(tv_id) or {})

    def _release(self, tv_id: str) -> None:
        """The game stopped: the chips still up go to the TV now."""
        held = self._held.pop(tv_id, None) or {}
        now = self._clock()
        out = []
        for chip in held.values():
            data = dict(chip.message.get("data") or {})
            seconds = data.get("seconds")
            if isinstance(seconds, int | float) and seconds > 0:
                left = seconds - (now - chip.at)
                if left <= 0:
                    continue
                data["seconds"] = max(1, int(left))
            out.append({**chip.message, "data": data})
        if not out:
            return

        async def run() -> None:
            for message in out:
                try:
                    await self._send_tv(tv_id, message)
                except Exception:  # noqa: BLE001 - the next is still sent
                    log.exception("game_mode_release_failed", tv=tv_id)
            log.info("game_mode_alerts_released", tv=tv_id, count=len(out))

        self._spawn(run())

    # --- playing now ------------------------------------------------------------

    def rows(self) -> list[dict[str, Any]]:
        """Each console being played now, in the order they were set up."""
        if not self._sessions:
            return []
        consoles = self.consoles()
        names = self._names()
        out = []
        for cid, console in consoles.items():
            session = self._sessions.get(cid)
            if session is None or session.off_at is not None:
                continue
            player = self._player(console)
            out.append({"console": cid, "name": console.name, "room": console.room,
                        "game": session.game, "person": player,
                        "person_name": names.get(player, "") if player else "",
                        "since": _iso(session.since)})
        return out

    def _profiles(self, caller: str) -> set[str]:
        permissions = getattr(self._ctx, "permissions", None)
        if permissions is None:
            return set()
        try:
            return {(p.profile if not getattr(p, "ended", False) else "guest")
                    for p in permissions.policies_for(caller)}
        except Exception:  # noqa: BLE001 - a profile that cannot be read sees nothing
            log.exception("game_mode_profile_unread")
            return {"guest"}

    def view_for(self, caller: str, *, only: str | None = None) -> dict[str, Any]:
        """Playing now as `caller` may see it: none on a Guest screen; a kid's
        own (`only`, their person id) on their own phone; nobody's name on a
        Kid screen."""
        if not self.on():
            return {"on": False}
        rows = self.rows() if self._view is None else list(self._view)
        profiles = self._profiles(caller)
        if "guest" in profiles:
            rows = []
        elif only is not None:
            rows = [r for r in rows if r["person"] == only]
        elif "kid" in profiles:
            rows = [{**r, "person": "", "person_name": ""} for r in rows]
        return {"on": True, "playing": rows}

    def only_for(self, caller: str) -> str | None:
        """A kid signed in as themself (`user:<id>`): their person id."""
        from homeframe.chores.household import is_adult
        from homeframe.models.person import person_id_for

        kind, _, ident = caller.partition(":")
        users = getattr(self._ctx, "users", None)
        if kind != "user" or users is None:
            return None
        account = users.get(ident)
        if account is None or not account.person_entity_id or is_adult(self._ctx, account):
            return None
        return person_id_for(account.person_entity_id)

    def _push(self, *, force: bool = False) -> None:
        rows = self.rows() if self.on() else []
        if not force and rows == self._view:
            return
        self._view = rows
        directives = getattr(self._ctx, "directives", None)
        if directives is None or not hasattr(directives, "send_each"):
            return
        from homeframe.rules.presence import VIEWER_KEY_PREFIX

        def shape(key: str) -> dict[str, Any]:
            if key.startswith(VIEWER_KEY_PREFIX):
                caller = f"user:{key[len(VIEWER_KEY_PREFIX):]}"
                return {"type": "playing",
                        "playing": self.view_for(caller, only=self.only_for(caller))}
            return {"type": "playing", "playing": self.view_for(f"panel:{key}")}

        try:
            directives.send_each(shape)
        except Exception:  # noqa: BLE001 - a screen asks again on its own
            log.exception("game_mode_push_failed")

    def tv_view(self, tv: dict[str, Any]) -> dict[str, Any]:
        """For the admin's TV page: what plays in this TV's room (or on the
        consoles its game mode names), and its game mode now."""
        tv_id = str(tv.get("id") or "")
        room = str(tv.get("room") or "")
        setting = game_mode.setting_of(tv.get("config") or {}) or {"consoles": []}
        consoles = self.consoles()
        mine = {cid for cid, c in consoles.items() if game_mode.covers(setting, room, c)}
        scene = self._scenes.get(tv_id)
        return {
            "on": self.on(),
            "consoles": [{"id": c.id, "name": c.name, "room": c.room} for c in consoles.values()],
            "playing": [r for r in self.rows() if r["console"] in mine],
            "game_mode": None if scene is None else {
                "since": _iso(float(scene.get("since") or 0)),
                "lights": sorted(scene.get("lights") or {}),
                "input": scene.get("input") or "",
                "held": self.held(tv_id),
            },
        }

    # --- running ----------------------------------------------------------------

    def _spawn(self, coro) -> None:
        loop = self._loop
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is not None and (loop is None or running is loop):
            task = running.create_task(coro)
            self._calls.add(task)
            task.add_done_callback(self._calls.discard)
        elif loop is not None and not loop.is_closed():
            asyncio.run_coroutine_threadsafe(coro, loop)
        else:
            coro.close()

    def poke(self) -> None:
        if self._loop is None or self._wake is None:
            return
        try:
            self._loop.call_soon_threadsafe(self._wake.set)
        except RuntimeError:
            pass

    def _on_states(self, changes: dict[str, Any]) -> None:
        if not self._interest.isdisjoint(changes):
            self.poke()

    def _wanted(self) -> set[str]:
        wanted: set[str] = set()
        if not self.on():
            return wanted
        for console in self.consoles().values():
            wanted.add(console.entity_id)
            if console.game_entity:
                wanted.add(console.game_entity)
        try:
            rows = self._tvs()
        except Exception:  # noqa: BLE001 - the consoles are still followed
            rows = []
        for row in rows:
            setting = game_mode.setting_of(row.get("config") or {})
            if setting is not None:
                wanted |= set(setting.get("lights") or [])
                if setting.get("input"):
                    wanted.add(setting["input"])
        return wanted

    async def _follow(self) -> None:
        states = getattr(self._ctx, "states", None)
        if states is None or not hasattr(states, "acquire"):
            return
        wanted = self._wanted()
        add, drop = wanted - self._interest, self._interest - wanted
        self._interest = wanted
        try:
            if add:
                await states.acquire(add)
            if drop:
                await states.release(drop)
        except Exception as exc:  # noqa: BLE001 - the tick reads what it can
            log.warning("game_mode_follow_failed", error=str(exc))

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._wake = asyncio.Event()
        listen = getattr(getattr(self._ctx, "states", None), "listen", None)
        if listen is not None and self._unlisten is None:
            self._unlisten = listen(self._on_states)
        from homeframe.tv.pubsub import hub

        if hub.hold is None:
            hub.hold = self.hold
        if self._task is None:
            self._task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        from homeframe.tv.pubsub import hub

        if hub.hold == self.hold:
            hub.hold = None
        if self._unlisten is not None:
            self._unlisten()
            self._unlisten = None
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run_loop(self) -> None:
        while True:
            wake = self._wake
            if wake is not None:
                wake.clear()
            try:
                await self._follow()
                self.look()
            except Exception:  # noqa: BLE001 - a tick must not die
                log.exception("game_mode_tick_failed")
            if wake is None:
                await asyncio.sleep(TICK_SECONDS)
                continue
            try:
                await asyncio.wait_for(wake.wait(), timeout=TICK_SECONDS)
            except TimeoutError:
                pass


def game_play_of(ctx: Any) -> GamePlay:
    """The one service per context, made on first use."""
    service = getattr(ctx, "_game_play", None)
    if service is None:
        service = GamePlay(ctx)
        ctx._game_play = service  # noqa: SLF001
    return service


__all__ = ["FEATURE", "GamePlay", "game_play_of"]
