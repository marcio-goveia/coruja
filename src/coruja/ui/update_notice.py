"""The notice about a new version, in the camera list on the left."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout, QWidget

from ..i18n import tr
from ..updates import Release

STYLE = """
#update { background: #182338; border: 1px solid #2c4a80; border-radius: 6px; }
#update QLabel#updatetitle { font-weight: 600; }
#update QPushButton { background: #3b6fd8; border: none; border-radius: 5px; padding: 6px; color: white;
                      font-weight: 600; }
#update QPushButton:hover { background: #2f5fc2; }
#update QLabel#updatelinks { color: #9aa4b5; }
"""


class UpdateNotice(QFrame):
    download_requested = Signal()
    notes_requested = Signal()
    dismissed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("update")
        self.setStyleSheet(STYLE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        self.title = QLabel()
        self.title.setObjectName("updatetitle")
        self.title.setWordWrap(True)
        layout.addWidget(self.title)
        self.download = QPushButton(tr("Download"))
        self.download.setCursor(Qt.CursorShape.PointingHandCursor)
        self.download.clicked.connect(self.download_requested.emit)
        layout.addWidget(self.download)
        self.links = QLabel(
            f'<a href="notes" style="color: #8db0f5;">{tr("What’s new")}</a> · '
            f'<a href="later" style="color: #8db0f5;">{tr("Not now")}</a>'
        )
        self.links.setObjectName("updatelinks")
        self.links.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.links.linkActivated.connect(self._on_link)
        layout.addWidget(self.links)
        self.hide()

    def show_release(self, release: Release) -> None:
        self.title.setText(tr("Coruja {version} is available", version=release.version))
        self.show()

    def _on_link(self, link: str) -> None:
        if link == "notes":
            self.notes_requested.emit()
        else:
            self.hide()
            self.dismissed.emit()
