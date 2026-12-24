"""The notice about a new version, in the camera list on the left.

It goes through these states: available (Update, or Download where the app cannot update
itself), downloading, ready (installed when the app quits, or Restart now) and failed.
"""

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from ..i18n import tr
from ..updates import Release

STYLE = """
#update { background: #182338; border: 1px solid #2c4a80; border-radius: 6px; }
#update QLabel#updatetitle { font-weight: 600; }
#update QLabel#updatedetail { color: #c3cad6; }
#update QPushButton { background: #3b6fd8; border: none; border-radius: 5px; padding: 6px; color: white;
                      font-weight: 600; }
#update QPushButton:hover { background: #2f5fc2; }
#update QLabel#updatelinks { color: #9aa4b5; }
#update QProgressBar { background: #0f1726; border: 1px solid #2c4a80; border-radius: 4px; max-height: 8px; }
#update QProgressBar::chunk { background: #3b6fd8; border-radius: 3px; }
"""


def _link(href: str, text: str) -> str:
    return f'<a href="{href}" style="color: #8db0f5;">{text}</a>'


class UpdateNotice(QFrame):
    update_requested = Signal()  # download and install
    download_requested = Signal()  # open the download page
    restart_requested = Signal()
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
        self.detail = QLabel()
        self.detail.setObjectName("updatedetail")
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)
        self.button = QPushButton()
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.clicked.connect(self._on_button)
        layout.addWidget(self.button)
        self.links = QLabel()
        self.links.setObjectName("updatelinks")
        self.links.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.links.linkActivated.connect(self._on_link)
        layout.addWidget(self.links)
        self._action: Callable[[], None] | None = None
        self.state = "hidden"
        self.hide()

    def _show(self, state: str, title: str, detail: str = "", button: str = "", links: str = "") -> None:
        self.state = state
        self.title.setText(title)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))
        self.progress.setVisible(state == "downloading")
        self.button.setText(button)
        self.button.setVisible(bool(button))
        self.links.setText(links)
        self.links.setVisible(bool(links))
        self.show()

    def show_release(self, release: Release, can_install: bool) -> None:
        self._action = (self.update_requested if can_install else self.download_requested).emit
        self._show(
            "available",
            tr("Coruja {version} is available", version=release.version),
            button=tr("Update") if can_install else tr("Download"),
            links=f"{_link('notes', tr('What’s new'))} · {_link('later', tr('Not now'))}",
        )

    def show_progress(self, version: str, percent: int) -> None:
        if self.state != "downloading":
            self._show("downloading", tr("Downloading Coruja {version}…", version=version))
        if percent < 0:
            self.progress.setRange(0, 0)  # busy, size unknown
        else:
            self.progress.setRange(0, 100)
            self.progress.setValue(percent)

    def show_ready(self, version: str) -> None:
        self._action = self.restart_requested.emit
        self._show(
            "ready",
            tr("Coruja {version} is ready", version=version),
            tr("It will be installed when you quit Coruja."),
            button=tr("Restart now"),
        )

    def show_failed(self, version: str, reason: str) -> None:
        self._action = self.download_requested.emit
        self._show(
            "failed",
            tr("Could not update to Coruja {version}", version=version),
            self._failure(reason),
            button=tr("Download"),
            links=f"{_link('retry', tr('Try again'))} · {_link('later', tr('Not now'))}",
        )

    @staticmethod
    def _failure(reason: str) -> str:
        if reason == "download":
            return tr("The download failed. Check the internet connection.")
        if reason == "signature":
            return tr("The file is not signed by the Coruja project, so it was not installed.")
        return tr("The new version could not be prepared.")

    def _on_button(self) -> None:
        if self._action is not None:
            self._action()

    def _on_link(self, link: str) -> None:
        if link == "notes":
            self.notes_requested.emit()
        elif link == "retry":
            self.update_requested.emit()
        else:
            self.state = "hidden"
            self.hide()
            self.dismissed.emit()
