"""Always running as administrator, through a scheduled task as AccessCam does.

Windows drops clicks sent to a more privileged window, and an on-screen
keyboard is one. The task starts this elevated without a prompt, at logon and
whenever an ordinary copy asks it to.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from accesscam import startup
from accesscam.log import log

TASK_NAME = "AccessClick"
# Marks a copy the task started. It never hands over again, so a task that
# somehow does not elevate cannot loop.
FROM_TASK = "--from-task"


def _action() -> tuple[str, str]:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"', FROM_TASK
    return f'"{Path(sys.executable).with_name("pythonw.exe")}"', f"-m accessclick {FROM_TASK}"


def register() -> startup.Outcome:
    """Create the task. This is the one step that needs administrator rights."""
    with tempfile.TemporaryDirectory() as folder:
        definition = Path(folder) / "AccessClick.xml"
        definition.write_text(startup.task_xml(action=_action()), encoding="utf-16")
        result = startup._run(
            ["schtasks", "/create", "/tn", TASK_NAME, "/xml", str(definition), "/f"]
        )
    return startup.Outcome(result.returncode == 0, (result.stderr or result.stdout).strip())


def start_task() -> bool:
    result = startup._run(["schtasks", "/run", "/tn", TASK_NAME])
    if result.returncode != 0:
        log.warning("the task would not start: %s", (result.stderr or result.stdout).strip())
    return result.returncode == 0


def hand_over(argv: list[str]) -> bool:
    """Start the elevated copy instead. True if this one should now quit."""
    if FROM_TASK in argv or startup._already_privileged():
        return False
    registered = startup.registered_command(TASK_NAME)
    if registered is None:
        return False
    if registered != " ".join(_action()):
        log.warning("the task runs %s - not handing over to it", registered)
        return False
    return start_task()
