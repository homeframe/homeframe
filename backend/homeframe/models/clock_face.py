"""The clock faces a resting wall or tablet can wear (#308).

Drawn by the page (frontend runtime/clock-faces/): `classic` is the time over
the date, as the clock saver always was; `big` the time alone, as big as the
glass allows; `analog` hands on a dial; `word` the time in words (US English;
another language gets `big`); `flip` flip cards; `night` dim warm ink on
black, for a bedroom.
"""

from __future__ import annotations

from typing import Literal

ClockFace = Literal["classic", "big", "analog", "word", "flip", "night"]
CLOCK_FACES: tuple[str, ...] = ("classic", "big", "analog", "word", "flip", "night")
