"""App settings: language, tray and where passwords are kept."""

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QWidget,
)

from .. import i18n
from ..config import Config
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

        form.addRow(tr("Language"), self.language)
        for checkbox in (self.use_keyring, self.tray, self.close_to_tray):
            form.addRow("", checkbox)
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

    @staticmethod
    def _checkbox(text: str, checked: bool) -> QCheckBox:
        checkbox = QCheckBox(text)
        checkbox.setChecked(checked)
        return checkbox

    def _accept(self) -> None:
        cfg = self.cfg
        cfg.language = self.language.currentData()
        cfg.use_keyring = self.use_keyring.isChecked()
        cfg.tray_enabled = self.tray.isChecked()
        cfg.close_to_tray = self.close_to_tray.isChecked()
        self.accept()
