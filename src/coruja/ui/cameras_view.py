"""The camera list on the left and the mosaic of all cameras."""

import math
import time
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFont, QFontMetrics, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from ..session import CameraSession
from .icons import icon
from .update_notice import UpdateNotice
from .video import VideoView

GREEN = "#46c37b"
ORANGE = "#f0883e"
RED = "#e5534b"
GREY = "#7d8492"
RECENT_ALERT_S = 120  # an alert is "current" for this long


@dataclass
class Status:
    text: str
    color: str
    alert: str = ""  # a current alert's title
    offline: bool = False


def camera_status(session: CameraSession, now: float | None = None) -> Status:
    now = time.time() if now is None else now
    if session.last_alert and now - session.last_alert[1] < RECENT_ALERT_S:
        title = session.last_alert[0]
        return Status(title, ORANGE, alert=title)
    if not session.cfg.has_stream_account:
        return Status(tr("Not set up"), GREY)
    if session.stream is None:
        if session.cfg.any_alert and not session.app_cfg.alerts_paused:
            return Status(tr("Watching for alerts"), GREY)
        return Status(tr("Video off"), GREY)
    if session.video_failed:
        return Status(tr("Disconnected, retrying"), RED, offline=True)
    if session.video_connected:
        return Status(tr("Connected"), GREEN)
    return Status(tr("Connecting…"), GREY)


