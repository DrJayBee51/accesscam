"""Opening AccessClick with AccessCam."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from accesscam import click_app

ROOT = Path(__file__).parent.parent


def test_the_installer_and_the_lookup_agree_on_the_id():
    app_id = click_app._UNINSTALL_KEY.rsplit("\\", 1)[1].removesuffix("_is1")
    assert "AppId={" + app_id in (ROOT / "packaging" / "AccessClick.iss").read_text("utf-8")


@pytest.mark.skipif(sys.platform != "win32", reason="reads the Windows registry")
def test_an_install_whose_program_is_gone_does_not_count(monkeypatch, tmp_path):
    import winreg

    monkeypatch.setattr(winreg, "QueryValueEx", lambda *a: (str(tmp_path), 1))
    monkeypatch.setattr(winreg, "OpenKey", lambda *a: open(__file__))  # noqa: SIM115
    assert click_app.installed() is None

    (tmp_path / "AccessClick.exe").touch()
    assert click_app.installed() == tmp_path / "AccessClick.exe"


def test_failing_to_open_it_never_stops_accesscam(monkeypatch, tmp_path):
    monkeypatch.setattr(click_app, "installed", lambda: None)
    assert click_app.start() is False
    monkeypatch.setattr(click_app, "installed", lambda: tmp_path / "missing.exe")
    assert click_app.start() is False
