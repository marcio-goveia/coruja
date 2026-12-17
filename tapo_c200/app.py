"""Main window of Tapo C200 Control."""

import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QByteArray, QStandardPaths, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QPalette
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QFrame, QGridLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QScrollArea,
    QSlider, QSpinBox, QStatusBar, QTabWidget, QVBoxLayout, QWidget,
)

from . import APP_ID, APP_NAME, __version__
from . import config as config_mod
from . import i18n
from .i18n import tr
from .camera import CameraController
from .pip import PipWindow
from .audio import AudioPlayer, CryDetector
from .events import LocalMotionDetector, MotionWatcher, Notifier, save_event_snapshot
from .stream import CameraStream, ffmpeg_available
from .tray import TrayIcon, tray_available
from .video import VideoView

ICON_PATH = Path(__file__).resolve().parent / "icon.svg"


# --------------------------------------------------------------------------- config
class SettingsDialog(QDialog):
    def __init__(self, cfg: config_mod.Config, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Camera settings"))
        self.cfg = cfg
        f = QFormLayout(self)

        self.host = QLineEdit(cfg.host)
        self.host.setPlaceholderText(tr("e.g. 192.168.0.50"))
        self.rtsp_user = QLineEdit(cfg.rtsp_user)
        self.rtsp_pass = QLineEdit(cfg.rtsp_password)
        self.rtsp_pass.setEchoMode(QLineEdit.Password)
        self.cloud_pass = QLineEdit(cfg.cloud_password)
        self.cloud_pass.setEchoMode(QLineEdit.Password)
        self.stream = QComboBox()
        self.stream.addItem(tr("High (stream1)"), "stream1")
        self.stream.addItem(tr("Low (stream2)"), "stream2")
        self.stream.setCurrentIndex(0 if cfg.stream == "stream1" else 1)
        self.inv_pan = QCheckBox(tr("Invert horizontal"))
        self.inv_pan.setChecked(cfg.invert_pan)
        self.inv_tilt = QCheckBox(tr("Invert vertical (camera mounted upside down)"))
        self.inv_tilt.setChecked(cfg.invert_tilt)
        self.keyring = QCheckBox(tr("Store passwords in the system keyring"))
        self.keyring.setChecked(cfg.use_keyring)
        self.tray_cb = QCheckBox(tr("Show icon in the system tray"))
        self.tray_cb.setChecked(cfg.tray_enabled)
        self.close_to_tray_cb = QCheckBox(tr("Keep running in the tray when the window is closed"))
        self.close_to_tray_cb.setChecked(cfg.close_to_tray)
        self.tray_cb.toggled.connect(self.close_to_tray_cb.setEnabled)
        self.close_to_tray_cb.setEnabled(cfg.tray_enabled)
        if not tray_available():
            for checkbox in (self.tray_cb, self.close_to_tray_cb):
                checkbox.setEnabled(False)
                checkbox.setToolTip(tr("This desktop has no system tray."))
        self.language = QComboBox()
        self.language.addItem(tr("System default"), "auto")
        for code, name in i18n.LANGUAGES.items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(0, self.language.findData(cfg.language)))

        hint = QLabel(
            tr(i18n.SETTINGS_HINT)
        )
        hint.setWordWrap(True)
        hint.setMinimumWidth(420)

        f.addRow(tr("Camera IP"), self.host)
        f.addRow(tr("User (camera account)"), self.rtsp_user)
        f.addRow(tr("Password (camera account)"), self.rtsp_pass)
        f.addRow(tr("Tapo account password"), self.cloud_pass)
        f.addRow(tr("Video quality"), self.stream)
        f.addRow(tr("Language"), self.language)
        f.addRow("", self.inv_pan)
        f.addRow("", self.inv_tilt)
        f.addRow("", self.keyring)
        f.addRow("", self.tray_cb)
        f.addRow("", self.close_to_tray_cb)
        f.addRow(hint)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _accept(self):
        if not self.host.text().strip():
            QMessageBox.warning(self, tr("Missing information"), tr("Enter the camera IP."))
            return
        c = self.cfg
        c.host = self.host.text().strip()
        c.rtsp_user = self.rtsp_user.text().strip()
        c.rtsp_password = self.rtsp_pass.text()
        c.cloud_password = self.cloud_pass.text()
        c.stream = self.stream.currentData()
        c.invert_pan = self.inv_pan.isChecked()
        c.invert_tilt = self.inv_tilt.isChecked()
        c.use_keyring = self.keyring.isChecked()
        c.language = self.language.currentData()
        c.tray_enabled = self.tray_cb.isChecked()
        c.close_to_tray = self.close_to_tray_cb.isChecked()
        self.accept()


