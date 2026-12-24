"""Recognising a camera by what it is rather than by its number."""

from __future__ import annotations

from accesscam import devices

PATH = r"\\?\usb#vid_0c45&pid_6366&mi_00#{port}#{{65e8773d-8f56-11d0-a3b9-00a0c9223196}}\global"


def test_the_same_camera_in_another_socket_is_the_same_camera():
    one = devices._identity("USB Camera", PATH.format(port="a&183af011&0&0000"))
    other = devices._identity("USB Camera", PATH.format(port="7&1c002648&0&0000"))
    assert one == other


def test_the_same_name_on_a_different_model_is_not():
    other = PATH.format(port="x").replace("6366", "9230")
    assert devices._identity("USB Camera", PATH.format(port="x")) != devices._identity(
        "USB Camera", other
    )


def test_an_index_with_no_camera_has_no_identity(monkeypatch):
    monkeypatch.setattr(devices, "camera_ids", lambda: ["only one"])
    assert devices.camera_id(0) == "only one"
    assert devices.camera_id(3) is None
    monkeypatch.setattr(devices, "camera_ids", lambda: None)
    assert devices.camera_id(0) is None
