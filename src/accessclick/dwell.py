"""What counts as a dwell, and which click the next one makes. No Qt, no Windows."""

from __future__ import annotations

import json
import math
from collections import deque
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

LEFT = "LEFT"
DOUBLE = "DOUBLE"
DRAG = "DRAG"
RIGHT = "RIGHT"
MIDDLE = "MIDDLE"
RIGHT_DRAG = "R DRAG"
MIDDLE_DRAG = "M DRAG"

# click type -> (mouse button, clicks). Zero clicks is a drag: one dwell
# presses and the next releases.
CLICK_TYPES = {
    LEFT: ("left", 1),
    DOUBLE: ("left", 2),
    DRAG: ("left", 0),
    RIGHT: ("right", 1),
    MIDDLE: ("middle", 1),
    RIGHT_DRAG: ("right", 0),
    MIDDLE_DRAG: ("middle", 0),
}

# Not on the SmartNav's toolbar, and left off this one until Setup adds them.
EXTRA_TYPES = {MIDDLE: "Middle click", RIGHT_DRAG: "Right drag", MIDDLE_DRAG: "Middle drag"}

SIZES = {"Small": 1.0, "Medium": 1.5, "Large": 2.0}


class DwellDetector:
    """Reports a dwell once, then waits for the cursor to move away.

    Two different questions, depending on the state:

    - Armed, waiting for a pause: movement is measured from where the pause
      began, so slow drift adds up to leaving and restarts the timer.
    - Spent, after a dwell: the cursor has to get clear of where the dwell
      happened *and* be moving quickly. Creeping away does not count, as with
      the SmartNav, so a sagging head does not click its way across the screen.
      Clear is further than the pause allows, because a marker seen from far
      away wobbles further than that on its own.
    """

    def __init__(self) -> None:
        self._anchor: tuple[int, int] | None = None
        self._since = 0.0
        self._armed = False
        self._recent: deque[tuple[float, tuple[int, int]]] = deque()

    def feed(
        self,
        pos: tuple[int, int],
        now: float,
        seconds: float,
        threshold: float,
        window: float = 0.0,
        clear: float = 0.0,
    ) -> bool:
        """Take one cursor sample; True when it completes a dwell.

        `window` is how long the cursor has to cover `threshold` after a dwell.
        Zero accepts any speed. `clear` is how far it must get from that dwell,
        and never less than `threshold`.
        """
        if self._anchor is None:
            self.disarm(pos)
        if not self._recent:  # Just disarmed: the cursor was at the anchor.
            self._recent.append((now, self._anchor))
        # The previous sample is always kept, so a stalled timer cannot hide a move.
        while len(self._recent) > 1 and now - self._recent[0][0] > window:
            self._recent.popleft()

        limit = threshold if self._armed else max(threshold, clear)
        away = math.dist(pos, self._anchor) > limit
        if away and not self._armed and window:
            away = any(math.dist(pos, p) > threshold for _, p in self._recent)
        self._recent.append((now, pos))

        if away:
            self._anchor, self._since, self._armed = pos, now, True
        elif self._armed and now - self._since >= seconds:
            # From here, not from where the pause began: the cursor may have
            # settled at the edge of that circle, one wobble from leaving it.
            self.disarm(pos)
            return True
        return False

    def disarm(self, pos: tuple[int, int] | None = None) -> None:
        """Require movement away from `pos` before the next dwell counts."""
        self._anchor = pos
        self._armed = False
        self._recent.clear()


class Selection:
    """A permanent click type, and optionally a different one for a single action."""

    def __init__(self) -> None:
        self.permanent = LEFT
        self.once: str | None = None

    @property
    def current(self) -> str:
        return self.once or self.permanent

    def choose(self, kind: str) -> None:
        if kind == self.once:
            self.permanent, self.once = kind, None
        elif kind == self.permanent:
            self.once = None  # Back to normal: cancels a one-time choice.
        else:
            self.once = kind

    def used(self) -> None:
        self.once = None


@dataclass
class Settings:
    click_seconds: float = 0.5
    threshold: float = 5
    rearm_distance: float = 20  # How far from a click before the next one.
    size: str = "Small"
    click_sound: bool = True
    confirm_open: bool = False
    confirm_seconds: float = 3.0  # How long CONFIRM waits; only in the file.
    # After a click, the threshold has to be crossed within this long before the
    # next one. Smaller demands a quicker move. Only in the file.
    rearm_seconds: float = 0.1
    extra_types: list[str] = field(default_factory=list)
    # Top-left of ON/OFF in Qt desktop coordinates. None: bottom left.
    x: int | None = None
    y: int | None = None

    def __post_init__(self) -> None:
        # The file is hand-editable, and a zero dwell would click continuously.
        self.click_seconds = min(max(float(self.click_seconds), 0.1), 2.0)
        self.threshold = min(max(float(self.threshold), 2), 20)
        self.rearm_distance = min(max(float(self.rearm_distance), 10), 30)
        self.confirm_seconds = min(max(float(self.confirm_seconds), 1.0), 30.0)
        self.rearm_seconds = min(max(float(self.rearm_seconds), 0.05), 1.0)
        if self.size not in SIZES:
            self.size = "Small"
        self.extra_types = [name for name in EXTRA_TYPES if name in self.extra_types]

    def click_types(self) -> list[str]:
        """The click types on the toolbar, in order."""
        return [n for n in CLICK_TYPES if n not in EXTRA_TYPES or n in self.extra_types]

    @classmethod
    def load(cls, path: Path) -> Settings:
        """Read settings; a missing or damaged file means defaults, never a crash."""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(**{f.name: data[f.name] for f in fields(cls) if f.name in data})
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
