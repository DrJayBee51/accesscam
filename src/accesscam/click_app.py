"""Opening AccessClick alongside AccessCam, where it is installed.

It stays a separate program. This only finds the installed copy and starts it.
A second copy bows out by itself, so nothing here checks for a running one.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from accesscam.log import log

# AppId in packaging/AccessClick.iss, with the suffix Inno Setup gives it.
_UNINSTALL_KEY = (
    r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    r"\{D2F0B1C4-93A7-4E58-8C1D-5A0E6F7B3C92}_is1"
)


def installed() -> Path | None:
    """The installed AccessClick, wherever its setup was told to put it."""
    if sys.platform != "win32":
        return None
    import winreg

    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, _UNINSTALL_KEY) as key:
                folder, _ = winreg.QueryValueEx(key, "InstallLocation")
        except OSError:
            continue
        exe = Path(folder) / "AccessClick.exe"
        if exe.is_file():
            return exe
    return None


def start() -> bool:
    """Start it. Never raises: the cursor matters more than its companion.

    It inherits administrator rights from an elevated AccessCam, and asks its
    own startup task for them otherwise.
    """
    exe = installed()
    if exe is None:
        log.warning("AccessClick is not installed, so it was not opened")
        return False
    try:
        # Its own folder, so it does not keep AccessCam's in use.
        subprocess.Popen([str(exe)], cwd=exe.parent)
    except OSError as exc:
        log.warning("could not open AccessClick: %s", exc)
        return False
    log.info("opened AccessClick")
    return True
