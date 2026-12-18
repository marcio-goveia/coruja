"""Main window behavior, offscreen, with the cameras and the network stubbed out."""

import time
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QMessageBox

from coruja import config as config_mod
from coruja import i18n, resources
from coruja import session as session_module
from coruja.camera import CameraController
from coruja.config import CameraConfig, Config
from coruja.session import Demand, View
from coruja.ui import camera_dialog
from coruja.ui import main_window as main_window_module
from coruja.ui.main_window import MainWindow
from coruja.ui.video_bar import VideoBar


def cameras(count: int) -> list[CameraConfig]:
    names = ["Living room", "Nursery", "Garage", "Porch"]
    return [
        CameraConfig(name=names[i % 4], host=f"192.0.2.{i + 1}", rtsp_user="u", notify_cry=False)
        for i in range(count)
    ]


@pytest.fixture
def make_window(qtbot, monkeypatch, notifier):
    monkeypatch.setattr(main_window_module, "ffmpeg_available", lambda: False)
    monkeypatch.setattr(session_module, "ffmpeg_available", lambda: False)
    monkeypatch.setattr(main_window_module, "tray_available", lambda: True)
    monkeypatch.setattr(main_window_module, "Notifier", lambda *_args, **_kwargs: notifier)
    monkeypatch.setattr(CameraController, "open_session", lambda self: None)
    windows: list[MainWindow] = []

    def make(count: int = 1, **settings) -> MainWindow:
        window = MainWindow(Config(cameras=cameras(count), **settings))
        qtbot.addWidget(window)
        windows.append(window)
        window.show()
        qtbot.waitExposed(window)
        return window

    yield make
    for window in windows:
        window.quit_app()
    i18n.set_language("en")


def test_tabs_in_every_language(qtbot, make_window):
    expected = {"en": "Audio and alerts", "es": "Audio y alertas", "pt_BR": "Áudio e alertas"}
    for language, title in expected.items():
        i18n.set_language(language)
        window = make_window(tray_enabled=False)
        assert window.tabs.tabText(1) == title
        window.quit_app()


def press(window: MainWindow, keys: str) -> None:
    """Trigger the window's shortcut for `keys` (offscreen windows are never active,
    so real key presses do not reach shortcuts)."""
    wanted = QKeySequence(keys)
    matches = [a for a in window.actions() if wanted in a.shortcuts()]
    assert len(matches) == 1, f"{keys}: {len(matches)} actions"
    matches[0].trigger()


# ---------------------------------------------------------------- several cameras
def test_one_camera_opens_large_without_the_mosaic(qtbot, make_window):
    window = make_window(1)
    assert window.cameras.view == View.FOCUS
    assert not window.nav.grid_button.isVisible()
    assert window.windowTitle() == "Living room — Coruja"


def test_several_cameras_open_in_the_mosaic(qtbot, make_window):
    window = make_window(4)
    assert window.cameras.view == View.GRID
    assert window.pages.currentIndex() == 0
    assert set(window.mosaic.tiles) == {s.id for s in window.cameras.sessions}
    assert window.nav.grid_button.isChecked()
    assert [b.name for b in window.nav.buttons.values()] == ["Living room", "Nursery", "Garage", "Porch"]


def test_mosaic_grid_shape():
    from coruja.ui.cameras_view import grid_shape

    assert [grid_shape(n) for n in (1, 2, 3, 4, 5, 9, 10)] == [
        (1, 1), (2, 1), (2, 2), (2, 2), (3, 2), (3, 3), (4, 3)
    ]  # fmt: skip


def test_shortcuts_open_a_camera_and_escape_goes_back(qtbot, make_window):
    window = make_window(3)
    press(window, "Ctrl+2")
    assert window.cameras.view == View.FOCUS
    assert window.selected.cfg.name == "Nursery"
    assert window.nav.buttons[window.selected.id].isChecked()
    assert window.camera_title.text() == "Nursery"
    press(window, "Escape")
    assert window.cameras.view == View.GRID


