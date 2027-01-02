"""What a game is: a manifest, its rules on the server, and two views as data.

A game never touches the house. It is handed what it may know when it
starts (`Table`: the players, the house's language, and for a game whose
manifest asks for it, `facts`: the household data the players may all see,
gathered by the framework, trivia.py `gather`), and it answers with plain
JSON-able views:

- `shared(state)`: what the TV or the wall shows everyone;
- `private(state, player_id)`: what one phone shows (your question, your
  answer), never another player's.

Views carry message ids and values, not sentences: the screens say them in
their own language (frontend/src/pages/games/<game>.js). A move from a phone
is a small dict the game checks itself (`play`); anything it does not expect
changes nothing. The clock is the framework's: `tick` is called while a game
runs and `deadline` says when it next wants to be.

A game somebody else wrote (games/packages/) keeps the same line with its
rules outside this server: they run in a sandbox on the shared screen, and
`PackagedGame` (games/packages/rules.py) is this contract over what the
sandbox is allowed to say.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

#: The most players one game takes: phones round one TV.
MAX_PLAYERS = 8


@dataclass(frozen=True)
class Manifest:
    #: Stable id ("quiz", "trivia", "sketch", "photos"): the screens'
    #: `games.<id>.*` words and views.
    id: str
    min_players: int = 1
    max_players: int = MAX_PLAYERS
    #: Guests (a phone that is not signed in) may join.
    guests: bool = True
    #: It is handed the household's facts (trivia.py `gather`). Such a game
    #: takes no guests, whatever `guests` says.
    household_data: bool = False
    #: It is handed the hosting screen's photos (photos.py), by index: their
    #: years and places, never the pictures; the framework serves the one
    #: asked about to the shared screen only.
    photos: bool = False
    #: It can pay out chore points or TV minutes (payouts.py) to a kid.
    pays: bool = False
    #: The options a screen may choose, with their allowed values; the first
    #: is the default. Anything else is refused at setup.
    options: dict[str, tuple[Any, ...]] = field(default_factory=dict)

    @property
    def takes_guests(self) -> bool:
        return self.guests and not self.household_data

    def public(self) -> dict[str, Any]:
        return {"id": self.id, "min_players": self.min_players,
                "max_players": self.max_players, "guests": self.takes_guests,
                "pays": self.pays,
                "options": {k: list(v) for k, v in self.options.items()}}


@dataclass(frozen=True)
class Seat:
    """A player as a game sees them: an id in this game, and whether they are
    a child of the house (a guest never is), with the level a grown-up set."""

    id: str
    kid: bool = False
    level: int | None = None


@dataclass
class Table:
    """What a game is given when it starts."""

    players: list[Seat]
    options: dict[str, Any]
    #: The house's language tag ("en-US", "de", "ar").
    language: str = "en-US"
    #: Household facts (trivia.py `Facts`), only for a `household_data` game;
    #: the photos' `{"year", "place"}`, by index, for a `photos` game.
    facts: Any = None
    rng: random.Random = field(default_factory=random.Random)


class Game:
    """The base every game extends. `state` is the game's own dict: the
    framework keeps it and hands it back, and never reads inside it."""

    manifest: Manifest

    def options(self, asked: dict[str, Any] | None) -> dict[str, Any]:
        """The options as asked, each checked against the manifest; a missing
        one is its default. Raises ValueError for a value not offered."""
        asked = asked or {}
        chosen: dict[str, Any] = {}
        for key, allowed in self.manifest.options.items():
            value = asked.get(key, allowed[0])
            if value not in allowed:
                raise ValueError(f"{key} must be one of {list(allowed)}")
            chosen[key] = value
        unknown = set(asked) - set(self.manifest.options)
        if unknown:
            raise ValueError(f"unknown options {sorted(unknown)}")
        return chosen

    def start(self, table: Table, now: float) -> dict[str, Any]:
        raise NotImplementedError

    def join(self, state: dict[str, Any], seat: Seat, now: float) -> None:
        """Somebody joined after the start (a game that allows it)."""

    def leave(self, state: dict[str, Any], player: str) -> None:
        """Somebody left for good."""

    def play(self, state: dict[str, Any], player: str, move: dict[str, Any],
             now: float) -> bool:
        """A phone's move. True when anything changed."""
        raise NotImplementedError

    def advance(self, state: dict[str, Any], now: float) -> bool:
        """The screen's "Next": move on without waiting for the clock."""
        return False

    def tick(self, state: dict[str, Any], now: float) -> bool:
        """The clock: True when anything changed."""
        return False

    def deadline(self, state: dict[str, Any]) -> float | None:
        """When `tick` next has something to do (seconds, the same clock)."""
        return None

    def over(self, state: dict[str, Any]) -> bool:
        raise NotImplementedError

    def scores(self, state: dict[str, Any]) -> dict[str, int]:
        raise NotImplementedError

    def results(self, state: dict[str, Any]) -> dict[str, dict[str, int]]:
        """Per player: `right` and `asked`, for a game that pays (payouts.py)."""
        return {}

    def shared(self, state: dict[str, Any], now: float) -> dict[str, Any]:
        raise NotImplementedError

    def private(self, state: dict[str, Any], player: str, now: float) -> dict[str, Any]:
        raise NotImplementedError


def choices(rng: random.Random, right: Any, wrong: list[Any], count: int = 4) -> list[Any]:
    """`right` and up to `count - 1` of `wrong` (no repeats), shuffled."""
    picked: list[Any] = [right]
    for item in wrong:
        if item != right and item not in picked:
            picked.append(item)
        if len(picked) == count:
            break
    rng.shuffle(picked)
    return picked
