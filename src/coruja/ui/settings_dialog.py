"""App settings: language, tray, where passwords are kept, updates and the event history."""

import tempfile
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QWidget,
)

from .. import i18n
from ..config import Config
from ..history import default_folder
from ..i18n import tr
from .tray import tray_available
from .widgets import make_combo


class SettingsDialog(QDialog):
    """App settings (language, tray, passwords storage); edits `cfg` in place when saved.

    Each camera's own settings are in the camera dialog.
    """

    def __init__(self, cfg: Config, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Settings"))
        self.setMinimumWidth(560)
        self.cfg = cfg
        form = QFormLayout(self)

        self.language = make_combo(
            [(tr("System default"), "auto"), *((name, code) for code, name in i18n.LANGUAGES.items())],
            cfg.language,
        )
        self.use_keyring = self._checkbox(tr("Store passwords in the system keyring"), cfg.use_keyring)
        self.tray = self._checkbox(tr("Show icon in the system tray"), cfg.tray_enabled)
        self.close_to_tray = self._checkbox(
            tr("Keep running in the tray when the window is closed"), cfg.close_to_tray
        )
        self.tray.toggled.connect(self.close_to_tray.setEnabled)
        self.close_to_tray.setEnabled(cfg.tray_enabled)
        if not tray_available():
            for checkbox in (self.tray, self.close_to_tray):
                checkbox.setEnabled(False)
                checkbox.setToolTip(tr("This desktop has no system tray."))

        self.check_updates = self._checkbox(tr("Check for new versions"), cfg.check_updates)

        form.addRow(tr("Language"), self.language)
        for checkbox in (self.use_keyring, self.tray, self.close_to_tray, self.check_updates):
            form.addRow("", checkbox)
        updates_hint = QLabel(
            tr(
                "Once a day, Coruja asks GitHub for the latest version. Nothing about you or your cameras "
                "is sent."
            )
        )
        updates_hint.setObjectName("hint")
        updates_hint.setWordWrap(True)
        form.addRow("", updates_hint)
        self._add_history_rows(form)
        hint = QLabel(tr("Cameras are added and edited in the list on the left (Manage cameras)."))
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        form.addRow(hint)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _add_history_rows(self, form: QFormLayout) -> None:
        cfg = self.cfg
        self.keep_history = self._checkbox(tr("Keep the event history and its photos"), cfg.keep_history)
        form.addRow(tr("Events"), self.keep_history)
        self.history_folder = QLineEdit(cfg.history_folder or str(default_folder()))
        self.history_folder.setReadOnly(True)
        self.choose_folder = QPushButton(tr("Choose…"))
        self.choose_folder.clicked.connect(self._choose_folder)
        row = QHBoxLayout()
        row.addWidget(self.history_folder, 1)
        row.addWidget(self.choose_folder)
        form.addRow(tr("Folder"), row)
        self.history_days = make_combo(self._history_day_items(cfg.history_days), cfg.history_days)
        form.addRow(tr("Delete automatically"), self.history_days)
        hint = QLabel(
            tr(
                "Off: events and photos are discarded when the app closes. On: they are stored in this "
                "folder. Automatic deletion removes old events and their photos for good, starting when you "
                "save. Changing the folder does not move what is stored."
            )
        )
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        form.addRow("", hint)
        for widget in (self.history_folder, self.choose_folder, self.history_days):
            widget.setEnabled(cfg.keep_history)
            self.keep_history.toggled.connect(widget.setEnabled)

    @staticmethod
    def _history_day_items(current: int) -> list[tuple[str, int]]:
        days = {7, 30, 90, 365} | ({current} if current > 0 else set())
        return [(tr("Never"), 0), *((tr("After {days} days", days=d), d) for d in sorted(days))]

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, tr("Folder for the event history"), self.history_folder.text()
        )
        if folder:
            self.history_folder.setText(str(Path(folder)))

    def _history_folder_error(self) -> str:
        """Try the folder now: an error during an alert could go unnoticed."""
        folder = Path(self.history_folder.text())
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=folder):
                pass
        except OSError as exc:
            return str(exc)
        return ""

    @staticmethod
    def _checkbox(text: str, checked: bool) -> QCheckBox:
        checkbox = QCheckBox(text)
        checkbox.setChecked(checked)
        return checkbox

    def _accept(self) -> None:
        cfg = self.cfg
        if self.keep_history.isChecked():
            error = self._history_folder_error()
            if error:
                QMessageBox.warning(
                    self, tr("Event history"), tr("This folder cannot be used: {error}", error=error)
                )
                return
        chosen = self.history_folder.text()
        cfg.keep_history = self.keep_history.isChecked()
        cfg.history_days = self.history_days.currentData()
        cfg.history_folder = "" if chosen == str(default_folder()) else chosen
        cfg.language = self.language.currentData()
        cfg.use_keyring = self.use_keyring.isChecked()
        cfg.tray_enabled = self.tray.isChecked()
        cfg.close_to_tray = self.close_to_tray.isChecked()
        cfg.check_updates = self.check_updates.isChecked()
        self.accept()