# --------------------------------------------------------------------------- main window
def _btn(text, tip=None, slot=None, checkable=False):
    b = QPushButton(text)
    if tip:
        b.setToolTip(tip)
    if slot:
        (b.toggled if checkable else b.clicked).connect(slot)
    b.setCheckable(checkable)
    return b


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Tapo C200")
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.cfg = config_mod.load()
        self.stream: CameraStream | None = None
        self.motion_watcher: MotionWatcher | None = None
        self.notifier = Notifier(app_icon=APP_ID)
        self._last_alert_at = {"motion": 0.0, "cry": 0.0}
        self.audio_player = AudioPlayer(self)
        self.audio_player.set_volume(self.cfg.volume)
        self.local_motion = LocalMotionDetector(self)
        self.local_motion.detected.connect(lambda _ratio: self._on_alert("motion"))
        self.local_motion_timer = QTimer(self, interval=200, timeout=self._check_local_motion)
        self.cry_detector = CryDetector(self)
        self.cry_detector.sensitivity = self.cfg.cry_sensitivity
        self.cry_detector.score.connect(self._on_cry_score)
        self.cry_detector.detected.connect(lambda _score: self._on_alert("cry"))
        self.cry_detector.error.connect(lambda msg: self.statusBar().showMessage(msg, 10000))
        self.cam = CameraController(self)
        self.cam.result.connect(self._on_result)
        self.cam.error.connect(self._on_error)
        self.cam.connected.connect(self._on_connected)
        self._updating = False
        self.restart_requested = False
        self._was_maximized = False
        self._quitting = False
        self._main_visible_before_pip = True
        self._restore_from_pip = False
        self.tray: TrayIcon | None = None

        self._build_ui()
        self._build_shortcuts()

        self.pip = PipWindow()
        if ICON_PATH.exists():
            self.pip.setWindowIcon(QIcon(str(ICON_PATH)))
        self.pip.restore_requested.connect(self.exit_pip)
        self.pip.closed.connect(self._pip_closed)
        self.pip.move_requested.connect(self.step)
        self.pip.audio_toggle_requested.connect(lambda: self.audio_cb.toggle())
        self.pip.set_audio_state(self.cfg.audio_enabled)
        self._apply_tray_settings()

        if self.cfg.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(self.cfg.window_geometry.encode()))
        else:
            self.resize(1280, 760)

        self.fps_timer = QTimer(self, interval=2000, timeout=self._update_fps)
        self.fps_timer.start()

        if self.cfg.host:
            QTimer.singleShot(0, self.start_all)
        else:
            QTimer.singleShot(200, self.open_settings)

    # ---------------- UI
    def _build_ui(self):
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
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 14, 14, 14)
        sl.setSpacing(10)

        self.conn_label = QLabel(tr("Disconnected"))
        self.conn_label.setObjectName("conn")
        self.conn_label.setWordWrap(True)
        sl.addWidget(self.conn_label)

        self.tabs = QTabWidget()
        control_tab = QWidget()
        control_tab.setObjectName("tabpage")
        control_layout = QVBoxLayout(control_tab)
        control_layout.setContentsMargins(0, 4, 0, 0)
        alerts_tab = QWidget()
        alerts_tab.setObjectName("tabpage")
        alerts_layout = QVBoxLayout(alerts_tab)
        alerts_layout.setContentsMargins(0, 4, 0, 0)
        self.tabs.addTab(control_tab, tr("Control"))
        self.tabs.addTab(alerts_tab, tr("Audio and alerts"))
        sl.addWidget(self.tabs)

        # --- PTZ
        g = QGroupBox(tr("Movement"))
        gl = QVBoxLayout(g)
        grid = QGridLayout()
        grid.setSpacing(6)
        dirs = {
            (0, 0): ("↖", -1, 1), (0, 1): ("↑", 0, 1), (0, 2): ("↗", 1, 1),
            (1, 0): ("←", -1, 0), (1, 2): ("→", 1, 0),
            (2, 0): ("↙", -1, -1), (2, 1): ("↓", 0, -1), (2, 2): ("↘", 1, -1),
        }
        for (r, c), (txt, dx, dy) in dirs.items():
            b = QPushButton(txt)
            b.setObjectName("dpad")
            b.setFixedSize(58, 50)
            b.setAutoRepeat(True)
            b.setAutoRepeatDelay(450)
            b.setAutoRepeatInterval(350)
            b.clicked.connect(lambda _=False, dx=dx, dy=dy: self.step(dx, dy))
            grid.addWidget(b, r, c)
        center = QPushButton("⟲")
        center.setObjectName("dpad")
        center.setFixedSize(58, 50)
        center.setToolTip(tr("Calibrate motor (returns to the reference position)"))
        center.clicked.connect(self.calibrate)
        grid.addWidget(center, 1, 1)
        wrap = QHBoxLayout()
        wrap.addStretch()
        wrap.addLayout(grid)
        wrap.addStretch()
        gl.addLayout(wrap)

        srow = QHBoxLayout()
        srow.addWidget(QLabel(tr("Step")))
        self.step_slider = QSlider(Qt.Horizontal)
        self.step_slider.setRange(2, 45)
        self.step_slider.setValue(self.cfg.step_degrees)
        self.step_lbl = QLabel(f"{self.cfg.step_degrees}°")
        self.step_lbl.setFixedWidth(32)
        self.step_slider.valueChanged.connect(self._step_changed)
        srow.addWidget(self.step_slider, 1)
        srow.addWidget(self.step_lbl)
        gl.addLayout(srow)

        self.aim_cb = QCheckBox(tr("Click on the video to aim"))
        self.aim_cb.setChecked(True)
        self.aim_cb.toggled.connect(lambda v: setattr(self.video, "aim_enabled", v))
        gl.addWidget(self.aim_cb)
        control_layout.addWidget(g)

        # --- presets
        g = QGroupBox(tr("Saved positions"))
        gl = QVBoxLayout(g)
        self.preset_list = QListWidget()
        self.preset_list.setMaximumHeight(90)
        self.preset_list.itemDoubleClicked.connect(lambda _i: self.goto_preset())
        gl.addWidget(self.preset_list)
        row = QHBoxLayout()
        row.addWidget(_btn(tr("Go"), tr("Move to the selected position"), self.goto_preset))
        row.addWidget(_btn(tr("Save current"), tr("Save the current position"), self.save_preset))
        row.addWidget(_btn(tr("Delete"), None, self.delete_preset))
        gl.addLayout(row)
        control_layout.addWidget(g)

        # --- switches
        g = QGroupBox(tr("Camera"))
        gl = QVBoxLayout(g)
        self.sw_privacy = QCheckBox(tr("Privacy mode"))
        self.sw_led = QCheckBox(tr("Status LED"))
        self.sw_motion = QCheckBox(tr("Motion detection"))
        self.sw_track = QCheckBox(tr("Auto tracking"))
        for w, key in (
            (self.sw_privacy, "privacy"), (self.sw_led, "led"),
            (self.sw_motion, "motion"), (self.sw_track, "autotrack"),
        ):
            w.toggled.connect(lambda v, key=key: self._toggle(key, v))
            gl.addWidget(w)
        nrow = QHBoxLayout()
        nrow.addWidget(QLabel(tr("Night vision")))
        self.night = QComboBox()
        self.night.addItem(tr("Auto"), "auto")
        self.night.addItem(tr("Always on"), "on")
        self.night.addItem(tr("Off"), "off")
        self.night.currentIndexChanged.connect(self._night_changed)
        nrow.addWidget(self.night, 1)
        gl.addLayout(nrow)
        control_layout.addWidget(g)
        control_layout.addStretch()

        self._build_alerts_tab(alerts_layout)

        # --- actions
        row = QGridLayout()
        self.snap_btn = _btn(tr("📷 Photo"), tr("Save image (Ctrl+S)"), self.snapshot)
        self.rec_btn = _btn(tr("⏺ Record"), tr("Record video (Ctrl+R)"), self.toggle_record)
        row.addWidget(self.snap_btn, 0, 0)
        row.addWidget(self.rec_btn, 0, 1)
        row.addWidget(_btn(tr("⛶ Full screen"), tr("F11 / double click"), self.toggle_fullscreen), 1, 0)
        row.addWidget(_btn(tr("⚙ Settings"), None, self.open_settings), 1, 1)
        row.addWidget(_btn("⧉ PiP", tr("Floating always-on-top video (Ctrl+P)"), self.enter_pip), 2, 0)
        row.addWidget(_btn(tr("↻ Reconnect"), None, self.start_all), 2, 1)
        row.addWidget(_btn(tr("⏻ Reboot camera"), None, self.reboot), 3, 0, 1, 2)
        sl.addLayout(row)
        sl.addStretch()

        hint = QLabel(tr("<small>Arrows/WASD move · F11 full screen · Ctrl+P PiP · Ctrl+M sound · Ctrl+S photo</small>"))
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        sl.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidget(side)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        for combo in side.findChildren(QComboBox):
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(6)
        scroll.setFixedWidth(340)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.sidebar = scroll
        root.addWidget(scroll)

        self.setCentralWidget(central)
        self.setStatusBar(QStatusBar())
        self.fps_label = QLabel()
        self.statusBar().addPermanentWidget(self.fps_label)
        self._set_controls_enabled(False)

    def _build_alerts_tab(self, layout: QVBoxLayout):
        cfg = self.cfg
        # --- audio
        g = QGroupBox(tr("Audio"))
        gl = QVBoxLayout(g)
        self.audio_cb = QCheckBox(tr("Play camera sound"))
        self.audio_cb.setChecked(cfg.audio_enabled)
        self.audio_cb.toggled.connect(self._audio_toggled)
        gl.addWidget(self.audio_cb)
        vrow = QHBoxLayout()
        vrow.addWidget(QLabel(tr("Volume")))
        self.volume_slider = QSlider(Qt.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(round(cfg.volume * 100))
        self.volume_slider.valueChanged.connect(self._volume_changed)
        vrow.addWidget(self.volume_slider, 1)
        gl.addLayout(vrow)
        layout.addWidget(g)

        # --- notifications
        g = QGroupBox(tr("Notifications"))
        gl = QVBoxLayout(g)
        self.notify_motion_cb = QCheckBox(tr("Motion detected"))
        self.notify_motion_cb.setChecked(cfg.notify_motion)
        self.notify_motion_cb.toggled.connect(self._alert_settings_changed)
        gl.addWidget(self.notify_motion_cb)

        mform = QFormLayout()
        mform.setContentsMargins(18, 0, 0, 0)
        self.motion_source = QComboBox()
        self.motion_source.addItem(tr("This computer"), "local")
        self.motion_source.addItem(tr("Camera (ONVIF)"), "camera")
        self.motion_source.setToolTip(
            tr(i18n.MOTION_SOURCE_TIP))
        self.motion_source.setCurrentIndex(max(0, self.motion_source.findData(cfg.motion_source)))
        self.motion_source.currentIndexChanged.connect(self._alert_settings_changed)
        mform.addRow(tr("Source"), self.motion_source)
        self.motion_sensitivity = QComboBox()
        self.motion_sensitivity.addItem(tr("High"), "high")
        self.motion_sensitivity.addItem(tr("Medium"), "medium")
        self.motion_sensitivity.addItem(tr("Low"), "low")
        self.motion_sensitivity.setCurrentIndex(
            max(0, self.motion_sensitivity.findData(cfg.motion_sensitivity)))
        self.motion_sensitivity.currentIndexChanged.connect(self._alert_settings_changed)
        mform.addRow(tr("Sensitivity"), self.motion_sensitivity)
        gl.addLayout(mform)

        self.notify_cry_cb = QCheckBox(tr("Baby crying"))
        self.notify_cry_cb.setChecked(cfg.notify_cry)
        self.notify_cry_cb.setToolTip(
            tr("Analyzes the camera audio on this computer with AI (YAMNet), without sending anything to the cloud."))
        self.notify_cry_cb.toggled.connect(self._alert_settings_changed)
        gl.addWidget(self.notify_cry_cb)

        cform = QFormLayout()
        cform.setContentsMargins(18, 0, 0, 0)
        self.cry_sensitivity = QComboBox()
        self.cry_sensitivity.addItem(tr("High"), "high")
        self.cry_sensitivity.addItem(tr("Medium"), "medium")
        self.cry_sensitivity.addItem(tr("Low"), "low")
        self.cry_sensitivity.setCurrentIndex(max(0, self.cry_sensitivity.findData(cfg.cry_sensitivity)))
        self.cry_sensitivity.currentIndexChanged.connect(self._alert_settings_changed)
        cform.addRow(tr("Sensitivity"), self.cry_sensitivity)
        self.cry_level = QLabel(tr("Crying level: —"))
        self.cry_level.setObjectName("hint")
        cform.addRow(self.cry_level)
        gl.addLayout(cform)

        self.alert_sound_cb = QCheckBox(tr("Play a sound on alerts"))
        self.alert_sound_cb.setChecked(cfg.alert_sound)
        self.alert_sound_cb.toggled.connect(self._alert_settings_changed)
        gl.addWidget(self.alert_sound_cb)

        krow = QHBoxLayout()
        krow.addWidget(QLabel(tr("Minimum interval")))
        self.cooldown = QSpinBox()
        self.cooldown.setRange(10, 3600)
        self.cooldown.setSuffix(" s")
        self.cooldown.setValue(cfg.alert_cooldown_s)
        self.cooldown.setToolTip(tr("Minimum time between two alerts of the same type"))
        self.cooldown.valueChanged.connect(self._alert_settings_changed)
        krow.addWidget(self.cooldown, 1)
        gl.addLayout(krow)
        gl.addWidget(_btn(tr("Test notification"), None, lambda: self._on_alert("test")))
        self.motion_status = QLabel("")
        self.motion_status.setObjectName("hint")
        self.motion_status.setWordWrap(True)
        gl.addWidget(self.motion_status)
        layout.addWidget(g)

        # --- event history
        g = QGroupBox(tr("Recent events"))
        gl = QVBoxLayout(g)
        self.event_list = QListWidget()
        self.event_list.setMinimumHeight(110)
        gl.addWidget(self.event_list)
        layout.addWidget(g)
        layout.addStretch()

    def _build_shortcuts(self):
        def add(keys, fn):
            a = QAction(self)
            a.setShortcuts([QKeySequence(k) for k in keys])
            a.setShortcutContext(Qt.WindowShortcut)
            a.triggered.connect(fn)
            self.addAction(a)

        add(["Left", "A"], lambda: self.step(-1, 0))
        add(["Right", "D"], lambda: self.step(1, 0))
        add(["Up", "W"], lambda: self.step(0, 1))
        add(["Down", "S"], lambda: self.step(0, -1))
        add(["F11", "F"], self.toggle_fullscreen)
        add(["Escape"], lambda: self.isFullScreen() and self.toggle_fullscreen())
        add(["Ctrl+S"], self.snapshot)
        add(["Ctrl+R"], self.toggle_record)
        add(["Ctrl+Q"], self.quit_app)
        add(["Ctrl+P"], self.enter_pip)
        add(["Ctrl+M"], lambda: self.audio_cb.toggle())

    def _set_controls_enabled(self, on: bool):
        for w in (self.sw_privacy, self.sw_led, self.sw_motion, self.sw_track, self.night,
                  self.preset_list):
            w.setEnabled(on)

    # ---------------- lifecycle
    def start_all(self):
        self.start_stream()
        self.cam.configure(self.cfg)
        self.conn_label.setText(tr("Connecting to the camera control…"))
        self.conn_label.setProperty("state", "pending")
        self._restyle(self.conn_label)
        self.cam.connect()
        self._restart_motion_watcher()
        self._apply_alert_settings()

    def start_stream(self):
        self._stop_stream()
        if not (self.cfg.host and self.cfg.rtsp_user):
            self.video.message = tr("Set the camera IP and account (⚙ Settings)")
            self.video.update()
            return
        if not ffmpeg_available():
            self.video.message = tr("Install ffmpeg: sudo apt install ffmpeg")
            self.video.update()
            return
        self.video.message = tr("Connecting…")
        self.video.set_image(None)
        stream = CameraStream(self.cfg.rtsp_url, parent=self)
        stream.frame_ready.connect(self.video.set_image)
        stream.frame_ready.connect(self.pip.set_image)
        stream.status.connect(self._video_status)
        stream.audio_chunk.connect(self.audio_player.feed)
        stream.audio_chunk.connect(self.cry_detector.feed)
        stream.recording_saved.connect(
            lambda path: self.statusBar().showMessage(tr("Video saved to {path}", path=path), 10000))
        stream.start()
        self.stream = stream
        self.audio_player.set_enabled(self.cfg.audio_enabled)

    def _stop_stream(self):
        if self.stream:
            if self.stream.recording:
                self._set_recording_ui(False)
            self.stream.stop()
            self.stream.deleteLater()
            self.stream = None

    def _video_status(self, msg):
        self.statusBar().showMessage(msg, 5000)
        if not self.video._img:
            self.video.message = msg
            self.video.update()

    def _update_fps(self):
        stream = self.stream
        if stream and stream.last_frame is not None:
            h, w = stream.last_frame.shape[:2]
            self.fps_label.setText(f"{w}×{h} · {stream.fps:.0f} fps")

    def _hides_to_tray(self) -> bool:
        return (not self._quitting and not self.restart_requested and self.tray is not None
                and self.tray.isVisible() and self.cfg.close_to_tray)

    def quit_app(self):
        self._quitting = True
        self.close()

    def closeEvent(self, ev):
        if self._hides_to_tray():
            ev.ignore()
            self.hide()
            if not self.cfg.extra.get("tray_hint_shown"):
                self.cfg.extra["tray_hint_shown"] = True
                self.notifier.notify(
                    "Tapo C200", tr("Still running in the system tray. Use the tray menu to quit."),
                    play_sound=False)
            return
        self.cfg.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        self.cfg.step_degrees = self.step_slider.value()
        self._save_pip_geometry()
        self.pip.blockSignals(True)
        self.pip.close()
        try:
            config_mod.save(self.cfg)
        except Exception:
            pass
        self._stop_stream()
        self.audio_player.set_enabled(False)
        self.cry_detector.stop()
        self.local_motion_timer.stop()
        if self.motion_watcher:
            self.motion_watcher.stop()
        self.cam.shutdown()
        if self.tray:
            self.tray.hide()
        super().closeEvent(ev)
        QApplication.quit()

    # ---------------- controller responses
    def _on_connected(self, ok: bool, msg: str):
        self.conn_label.setText(
            tr("● Connected — {info}" if ok else "● Control unavailable — {info}", info=msg))
        self.conn_label.setProperty("state", "ok" if ok else "err")
        self._restyle(self.conn_label)
        self._set_controls_enabled(ok)
        if ok:
            self.cam.load_state()

    def _on_result(self, tag: str, out):
        if tag == "state":
            self._apply_state(out)
        elif tag in ("preset_save", "preset_delete"):
            self.cam.submit("presets", lambda t: t.getPresets())
        elif tag == "presets":
            self._fill_presets(out)
        elif tag == "reboot":
            self.statusBar().showMessage(tr("Camera rebooting…"), 8000)
        elif tag == "calibrate":
            self.statusBar().showMessage(tr("Calibrating motor…"), 5000)

    def _on_error(self, tag: str, msg: str):
        self.statusBar().showMessage(tr("Error ({tag}): {message}", tag=tag, message=msg), 8000)
        if tag.startswith("set_"):
            self.cam.load_state()  # resync the switches

    def _apply_state(self, st: dict):
        self._updating = True
        try:
            for w, key in ((self.sw_privacy, "privacy"), (self.sw_led, "led"),
                           (self.sw_motion, "motion"), (self.sw_track, "autotrack")):
                v = st.get(key)
                w.setEnabled(v is not None)
                w.setChecked(bool(v))
            idx = self.night.findData(st.get("daynight"))
            self.night.setEnabled(idx >= 0)
            if idx >= 0:
                self.night.setCurrentIndex(idx)
            self._fill_presets(st.get("presets") or {})
        finally:
            self._updating = False

    def _fill_presets(self, presets: dict):
        self.preset_list.clear()
        for pid, name in sorted(presets.items(), key=lambda kv: str(kv[1]).lower()):
            it = QListWidgetItem(str(name))
            it.setData(Qt.UserRole, pid)
            self.preset_list.addItem(it)

    # ---------------- actions
    def _step_changed(self, v):
        self.step_lbl.setText(f"{v}°")
        self.cfg.step_degrees = v

    def step(self, dx, dy):
        s = self.step_slider.value()
        self.local_motion.suppress(4)
        self.cam.move(dx * s, dy * s)

    def _aim(self, nx, ny):
        # nx, ny in [-0.5, 0.5]; convert to approximate degrees using the FOV
        x = nx * self.cfg.hfov
        y = -ny * self.cfg.vfov
        if abs(x) < 1 and abs(y) < 1:
            return
        self.local_motion.suppress(5)
        self.cam.move(x, y)

    def calibrate(self):
        if QMessageBox.question(self, tr("Calibrate"), tr("Calibrate the motor? The camera will turn all the way around and come back.")) == QMessageBox.Yes:
            self.local_motion.suppress(60)
            self.cam.submit("calibrate", lambda t: t.calibrateMotor())

    def reboot(self):
        if QMessageBox.question(self, tr("Reboot"), tr("Reboot the camera?")) == QMessageBox.Yes:
            self.cam.submit("reboot", lambda t: t.reboot())

    def _toggle(self, key, on):
        if self._updating:
            return
        fns = {
            "privacy": lambda t: t.setPrivacyMode(on),
            "led": lambda t: t.setLEDEnabled(on),
            "motion": lambda t: t.setMotionDetection(on),
            "autotrack": lambda t: t.setAutoTrackTarget(on),
        }
        self.cam.submit(f"set_{key}", fns[key])

    def _night_changed(self, _i):
        if self._updating:
            return
        mode = self.night.currentData()
        self.cam.submit("set_night", lambda t: t.setDayNightMode(mode))

    def _selected_preset(self):
        it = self.preset_list.currentItem()
        return (it.data(Qt.UserRole), it.text()) if it else (None, None)

    def goto_preset(self):
        pid, _ = self._selected_preset()
        if pid is not None:
            self.local_motion.suppress(10)
            self.cam.submit("preset_go", lambda t: t.setPreset(pid))

    def save_preset(self):
        name, ok = QInputDialog.getText(self, tr("Save position"), tr("Position name:"))
        if ok and name.strip():
            n = name.strip()
            self.cam.submit("preset_save", lambda t: t.savePreset(n))

    def delete_preset(self):
        pid, name = self._selected_preset()
        if pid is not None and QMessageBox.question(
                self, tr("Delete"), tr("Delete the position “{name}”?", name=name)) == QMessageBox.Yes:
            self.cam.submit("preset_delete", lambda t: t.deletePreset(pid))

    def snapshot(self):
        frame = self.stream.last_frame if self.stream else None
        if frame is None:
            self.statusBar().showMessage(tr("No image to save"), 3000)
            return
        from .imaging import save_jpeg
        d = _user_folder(QStandardPaths.PicturesLocation) / "Tapo"
        d.mkdir(parents=True, exist_ok=True)
        path = d / time.strftime("tapo_%Y-%m-%d_%H-%M-%S.jpg")
        save_jpeg(frame, str(path), 95)
        self.statusBar().showMessage(tr("Photo saved to {path}", path=path), 6000)

    def toggle_record(self):
        if not self.stream:
            return
        if self.stream.recording:
            self.stream.stop_recording()
            self._set_recording_ui(False)
            self.statusBar().showMessage(tr("Finishing the video…"), 5000)
            return
        folder = _user_folder(QStandardPaths.MoviesLocation) / "Tapo"
        folder.mkdir(parents=True, exist_ok=True)
        self.stream.start_recording(folder / time.strftime("tapo_%Y-%m-%d_%H-%M-%S.mp4"))
        self._set_recording_ui(True)
        self.statusBar().showMessage(tr("Recording…"))

    def _set_recording_ui(self, recording: bool):
        self.rec_btn.setText(tr("⏹ Stop") if recording else tr("⏺ Record"))
        self.video.recording = recording
        self.pip.view.recording = recording
        self.video.update()
        if self.tray:
            self.tray.set_recording(recording)

    # ---------------- audio & alerts
    def _audio_toggled(self, on: bool):
        self.cfg.audio_enabled = on
        self.audio_player.set_enabled(on and self.stream is not None)
        self.pip.set_audio_state(on)
        if self.tray:
            self.tray.set_audio(on)

    def _volume_changed(self, value: int):
        self.cfg.volume = value / 100
        self.audio_player.set_volume(self.cfg.volume)

    def _alert_settings_changed(self, *_):
        cfg = self.cfg
        cfg.notify_motion = self.notify_motion_cb.isChecked()
        cfg.motion_source = self.motion_source.currentData()
        cfg.motion_sensitivity = self.motion_sensitivity.currentData()
        cfg.notify_cry = self.notify_cry_cb.isChecked()
        cfg.cry_sensitivity = self.cry_sensitivity.currentData()
        cfg.alert_sound = self.alert_sound_cb.isChecked()
        cfg.alert_cooldown_s = self.cooldown.value()
        self._apply_alert_settings()
        if self.tray:
            self.tray.set_motion_alerts(cfg.notify_motion)
            self.tray.set_cry_alerts(cfg.notify_cry)

    def _apply_alert_settings(self):
        cfg = self.cfg
        self.cry_detector.sensitivity = cfg.cry_sensitivity
        self.cry_sensitivity.setEnabled(cfg.notify_cry)
        if cfg.notify_cry and self.stream:
            self.cry_detector.start()
        else:
            self.cry_detector.stop()
            self.cry_level.setText(tr("Crying level: —"))
        self.motion_source.setEnabled(cfg.notify_motion)
        self.motion_sensitivity.setEnabled(cfg.notify_motion and cfg.motion_source == "local")
        self.local_motion.sensitivity = cfg.motion_sensitivity

        use_local = cfg.notify_motion and cfg.motion_source == "local"
        if use_local and not self.local_motion_timer.isActive():
            self.local_motion.reset()
            self.local_motion_timer.start()
        elif not use_local:
            self.local_motion_timer.stop()

        use_camera = cfg.notify_motion and cfg.motion_source == "camera"
        if use_camera and cfg.host and cfg.rtsp_user:
            if not self.motion_watcher:
                self._restart_motion_watcher()
        elif self.motion_watcher:
            self.motion_watcher.stop()
            self.motion_watcher = None
        if use_local:
            self.motion_status.setText(tr("Analyzing the video on this computer"))
        elif not use_camera:
            self.motion_status.setText("")

    def _restart_motion_watcher(self):
        if self.motion_watcher:
            self.motion_watcher.stop()
            self.motion_watcher = None
        cfg = self.cfg
        if not (cfg.notify_motion and cfg.motion_source == "camera" and cfg.host and cfg.rtsp_user):
            return
        watcher = MotionWatcher(cfg.host, cfg.rtsp_user, cfg.rtsp_password, self)
        watcher.motion.connect(lambda: self._on_alert("motion"))
        watcher.status.connect(self.motion_status.setText)
        watcher.start()
        self.motion_watcher = watcher

    def _check_local_motion(self):
        if self.stream:
            self.local_motion.process(self.stream.last_frame)

    def _on_cry_score(self, score: float):
        self.cry_level.setText(tr("Crying level: {percent}%", percent=f"{score * 100:.0f}"))

    def _on_alert(self, kind: str):
        now = time.monotonic()
        if kind != "test":
            if now - self._last_alert_at[kind] < self.cfg.alert_cooldown_s:
                return
            self._last_alert_at[kind] = now
        titles = {
            "motion": (tr("Motion detected"), tr("The camera detected motion.")),
            "cry": (tr("Baby crying"), tr("Baby crying detected in the camera audio.")),
            "test": (tr("Notification test"), tr("Tapo C200 notifications are working.")),
        }
        title, body = titles[kind]
        frame = self.stream.last_frame if self.stream else None
        image = save_event_snapshot(frame, kind)
        self.notifier.notify(title, body, image, urgent=(kind == "cry"),
                             play_sound=self.cfg.alert_sound)
        if kind != "test":
            item = QListWidgetItem(f"{time.strftime('%H:%M:%S')}  {title}")
            if image:
                item.setToolTip(image)
            self.event_list.insertItem(0, item)
            while self.event_list.count() > 50:
                self.event_list.takeItem(self.event_list.count() - 1)

    # ---------------- PiP
    def enter_pip(self):
        if self.pip.isVisible():
            return
        if self.isFullScreen():
            self.toggle_fullscreen()
        geo = self.cfg.extra.get("pip_geometry")
        if geo:
            self.pip.restoreGeometry(QByteArray.fromBase64(geo.encode()))
        else:
            scr = self.screen().availableGeometry()
            self.pip.resize(480, 270)
            self.pip.move(scr.right() - 480 - 24, scr.bottom() - 270 - 24)
        if self.video._img is not None:
            self.pip.view.set_image(self.video._img)
        self._was_maximized = self.isMaximized()
        self._main_visible_before_pip = self.isVisible()
        self._restore_from_pip = False
        self.pip.show()
        self.pip.raise_()
        self.pip.activateWindow()
        # Hide (not minimize) the main window: it leaves the taskbar and Alt+Tab,
        # so only the PiP window remains, like other PiP apps.
        self.hide()

    def exit_pip(self):
        """Close PiP and bring the main window back (⤢ / double click)."""
        self._restore_from_pip = True
        self.pip.close()

    def _pip_closed(self):
        self._save_pip_geometry()
        tray_active = self.tray is not None and self.tray.isVisible()
        if tray_active and not (self._restore_from_pip or self._main_visible_before_pip):
            return  # PiP was opened from the tray: go back to the tray
        self._show_main_window()

    def _show_main_window(self):
        if self._was_maximized:
            self.showMaximized()
        else:
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def _save_pip_geometry(self):
        if self.pip.isVisible():
            self.cfg.extra["pip_geometry"] = bytes(self.pip.saveGeometry().toBase64()).decode()

    # ---------------- system tray
    def _apply_tray_settings(self):
        wanted = self.cfg.tray_enabled and tray_available()
        if wanted and not self.tray:
            icon = self.windowIcon()
            tray = TrayIcon(icon, self)
            tray.toggle_window_requested.connect(self.toggle_main_window)
            tray.pip_requested.connect(self.enter_pip)
            tray.snapshot_requested.connect(self.snapshot)
            tray.record_requested.connect(self.toggle_record)
            tray.quit_requested.connect(self.quit_app)
            tray.audio_toggled.connect(self.audio_cb.setChecked)
            tray.motion_alerts_toggled.connect(self.notify_motion_cb.setChecked)
            tray.cry_alerts_toggled.connect(self.notify_cry_cb.setChecked)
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
                self._show_main_window()  # never leave the app without any window

    def toggle_main_window(self):
        if self.pip.isVisible():
            self.exit_pip()
        elif self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self._show_main_window()

    def showEvent(self, ev):
        super().showEvent(ev)
        if self.tray:
            self.tray.set_window_visible(True)

    def hideEvent(self, ev):
        super().hideEvent(ev)
        if self.tray:
            self.tray.set_window_visible(False)

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.sidebar.show()
            self.statusBar().show()
        else:
            self.sidebar.hide()
            self.statusBar().hide()
            self.showFullScreen()

    def open_settings(self):
        previous_language = i18n.resolve(self.cfg.language)
        dlg = SettingsDialog(self.cfg, self)
        if dlg.exec() != QDialog.Accepted:
            return
        config_mod.save(self.cfg)
        self._apply_tray_settings()
        if i18n.resolve(self.cfg.language) != previous_language:
            # Translate the question itself into the newly chosen language.
            i18n.set_language(self.cfg.language)
            answer = QMessageBox.question(
                self, tr("Restart required"),
                tr("The new language will be applied after restarting the app. Restart now?"))
            i18n.set_language(previous_language)
            if answer == QMessageBox.Yes:
                self.restart_requested = True
                self.close()
                return
        self.start_all()

    @staticmethod
    def _restyle(w):
        w.style().unpolish(w)
        w.style().polish(w)


STYLE = """
QMainWindow, QDialog, QMessageBox, #side { background: #15181d; }
QWidget { color: #e6e9ef; font-size: 10pt; }
QGroupBox { border: 1px solid #2a2f38; border-radius: 8px; margin-top: 10px; padding: 8px 8px 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: #8a94a6; }
QPushButton { background: #232831; border: 1px solid #2f3541; border-radius: 6px; padding: 6px 8px; }
QPushButton:hover { background: #2c323d; }
QPushButton:pressed, QPushButton:checked { background: #3b6fd8; border-color: #3b6fd8; }
QPushButton#dpad { font-size: 16pt; }
QListWidget, QComboBox, QLineEdit, QSpinBox { background: #1c2027; border: 1px solid #2f3541; border-radius: 6px; padding: 3px; }
QListWidget::item:selected { background: #3b6fd8; }
QCheckBox:disabled, QLabel:disabled, QComboBox:disabled, QSpinBox:disabled { color: #5b6372; }
QLabel#conn { padding: 8px; border-radius: 6px; background: #1c2027; }
QLabel#conn[state="ok"] { color: #46c37b; }
QLabel#conn[state="err"] { color: #f0a35e; }
QLabel#conn[state="pending"] { color: #8a94a6; }
QLabel#hint { color: #5b6372; }
QStatusBar { background: #101317; color: #8a94a6; }
QSlider::groove:horizontal { height: 4px; background: #2f3541; border-radius: 2px; }
QSlider::handle:horizontal { width: 14px; margin: -6px 0; border-radius: 7px; background: #3b6fd8; }
QScrollArea { background: #15181d; }
QTabWidget::pane { border: none; background: #15181d; }
QTabBar::tab { background: #1c2027; color: #8a94a6; padding: 6px 12px; border: 1px solid #2a2f38;
               border-bottom: none; border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 2px; }
QTabBar::tab:selected { background: #2c323d; color: #e6e9ef; }
#tabpage { background: #15181d; }
"""


def _dark_palette() -> QPalette:
    """Dark Fusion palette, so dialogs and popups match the main window."""
    palette = QPalette()
    colors = {
        QPalette.Window: "#15181d", QPalette.WindowText: "#e6e9ef",
        QPalette.Base: "#1c2027", QPalette.AlternateBase: "#232831",
        QPalette.Text: "#e6e9ef", QPalette.Button: "#232831", QPalette.ButtonText: "#e6e9ef",
        QPalette.ToolTipBase: "#232831", QPalette.ToolTipText: "#e6e9ef",
        QPalette.Highlight: "#3b6fd8", QPalette.HighlightedText: "#ffffff",
        QPalette.PlaceholderText: "#5b6372", QPalette.Link: "#6c9cff",
    }
    for role, color in colors.items():
        palette.setColor(role, QColor(color))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor("#5b6372"))
    return palette


