"""One round of a game package, as this server keeps it (docs/GAME-PACKAGES.md).

The game itself runs on the shared screen, in its sandbox. What passes through
here is all it can say and all it is told, and each side is taken for hostile:

- **from the game** (`update`, sent by the one screen that runs it): a tree for
  a seat's phone, whole-number scores for seats in this round, a little plain
  data to start again from, and that it is over. Nothing else has a name here:
  a game cannot ask for anything, and pays nothing (`pays` is always False, and
  sessions.py never asks a package what to pay).
- **from a phone** (`press`): the id of a control *that phone* was last sent,
  with a value its kind of control can have. Who pressed is never the phone's
  word: it is the seat of the player token the socket opened with.

A seat's tree goes to that seat's own phone and nowhere else (`private`); the
shared screen is not sent it back. The tree is checked again, in full, where
it is drawn (tiles/assets/tree.js, in the phone's frame).
"""

from __future__ import annotations

import json
import re
from typing import Any

from homeframe.games.contract import MAX_PLAYERS, Game, Seat, Table
from homeframe.games.contract import Manifest as Rules
from homeframe.games.packages import PREFIX
from homeframe.games.packages.package import GamePackage

#: The same limits as assets/game.js and tiles/assets/tree.js.
MAX_TREE = 8_000
MAX_SAVE = 8_000
MAX_NODES = 64
MAX_DEPTH = 6
MAX_SCORE = 1_000_000
MAX_VALUE = 1_000_000_000
#: The most seats one round hands out, leavers' included.
MAX_SEATS = 99
#: A screen's frame that carries every phone's tree and a save.
MAX_UPDATE_FRAME = 128 * 1024
#: What a phone may press, and a game's screen may send, in ten seconds.
PRESSES = 60
UPDATES = 120
WINDOW_S = 10

NODES = frozenset({"text", "row", "column", "icon", "bar", "gauge", "button", "toggle", "slider"})
CONTROLS = frozenset({"button", "toggle", "slider"})
PARTS = frozenset({"type", "round", "phones", "scores", "save", "over"})
_ID = re.compile(r"[a-z][a-z0-9_-]{0,31}")
_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,39}")


class BadUpdate(ValueError):
    """What the game's screen sent is not the protocol: the round is stopped."""


def _number(value: Any) -> bool:
    # Its size first: a whole number of 400 digits cannot even be asked whether
    # it is finite. (NaN and infinity are not within any size.)
    return (isinstance(value, int | float) and not isinstance(value, bool)
            and abs(value) <= MAX_VALUE)


def _text(value: Any, most: int) -> bool:
    """Text that can be sent on: no half of a surrogate pair (it cannot be
    written as UTF-8, and would end the socket it is sent on)."""
    if not isinstance(value, str) or len(value) > most:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def controls(tree: Any) -> dict[str, dict[str, Any]]:
    """The tree's controls by id. Raises BadUpdate for what is not a tree:
    each node a known type, its fields plain values, no deeper and no bigger
    than a screen draws."""
    found: dict[str, dict[str, Any]] = {}
    count = 0

    def walk(node: Any, depth: int) -> None:
        nonlocal count
        count += 1
        if count > MAX_NODES or depth > MAX_DEPTH or not isinstance(node, dict):
            raise BadUpdate("not a tree")
        kind = node.get("type")
        if not isinstance(kind, str) or kind not in NODES:
            raise BadUpdate("unknown node")
        for key, value in node.items():
            if key == "children":
                if not isinstance(value, list):
                    raise BadUpdate("children is not a list")
                for child in value:
                    walk(child, depth + 1)
            elif not (_KEY.fullmatch(key)
                      and (isinstance(value, bool) or _number(value) or _text(value, 160))):
                raise BadUpdate("a field that is not plain")
        if kind in CONTROLS:
            name = node.get("id")
            if not isinstance(name, str) or not _ID.fullmatch(name) or name in found:
                raise BadUpdate("a control without an id of its own")
            found[name] = node

    walk(tree, 1)
    if len(json.dumps(tree, ensure_ascii=False, separators=(",", ":"))) > MAX_TREE:
        raise BadUpdate("the tree is too big")
    return found


def _plain(value: Any, depth: int = 0) -> bool:
    if value is None or isinstance(value, bool):
        return True
    if isinstance(value, int | float):
        return abs(value) <= 1e15
    if isinstance(value, str):
        return _text(value, MAX_SAVE)
    if depth >= MAX_DEPTH:
        return False
    if isinstance(value, list):
        return all(_plain(item, depth + 1) for item in value)
    return isinstance(value, dict) and all(
        _KEY.fullmatch(key) and _plain(item, depth + 1) for key, item in value.items())