def test_clicking_a_tile_opens_that_camera(qtbot, make_window):
    window = make_window(2)
    porch = window.cameras.sessions[1]
    qtbot.mouseClick(window.mosaic.tiles[porch.id], Qt.MouseButton.LeftButton)
    assert window.cameras.view == View.FOCUS
    assert window.cameras.selected_id == porch.id


def test_each_camera_shows_its_own_alert_settings(qtbot, make_window):
    window = make_window(2)
    first, second = window.cameras.sessions
    second.cfg.notify_motion = False
    window.cameras.select(first.id)
    assert window.alerts_tab.notify_motion.isChecked()
    window.alerts_tab.notify_cry.setChecked(True)
    assert first.cfg.notify_cry is True
    assert second.cfg.notify_cry is False  # untouched
    window.cameras.select(second.id)
    assert not window.alerts_tab.notify_motion.isChecked()


def test_demands_follow_what_is_shown(qtbot, make_window):
    window = make_window(3)
    manager = window.cameras
    assert [s.demand for s in manager.sessions] == [Demand.TILE] * 3
    manager.select(manager.sessions[1].id)
    assert [s.demand for s in manager.sessions] == [Demand.BACKGROUND, Demand.FOCUS, Demand.BACKGROUND]
    window.enter_pip()
    assert [s.demand for s in manager.sessions] == [Demand.BACKGROUND, Demand.FOCUS, Demand.BACKGROUND]
    window.pip.close()
    window.hide()
    assert [s.demand for s in manager.sessions] == [Demand.BACKGROUND] * 3


def test_stream_choice_per_demand(qtbot, make_window):
    window = make_window(1)
    session = window.cameras.sessions[0]
    cam = session.cfg
    cam.notify_cry, cam.notify_motion = False, False
    session.demand = Demand.FOCUS
    assert session.wanted_stream() == "stream1"
    session.demand = Demand.TILE
    assert session.wanted_stream() == "stream2"
    session.demand = Demand.BACKGROUND
    assert session.wanted_stream() is None  # nothing to analyze: no video
    cam.notify_cry = True
    assert session.wanted_stream() == "stream2"  # crying is analyzed here
    window.cfg.alerts_paused = True
    assert session.wanted_stream() is None
    window.cfg.alerts_paused = False
    cam.notify_cry, cam.notify_motion, cam.motion_source = False, True, "camera"
    assert session.wanted_stream() is None  # the camera detects motion itself


def test_alert_on_another_camera_shows_in_the_pip(qtbot, make_window):
    window = make_window(2)
    first, second = window.cameras.sessions
    window.cameras.select(first.id)
    window.enter_pip()
    second.alerts.raise_alert("motion")
    assert window.pip.alert_button.isVisible()
    assert "Nursery" in window.pip.alert_button.text()
    window.pip.alert_button.click()
    assert window.cameras.selected_id == second.id
    assert not window.pip.alert_button.isVisible()


def test_notifications_name_the_camera(qtbot, make_window, notifier):
    window = make_window(2)
    window.cameras.sessions[1].alerts.raise_alert("cry")
    assert notifier.sent[-1]["title"] == "Nursery: Baby crying"


def test_removing_a_camera(qtbot, make_window, monkeypatch):
    yes = QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: yes)
    window = make_window(2)
    first, second = window.cameras.sessions
    window.cameras.select(first.id)
    window.remove_camera(first.id)
    assert [c.id for c in window.cfg.cameras] == [second.id]
    assert window.cameras.selected_id == second.id
    assert window.cameras.view == View.FOCUS
    assert list(window.nav.buttons) == [second.id]


def test_reordering_changes_the_shortcuts(qtbot, make_window):
    window = make_window(3)
    garage = window.cameras.sessions[2]
    window.cameras.move_camera(garage.id, 0)
    assert window.cfg.cameras[0].id == garage.id
    press(window, "Ctrl+1")
    assert window.cameras.selected_id == garage.id


# ---------------------------------------------------------------- window management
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


