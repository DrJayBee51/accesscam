"""AccessClick against a recording clicker. Nothing here touches the real mouse."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from accesscam import startup as cam_startup
from accessclick import startup
from accessclick import toolbar as tb
from accessclick.dwell import (
    DOUBLE,
    DRAG,
    EXTRA_TYPES,
    LEFT,
    MIDDLE,
    MIDDLE_DRAG,
    RIGHT,
    DwellDetector,
    Settings,
)


class FakeClicker:
    privileged = True

    def __init__(self) -> None:
        self.pos = (700, 100)
        self.events: list[tuple] = []
        self.used = False
        self.blocked = False

    def position(self):
        return self.pos

    def press(self, button):
        self._record("press", button)

    def release(self, button):
        self._record("release", button)

    def click(self, button, times=1):
        self._record("click", button, times)

    def _record(self, *event):
        if self.blocked:
            raise OSError("blocked")
        self.events.append(event)

    def button_used(self):
        return self.used

    def keep_on_top(self, _window_id):
        pass

    def move_window(self, _window_id, x, y):
        self.bar.move(x, y)

    def show_in_taskbar(self, _window_id):
        pass

    def sound(self):
        pass


class Rig:
    """A toolbar with a hand-driven cursor and clock."""

    def __init__(self, **settings) -> None:
        self.now = 0.0
        self.mouse = FakeClicker()
        self.saved = []
        self.bar = tb.Toolbar(
            self.mouse,
            Settings(**{"x": 0, "y": 0, **settings}),
            self.saved.append,
            cursor=lambda: QPoint(*self.mouse.pos),
            clock=lambda: self.now,
        )
        self.mouse.bar = self.bar
        self.bar.tick()

    def dwell(self, x, y):
        self.mouse.pos = (x, y)
        self.bar.tick()
        self.wait(self.bar.settings.click_seconds + 0.01)

    def wait(self, seconds):
        self.now += seconds
        self.bar.tick()

    def dwell_on(self, name, offset=0):
        centre = self.bar._global_rect(name).center()
        self.dwell(centre.x() + offset, centre.y())


@pytest.fixture
def rig(qt_app):
    rigs = []

    def build(**settings):
        rigs.append(Rig(**settings))
        return rigs[-1]

    yield build
    for r in rigs:
        r.bar._timer.stop()
        r.bar.deleteLater()


def test_a_dwell_fires_once_until_the_cursor_moves_away():
    d = DwellDetector()
    assert not d.feed((0, 0), 0, 0.5, 5)
    assert not d.feed((0, 0), 9, 0.5, 5)  # Resting at startup is not a dwell.
    assert not d.feed((50, 0), 10, 0.5, 5)
    assert not d.feed((53, 0), 10.4, 0.5, 5)
    assert d.feed((53, 0), 10.5, 0.5, 5)
    assert not d.feed((54, 0), 20, 0.5, 5)
    assert not d.feed((60, 0), 21, 0.5, 5)
    assert d.feed((60, 0), 21.5, 0.5, 5)


def test_slow_drift_is_movement():
    d = DwellDetector()
    d.feed((0, 0), 0, 0.5, 5)
    assert not any(d.feed((x * 3, 0), x * 0.2, 0.5, 5) for x in range(1, 40))


def creep(rig, start, pixels, speed):
    """Move right at a constant speed, sampled as often as the real timer does."""
    for i in range(int(pixels / speed * 100)):
        rig.mouse.pos = (start[0] + round(i * speed / 100), start[1])
        rig.wait(0.01)


def test_a_wobble_where_it_settled_does_not_click_again(rig):
    r = rig()
    r.dwell_on(tb.ONOFF)
    r.mouse.pos = (600, 300)
    r.bar.tick()
    r.mouse.pos = (604, 300)  # Settles 4 px from where the pause began.
    r.wait(0.6)
    for x in (606, 603, 607, 604) * 5:
        r.mouse.pos = (x, 300)
        r.wait(0.3)
    assert r.mouse.events == [("click", "left", 1)]


def test_creeping_away_does_not_click_but_a_quick_move_does(rig):
    r = rig(click_seconds=0.1)
    r.dwell_on(tb.ONOFF)
    r.dwell(300, 300)
    creep(r, (300, 300), pixels=100, speed=30)
    r.wait(1)
    assert r.mouse.events == [("click", "left", 1)]
    creep(r, r.mouse.pos, pixels=100, speed=200)
    r.wait(1)
    assert r.mouse.events == [("click", "left", 1)] * 2


def test_a_quick_wobble_after_a_click_does_not_click_again(rig):
    def wobble(r):
        r.dwell_on(tb.ONOFF)
        r.dwell(300, 300)
        for x in (312, 290, 315, 300) * 5:  # Each held long enough to click.
            r.mouse.pos = (x, 300)
            r.bar.tick()
            r.wait(0.11)
        return r

    r = wobble(rig(click_seconds=0.1))
    assert r.mouse.events == [("click", "left", 1)]
    r.dwell(325, 300)  # Clear of it: the next target clicks as before.
    assert r.mouse.events == [("click", "left", 1)] * 2

    # The same wobble does get through a shorter distance.
    assert len(wobble(rig(click_seconds=0.1, rearm_distance=10)).mouse.events) > 1


def test_a_short_drag_does_not_need_the_after_click_distance(rig):
    r = rig()
    r.dwell_on(tb.ONOFF)
    r.dwell_on(DRAG)
    r.dwell(300, 300)
    r.dwell(308, 300)
    assert r.mouse.events == [("press", "left"), ("release", "left")]


def test_a_slow_drag_still_ends_by_stopping(rig):
    r = rig()
    r.dwell_on(tb.ONOFF)
    r.dwell_on(DRAG)
    r.dwell(300, 300)
    creep(r, (300, 300), pixels=40, speed=30)
    r.wait(1)
    assert r.mouse.events == [("press", "left"), ("release", "left")]


def test_off_clicks_nothing_and_on_off_toggles(rig):
    r = rig()
    r.dwell(600, 300)
    assert r.mouse.events == []
    r.dwell_on(tb.ONOFF)
    assert r.bar.state == tb.ON
    r.dwell(600, 300)
    assert r.mouse.events == [("click", "left", 1)]
    r.dwell_on(tb.ONOFF)
    r.dwell(600, 300)
    assert len(r.mouse.events) == 1


def test_one_dwell_selects_once_and_two_select_permanently(rig):
    r = rig()
    r.dwell_on(tb.ONOFF)
    r.dwell_on(RIGHT)
    assert (r.bar.selection.permanent, r.bar.selection.once) == (LEFT, RIGHT)
    r.dwell(600, 300)
    r.dwell(650, 300)
    assert r.mouse.events == [("click", "right", 1), ("click", "left", 1)]

    r.dwell_on(DOUBLE, offset=-11)
    r.dwell_on(DOUBLE, offset=11)
    r.dwell_on(RIGHT)
    r.mouse.events.clear()
    for x in (600, 650, 700):
        r.dwell(x, 300)
    assert r.mouse.events == [
        ("click", "right", 1),
        ("click", "left", 2),
        ("click", "left", 2),
    ]


def test_a_drag_presses_then_releases_and_counts_as_one_action(rig):
    r = rig(extra_types=[MIDDLE_DRAG])
    r.dwell_on(tb.ONOFF)
    r.dwell_on(MIDDLE_DRAG)
    r.dwell(600, 300)
    assert r.bar.held == "middle"
    r.dwell_on(tb.EXIT)  # Mid-drag, the toolbar is just somewhere to let go.
    assert r.mouse.events == [("press", "middle"), ("release", "middle")]
    assert r.bar.selection.current == LEFT


def test_a_refused_release_is_retried(rig):
    r = rig()
    r.dwell_on(tb.ONOFF)
    r.dwell_on(DRAG)
    r.dwell(600, 300)
    r.mouse.blocked = True
    r.dwell(650, 300)
    assert r.bar.held == "left"
    r.mouse.blocked = False
    r.dwell(700, 300)
    assert r.bar.held is None


def test_closing_mid_drag_lets_go(rig, monkeypatch):
    monkeypatch.setattr(tb.QGuiApplication, "quit", lambda: None)
    r = rig()
    r.dwell_on(tb.ONOFF)
    r.dwell_on(DRAG)
    r.dwell(600, 300)
    r.bar.close()
    assert r.mouse.events[-1] == ("release", "left")


def test_minimising_from_the_taskbar_does_not_hide_it(rig, qt_app):
    r = rig()
    r.bar.show()
    r.bar.showMinimized()
    qt_app.processEvents()
    qt_app.processEvents()
    assert r.bar.isVisible() and not r.bar.isMinimized()


def test_exit_asks_first(rig, monkeypatch):
    quits = []
    monkeypatch.setattr(tb.QGuiApplication, "quit", lambda: quits.append(1))
    for y in (0, 500):  # Room only below, then only above.
        r = rig(y=y)
        r.dwell_on(tb.ONOFF)
        for answer, expected in (("No", 0), ("Yes", 1)):
            quits.clear()
            r.dwell_on(tb.EXIT)
            box = r.bar._exit_box
            assert box.isVisible() and not quits
            assert not box.frameGeometry().intersects(r.bar.geometry())
            box.button(getattr(QMessageBox.StandardButton, answer)).click()
            assert len(quits) == expected
            r.dwell(300, 300)


def test_opening_can_need_confirming_somewhere_else(rig):
    r = rig(confirm_open=True)
    r.dwell_on(tb.ONOFF)
    r.dwell_on(tb.ONOFF, offset=8)  # Jittering in place never opens it.
    assert r.bar.state == tb.WAITING
    r.dwell(600, 300)
    assert r.mouse.events == []
    r.wait(5)
    assert r.bar.state == tb.OFF

    r.dwell_on(tb.ONOFF)
    r.dwell_on(tb.CONFIRM)
    assert r.bar.state == tb.ON
    # The click type that appeared under the cursor is not chosen by accident...
    x, y = r.mouse.pos
    r.dwell(x + 8, y)
    assert r.bar.selection.once is None
    # ...but works once the cursor has been elsewhere.
    r.dwell(600, 300)
    r.dwell(x, y)
    assert r.bar.selection.once is not None
    r.dwell_on(tb.ONOFF)
    assert r.bar.state == tb.OFF  # Turning off is always one dwell.


def test_a_physical_click_is_not_repeated_by_the_dwell(rig):
    r = rig()
    r.dwell_on(tb.ONOFF)
    r.mouse.pos = (600, 300)
    r.bar.tick()
    r.mouse.used = True
    r.bar.tick()
    r.mouse.used = False
    r.wait(5)
    assert r.mouse.events == []


def test_on_off_keeps_its_pixels_at_either_edge(rig):
    for x in (0, 760):  # The offscreen display is 800 wide.
        r = rig(x=x, y=200)
        before = r.bar._global_rect(tb.ONOFF)
        r.dwell_on(tb.ONOFF)
        assert r.bar._global_rect(tb.ONOFF) == before
        assert r.bar.geometry().left() >= 0
        assert r.bar.geometry().right() < 800


def test_a_position_on_a_missing_monitor_falls_back(rig):
    r = rig(x=-9000, y=-9000)
    assert r.bar._reachable()
    assert r.bar.settings.x == -9000


def test_move_is_only_a_handle(rig):
    r = rig()
    r.dwell_on(tb.ONOFF)
    r.dwell_on(tb.MOVE)
    assert r.mouse.events == []
    r.dwell_on(DRAG)
    r.dwell_on(tb.MOVE)
    assert r.mouse.events == [("press", "left")]


@pytest.mark.parametrize(
    ("by", "ends_at"),
    [((50, 70), (50, 70)), ((-250, 70), (0, 70))],  # The second drops ON/OFF off-screen.
)
def test_dragging_the_handle_moves_and_saves(rig, by, ends_at):
    r = rig()
    r.dwell_on(tb.ONOFF)
    r.bar.show()
    start = r.bar._rects()[tb.MOVE].center()
    QTest.mousePress(r.bar, Qt.MouseButton.LeftButton, pos=start)
    r.mouse.pos = (start.x() + by[0], start.y() + by[1])
    QTest.mouseMove(r.bar, start + QPoint(5, 5))
    QTest.mouseRelease(r.bar, Qt.MouseButton.LeftButton, pos=start)
    assert (r.bar.settings.x, r.bar.settings.y) == ends_at
    assert r.saved


def test_a_wrong_size_is_corrected(rig):
    r = rig()
    right = r.bar.geometry()
    r.bar.resize(5000, 3000)
    r.wait(1)
    assert r.bar.geometry() == right


def test_setup_applies_on_ok_only(rig):
    r = rig()
    for accept in (False, True):
        r.bar.open_setup()
        r.bar._setup.click_time.set_value(1.2)
        r.bar._setup.rearm.set_value(25)
        r.bar._setup.confirm.setChecked(True)
        r.bar._setup.accept() if accept else r.bar._setup.reject()
        assert r.bar.settings.confirm_open is accept
    assert r.bar.settings.click_seconds == 1.2
    assert r.bar.settings.rearm_distance == 25
    assert len(r.saved) == 1


def test_extra_buttons_come_and_go_from_setup(rig):
    r = rig()
    r.dwell_on(tb.ONOFF)
    assert not set(EXTRA_TYPES) & set(r.bar._rects())
    short = r.bar.width()

    def tick(on):
        r.bar.open_setup()
        r.bar._setup.extras[MIDDLE].setChecked(on)
        r.bar._setup.accept()

    tick(True)
    assert r.bar.width() == short + r.bar._cell()[0]
    r.dwell_on(MIDDLE, offset=-11)
    r.dwell_on(MIDDLE, offset=11)
    r.dwell(600, 300)
    assert r.mouse.events == [("click", "middle", 1)]

    tick(False)  # In use when it goes: back to left, not stuck on a hidden type.
    assert r.bar.width() == short
    assert r.bar.selection.current == LEFT


def test_settings_survive_a_round_trip_and_a_damaged_file(tmp_path):
    path = tmp_path / "s.json"
    Settings(click_seconds=0.1, x=5, y=6).save(path)
    assert Settings.load(path) == Settings(click_seconds=0.1, x=5, y=6)
    path.write_text('{"click_seconds": 0, "size": "Vast", "extra_types": ["R DRAG", "?"]}')
    assert Settings.load(path) == Settings(click_seconds=0.1, extra_types=["R DRAG"])
    path.write_text("[nonsense")
    assert Settings.load(path) == Settings()


@pytest.mark.parametrize(
    ("argv", "privileged", "registered", "expected"),
    [
        ([], False, "ours", True),
        ([], True, "ours", False),
        ([startup.FROM_TASK], False, "ours", False),  # Never loops.
        ([], False, None, False),
        ([], False, "some other copy", False),
    ],
)
def test_only_an_ordinary_launch_hands_over(monkeypatch, argv, privileged, registered, expected):
    if registered == "ours":
        registered = " ".join(startup._action())
    monkeypatch.setattr(cam_startup, "_already_privileged", lambda: privileged)
    monkeypatch.setattr(cam_startup, "registered_command", lambda _name: registered)
    started = []
    monkeypatch.setattr(startup, "start_task", lambda: started.append(1) or True)
    assert startup.hand_over(argv) is expected
    assert bool(started) is expected


def test_the_task_runs_accessclick_elevated():
    xml = cam_startup.task_xml(action=startup._action())
    assert "-m accessclick --from-task" in xml
    assert "HighestAvailable" in xml
    assert "accesscam --ui" not in xml
