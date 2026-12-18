import subprocess
from typing import cast

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QSystemTrayIcon

from coruja.notifications import Notifier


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
    notifier.notify("Title", "Body", urgent=True, play_sound=False)
    assert commands == [["notify-send", "-a", "Coruja", "-u", "critical", "-i", "app-id", "Title", "Body"]]


def test_qt_notification_through_the_tray_icon(qtbot, monkeypatch):
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    tray = FakeTray()
    icon = QIcon()
    notifier = Notifier(icon, tray_source=lambda: cast(QSystemTrayIcon, tray), use_notify_send=False)
    notifier.notify("Crying", "Baby crying", urgent=True, play_sound=False)
    assert tray.messages == [("Crying", "Baby crying", icon)]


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
