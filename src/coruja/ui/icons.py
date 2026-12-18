"""Flat vector icons drawn with QPainter.

Text glyphs (⤢, ✕, ▲, 🔊…) come from fallback fonts whose metrics differ on every system:
on Windows they sit off-center in round buttons, and 🔊 is a color emoji that does not
match the rest. These icons are paths on a 24×24 grid, drawn at whatever size and
device pixel ratio Qt asks for, so they stay centered and sharp everywhere.
"""

import math
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QIconEngine,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)

GRID = 24.0
STROKE = 2.2

Draw = Callable[[QPainter], None]


def _stroke(painter: QPainter, path: QPainterPath) -> None:
    painter.strokePath(path, painter.pen())


def _fill(painter: QPainter, path: QPainterPath) -> None:
    painter.fillPath(path, painter.brush())


def _polygon(*points: tuple[float, float]) -> QPainterPath:
    path = QPainterPath(QPointF(*points[0]))
    for point in points[1:]:
        path.lineTo(QPointF(*point))
    path.closeSubpath()
    return path


def _lines(*segments: tuple[tuple[float, float], ...]) -> QPainterPath:
    path = QPainterPath()
    for points in segments:
        path.moveTo(QPointF(*points[0]))
        for point in points[1:]:
            path.lineTo(QPointF(*point))
    return path


def _speaker(painter: QPainter) -> None:
    _fill(painter, _polygon((3, 9), (7, 9), (12, 4.5), (12, 19.5), (7, 15), (3, 15)))


def _sound_on(painter: QPainter) -> None:
    _speaker(painter)
    waves = QPainterPath()
    for radius in (3.5, 7.0):
        rect = QRectF(12 - radius, 12 - radius, 2 * radius, 2 * radius)
        waves.arcMoveTo(rect, -50)
        waves.arcTo(rect, -50, 100)
    _stroke(painter, waves)


def _sound_off(painter: QPainter) -> None:
    _speaker(painter)
    _stroke(painter, _lines(((15.5, 9), (21.5, 15)), ((21.5, 9), (15.5, 15))))


def _close(painter: QPainter) -> None:
    _stroke(painter, _lines(((6, 6), (18, 18)), ((18, 6), (6, 18))))


def _restore(painter: QPainter) -> None:
    # Two diagonal arrows pointing to opposite corners ("expand", like ⤢).
    _stroke(
        painter,
        _lines(
            ((13.5, 5), (19, 5), (19, 10.5)),
            ((19, 5), (13, 11)),
            ((10.5, 19), (5, 19), (5, 13.5)),
            ((5, 19), (11, 13)),
        ),
    )


def _grid(painter: QPainter) -> None:
    for x, y in ((4, 4), (13, 4), (4, 13), (13, 13)):
        path = QPainterPath()
        path.addRoundedRect(QRectF(x, y, 7, 7), 1.5, 1.5)
        _stroke(painter, path)


def _add(painter: QPainter) -> None:
    _stroke(painter, _lines(((12, 5), (12, 19)), ((5, 12), (19, 12))))


def _chevron_down(painter: QPainter) -> None:
    _stroke(painter, _lines(((7, 10), (12, 15), (17, 10))))


def _photo(painter: QPainter) -> None:
    body = QPainterPath()
    body.addRoundedRect(QRectF(3, 7, 18, 12.5), 2.5, 2.5)
    _stroke(painter, body)
    _stroke(painter, _lines(((8.5, 7), (10, 4.5), (14, 4.5), (15.5, 7))))
    lens = QPainterPath()
    lens.addEllipse(QPointF(12, 13.2), 3.2, 3.2)
    _stroke(painter, lens)


def _record(painter: QPainter) -> None:
    dot = QPainterPath()
    dot.addEllipse(QPointF(12, 12), 7, 7)
    _fill(painter, dot)


def _stop(painter: QPainter) -> None:
    square = QPainterPath()
    square.addRoundedRect(QRectF(6, 6, 12, 12), 2, 2)
    _fill(painter, square)


