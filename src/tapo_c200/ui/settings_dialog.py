"""Camera, language and tray settings."""

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QWidget,
)

from .. import i18n
from ..config import Config
from ..i18n import tr
from .tray import tray_available
from .widgets import make_combo


class SettingsDialog(QDialog):
    """Edits `cfg` in place when the user saves."""

    def __init__(self, cfg: Config, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Camera settings"))
        self.cfg = cfg
        form = QFormLayout(self)

        self.host = QLineEdit(cfg.host)
        self.host.setPlaceholderText(tr("e.g. 192.168.0.50"))
        self.rtsp_user = QLineEdit(cfg.rtsp_user)
        self.rtsp_password = QLineEdit(cfg.rtsp_password)
        self.rtsp_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.cloud_password = QLineEdit(cfg.cloud_password)
        self.cloud_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.stream = make_combo(
            [(tr("High (stream1)"), "stream1"), (tr("Low (stream2)"), "stream2")], cfg.stream
        )
        self.language = make_combo(
            [(tr("System default"), "auto"), *((name, code) for code, name in i18n.LANGUAGES.items())],
            cfg.language,
        )
        self.invert_pan = self._checkbox(tr("Invert horizontal"), cfg.invert_pan)
        self.invert_tilt = self._checkbox(tr("Invert vertical (camera mounted upside down)"), cfg.invert_tilt)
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

        hint = QLabel(tr(i18n.SETTINGS_HINT))
        hint.setWordWrap(True)
        hint.setMinimumWidth(420)

        form.addRow(tr("Camera IP"), self.host)
        form.addRow(tr("User (camera account)"), self.rtsp_user)
        form.addRow(tr("Password (camera account)"), self.rtsp_password)
        form.addRow(tr("Tapo account password"), self.cloud_password)
        form.addRow(tr("Video quality"), self.stream)
        form.addRow(tr("Language"), self.language)
        for checkbox in (self.invert_pan, self.invert_tilt, self.use_keyring, self.tray, self.close_to_tray):
            form.addRow("", checkbox)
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
        if not self.host.text().strip():
            QMessageBox.warning(self, tr("Missing information"), tr("Enter the camera IP."))
            return
        cfg = self.cfg
        cfg.host = self.host.text().strip()
        cfg.rtsp_user = self.rtsp_user.text().strip()
        cfg.rtsp_password = self.rtsp_password.text()
        cfg.cloud_password = self.cloud_password.text()
        cfg.stream = self.stream.currentData()
        cfg.language = self.language.currentData()
        cfg.invert_pan = self.invert_pan.isChecked()
        cfg.invert_tilt = self.invert_tilt.isChecked()
        cfg.use_keyring = self.use_keyring.isChecked()
        cfg.tray_enabled = self.tray.isChecked()
        cfg.close_to_tray = self.close_to_tray.isChecked()
        self.accept()
