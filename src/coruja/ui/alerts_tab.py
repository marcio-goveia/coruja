"""The "Audio and alerts" tab: sound, notification settings and recent events."""

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import i18n
from ..config import CameraConfig, Config
from ..i18n import tr
from .widgets import make_button, make_combo

MAX_EVENTS = 50


def _sensitivity_items() -> list[tuple[str, str]]:
    return [(tr("High"), "high"), (tr("Medium"), "medium"), (tr("Low"), "low")]


class AlertsTab(QWidget):
    """Writes the audio/alert settings and announces each change.

    Sound, alert sound and the interval apply to every camera (`app_cfg`); which alerts
    run and their sensitivity belong to the camera shown (`cfg`).
    """

    audio_toggled = Signal(bool)
    volume_changed = Signal(float)  # 0..1
    alert_settings_changed = Signal()
    test_requested = Signal()

    def __init__(self, app_cfg: Config, cfg: CameraConfig, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("tabpage")
        self.app_cfg = app_cfg
        self.cfg = cfg
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addWidget(self._build_audio())
        layout.addWidget(self._build_notifications())
        layout.addWidget(self._build_shared_alerts())
        layout.addWidget(self._build_events())
        layout.addStretch()
        self._update_enabled_states()

    # ---------- construction
    def _build_audio(self) -> QGroupBox:
        group = QGroupBox(tr("Audio"))
        layout = QVBoxLayout(group)
        self.audio = QCheckBox(tr("Play camera sound"))
        self.audio.setChecked(self.app_cfg.audio_enabled)
        self.audio.toggled.connect(self._on_audio_toggled)
        layout.addWidget(self.audio)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Volume")))
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(round(self.app_cfg.volume * 100))
        self.volume.valueChanged.connect(self._on_volume_changed)
        row.addWidget(self.volume, 1)
        layout.addLayout(row)
        return group

    def _build_notifications(self) -> QGroupBox:
        cfg = self.cfg
        group = QGroupBox(tr("Alerts from this camera"))
        layout = QVBoxLayout(group)

        self.notify_motion = QCheckBox(tr("Motion detected"))
        self.notify_motion.setChecked(cfg.notify_motion)
        layout.addWidget(self.notify_motion)
        motion_form = QFormLayout()
        motion_form.setContentsMargins(18, 0, 0, 0)
        self.motion_source = make_combo(
            [(tr("This computer"), "local"), (tr("Camera (ONVIF)"), "camera")], cfg.motion_source
        )
        self.motion_source.setToolTip(tr(i18n.MOTION_SOURCE_TIP))
        motion_form.addRow(tr("Source"), self.motion_source)
        self.motion_sensitivity = make_combo(_sensitivity_items(), cfg.motion_sensitivity)
        motion_form.addRow(tr("Sensitivity"), self.motion_sensitivity)
        layout.addLayout(motion_form)

        self.notify_cry = QCheckBox(tr("Baby crying"))
        self.notify_cry.setChecked(cfg.notify_cry)
        self.notify_cry.setToolTip(tr(i18n.CRY_TIP))
        layout.addWidget(self.notify_cry)
        cry_form = QFormLayout()
        cry_form.setContentsMargins(18, 0, 0, 0)
        self.cry_sensitivity = make_combo(_sensitivity_items(), cfg.cry_sensitivity)
        cry_form.addRow(tr("Sensitivity"), self.cry_sensitivity)
        self.cry_level = QLabel(tr("Crying level: —"))
        self.cry_level.setObjectName("hint")
        cry_form.addRow(self.cry_level)
        layout.addLayout(cry_form)

        self.motion_status = QLabel("")
        self.motion_status.setObjectName("hint")
        self.motion_status.setWordWrap(True)
        layout.addWidget(self.motion_status)

        for checkbox in (self.notify_motion, self.notify_cry):
            checkbox.toggled.connect(self._on_settings_changed)
        for combo in (self.motion_source, self.motion_sensitivity, self.cry_sensitivity):
            combo.currentIndexChanged.connect(self._on_settings_changed)
        return group

    def _build_shared_alerts(self) -> QGroupBox:
        group = QGroupBox(tr("All cameras"))
        layout = QVBoxLayout(group)
        self.paused = QCheckBox(tr("Pause all alerts"))
        self.paused.setChecked(self.app_cfg.alerts_paused)
        layout.addWidget(self.paused)
        self.alert_sound = QCheckBox(tr("Play a sound on alerts"))
        self.alert_sound.setChecked(self.app_cfg.alert_sound)
        layout.addWidget(self.alert_sound)

        cooldown_row = QHBoxLayout()
        cooldown_row.addWidget(QLabel(tr("Minimum interval")))
        self.cooldown = QSpinBox()
        self.cooldown.setRange(10, 3600)
        self.cooldown.setSuffix(" s")
        self.cooldown.setValue(self.app_cfg.alert_cooldown_s)
        self.cooldown.setToolTip(tr("Minimum time between two alerts of the same type"))
        cooldown_row.addWidget(self.cooldown, 1)
        layout.addLayout(cooldown_row)
        layout.addWidget(make_button(tr("Test notification"), None, self.test_requested.emit))
        self.paused.toggled.connect(self._on_settings_changed)
        self.alert_sound.toggled.connect(self._on_settings_changed)
        self.cooldown.valueChanged.connect(self._on_settings_changed)
        return group

    def _build_events(self) -> QGroupBox:
        group = QGroupBox(tr("Recent events"))
        layout = QVBoxLayout(group)
        self.events = QListWidget()
        self.events.setMinimumHeight(110)
        layout.addWidget(self.events)
        return group

    # ---------- changes made by the user
    def _on_audio_toggled(self, enabled: bool) -> None:
        self.app_cfg.audio_enabled = enabled
        self.audio_toggled.emit(enabled)

    def _on_volume_changed(self, value: int) -> None:
        self.app_cfg.volume = value / 100
        self.volume_changed.emit(self.app_cfg.volume)

    def _on_settings_changed(self, *_args: object) -> None:
        cfg = self.cfg
        cfg.notify_motion = self.notify_motion.isChecked()
        cfg.motion_source = self.motion_source.currentData()
        cfg.motion_sensitivity = self.motion_sensitivity.currentData()
        cfg.notify_cry = self.notify_cry.isChecked()
        cfg.cry_sensitivity = self.cry_sensitivity.currentData()
        self.app_cfg.alerts_paused = self.paused.isChecked()
        self.app_cfg.alert_sound = self.alert_sound.isChecked()
        self.app_cfg.alert_cooldown_s = self.cooldown.value()
        self._update_enabled_states()
        self.alert_settings_changed.emit()

    def _update_enabled_states(self) -> None:
        cfg = self.cfg
        self.motion_source.setEnabled(cfg.notify_motion)
        self.motion_sensitivity.setEnabled(cfg.notify_motion and cfg.motion_source == "local")
        self.cry_sensitivity.setEnabled(cfg.notify_cry)

    # ---------- changes from elsewhere (tray, shortcuts) and status
    def toggle_audio(self) -> None:
        self.audio.toggle()

    def set_audio_enabled(self, enabled: bool) -> None:
        self.audio.setChecked(enabled)

    def set_alerts_paused(self, paused: bool) -> None:
        self.paused.setChecked(paused)

    def show_cry_score(self, score: float) -> None:
        self.cry_level.setText(tr("Crying level: {percent}%", percent=f"{score * 100:.0f}"))

    def clear_cry_score(self) -> None:
        self.cry_level.setText(tr("Crying level: —"))

    def set_motion_status(self, text: str) -> None:
        self.motion_status.setText(text)

    def set_events(self, events: list[tuple[float, str, str]]) -> None:
        """The camera's history, newest first: (time, title, snapshot path)."""
        self.events.clear()
        for when, title, image_path in reversed(events[:MAX_EVENTS]):
            self.add_event(title, image_path, when)

    def add_event(self, title: str, image_path: str = "", when: float | None = None) -> None:
        item = QListWidgetItem(f"{time.strftime('%H:%M:%S', time.localtime(when))}  {title}")
        if image_path:
            item.setToolTip(image_path)
        self.events.insertItem(0, item)
        while self.events.count() > MAX_EVENTS:
            self.events.takeItem(self.events.count() - 1)
