"""The floating toolbar: what each dwell does, and what it looks like."""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from accesscam.log import log
from accesscam.ui.controls import Tuner
from accessclick.dwell import (
    CLICK_TYPES,
    DOUBLE,
    DRAG,
    EXTRA_TYPES,
    LEFT,
    MIDDLE,
    MIDDLE_DRAG,
    RIGHT,
    RIGHT_DRAG,
    SIZES,
    DwellDetector,
    Selection,
    Settings,
)

ONOFF, CONFIRM, SETUP, EXIT, MOVE = "ON/OFF", "CONFIRM", "SETUP", "EXIT", "MOVE"

# Small is exactly the height of the Windows 11 taskbar, like the SmartNav's.
CELL_W, CELL_H = 40, 48
CONFIRM_SLOT = 4  # Three empty cells between ON/OFF and CONFIRM.

POLL_MS = 10
ON_TOP_SECONDS = 0.25

# Segoe MDL2 Assets, present on Windows 10 and 11.
GLYPHS = {SETUP: "\ue713", MOVE: "\ue7c2"}
OFF, WAITING, ON = "off", "waiting", "on"
POWER_COLOURS = {OFF: "#d80000", WAITING: "#f08c00", ON: "#22a800"}


class Toolbar(QWidget):
    def __init__(
        self,
        clicker,
        settings: Settings,
        save: Callable[[Settings], None] = lambda _settings: None,
        cursor: Callable[[], QPoint] = QCursor.pos,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(
            None,
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        # The gap before CONFIRM is not there at all: clicks fall through it.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("AccessClick")

        self.clicker = clicker
        self.settings = settings
        self.selection = Selection()
        self.state = OFF
        self.held: str | None = None  # The mouse button a drag is holding.
        self._save = save
        self._cursor = cursor
        self._clock = clock
        self._detector = DwellDetector()
        self._deadline = 0.0
        self._next_on_top = 0.0
        # CONFIRM turns into a click type when the bar opens under the cursor.
        # Nothing there responds until the cursor has left.
        self._ignored: QRect | None = None
        self._grab: QPointF | None = None
        self._leftward = False
        self._wanted = QRect()
        self._setup: SetupDialog | None = None
        self._exit_box: QMessageBox | None = None
        self._arrange()

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self.tick)

    def start(self) -> None:
        self.clicker.show_in_taskbar(int(self.winId()))
        self.show()
        self._timer.start()

    # -- dwelling ----------------------------------------------------------

    def tick(self) -> None:
        now = self._clock()
        if now >= self._next_on_top:
            # The taskbar is topmost too, and rises above us whenever it is used.
            self._next_on_top = now + ON_TOP_SECONDS
            self.clicker.keep_on_top(int(self.winId()))
            # A monitor went away and took ON/OFF with it, or a change of
            # display scaling left the window the wrong size.
            if self._grab is None and (self.geometry() != self._wanted or not self._reachable()):
                self._arrange()
        if self.state == WAITING and now >= self._deadline:
            self._set_state(OFF)

        try:
            pos = self.clicker.position()
        except OSError:  # The secure desktop (UAC, lock screen) is up.
            self._detector.disarm()
            return
        if self.held is None and self.clicker.button_used():
            # Clicked some other way. Dwelling on the same spot would do it twice.
            self._detector.disarm(pos)
            return
        if self._ignored is not None and not self._ignored.contains(self._cursor()):
            self._ignored = None
        s = self.settings
        # Mid-drag any speed and distance will do, or a careful one could never end.
        window, clear = (s.rearm_seconds, s.rearm_distance) if self.held is None else (0.0, 0.0)
        if self._detector.feed(pos, now, s.click_seconds, s.threshold, window, clear):
            try:
                self._dwelled()
            except OSError as exc:
                log.warning("click failed: %s", exc)

    def _dwelled(self) -> None:
        if self.held is not None:  # First, wherever the cursor is: end the drag.
            self.release()
            self.selection.used()
            self._feedback()
            return

        point = self._cursor()
        if self._ignored is not None and self._ignored.contains(point):
            return
        name = self.button_at(point)
        if name == MOVE:
            # A handle, not a button: only a left drag does anything with it.
            if self.selection.current == DRAG:
                self._act()
        elif name is not None:
            self.activate(name)
            self._feedback()
        elif self.state == ON:
            self._act()

    def _act(self) -> None:
        button, clicks = CLICK_TYPES[self.selection.current]
        if clicks:
            self.clicker.click(button, clicks)
            self.selection.used()
        else:
            self.clicker.press(button)
            self.held = button
        self._feedback()

    def release(self) -> None:
        """Let go of a drag. If Windows refuses, `held` stays set for a retry."""
        if self.held is not None:
            self.clicker.release(self.held)
            self.held = None

    def _feedback(self) -> None:
        if self.settings.click_sound:
            self.clicker.sound()
        self.update()

    # -- buttons -----------------------------------------------------------

    def activate(self, name: str, *, physical: bool = False) -> None:
        if name == ONOFF:
            if self.state == ON:
                self._set_state(OFF)
            elif self.settings.confirm_open and not physical:
                # A stray light moves the cursor but cannot press a button, so
                # only dwelling has to be confirmed.
                if self.state == OFF:
                    self._deadline = self._clock() + self.settings.confirm_seconds
                    self._set_state(WAITING)
            else:
                self._set_state(ON)
        elif name == CONFIRM:
            self._ignored = self._global_rect(CONFIRM)
            self._set_state(ON)
        elif name in CLICK_TYPES:
            self.selection.choose(name)
        elif name == SETUP:
            self.open_setup()
        elif name == EXIT:
            self.confirm_exit()
        self.update()

    def _set_state(self, state: str) -> None:
        if state == OFF:
            try:
                self.release()
            except OSError as exc:
                log.warning("could not release the drag: %s", exc)
            self.selection.used()
        self.state = state
        self._arrange()

    def open_setup(self) -> None:
        if self._setup is None:
            self._setup = SetupDialog(self.settings, self.clicker.privileged)
            self._setup.finished.connect(self._setup_done)
        self._setup.show()
        self._setup.raise_()

    def _setup_done(self, result: int) -> None:
        dialog, self._setup = self._setup, None
        if result == QDialog.DialogCode.Accepted:
            dialog.apply(self.settings)
            shown = self.settings.click_types()
            if self.selection.permanent not in shown:
                self.selection.permanent = LEFT
            if self.selection.once not in shown:
                self.selection.once = None
            self._save(self.settings)
            self._arrange()
        dialog.deleteLater()

    def confirm_exit(self) -> None:
        """Ask first: whoever clicks with this may have no way to start it again.

        Only for the EXIT button. Windows closing the program at logoff goes
        straight to closeEvent and is not held up by a question.
        """
        if self._exit_box is None:
            yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
            box = QMessageBox(
                QMessageBox.Icon.NoIcon,
                "Confirm",
                "Are you sure you want to quit AccessClick?",
                yes | no,
            )
            box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
            box.setDefaultButton(no)
            for button in box.buttons():
                button.setMinimumSize(100, 40)
            box.finished.connect(self._exit_answered)
            self._exit_box = box
        self._exit_box.show()
        self._place_beside_bar(self._exit_box)
        self._exit_box.raise_()

    def _exit_answered(self, result: int) -> None:
        box, self._exit_box = self._exit_box, None
        box.deleteLater()
        if result == QMessageBox.StandardButton.Yes.value:
            self.close()

    def _place_beside_bar(self, window: QWidget) -> None:
        """Above the bar, or below if there is no room, and never under it."""
        bar = self.geometry()
        screen = QGuiApplication.screenAt(self._global_rect(ONOFF).center())
        area = (screen or QGuiApplication.primaryScreen()).geometry()
        size = window.frameGeometry().size()
        x = self._global_rect(EXIT).center().x() - size.width() // 2
        x = max(area.left(), min(x, area.right() + 1 - size.width()))
        y = bar.top() - size.height() - 8
        if y < area.top():
            y = bar.bottom() + 9
        window.move(x, y)

    def changeEvent(self, event) -> None:  # noqa: N802
        # A click on the taskbar button minimises. ON/OFF must never go away,
        # so come straight back - after Qt has finished with this event.
        if event.type() == QEvent.Type.WindowStateChange and self.isMinimized():
            QTimer.singleShot(0, self.showNormal)
        super().changeEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt's name
        self._timer.stop()
        try:
            self.release()
        except OSError as exc:
            log.warning("could not release the drag: %s", exc)
        event.accept()
        QGuiApplication.quit()

    # -- physical clicks, and moving ---------------------------------------
    # A dwell drag on MOVE arrives here as well, as an ordinary mouse drag.

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        point = event.globalPosition().toPoint()
        name = self.button_at(point)
        if name == MOVE:
            self._grab = event.position()
        elif name is not None:
            self.activate(name, physical=True)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._grab is None:
            return
        # Not QWidget.move(). Between screens with different scaling that
        # resizes the window by the ratio on every event, and it grew by half
        # each time until the process died.
        try:
            x, y = self.clicker.position()
        except OSError:
            return
        ratio = self.devicePixelRatioF()
        self.clicker.move_window(
            int(self.winId()),
            round(x - self._grab.x() * ratio),
            round(y - self._grab.y() * ratio),
        )

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._grab is None or event.button() != Qt.MouseButton.LeftButton:
            return
        self._grab = None
        # ON/OFF may have been dropped past the edge of every screen, but the
        # cursor is always on one.
        onoff = self._global_rect(ONOFF)
        screen = QGuiApplication.screenAt(onoff.center()) or QGuiApplication.screenAt(
            self._cursor()
        )
        if screen is not None:
            self.settings.x, self.settings.y = self._clamp(onoff.topLeft(), screen)
        self._arrange()
        self._save(self.settings)

    # -- layout ------------------------------------------------------------

    def _buttons(self) -> list[str]:
        """Everything on the open bar, from ON/OFF outwards."""
        return [ONOFF, *self.settings.click_types(), SETUP, EXIT, MOVE]

    def _slots(self) -> dict[str, int]:
        if self.state == ON:
            return {name: slot for slot, name in enumerate(self._buttons())}
        if self.state == WAITING:
            return {ONOFF: 0, CONFIRM: CONFIRM_SLOT}
        return {ONOFF: 0}

    def _cell(self) -> tuple[int, int]:
        scale = SIZES[self.settings.size]
        return round(CELL_W * scale), round(CELL_H * scale)

    def _rects(self) -> dict[str, QRect]:
        """Each visible button in window coordinates."""
        w, h = self._cell()
        slots = self._slots()
        last = max(slots.values())
        return {
            name: QRect((last - slot if self._leftward else slot) * w, 0, w, h)
            for name, slot in slots.items()
        }

    def _global_rect(self, name: str) -> QRect:
        return self._rects()[name].translated(self.pos())

    def button_at(self, point: QPoint) -> str | None:
        """By position alone, so ON/OFF answers even if something covers it."""
        local = point - self.pos()
        return next((name for name, r in self._rects().items() if r.contains(local)), None)

    def _reachable(self) -> bool:
        centre = self._global_rect(ONOFF).center()
        return QGuiApplication.screenAt(centre) is not None

    def _clamp(self, corner: QPoint, screen) -> tuple[int, int]:
        """Where ON/OFF goes so that all of it is on `screen`."""
        w, h = self._cell()
        area = screen.geometry()
        return (
            min(max(corner.x(), area.left()), area.right() + 1 - w),
            min(max(corner.y(), area.top()), area.bottom() + 1 - h),
        )

    def _arrange(self) -> None:
        """Size the window for the current state without ON/OFF moving a pixel."""
        w, h = self._cell()
        s = self.settings
        screen = None
        if s.x is not None and s.y is not None:
            screen = QGuiApplication.screenAt(QPoint(s.x + w // 2, s.y + h // 2))
        if screen is None:
            # Unset, or on a monitor that is not there now. The saved position
            # is left alone so the bar goes back when the monitor does.
            area = QGuiApplication.primaryScreen().geometry()
            x, y = area.left() + w, area.bottom() + 1 - h
        else:
            area = screen.geometry()
            x, y = self._clamp(QPoint(s.x, s.y), screen)

        # Open away from the screen edge, whichever side has the room.
        full = w * len(self._buttons())
        self._leftward = x + full > area.right() + 1 and x + w // 2 > area.center().x()
        width = w * (max(self._slots().values()) + 1)
        self._wanted = QRect(x + w - width if self._leftward else x, y, width, h)
        self.setGeometry(self._wanted)
        self.update()

    # -- painting ----------------------------------------------------------

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for name, rect in self._rects().items():
            self._paint_button(painter, name, rect)

    def _paint_button(self, painter: QPainter, name: str, rect: QRect) -> None:
        scale = SIZES[self.settings.size]
        painter.fillRect(rect, QColor("#f0f0f0"))
        face = QRectF(rect).adjusted(1.5, 1.5, -1.5, -1.5)
        painter.setPen(QPen(QColor("#b8b8b8"), 1))
        painter.setBrush(QColor("#6cc5dc") if name == self.selection.permanent else "#e2e2e6")
        painter.drawRoundedRect(face, 3, 3)
        if name == self.selection.once:
            painter.setPen(QPen(QColor("#c00000"), 2 * scale, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(face.adjusted(1, 1, -1, -1))

        icon = QRectF(rect.x(), rect.y() + 5 * scale, rect.width(), 25 * scale)
        if name == ONOFF:
            self._paint_power(painter, icon.center(), scale, POWER_COLOURS[self.state])
        elif name == CONFIRM:
            tick = [(-9, 0.5), (-3, 6.5), (9, -6.5)]
            self._paint_strokes(painter, icon.center(), scale, POWER_COLOURS[ON], tick)
        elif name == EXIT:
            for stroke in ([(-7, -7), (7, 7)], [(-7, 7), (7, -7)]):
                self._paint_strokes(painter, icon.center(), scale, "#d80000", stroke)
        elif name in GLYPHS:
            font = QFont("Segoe MDL2 Assets")
            font.setPixelSize(round(21 * scale))
            painter.setFont(font)
            painter.setPen(QColor("#303030"))
            painter.drawText(icon, Qt.AlignmentFlag.AlignCenter, GLYPHS[name])
        else:
            self._paint_arrows(painter, name, icon.center(), scale)

        font = QFont("Segoe UI")
        font.setPixelSize(round(8 * scale))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#202020"))
        label = QRectF(rect.x(), rect.y() + 32 * scale, rect.width(), 13 * scale)
        painter.drawText(label, Qt.AlignmentFlag.AlignCenter, name)

    # The coloured icons are drawn, because the font's are too thin for the
    # colour to carry.

    @staticmethod
    def _bold_pen(colour: str) -> QPen:
        pen = QPen(QColor(colour), 4.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return pen

    @classmethod
    def _paint_strokes(cls, painter: QPainter, centre: QPointF, scale, colour, points) -> None:
        painter.save()
        painter.translate(centre)
        painter.scale(scale, scale)
        painter.setPen(cls._bold_pen(colour))
        painter.drawPolyline([QPointF(x, y) for x, y in points])
        painter.restore()

    @classmethod
    def _paint_power(cls, painter: QPainter, centre: QPointF, scale: float, colour: str) -> None:
        painter.save()
        painter.translate(centre)
        painter.scale(scale, scale)
        painter.setPen(cls._bold_pen(colour))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # Qt counts sixteenths of a degree, anticlockwise from three o'clock.
        painter.drawArc(QRectF(-9, -7.5, 18, 18), 135 * 16, 270 * 16)
        painter.drawLine(QPointF(0, -10), QPointF(0, -1))
        painter.restore()

    @staticmethod
    def _paint_arrows(painter: QPainter, name: str, centre: QPointF, scale: float) -> None:
        """The SmartNav's vocabulary: left points left, right right, dots drag."""
        painter.save()
        painter.translate(centre)
        painter.scale(scale, scale)
        painter.rotate({RIGHT: 180, RIGHT_DRAG: 180, MIDDLE: -90, MIDDLE_DRAG: -90}.get(name, 0))
        painter.setPen(QPen(QColor("#303030"), 1.6))
        painter.setBrush(QColor("white"))
        drag = name in (DRAG, RIGHT_DRAG, MIDDLE_DRAG)
        for x in {LEFT: (0,), DOUBLE: (4, -4)}.get(name, (-3,) if drag else (0,)):
            painter.drawPolygon(
                QPolygonF([QPointF(x - 6, 0), QPointF(x + 5, -9), QPointF(x + 5, 9)])
            )
        if drag:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#303030"))
            for x in (5, 8.5, 12):
                painter.drawEllipse(QPointF(x, 0), 1.2, 1.2)
        painter.restore()


class SetupDialog(QDialog):
    def __init__(self, settings: Settings, privileged: bool) -> None:
        super().__init__(None, Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle("AccessClick Setup")
        self.setMinimumWidth(380)

        self.click_time = Tuner("Click time", "click_seconds", 0.1, 2.0, 0.1, 1, " s")
        self.click_time.set_value(settings.click_seconds)
        self.threshold = Tuner("Movement threshold", "threshold", 2, 20, 1, 0, " px")
        self.threshold.set_value(settings.threshold)
        self.rearm = Tuner("Move away after a click", "rearm_distance", 10, 30, 1, 0, " px")
        self.rearm.set_value(settings.rearm_distance)
        self.size_box = QComboBox()
        self.size_box.addItems(SIZES)
        self.size_box.setCurrentText(settings.size)
        self.sound = QCheckBox("Click sound")
        self.sound.setChecked(settings.click_sound)
        self.confirm = QCheckBox("Require a second dwell, on CONFIRM, to turn on")
        self.confirm.setChecked(settings.confirm_open)
        self.extras = {name: QCheckBox(text) for name, text in EXTRA_TYPES.items()}
        extras = QVBoxLayout()
        extras.setSpacing(10)
        for name, box in self.extras.items():
            box.setChecked(name in settings.extra_types)
            extras.addWidget(box)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        for button in buttons.buttons():
            button.setMinimumSize(100, 40)

        form = QFormLayout()
        form.setVerticalSpacing(14)
        form.addRow("Toolbar size", self.size_box)
        form.addRow("Extra buttons", extras)
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        if not privileged:
            note = QLabel(
                "AccessClick is not running as administrator, so on-screen "
                "keyboards and some other windows will ignore its clicks."
            )
            note.setWordWrap(True)
            note.setStyleSheet("background: #ffe9b0; color: #302000; padding: 8px;")
            layout.addWidget(note)
        layout.addWidget(self.click_time)
        layout.addWidget(self.threshold)
        layout.addWidget(self.rearm)
        layout.addLayout(form)
        layout.addWidget(self.sound)
        layout.addWidget(self.confirm)
        layout.addWidget(buttons)

    def apply(self, settings: Settings) -> None:
        settings.click_seconds = round(self.click_time.value(), 1)
        settings.threshold = self.threshold.value()
        settings.rearm_distance = self.rearm.value()
        settings.size = self.size_box.currentText()
        settings.click_sound = self.sound.isChecked()
        settings.confirm_open = self.confirm.isChecked()
        settings.extra_types = [name for name, box in self.extras.items() if box.isChecked()]
