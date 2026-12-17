"""Main window behavior, offscreen, with the camera and the network stubbed out."""

import pytest

from tapo_c200 import config as config_mod
from tapo_c200 import i18n
from tapo_c200.camera import CameraController
from tapo_c200.config import Config
from tapo_c200.ui import main_window as main_window_module
from tapo_c200.ui.main_window import MainWindow


@pytest.fixture
def make_window(qtbot, monkeypatch, notifier):
    monkeypatch.setattr(main_window_module, "ffmpeg_available", lambda: False)
    monkeypatch.setattr(main_window_module, "tray_available", lambda: True)
    monkeypatch.setattr(CameraController, "open_session", lambda self: None)
    windows: list[MainWindow] = []

    def make(**settings) -> MainWindow:
        cfg = Config(host="192.0.2.1", rtsp_user="u", notify_cry=False, **settings)
        window = MainWindow(cfg)
        window.notifier = notifier
        window.alerts.notifier = notifier
        qtbot.addWidget(window)
        windows.append(window)
        window.show()
        qtbot.waitExposed(window)
        return window

    yield make
    for window in windows:
        window.quit_app()
    i18n.set_language("en")


def test_tabs_in_every_language(qtbot, monkeypatch, notifier):
    monkeypatch.setattr(main_window_module, "ffmpeg_available", lambda: False)
    monkeypatch.setattr(CameraController, "open_session", lambda self: None)
    expected = {"en": "Audio and alerts", "es": "Audio y alertas", "pt_BR": "Áudio e alertas"}
    for language, title in expected.items():
        i18n.set_language(language)
        window = MainWindow(Config(host="192.0.2.1", rtsp_user="u", notify_cry=False, tray_enabled=False))
        qtbot.addWidget(window)
        assert window.tabs.tabText(1) == title
        window.quit_app()
    i18n.set_language("en")


def test_pip_replaces_the_main_window(qtbot, make_window):
    window = make_window(tray_enabled=False)
    window.showMaximized()
    window.enter_pip()
    assert window.pip.isVisible()
    assert not window.isVisible()

    window.exit_pip()
    qtbot.waitUntil(window.isVisible)
    assert not window.pip.isVisible()
    assert window.isMaximized()


def test_pip_from_the_tray_goes_back_to_the_tray(qtbot, make_window):
    window = make_window()
    assert window.tray is not None
    window.hide()
    window.enter_pip()
    window.pip.close()  # ✕ in the PiP window
    assert not window.isVisible()


def test_closing_hides_to_the_tray_once_with_a_hint(qtbot, make_window, notifier):
    window = make_window(close_to_tray=True)
    window.close()
    assert not window.isVisible()
    assert window.cfg.extra["tray_hint_shown"] is True
    assert len(notifier.sent) == 1
    window.show()
    window.close()
    assert len(notifier.sent) == 1  # the hint is shown only once


def test_quit_saves_the_settings(qtbot, make_window, monkeypatch):
    saved: list[Config] = []
    monkeypatch.setattr(config_mod, "save", saved.append)
    window = make_window()
    window.control_tab.step_slider.setValue(25)
    window.quit_app()
    assert saved and saved[-1].step_degrees == 25
    assert saved[-1].window_geometry


def test_disabling_the_tray_removes_it(qtbot, make_window):
    window = make_window()
    assert window.tray is not None
    window.cfg.tray_enabled = False
    window.apply_tray_settings()
    assert window.tray is None


def test_tray_and_tab_stay_in_sync(qtbot, make_window):
    window = make_window()
    assert window.tray is not None
    window.tray.cry_action.setChecked(True)  # from the tray menu
    assert window.alerts_tab.notify_cry.isChecked()
    assert window.cfg.notify_cry is True
    window.alerts_tab.notify_motion.setChecked(False)  # from the tab
    assert window.tray.motion_action.isChecked() is False


def test_steps_use_the_step_size_and_pause_motion_alerts(qtbot, make_window, monkeypatch):
    window = make_window()
    moves: list[tuple[float, float]] = []
    monkeypatch.setattr(window.camera, "move", lambda x, y: moves.append((x, y)))
    window.control_tab.step_slider.setValue(15)
    window.control_tab.step_requested.emit(-1, 1)
    assert moves == [(-15, 15)]
    assert window.alerts.local_motion._suppressed_until > 0


def test_camera_state_does_not_echo_back(qtbot, make_window, monkeypatch):
    window = make_window()
    calls: list[tuple[str, bool]] = []
    monkeypatch.setattr(window.camera, "set_switch", lambda key, on: calls.append((key, on)))
    window.control_tab.set_controls_enabled(True)
    window.control_tab.apply_state(
        {
            "privacy": True,
            "led": False,
            "motion": None,
            "autotrack": True,
            "daynight": "off",
            "presets": {"2": "Crib"},
        }
    )
    assert calls == []
    assert not window.control_tab.switches["motion"].isEnabled()
    assert window.control_tab.preset_list.item(0).text() == "Crib"


def test_test_notification(qtbot, make_window, notifier):
    window = make_window()
    window.alerts_tab.test_requested.emit()
    assert notifier.sent[-1]["title"] == "Notification test"
