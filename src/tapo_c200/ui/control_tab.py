"""The "Control" tab: pan/tilt pad, saved positions and camera switches.

The tab knows nothing about the camera: it emits requests and shows the state it is given.
"""

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from .widgets import make_button, make_combo

# Pad layout: (row, column) -> (label, dx, dy)
_PAD = {
    (0, 0): ("↖", -1, 1),
    (0, 1): ("↑", 0, 1),
    (0, 2): ("↗", 1, 1),
    (1, 0): ("←", -1, 0),
    (1, 2): ("→", 1, 0),
    (2, 0): ("↙", -1, -1),
    (2, 1): ("↓", 0, -1),
    (2, 2): ("↘", 1, -1),
}
_SWITCH_KEYS = ("privacy", "led", "motion", "autotrack")


class ControlTab(QWidget):
    step_requested = Signal(int, int)  # direction: dx, dy in -1/0/1
    calibrate_requested = Signal()
    aim_toggled = Signal(bool)
    step_changed = Signal(int)  # degrees per step
    preset_go_requested = Signal(str)
    preset_save_requested = Signal(str)  # name
    preset_delete_requested = Signal(str)
    switch_toggled = Signal(str, bool)  # (privacy|led|motion|autotrack, enabled)
    night_mode_changed = Signal(str)  # auto|on|off

    def __init__(self, step_degrees: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("tabpage")
        self._updating = False  # True while showing camera state: don't echo it back
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addWidget(self._build_movement(step_degrees))
        layout.addWidget(self._build_presets())
        layout.addWidget(self._build_switches())
        layout.addStretch()
        self.set_controls_enabled(False)

    # ---------- construction
    def _build_movement(self, step_degrees: int) -> QGroupBox:
        group = QGroupBox(tr("Movement"))
        layout = QVBoxLayout(group)
        grid = QGridLayout()
        grid.setSpacing(6)
        for (row, column), (text, dx, dy) in _PAD.items():
            button = self._pad_button(text)
            button.setAutoRepeat(True)
            button.setAutoRepeatDelay(450)
            button.setAutoRepeatInterval(350)
            button.clicked.connect(lambda _=False, dx=dx, dy=dy: self.step_requested.emit(dx, dy))
            grid.addWidget(button, row, column)
        center = self._pad_button("⟲")
        center.setToolTip(tr("Calibrate motor (returns to the reference position)"))
        center.clicked.connect(self._confirm_calibrate)
        grid.addWidget(center, 1, 1)
        centered = QHBoxLayout()
        centered.addStretch()
        centered.addLayout(grid)
        centered.addStretch()
        layout.addLayout(centered)

        step_row = QHBoxLayout()
        step_row.addWidget(QLabel(tr("Step")))
        self.step_slider = QSlider(Qt.Orientation.Horizontal)
        self.step_slider.setRange(2, 45)
        self.step_slider.setValue(step_degrees)
        self.step_label = QLabel(f"{step_degrees}°")
        self.step_label.setFixedWidth(32)
        self.step_slider.valueChanged.connect(self._on_step_changed)
        step_row.addWidget(self.step_slider, 1)
        step_row.addWidget(self.step_label)
        layout.addLayout(step_row)

        self.aim_checkbox = QCheckBox(tr("Click on the video to aim"))
        self.aim_checkbox.setChecked(True)
        self.aim_checkbox.toggled.connect(self.aim_toggled)
        layout.addWidget(self.aim_checkbox)
        return group

    @staticmethod
    def _pad_button(text: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("dpad")
        button.setFixedSize(58, 50)
        return button

    def _build_presets(self) -> QGroupBox:
        group = QGroupBox(tr("Saved positions"))
        layout = QVBoxLayout(group)
        self.preset_list = QListWidget()
        self.preset_list.setMaximumHeight(90)
        self.preset_list.itemDoubleClicked.connect(lambda _item: self._go_to_selected())
        layout.addWidget(self.preset_list)
        row = QHBoxLayout()
        row.addWidget(make_button(tr("Go"), tr("Move to the selected position"), self._go_to_selected))
        row.addWidget(make_button(tr("Save current"), tr("Save the current position"), self._ask_save))
        row.addWidget(make_button(tr("Delete"), None, self._confirm_delete))
        layout.addLayout(row)
        return group

    def _build_switches(self) -> QGroupBox:
        group = QGroupBox(tr("Camera"))
        layout = QVBoxLayout(group)
        labels = {
            "privacy": tr("Privacy mode"),
            "led": tr("Status LED"),
            "motion": tr("Motion detection"),
            "autotrack": tr("Auto tracking"),
        }
        self.switches: dict[str, QCheckBox] = {}
        for key in _SWITCH_KEYS:
            checkbox = QCheckBox(labels[key])
            checkbox.toggled.connect(lambda enabled, key=key: self._on_switch(key, enabled))
            layout.addWidget(checkbox)
            self.switches[key] = checkbox
        night_row = QHBoxLayout()
        night_row.addWidget(QLabel(tr("Night vision")))
        self.night = make_combo([(tr("Auto"), "auto"), (tr("Always on"), "on"), (tr("Off"), "off")], "auto")
        self.night.currentIndexChanged.connect(self._on_night_changed)
        night_row.addWidget(self.night, 1)
        layout.addLayout(night_row)
        return group

    # ---------- state from the camera
    @property
    def step_degrees(self) -> int:
        return self.step_slider.value()

    def set_controls_enabled(self, enabled: bool) -> None:
        for widget in (*self.switches.values(), self.night, self.preset_list):
            widget.setEnabled(enabled)

    def apply_state(self, state: dict[str, Any]) -> None:
        """Show the camera state; a None value means the camera does not support it."""
        self._updating = True
        try:
            for key, checkbox in self.switches.items():
                value = state.get(key)
                checkbox.setEnabled(value is not None)
                checkbox.setChecked(bool(value))
            index = self.night.findData(state.get("daynight"))
            self.night.setEnabled(index >= 0)
            if index >= 0:
                self.night.setCurrentIndex(index)
            self.set_presets(state.get("presets") or {})
        finally:
            self._updating = False

    def set_presets(self, presets: dict[str, str]) -> None:
        self.preset_list.clear()
        for preset_id, name in sorted(presets.items(), key=lambda item: str(item[1]).lower()):
            item = QListWidgetItem(str(name))
            item.setData(Qt.ItemDataRole.UserRole, preset_id)
            self.preset_list.addItem(item)

    # ---------- user actions
    def _on_step_changed(self, degrees: int) -> None:
        self.step_label.setText(f"{degrees}°")
        self.step_changed.emit(degrees)

    def _on_switch(self, key: str, enabled: bool) -> None:
        if not self._updating:
            self.switch_toggled.emit(key, enabled)

    def _on_night_changed(self, _index: int) -> None:
        if not self._updating:
            self.night_mode_changed.emit(self.night.currentData())

    def _selected_preset(self) -> tuple[str | None, str]:
        item = self.preset_list.currentItem()
        return (str(item.data(Qt.ItemDataRole.UserRole)), item.text()) if item else (None, "")

    def _go_to_selected(self) -> None:
        preset_id, _name = self._selected_preset()
        if preset_id is not None:
            self.preset_go_requested.emit(preset_id)

    def _ask_save(self) -> None:
        name, ok = QInputDialog.getText(self, tr("Save position"), tr("Position name:"))
        if ok and name.strip():
            self.preset_save_requested.emit(name.strip())

    def _confirm_delete(self) -> None:
        preset_id, name = self._selected_preset()
        if preset_id is not None and _confirm(
            self, tr("Delete"), tr("Delete the position “{name}”?", name=name)
        ):
            self.preset_delete_requested.emit(preset_id)

    def _confirm_calibrate(self) -> None:
        if _confirm(
            self,
            tr("Calibrate"),
            tr("Calibrate the motor? The camera will turn all the way around and come back."),
        ):
            self.calibrate_requested.emit()


def _confirm(parent: QWidget, title: str, question: str) -> bool:
    answer = QMessageBox.question(parent, title, question)
    return answer == QMessageBox.StandardButton.Yes