def test_pip_switches_cameras(qtbot, make_window):
    window = make_window(2)
    first, second = window.cameras.sessions
    window.cameras.select(first.id)
    window.enter_pip()
    assert not window.pip.camera_button.isHidden()
    assert window.pip.camera_button.text() == "Living room"
    window.pip.camera_selected.emit(second.id)
    assert window.pip.camera_button.text() == "Nursery"
    assert second.demand == Demand.FOCUS and first.demand == Demand.BACKGROUND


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
    assert saved and saved[-1].cameras[0].step_degrees == 25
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
    window.tray.paused_action.setChecked(True)  # from the tray menu
    assert window.alerts_tab.paused.isChecked()
    assert window.cfg.alerts_paused is True
    window.alerts_tab.paused.setChecked(False)  # from the tab
    assert window.tray.paused_action.isChecked() is False
    window.tray.audio_action.setChecked(False)
    assert window.cfg.audio_enabled is False
    assert not window.alerts_tab.audio.isChecked()


def test_steps_use_the_step_size_and_pause_motion_alerts(qtbot, make_window, monkeypatch):
    window = make_window()
    session = window.selected
    moves: list[tuple[float, float]] = []
    monkeypatch.setattr(session.control, "move", lambda x, y: moves.append((x, y)))
    window.control_tab.step_slider.setValue(15)
    window.control_tab.step_requested.emit(-1, 1)
    assert moves == [(-15, 15)]
    assert session.alerts.local_motion._suppressed_until > 0


def test_arrows_do_nothing_in_the_mosaic(qtbot, make_window, monkeypatch):
    window = make_window(2)
    moves: list[object] = []
    for session in window.cameras.sessions:
        monkeypatch.setattr(session.control, "move", lambda x, y: moves.append((x, y)))
    press(window, "Left")
    assert moves == []


def test_camera_state_does_not_echo_back(qtbot, make_window, monkeypatch):
    window = make_window()
    calls: list[tuple[str, bool]] = []
    window.control_tab.switch_toggled.connect(lambda key, on: calls.append((key, on)))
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


def test_control_state_is_kept_per_camera(qtbot, make_window):
    window = make_window(2)
    first, second = window.cameras.sessions
    window.cameras.select(first.id)
    first.control.connected.emit(True, "C200 fw 1")
    first.control.result.emit("presets", {"7": "Door"})
    window.cameras.select(second.id)
    assert window.control_tab.preset_list.count() == 0
    window.cameras.select(first.id)
    assert window.control_tab.preset_list.item(0).text() == "Door"
    assert "C200 fw 1" in window.connection_label.text()


def test_test_notification(qtbot, make_window, notifier):
    window = make_window()
    window.alerts_tab.test_requested.emit()
    assert notifier.sent[-1]["title"] == "Living room: Notification test"


def test_no_camera_asks_to_add_one(qtbot, monkeypatch, notifier):
    monkeypatch.setattr(main_window_module, "Notifier", lambda *_args, **_kwargs: notifier)
    asked: list[bool] = []
    monkeypatch.setattr(MainWindow, "add_camera", lambda self: asked.append(True))
    window = MainWindow(Config(tray_enabled=False))
    qtbot.addWidget(window)
    qtbot.waitUntil(lambda: asked == [True], timeout=2000)
    window.quit_app()


def test_quitting_does_not_start_the_videos_again(qtbot, make_window, monkeypatch):
    window = make_window(2, tray_enabled=False)
    demands: list[Demand] = []
    for session in window.cameras.sessions:
        monkeypatch.setattr(session, "set_demand", demands.append)
    window.quit_app()
    assert not window.isVisible()
    assert demands == []


def test_the_same_ip_cannot_be_added_twice(qtbot, monkeypatch):
    monkeypatch.setattr(camera_dialog, "discover", lambda: [])
    warnings: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _parent, title, _text: warnings.append(title))
    dialog = camera_dialog.CameraDialog(CameraConfig(), cameras(1))
    qtbot.addWidget(dialog)
    dialog.host.setText("192.0.2.1")
    dialog._accept()
    assert warnings == ["Camera already added"]
    assert dialog.result_camera.host == ""


