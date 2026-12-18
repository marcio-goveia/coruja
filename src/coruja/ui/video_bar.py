"""The bar under the large video: what acts on the picture."""

import time
from collections.abc import Callable

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QToolButton, QWidget

from ..i18n import tr
from .icons import icon

HEIGHT = 48
RED = "#e5484d"


def elapsed_text(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, minutes = total // 3600, total // 60 % 60
    return f"{hours}:{minutes:02}:{total % 60:02}" if hours else f"{minutes:02}:{total % 60:02}"


class VideoBar(QFrame):
    """Icons with labels, or only the icons when the labels do not fit."""

    photo_requested = Signal()
    record_requested = Signal()
    audio_requested = Signal()
    pip_requested = Signal()
    fullscreen_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("videobar")
        self.setFixedHeight(HEIGHT)
        self.recording_since: float | None = None  # time.time()
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(10, 6, 10, 6)
        self._layout.setSpacing(6)
        self._layout.addStretch()
        self.photo = self._button("photo", tr("Photo"), tr("Save image (Ctrl+S)"), self.photo_requested.emit)
        self.record = self._button(
            "record", tr("Record"), tr("Record video (Ctrl+R)"), self.record_requested.emit
        )
        self.audio = self._button(
            "sound-on", tr("Sound"), tr("Sound on/off (Ctrl+M)"), self.audio_requested.emit
        )
        self.pip = self._button(
            "pip", "PiP", tr("Floating always-on-top video (Ctrl+P)"), self.pip_requested.emit
        )
        self.fullscreen = self._button(
            "fullscreen",
            tr("Full screen"),
            tr("Full screen (F11 or double click)"),
            self.fullscreen_requested.emit,
        )
        self._layout.addStretch()
        self._buttons = (self.photo, self.record, self.audio, self.pip, self.fullscreen)
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._show_elapsed)
        self.set_recording(None)

    def _button(self, icon_name: str, text: str, tooltip: str, slot: Callable[[], None]) -> QToolButton:
        button = QToolButton(self)
        button.setIcon(icon(icon_name))
        button.setIconSize(QSize(18, 18))
        button.setText(text)
        button.setToolTip(tooltip)
        button.setAccessibleName(text)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _checked=False: slot())
        self._layout.addWidget(button)
        return button

    def set_audio(self, enabled: bool) -> None:
        self.audio.setIcon(icon("sound-on" if enabled else "sound-off"))

    def set_recording(self, since: float | None) -> None:
        """`since`: when the recording started (time.time()), or None when not recording."""
        self.recording_since = since
        recording = since is not None
        self.record.setIcon(icon("stop") if recording else icon("record", RED))
        self.record.setProperty("recording", recording)
        self.record.style().unpolish(self.record)
        self.record.style().polish(self.record)
        if recording:
            self._timer.start()
        else:
            self._timer.stop()
        self._show_elapsed()

    def _show_elapsed(self) -> None:
        since = self.recording_since
        self.record.setText(tr("Record") if since is None else elapsed_text(time.time() - since))
        self.record.setAccessibleName(tr("Record") if since is None else tr("Stop recording"))
        self._fit()

    def minimumSizeHint(self) -> QSize:
        return QSize(0, HEIGHT)  # the labels must not keep the window from shrinking

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        with_text = Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        for button in self._buttons:
            button.setToolButtonStyle(with_text)
        if self._layout.sizeHint().width() > self.width():
            for button in self._buttons:
                if button is not self.record or self.recording_since is None:  # keep the time
                    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
