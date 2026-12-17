"""Desktop notifications and alert sounds."""

import logging
import shutil
import subprocess
import time

import numpy as np
from PySide6.QtCore import QUrl
from PySide6.QtMultimedia import QSoundEffect

from .imaging import save_jpeg
from .resources import SOUNDS_DIR, xdg_dir

log = logging.getLogger(__name__)

SNAPSHOT_DIR = xdg_dir("XDG_CACHE_HOME", ".cache") / "events"
MAX_CACHED_SNAPSHOTS = 50


class Notifier:
    """Notifications through notify-send (or gdbus as a fallback) and bundled sounds."""

    def __init__(self, app_icon: str = "camera-web", app_name: str = "Tapo C200"):
        self.app_icon = app_icon
        self.app_name = app_name
        self.has_notify_send = shutil.which("notify-send") is not None
        self.has_gdbus = shutil.which("gdbus") is not None
        self._sounds: dict[str, QSoundEffect] = {}

    def notify(
        self,
        title: str,
        body: str,
        image_path: str | None = None,
        urgent: bool = False,
        play_sound: bool = True,
    ) -> None:
        icon = image_path or self.app_icon
        if self.has_notify_send:
            cmd = [
                "notify-send",
                "-a",
                self.app_name,
                "-u",
                "critical" if urgent else "normal",
                "-i",
                icon,
                title,
                body,
            ]
        elif self.has_gdbus:
            hints = f"{{'urgency': <byte {2 if urgent else 1}>}}"
            cmd = [
                "gdbus",
                "call",
                "--session",
                "--dest",
                "org.freedesktop.Notifications",
                "--object-path",
                "/org/freedesktop/Notifications",
                "--method",
                "org.freedesktop.Notifications.Notify",
                self.app_name,
                "0",
                icon,
                title,
                body,
                "[]",
                hints,
                "-1",
            ]
        else:
            cmd = []
            log.warning("No notification tool (notify-send/gdbus) found")
        if cmd:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if play_sound:
            self.play("alert.wav" if urgent else "chime.wav")

    def play(self, name: str) -> None:
        effect = self._sounds.get(name)
        if effect is None:
            effect = QSoundEffect()
            effect.setSource(QUrl.fromLocalFile(str(SOUNDS_DIR / name)))
            effect.setVolume(0.8)
            self._sounds[name] = effect
        effect.play()


def save_event_snapshot(frame: np.ndarray | None, kind: str) -> str | None:
    """Save the current frame for the notification image; keep the cache small."""
    if frame is None:
        return None
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = SNAPSHOT_DIR / time.strftime(f"{kind}_%Y%m%d_%H%M%S.jpg")
    if not save_jpeg(frame, path, 85):
        log.warning("Could not save the event snapshot %s", path)
        return None
    for stale in sorted(SNAPSHOT_DIR.glob("*.jpg"))[:-MAX_CACHED_SNAPSHOTS]:
        stale.unlink(missing_ok=True)
    return str(path)
