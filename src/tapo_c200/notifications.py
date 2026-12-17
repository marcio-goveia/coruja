"""Desktop notifications and alert sounds.

Linux with notify-send: the notification shows the event photo and critical urgency.
Everywhere else (Windows, macOS, Linux without libnotify): Qt's tray-icon notifications
(Windows toasts, macOS Notification Center, freedesktop notifications on Linux).
"""

import logging
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QTimer, QUrl
from PySide6.QtGui import QIcon
from PySide6.QtMultimedia import QSoundEffect
from PySide6.QtWidgets import QSystemTrayIcon

from .imaging import save_jpeg
from .resources import IS_LINUX, SOUNDS_DIR, app_dir

log = logging.getLogger(__name__)

MAX_CACHED_SNAPSHOTS = 50
MESSAGE_MS = 8000
# A temporary tray icon (used when the tray icon is turned off) stays this long after a message.
TEMPORARY_ICON_MS = 30_000


def snapshot_dir() -> Path:
    return app_dir("cache") / "events"


class Notifier(QObject):
    def __init__(
        self,
        icon: QIcon,
        app_icon_name: str = "camera-web",
        app_name: str = "Tapo C200",
        tray_source: Callable[[], QSystemTrayIcon | None] = lambda: None,
        parent: QObject | None = None,
        use_notify_send: bool | None = None,
    ):
        """`tray_source` returns the app's tray icon when it is shown."""
        super().__init__(parent)
        self.icon = icon
        self.app_icon_name = app_icon_name  # icon theme name used by notify-send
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
        image_path: str | None = None,
        urgent: bool = False,
        play_sound: bool = True,
    ) -> None:
        if self.use_notify_send:
            self._notify_send(title, body, image_path, urgent)
        else:
            self._tray_message(title, body, urgent)
        if play_sound:
            self.play("alert.wav" if urgent else "chime.wav")

    def _notify_send(self, title: str, body: str, image_path: str | None, urgent: bool) -> None:
        cmd = [
            "notify-send",
            "-a",
            self.app_name,
            "-u",
            "critical" if urgent else "normal",
            "-i",
            image_path or self.app_icon_name,
            title,
            body,
        ]
        try:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            log.warning("notify-send failed (%s); using Qt notifications", exc)
            self.use_notify_send = False
            self._tray_message(title, body, urgent)

    def _tray_message(self, title: str, body: str, urgent: bool) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            log.warning("No system tray: notification not shown (%s)", title)
            return
        tray = self._tray_source()
        if tray is None or not tray.isVisible():
            tray = self._show_temporary_icon()
        kind = QSystemTrayIcon.MessageIcon.Warning if urgent else QSystemTrayIcon.MessageIcon.Information
        tray.showMessage(title, body, kind, MESSAGE_MS)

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


def save_event_snapshot(frame: np.ndarray | None, kind: str) -> str | None:
    """Save the current frame for the notification image; keep the cache small."""
    if frame is None:
        return None
    folder = snapshot_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / time.strftime(f"{kind}_%Y%m%d_%H%M%S.jpg")
    if not save_jpeg(frame, path, 85):
        log.warning("Could not save the event snapshot %s", path)
        return None
    for stale in sorted(folder.glob("*.jpg"))[:-MAX_CACHED_SNAPSHOTS]:
        stale.unlink(missing_ok=True)
    return str(path)
