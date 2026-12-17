"""Main window: video, sidebar with the two tabs, and window management (PiP, tray, full screen)."""

import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QByteArray, QStandardPaths, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QHideEvent, QIcon, QKeySequence, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QScrollArea,
    QStatusBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_ID, APP_NAME, i18n
from .. import config as config_mod
from ..alerts import AlertManager
from ..audio import AudioPlayer
from ..camera import CameraController
from ..i18n import tr
from ..imaging import save_jpeg
from ..notifications import Notifier
from ..resources import ICON_PATH, new_media_path
from ..stream import CameraStream, ffmpeg_available
from .alerts_tab import AlertsTab
from .control_tab import ControlTab
from .pip import PipWindow
from .settings_dialog import SettingsDialog
from .tray import TrayIcon, tray_available
from .video import VideoView
from .widgets import make_button, restyle

log = logging.getLogger(__name__)

SIDEBAR_WIDTH = 340
# Seconds to ignore motion after the camera is told to move (its own motion is not an alert).
SUPPRESS_AFTER_STEP_S = 4
SUPPRESS_AFTER_AIM_S = 5
SUPPRESS_AFTER_PRESET_S = 10
SUPPRESS_AFTER_CALIBRATION_S = 60


class MainWindow(QMainWindow):
    def __init__(self, cfg: config_mod.Config | None = None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.cfg = cfg if cfg is not None else config_mod.load()
        self.stream: CameraStream | None = None
        self.tray: TrayIcon | None = None
        self.restart_requested = False
        self._quitting = False
        self._was_maximized = False
        self._main_visible_before_pip = True
        self._restore_from_pip = False

        self.notifier = Notifier(
            self.windowIcon(),
            app_icon_name=APP_ID,
            app_name=APP_NAME,
            tray_source=lambda: self.tray,
            parent=self,
        )
        self.audio_player = AudioPlayer(self)
        self.audio_player.set_volume(self.cfg.volume)
        self.camera = CameraController(self)
        self.camera.result.connect(self._on_camera_result)
        self.camera.error.connect(self._on_camera_error)
        self.camera.connected.connect(self._on_camera_connected)
        self.alerts = AlertManager(self.cfg, self.notifier, self._last_frame, self)

        self._build_ui()
        self._build_shortcuts()
        self._connect_alerts()

        self.pip = PipWindow()
        if ICON_PATH.exists():
            self.pip.setWindowIcon(QIcon(str(ICON_PATH)))
        self.pip.restore_requested.connect(self.exit_pip)
        self.pip.closed.connect(self._on_pip_closed)
        self.pip.move_requested.connect(self.step)
        self.pip.audio_toggle_requested.connect(self.alerts_tab.toggle_audio)
        self.pip.set_audio_state(self.cfg.audio_enabled)
        self.apply_tray_settings()

        if self.cfg.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(self.cfg.window_geometry.encode()))
        else:
            self.resize(1280, 760)

        self._fps_timer = QTimer(self)
        self._fps_timer.setInterval(2000)
        self._fps_timer.timeout.connect(self._update_fps)
        self._fps_timer.start()

        if self.cfg.host:
            QTimer.singleShot(0, self.start_all)
        else:
            QTimer.singleShot(200, self.open_settings)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.video = VideoView()
        self.video.clicked.connect(self._aim)
        self.video.double_clicked.connect(self.toggle_fullscreen)
        root.addWidget(self.video, 1)

        side = QWidget()
        side.setObjectName("side")
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(14, 14, 14, 14)
        side_layout.setSpacing(10)

        self.connection_label = QLabel(tr("Disconnected"))
        self.connection_label.setObjectName("conn")
        self.connection_label.setWordWrap(True)
        side_layout.addWidget(self.connection_label)

        self.control_tab = ControlTab(self.cfg.step_degrees)
        self._connect_control_tab()
        self.alerts_tab = AlertsTab(self.cfg, cry_supported=self.alerts.cry_supported)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.control_tab, tr("Control"))
        self.tabs.addTab(self.alerts_tab, tr("Audio and alerts"))
        side_layout.addWidget(self.tabs)

        actions = QGridLayout()
        self.record_button = make_button(tr("⏺ Record"), tr("Record video (Ctrl+R)"), self.toggle_record)
        actions.addWidget(make_button(tr("📷 Photo"), tr("Save image (Ctrl+S)"), self.snapshot), 0, 0)
        actions.addWidget(self.record_button, 0, 1)
        actions.addWidget(
            make_button(tr("⛶ Full screen"), tr("F11 / double click"), self.toggle_fullscreen), 1, 0
        )
        actions.addWidget(make_button(tr("⚙ Settings"), None, self.open_settings), 1, 1)
        actions.addWidget(
            make_button("⧉ PiP", tr("Floating always-on-top video (Ctrl+P)"), self.enter_pip), 2, 0
        )
        actions.addWidget(make_button(tr("↻ Reconnect"), None, self.start_all), 2, 1)
        actions.addWidget(make_button(tr("⏻ Reboot camera"), None, self._confirm_reboot), 3, 0, 1, 2)
        side_layout.addLayout(actions)
        side_layout.addStretch()

        hint = QLabel(tr(i18n.SHORTCUTS_HINT))
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        side_layout.addWidget(hint)

        for combo in side.findChildren(QComboBox):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(6)
        self.sidebar = QScrollArea()
        self.sidebar.setWidget(side)
        self.sidebar.setWidgetResizable(True)
        self.sidebar.setFrameShape(QFrame.Shape.NoFrame)
        self.sidebar.setFixedWidth(SIDEBAR_WIDTH)
        self.sidebar.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(self.sidebar)

        self.setCentralWidget(central)
        self.setStatusBar(QStatusBar())
        self.fps_label = QLabel()
        self.statusBar().addPermanentWidget(self.fps_label)

    def _connect_control_tab(self) -> None:
        tab = self.control_tab
        tab.step_requested.connect(self.step)
        tab.step_changed.connect(lambda degrees: setattr(self.cfg, "step_degrees", degrees))
        tab.aim_toggled.connect(lambda enabled: setattr(self.video, "aim_enabled", enabled))
        tab.calibrate_requested.connect(self._calibrate)
        tab.preset_go_requested.connect(self._go_to_preset)
        tab.preset_save_requested.connect(self.camera.save_preset)
        tab.preset_delete_requested.connect(self.camera.delete_preset)
        tab.switch_toggled.connect(self.camera.set_switch)
        tab.night_mode_changed.connect(self.camera.set_night_mode)

    def _connect_alerts(self) -> None:
        tab = self.alerts_tab
        tab.audio_toggled.connect(self._on_audio_toggled)
        tab.volume_changed.connect(self.audio_player.set_volume)
        tab.alert_settings_changed.connect(self._on_alert_settings_changed)
        tab.test_requested.connect(lambda: self.alerts.raise_alert("test"))
        self.alerts.alert_raised.connect(tab.add_event)
        self.alerts.cry_score.connect(tab.show_cry_score)
        self.alerts.cry_stopped.connect(tab.clear_cry_score)
        self.alerts.motion_status.connect(tab.set_motion_status)
        self.alerts.error.connect(lambda message: self.statusBar().showMessage(message, 10000))

    def _build_shortcuts(self) -> None:
        def add(keys: list[str], slot: Callable[[], Any]) -> None:
            action = QAction(self)
            action.setShortcuts([QKeySequence(key) for key in keys])
            action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            action.triggered.connect(lambda _checked=False: slot())
            self.addAction(action)

        add(["Left", "A"], lambda: self.step(-1, 0))
        add(["Right", "D"], lambda: self.step(1, 0))
        add(["Up", "W"], lambda: self.step(0, 1))
        add(["Down", "S"], lambda: self.step(0, -1))
        add(["F11", "F"], self.toggle_fullscreen)
        add(["Escape"], self._leave_fullscreen)
        add(["Ctrl+S"], self.snapshot)
        add(["Ctrl+R"], self.toggle_record)
        add(["Ctrl+Q"], self.quit_app)
        add(["Ctrl+P"], self.enter_pip)
        add(["Ctrl+M"], self.alerts_tab.toggle_audio)

    def _set_connection_state(self, text: str, state: str) -> None:
        self.connection_label.setText(text)
        self.connection_label.setProperty("state", state)
        restyle(self.connection_label)

    # ------------------------------------------------------------------ lifecycle
    def start_all(self) -> None:
        """(Re)connect video and control with the current settings."""
        self.start_stream()
        self.camera.configure(self.cfg)
        self._set_connection_state(tr("Connecting to the camera control…"), "pending")
        self.camera.open_session()
        self.alerts.restart_camera_watcher()
        self.alerts.apply(stream_active=self.stream is not None)

    def start_stream(self) -> None:
        self._stop_stream()
        if not self.cfg.has_stream_account:
            self.video.show_message(tr("Set the camera IP and account (⚙ Settings)"))
            return
        if not ffmpeg_available():
            self.video.show_message(tr("ffmpeg was not found: install it to see the video"))
            return
        self.video.set_image(None)
        self.video.show_message(tr("Connecting…"))
        stream = CameraStream(self.cfg.rtsp_url, parent=self)
        stream.frame_ready.connect(self.video.set_image)
        stream.frame_ready.connect(self.pip.set_image)
        stream.status.connect(self._on_stream_status)
        stream.audio_chunk.connect(self.audio_player.feed)
        stream.audio_chunk.connect(self.alerts.feed_audio)
        stream.recording_saved.connect(
            lambda path: self.statusBar().showMessage(tr("Video saved to {path}", path=path), 10000)
        )
        stream.start()
        self.stream = stream
        self.audio_player.set_enabled(self.cfg.audio_enabled)

    def _stop_stream(self) -> None:
        if self.stream:
            if self.stream.recording:
                self._set_recording_ui(False)
            self.stream.stop()
            self.stream.deleteLater()
            self.stream = None

    def _last_frame(self) -> Any:
        return self.stream.last_frame if self.stream else None

    def _on_stream_status(self, message: str) -> None:
        self.statusBar().showMessage(message, 5000)
        if self.video.image is None:
            self.video.show_message(message)

    def _update_fps(self) -> None:
        frame = self._last_frame()
        if self.stream and frame is not None:
            height, width = frame.shape[:2]
            self.fps_label.setText(f"{width}×{height} · {self.stream.fps:.0f} fps")

    def quit_app(self) -> None:
        self._quitting = True
        self.close()

    def _hides_to_tray(self) -> bool:
        return (
            not self._quitting
            and not self.restart_requested
            and self.tray is not None
            and self.tray.isVisible()
            and self.cfg.close_to_tray
        )

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._hides_to_tray():
            event.ignore()
            self.hide()
            if not self.cfg.extra.get("tray_hint_shown"):
                self.cfg.extra["tray_hint_shown"] = True
                self.notifier.notify(
                    APP_NAME,
                    tr("Still running in the system tray. Use the tray menu to quit."),
                    play_sound=False,
                )
            return
        self.cfg.window_geometry = bytes(self.saveGeometry().toBase64().data()).decode()
        self.cfg.step_degrees = self.control_tab.step_degrees
        self._save_pip_geometry()
        self.pip.blockSignals(True)
        self.pip.close()
        try:
            config_mod.save(self.cfg)
        except OSError:
            log.exception("Could not save the settings")
        self._stop_stream()
        self.audio_player.set_enabled(False)
        self.alerts.shutdown()
        self.camera.shutdown()
        if self.tray:
            self.tray.hide()
        super().closeEvent(event)
        QApplication.quit()

    # ------------------------------------------------------------------ camera
    def _on_camera_connected(self, ok: bool, message: str) -> None:
        if ok:
            self._set_connection_state(tr("● Connected — {info}", info=message), "ok")
        else:
            self._set_connection_state(tr("● Control unavailable — {info}", info=message), "err")
        self.control_tab.set_controls_enabled(ok)
        if ok:
            self.camera.load_state()

    def _on_camera_result(self, tag: str, result: object) -> None:
        if tag == "state" and isinstance(result, dict):
            self.control_tab.apply_state(result)
        elif tag == "presets" and isinstance(result, dict):
            self.control_tab.set_presets(result)
        elif tag == "reboot":
            self.statusBar().showMessage(tr("Camera rebooting…"), 8000)
        elif tag == "calibrate":
            self.statusBar().showMessage(tr("Calibrating motor…"), 5000)

    def _on_camera_error(self, tag: str, message: str) -> None:
        self.statusBar().showMessage(tr("Error ({tag}): {message}", tag=tag, message=message), 8000)
        if tag.startswith("set_"):
            self.camera.load_state()  # put the switches back in sync with the camera

    def step(self, dx: int, dy: int) -> None:
        degrees = self.control_tab.step_degrees
        self.alerts.suppress_motion(SUPPRESS_AFTER_STEP_S)
        self.camera.move(dx * degrees, dy * degrees)

    def _aim(self, nx: float, ny: float) -> None:
        """Click on the video: nx, ny in -0.5..0.5 from the center, converted with the field of view."""
        x, y = nx * self.cfg.hfov, -ny * self.cfg.vfov
        if abs(x) < 1 and abs(y) < 1:
            return
        self.alerts.suppress_motion(SUPPRESS_AFTER_AIM_S)
        self.camera.move(x, y)

    def _go_to_preset(self, preset_id: str) -> None:
        self.alerts.suppress_motion(SUPPRESS_AFTER_PRESET_S)
        self.camera.goto_preset(preset_id)

    def _calibrate(self) -> None:
        self.alerts.suppress_motion(SUPPRESS_AFTER_CALIBRATION_S)
        self.camera.calibrate()

    def _confirm_reboot(self) -> None:
        answer = QMessageBox.question(self, tr("Reboot"), tr("Reboot the camera?"))
        if answer == QMessageBox.StandardButton.Yes:
            self.camera.reboot()

    # ------------------------------------------------------------------ photos and recordings
    def snapshot(self) -> None:
        frame = self._last_frame()
        if frame is None:
            self.statusBar().showMessage(tr("No image to save"), 3000)
            return
        path = new_media_path(QStandardPaths.StandardLocation.PicturesLocation, ".jpg")
        if save_jpeg(frame, path, 95):
            self.statusBar().showMessage(tr("Photo saved to {path}", path=path), 6000)
        else:
            log.error("Could not save the photo to %s", path)

    def toggle_record(self) -> None:
        if not self.stream:
            return
        if self.stream.recording:
            self.stream.stop_recording()
            self._set_recording_ui(False)
            self.statusBar().showMessage(tr("Finishing the video…"), 5000)
            return
        self.stream.start_recording(new_media_path(QStandardPaths.StandardLocation.MoviesLocation, ".mp4"))
        self._set_recording_ui(True)
        self.statusBar().showMessage(tr("Recording…"))

    def _set_recording_ui(self, recording: bool) -> None:
        self.record_button.setText(tr("⏹ Stop") if recording else tr("⏺ Record"))
        self.video.set_recording(recording)
        self.pip.view.set_recording(recording)
        if self.tray:
            self.tray.set_recording(recording)

    # ------------------------------------------------------------------ audio and alerts
    def _on_audio_toggled(self, enabled: bool) -> None:
        self.audio_player.set_enabled(enabled and self.stream is not None)
        self.pip.set_audio_state(enabled)
        if self.tray:
            self.tray.set_audio(enabled)

    def _on_alert_settings_changed(self) -> None:
        self.alerts.apply(stream_active=self.stream is not None)
        if self.tray:
            self.tray.set_motion_alerts(self.cfg.notify_motion)
            self.tray.set_cry_alerts(self.cfg.notify_cry)

    # ------------------------------------------------------------------ Picture-in-Picture
    def enter_pip(self) -> None:
        if self.pip.isVisible():
            return
        if self.isFullScreen():
            self.toggle_fullscreen()
        geometry = self.cfg.extra.get("pip_geometry")
        if geometry:
            self.pip.restoreGeometry(QByteArray.fromBase64(geometry.encode()))
        else:
            screen = self.screen().availableGeometry()
            self.pip.resize(480, 270)
            self.pip.move(screen.right() - 480 - 24, screen.bottom() - 270 - 24)
        if self.video.image is not None:
            self.pip.view.set_image(self.video.image)
        self._was_maximized = self.isMaximized()
        self._main_visible_before_pip = self.isVisible()
        self._restore_from_pip = False
        self.pip.show()
        self.pip.raise_()
        self.pip.activateWindow()
        # Hide (not minimize): the main window leaves the taskbar and Alt+Tab, so only
        # the PiP window remains, like other PiP apps.
        self.hide()

    def exit_pip(self) -> None:
        """Close PiP and bring the main window back (⤢ button / double click)."""
        self._restore_from_pip = True
        self.pip.close()

    def _on_pip_closed(self) -> None:
        self._save_pip_geometry()
        tray_active = self.tray is not None and self.tray.isVisible()
        if tray_active and not (self._restore_from_pip or self._main_visible_before_pip):
            return  # PiP was opened from the tray: go back to the tray
        self.show_main_window()

    def _save_pip_geometry(self) -> None:
        if self.pip.isVisible():
            self.cfg.extra["pip_geometry"] = bytes(self.pip.saveGeometry().toBase64().data()).decode()

    # ------------------------------------------------------------------ window management
    def show_main_window(self) -> None:
        if self._was_maximized:
            self.showMaximized()
        else:
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def toggle_main_window(self) -> None:
        if self.pip.isVisible():
            self.exit_pip()
        elif self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.show_main_window()

    def _leave_fullscreen(self) -> None:
        if self.isFullScreen():
            self.toggle_fullscreen()

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
            self.sidebar.show()
            self.statusBar().show()
        else:
            self.sidebar.hide()
            self.statusBar().hide()
            self.showFullScreen()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self.tray:
            self.tray.set_window_visible(True)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        if self.tray:
            self.tray.set_window_visible(False)

    def apply_tray_settings(self) -> None:
        wanted = self.cfg.tray_enabled and tray_available()
        if wanted and not self.tray:
            tray = TrayIcon(self.windowIcon(), self)
            tray.toggle_window_requested.connect(self.toggle_main_window)
            tray.pip_requested.connect(self.enter_pip)
            tray.snapshot_requested.connect(self.snapshot)
            tray.record_requested.connect(self.toggle_record)
            tray.quit_requested.connect(self.quit_app)
            tray.audio_toggled.connect(self.alerts_tab.set_audio_enabled)
            tray.motion_alerts_toggled.connect(self.alerts_tab.set_motion_alerts)
            tray.cry_alerts_toggled.connect(self.alerts_tab.set_cry_alerts)
            tray.set_audio(self.cfg.audio_enabled)
            tray.set_motion_alerts(self.cfg.notify_motion)
            tray.set_cry_alerts(self.cfg.notify_cry)
            tray.set_recording(bool(self.stream and self.stream.recording))
            tray.set_window_visible(self.isVisible())
            tray.show()
            self.tray = tray
        elif not wanted and self.tray:
            self.tray.hide()
            self.tray.deleteLater()
            self.tray = None
            if not self.isVisible() and not self.pip.isVisible():
                self.show_main_window()  # never leave the app without any window

    # ------------------------------------------------------------------ settings
    def open_settings(self) -> None:
        previous_language = i18n.resolve(self.cfg.language)
        dialog = SettingsDialog(self.cfg, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        config_mod.save(self.cfg)
        self.apply_tray_settings()
        if i18n.resolve(self.cfg.language) != previous_language and self._confirm_restart(previous_language):
            self.restart_requested = True
            self.close()
            return
        self.start_all()

    def _confirm_restart(self, previous_language: str) -> bool:
        # Ask in the newly chosen language, then switch back until the restart.
        i18n.set_language(self.cfg.language)
        answer = QMessageBox.question(
            self,
            tr("Restart required"),
            tr("The new language will be applied after restarting the app. Restart now?"),
        )
        i18n.set_language(previous_language)
        return answer == QMessageBox.StandardButton.Yes
