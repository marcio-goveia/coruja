"""Video display widget with click-to-aim."""

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QEnterEvent, QFont, QImage, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from ..i18n import tr


class VideoView(QWidget):
    clicked = Signal(float, float)  # normalized offset (-0.5..0.5) from the image center
    double_clicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._image: QImage | None = None
        self._message = tr("No video")
        self._recording = False
        self.aim_enabled = True
        self.setMinimumSize(480, 270)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)

    @property
    def image(self) -> QImage | None:
        return self._image

    def set_image(self, image: QImage | None) -> None:
        self._image = image
        self.update()

    def show_message(self, text: str) -> None:
        """Text shown while there is no image."""
        self._message = text
        self.update()

    def set_recording(self, recording: bool) -> None:
        self._recording = recording
        self.update()

    def _target_rect(self) -> QRectF:
        """Where the image is drawn: scaled to fit, centered, aspect ratio kept."""
        if not self._image:
            return QRectF(self.rect())
        image_w, image_h = self._image.width(), self._image.height()
        scale = min(self.width() / image_w, self.height() / image_h)
        width, height = image_w * scale, image_h * scale
        return QRectF((self.width() - width) / 2, (self.height() - height) / 2, width, height)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0b0d10"))
        if self._image:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            target = self._target_rect()
            painter.drawImage(target, self._image)
            if self.aim_enabled and self.underMouse():
                center = target.center()
                painter.setPen(QPen(QColor(255, 255, 255, 90), 1))
                painter.drawLine(QPointF(center.x() - 12, center.y()), QPointF(center.x() + 12, center.y()))
                painter.drawLine(QPointF(center.x(), center.y() - 12), QPointF(center.x(), center.y() + 12))
        else:
            painter.setPen(QColor("#8a94a6"))
            painter.setFont(QFont(self.font().family(), 12))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._message)
        if self._recording:
            painter.setBrush(QColor("#e5484d"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(22, 22), 7, 7)
            painter.setPen(QColor("white"))
            painter.drawText(36, 27, "REC")
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or not self._image or not self.aim_enabled:
            return
        target = self._target_rect()
        pos = event.position()
        if not target.contains(pos):
            return
        dx = (pos.x() - target.center().x()) / target.width()
        dy = (pos.y() - target.center().y()) / target.height()
        self.clicked.emit(dx, dy)

    def mouseDoubleClickEvent(self, _event: QMouseEvent) -> None:
        self.double_clicked.emit()

    def enterEvent(self, _event: QEnterEvent) -> None:
        self.update()

    def leaveEvent(self, _event: QEvent) -> None:
        self.update()
