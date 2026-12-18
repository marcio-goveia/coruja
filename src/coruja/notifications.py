"""Desktop notifications and alert sounds.

Linux with notify-send: crying uses critical urgency, so it stays until dismissed.
Everywhere else (Windows, macOS, Linux without libnotify): Qt's tray-icon notifications
(Windows toasts, macOS Notification Center, freedesktop notifications on Linux).
"""

import logging
import shutil
import subprocess
from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, QUrl
from PySide6.QtGui import QIcon
from PySide6.QtMultimedia import QSoundEffect
from PySide6.QtWidgets import QSystemTrayIcon

from .resources import IS_LINUX, SOUNDS_DIR

log = logging.getLogger(__name__)

MESSAGE_MS = 8000
# A temporary tray icon (used when the tray icon is turned off) stays this long after a message.
TEMPORARY_ICON_MS = 30_000


class Notifier(QObject):
    def __init__(
        self,
        icon: QIcon,
        app_icon_name: str = "camera-web",
        app_name: str = "Coruja",
        tray_source: Callable[[], QSystemTrayIcon | None] = lambda: None,
        parent: QObject | None = None,
        use_notify_send: bool | None = None,
    ):
        """`tray_source` returns the app's tray icon when it is shown."""
        super().__init__(parent)
        self.icon = icon
        self.app_icon_name = app_icon_name  # for notify-send: a file or an icon theme name
        self.app_name = app_name
        self._tray_source = tray_source
        if use_notify_send is None:
            use_notify_send = IS_LINUX and shutil.which("notify-send") is not None
        self.use_notify_send = use_notify_send
        self._temporary_icon: QSystemTrayIcon | None = None
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(TEMPORARY_ICON_MS)
        self._hide_timer.timeout.connect(self._hide_temporary_icon)
        self._sounds: dict[str, QSoundEffect] = {}

    def notify(
        self,
        title: str,
        body: str,
        urgent: bool = False,
        play_sound: bool = True,
    ) -> None:
        if self.use_notify_send:
            self._notify_send(title, body, urgent)
        else:
            self._tray_message(title, body)
        if play_sound:
            self.play("alert.wav" if urgent else "chime.wav")

    def _notify_send(self, title: str, body: str, urgent: bool) -> None:
        cmd = [
            "notify-send",
            "-a",
            self.app_name,
            "-u",
            "critical" if urgent else "normal",
            "-i",
            self.app_icon_name,
            title,
            body,
        ]
        try:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            log.warning("notify-send failed (%s); using Qt notifications", exc)
            self.use_notify_send = False
            self._tray_message(title, body)

    def _tray_message(self, title: str, body: str) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            log.warning("No system tray: notification not shown (%s)", title)
            return
        tray = self._tray_source()
        if tray is None or not tray.isVisible():
            tray = self._show_temporary_icon()
        tray.showMessage(title, body, self.icon, MESSAGE_MS)

    def _show_temporary_icon(self) -> QSystemTrayIcon:
        """Qt shows notifications through a tray icon: borrow one while the user's is off."""
        if self._temporary_icon is None:
            self._temporary_icon = QSystemTrayIcon(self.icon, self)
            self._temporary_icon.setToolTip(self.app_name)
        self._temporary_icon.show()
        self._hide_timer.start()
        return self._temporary_icon

    def _hide_temporary_icon(self) -> None:
        if self._temporary_icon is not None:
            self._temporary_icon.hide()

    def play(self, name: str) -> None:
        effect = self._sounds.get(name)
        if effect is None:
            effect = QSoundEffect(self)
            effect.setSource(QUrl.fromLocalFile(str(SOUNDS_DIR / name)))
            effect.setVolume(0.8)
            self._sounds[name] = effect
        effect.play()
