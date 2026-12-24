"""UVC camera capture with manual exposure control and measured frame rate.

Advertised frame rates are frequently wrong, and auto-exposure is actively
harmful for IR dot tracking (it brightens the whole scene until room objects
rival the retroreflective marker). This module therefore forces MJPEG, exposes
manual exposure stepping, and measures the frame rate actually delivered.
"""

from __future__ import annotations

import contextlib
import sys
import time
from collections import deque
from dataclasses import dataclass
from types import TracebackType
from typing import Self

import cv2
import numpy as np

from accesscam.devices import camera_id
from accesscam.log import log

DEFAULT_WIDTH = 640
DEFAULT_HEIGHT = 480
DEFAULT_FPS = 30

# OpenCV's exposure scale is driver-dependent. On Windows/DirectShow and on
# V4L2 it is roughly log2(seconds), so -6 is ~15ms and -10 is ~1ms. Callers
# step through the range rather than relying on absolute values.
EXPOSURE_MIN = -13
EXPOSURE_MAX = 0

# The UVC convention replicated by most drivers: 0.25 selects manual exposure,
# 0.75 restores auto. Some Windows drivers instead use 1 and 0, so both are
# attempted and the result is read back.
_MANUAL_EXPOSURE_VALUES = (0.25, 1.0)
_AUTO_EXPOSURE_VALUES = (0.75, 0.0)

# How long to leave between attempts when waiting for a camera to appear.
# Opening a device that is not there already costs the better part of a second
# under DirectShow, so this is a pause between slow calls, not a busy loop.
_RETRY_INTERVAL = 1.0


def default_backend() -> int:
    """Return the capture backend that behaves best on this platform."""
    if sys.platform == "win32":
        # DirectShow honours FOURCC and exposure requests that MSMF ignores.
        return cv2.CAP_DSHOW
    if sys.platform.startswith("linux"):
        return cv2.CAP_V4L2
    return cv2.CAP_ANY


@dataclass
class CameraSettings:
    """Requested capture configuration. What the driver grants may differ."""

    device: int = 0
    width: int = DEFAULT_WIDTH
    height: int = DEFAULT_HEIGHT
    fps: int = DEFAULT_FPS
    backend: int | None = None

    def resolved_backend(self) -> int:
        return default_backend() if self.backend is None else self.backend


class CameraError(RuntimeError):
    """Raised when a camera cannot be opened or read."""


