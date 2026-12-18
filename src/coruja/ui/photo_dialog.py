"""The photo of an alert, with a button to keep it."""

import logging
import time

from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..alerts import AlertEvent
from ..i18n import tr
from ..resources import new_media_path
from .video import VideoView

log = logging.getLogger(__name__)


class PhotoDialog(QDialog):
    """One window reused for every photo. Photos are only written to disk when saved."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.resize(860, 560)
        self._event: AlertEvent | None = None
        self._photo = b""
        self._camera = ""
        layout = QVBoxLayout(self)
        self.view = VideoView()
        self.view.aim_enabled = False
        self.view.setCursor(Qt.CursorShape.ArrowCursor)
        layout.addWidget(self.view, 1)
        row = QHBoxLayout()
        self.status = QLabel()
        self.status.setObjectName("hint")
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)
        self.save_button = QPushButton(tr("Save photo"))
        self.save_button.clicked.connect(self._save)
        row.addWidget(self.save_button)
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.close)
        row.addWidget(close)
        layout.addLayout(row)

    def show_event(self, event: AlertEvent, camera: str) -> None:
        if event is not self._event or not self.isVisible():
            self._event, self._camera = event, camera
            when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(event.when))
            self.setWindowTitle(f"{camera} — {event.title}, {when}")
            self._photo = event.load_photo()
            self.view.set_image(QImage.fromData(self._photo) if self._photo else None)
            self.view.show_message(tr("The photo file was not found"))
            if event.photo_path is not None:
                self.status.setText(tr("Kept in the event history: {path}", path=event.photo_path))
            else:
                self.status.setText(tr("Photos not saved are discarded when the app closes."))
            self.save_button.setVisible(event.photo_path is None)  # already a file otherwise
            self.save_button.setEnabled(True)
        self.show()
        self.raise_()
        self.activateWindow()

    def _save(self) -> None:
        if self._event is None:
            return
        location = QStandardPaths.StandardLocation.PicturesLocation
        try:
            path = new_media_path(location, ".jpg", self._camera, self._event.when)
            path.write_bytes(self._photo)
        except OSError as exc:
            log.error("Could not save the photo: %s", exc)
            self.status.setText(tr("Could not save the photo: {error}", error=exc))
            return
        self.save_button.setEnabled(False)
        self.status.setText(tr("Photo saved to {path}", path=path))
