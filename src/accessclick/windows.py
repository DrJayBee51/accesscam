"""Pressing mouse buttons, and staying above the taskbar."""

from __future__ import annotations

import contextlib
import ctypes
import os
import winsound
from ctypes import wintypes

from accesscam.mouse.windows import (
    INPUT,
    INPUT_MOUSE,
    MOUSEINPUT,
    WindowsMouse,
    can_reach_privileged_windows,
    user32,
)

# button -> (down, up) MOUSEEVENTF flags
_FLAGS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}
_SWAPPED = {"left": "right", "right": "left"}
_SM_SWAPBUTTON = 23
_VK_BUTTONS = (0x01, 0x02, 0x04)  # left, right, middle

_HWND_TOPMOST = wintypes.HWND(-1)
_SWP_NOSIZE_NOMOVE_NOACTIVATE = 0x0001 | 0x0002 | 0x0010
_SWP_NOSIZE_NOZORDER_NOACTIVATE = 0x0001 | 0x0004 | 0x0010
_CLICK_WAV = os.path.expandvars(r"%SystemRoot%\Media\Windows Navigation Start.wav")

user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
_GWL_EXSTYLE = -20
_WS_EX_APPWINDOW = 0x00040000

user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetAsyncKeyState.restype = wintypes.SHORT


class WindowsClicker(WindowsMouse):
    def __init__(self, dry_run: bool = False) -> None:
        super().__init__(dpi_aware=False)  # Qt has already opted in.
        self._dry_run = dry_run
        self.privileged = can_reach_privileged_windows()

    def press(self, button: str) -> None:
        self._send(button, (0,))

    def release(self, button: str) -> None:
        self._send(button, (1,))

    def click(self, button: str, times: int = 1) -> None:
        self._send(button, (0, 1) * times)

    def button_used(self) -> bool:
        """Whether any button is down, or went down since the last call."""
        # Every key is queried, with no short circuit: asking clears the memory.
        return any([user32.GetAsyncKeyState(vk) & 0x8001 for vk in _VK_BUTTONS])

    def keep_on_top(self, window_id: int) -> None:
        user32.SetWindowPos(window_id, _HWND_TOPMOST, 0, 0, 0, 0, _SWP_NOSIZE_NOMOVE_NOACTIVATE)

    def show_in_taskbar(self, window_id: int) -> None:
        """Give the window a taskbar button. Call before it is first shown.

        Windows leaves out any window that refuses activation, as this one
        does so that clicking it never takes focus from what is being typed in.
        """
        style = user32.GetWindowLongPtrW(window_id, _GWL_EXSTYLE)
        user32.SetWindowLongPtrW(window_id, _GWL_EXSTYLE, style | _WS_EX_APPWINDOW)

    def move_window(self, window_id: int, x: int, y: int) -> None:
        """Move in physical pixels, leaving the size to Windows and Qt."""
        user32.SetWindowPos(window_id, None, x, y, 0, 0, _SWP_NOSIZE_NOZORDER_NOACTIVATE)

    def sound(self) -> None:
        flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
        # No audio device is no reason not to click.
        with contextlib.suppress(RuntimeError):
            winsound.PlaySound(_CLICK_WAV, flags)

    def _send(self, button: str, steps: tuple[int, ...]) -> None:
        if self._dry_run:
            return
        # Injected buttons are physical ones, which Windows swaps for a
        # left-handed mouse. Swap first so LEFT always means the main button.
        if user32.GetSystemMetrics(_SM_SWAPBUTTON):
            button = _SWAPPED.get(button, button)
        events = (INPUT * len(steps))(
            *(INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dwFlags=_FLAGS[button][s])) for s in steps)
        )
        if user32.SendInput(len(steps), events, ctypes.sizeof(INPUT)) != len(steps):
            raise OSError(ctypes.get_last_error(), "SendInput was blocked")