def _user_folder(location) -> Path:
    """The user's XDG folder (e.g. ~/Pictures, ~/Imagens), as the desktop and Flatpak define it."""
    path = QStandardPaths.writableLocation(location)
    return Path(path) if path else Path.home()


def _use_bundled_tools():
    """Packaged builds ship their own ffmpeg in <app dir>/bin: put it first on PATH."""
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "bin")
    if os.environ.get("TAPO_TOOLS_DIR"):
        candidates.insert(0, Path(os.environ["TAPO_TOOLS_DIR"]))
    for folder in candidates:
        if (folder / "ffmpeg").exists():
            os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ.get('PATH', '')}"
            return


def _self_test() -> int:
    """Headless check used by the packaging scripts: imports, data files and ffmpeg."""
    import importlib
    import shutil
    import subprocess

    from .audio import MODEL_PATH, load_labels
    from .events import Notifier as _Notifier

    _use_bundled_tools()
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication(sys.argv[:1])
    failures = []

    def check(name, ok, detail=""):
        print(f"[{'ok' if ok else 'FAIL'}] {name} {detail}".rstrip())
        if not ok:
            failures.append(name)

    check("version", True, __version__)
    check("yamnet model", MODEL_PATH.exists() and "Baby cry, infant cry" in load_labels())
    from ai_edge_litert.interpreter import Interpreter
    interpreter = Interpreter(model_path=str(MODEL_PATH))
    interpreter.allocate_tensors()
    check("tflite runtime", True)
    check("sounds", all((_Notifier.SOUNDS_DIR / n).exists() for n in ("alert.wav", "chime.wav")))
    check("icon", ICON_PATH.exists())
    ffmpeg = shutil.which("ffmpeg")
    version = ""
    if ffmpeg:
        out = subprocess.run([ffmpeg, "-hide_banner", "-version"], capture_output=True, text=True)
        version = out.stdout.splitlines()[0] if out.stdout else ""
    check("ffmpeg", bool(ffmpeg), f"{ffmpeg} {version}")
    if ffmpeg:
        # Everything stream.py asks ffmpeg for (a minimal build could lack some of it).
        required = {
            "-bsfs": ("h264_mp4toannexb", "dump_extra"),
            "-decoders": ("h264", "pcm_alaw", "aac"),
            "-encoders": ("rawvideo", "pcm_s16le", "aac"),
            "-muxers": ("rawvideo", "s16le", "mpegts", "mp4"),
            "-demuxers": ("rtsp", "mpegts"),
            "-protocols": ("rtp", "tcp", "pipe", "file"),  # RTSP itself is a demuxer
        }
        for flag, names in required.items():
            listing = subprocess.run([ffmpeg, "-hide_banner", flag], capture_output=True, text=True).stdout
            words = set(listing.replace(",", " ").split())
            missing = [name for name in names if name not in words]
            check(f"ffmpeg {flag[1:]}", not missing, "missing: " + ", ".join(missing) if missing else "")
    for module in ("numpy", "pytapo", "requests", "keyring", "PySide6.QtMultimedia"):
        try:
            importlib.import_module(module)
            check(f"module {module}", True)
        except Exception as exc:  # report every missing module, not just the first
            check(f"module {module}", False, str(exc))
    import keyring
    check("keyring backend", True, keyring.get_keyring().__class__.__module__)
    app.quit()
    print("SELF-TEST", "FAILED: " + ", ".join(failures) if failures else "PASSED")
    return 1 if failures else 0


