"""What a room screen is made from: its room's controls, its colors, its words
and its board (`Spec`), and the names as the screen can draw them.

Nothing here imports the server: api/esp_screens.py fills a `Spec` from the
house, scripts/esphome-check.sh from made-up rooms (samples.py). config.py
turns one into the ESPHome config, slots.py into the data a running screen is
sent.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from homeframe.esp.text import ScreenWords, indic_name, ligatured, screen_text

MAX_LIGHT_TILES = 3
MAX_SCENE_TILES = 3
MAX_TILES = 6
#: How many lights the Lights button watches to know whether any is on.
MAX_WATCHED_LIGHTS = 4
MAX_LABEL = 24


@dataclass(frozen=True)
class Light:
    entity: str
    label: str


@dataclass(frozen=True)
class Scene:
    entity: str
    label: str


@dataclass(frozen=True)
class Climate:
    entity: str
    label: str
    step: float = 0.5
    low: float = 7.0
    high: float = 35.0


@dataclass(frozen=True)
class Media:
    entity: str
    label: str


@dataclass(frozen=True)
class Controls:
    """The room's controls, most used first (controls.py picks them)."""

    lights: tuple[Light, ...] = ()
    scenes: tuple[Scene, ...] = ()
    climate: Climate | None = None
    media: Media | None = None

    def __bool__(self) -> bool:
        return bool(self.lights or self.scenes or self.climate or self.media)


@dataclass(frozen=True)
class Palette:
    """The screen's theme, as its colors and a corner (`0xRRGGBB`, pixels)."""

    bg: int = 0x101418
    surface: int = 0x1E252D
    text: int = 0xF2F4F6
    dim: int = 0x9AA5B1
    accent: int = 0x4C9FFF
    accent_ink: int = 0x0B1622
    alert: int = 0xD92D20
    alert_ink: int = 0xFFFFFF
    warn: int = 0xB54708
    radius: int = 12


@dataclass(frozen=True)
class Spec:
    id: str
    name: str
    model: str
    server: str
    #: What the screen calls its room, above the date.
    room: str = ""
    hour12: bool = True
    #: False in a house without Home Assistant: no API, no controls.
    home_assistant: bool = True
    controls: Controls = field(default_factory=Controls)
    palette: Palette = field(default_factory=Palette)
    version: str = ""
    #: The house's zone by its tz-database name; None leaves it to ESPHome,
    #: which uses the zone of the computer that builds the config.
    timezone: str | None = None
    #: The words the screen says itself, in the house's language.
    words: ScreenWords = field(default_factory=ScreenWords)
    #: How the screen is mounted: 0, or 180 for upside down (esp/boards.py `rotations`).
    rotation: int = 0
    #: The room's board has a Sports tile (#316): a line for the game of the
    #: moment under the weather, empty and hidden while no team plays.
    sports: bool = False
    #: The house shows the air, pollen and UV (#371): the same line says the
    #: air's most pressing line while no team plays, hidden while both are quiet.
    air: bool = False
    #: The house shows packages (#372): the same line says a package at the door
    #: or today's deliveries, after a game, hidden while there is nothing.
    packages: bool = False
    #: The backlight, in percent: in use, left alone by day, in use at night.
    brightness: tuple[int, int, int] = (85, 35, 15)
    #: Without a touch for this many seconds it dims by day and goes dark at night.
    idle_seconds: int = 30

    @property
    def moment(self) -> bool:
        """The screen has the line of the moment under the weather: the game,
        else the air (its text keeps the game's name, `sports`, as every
        config since the first has read it)."""
        return self.sports or self.air or self.packages


def label(text: str, fallback: str, words: ScreenWords | None = None,
          limit: int = MAX_LABEL) -> str:
    """A name as the screen draws it: its letters, the word Allah as its
    ligature, and in a house that writes Arabic-Indic digits, its numbers in
    them (esp/text.py). `fallback` is said when nothing of it can be drawn."""
    indic = bool(words and words.indic)
    kept = ligatured(screen_text(text, limit, indic=indic))
    if not kept:
        return fallback
    return indic_name(kept) if indic else kept


def numbered(template: str, number: int, words: ScreenWords) -> str:
    """"Light 2", with the number as the house writes it."""
    said = template.format(number=number)
    return indic_name(said) if words.indic else said


def tiles_of(controls: Controls) -> tuple[list[Light], list[Scene], Media | None]:
    """The tiles under the Lights row: each light when there is more than one,
    then scenes, then play/pause; six at most."""
    lights = list(controls.lights[:MAX_LIGHT_TILES]) if len(controls.lights) > 1 else []
    room = MAX_TILES - len(lights) - (1 if controls.media else 0)
    scenes = list(controls.scenes[: min(MAX_SCENE_TILES, room)])
    return lights, scenes, controls.media


def labelled(controls: Controls, words: ScreenWords) -> Controls:
    """The controls with every name as the screen can draw it, whoever made them."""
    climate, media = controls.climate, controls.media
    return Controls(
        lights=tuple(Light(x.entity, label(x.label, numbered(words.light, i + 1, words), words))
                     for i, x in enumerate(controls.lights)),
        scenes=tuple(Scene(x.entity, label(x.label, numbered(words.scene, i + 1, words), words))
                     for i, x in enumerate(controls.scenes)),
        climate=Climate(climate.entity, label(climate.label, words.heat, words), climate.step,
                        climate.low, climate.high) if climate else None,
        media=Media(media.entity, label(media.label, words.music, words)) if media else None,
    )
