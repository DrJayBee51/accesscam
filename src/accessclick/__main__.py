"""Entry point: `python -m accessclick` or the `accessclick` command."""

from __future__ import annotations

import faulthandler
import sys

from accessclick import __version__


def main() -> int:
    if sys.platform != "win32":
        print("AccessClick only runs on Windows so far.", file=sys.stderr)
        return 1

    from accesscam.log import log, start_logging
    from accesscam.mouse.windows import can_reach_privileged_windows
    from accesscam.paths import config_dir
    from accesscam.single_instance import claim
    from accessclick import startup

    start_logging(path=config_dir() / "accessclick.log")

    if "--register-task" in sys.argv:
        outcome = startup.register()
        if not outcome.ok:
            print(f"Could not create the startup task: {outcome.message}", file=sys.stderr)
            print("Run this from a terminal opened as administrator.", file=sys.stderr)
            return 1
        if getattr(sys, "frozen", False):
            return 0  # The installer asks before launching anything.
        startup.start_task()
        print("Done. AccessClick will start as administrator now, and at every logon.")
        return 0

    # For trying a build beside the copy in daily use: it cannot click.
    dry_run = "--dry-run" in sys.argv

    if not dry_run and startup.hand_over(sys.argv[1:]):
        log.info("handed over to the elevated copy")
        return 0

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from accesscam.assets import asset
    from accessclick.dwell import Settings
    from accessclick.toolbar import Toolbar
    from accessclick.windows import WindowsClicker

    # Two copies would click everything twice.
    owned = claim(r"Local\AccessClick.SingleInstance" + (".DryRun" if dry_run else ""))
    if owned is None:
        log.info("already running")
        return 0

    try:
        # A crash inside Qt or Windows raises nothing for the log to catch.
        # Left open deliberately: faulthandler writes to it as the process dies.
        crash_file = (config_dir() / "accessclick-crash.log").open("a", encoding="utf-8")  # noqa: SIM115
        faulthandler.enable(crash_file)
    except OSError as exc:
        log.warning("no crash log: %s", exc)

    path = config_dir() / "accessclick.json"

    def save(settings: Settings) -> None:
        try:
            settings.save(path)
        except OSError as exc:
            log.warning("settings not saved: %s", exc)

    with owned:
        if not getattr(sys, "frozen", False):
            # Or the taskbar files it under Python, with Python's icon.
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AccessClick.Source")
        app = QApplication(sys.argv)
        app.setQuitOnLastWindowClosed(False)  # Closing Setup is not exiting.
        icon = asset("accessclick.ico")
        if icon is not None:
            app.setWindowIcon(QIcon(str(icon)))
        log.info("AccessClick %s%s", __version__, " (dry run)" if dry_run else "")
        log.info("started; can click elevated windows: %s", can_reach_privileged_windows())
        toolbar = Toolbar(WindowsClicker(dry_run), Settings.load(path), save)
        toolbar.start()
        try:
            code = app.exec()
            log.info("exiting with %d", code)
            return code
        finally:
            toolbar.release()  # Never leave a mouse button stuck down.


if __name__ == "__main__":
    sys.exit(main())
