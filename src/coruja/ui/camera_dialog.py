"""Adding, editing, ordering and removing cameras."""

import dataclasses
import subprocess
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import i18n
from ..config import HD_STREAM, SD_STREAM, CameraConfig
from ..discovery import FoundCamera, discover
from ..i18n import tr
from ..resources import IS_WINDOWS, ffmpeg_path
from ..session import CameraManager
from .widgets import make_combo

TEST_TIMEOUT_S = 15
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0  # type: ignore[attr-defined]


def test_stream(cam: CameraConfig) -> bool:
    """True if one frame of the camera's SD stream can be read. Blocks: run it off the UI.

    ffmpeg's output may contain the URL with the password, so it is discarded.
    """
    command = [
        ffmpeg_path() or "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
        "-rtsp_transport", "tcp", "-timeout", "5000000",
        "-i", cam.rtsp_url(SD_STREAM), "-frames:v", "1", "-f", "null", "-",
    ]  # fmt: skip
    try:
        result = subprocess.run(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=TEST_TIMEOUT_S,
            creationflags=_NO_WINDOW,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


class _Worker(QObject):
    """Runs a blocking call on a thread and delivers its result on the UI thread."""

    finished = Signal(object)

    def run(self, job: object) -> None:
        def target() -> None:
            self.finished.emit(job())  # type: ignore[operator]

        threading.Thread(target=target, daemon=True).start()


class CameraDialog(QDialog):
    """Edits a copy of `cam`; `result_camera` holds the saved settings after Save."""

    def __init__(self, cam: CameraConfig, others: list[CameraConfig], parent: QWidget | None = None):
        super().__init__(parent)
        self.adding = not cam.host
        self.setWindowTitle(tr("Add camera") if self.adding else tr("Edit camera"))
        self.result_camera = dataclasses.replace(cam)
        self._others = [c for c in others if c.id != cam.id]
        form = QFormLayout(self)

        self.name = QLineEdit(cam.name)
        self.name.setPlaceholderText(tr("e.g. Nursery"))
        form.addRow(tr("Name"), self.name)

        self.host = QLineEdit(cam.host)
        self.host.setPlaceholderText(tr("e.g. 192.168.0.50"))
        self.search = QPushButton(tr("Search the network"))
        self.search.clicked.connect(self._search)
        host_row = QHBoxLayout()
        host_row.addWidget(self.host, 1)
        host_row.addWidget(self.search)
        form.addRow(tr("Camera IP"), host_row)
        self.found = QListWidget()
        self.found.setMaximumHeight(96)
        self.found.hide()
        self.found.itemClicked.connect(self._use_found)
        self.found_status = QLabel("")
        self.found_status.setObjectName("hint")
        self.found_status.hide()
        form.addRow("", self.found_status)
        form.addRow("", self.found)

        shared = next((c for c in self._others if c.rtsp_user), None)
        self.rtsp_user = QLineEdit(cam.rtsp_user or (shared.rtsp_user if shared and self.adding else ""))
        self.rtsp_password = QLineEdit(cam.rtsp_password)
        self.rtsp_password.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow(tr("User (camera account)"), self.rtsp_user)
        form.addRow(tr("Password (camera account)"), self.rtsp_password)

        cloud = next((c.cloud_password for c in self._others if c.cloud_password), "")
        self.cloud_password = QLineEdit(cam.cloud_password)
        self.cloud_password.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow(tr("Tapo account password"), self.cloud_password)
        self.same_cloud = QCheckBox(tr("Same Tapo account as my other cameras"))
        self.same_cloud.toggled.connect(lambda same: self.cloud_password.setEnabled(not same))
        if cloud and (self.adding or cam.cloud_password == cloud):
            self.same_cloud.setChecked(True)
        self.same_cloud.setVisible(bool(cloud))
        self._shared_cloud = cloud
        form.addRow("", self.same_cloud)

        self.stream = make_combo(
            [(tr("High (stream1)"), HD_STREAM), (tr("Low (stream2)"), SD_STREAM)], cam.stream
        )
        form.addRow(tr("Video quality"), self.stream)
        self.invert_pan = self._checkbox(tr("Invert horizontal"), cam.invert_pan)
        self.invert_tilt = self._checkbox(tr("Invert vertical (camera mounted upside down)"), cam.invert_tilt)
        self.notify_motion = self._checkbox(tr("Alert on motion"), cam.notify_motion)
        self.notify_cry = self._checkbox(tr("Alert when a baby cries"), cam.notify_cry)
        for checkbox in (self.invert_pan, self.invert_tilt, self.notify_motion, self.notify_cry):
            form.addRow("", checkbox)

        hint = QLabel(tr(i18n.SETTINGS_HINT))
        hint.setWordWrap(True)
        hint.setMinimumWidth(440)
        form.addRow(hint)

        self.test_result = QLabel("")
        self.test_result.setWordWrap(True)
        form.addRow(self.test_result)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.test_button = buttons.addButton(tr("Test connection"), QDialogButtonBox.ButtonRole.ActionRole)
        self.test_button.clicked.connect(self._test)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        self._search_worker = _Worker(self)
        self._search_worker.finished.connect(self._on_found)
        self._test_worker = _Worker(self)
        self._test_worker.finished.connect(self._on_tested)
        if self.adding:
            self._search()

    @staticmethod
    def _checkbox(text: str, checked: bool) -> QCheckBox:
        checkbox = QCheckBox(text)
        checkbox.setChecked(checked)
        return checkbox

    # ---------- network search
    def _search(self) -> None:
        self.search.setEnabled(False)
        self.found_status.setText(tr("Searching the network…"))
        self.found_status.show()
        self._search_worker.run(discover)

    def _on_found(self, cameras: object) -> None:
        self.search.setEnabled(True)
        known = {c.host for c in self._others}
        found = [c for c in cameras if c.host not in known] if isinstance(cameras, list) else []
        self.found.clear()
        for camera in found:
            assert isinstance(camera, FoundCamera)
            item = QListWidgetItem(camera.label)
            item.setData(Qt.ItemDataRole.UserRole, camera.host)
            self.found.addItem(item)
        self.found.setVisible(bool(found))
        self.found_status.setText(
            tr("Click a camera to use it.") if found else tr("No new camera found: type its IP.")
        )

    def _use_found(self, item: QListWidgetItem) -> None:
        self.host.setText(item.data(Qt.ItemDataRole.UserRole))

    # ---------- result
    def _camera_from_fields(self) -> CameraConfig:
        cam = dataclasses.replace(self.result_camera)
        cam.name = self.name.text().strip()
        cam.host = self.host.text().strip()
        cam.rtsp_user = self.rtsp_user.text().strip()
        cam.rtsp_password = self.rtsp_password.text()
        same = self.same_cloud.isVisible() and self.same_cloud.isChecked()
        cam.cloud_password = self._shared_cloud if same else self.cloud_password.text()
        cam.stream = self.stream.currentData()
        cam.invert_pan = self.invert_pan.isChecked()
        cam.invert_tilt = self.invert_tilt.isChecked()
        cam.notify_motion = self.notify_motion.isChecked()
        cam.notify_cry = self.notify_cry.isChecked()
        return cam

    def _test(self) -> None:
        cam = self._camera_from_fields()
        if not cam.has_stream_account:
            self.test_result.setText(tr("Enter the camera IP and the camera account first."))
            return
        self.test_button.setEnabled(False)
        self.test_result.setText(tr("Connecting…"))
        self._test_worker.run(lambda: test_stream(cam))

    def _on_tested(self, ok: object) -> None:
        self.test_button.setEnabled(True)
        self.test_result.setText(
            tr("✓ The camera answered and sent video.")
            if ok
            else tr("✗ No video: check the IP, the camera account and that the camera is on.")
        )

    def _accept(self) -> None:
        cam = self._camera_from_fields()
        if not cam.host:
            QMessageBox.warning(self, tr("Missing information"), tr("Enter the camera IP."))
            return
        if any(c.host == cam.host for c in self._others):
            QMessageBox.warning(self, tr("Camera already added"), tr("Another camera already uses this IP."))
            return
        self.result_camera = cam
        self.accept()


class CamerasDialog(QDialog):
    """The camera list: order (drag), add, edit, remove. Changes apply at once."""

    def __init__(self, manager: CameraManager, parent: QWidget | None = None):
        super().__init__(parent)
        self.manager = manager
        self.setWindowTitle(tr("Cameras"))
        self.setMinimumSize(520, 360)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(tr("Drag to reorder: the order sets the shortcuts (Ctrl+1…9) and the mosaic."))
        )
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.model().rowsMoved.connect(self._on_moved)
        self.list.itemDoubleClicked.connect(lambda _item: self._edit())
        layout.addWidget(self.list, 1)

        row = QHBoxLayout()
        for text, slot in (
            (tr("Add camera"), self._add),
            (tr("Edit…"), self._edit),
            (tr("Remove"), self._remove),
        ):
            button = QPushButton(text)
            button.clicked.connect(slot)
            row.addWidget(button)
        row.addStretch()
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.accept)
        row.addWidget(close)
        layout.addLayout(row)
        self._fill()

    def _fill(self) -> None:
        self.list.clear()
        for session in self.manager.sessions:
            item = QListWidgetItem(f"{session.name}  ·  {session.cfg.host}")
            item.setData(Qt.ItemDataRole.UserRole, session.id)
            self.list.addItem(item)

    def _current_id(self) -> str | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _on_moved(self, *_args: object) -> None:
        for index in range(self.list.count()):
            self.manager.move_camera(self.list.item(index).data(Qt.ItemDataRole.UserRole), index)

    def _add(self) -> None:
        add_camera(self.manager, self)
        self._fill()

    def _edit(self) -> None:
        camera_id = self._current_id()
        if camera_id:
            edit_camera(self.manager, camera_id, self)
            self._fill()

    def _remove(self) -> None:
        camera_id = self._current_id()
        if camera_id and confirm_remove(self.manager, camera_id, self):
            self._fill()


def add_camera(manager: CameraManager, parent: QWidget | None = None) -> CameraConfig | None:
    dialog = CameraDialog(CameraConfig(), manager.app_cfg.cameras, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    manager.add_camera(dialog.result_camera)
    return dialog.result_camera


def edit_camera(manager: CameraManager, camera_id: str, parent: QWidget | None = None) -> bool:
    cam = manager.app_cfg.camera(camera_id)
    if cam is None:
        return False
    dialog = CameraDialog(cam, manager.app_cfg.cameras, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return False
    for field in dataclasses.fields(CameraConfig):
        setattr(cam, field.name, getattr(dialog.result_camera, field.name))
    manager.camera_edited(camera_id)
    return True


def confirm_remove(manager: CameraManager, camera_id: str, parent: QWidget | None = None) -> bool:
    session = manager.session(camera_id)
    if session is None:
        return False
    answer = QMessageBox.question(
        parent, tr("Remove camera"), tr("Remove {name} from Coruja?", name=session.name)
    )
    if answer != QMessageBox.StandardButton.Yes:
        return False
    manager.remove_camera(camera_id)
    return True
