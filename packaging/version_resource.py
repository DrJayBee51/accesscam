"""The Windows version resource, for both PyInstaller specs."""

from __future__ import annotations


def _windows_version_tuple(version: str) -> tuple[int, int, int, int]:
    """Pad a PEP 440-ish version out to the four integers Windows wants.

    A Windows FILEVERSION resource is always four numbers; "0.1.0" has three,
    so the release build number is padded with a trailing zero.
    """
    parts = [int(p) for p in version.split(".")[:4]]
    return tuple((parts + [0, 0, 0, 0])[:4])


def version_resource(name: str, version: str):
    """The Windows version resource, so the exe answers to more than a filename.

    Without this, Explorer's Properties > Details tab is blank and the
    installer has nothing reliable to read the version from except re-running
    Python. PyInstaller's `version=` wants this structure specifically - a
    plain dict is accepted silently and produces an exe with no version
    resource at all, which is what the first build actually shipped.
    """
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    numbers = _windows_version_tuple(version)
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo(
                [
                    StringTable(
                        "040904B0",
                        [
                            StringStruct("CompanyName", "AccessCam"),
                            StringStruct("FileDescription", name),
                            StringStruct("FileVersion", version),
                            StringStruct("InternalName", name),
                            StringStruct("OriginalFilename", f"{name}.exe"),
                            StringStruct("ProductName", name),
                            StringStruct("ProductVersion", version),
                            StringStruct("LegalCopyright", "MIT licensed - see LICENSE"),
                        ],
                    )
                ]
            ),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )
