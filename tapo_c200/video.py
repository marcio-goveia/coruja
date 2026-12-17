"""Video display widget."""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .i18n import tr


# --------------------------------------------------------------------------- video widget
class VideoView(QWidget):
    clicked = Signal(float, float)  # normalized offset (-0.5..0.5) from the center
    double_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._img: QImage | None = None
        self.message = tr("No video")
        self.aim_enabled = True
        self.recording = False
        self.setMinimumSize(480, 270)
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)

    def set_image(self, img: QImage):
        self._img = img
        self.update()

    def _target_rect(self) -> QRectF:
        if not self._img:
            return QRectF(self.rect())
        iw, ih = self._img.width(), self._img.height()
        scale = min(self.width() / iw, self.height() / ih)
        w, h = iw * scale, ih * scale
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0b0d10"))
        if self._img:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            r = self._target_rect()
            p.drawImage(r, self._img)
            if self.aim_enabled and self.underMouse():
                c = r.center()
                p.setPen(QPen(QColor(255, 255, 255, 90), 1))
                p.drawLine(QPointF(c.x() - 12, c.y()), QPointF(c.x() + 12, c.y()))
                p.drawLine(QPointF(c.x(), c.y() - 12), QPointF(c.x(), c.y() + 12))
        else:
            p.setPen(QColor("#8a94a6"))
            p.setFont(QFont(self.font().family(), 12))
            p.drawText(self.rect(), Qt.AlignCenter, self.message)
        if self.recording:
            p.setBrush(QColor("#e5484d"))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(22, 22), 7, 7)
            p.setPen(QColor("white"))
            p.drawText(36, 27, "REC")
        p.end()

    def mousePressEvent(self, ev):
        if ev.button() != Qt.LeftButton or not self._img or not self.aim_enabled:
            return
        r = self._target_rect()
        pos = ev.position()
        if not r.contains(pos):
            return
        dx = (pos.x() - r.center().x()) / r.width()
        dy = (pos.y() - r.center().y()) / r.height()
        self.clicked.emit(dx, dy)

    def mouseDoubleClickEvent(self, _ev):
        self.double_clicked.emit()

    def enterEvent(self, _e):
        self.update()

    def leaveEvent(self, _e):
        self.update()
