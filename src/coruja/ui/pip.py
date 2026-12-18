"""Picture-in-Picture window: frameless, always-on-top floating video."""

import logging
from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QHideEvent,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMenu, QPushButton, QToolButton, QWidget

from ..i18n import tr
from .icons import icon
from .video import VideoView

log = logging.getLogger(__name__)

IDLE_HIDE_MS = 3000
LEAVE_HIDE_MS = 120
MIN_WIDTH = 200
MAX_WIDTH = 1600
BUTTON_SIZE = 30  # every overlay button: same fixed size, so icons stay centered
ICON_SIZE = 16
ALERT_SHOWN_MS = 120_000


def _uses_native_wayland() -> bool:
    return QApplication.platformName().startswith("wayland")


class PipView(VideoView):
    """VideoView that drags the window instead of aiming the camera."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.aim_enabled = False
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setMinimumSize(160, 90)

    # Mouse events are handled by PipWindow (drag); let them propagate.
    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.ignore()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        event.ignore()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.ignore()


class ResizeGrip(QWidget):
    """Bottom-right resize handle.

    Implemented by hand instead of QSizeGrip: QSizeGrip uses the window manager's
    system resize, after which (under XWayland) Qt never sees the button release
    and keeps thinking the mouse button is pressed.
    """

    def __init__(self, window: QWidget):
        super().__init__(window)
        self._window = window
        self.press_pos: QPoint | None = None
        self._start_width = 0
        self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        self.setFixedSize(18, 18)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setPen(QColor(255, 255, 255, 170))
        for offset in (5, 9, 13):
            painter.drawLine(self.width() - 2, offset, offset, self.height() - 2)
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.press_pos = event.globalPosition().toPoint()
            self._start_width = self._window.width()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.press_pos is None:
            event.ignore()
            return
        delta = event.globalPosition().toPoint() - self.press_pos
        width = max(MIN_WIDTH, min(MAX_WIDTH, self._start_width + delta.x()))
        self._window.resize(width, int(width * 9 / 16))
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self.press_pos = None
        event.accept()


class PipWindow(QWidget):
    restore_requested = Signal()
    closed = Signal()
    move_requested = Signal(int, int)  # dx, dy in -1/0/1
    audio_toggle_requested = Signal()
    camera_selected = Signal(str)  # camera id

    def __init__(self, parent: QWidget | None = None):
        super().__init__(
            parent,
            Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setWindowTitle("Coruja — PiP")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setStyleSheet("""
            QToolButton { background: rgba(10,12,16,170); border: none; padding: 0;
                          border-radius: 15px; }
            QToolButton:hover { background: rgba(59,111,216,220); }
            QPushButton#pipcamera { background: rgba(59,111,216,215); color: white; border: none;
                                    border-radius: 15px; padding: 0 10px 0 12px; font-weight: 600; }
            QPushButton#pipalert { background: #f0883e; color: #1a1208; border: none;
                                   border-radius: 14px; padding: 0 12px; font-weight: 600; }
        """)

        self.view = PipView(self)
        self.view.double_clicked.connect(self.restore_requested)

        # Top bar: back to main window / close
        self.top_bar = QWidget(self)
        top_layout = QHBoxLayout(self.top_bar)
        top_layout.setContentsMargins(6, 6, 6, 0)
        self.audio_button = self._tool_button(
            "sound-on", tr("Sound on/off (Ctrl+M)"), self.audio_toggle_requested.emit
        )
        top_layout.addWidget(self.audio_button)
        self.camera_button = QPushButton(self.top_bar)
        self.camera_button.setObjectName("pipcamera")
        self.camera_button.setFixedHeight(BUTTON_SIZE)
        self.camera_button.setIcon(icon("chevron-down"))
        self.camera_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # chevron after the name
        self.camera_button.setToolTip(tr("Switch camera"))
        self.camera_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.camera_button.clicked.connect(self._show_camera_menu)
        self.camera_button.hide()
        top_layout.addWidget(self.camera_button)
        top_layout.addStretch()
        top_layout.addWidget(
            self._tool_button(
                "restore", tr("Back to the main window (double click)"), self.restore_requested.emit
            )
        )
        top_layout.addWidget(self._tool_button("close", tr("Close PiP"), self.close))

        # Edge arrows that move the camera
        self.arrows: dict[str, QToolButton] = {}
        for key, dx, dy in (
            ("left", -1, 0),
            ("right", 1, 0),
            ("up", 0, 1),
            ("down", 0, -1),
        ):
            button = self._tool_button(
                key, tr("Move camera"), lambda _=False, dx=dx, dy=dy: self.move_requested.emit(dx, dy)
            )
            button.setAutoRepeat(True)
            button.setAutoRepeatDelay(450)
            button.setAutoRepeatInterval(350)
            self.arrows[key] = button

        self.grip = ResizeGrip(self)

        # Alert on another camera: stays visible with the overlay hidden; click to switch.
        self.alert_button = QPushButton(self)
        self.alert_button.setObjectName("pipalert")
        self.alert_button.setFixedHeight(28)
        self.alert_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.alert_button.clicked.connect(self._on_alert_clicked)
        self.alert_button.hide()
        self._alert_camera: str | None = None
        self._alert_timer = _single_shot_timer(self, ALERT_SHOWN_MS, self.clear_alert)
        self._cameras: list[tuple[str, str]] = []  # (id, name)
        self._overlay_widgets = [self.top_bar, self.grip, *self.arrows.values()]
        self._overlay_visible = True
        self._hide_overlay()

        # Manual drag state (see ResizeGrip for why startSystemMove is avoided on X11)
        self._drag_offset: QPoint | None = None

        # Overlay visibility: shown on enter / real mouse motion; hidden after
        # IDLE_HIDE_MS without motion, and right after the cursor leaves the window.
        self._idle_timer = _single_shot_timer(self, IDLE_HIDE_MS, self._on_idle)
        self._leave_timer = _single_shot_timer(self, LEAVE_HIDE_MS, self._hide_overlay)
        self._last_cursor_pos: QPoint | None = None
        watched = (
            self,
            self.view,
            self.top_bar,
            self.grip,
            *self.arrows.values(),
            *self.top_bar.findChildren(QToolButton),
            self.camera_button,
            self.alert_button,
        )
        for widget in watched:
            widget.setMouseTracking(True)
            widget.installEventFilter(self)

        self.resize(480, 270)

    def _tool_button(self, icon_name: str, tooltip: str, slot: Callable[..., object]) -> QToolButton:
        button = QToolButton(self)
        button.setIcon(icon(icon_name))
        button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        button.setFixedSize(BUTTON_SIZE, BUTTON_SIZE)
        button.setToolTip(tooltip)
        button.clicked.connect(slot)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    def set_audio_state(self, enabled: bool) -> None:
        self.audio_button.setIcon(icon("sound-on" if enabled else "sound-off"))

    def set_cameras(self, cameras: list[tuple[str, str]], current_id: str | None) -> None:
        """The cameras to switch between, as (id, name), and the one shown."""
        self._cameras = cameras
        name = next((n for cid, n in cameras if cid == current_id), "")
        self.camera_button.setText(name)
        self.camera_button.setVisible(len(cameras) > 1)
        if current_id == self._alert_camera:
            self.clear_alert()

    def _show_camera_menu(self) -> None:
        menu = QMenu(self)
        for camera_id, name in self._cameras:
            action = menu.addAction(name)
            action.triggered.connect(lambda _checked=False, cid=camera_id: self.camera_selected.emit(cid))
        menu.exec(self.camera_button.mapToGlobal(self.camera_button.rect().bottomLeft()))

    def show_alert(self, camera_id: str, text: str) -> None:
        """An alert on a camera that is not shown."""
        self._alert_camera = camera_id
        self.alert_button.setText(tr("{alert} · show", alert=text))
        self.alert_button.adjustSize()
        self.alert_button.show()
        self.alert_button.raise_()
        self._place_alert()
        self._alert_timer.start()

    def clear_alert(self) -> None:
        self._alert_camera = None
        self.alert_button.hide()

    def _on_alert_clicked(self) -> None:
        if self._alert_camera:
            self.camera_selected.emit(self._alert_camera)
        self.clear_alert()

    def _place_alert(self) -> None:
        button = self.alert_button
        button.move(self.width() - button.width() - 28, self.height() - button.height() - 10)

    def set_image(self, image: QImage) -> None:
        if self.isVisible():
            self.view.set_image(image)

    # ---------- overlay
    def _show_overlay(self) -> None:
        if self._overlay_visible:
            return
        log.debug("show overlay")
        self._overlay_visible = True
        for widget in self._overlay_widgets:
            widget.show()
            widget.raise_()

    def _hide_overlay(self) -> None:
        if not self._overlay_visible:
            return
        log.debug("hide overlay")
        self._overlay_visible = False
        for widget in self._overlay_widgets:
            widget.hide()

    def _on_activity(self) -> None:
        self._leave_timer.stop()
        self._show_overlay()
        self._idle_timer.start()

    def _is_interacting(self) -> bool:
        """True while the user holds an arrow, drags or resizes the window."""
        return (
            any(b.isDown() for b in self.arrows.values())
            or self._drag_offset is not None
            or self.grip.press_pos is not None
        )

    def _on_idle(self) -> None:
        if self._is_interacting():
            self._idle_timer.start()
            return
        self._hide_overlay()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        event_type = event.type()
        if event_type == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
            # Only real cursor motion counts: showing/hiding widgets under a still
            # cursor makes Qt send synthetic move/enter events.
            pos = event.globalPosition().toPoint()
            if pos != self._last_cursor_pos:
                self._last_cursor_pos = pos
                self._on_activity()
        elif event_type == QEvent.Type.MouseButtonPress or (
            event_type == QEvent.Type.Enter and watched is self
        ):
            log.debug("activity: %s", event_type.name)
            self._on_activity()
        elif event_type == QEvent.Type.Leave and watched is self:
            log.debug("leave")
            if not self._is_interacting():
                self._idle_timer.stop()
                self._leave_timer.start()
        return False

    def hideEvent(self, event: QHideEvent) -> None:
        self._idle_timer.stop()
        self._leave_timer.stop()
        self._hide_overlay()
        super().hideEvent(event)

    # ---------- drag to move
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if _uses_native_wayland() and self.windowHandle():
            # Native Wayland clients cannot position their own windows.
            self.windowHandle().startSystemMove()
            return
        self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        self.view.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._drag_offset = None
        self.view.setCursor(Qt.CursorShape.OpenHandCursor)

    # ---------- layout / sizing
    def resizeEvent(self, _event: QResizeEvent) -> None:
        width, height = self.width(), self.height()
        self.view.setGeometry(0, 0, width, height)
        self.top_bar.setGeometry(0, 0, width, 40)
        size = BUTTON_SIZE
        self.arrows["left"].setGeometry(6, (height - size) // 2, size, size)
        self.arrows["right"].setGeometry(width - size - 6, (height - size) // 2, size, size)
        self.arrows["up"].setGeometry((width - size) // 2, 42, size, size)
        self.arrows["down"].setGeometry((width - size) // 2, height - size - 6, size, size)
        self.grip.move(width - self.grip.width(), height - self.grip.height())
        self._place_alert()

    def wheelEvent(self, event: QWheelEvent) -> None:
        # Mouse wheel resizes, keeping 16:9 and the window center.
        factor = 1.1 if event.angleDelta().y() > 0 else 1 / 1.1
        new_width = max(MIN_WIDTH, min(MAX_WIDTH, int(self.width() * factor)))
        rect = QRect(0, 0, new_width, int(new_width * 9 / 16))
        rect.moveCenter(self.geometry().center())
        self.setGeometry(rect)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        moves = {
            Qt.Key.Key_Left: (-1, 0),
            Qt.Key.Key_Right: (1, 0),
            Qt.Key.Key_Up: (0, 1),
            Qt.Key.Key_Down: (0, -1),
        }
        key = Qt.Key(event.key())
        if key in moves:
            self.move_requested.emit(*moves[key])
        elif key == Qt.Key.Key_Escape:
            self.close()
        elif key == Qt.Key.Key_M:
            self.audio_toggle_requested.emit()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.closed.emit()
        super().closeEvent(event)


def _single_shot_timer(parent: QObject, interval_ms: int, slot: Callable[[], None]) -> QTimer:
    timer = QTimer(parent)
    timer.setSingleShot(True)
    timer.setInterval(interval_ms)
    timer.timeout.connect(slot)
    return timer
