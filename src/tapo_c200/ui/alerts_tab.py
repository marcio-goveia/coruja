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
from ..config import Config
from ..i18n import tr
from .widgets import make_button, make_combo

MAX_EVENTS = 50


def _sensitivity_items() -> list[tuple[str, str]]:
    return [(tr("High"), "high"), (tr("Medium"), "medium"), (tr("Low"), "low")]


class AlertsTab(QWidget):
    """Writes the audio/alert settings into `cfg` and announces each change."""

    audio_toggled = Signal(bool)
    volume_changed = Signal(float)  # 0..1
    alert_settings_changed = Signal()
    test_requested = Signal()

    def __init__(self, cfg: Config, cry_supported: bool = True, parent: QWidget | None = None):
        super().__init__(parent)
        self.cry_supported = cry_supported
        self.setObjectName("tabpage")
        self.cfg = cfg
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addWidget(self._build_audio())
        layout.addWidget(self._build_notifications())
        layout.addWidget(self._build_events())
        layout.addStretch()
        self._update_enabled_states()

    # ---------- construction
    def _build_audio(self) -> QGroupBox:
        group = QGroupBox(tr("Audio"))
        layout = QVBoxLayout(group)
        self.audio = QCheckBox(tr("Play camera sound"))
        self.audio.setChecked(self.cfg.audio_enabled)
        self.audio.toggled.connect(self._on_audio_toggled)
        layout.addWidget(self.audio)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Volume")))
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(round(self.cfg.volume * 100))
        self.volume.valueChanged.connect(self._on_volume_changed)
        row.addWidget(self.volume, 1)
        layout.addLayout(row)
        return group

    def _build_notifications(self) -> QGroupBox:
        cfg = self.cfg
        group = QGroupBox(tr("Notifications"))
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
        if self.cry_supported:
            self.notify_cry.setToolTip(tr(i18n.CRY_TIP))
        else:
            self.notify_cry.setEnabled(False)
            self.notify_cry.setToolTip(tr("Crying detection is not available on this computer."))
        layout.addWidget(self.notify_cry)
        cry_form = QFormLayout()
        cry_form.setContentsMargins(18, 0, 0, 0)
        self.cry_sensitivity = make_combo(_sensitivity_items(), cfg.cry_sensitivity)
        cry_form.addRow(tr("Sensitivity"), self.cry_sensitivity)
        self.cry_level = QLabel(tr("Crying level: —"))
        self.cry_level.setObjectName("hint")
        cry_form.addRow(self.cry_level)
        layout.addLayout(cry_form)

        self.alert_sound = QCheckBox(tr("Play a sound on alerts"))
        self.alert_sound.setChecked(cfg.alert_sound)
        layout.addWidget(self.alert_sound)

        cooldown_row = QHBoxLayout()
        cooldown_row.addWidget(QLabel(tr("Minimum interval")))
        self.cooldown = QSpinBox()
        self.cooldown.setRange(10, 3600)
        self.cooldown.setSuffix(" s")
        self.cooldown.setValue(cfg.alert_cooldown_s)
        self.cooldown.setToolTip(tr("Minimum time between two alerts of the same type"))
        cooldown_row.addWidget(self.cooldown, 1)
        layout.addLayout(cooldown_row)
        layout.addWidget(make_button(tr("Test notification"), None, self.test_requested.emit))

        self.motion_status = QLabel("")
        self.motion_status.setObjectName("hint")
        self.motion_status.setWordWrap(True)
        layout.addWidget(self.motion_status)

        for checkbox in (self.notify_motion, self.notify_cry, self.alert_sound):
            checkbox.toggled.connect(self._on_settings_changed)
        for combo in (self.motion_source, self.motion_sensitivity, self.cry_sensitivity):
            combo.currentIndexChanged.connect(self._on_settings_changed)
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
        self.cfg.audio_enabled = enabled
        self.audio_toggled.emit(enabled)

    def _on_volume_changed(self, value: int) -> None:
        self.cfg.volume = value / 100
        self.volume_changed.emit(self.cfg.volume)

    def _on_settings_changed(self, *_args: object) -> None:
        cfg = self.cfg
        cfg.notify_motion = self.notify_motion.isChecked()
        cfg.motion_source = self.motion_source.currentData()
        cfg.motion_sensitivity = self.motion_sensitivity.currentData()
        cfg.notify_cry = self.notify_cry.isChecked()
        cfg.cry_sensitivity = self.cry_sensitivity.currentData()
        cfg.alert_sound = self.alert_sound.isChecked()
        cfg.alert_cooldown_s = self.cooldown.value()
        self._update_enabled_states()
        self.alert_settings_changed.emit()

    def _update_enabled_states(self) -> None:
        cfg = self.cfg
        self.motion_source.setEnabled(cfg.notify_motion)
        self.motion_sensitivity.setEnabled(cfg.notify_motion and cfg.motion_source == "local")
        self.cry_sensitivity.setEnabled(cfg.notify_cry and self.cry_supported)

    # ---------- changes from elsewhere (tray, shortcuts) and status
    def toggle_audio(self) -> None:
        self.audio.toggle()

    def set_audio_enabled(self, enabled: bool) -> None:
        self.audio.setChecked(enabled)

    def set_motion_alerts(self, enabled: bool) -> None:
        self.notify_motion.setChecked(enabled)

    def set_cry_alerts(self, enabled: bool) -> None:
        self.notify_cry.setChecked(enabled)

    def show_cry_score(self, score: float) -> None:
        self.cry_level.setText(tr("Crying level: {percent}%", percent=f"{score * 100:.0f}"))

    def clear_cry_score(self) -> None:
        self.cry_level.setText(tr("Crying level: —"))

    def set_motion_status(self, text: str) -> None:
        self.motion_status.setText(text)

    def add_event(self, title: str, image_path: str = "") -> None:
        item = QListWidgetItem(f"{time.strftime('%H:%M:%S')}  {title}")
        if image_path:
            item.setToolTip(image_path)
        self.events.insertItem(0, item)
        while self.events.count() > MAX_EVENTS:
            self.events.takeItem(self.events.count() - 1)
