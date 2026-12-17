"""Picture-in-Picture window: frameless, always-on-top floating video."""

import os

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QHBoxLayout, QToolButton, QWidget

from .i18n import tr
from .video import VideoView

DEBUG = os.environ.get("TAPO_DEBUG_PIP") == "1"
IDLE_HIDE_MS = 3000
MIN_WIDTH = 200
MAX_WIDTH = 1600


def _debug(*args):
    if DEBUG:
        print("[pip]", *args, flush=True)


def _uses_native_wayland() -> bool:
    return QApplication.platformName().startswith("wayland")


class PipView(VideoView):
    """VideoView that drags the window instead of aiming the camera."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.aim_enabled = False
        self.setCursor(Qt.OpenHandCursor)
        self.setMinimumSize(160, 90)

    # Mouse events are handled by PipWindow (drag); let them propagate.
    def mousePressEvent(self, ev):
        ev.ignore()

    def mouseMoveEvent(self, ev):
        ev.ignore()

    def mouseReleaseEvent(self, ev):
        ev.ignore()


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
        self.setCursor(Qt.SizeFDiagCursor)
        self.setFixedSize(18, 18)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setPen(QColor(255, 255, 255, 170))
        for i in (5, 9, 13):
            p.drawLine(self.width() - 2, i, i, self.height() - 2)
        p.end()

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.press_pos = ev.globalPosition().toPoint()
            self._start_width = self._window.width()
            ev.accept()

    def mouseMoveEvent(self, ev):
        if self.press_pos is None:
            ev.ignore()
            return
        delta = ev.globalPosition().toPoint() - self.press_pos
        width = max(MIN_WIDTH, min(MAX_WIDTH, self._start_width + delta.x()))
        self._window.resize(width, int(width * 9 / 16))
        ev.accept()

    def mouseReleaseEvent(self, ev):
        self.press_pos = None
        ev.accept()


class PipWindow(QWidget):
    restore_requested = Signal()
    closed = Signal()
    move_requested = Signal(int, int)  # dx, dy in -1/0/1
    audio_toggle_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("Tapo C200 — PiP")
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setStyleSheet("""
            QToolButton { background: rgba(10,12,16,170); color: white; border: none;
                          border-radius: 14px; font-size: 13pt; min-width: 28px; min-height: 28px; }
            QToolButton:hover { background: rgba(59,111,216,220); }
        """)

        self.view = PipView(self)
        self.view.double_clicked.connect(self.restore_requested)

        # Top bar: back to main window / close
        self.top_bar = QWidget(self)
        top_layout = QHBoxLayout(self.top_bar)
        top_layout.setContentsMargins(6, 6, 6, 0)
        self.audio_button = self._tool_button(
            "🔊", tr("Sound on/off (Ctrl+M)"), self.audio_toggle_requested.emit)
        top_layout.addWidget(self.audio_button)
        top_layout.addStretch()
        top_layout.addWidget(self._tool_button(
            "⤢", tr("Back to the main window (double click)"), self.restore_requested.emit))
        top_layout.addWidget(self._tool_button("✕", tr("Close PiP"), self.close))

        # Edge arrows that move the camera
        self.arrows: dict[str, QToolButton] = {}
        for key, text, dx, dy in (("left", "◀", -1, 0), ("right", "▶", 1, 0),
                                  ("up", "▲", 0, 1), ("down", "▼", 0, -1)):
            button = self._tool_button(
                text, tr("Move camera"),
                lambda _=False, dx=dx, dy=dy: self.move_requested.emit(dx, dy))
            button.setAutoRepeat(True)
            button.setAutoRepeatDelay(450)
            button.setAutoRepeatInterval(350)
            self.arrows[key] = button

        self.grip = ResizeGrip(self)
        self._overlay_widgets = [self.top_bar, self.grip, *self.arrows.values()]
        self._overlay_visible = True
        self._hide_overlay()

        # Manual drag state (see ResizeGrip for why startSystemMove is avoided on X11)
        self._drag_offset: QPoint | None = None

        # Overlay visibility: shown on enter / real mouse motion; hidden after
        # IDLE_HIDE_MS without motion, and right after the cursor leaves the window.
        self._idle_timer = QTimer(self, singleShot=True, interval=IDLE_HIDE_MS,
                                  timeout=self._on_idle)
        self._leave_timer = QTimer(self, singleShot=True, interval=120,
                                   timeout=self._hide_overlay)
        self._last_cursor_pos: QPoint | None = None
        watched = (self, self.view, self.top_bar, self.grip, *self.arrows.values(),
                   *self.top_bar.findChildren(QToolButton))
        for widget in watched:
            widget.setMouseTracking(True)
            widget.installEventFilter(self)

        self.resize(480, 270)

    def _tool_button(self, text, tooltip, slot):
        button = QToolButton(self)
        button.setText(text)
        button.setToolTip(tooltip)
        button.clicked.connect(slot)
        button.setCursor(Qt.PointingHandCursor)
        return button

    def set_audio_state(self, enabled: bool):
        self.audio_button.setText("🔊" if enabled else "🔇")

    def set_image(self, image):
        if self.isVisible():
            self.view.set_image(image)

    # ---------- overlay
    def _show_overlay(self):
        if self._overlay_visible:
            return
        _debug("show overlay")
        self._overlay_visible = True
        for widget in self._overlay_widgets:
            widget.show()
            widget.raise_()

    def _hide_overlay(self):
        if not self._overlay_visible:
            return
        _debug("hide overlay")
        self._overlay_visible = False
        for widget in self._overlay_widgets:
            widget.hide()

    def _on_activity(self):
        self._leave_timer.stop()
        self._show_overlay()
        self._idle_timer.start()

    def _is_interacting(self) -> bool:
        """True while the user holds an arrow, drags or resizes the window."""
        return (any(b.isDown() for b in self.arrows.values())
                or self._drag_offset is not None
                or self.grip.press_pos is not None)

    def _on_idle(self):
        if self._is_interacting():
            self._idle_timer.start()
            return
        self._hide_overlay()

    def eventFilter(self, obj, ev):
        event_type = ev.type()
        if event_type == QEvent.MouseMove:
            # Only real cursor motion counts: showing/hiding widgets under a still
            # cursor makes Qt send synthetic move/enter events.
            pos = ev.globalPosition().toPoint()
            if pos != self._last_cursor_pos:
                self._last_cursor_pos = pos
                self._on_activity()
        elif event_type == QEvent.MouseButtonPress or (event_type == QEvent.Enter and obj is self):
            _debug("activity:", event_type.name)
            self._on_activity()
        elif event_type == QEvent.Leave and obj is self:
            _debug("leave")
            if not self._is_interacting():
                self._idle_timer.stop()
                self._leave_timer.start()
        return False

    def hideEvent(self, ev):
        self._idle_timer.stop()
        self._leave_timer.stop()
        self._hide_overlay()
        super().hideEvent(ev)

    # ---------- drag to move
    def mousePressEvent(self, ev):
        if ev.button() != Qt.LeftButton:
            return
        if _uses_native_wayland() and self.windowHandle():
            # Native Wayland clients cannot position their own windows.
            self.windowHandle().startSystemMove()
            return
        self._drag_offset = ev.globalPosition().toPoint() - self.frameGeometry().topLeft()
        self.view.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, ev):
        if self._drag_offset is not None:
            self.move(ev.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, _ev):
        self._drag_offset = None
        self.view.setCursor(Qt.OpenHandCursor)

    # ---------- layout / sizing
    def resizeEvent(self, _ev):
        width, height = self.width(), self.height()
        self.view.setGeometry(0, 0, width, height)
        self.top_bar.setGeometry(0, 0, width, 40)
        size = 30
        self.arrows["left"].setGeometry(6, (height - size) // 2, size, size)
        self.arrows["right"].setGeometry(width - size - 6, (height - size) // 2, size, size)
        self.arrows["up"].setGeometry((width - size) // 2, 42, size, size)
        self.arrows["down"].setGeometry((width - size) // 2, height - size - 6, size, size)
        self.grip.move(width - self.grip.width(), height - self.grip.height())

    def wheelEvent(self, ev):
        # Mouse wheel resizes, keeping 16:9 and the window center.
        factor = 1.1 if ev.angleDelta().y() > 0 else 1 / 1.1
        new_width = max(MIN_WIDTH, min(MAX_WIDTH, int(self.width() * factor)))
        rect = QRect(0, 0, new_width, int(new_width * 9 / 16))
        rect.moveCenter(self.geometry().center())
        self.setGeometry(rect)

    def keyPressEvent(self, ev):
        moves = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0),
                 Qt.Key_Up: (0, 1), Qt.Key_Down: (0, -1)}
        if ev.key() in moves:
            self.move_requested.emit(*moves[ev.key()])
        elif ev.key() == Qt.Key_Escape:
            self.close()
        elif ev.key() == Qt.Key_M:
            self.audio_toggle_requested.emit()
        else:
            super().keyPressEvent(ev)

    def closeEvent(self, ev):
        self.closed.emit()
        super().closeEvent(ev)
