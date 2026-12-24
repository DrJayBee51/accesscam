"""Where settings and logs live.

Apart from `config` so that AccessClick can find the folder without importing
the tracker's defaults, and OpenCV along with them.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "AccessCam"


def config_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        return Path(base) / APP_NAME if base else Path.home() / "AppData" / "Roaming" / APP_NAME
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return Path(xdg) / "accesscam" if xdg else Path.home() / ".config" / "accesscam"