def test_clicking_a_motion_event_shows_its_photo_and_saves_it(qtbot, make_window, monkeypatch, tmp_path):
    monkeypatch.setattr(resources, "user_folder", lambda _location: tmp_path / "Pictures")
    window = make_window()
    session = window.selected
    stream = SimpleNamespace(last_frame=np.zeros((90, 160, 3), np.uint8))
    monkeypatch.setattr(session, "last_frame", lambda: stream.last_frame)
    monkeypatch.setattr(session.alerts, "_frame_source", session.last_frame)
    session.alerts.raise_alert("motion")
    session.alerts.raise_alert("cry")
    rows = window.events_tab.list
    assert [rows.item(i).text().endswith("photo") for i in range(2)] == [False, True]

    rows.itemClicked.emit(rows.item(0))  # crying: no photo
    assert not window.photo_dialog.isVisible()
    rows.itemClicked.emit(rows.item(1))
    dialog = window.photo_dialog
    assert dialog.isVisible() and dialog.view.image.width() == 160
    assert "Living room" in dialog.windowTitle()
    assert not (tmp_path / "Pictures").exists()
    dialog.save_button.click()
    saved = list((tmp_path / "Pictures" / "Coruja" / "Living room").glob("*.jpg"))
    assert len(saved) == 1 and saved[0].read_bytes() == session.events[1].photo
    assert not dialog.save_button.isEnabled()

    window.cameras.set_view(View.GRID)
    window.cameras.set_view(View.FOCUS)
    window._on_selection_changed()  # the tabs are rebuilt: the photos are still there
    window.hide()
    assert not dialog.isVisible()


def test_events_tab_follows_the_camera_and_new_alerts(qtbot, make_window):
    window = make_window(2)
    first, second = window.cameras.sessions
    window.cameras.select(first.id)
    assert window.tabs.tabText(2) == "Events"
    assert window.events_tab.hint.text() == "No events yet."
    window.tabs.setCurrentIndex(2)
    first.alerts.raise_alert("cry")
    second.alerts.raise_alert("motion")
    assert window.events_tab.list.count() == 1
    assert "⚙ Settings" in window.events_tab.hint.text()
    window.cameras.select(second.id)
    assert window.tabs.currentIndex() == 2  # the same tab stays open
    assert "Motion detected" in window.events_tab.list.item(0).text()


def test_video_bar_follows_the_recording_and_the_sound(qtbot, make_window, monkeypatch):
    window = make_window(2)
    first, second = window.cameras.sessions
    window.cameras.select(first.id)
    bar = window.video_bar
    assert bar.record.text() == "Record"
    monkeypatch.setattr(type(first), "recording", property(lambda self: self is first))
    first._recording_since = time.time() - 65
    window._on_camera_changed(first.id)
    assert bar.record.text() == "01:05"
    window.cameras.select(second.id)
    assert bar.record.text() == "Record"  # only the first camera is recording
    window.cameras.select(first.id)
    assert bar.record.text() == "01:05"

    enabled = window.cfg.audio_enabled
    bar.audio.click()
    assert window.cfg.audio_enabled is not enabled


def test_video_bar_drops_the_labels_when_narrow(qtbot):
    bar = VideoBar()
    qtbot.addWidget(bar)
    bar.resize(900, bar.height())
    bar._fit()
    assert bar.photo.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    bar.resize(300, bar.height())
    bar._fit()
    assert bar.photo.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly


def test_settings_and_camera_menu(qtbot, make_window, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(MainWindow, "open_settings", lambda self: calls.append("settings"))
    monkeypatch.setattr(MainWindow, "_confirm_reboot", lambda self: calls.append("reboot"))
    monkeypatch.setattr(MainWindow, "edit_camera", lambda self, cid: calls.append(cid))
    window = make_window(2)
    assert window.nav.settings_button.isVisible()  # in the mosaic too
    window.nav.settings_button.click()
    actions = {a.text(): a for a in window.camera_menu_button.menu().actions()}
    actions["Reboot camera…"].trigger()
    actions["Edit camera…"].trigger()
    assert calls == ["settings", "reboot", window.selected.id]