def main():
    if "--version" in sys.argv:
        print(f"{APP_NAME} {__version__}")
        return 0
    if "--self-test" in sys.argv:
        return _self_test()
    _use_bundled_tools()
    # On GNOME/Wayland native windows cannot stay "always on top"; under
    # XWayland (xcb) the PiP window floats as expected. TAPO_WAYLAND=1 disables this.
    if (os.environ.get("XDG_SESSION_TYPE") == "wayland" and "QT_QPA_PLATFORM" not in os.environ
            and os.environ.get("TAPO_WAYLAND") != "1"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"
    app = QApplication(sys.argv)
    i18n.set_language(config_mod.load().language)
    i18n.install_qt_translations(app)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)  # may keep running in the tray; quit is explicit
    app.setDesktopFileName(APP_ID)
    app.setStyle("Fusion")
    app.setPalette(_dark_palette())
    app.setStyleSheet(STYLE)
    window = MainWindow()
    window.show()
    exit_code = app.exec()
    if window.restart_requested:
        # Relaunch the same way we were started (applies the new language).
        if getattr(sys, "frozen", False):
            os.execv(sys.executable, [sys.executable])
        os.execv(sys.executable, [sys.executable, "-m", "tapo_c200"])
    return exit_code


if __name__ == "__main__":
    main()
