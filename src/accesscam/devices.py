"""Which camera is which, asked of Windows without opening any of them.

OpenCV knows cameras only by index, and indexes move when one is unplugged.
DirectShow lists the same cameras in the same order with a name and a device
path, which is enough to recognise one that has come back.
"""

from __future__ import annotations

import re
import sys

from accesscam.log import log


def camera_ids() -> list[str] | None:
    """An identity for each camera, in OpenCV's DirectShow order.

    None when it cannot be told - not on Windows, or the query failed - which
    is different from an empty list, meaning no cameras are connected.
    """
    if sys.platform != "win32":
        return None
    try:
        return [_identity(name, path) for name, path in _enumerate()]
    except OSError as exc:
        log.warning("could not list the cameras: %s", exc)
        return None


def camera_id(index: int) -> str | None:
    ids = camera_ids()
    return ids[index] if ids is not None and 0 <= index < len(ids) else None


def _identity(name: str, path: str) -> str:
    """The name plus the USB maker and model, but not the port.

    The rest of the path changes with the socket it is plugged into, and
    a camera moved to another socket is still the same camera.
    """
    model = re.search(r"vid_[0-9a-f]{4}&pid_[0-9a-f]{4}", path, re.IGNORECASE)
    return f"{name} [{model.group(0).lower()}]" if model else name


def _enumerate() -> list[tuple[str, str]]:
    """(friendly name, device path) for each DirectShow video input.

    Raw COM through ctypes: four calls, against a dependency for the sake of
    them. The numbers are positions in each interface's method table.
    """
    import ctypes
    from ctypes import wintypes

    ole32 = ctypes.OleDLL("ole32")
    oleaut32 = ctypes.WinDLL("oleaut32")

    class GUID(ctypes.Structure):
        _fields_ = (("data", ctypes.c_ubyte * 16),)

    class VARIANT(ctypes.Structure):
        _fields_ = (
            ("vt", ctypes.c_ushort),
            ("reserved", ctypes.c_ushort * 3),
            ("text", ctypes.c_void_p),
            ("spare", ctypes.c_void_p),
        )

    def guid(text: str) -> GUID:
        value = GUID()
        ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(value))
        return value

    def call(this, position: int, *args) -> int:
        """Call a COM method; raises OSError on failure, returns the HRESULT."""
        table = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        kinds = [ctypes.c_ulong if isinstance(a, int) else ctypes.c_void_p for a in args]
        method = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *kinds)(table[position])
        result = method(this, *args)
        if result < 0:
            raise ctypes.WinError(result)
        return result

    def release(this) -> None:
        table = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(this)

    def read(bag, key: str) -> str:
        value = VARIANT()
        try:
            call(
                bag,
                3,
                ctypes.cast(ctypes.c_wchar_p(key), ctypes.c_void_p),
                ctypes.byref(value),
                None,
            )
            return ctypes.wstring_at(value.text) if value.vt == 8 and value.text else ""
        except OSError:  # A virtual camera may have no device path.
            return ""
        finally:
            oleaut32.VariantClear(ctypes.byref(value))

    initialised = True
    try:
        ole32.CoInitializeEx(None, 0)
    except OSError:  # Already initialised on this thread, the other way.
        initialised = False

    found: list[tuple[str, str]] = []
    creator, monikers = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        ole32.CoCreateInstance(
            ctypes.byref(guid("{62BE5D10-60EB-11D0-BD3B-00A0C911CE86}")),
            None,
            1,
            ctypes.byref(guid("{29840822-5B84-11D0-BD3B-00A0C911CE86}")),
            ctypes.byref(creator),
        )
        category = guid("{860BB310-5D01-11D0-BD3B-00A0C911CE86}")
        call(creator, 3, ctypes.byref(category), ctypes.byref(monikers), 0)
        bag_id = guid("{55272A00-42CB-11CE-8135-00AA004BB851}")
        while monikers:  # Null when there are no cameras at all.
            moniker, fetched = ctypes.c_void_p(), wintypes.ULONG()
            if call(monikers, 3, 1, ctypes.byref(moniker), ctypes.byref(fetched)) != 0:
                break
            bag = ctypes.c_void_p()
            try:
                call(moniker, 9, None, None, ctypes.byref(bag_id), ctypes.byref(bag))
                found.append((read(bag, "FriendlyName"), read(bag, "DevicePath")))
            except OSError:
                found.append(("", ""))  # Keep its place, or later indexes shift.
            finally:
                if bag:
                    release(bag)
                release(moniker)
    finally:
        if monikers:
            release(monikers)
        if creator:
            release(creator)
        if initialised:
            ole32.CoUninitialize()
    return found
