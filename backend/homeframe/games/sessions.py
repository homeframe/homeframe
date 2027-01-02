"""The live games: hosts, players, tokens, sockets and the clock. In memory.

A **screen** (a wall, a signed-in browser, or a TV's game page) is given a
screen pass for its own identity (`screen_pass`): a random token, kept only
as its hash, good for `PASS_S`, that drives games on that screen and nothing
else. One game per screen at a time; opening another ends the last.

A **game** (`Session`) has a join secret (the QR code's link) and a short
code to type (`CODE_CHARS`, rate limited at the route). A **player** joins
with either and is given a player token, again kept only as its hash, that
plays that game and nothing else. Their phone keeps it and comes back with
it after sleeping, on any socket, as long as the game lasts.

Everything ends with the game: when the screen ends it, when nobody has been
connected for `IDLE_S`, or after `LIFE_S` at the most. A server restart ends
every game.

The views go out over each socket as whole states (`{"type": "state"}`):
small, and a phone that missed one is right again with the next.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import random
import secrets
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from homeframe.core.logging import get_logger
from homeframe.core.ratelimit import RateLimiter
from homeframe.games import photos as photo_pool
from homeframe.games.contract import Game, Seat, Table
from homeframe.games.packages import PREFIX
from homeframe.games.packages import rules as limits
from homeframe.games.packages.rules import BadUpdate, PackagedGame
from homeframe.games.packages.store import REASONS, packages_of
from homeframe.games.packages.store import enabled as packages_on
from homeframe.games.photos import PhotoTrivia, photo_questions
from homeframe.games.quiz import KidsQuiz
from homeframe.games.sketch import Sketch
from homeframe.games.trivia import Facts, HouseholdTrivia, gather, make_questions

log = get_logger(__name__)

#: The built-in games, by id: the catalog the screens offer.
CATALOG: dict[str, Game] = {"quiz": KidsQuiz(), "trivia": HouseholdTrivia(),
                            "sketch": Sketch(), "photos": PhotoTrivia()}

#: A screen pass lasts this long (a wall reconnects with it after a reload).
PASS_S = 12 * 3600
#: A TV's ticket: one use, this soon.
TICKET_S = 120
#: A game with nobody connected ends after this; any game after `LIFE_S`.
IDLE_S = 30 * 60
LIFE_S = 4 * 3600
#: A code to type: no letters that look alike (as the pairing codes, api/pairing.py).
CODE_CHARS = "ACDEFGHJKLMNPQRTUVWXY34679"
CODE_LEN = 5
NAME_MAX = 20


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def clean_name(raw: Any) -> str:
    """A guest's typed name: letters as typed, no control or format
    characters (no bidi tricks), spaces folded, at most `NAME_MAX`."""
    text = "".join(ch for ch in str(raw or "") if unicodedata.category(ch)[0] != "C")
    return " ".join(text.split())[:NAME_MAX].strip()


class GameError(Exception):
    """A refusal a screen says in its own words: `code` names the message."""

    def __init__(self, code: str, status: int = 409) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


@dataclass
class Who:
    """Who a phone is: a household member (from its signed-in account or
    personal app) or nobody the house knows."""

    person: str | None = None
    name: str = ""
    kid: bool = False
    colour: str | None = None
    photo: bool = False


@dataclass
class Player:
    id: str
    name: str
    token_hash: str
    person: str | None = None
    kid: bool = False
    colour: str | None = None
    photo: bool = False
    sockets: set[Any] = field(default_factory=set)

    @property
    def guest(self) -> bool:
        return self.person is None


@dataclass
class ScreenPass:
    host: str
    expires: float
    #: The screen's profile is Guest: no game that reads the house's data.
    guest: bool = False
    #: The rooms its profile is held to (Home Assistant area ids); None: any.
    rooms: frozenset[str] | None = None


@dataclass
class Session:
    id: str
    host: str
    game: str
    options: dict[str, Any]
    secret: str
    code: str
    face_key: str
    created: float
    guest_screen: bool = False
    rooms: frozenset[str] | None = None
    phase: str = "lobby"
    players: dict[str, Player] = field(default_factory=dict)
    screens: set[Any] = field(default_factory=set)
    state: dict[str, Any] | None = None
    scores: dict[str, int] = field(default_factory=dict)
    paid: dict[str, dict[str, int]] = field(default_factory=dict)
    error: str | None = None
    #: A photos game's pictures (library refs), by the index its questions use:
    #: served to this game's screens only (api/games.py), never sent as refs.
    photo_refs: list[str] = field(default_factory=list)
    last_seen: float = 0.0
    clock: asyncio.Task | None = None
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    #: A game somebody else wrote (games/packages/): it runs in the sandbox of
    #: one of this game's screens, the last of `runners` (the screens that can).
    packaged: PackagedGame | None = None
    runners: list[Any] = field(default_factory=list)
    #: Counts the starts, so a message from a round that ended is not this one's.
    round: int = 0
    #: The screen, and the round, that was handed the game to run.
    handed: tuple[Any, int] | None = None

    @property
    def rules(self) -> Game:
        return self.packaged or CATALOG[self.game]

    @property
    def runner(self) -> Any:
        return self.runners[-1] if self.runners else None

    def join_screen(self, ws: Any, *, runs: bool) -> None:
        self.screens.add(ws)
        # The newest: a page that reloaded, or came back before its old socket was missed.
        if runs and ws not in self.runners:
            self.runners.append(ws)

    def drop_screen(self, ws: Any) -> None:
        self.screens.discard(ws)
        if ws in self.runners:
            self.runners.remove(ws)


class Games:
    """The one per server (`games_of`)."""

    def __init__(self, ctx: Any, *, clock=time.monotonic) -> None:
        self._ctx = ctx
        self._now = clock
        self.passes: dict[str, ScreenPass] = {}
        self.tickets: dict[str, tuple[str, float]] = {}
        self.sessions: dict[str, Session] = {}
        self._tokens: dict[str, tuple[str, str]] = {}  # player token hash -> (session, player)
        self.pools = photo_pool.Pools(clock)
        self._presses = RateLimiter(limits.PRESSES, limits.WINDOW_S)
        self._updates = RateLimiter(limits.UPDATES, limits.WINDOW_S)

    # --- screens ------------------------------------------------------------------

    def ticket(self, host: str) -> str:
        """A one-use ticket for a TV's game page (tv/tv_api.py `tv_game`)."""
        self._sweep()
        ticket = secrets.token_urlsafe(24)
        self.tickets[_hash(ticket)] = (host, self._now() + TICKET_S)
        return ticket

    def redeem(self, ticket: str) -> str | None:
        found = self.tickets.pop(_hash(ticket or ""), None)
        if found is None or found[1] < self._now():
            return None
        return found[0]

    def screen_pass(self, host: str) -> str:
        """A screen token for `host` ("panel:<id>", "user:<id>", "tv:<id>")."""
        self._sweep()
        guest, rooms = self._profile(host)
        token = secrets.token_urlsafe(32)
        self.passes[_hash(token)] = ScreenPass(host, self._now() + PASS_S, guest, rooms)
        return token

    def screen(self, token: str) -> ScreenPass | None:
        found = self.passes.get(_hash(token or ""))
        if found is None or found.expires < self._now():
            return None
        return found

    def _profile(self, host: str) -> tuple[bool, frozenset[str] | None]:
        """Whether the screen is a Guest's, and the rooms it is held to."""
        try:
            policies = self._ctx.permissions.policies_for(host)
        except Exception as exc:  # noqa: BLE001 - unreadable: treat it as a Guest's
            log.warning("games_profile_unread", error=str(exc))
            return True, frozenset()
        guest = any(p.profile == "guest" or p.ended for p in policies)
        return guest, _rooms_of(policies)

    def hosted(self, host: str) -> Session | None:
        for session in self.sessions.values():
            if session.host == host:
                return session
        return None

    async def warm(self, passed: ScreenPass | None) -> None:
        """Before the catalog: the screen's photos, for a photos game (looked
        up at most every few minutes, photos.py `Pools`)."""
        if passed is None or not any(g.manifest.photos for g in CATALOG.values()):
            return
        await self.pools.of(self._ctx, passed.host)

    async def prepare(self, session: Session) -> None:
        """Before a start, what the game is handed that takes a while to find."""
        if session.rules.manifest.photos:
            await self.pools.of(self._ctx, session.host)

    def _why_not(self, game: Game, passed: ScreenPass) -> str | None:
        """Why `game` isn't offered on this screen; None when it is."""
        if game.manifest.household_data and passed.guest:
            return "not_here"
        if game.manifest.photos and not photo_pool.usable(self.pools.known(passed.host) or []):
            return "no_photos"
        return None

    def catalog(self, passed: ScreenPass, *, runs: bool | None = None) -> list[dict[str, Any]]:
        """The games for this screen. `runs`: whether it can run a game
        somebody else wrote (the page's own word: with False they are shown
        and not offered); None, a screen that does not know of them, is not
        told of any."""
        out = []
        for game in CATALOG.values():
            item = game.manifest.public()
            why = self._why_not(game, passed)
            item["offered"] = why is None
            if why is not None:
                item["why"] = why
            out.append(item)
        if runs is not None and packages_on(self._ctx):
            for package in packages_of(self._ctx).list():
                out.append({**PackagedGame(package).public(), "offered": runs,
                            **({} if runs else {"why": "no_sandbox"})})
        return out

    def _packaged(self, game: str) -> PackagedGame | None:
        """The added game, while packages are on and it is still here."""
        if not packages_on(self._ctx):
            return None
        package = packages_of(self._ctx).get(game.removeprefix(PREFIX))
        return PackagedGame(package) if package is not None else None

    def open(self, passed: ScreenPass, game: str, options: dict[str, Any] | None,
             *, runs: bool = False) -> Session:
        """A new game on this screen, in its lobby; the screen's last one ends."""
        packaged = self._packaged(game) if game.startswith(PREFIX) else None
        rules = packaged or CATALOG.get(game)
        if rules is None:
            raise GameError("unknown_game", 404)
        if packaged is not None and not runs:
            raise GameError("no_sandbox")
        why = self._why_not(rules, passed)
        if why is not None:
            raise GameError(why, 403 if why == "not_here" else 409)
        try:
            chosen = rules.options(options)
        except ValueError as exc:
            raise GameError("bad_options", 422) from exc
        old = self.hosted(passed.host)
        if old is not None:
            self.end(old)
        session = Session(
            id=secrets.token_hex(8), host=passed.host, game=game, options=chosen,
            secret=secrets.token_urlsafe(18), code=self._code(), face_key=secrets.token_hex(12),
            created=self._now(), guest_screen=passed.guest, rooms=passed.rooms,
            last_seen=self._now(), packaged=packaged)
        self.sessions[session.id] = session
        log.info("games_opened", session=session.id, game=game)
        return session

    def _code(self) -> str:
        taken = {s.code for s in self.sessions.values()}
        while True:
            code = "".join(secrets.choice(CODE_CHARS) for _ in range(CODE_LEN))
            if code not in taken:
                return code

    # --- players ------------------------------------------------------------------

    def find(self, *, secret: str | None = None, code: str | None = None) -> Session | None:
        self._sweep()
        for session in self.sessions.values():
            if secret and hmac.compare_digest(session.secret, secret):
                return session
            if code and hmac.compare_digest(session.code, code.strip().upper()):
                return session
        return None

    def join(self, session: Session, who: Who, typed: str = "") -> tuple[Player, str]:
        """`who` into `session`: a member as themselves (again, if they were
        in: the same player, a fresh token), anybody else as a guest named
        `typed`. Answers the player and their token."""
        if session.phase == "results":
            raise GameError("over")
        if who.person is not None:
            for player in session.players.values():
                if player.person == who.person:
                    return player, self._token(session, player)
        elif not session.rules.manifest.takes_guests:
            raise GameError("members_only", 403)
        if len(session.players) >= session.rules.manifest.max_players:
            raise GameError("full")
        name = who.name if who.person is not None else clean_name(typed)
        if not name:
            raise GameError("name_needed", 422)
        if any(p.name.casefold() == name.casefold() for p in session.players.values()):
            if who.person is None:
                raise GameError("name_taken")
        if (session.packaged is not None and session.phase == "playing" and session.state
                and session.state["next"] > limits.MAX_SEATS):
            raise GameError("full")  # a round's seat numbers are never used twice
        player = Player(id=secrets.token_hex(4), name=name, token_hash="",
                        person=who.person, kid=who.kid, colour=who.colour, photo=who.photo)
        session.players[player.id] = player
        token = self._token(session, player)
        if session.phase == "playing" and session.state is not None:
            session.rules.join(session.state, self._seat(player), self._now())
        log.info("games_joined", session=session.id, guest=player.guest)
        session.wake.set()
        return player, token

    def _token(self, session: Session, player: Player) -> str:
        if player.token_hash:
            self._tokens.pop(player.token_hash, None)
        token = secrets.token_urlsafe(32)
        player.token_hash = _hash(token)
        self._tokens[player.token_hash] = (session.id, player.id)
        return token

    def player(self, token: str) -> tuple[Session, Player] | None:
        found = self._tokens.get(_hash(token or ""))
        if found is None:
            return None
        session = self.sessions.get(found[0])
        player = session.players.get(found[1]) if session else None
        if session is None or player is None:
            return None
        return session, player

    def leave(self, session: Session, player_id: str) -> None:
        player = session.players.pop(player_id, None)
        if player is None:
            return
        self._tokens.pop(player.token_hash, None)
        for ws in list(player.sockets):
            with contextlib.suppress(Exception):
                asyncio.get_running_loop().create_task(ws.close(code=4410))
        if session.state is not None:
            session.scores.pop(player_id, None)
            session.rules.leave(session.state, player_id)

    def _seat(self, player: Player) -> Seat:
        level = None
        if player.kid and player.person:
            from homeframe.games import store

            level = store.settings(self._ctx).levels.get(player.person)
        return Seat(id=player.id, kid=player.kid, level=level)

    # --- the game -----------------------------------------------------------------

    def may_start(self, session: Session, player: Player | None) -> bool:
        """A screen may always; a phone only a household member's."""
        return session.phase in ("lobby", "results") and (player is None or not player.guest)

    def start(self, session: Session) -> None:
        if session.phase == "playing":
            return
        if session.packaged is not None:
            # As it is now: removed or switched off since, and it is not played again.
            session.packaged = self._packaged(session.game)
            if session.packaged is None:
                self.end(session)
                raise GameError("unknown_game", 404)
        if len(session.players) < session.rules.manifest.min_players:
            if session.packaged is not None and session.players:
                raise GameError("need_more")
            raise GameError("no_players" if not session.players else "too_few")
        facts = None
        refs: list[str] = []
        if session.rules.manifest.household_data:
            if any(p.guest for p in session.players.values()) or session.guest_screen:
                raise GameError("members_only", 403)
            facts = self.facts(session)
            if not make_questions(facts, {**session.options, "count": 1},
                                  random.Random(0)):  # noqa: S311
                raise GameError("no_questions")
        if session.rules.manifest.photos:
            pool = self.pools.known(session.host) or []
            if not photo_pool.usable(pool):
                raise GameError("no_photos")
            refs = [p.ref for p in pool]
            facts = [{"year": p.year, "place": p.place} for p in pool]
            if not photo_questions(facts, 1, str(session.options.get("ask", "both")),
                                   random.Random(0)):  # noqa: S311
                raise GameError("no_places")
        table = Table(players=[self._seat(p) for p in session.players.values()],
                      options=dict(session.options), language=self._language(),
                      facts=facts, rng=random.Random(secrets.randbits(32)))  # noqa: S311
        session.state = session.rules.start(table, self._now())
        session.photo_refs = refs
        session.phase = "playing"
        session.round += 1
        session.paid = {}
        session.error = None
        log.info("games_started", session=session.id, game=session.game,
                 players=len(session.players))
        self._check_over(session)
        if session.packaged is None:  # a package keeps its own time, in its sandbox
            self._run_clock(session)

    def facts(self, session: Session) -> Facts:
        """The house's data the players and the screen may all see: the rooms
        every one of their profiles reaches."""
        rooms = session.rooms
        for player in session.players.values():
            try:
                policies = self._ctx.permissions.person_policies(player.person)
            except Exception as exc:  # noqa: BLE001 - unreadable: no rooms at all
                log.warning("games_person_profile_unread", error=str(exc))
                policies = None
            theirs = frozenset() if policies is None else _rooms_of(policies)
            if theirs is not None:
                rooms = theirs if rooms is None else rooms & theirs
        return gather(self._ctx, rooms_allowed=set(rooms) if rooms is not None else None)

    def _language(self) -> str:
        try:
            from homeframe.core.locale import house_locale

            return house_locale(self._ctx.appearance.get())
        except Exception:  # noqa: BLE001 - the house's language unread: US English
            return "en-US"

    def move(self, session: Session, player: Player, move: dict[str, Any]) -> bool:
        if session.phase != "playing" or session.state is None:
            return False
        changed = session.rules.play(session.state, player.id, move, self._now())
        if changed:
            self._check_over(session)
            session.wake.set()
        return changed

    async def press(self, session: Session, player: Player, move: dict[str, Any]) -> bool:
        """A phone's press in a game somebody else wrote: to the one screen
        that runs it, as the seat this socket's token is for. False when it
        was dropped: too fast, or nothing that phone was shown."""
        if session.packaged is None or session.phase != "playing" or session.state is None:
            return False
        key = f"{session.id}:{player.id}"
        # Asked before it is counted: what is dropped leaves nothing behind.
        if not (self._presses.allows(key) and self._presses.check(key)):
            return False
        told = session.packaged.press(session.state, player.id, move)
        runner = session.runner
        if told is None or runner is None:
            return False
        await _send(runner, {"type": "input", "round": session.round, **told}, session.screens)
        return True

    async def update(self, session: Session, ws: Any, message: dict[str, Any]) -> None:
        """What a game somebody else wrote says, from the screen that runs it
        (any other screen, or a round that ended: dropped). Each phone whose
        view changed is sent its own. Raises GameError when it breaks the
        rules: the round is stopped."""
        if (session.packaged is None or session.phase != "playing" or session.state is None
                or ws is not session.runner or message.get("round") != session.round):
            return
        if not (self._updates.allows(session.id) and self._updates.check(session.id)):
            self.stopped(session, "flood")
        try:
            changed = session.packaged.update(session.state, message)
        except BadUpdate as exc:
            log.warning("games_package_refused", session=session.id, game=session.game,
                        why=str(exc))
            self.stopped(session, "protocol")
        self._check_over(session)
        if session.phase != "playing":
            await self.push(session)
            return
        for player_id in changed:
            await self._push_player(session, session.players.get(player_id))

    def stopped(self, session: Session, reason: str) -> None:
        """The game broke its rules, here or in its sandbox: back to the lobby,
        said on the screen and kept for the admin. Always raises. `reason` may
        be a screen's own word: one of the known ones, or "protocol"."""
        reason = reason if reason in REASONS else "protocol"
        if session.packaged is not None:
            log.warning("games_package_stopped", session=session.id, game=session.game,
                        reason=reason)
            packages_of(self._ctx).stopped(session.packaged.package, reason)
        self.again(session)
        raise GameError("stopped")

    def end_package(self, game_id: str) -> None:
        """An admin removed it: nobody plays on."""
        for session in list(self.sessions.values()):
            if session.game == PREFIX + game_id:
                self.end(session)

    def end_withdrawn(self, hashes: list[str]) -> None:
        """The gallery withdrew these games (by fingerprint): nobody plays on."""
        for session in list(self.sessions.values()):
            if session.packaged is not None and session.packaged.package.hash in hashes:
                self.end(session)

    def advance(self, session: Session) -> bool:
        if session.phase != "playing" or session.state is None:
            return False
        changed = session.rules.advance(session.state, self._now())
        if changed:
            self._check_over(session)
            session.wake.set()
        return changed

    def tick(self, session: Session) -> bool:
        if session.phase != "playing" or session.state is None:
            return False
        changed = session.rules.tick(session.state, self._now())
        if changed:
            self._check_over(session)
        return changed

    def _check_over(self, session: Session) -> None:
        if session.state is None or not session.rules.over(session.state):
            return
        session.scores = session.rules.scores(session.state)
        session.phase = "results"
        # Only a game of Homeframe's own ever pays: a package is not asked.
        if session.packaged is None and session.rules.manifest.pays:
            from homeframe.games import payouts

            kids = {p.id: p.person for p in session.players.values()
                    if p.kid and p.person and not p.guest}
            if kids:
                session.paid = payouts.pay(self._ctx, session.id, kids,
                                           session.rules.results(session.state))
        log.info("games_over", session=session.id, game=session.game)

    def again(self, session: Session) -> None:
        """Back to the lobby with the same players, for another round."""
        session.phase = "lobby"
        session.state = None
        session.photo_refs = []
        session.scores = {}
        session.paid = {}

    def end(self, session: Session) -> None:
        self.sessions.pop(session.id, None)
        for player in session.players.values():
            self._tokens.pop(player.token_hash, None)
        if session.clock is not None:
            session.clock.cancel()
        # The phones are told and let go; a screen stays connected and is
        # offered the games again (api/games.py).
        sockets = [ws for p in session.players.values() for ws in p.sockets]
        session.screens.clear()
        session.runners.clear()
        for ws in sockets:
            with contextlib.suppress(Exception):
                asyncio.get_running_loop().create_task(_bye(ws))
        log.info("games_ended", session=session.id)

    def _sweep(self) -> None:
        now = self._now()
        self.passes = {k: v for k, v in self.passes.items() if v.expires >= now}
        self.tickets = {k: v for k, v in self.tickets.items() if v[1] >= now}
        for session in list(self.sessions.values()):
            connected = bool(session.screens) or any(p.sockets for p in session.players.values())
            if connected:
                session.last_seen = now
            if now - session.created > LIFE_S or now - session.last_seen > IDLE_S:
                self.end(session)

    # --- the clock ----------------------------------------------------------------

    def _run_clock(self, session: Session) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return  # no loop (a unit test): the test ticks
        if session.clock is None or session.clock.done():
            session.clock = loop.create_task(self._clock(session))

    async def _clock(self, session: Session) -> None:
        while session.phase == "playing" and session.id in self.sessions:
            due = session.rules.deadline(session.state) if session.state else None
            wait = 1.0 if due is None else max(0.05, min(1.0, due - self._now()))
            session.wake.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(session.wake.wait(), timeout=wait)
            self.tick(session)
            # Once a second at least: the screens' countdown.
            await self.push(session)

    # --- the views ----------------------------------------------------------------

    def _players(self, session: Session, *, faces: bool) -> list[dict[str, Any]]:
        out = []
        for p in session.players.values():
            item = {"id": p.id, "name": p.name, "guest": p.guest, "kid": p.kid,
                    "colour": p.colour, "here": bool(p.sockets),
                    "score": session.scores.get(p.id, 0)}
            if faces and p.photo:
                item["photo"] = f"/api/games/faces/{session.id}/{p.id}?k={session.face_key}"
            out.append(item)
        return out

    def shared_view(self, session: Session) -> dict[str, Any]:
        now = self._now()
        game = None
        if session.state is not None:
            game = session.rules.shared(session.state, now)
            if session.phase == "playing":
                session.scores = session.rules.scores(session.state)
        return {"type": "state", "role": "screen", "session": {
            "id": session.id, "game": session.game, "phase": session.phase,
            "options": session.options, "code": session.code, "join": session.secret,
            "manifest": session.rules.manifest.public(),
            "players": self._players(session, faces=True),
            "paid": session.paid, "error": session.error,
            # A photos game's picture by its index ({n}): this game's, with the screens' key.
            **({"photos": f"/api/games/photos/{session.id}/{{n}}?k={session.face_key}"}
               if session.photo_refs else {}),
            # A package: its words, and the sandboxed page that runs it (with the screens' key).
            **({"package": session.packaged.label(), "round": session.round,
                "frame": f"/api/games/packages/run/{session.id}"
                         f"?k={session.face_key}&r={session.round}"}
               if session.packaged is not None else {})}, "view": game}

    def player_view(self, session: Session, player: Player) -> dict[str, Any]:
        now = self._now()
        game = None
        if session.state is not None and player.id in session.players:
            game = session.rules.private(session.state, player.id, now)
        return {"type": "state", "role": "player",
                "you": {"id": player.id, "name": player.name, "guest": player.guest,
                        "kid": player.kid, "colour": player.colour},
                "session": {"id": session.id, "game": session.game, "phase": session.phase,
                            "options": session.options,
                            "may_start": self.may_start(session, player),
                            "players": self._players(session, faces=False),
                            "paid": session.paid.get(player.id),
                            **({"package": session.packaged.label()}
                               if session.packaged is not None else {})},
                "view": game}

    async def push(self, session: Session) -> None:
        """Every socket of the game, its own view."""
        if session.screens:
            shared = self.shared_view(session)
            runner = session.runner if session.packaged is not None else None
            if (runner is not None and session.phase == "playing" and session.state is not None
                    and session.handed != (runner, session.round)):
                # To this screen alone, once: the round is its to run, from what was saved.
                session.handed = (runner, session.round)
                await _send(runner, {"type": "run", "round": session.round,
                                     "saved": session.state["saved"]}, session.screens)
            for ws in list(session.screens):
                view = shared if session.packaged is None else {**shared, "runs": ws is runner}
                await _send(ws, view, session.screens)
        for player in list(session.players.values()):
            await self._push_player(session, player)

    async def _push_player(self, session: Session, player: Player | None) -> None:
        """One player's own view, to their own phone."""
        if player is not None and player.sockets:
            mine = self.player_view(session, player)
            for ws in list(player.sockets):
                await _send(ws, mine, player.sockets)


def _rooms_of(policies) -> frozenset[str] | None:
    """The rooms every policy reaches: None when none of them narrows it."""
    rooms: frozenset[str] | None = None
    for policy in policies:
        if policy.rooms is not None:
            rooms = policy.rooms if rooms is None else rooms & policy.rooms
    return rooms


async def _send(ws: Any, data: dict[str, Any], owner: set[Any]) -> None:
    try:
        await ws.send_json(data)
    except Exception:  # noqa: BLE001 - a socket that went away
        owner.discard(ws)


async def _bye(ws: Any) -> None:
    with contextlib.suppress(Exception):
        await ws.send_json({"type": "ended"})
    with contextlib.suppress(Exception):
        await ws.close(code=4410)


def games_of(ctx: Any) -> Games:
    games = getattr(ctx, "_games", None)
    if games is None:
        games = Games(ctx)
        ctx._games = games  # noqa: SLF001
    return games