def _pip(painter: QPainter) -> None:
    screen = QPainterPath()
    screen.addRoundedRect(QRectF(3, 5, 18, 14), 2.5, 2.5)
    _stroke(painter, screen)
    window = QPainterPath()
    window.addRoundedRect(QRectF(11.5, 11.5, 7, 5), 1, 1)
    _fill(painter, window)


def _fullscreen(painter: QPainter) -> None:
    _stroke(
        painter,
        _lines(
            ((4.5, 9), (4.5, 4.5), (9, 4.5)),
            ((15, 4.5), (19.5, 4.5), (19.5, 9)),
            ((19.5, 15), (19.5, 19.5), (15, 19.5)),
            ((9, 19.5), (4.5, 19.5), (4.5, 15)),
        ),
    )


def _more(painter: QPainter) -> None:
    for y in (5.5, 12, 18.5):
        dot = QPainterPath()
        dot.addEllipse(QPointF(12, y), 2, 2)
        _fill(painter, dot)


def _settings(painter: QPainter) -> None:
    # A gear: a ring with eight teeth.
    ring = QPainterPath()
    ring.addEllipse(QPointF(12, 12), 5.5, 5.5)
    _stroke(painter, ring)
    for step in range(8):
        angle = math.radians(45 * step)
        x, y = math.cos(angle), math.sin(angle)
        _stroke(painter, _lines(((12 + 7 * x, 12 + 7 * y), (12 + 9 * x, 12 + 9 * y))))


def _arrow(points: tuple[tuple[float, float], ...]) -> Draw:
    return lambda painter: _fill(painter, _polygon(*points))


ICONS: dict[str, Draw] = {
    "sound-on": _sound_on,
    "sound-off": _sound_off,
    "close": _close,
    "restore": _restore,
    "grid": _grid,
    "add": _add,
    "chevron-down": _chevron_down,
    "photo": _photo,
    "record": _record,
    "stop": _stop,
    "pip": _pip,
    "fullscreen": _fullscreen,
    "more": _more,
    "settings": _settings,
    "left": _arrow(((16.5, 4.5), (16.5, 19.5), (6.5, 12))),
    "right": _arrow(((7.5, 4.5), (7.5, 19.5), (17.5, 12))),
    "up": _arrow(((4.5, 16.5), (19.5, 16.5), (12, 6.5))),
    "down": _arrow(((4.5, 7.5), (19.5, 7.5), (12, 17.5))),
}


class _PathIconEngine(QIconEngine):
    def __init__(self, draw: Draw, color: QColor):
        super().__init__()
        self._draw = draw
        self._color = QColor(color)

    def paint(self, painter: QPainter, rect: QRect, mode: QIcon.Mode, _state: QIcon.State) -> None:
        color = QColor(self._color)
        if mode == QIcon.Mode.Disabled:
            color.setAlphaF(color.alphaF() * 0.4)
        side = min(rect.width(), rect.height())
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(rect.x() + (rect.width() - side) / 2, rect.y() + (rect.height() - side) / 2)
        painter.scale(side / GRID, side / GRID)
        pen = QPen(color, STROKE)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(QBrush(color))
        self._draw(painter)
        painter.restore()

    def pixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State) -> QPixmap:
        return self.scaledPixmap(size, mode, state, 1.0)

    def scaledPixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State, scale: float) -> QPixmap:
        pixmap = QPixmap(size * scale)
        pixmap.setDevicePixelRatio(scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        self.paint(painter, QRect(0, 0, size.width(), size.height()), mode, state)
        painter.end()
        return pixmap

    def clone(self) -> QIconEngine:
        return _PathIconEngine(self._draw, self._color)


def icon(name: str, color: QColor | Qt.GlobalColor | str = Qt.GlobalColor.white) -> QIcon:
    """A flat icon by name (see ICONS), in one color."""
    return QIcon(_PathIconEngine(ICONS[name], QColor(color)))