class CameraSource:
    """A single UVC camera, opened in MJPEG mode with manual exposure."""

    def __init__(self, settings: CameraSettings | None = None) -> None:
        self.settings = settings or CameraSettings()
        self._cap: cv2.VideoCapture | None = None
        self._frame_times: deque[float] = deque(maxlen=60)
        self._exposure = -6
        # What it is rather than where it is, for finding it again. None if
        # that cannot be told.
        self.identity: str | None = None

    # -- lifecycle ---------------------------------------------------------

    def open(self, wait: float = 0.0) -> None:
        """Open the camera, optionally waiting up to `wait` seconds for it.

        Waiting exists for one situation: starting at logon. The logon trigger
        fires as soon as the desktop appears, which on a USB camera is before
        the device has finished enumerating - so the very first open fails on a
        camera that is plugged in and perfectly healthy a few seconds later.
        Default is not to wait, because someone at a terminal who mistyped the
        device index wants to be told now, not in a minute.
        """
        started = time.monotonic()
        deadline = started + wait
        attempts = 0
        while True:
            cap = cv2.VideoCapture(self.settings.device, self.settings.resolved_backend())
            attempts += 1
            if cap.isOpened():
                break
            # Release rather than leak: a failed VideoCapture still holds a
            # handle, and retrying for a minute makes that add up.
            cap.release()
            if time.monotonic() >= deadline:
                waited = time.monotonic() - started
                log.error(
                    "camera %d would not open after %d attempt(s) over %.0fs",
                    self.settings.device,
                    attempts,
                    waited,
                )
                raise CameraError(
                    f"Could not open camera device {self.settings.device}. "
                    "Check that it is connected and not in use by another application."
                )
            time.sleep(_RETRY_INTERVAL)

        # The names are listed in DirectShow's order, so they only match the
        # index when DirectShow opened it.
        if self.settings.resolved_backend() == cv2.CAP_DSHOW:
            self.identity = camera_id(self.settings.device)

        # How long the wait actually needed to be is the only way to tell a
        # generous timeout from a lucky one, so it goes in the log every time.
        log.info(
            "camera %d (%s) opened on attempt %d after %.1fs",
            self.settings.device,
            self.identity or "unidentified",
            attempts,
            time.monotonic() - started,
        )

        # Order matters, and not the way you would expect. On the Arducam
        # (OV2710) under DirectShow, setting FOURCC *before* the frame size
        # leaves the driver in uncompressed YUY2 - 14.8fps at 640x480, 10fps at
        # 720p - and setting it both before and after is just as bad. Setting it
        # only after the size negotiates MJPEG properly: 29.3fps at both sizes.
        # Measured 2026-08-09; see the backend table in docs/HARDWARE.md.
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.settings.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.settings.height)
        cap.set(cv2.CAP_PROP_FPS, self.settings.fps)
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))

        self._cap = cap
        self.disable_auto_exposure()
        self.set_exposure(self._exposure)

    def close(self, restore_auto_exposure: bool = False) -> None:
        """Release the camera, optionally handing it back the way it was found.

        Manual exposure is stored by the *driver*, not by this process, so it
        outlives AccessCam and every other application inherits it. That is
        correct for the camera being tracked with - auto-exposure brightens the
        scene until room objects rival the marker - and quietly destructive for
        one AccessCam merely looked at and rejected: a laptop webcam left at
        exposure -10 is black in the next video call, with nothing to connect
        that to an accessibility tool installed an hour earlier.

        So the caller says which case this is. Restoring is for cameras being
        discarded; the one actually in use keeps its manual exposure, and would
        only have it set again at the next launch anyway.
        """
        if self._cap is None:
            return

        if restore_auto_exposure:
            # Best effort, and never at the cost of releasing the device: a
            # driver that refuses is a dark webcam, but one that is never
            # released is a camera nothing else can open at all.
            with contextlib.suppress(Exception):
                self.enable_auto_exposure()

        self._cap.release()
        self._cap = None

    def __enter__(self) -> Self:
        self.open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    # -- capture -----------------------------------------------------------

    def read(self) -> np.ndarray | None:
        """Grab one frame, or None if the driver dropped it."""
        if self._cap is None:
            raise CameraError("Camera is not open. Call open() first.")
        ok, frame = self._cap.read()
        if not ok or frame is None:
            return None
        self._frame_times.append(time.perf_counter())
        return frame

    @property
    def measured_fps(self) -> float:
        """Frame rate observed over the recent window, not the advertised one."""
        # A closed camera delivers nothing, whatever it managed before.
        if self._cap is None or len(self._frame_times) < 2:
            return 0.0
        span = self._frame_times[-1] - self._frame_times[0]
        if span <= 0:
            return 0.0
        return (len(self._frame_times) - 1) / span

    # -- controls ----------------------------------------------------------

    def disable_auto_exposure(self) -> bool:
        """Switch to manual exposure. Returns whether the driver accepted it."""
        if self._cap is None:
            raise CameraError("Camera is not open. Call open() first.")
        for value in _MANUAL_EXPOSURE_VALUES:
            if self._cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, value):
                return True
        return False

    def enable_auto_exposure(self) -> bool:
        """Restore auto exposure, for comparison during bring-up."""
        if self._cap is None:
            raise CameraError("Camera is not open. Call open() first.")
        for value in _AUTO_EXPOSURE_VALUES:
            if self._cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, value):
                return True
        return False

    def set_exposure(self, value: int) -> int:
        """Set exposure, clamped to the usable range. Returns the value applied."""
        if self._cap is None:
            raise CameraError("Camera is not open. Call open() first.")
        self._exposure = max(EXPOSURE_MIN, min(EXPOSURE_MAX, int(value)))
        self._cap.set(cv2.CAP_PROP_EXPOSURE, self._exposure)
        return self._exposure

    def step_exposure(self, delta: int) -> int:
        return self.set_exposure(self._exposure + delta)

    @property
    def exposure(self) -> int:
        """The exposure value most recently requested."""
        return self._exposure

    @property
    def actual_exposure(self) -> float:
        """What the driver reports back. Some backends silently clamp the range.

        Windows MSMF has been observed to accept a request for -10 and hold at
        -6, while DirectShow applies the full range - worth watching, since
        short exposures are what isolate the marker from room lighting.
        """
        if self._cap is None:
            raise CameraError("Camera is not open. Call open() first.")
        return self._cap.get(cv2.CAP_PROP_EXPOSURE)

    # -- diagnostics -------------------------------------------------------

    def actual_format(self) -> dict[str, object]:
        """Report what the driver actually granted, for the M1 checklist."""
        if self._cap is None:
            raise CameraError("Camera is not open. Call open() first.")
        fourcc = int(self._cap.get(cv2.CAP_PROP_FOURCC))
        codec = "".join(chr((fourcc >> (8 * i)) & 0xFF) for i in range(4)).strip()
        return {
            "width": int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            "height": int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            "codec": codec,
            "driver_fps": self._cap.get(cv2.CAP_PROP_FPS),
            "exposure": self._cap.get(cv2.CAP_PROP_EXPOSURE),
        }


@dataclass
class DeviceInfo:
    """What a probe found at one camera index."""

    index: int
    width: int
    height: int
    codec: str

    @property
    def likely_arducam(self) -> bool:
        """Whether this granted 1080p, which lesser webcams will not.

        The index differs from machine to machine and a laptop's built-in
        webcam frequently takes 0, so something has to tell them apart. What
        they grant at 1920x1080 does it without needing a name.
        """
        return self.width >= 1920

    @property
    def label(self) -> str:
        kind = "likely the Arducam" if self.likely_arducam else "other webcam"
        return f"{self.index}: {self.width}x{self.height} {self.codec} - {kind}"


def probe_devices(max_index: int = 8) -> list[DeviceInfo]:
    """Open each index in turn and report what answers. Seconds, not milliseconds.

    Every index has to be opened to find out whether anything is there, so this
    is far too slow to call on a timer. It is also exclusive: an index already
    held by a running capture will not open here, so close yours first.
    """
    backend = default_backend()
    found: list[DeviceInfo] = []
    for index in range(max_index):
        cap = cv2.VideoCapture(index, backend)
        if not cap.isOpened():
            cap.release()
            continue

        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        ok, _ = cap.read()
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fourcc = int(cap.get(cv2.CAP_PROP_FOURCC))
        codec = "".join(chr((fourcc >> (8 * i)) & 0xFF) for i in range(4)).strip()
        cap.release()

        if ok:
            found.append(DeviceInfo(index=index, width=width, height=height, codec=codec))
    return found


def list_devices(max_index: int = 8) -> list[int]:
    """Just the readable indices, for callers that do not need the detail."""
    return [device.index for device in probe_devices(max_index)]
