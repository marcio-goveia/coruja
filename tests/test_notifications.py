import subprocess
from typing import cast

import numpy as np
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QSystemTrayIcon

from tapo_c200 import notifications
from tapo_c200.notifications import Notifier, save_event_snapshot


class FakeTray:
    def __init__(self, visible=True):
        self.visible = visible
        self.messages: list[tuple] = []

    def isVisible(self):
        return self.visible

    def showMessage(self, title, body, icon, ms):
        self.messages.append((title, body, icon))


def test_notify_send_on_linux(qtbot, monkeypatch):
    commands: list[list[str]] = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **_kw: commands.append(cmd))
    notifier = Notifier(QIcon(), app_icon_name="app-id", use_notify_send=True)
    notifier.notify("Title", "Body", "/tmp/photo.jpg", urgent=True, play_sound=False)
    assert commands == [
        ["notify-send", "-a", "Tapo C200", "-u", "critical", "-i", "/tmp/photo.jpg", "Title", "Body"]
    ]


def test_qt_notification_through_the_tray_icon(qtbot, monkeypatch):
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    tray = FakeTray()
    notifier = Notifier(QIcon(), tray_source=lambda: cast(QSystemTrayIcon, tray), use_notify_send=False)
    notifier.notify("Crying", "Baby crying", urgent=True, play_sound=False)
    assert tray.messages == [("Crying", "Baby crying", QSystemTrayIcon.MessageIcon.Warning)]


def test_temporary_icon_when_the_tray_is_off(qtbot, monkeypatch):
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    shown: list[str] = []
    monkeypatch.setattr(QSystemTrayIcon, "showMessage", lambda self, title, *_args: shown.append(title))
    notifier = Notifier(QIcon(), tray_source=lambda: None, use_notify_send=False)
    notifier.notify("Motion", "Motion detected", play_sound=False)
    assert shown == ["Motion"]
    assert notifier._temporary_icon is not None and notifier._temporary_icon.isVisible()
    notifier._hide_timer.timeout.emit()
    assert not notifier._temporary_icon.isVisible()


def test_snapshots_are_capped(monkeypatch, tmp_path):
    monkeypatch.setattr(notifications, "MAX_CACHED_SNAPSHOTS", 3)
    folder = notifications.snapshot_dir()
    folder.mkdir(parents=True)
    for index in range(5):
        (folder / f"motion_2026010{index}_000000.jpg").write_bytes(b"x")
    path = save_event_snapshot(np.zeros((90, 160, 3), np.uint8), "motion")
    assert path is not None
    assert len(list(folder.glob("*.jpg"))) == 3
    assert save_event_snapshot(None, "motion") is None
