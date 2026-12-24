"""Draw AccessClick's icon: a mouse, and the clock that clicks it.

    python tools/make_click_icon.py assets/accessclick.ico

The drawing is the source, so change it here and run it again.
"""

from __future__ import annotations

import sys
from pathlib import Path

from make_icon import SIZES, build_ico
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication

OUTLINE = QColor("#26323c")
BLUE = QColor("#1668c7")


def draw(size: int) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 32, size / 32)
    small = size < 32

    # The mouse. A dark outline round a white body shows on either taskbar.
    line = 2.0 if small else 1.5
    body = QPainterPath()
    body.addRoundedRect(QRectF(3, 1.5, 19, 28.5), 9.5, 9.5)
    p.setPen(QPen(OUTLINE, line))
    p.setBrush(QColor("white"))
    p.drawPath(body)
    p.drawLine(QPointF(3.5, 12.5), QPointF(21.5, 12.5))
    p.drawLine(QPointF(12.5, 2), QPointF(12.5, 12.5))
    if not small:
        p.setBrush(QColor("#b9c4cd"))
        p.drawRoundedRect(QRectF(10.7, 4.5, 3.6, 6), 1.8, 1.8)

    # The clock.
    centre, radius = QPointF(22, 22), 9.2
    p.setPen(QPen(QColor("white"), 1.6))
    p.setBrush(BLUE)
    p.drawEllipse(centre, radius, radius)
    hands = QPen(QColor("white"), 2.6 if small else 2.0)
    hands.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(hands)
    p.drawLine(centre, centre + QPointF(0, -5.4))
    p.drawLine(centre, centre + QPointF(4.2, 1.8))
    p.end()
    return pixmap


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "assets/accessclick.ico")
    QApplication([])
    out.write_bytes(build_ico(SIZES, draw))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
