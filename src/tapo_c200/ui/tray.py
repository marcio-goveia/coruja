"""System tray icon with quick actions."""

from collections.abc import Callable

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from ..i18n import tr


def tray_available() -> bool:
    return QSystemTrayIcon.isSystemTrayAvailable()


class TrayIcon(QSystemTrayIcon):
    toggle_window_requested = Signal()
    pip_requested = Signal()
    snapshot_requested = Signal()
    record_requested = Signal()
    quit_requested = Signal()
    audio_toggled = Signal(bool)
    motion_alerts_toggled = Signal(bool)
    cry_alerts_toggled = Signal(bool)

    def __init__(self, icon: QIcon, parent: QObject | None = None):
        super().__init__(icon, parent)
        self.setToolTip("Tapo C200")

        menu = QMenu()
        self.window_action = self._action(menu, tr("Show window"), self.toggle_window_requested.emit)
        self._action(menu, tr("Picture-in-Picture"), self.pip_requested.emit)
        menu.addSeparator()
        self.audio_action = self._checkable(menu, tr("Sound"), self.audio_toggled.emit)
        self.motion_action = self._checkable(menu, tr("Motion alerts"), self.motion_alerts_toggled.emit)
        self.cry_action = self._checkable(menu, tr("Crying alerts"), self.cry_alerts_toggled.emit)
        menu.addSeparator()
        self._action(menu, tr("Take photo"), self.snapshot_requested.emit)
        self.record_action = self._action(menu, tr("Start recording"), self.record_requested.emit)
        menu.addSeparator()
        self._action(menu, tr("Quit"), self.quit_requested.emit)
        self._menu = menu  # keep a reference: the tray does not own the menu
        self.setContextMenu(menu)

        self.activated.connect(self._on_activated)

    @staticmethod
    def _action(menu: QMenu, text: str, slot: Callable[[], object]) -> QAction:
        action = menu.addAction(text)
        action.triggered.connect(lambda _checked=False: slot())
        return action

    @staticmethod
    def _checkable(menu: QMenu, text: str, slot: Callable[[bool], object]) -> QAction:
        action = menu.addAction(text)
        action.setCheckable(True)
        action.toggled.connect(slot)
        return action

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.toggle_window_requested.emit()

    # ---------- state from the main window
    def set_window_visible(self, visible: bool) -> None:
        self.window_action.setText(tr("Hide window") if visible else tr("Show window"))

    def set_recording(self, recording: bool) -> None:
        self.record_action.setText(tr("Stop recording") if recording else tr("Start recording"))
        self.setToolTip(f"Tapo C200 — {tr('Recording…')}" if recording else "Tapo C200")

    @staticmethod
    def _sync(action: QAction, checked: bool) -> None:
        if action.isChecked() != checked:
            action.blockSignals(True)
            action.setChecked(checked)
            action.blockSignals(False)

    def set_audio(self, enabled: bool) -> None:
        self._sync(self.audio_action, enabled)

    def set_motion_alerts(self, enabled: bool) -> None:
        self._sync(self.motion_action, enabled)

    def set_cry_alerts(self, enabled: bool) -> None:
        self._sync(self.cry_action, enabled)
