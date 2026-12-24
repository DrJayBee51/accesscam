# PyInstaller build of AccessClick, the dwell clicker.
#
#     pyinstaller packaging/accessclick.spec --noconfirm
#
# One folder and no console, for the reasons in accesscam.spec. OpenCV and
# NumPy are excluded: nothing here uses them, and they are most of AccessCam's
# size. If a new import drags them in, this build fails to start - which is
# the point, so run it with --dry-run before wrapping it in an installer.

import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "packaging")]
from accessclick import __version__  # noqa: E402
from version_resource import version_resource  # noqa: E402

ICON = str(ROOT / "assets" / "accessclick.ico")

a = Analysis(
    [str(ROOT / "src" / "accessclick" / "__main__.py")],
    pathex=[str(ROOT / "src")],
    datas=[(ICON, "assets")],
    excludes=[
        "cv2",
        "numpy",
        "tkinter",
        "PySide6.QtNetwork",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtMultimedia",
    ],
)

exe = EXE(
    PYZ(a.pure),
    a.scripts,
    [],
    exclude_binaries=True,
    name="AccessClick",
    upx=False,
    console=False,
    icon=ICON,
    version=version_resource("AccessClick", __version__),
)

COLLECT(exe, a.binaries, a.datas, upx=False, name="AccessClick")