def _pressed(control: dict[str, Any], value: Any) -> bool:
    """Whether `value` is one this control can answer with."""
    if control.get("disabled") is True:
        return False
    kind = control["type"]
    if kind == "button":
        return value is None
    if kind == "toggle":
        return isinstance(value, bool)
    low, high = control.get("min", 0), control.get("max", 100)
    return _number(value) and _number(low) and _number(high) and low <= value <= high


class PackagedGame(Game):
    """A package as one of the games. `state` never leaves this class whole."""

    def __init__(self, package: GamePackage) -> None:
        self.package = package
        about = package.manifest
        self.manifest = Rules(
            id=PREFIX + about.id, min_players=about.min_players,
            max_players=min(about.max_players, MAX_PLAYERS),
            guests=True, household_data=False, photos=False, pays=False)

    def public(self) -> dict[str, Any]:
        """The game as the catalog offers it: its words are its author's, shown as text."""
        about = self.package.manifest
        return {**self.manifest.public(), "package": {
            "name": about.name, "description": about.description, "author": about.author,
            "translations": about.to_json()["translations"]}}

    def label(self) -> dict[str, Any]:
        """The same, as short as a running game needs it."""
        about = self.package.manifest
        return {"name": about.name, "author": about.author, "translations": {
            tag: {"name": words.name} for tag, words in about.translations.items() if words.name}}

    def start(self, table: Table, now: float) -> dict[str, Any]:
        state: dict[str, Any] = {"seats": {}, "next": 1, "trees": {}, "controls": {},
                                 "scores": {}, "saved": None, "over": False}
        for seat in table.players:
            self.join(state, seat, now)
        return state

    def join(self, state: dict[str, Any], seat: Seat, now: float) -> None:
        # A number for the round, never used twice: nothing else about the player.
        state["seats"][seat.id] = f"p{state['next']}"
        state["next"] += 1

    def leave(self, state: dict[str, Any], player: str) -> None:
        seat = state["seats"].pop(player, None)
        for part in ("trees", "controls", "scores"):
            state[part].pop(seat, None)

    def play(self, state: dict[str, Any], player: str, move: dict[str, Any],
             now: float) -> bool:
        return False  # a press goes to the screen that runs the game (`press`)

    def press(self, state: dict[str, Any], player: str,
              move: dict[str, Any]) -> dict[str, Any] | None:
        """A phone's press, as the game is told it; None for one that phone
        could not have made."""
        seat = state["seats"].get(player)
        name, value = move.get("id"), move.get("value")
        if seat is None or not isinstance(name, str):
            return None
        control = state["controls"].get(seat, {}).get(name)
        if control is None or not _pressed(control, value):
            return None
        out = {"seat": seat, "id": name}
        if value is not None:
            out["value"] = value
        return out

    def update(self, state: dict[str, Any], message: dict[str, Any]) -> set[str]:
        """What the game said, kept; answers the players whose phone changed.
        All of it or none: BadUpdate changes nothing."""
        if set(message) - PARTS:
            raise BadUpdate("an unknown part")
        phones, scores = message.get("phones", {}), message.get("scores", {})
        for part in (phones, scores):
            if not isinstance(part, dict) or len(part) > MAX_PLAYERS:
                raise BadUpdate("not by seat")
        if message.get("over", False) not in (True, False):
            raise BadUpdate("over")
        held = {seat: (tree, {} if tree is None else controls(tree))
                for seat, tree in phones.items()}
        for points in scores.values():
            if (isinstance(points, bool) or not isinstance(points, int)
                    or abs(points) > MAX_SCORE):
                raise BadUpdate("a score")
        if "save" in message:
            save = message["save"]
            if not _plain(save) or len(json.dumps(save, ensure_ascii=False)) > MAX_SAVE * 2:
                raise BadUpdate("save")
            state["saved"] = save
        players = {seat: player for player, seat in state["seats"].items()}
        changed = set()
        for seat, (tree, found) in held.items():
            # Somebody who just left: no one to show it to.
            if seat in players and state["trees"].get(seat) != tree:
                state["trees"][seat], state["controls"][seat] = tree, found
                changed.add(players[seat])
        state["scores"].update({s: n for s, n in scores.items() if s in players})
        state["over"] = state["over"] or message.get("over") is True
        return changed

    def advance(self, state: dict[str, Any], now: float) -> bool:
        """The screen's "Finish now": with the scores as they are."""
        state["over"] = True
        return True

    def over(self, state: dict[str, Any]) -> bool:
        return state["over"]

    def scores(self, state: dict[str, Any]) -> dict[str, int]:
        return {player: state["scores"].get(seat, 0) for player, seat in state["seats"].items()}

    def shared(self, state: dict[str, Any], now: float) -> dict[str, Any]:
        return {"seats": dict(state["seats"])}

    def private(self, state: dict[str, Any], player: str, now: float) -> dict[str, Any]:
        seat = state["seats"].get(player)
        return {"seats": dict(state["seats"]), "tree": state["trees"].get(seat)}
