"""Main window of Tapo C200 Control."""

import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QFrame, QGridLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QScrollArea,
    QSlider, QSpinBox, QStatusBar, QTabWidget, QVBoxLayout, QWidget,
)

from . import config as config_mod
from .camera import CameraController
from .pip import PipWindow
from .audio import AudioPlayer, CryDetector
from .events import LocalMotionDetector, MotionWatcher, Notifier, save_event_snapshot
from .stream import CameraStream, ffmpeg_available
from .video import VideoView

ICON_PATH = Path(__file__).resolve().parent / "icon.svg"


# --------------------------------------------------------------------------- config
class SettingsDialog(QDialog):
    def __init__(self, cfg: config_mod.Config, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configurações da câmera")
        self.cfg = cfg
        f = QFormLayout(self)

        self.host = QLineEdit(cfg.host)
        self.host.setPlaceholderText("ex.: 192.168.0.50")
        self.rtsp_user = QLineEdit(cfg.rtsp_user)
        self.rtsp_pass = QLineEdit(cfg.rtsp_password)
        self.rtsp_pass.setEchoMode(QLineEdit.Password)
        self.cloud_pass = QLineEdit(cfg.cloud_password)
        self.cloud_pass.setEchoMode(QLineEdit.Password)
        self.stream = QComboBox()
        self.stream.addItem("Alta (stream1 – 1080p)", "stream1")
        self.stream.addItem("Baixa (stream2 – 360p)", "stream2")
        self.stream.setCurrentIndex(0 if cfg.stream == "stream1" else 1)
        self.inv_pan = QCheckBox("Inverter horizontal")
        self.inv_pan.setChecked(cfg.invert_pan)
        self.inv_tilt = QCheckBox("Inverter vertical (câmera de cabeça para baixo)")
        self.inv_tilt.setChecked(cfg.invert_tilt)
        self.keyring = QCheckBox("Guardar senhas no chaveiro do sistema")
        self.keyring.setChecked(cfg.use_keyring)

        hint = QLabel(
            "<small><b>Conta da câmera</b>: criada no app Tapo em Configurações da câmera › "
            "Configurações avançadas › Conta da câmera (é a mesma do RTSP).<br>"
            "<b>Senha da conta Tapo</b>: a senha do seu login TP-Link/Tapo; necessária para "
            "mover a câmera. Em firmwares recentes ative também <i>Eu › Tapo Lab › "
            "Compatibilidade com terceiros</i>.</small>"
        )
        hint.setWordWrap(True)
        hint.setMinimumWidth(420)

        f.addRow("IP da câmera", self.host)
        f.addRow("Usuário (conta da câmera)", self.rtsp_user)
        f.addRow("Senha (conta da câmera)", self.rtsp_pass)
        f.addRow("Senha da conta Tapo", self.cloud_pass)
        f.addRow("Qualidade do vídeo", self.stream)
        f.addRow("", self.inv_pan)
        f.addRow("", self.inv_tilt)
        f.addRow("", self.keyring)
        f.addRow(hint)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _accept(self):
        if not self.host.text().strip():
            QMessageBox.warning(self, "Faltando", "Informe o IP da câmera.")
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
        self.notifier = Notifier()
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

        self.conn_label = QLabel("Desconectado")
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
        self.tabs.addTab(control_tab, "Controle")
        self.tabs.addTab(alerts_tab, "Áudio e alertas")
        sl.addWidget(self.tabs)

        # --- PTZ
        g = QGroupBox("Movimento")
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
        center.setToolTip("Calibrar motor (volta à posição de referência)")
        center.clicked.connect(self.calibrate)
        grid.addWidget(center, 1, 1)
        wrap = QHBoxLayout()
        wrap.addStretch()
        wrap.addLayout(grid)
        wrap.addStretch()
        gl.addLayout(wrap)

        srow = QHBoxLayout()
        srow.addWidget(QLabel("Passo"))
        self.step_slider = QSlider(Qt.Horizontal)
        self.step_slider.setRange(2, 45)
        self.step_slider.setValue(self.cfg.step_degrees)
        self.step_lbl = QLabel(f"{self.cfg.step_degrees}°")
        self.step_lbl.setFixedWidth(32)
        self.step_slider.valueChanged.connect(self._step_changed)
        srow.addWidget(self.step_slider, 1)
        srow.addWidget(self.step_lbl)
        gl.addLayout(srow)

        self.aim_cb = QCheckBox("Clicar no vídeo para mirar")
        self.aim_cb.setChecked(True)
        self.aim_cb.toggled.connect(lambda v: setattr(self.video, "aim_enabled", v))
        gl.addWidget(self.aim_cb)
        control_layout.addWidget(g)

        # --- presets
        g = QGroupBox("Posições salvas")
        gl = QVBoxLayout(g)
        self.preset_list = QListWidget()
        self.preset_list.setMaximumHeight(90)
        self.preset_list.itemDoubleClicked.connect(lambda _i: self.goto_preset())
        gl.addWidget(self.preset_list)
        row = QHBoxLayout()
        row.addWidget(_btn("Ir", "Mover para a posição selecionada", self.goto_preset))
        row.addWidget(_btn("Salvar atual", "Salvar a posição atual", self.save_preset))
        row.addWidget(_btn("Excluir", None, self.delete_preset))
        gl.addLayout(row)
        control_layout.addWidget(g)

        # --- switches
        g = QGroupBox("Câmera")
        gl = QVBoxLayout(g)
        self.sw_privacy = QCheckBox("Modo privacidade")
        self.sw_led = QCheckBox("LED de status")
        self.sw_motion = QCheckBox("Detecção de movimento")
        self.sw_track = QCheckBox("Rastreamento automático")
        for w, key in (
            (self.sw_privacy, "privacy"), (self.sw_led, "led"),
            (self.sw_motion, "motion"), (self.sw_track, "autotrack"),
        ):
            w.toggled.connect(lambda v, key=key: self._toggle(key, v))
            gl.addWidget(w)
        nrow = QHBoxLayout()
        nrow.addWidget(QLabel("Visão noturna"))
        self.night = QComboBox()
        self.night.addItem("Automática", "auto")
        self.night.addItem("Sempre ligada", "on")
        self.night.addItem("Desligada", "off")
        self.night.currentIndexChanged.connect(self._night_changed)
        nrow.addWidget(self.night, 1)
        gl.addLayout(nrow)
        control_layout.addWidget(g)
        control_layout.addStretch()

        self._build_alerts_tab(alerts_layout)

        # --- actions
        row = QGridLayout()
        self.snap_btn = _btn("📷 Foto", "Salvar imagem (Ctrl+S)", self.snapshot)
        self.rec_btn = _btn("⏺ Gravar", "Gravar vídeo (Ctrl+R)", self.toggle_record)
        row.addWidget(self.snap_btn, 0, 0)
        row.addWidget(self.rec_btn, 0, 1)
        row.addWidget(_btn("⛶ Tela cheia", "F11 / duplo clique", self.toggle_fullscreen), 1, 0)
        row.addWidget(_btn("⚙ Configurar", None, self.open_settings), 1, 1)
        row.addWidget(_btn("⧉ PiP", "Vídeo flutuante sempre no topo (Ctrl+P)", self.enter_pip), 2, 0)
        row.addWidget(_btn("↻ Reconectar", None, self.start_all), 2, 1)
        row.addWidget(_btn("⏻ Reiniciar câm.", None, self.reboot), 3, 0, 1, 2)
        sl.addLayout(row)
        sl.addStretch()

        hint = QLabel("<small>Setas/WASD movem · F11 tela cheia · Ctrl+P PiP · Ctrl+M som · Ctrl+S foto</small>")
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
        g = QGroupBox("Áudio")
        gl = QVBoxLayout(g)
        self.audio_cb = QCheckBox("Ouvir o som da câmera")
        self.audio_cb.setChecked(cfg.audio_enabled)
        self.audio_cb.toggled.connect(self._audio_toggled)
        gl.addWidget(self.audio_cb)
        vrow = QHBoxLayout()
        vrow.addWidget(QLabel("Volume"))
        self.volume_slider = QSlider(Qt.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(round(cfg.volume * 100))
        self.volume_slider.valueChanged.connect(self._volume_changed)
        vrow.addWidget(self.volume_slider, 1)
        gl.addLayout(vrow)
        layout.addWidget(g)

        # --- notifications
        g = QGroupBox("Notificações")
        gl = QVBoxLayout(g)
        self.notify_motion_cb = QCheckBox("Movimento detectado")
        self.notify_motion_cb.setChecked(cfg.notify_motion)
        self.notify_motion_cb.toggled.connect(self._alert_settings_changed)
        gl.addWidget(self.notify_motion_cb)

        mform = QFormLayout()
        mform.setContentsMargins(18, 0, 0, 0)
        self.motion_source = QComboBox()
        self.motion_source.addItem("Este computador", "local")
        self.motion_source.addItem("Câmera (ONVIF)", "camera")
        self.motion_source.setToolTip(
            "Este computador: analisa o vídeo aqui (ignora o giro da câmera).\n"
            "Câmera: usa a detecção da própria câmera via ONVIF (precisa estar ligada na aba "
            "Controle; em alguns firmwares da C200 esses eventos não chegam).")
        self.motion_source.setCurrentIndex(max(0, self.motion_source.findData(cfg.motion_source)))
        self.motion_source.currentIndexChanged.connect(self._alert_settings_changed)
        mform.addRow("Fonte", self.motion_source)
        self.motion_sensitivity = QComboBox()
        self.motion_sensitivity.addItem("Alta", "high")
        self.motion_sensitivity.addItem("Média", "medium")
        self.motion_sensitivity.addItem("Baixa", "low")
        self.motion_sensitivity.setCurrentIndex(
            max(0, self.motion_sensitivity.findData(cfg.motion_sensitivity)))
        self.motion_sensitivity.currentIndexChanged.connect(self._alert_settings_changed)
        mform.addRow("Sensibilidade", self.motion_sensitivity)
        gl.addLayout(mform)

        self.notify_cry_cb = QCheckBox("Bebê chorando")
        self.notify_cry_cb.setChecked(cfg.notify_cry)
        self.notify_cry_cb.setToolTip(
            "Analisa o áudio da câmera neste computador com IA (YAMNet), sem enviar nada à nuvem.")
        self.notify_cry_cb.toggled.connect(self._alert_settings_changed)
        gl.addWidget(self.notify_cry_cb)

        cform = QFormLayout()
        cform.setContentsMargins(18, 0, 0, 0)
        self.cry_sensitivity = QComboBox()
        self.cry_sensitivity.addItem("Alta", "high")
        self.cry_sensitivity.addItem("Média", "medium")
        self.cry_sensitivity.addItem("Baixa", "low")
        self.cry_sensitivity.setCurrentIndex(max(0, self.cry_sensitivity.findData(cfg.cry_sensitivity)))
        self.cry_sensitivity.currentIndexChanged.connect(self._alert_settings_changed)
        cform.addRow("Sensibilidade", self.cry_sensitivity)
        self.cry_level = QLabel("Nível de choro: —")
        self.cry_level.setObjectName("hint")
        cform.addRow(self.cry_level)
        gl.addLayout(cform)

        self.alert_sound_cb = QCheckBox("Tocar som no alerta")
        self.alert_sound_cb.setChecked(cfg.alert_sound)
        self.alert_sound_cb.toggled.connect(self._alert_settings_changed)
        gl.addWidget(self.alert_sound_cb)

        krow = QHBoxLayout()
        krow.addWidget(QLabel("Intervalo mínimo"))
        self.cooldown = QSpinBox()
        self.cooldown.setRange(10, 3600)
        self.cooldown.setSuffix(" s")
        self.cooldown.setValue(cfg.alert_cooldown_s)
        self.cooldown.setToolTip("Tempo mínimo entre dois alertas do mesmo tipo")
        self.cooldown.valueChanged.connect(self._alert_settings_changed)
        krow.addWidget(self.cooldown, 1)
        gl.addLayout(krow)
        gl.addWidget(_btn("Testar notificação", None, lambda: self._on_alert("test")))
        self.motion_status = QLabel("")
        self.motion_status.setObjectName("hint")
        self.motion_status.setWordWrap(True)
        gl.addWidget(self.motion_status)
        layout.addWidget(g)

        # --- event history
        g = QGroupBox("Eventos recentes")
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
        add(["Ctrl+Q"], self.close)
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
        self.conn_label.setText("Conectando ao controle…")
        self.conn_label.setProperty("state", "pending")
        self._restyle(self.conn_label)
        self.cam.connect()
        self._restart_motion_watcher()
        self._apply_alert_settings()

    def start_stream(self):
        self._stop_stream()
        if not (self.cfg.host and self.cfg.rtsp_user):
            self.video.message = "Configure IP e conta da câmera (⚙ Configurar)"
            self.video.update()
            return
        if not ffmpeg_available():
            self.video.message = "Instale o ffmpeg: sudo apt install ffmpeg"
            self.video.update()
            return
        self.video.message = "Conectando…"
        self.video.set_image(None)
        stream = CameraStream(self.cfg.rtsp_url, parent=self)
        stream.frame_ready.connect(self.video.set_image)
        stream.frame_ready.connect(self.pip.set_image)
        stream.status.connect(self._video_status)
        stream.audio_chunk.connect(self.audio_player.feed)
        stream.audio_chunk.connect(self.cry_detector.feed)
        stream.recording_saved.connect(
            lambda path: self.statusBar().showMessage(f"Vídeo salvo em {path}", 10000))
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

    def closeEvent(self, ev):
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
        super().closeEvent(ev)

    # ---------------- controller responses
    def _on_connected(self, ok: bool, msg: str):
        self.conn_label.setText(("● Conectado — " if ok else "● Controle indisponível — ") + msg)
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
            self.statusBar().showMessage("Câmera reiniciando…", 8000)
        elif tag == "calibrate":
            self.statusBar().showMessage("Calibrando motor…", 5000)

    def _on_error(self, tag: str, msg: str):
        self.statusBar().showMessage(f"Erro ({tag}): {msg}", 8000)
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
        if QMessageBox.question(self, "Calibrar", "Calibrar o motor? A câmera vai girar "
                                "completamente e voltar.") == QMessageBox.Yes:
            self.local_motion.suppress(60)
            self.cam.submit("calibrate", lambda t: t.calibrateMotor())

    def reboot(self):
        if QMessageBox.question(self, "Reiniciar", "Reiniciar a câmera?") == QMessageBox.Yes:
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
        name, ok = QInputDialog.getText(self, "Salvar posição", "Nome da posição:")
        if ok and name.strip():
            n = name.strip()
            self.cam.submit("preset_save", lambda t: t.savePreset(n))

    def delete_preset(self):
        pid, name = self._selected_preset()
        if pid is not None and QMessageBox.question(
                self, "Excluir", f"Excluir a posição “{name}”?") == QMessageBox.Yes:
            self.cam.submit("preset_delete", lambda t: t.deletePreset(pid))

    def snapshot(self):
        frame = self.stream.last_frame if self.stream else None
        if frame is None:
            self.statusBar().showMessage("Sem imagem para salvar", 3000)
            return
        import cv2
        d = Path.home() / "Imagens" if (Path.home() / "Imagens").exists() else Path.home() / "Pictures"
        d = d / "Tapo"
        d.mkdir(parents=True, exist_ok=True)
        path = d / time.strftime("tapo_%Y-%m-%d_%H-%M-%S.jpg")
        cv2.imwrite(str(path), frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
        self.statusBar().showMessage(f"Foto salva em {path}", 6000)

    def toggle_record(self):
        if not self.stream:
            return
        if self.stream.recording:
            self.stream.stop_recording()
            self._set_recording_ui(False)
            self.statusBar().showMessage("Finalizando o vídeo…", 5000)
            return
        base = Path.home() / "Vídeos" if (Path.home() / "Vídeos").exists() else Path.home() / "Videos"
        folder = base / "Tapo"
        folder.mkdir(parents=True, exist_ok=True)
        self.stream.start_recording(folder / time.strftime("tapo_%Y-%m-%d_%H-%M-%S.mp4"))
        self._set_recording_ui(True)
        self.statusBar().showMessage("Gravando…")

    def _set_recording_ui(self, recording: bool):
        self.rec_btn.setText("⏹ Parar" if recording else "⏺ Gravar")
        self.video.recording = recording
        self.pip.view.recording = recording
        self.video.update()

    # ---------------- audio & alerts
    def _audio_toggled(self, on: bool):
        self.cfg.audio_enabled = on
        self.audio_player.set_enabled(on and self.stream is not None)
        self.pip.set_audio_state(on)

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

    def _apply_alert_settings(self):
        cfg = self.cfg
        self.cry_detector.sensitivity = cfg.cry_sensitivity
        self.cry_sensitivity.setEnabled(cfg.notify_cry)
        if cfg.notify_cry and self.stream:
            self.cry_detector.start()
        else:
            self.cry_detector.stop()
            self.cry_level.setText("Nível de choro: —")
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
            self.motion_status.setText("Analisando o vídeo neste computador")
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
        self.cry_level.setText(f"Nível de choro: {score * 100:.0f}%")

    def _on_alert(self, kind: str):
        now = time.monotonic()
        if kind != "test":
            if now - self._last_alert_at[kind] < self.cfg.alert_cooldown_s:
                return
            self._last_alert_at[kind] = now
        titles = {
            "motion": ("Movimento detectado", "A câmera detectou movimento."),
            "cry": ("Bebê chorando", "Choro de bebê detectado no áudio da câmera."),
            "test": ("Teste de notificação", "As notificações do Tapo C200 estão funcionando."),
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
        self.pip.show()
        self.pip.raise_()
        self.showMinimized()

    def exit_pip(self):
        self.pip.close()

    def _pip_closed(self):
        self._save_pip_geometry()
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _save_pip_geometry(self):
        if self.pip.isVisible():
            self.cfg.extra["pip_geometry"] = bytes(self.pip.saveGeometry().toBase64()).decode()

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
        dlg = SettingsDialog(self.cfg, self)
        if dlg.exec() == QDialog.Accepted:
            config_mod.save(self.cfg)
            self.start_all()

    @staticmethod
    def _restyle(w):
        w.style().unpolish(w)
        w.style().polish(w)


STYLE = """
QMainWindow, #side { background: #15181d; }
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


def main():
    # On GNOME/Wayland native windows cannot stay "always on top"; under
    # XWayland (xcb) the PiP window floats as expected. TAPO_WAYLAND=1 disables this.
    if (os.environ.get("XDG_SESSION_TYPE") == "wayland" and "QT_QPA_PLATFORM" not in os.environ
            and os.environ.get("TAPO_WAYLAND") != "1"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"
    app = QApplication(sys.argv)
    app.setApplicationName("Tapo C200")
    app.setDesktopFileName("tapo-c200")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