class CameraButton(QPushButton):
    """One camera in the list: status dot, name, status and shortcut."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(48)
        self.name = ""
        self.status = Status("", GREY)
        self.shortcut_text = ""

    def show_camera(self, name: str, status: Status, shortcut: str) -> None:
        self.name, self.status, self.shortcut_text = name, status, shortcut
        self.setAccessibleName(f"{name}, {status.text}")
        self.setToolTip(f"{name} — {status.text}")
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(180, 48)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self.isChecked():
            painter.setPen(QColor("#3b6fd8"))
            painter.setBrush(QColor("#1f2a40"))
            painter.drawRoundedRect(rect, 8, 8)
        elif self.underMouse():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#1c2027"))
            painter.drawRoundedRect(rect, 8, 8)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self.status.color))
        painter.drawEllipse(QPointF(16, self.height() / 2), 4, 4)

        right = self.width() - 10
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, self.font().pointSizeF() - 1.5))
        if self.shortcut_text:
            painter.setFont(small)
            painter.setPen(QColor(GREY))
            width = QFontMetrics(small).horizontalAdvance(self.shortcut_text)
            painter.drawText(
                QRectF(right - width, 0, width, self.height()),
                Qt.AlignmentFlag.AlignVCenter,
                self.shortcut_text,
            )
            right -= width + 8
        text_width = right - 30
        bold = QFont(self.font())
        bold.setWeight(QFont.Weight.DemiBold)
        painter.setFont(bold)
        painter.setPen(QColor("#e6e9ef"))
        name = QFontMetrics(bold).elidedText(self.name, Qt.TextElideMode.ElideRight, int(text_width))
        painter.drawText(QRectF(30, 7, text_width, self.height() / 2 - 5), Qt.AlignmentFlag.AlignBottom, name)
        painter.setFont(small)
        painter.setPen(QColor(self.status.color if self.status.color != GREY else "#8a94a6"))
        status = QFontMetrics(small).elidedText(
            self.status.text, Qt.TextElideMode.ElideRight, int(text_width)
        )
        painter.drawText(
            QRectF(30, self.height() / 2 + 1, text_width, self.height() / 2 - 8),
            Qt.AlignmentFlag.AlignTop,
            status,
        )
        painter.end()


class CameraNav(QFrame):
    """Left column: "All cameras", one button per camera, "Add camera"."""

    grid_requested = Signal()
    camera_requested = Signal(str)
    add_requested = Signal()
    edit_requested = Signal(str)
    remove_requested = Signal(str)
    manage_requested = Signal()
    settings_requested = Signal()

    WIDTH = 212

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("nav")
        self.setFixedWidth(self.WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(4)

        self.grid_button = QPushButton(tr("All cameras"))
        self.grid_button.setObjectName("navgrid")
        self.grid_button.setCheckable(True)
        self.grid_button.setIcon(icon("grid"))
        self.grid_button.setToolTip(tr("Mosaic of all cameras (Ctrl+0)"))
        self.grid_button.clicked.connect(self.grid_requested.emit)
        layout.addWidget(self.grid_button)
        self.separator = QFrame()
        self.separator.setObjectName("navsep")
        self.separator.setFixedHeight(1)
        layout.addWidget(self.separator)

        self._list = QVBoxLayout()
        self._list.setSpacing(2)
        layout.addLayout(self._list)
        layout.addStretch()

        self.overload = QLabel(
            tr(
                "Your computer is struggling with this many cameras. Turn off alerts "
                "on some cameras, or remove some."
            )
        )
        self.overload.setObjectName("overload")
        self.overload.setWordWrap(True)
        self.overload.hide()
        layout.addWidget(self.overload)
        self.update_notice = UpdateNotice()
        layout.addWidget(self.update_notice)

        add = QPushButton(tr("Add camera"))
        add.setObjectName("navadd")
        add.setIcon(icon("add"))
        add.clicked.connect(self.add_requested.emit)
        layout.addWidget(add)
        manage = QPushButton(tr("Manage cameras"))
        manage.setObjectName("navadd")
        manage.clicked.connect(self.manage_requested.emit)
        layout.addWidget(manage)
        line = QFrame()
        line.setObjectName("navsep")
        line.setFixedHeight(1)
        layout.addWidget(line)
        self.settings_button = QPushButton(tr("Settings"))
        self.settings_button.setObjectName("navsettings")
        self.settings_button.setIcon(icon("settings"))
        self.settings_button.clicked.connect(self.settings_requested.emit)
        layout.addWidget(self.settings_button)
        self.buttons: dict[str, CameraButton] = {}

    def set_cameras(self, sessions: list[CameraSession]) -> None:
        for button in self.buttons.values():
            self._list.removeWidget(button)
            button.deleteLater()
        self.buttons = {}
        for index, session in enumerate(sessions):
            button = CameraButton(self)
            camera_id = session.id
            button.clicked.connect(lambda _checked=False, cid=camera_id: self.camera_requested.emit(cid))
            button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            button.customContextMenuRequested.connect(
                lambda _pos, cid=camera_id, b=button: self._menu(cid, b)
            )
            self._list.addWidget(button)
            self.buttons[camera_id] = button
            self.update_camera(session, index)
        several = len(sessions) > 1
        self.grid_button.setVisible(several)
        self.separator.setVisible(several)

    def update_camera(self, session: CameraSession, index: int) -> None:
        button = self.buttons.get(session.id)
        if button:
            shortcut = f"Ctrl+{index + 1}" if index < 9 else ""
            button.show_camera(session.name, camera_status(session), shortcut)

    def set_current(self, grid: bool, camera_id: str | None) -> None:
        self.grid_button.setChecked(grid)
        for cid, button in self.buttons.items():
            button.setChecked(not grid and cid == camera_id)

    def set_overloaded(self, overloaded: bool) -> None:
        self.overload.setVisible(overloaded)

    def _menu(self, camera_id: str, button: QWidget) -> None:
        menu = QMenu(self)
        edit = QAction(tr("Edit camera…"), menu)
        edit.triggered.connect(lambda: self.edit_requested.emit(camera_id))
        remove = QAction(tr("Remove camera"), menu)
        remove.triggered.connect(lambda: self.remove_requested.emit(camera_id))
        menu.addAction(edit)
        menu.addAction(remove)
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))


class CameraTile(VideoView):
    """A camera in the mosaic: its video with name, status and alert drawn on top."""

    activated = Signal(str)

    def __init__(self, camera_id: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.camera_id = camera_id
        self.aim_enabled = False
        self.name = ""
        self.status = Status("", GREY)
        self.has_sound = False
        self.setMinimumSize(160, 90)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def show_camera(self, name: str, status: Status, has_sound: bool) -> None:
        self.name, self.status, self.has_sound = name, status, has_sound
        self.setAccessibleName(f"{name}, {status.text}")
        if self.image is None:
            self.show_message(status.text)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.image is not None and self.status.offline:
            painter.fillRect(self.rect(), QColor(12, 14, 18, 190))
            painter.setPen(QColor("#c3c8d2"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.status.text)
        if self.status.alert:
            painter.setPen(QColor(ORANGE))
            pen = painter.pen()
            pen.setWidth(3)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5))
            self._chip(painter, self.status.alert, QColor(ORANGE), QColor("#1a1208"), right=True)
        self._chip(painter, self.name, QColor(10, 12, 16, 185), QColor("#e6e9ef"), dot=self.status.color)
        if self.has_sound:
            icon("sound-on").paint(painter, self.width() - 34, self.height() - 34, 24, 24)
        painter.end()

    def _chip(
        self,
        painter: QPainter,
        text: str,
        background: QColor,
        foreground: QColor,
        right: bool = False,
        dot: str = "",
    ) -> None:
        font = QFont(self.font())
        font.setWeight(QFont.Weight.DemiBold)
        metrics = QFontMetrics(font)
        pad, dot_space = 8, (14 if dot else 0)
        # +2: the advance is fractional, and an exact fit would be elided after rounding down.
        width = min(self.width() - 20, metrics.horizontalAdvance(text) + 2 + 2 * pad + dot_space)
        height = metrics.height() + 8
        x = self.width() - width - 10 if right else 10
        y = 10 if right else self.height() - height - 10
        rect = QRectF(x, y, width, height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(rect, 6, 6)
        if dot:
            painter.setBrush(QColor(dot))
            painter.drawEllipse(QPointF(x + pad + 3, y + height / 2), 4, 4)
        painter.setFont(font)
        painter.setPen(foreground)
        text_rect = rect.adjusted(pad + dot_space, 0, -pad, 0)
        elided = metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(text_rect.width()))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter, elided)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit(self.camera_id)

    def mouseDoubleClickEvent(self, _event: QMouseEvent) -> None:
        pass


def grid_shape(count: int) -> tuple[int, int]:
    """(columns, rows) for a mosaic of `count` cameras: as square as possible, wider than tall."""
    if count <= 0:
        return 1, 1
    columns = math.ceil(math.sqrt(count))
    rows = math.ceil(count / columns)
    return columns, rows


class MosaicView(QWidget):
    camera_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(12, 12, 12, 12)
        self._grid.setSpacing(8)
        self.tiles: dict[str, CameraTile] = {}

    def set_cameras(self, sessions: list[CameraSession]) -> None:
        old = self.tiles
        self.tiles = {}
        for tile in old.values():
            self._grid.removeWidget(tile)
        columns, rows = grid_shape(len(sessions))
        for index, session in enumerate(sessions):
            existing = old.pop(session.id, None)
            tile = existing if existing is not None else self._new_tile(session.id)
            self._grid.addWidget(tile, index // columns, index % columns)
            self.tiles[session.id] = tile
        for tile in old.values():
            tile.deleteLater()
        for column in range(self._grid.columnCount()):
            self._grid.setColumnStretch(column, 1 if column < columns else 0)
        for row in range(self._grid.rowCount()):
            self._grid.setRowStretch(row, 1 if row < rows else 0)

    def _new_tile(self, camera_id: str) -> CameraTile:
        tile = CameraTile(camera_id, self)
        tile.activated.connect(self.camera_requested)
        return tile
