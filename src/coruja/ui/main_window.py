"""Main window: the camera list, the mosaic or one camera large with its sidebar, and
window management (PiP, tray, full screen)."""

import logging
import os
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QByteArray, QEvent, QSize, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QDesktopServices,
    QHideEvent,
    QIcon,
    QImage,
    QKeySequence,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QScrollArea,
    QStackedWidget,
    QStatusBar,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import APP_ID, APP_NAME, __version__, i18n, selfupdate
from .. import config as config_mod
from ..alerts import AlertEvent
from ..audio import AudioPlayer
from ..i18n import tr
from ..imaging import save_jpeg
from ..notifications import Notifier
from ..resources import ICON_PATH, new_media_path
from ..selfupdate import PreparedUpdate, Updater
from ..session import CameraManager, CameraSession, View
from ..stream import ffmpeg_available
from ..updates import Release, UpdateChecker, download_page
from . import camera_dialog
from .alerts_tab import AlertsTab
from .cameras_view import CameraNav, MosaicView, camera_status
from .control_tab import ControlTab
from .events_tab import EventsTab
from .icons import icon
from .photo_dialog import PhotoDialog
from .pip import PipWindow
from .settings_dialog import SettingsDialog
from .tray import TrayIcon, tray_available
from .video import VideoView
from .video_bar import VideoBar
from .widgets import restyle

log = logging.getLogger(__name__)

SIDEBAR_WIDTH = 340
STATUS_REFRESH_MS = 2000
AUDIO_DELAY_MS = 150
# Seconds to ignore motion after the camera is told to move (its own motion is not an alert).
SUPPRESS_AFTER_STEP_S = 4
SUPPRESS_AFTER_AIM_S = 5
SUPPRESS_AFTER_PRESET_S = 10
SUPPRESS_AFTER_CALIBRATION_S = 60

NAV_STYLE = """
#nav { background: #111317; border-right: 1px solid #23262e; }
#nav QPushButton#navgrid { text-align: left; padding: 8px 10px; border: 1px solid transparent;
                           background: transparent; font-weight: 600; }
#nav QPushButton#navgrid:hover { background: #1c2027; }
#nav QPushButton#navgrid:checked { background: #1f2a40; border-color: #3b6fd8; }
#nav QPushButton#navadd { border: 1px dashed #3a3f4b; background: transparent; color: #c3c8d2; }
#nav QPushButton#navadd:hover { background: #1c2027; }
#nav QPushButton#navsettings { text-align: left; padding: 8px 10px; border-color: transparent;
                               background: transparent; }
#nav QPushButton#navsettings:hover { background: #1c2027; }
#videobar { background: #111317; border-top: 1px solid #23262e; }
#videobar QToolButton { background: transparent; border: none; border-radius: 6px; padding: 7px 10px; }
#videobar QToolButton:hover, #cameramenu:hover { background: #232831; }
#videobar QToolButton:pressed { background: #2c323d; }
#videobar QToolButton:disabled { color: #5b6372; }
#videobar QToolButton[recording="true"] { background: #b3262c; font-weight: 600; }
#cameramenu { background: transparent; border: none; border-radius: 6px; padding: 4px; }
#cameramenu::menu-indicator { image: none; }
#navsep { background: #23262e; margin: 4px 4px; }
#overload { color: #f0a35e; background: #2a2116; border-radius: 6px; padding: 8px; }
"""


class MainWindow(QMainWindow):
    def __init__(self, cfg: config_mod.Config | None = None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.cfg = cfg if cfg is not None else config_mod.load()
        self.tray: TrayIcon | None = None
        self.restart_requested = False
        self._quitting = False
        self._closed = False
        self._was_maximized = False
        self._main_visible_before_pip = True
        self._restore_from_pip = False
        self.control_tab: ControlTab | None = None
        self.alerts_tab: AlertsTab | None = None
        self.events_tab: EventsTab | None = None

        self.notifier = Notifier(
            self.windowIcon(),
            # The file works without installing the icon; a Flatpak's files are not visible outside.
            app_icon_name=APP_ID if os.environ.get("FLATPAK_ID") else str(ICON_PATH),
            app_name=APP_NAME,
            tray_source=lambda: self.tray,
            parent=self,
        )
        self.audio_player = AudioPlayer(self)
        self.audio_player.set_volume(self.cfg.volume)
        self.cameras = CameraManager(self.cfg, self.notifier, self)

        self._build_ui()
        self._build_shortcuts()

        self.photo_dialog = PhotoDialog(self)
        self.pip = PipWindow()
        if ICON_PATH.exists():
            self.pip.setWindowIcon(QIcon(str(ICON_PATH)))
        self.pip.restore_requested.connect(self.exit_pip)
        self.pip.closed.connect(self._on_pip_closed)
        self.pip.move_requested.connect(self.step)
        self.pip.audio_toggle_requested.connect(self.toggle_audio)
        self.pip.camera_selected.connect(lambda cid: self.cameras.select(cid, focus=False))
        self.pip.set_audio_state(self.cfg.audio_enabled)

        self._connect_cameras()
        self._on_cameras_changed()
        self._on_selection_changed()
        self._on_view_changed()
        self.apply_tray_settings()

        if self.cfg.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(self.cfg.window_geometry.encode()))
        else:
            self.resize(1280, 760)

        self._status_timer = QTimer(self)
        self._status_timer.setInterval(STATUS_REFRESH_MS)
        self._status_timer.timeout.connect(self._refresh_status)
        self._status_timer.start()

        self.updates = UpdateChecker(self)
        self._dismissed_update = ""  # "Not now": hidden until a newer version or the next start
        notice = self.nav.update_notice
        self.updates.available.connect(self._on_update_available)
        notice.download_requested.connect(
            lambda: QDesktopServices.openUrl(QUrl(download_page(i18n.current_language())))
        )
        notice.notes_requested.connect(self._open_release_notes)
        notice.dismissed.connect(self._dismiss_update)
        # One-click update, where this copy can replace itself (see selfupdate.detect).
        self.installation = selfupdate.detect()
        self.pending_update: PreparedUpdate | None = None  # installed when the app quits
        self.updater = Updater(self)
        self.updater.progress.connect(self._on_update_progress)
        self.updater.ready.connect(self._on_update_ready)
        self.updater.failed.connect(self._on_update_failed)
        notice.update_requested.connect(self._start_update)
        notice.restart_requested.connect(self._restart_to_update)
        self.updates.set_enabled(self.cfg.check_updates)

        if self.cfg.cameras:
            QTimer.singleShot(0, self.start_all)
        else:
            QTimer.singleShot(200, self.add_camera)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        central.setStyleSheet(NAV_STYLE)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.nav = CameraNav()
        self.nav.grid_requested.connect(lambda: self.cameras.set_view(View.GRID))
        self.nav.camera_requested.connect(self.cameras.select)
        self.nav.add_requested.connect(self.add_camera)
        self.nav.manage_requested.connect(self.manage_cameras)
        self.nav.edit_requested.connect(self.edit_camera)
        self.nav.remove_requested.connect(self.remove_camera)
        self.nav.settings_requested.connect(self.open_settings)
        root.addWidget(self.nav)

        self.pages = QStackedWidget()
        self.mosaic = MosaicView()
        self.mosaic.camera_requested.connect(self.cameras.select)
        self.pages.addWidget(self.mosaic)

        focus = QWidget()
        focus_layout = QHBoxLayout(focus)
        focus_layout.setContentsMargins(0, 0, 0, 0)
        focus_layout.setSpacing(0)
        self.video = VideoView()
        self.video.clicked.connect(self._aim)
        self.video.double_clicked.connect(self.toggle_fullscreen)
        self.video_bar = VideoBar()
        self.video_bar.photo_requested.connect(self.snapshot)
        self.video_bar.record_requested.connect(self.toggle_record)
        self.video_bar.audio_requested.connect(self.toggle_audio)
        self.video_bar.pip_requested.connect(self.enter_pip)
        self.video_bar.fullscreen_requested.connect(self.toggle_fullscreen)
        self.video_bar.set_audio(self.cfg.audio_enabled)
        video_column = QVBoxLayout()
        video_column.setSpacing(0)
        video_column.addWidget(self.video, 1)
        video_column.addWidget(self.video_bar)
        focus_layout.addLayout(video_column, 1)
        self.sidebar = self._build_sidebar()
        focus_layout.addWidget(self.sidebar)
        self.pages.addWidget(focus)
        root.addWidget(self.pages, 1)

        self.setCentralWidget(central)
        self.setStatusBar(QStatusBar())
        self.fps_label = QLabel()
        self.statusBar().addPermanentWidget(self.fps_label)
        self.version_label = QLabel(f"{APP_NAME} {__version__}")
        self.version_label.setObjectName("version")
        self.statusBar().addPermanentWidget(self.version_label)

    def _build_sidebar(self) -> QScrollArea:
        side = QWidget()
        side.setObjectName("side")
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(14, 14, 14, 14)
        side_layout.setSpacing(10)

        self.camera_title = QLabel()
        self.camera_title.setObjectName("cameratitle")
        self.camera_title.setStyleSheet("font-size: 13pt; font-weight: 600;")
        self.camera_menu_button = self._build_camera_menu()
        title_row = QHBoxLayout()
        title_row.addWidget(self.camera_title, 1)
        title_row.addWidget(self.camera_menu_button)
        side_layout.addLayout(title_row)
        self.connection_label = QLabel(tr("Disconnected"))
        self.connection_label.setObjectName("conn")
        self.connection_label.setWordWrap(True)
        side_layout.addWidget(self.connection_label)

        self.tabs = QTabWidget()
        side_layout.addWidget(self.tabs, 1)

        hint = QLabel(tr(i18n.SHORTCUTS_HINT))
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        side_layout.addWidget(hint)

        self._side = side
        sidebar = QScrollArea()
        sidebar.setWidget(side)
        sidebar.setWidgetResizable(True)
        sidebar.setFrameShape(QFrame.Shape.NoFrame)
        sidebar.setFixedWidth(SIDEBAR_WIDTH)
        sidebar.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        return sidebar

    def _build_camera_menu(self) -> QToolButton:
        """Rare actions on the selected camera, next to its name."""

        def add(text: str, slot: Callable[[str], Any]) -> None:
            def run() -> None:
                if self.cameras.selected_id is not None:
                    slot(self.cameras.selected_id)

            menu.addAction(text).triggered.connect(run)

        button = QToolButton()
        button.setObjectName("cameramenu")
        button.setIcon(icon("more"))
        button.setIconSize(QSize(18, 18))
        button.setToolTip(tr("Camera options"))
        button.setAccessibleName(tr("Camera options"))
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(button)
        add(tr("Edit camera…"), self.edit_camera)
        add(tr("Reconnect"), lambda _id: self.reconnect_selected())
        add(tr("Reboot camera…"), lambda _id: self._confirm_reboot())
        menu.addSeparator()
        add(tr("Remove camera"), self.remove_camera)
        button.setMenu(menu)
        return button

    def _build_tabs(self, session: CameraSession | None) -> None:
        """The sidebar tabs, for the selected camera."""
        current = self.tabs.currentIndex()
        while self.tabs.count():
            page = self.tabs.widget(0)
            self.tabs.removeTab(0)
            if page is not None:
                page.deleteLater()
        self.control_tab = self.alerts_tab = self.events_tab = None
        if session is None:
            return
        cam = session.cfg
        control = ControlTab(cam.step_degrees)
        control.step_requested.connect(self.step)
        control.step_changed.connect(lambda degrees: setattr(cam, "step_degrees", degrees))
        control.aim_toggled.connect(lambda enabled: setattr(self.video, "aim_enabled", enabled))
        control.calibrate_requested.connect(self._calibrate)
        control.preset_go_requested.connect(self._go_to_preset)
        control.preset_save_requested.connect(session.control.save_preset)
        control.preset_delete_requested.connect(session.control.delete_preset)
        control.switch_toggled.connect(session.control.set_switch)
        control.night_mode_changed.connect(session.control.set_night_mode)
        status = session.control_status
        control.set_controls_enabled(bool(status and status[0]))
        if session.control_state:
            control.apply_state(session.control_state)
        control.set_presets(session.presets)

        alerts = AlertsTab(self.cfg, cam)
        alerts.audio_toggled.connect(self._on_audio_toggled)
        alerts.volume_changed.connect(self.audio_player.set_volume)
        alerts.alert_settings_changed.connect(self._on_alert_settings_changed)
        alerts.test_requested.connect(lambda: session.alerts.raise_alert("test"))

        events = EventsTab(self.cfg)
        events.photo_requested.connect(self._show_photo)
        events.set_events(session.events)

        self.tabs.addTab(control, tr("Control"))
        self.tabs.addTab(alerts, tr("Audio and alerts"))
        self.tabs.addTab(events, tr("Events"))
        self.tabs.setCurrentIndex(max(0, current))
        for combo in self._side.findChildren(QComboBox):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(6)
        self.control_tab, self.alerts_tab, self.events_tab = control, alerts, events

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
        add(["Escape"], self._on_escape)
        add(["Ctrl+S"], self.snapshot)
        add(["Ctrl+R"], self.toggle_record)
        add(["Ctrl+Q"], self.quit_app)
        add(["Ctrl+P"], self.enter_pip)
        add(["Ctrl+M"], self.toggle_audio)
        add(["Ctrl+0"], lambda: self.cameras.set_view(View.GRID))
        for number in range(1, 10):
            add([f"Ctrl+{number}"], self._number_shortcut(number))

    def _number_shortcut(self, number: int) -> Callable[[], None]:
        return lambda: self._select_number(number)

    def _set_connection_state(self, text: str, state: str) -> None:
        self.connection_label.setText(text)
        self.connection_label.setProperty("state", state)
        restyle(self.connection_label)

    # ------------------------------------------------------------------ cameras
    def _connect_cameras(self) -> None:
        manager = self.cameras
        manager.cameras_changed.connect(self._on_cameras_changed)
        manager.selection_changed.connect(self._on_selection_changed)
        manager.view_changed.connect(self._on_view_changed)
        manager.camera_changed.connect(self._on_camera_changed)
        manager.frame_ready.connect(self._on_frame)
        manager.audio_chunk.connect(self.audio_player.feed)
        manager.alert_raised.connect(self._on_alert)
        manager.stream_status.connect(self._on_stream_status)
        manager.recording_saved.connect(
            lambda _cid, path: self.statusBar().showMessage(tr("Video saved to {path}", path=path), 10000)
        )
        manager.load.overloaded.connect(self._on_overloaded)
        manager.history_error.connect(self._on_history_error)
        manager.history_cleaned.connect(self._show_events)
        for session in manager.sessions:
            self._connect_session(session)

    def _connect_session(self, session: CameraSession) -> None:
        camera_id = session.id
        session.control.connected.connect(
            lambda ok, message: self._on_control_connected(camera_id, ok, message)
        )
        session.control.result.connect(lambda tag, result: self._on_control_result(camera_id, tag, result))
        session.control.error.connect(lambda tag, message: self._on_control_error(camera_id, tag, message))
        session.setProperty("ui_connected", True)

    @property
    def selected(self) -> CameraSession | None:
        return self.cameras.selected

    def _is_selected(self, camera_id: str) -> bool:
        return camera_id == self.cameras.selected_id

    def _on_cameras_changed(self) -> None:
        for session in self.cameras.sessions:
            if not session.property("ui_connected"):
                self._connect_session(session)
        sessions = self.cameras.sessions
        self.nav.set_cameras(sessions)
        self.mosaic.set_cameras(sessions)
        for session in sessions:
            self._on_camera_changed(session.id)
        self._update_pip_cameras()
        self._update_nav_current()
        if not sessions:
            self.video.set_image(None)
            self.video.show_message(tr("Add a camera to start (Add camera, on the left)"))

    def _on_selection_changed(self) -> None:
        session = self.selected
        self._build_tabs(session)
        self.video_bar.setEnabled(session is not None)
        self.camera_menu_button.setEnabled(session is not None)
        self.video.set_image(None)
        self.pip.view.set_image(None)
        if session is None:
            self.camera_title.setText("")
            self._set_connection_state(tr("Disconnected"), "pending")
            self._set_recording_ui(None)
            return
        tile = self.mosaic.tiles.get(session.id)
        if tile is not None and tile.image is not None:
            self.video.set_image(tile.image)  # until the large video arrives
        self.camera_title.setText(session.name)
        self._show_control_status(session)
        self._set_recording_ui(session.recording_since)
        self._update_pip_cameras()
        self._update_nav_current()
        self._update_title()
        self._update_video_message(session)

    def _on_view_changed(self) -> None:
        grid = self.cameras.view == View.GRID
        self.pages.setCurrentIndex(0 if grid else 1)
        self._update_nav_current()
        self._update_title()

    def _update_nav_current(self) -> None:
        self.nav.set_current(self.cameras.view == View.GRID, self.cameras.selected_id)

    def _update_title(self) -> None:
        session = self.selected
        if self.cameras.view == View.FOCUS and session is not None:
            # The name goes last: Qt adds it to titles that do not end with it.
            self.setWindowTitle(f"{session.name} — {APP_NAME}")
        else:
            self.setWindowTitle(APP_NAME)

    def _update_pip_cameras(self) -> None:
        self.pip.set_cameras([(s.id, s.name) for s in self.cameras.sessions], self.cameras.selected_id)

    def _on_camera_changed(self, camera_id: str) -> None:
        sessions = self.cameras.sessions
        index = next((i for i, s in enumerate(sessions) if s.id == camera_id), None)
        if index is None:
            return
        session = sessions[index]
        self.nav.update_camera(session, index)
        tile = self.mosaic.tiles.get(camera_id)
        if tile is not None:
            if session.stream is None:
                tile.set_image(None)
            tile.show_camera(session.name, camera_status(session), self._is_selected(camera_id))
        if self._is_selected(camera_id):
            self.camera_title.setText(session.name)
            self._update_video_message(session)
            if self.video_bar.recording_since != session.recording_since:
                self._set_recording_ui(session.recording_since)
            if self._audio_wanted() != self.audio_player.enabled:
                # Finding the audio device can take seconds: let the window appear first.
                QTimer.singleShot(AUDIO_DELAY_MS, self._sync_audio)

    def _update_video_message(self, session: CameraSession) -> None:
        if not ffmpeg_available():
            self.video.show_message(tr("ffmpeg was not found: install it to see the video"))
        elif not session.cfg.has_stream_account:
            self.video.show_message(tr("Set the camera IP and account (right click the camera › Edit)"))
        else:
            self.video.show_message(camera_status(session).text)

    def _on_frame(self, camera_id: str, image: QImage) -> None:
        if self.cameras.view == View.GRID and self.isVisible():
            tile = self.mosaic.tiles.get(camera_id)
            if tile is not None:
                tile.set_image(image)
        if self._is_selected(camera_id):
            if self.cameras.view == View.FOCUS:
                self.video.set_image(image)
            self.pip.set_image(image)

    def _on_stream_status(self, camera_id: str, message: str) -> None:
        if self._is_selected(camera_id):
            self.statusBar().showMessage(message, 5000)

    def _show_photo(self, event: AlertEvent) -> None:
        session = self.selected
        if session is not None:
            self.photo_dialog.show_event(event, session.name)

    def _on_alert(self, camera_id: str, event: AlertEvent) -> None:
        if self._is_selected(camera_id):
            self._show_events()
        elif self.pip.isVisible():
            session = self.cameras.session(camera_id)
            if session is not None:
                self.pip.show_alert(camera_id, f"{session.name}: {event.title}")

    def _show_events(self) -> None:
        if self.selected is not None and self.events_tab is not None:
            self.events_tab.set_events(self.selected.events)

    def _on_history_error(self, error: str) -> None:
        self.statusBar().showMessage(tr("Could not store the event: {error}", error=error), 15000)

    def _on_overloaded(self, overloaded: bool) -> None:
        self.nav.set_overloaded(overloaded)
        if overloaded:
            self.statusBar().showMessage(
                tr("High CPU use: your computer is struggling with this many cameras."), 15000
            )

    def _on_update_available(self, release: Release) -> None:
        if self.updater.busy or self.pending_update is not None:
            return  # one update at a time; a newer one is offered after the next start
        if release.version != self._dismissed_update:
            self.nav.update_notice.show_release(release, can_install=self.installation is not None)

    def _start_update(self) -> None:
        if self.installation is None or self.updates.latest is None:
            return
        self.nav.update_notice.show_progress(self.updates.latest.version, 0)
        self.updater.start(self.installation, self.updates.latest.version)

    def _on_update_progress(self, percent: int) -> None:
        if self.updates.latest is not None:
            self.nav.update_notice.show_progress(self.updates.latest.version, percent)

    def _on_update_ready(self, update: PreparedUpdate) -> None:
        self.pending_update = update
        self.nav.update_notice.show_ready(update.version)

    def _on_update_failed(self, reason: str) -> None:
        if self.updates.latest is not None:
            self.nav.update_notice.show_failed(self.updates.latest.version, reason)

    def _restart_to_update(self) -> None:
        """The user chose to restart now: quit for real; app.main installs and starts the new copy."""
        self.restart_requested = True
        self.quit_app()

    def _open_release_notes(self) -> None:
        if self.updates.latest is not None:
            QDesktopServices.openUrl(QUrl(self.updates.latest.notes_url))

    def _dismiss_update(self) -> None:
        if self.updates.latest is not None:
            self._dismissed_update = self.updates.latest.version

    def _refresh_status(self) -> None:
        for each in self.cameras.sessions:
            self._on_camera_changed(each.id)  # alert badges expire, connection states change
        session = self.selected
        if self.cameras.view == View.FOCUS and session is not None and session.stream is not None:
            frame = session.last_frame()
            if frame is not None:
                height, width = frame.shape[:2]
                self.fps_label.setText(f"{width}×{height} · {session.stream.fps:.0f} fps")
                return
        summary = self.cameras.summary()
        self.fps_label.setText(
            tr("{online} of {total} cameras with video", online=summary["online"], total=summary["total"])
            if summary["total"] > 1
            else ""
        )

    def _select_number(self, number: int) -> None:
        sessions = self.cameras.sessions
        if 0 < number <= len(sessions):
            self.cameras.select(sessions[number - 1].id)

    # ------------------------------------------------------------------ camera list
    def add_camera(self) -> None:
        cam = camera_dialog.add_camera(self.cameras, self)
        if cam is not None:
            self._save_settings()
            self.cameras.select(cam.id)
            self.cameras.start()

    def edit_camera(self, camera_id: str) -> None:
        if camera_dialog.edit_camera(self.cameras, camera_id, self):
            self._save_settings()
            if self._is_selected(camera_id):
                self._on_selection_changed()

    def remove_camera(self, camera_id: str) -> None:
        if camera_dialog.confirm_remove(self.cameras, camera_id, self):
            self._save_settings()

    def manage_cameras(self) -> None:
        camera_dialog.CamerasDialog(self.cameras, self).exec()
        self._save_settings()
        self._on_selection_changed()

    def _save_settings(self) -> None:
        try:
            config_mod.save(self.cfg)
        except OSError:
            log.exception("Could not save the settings")

    # ------------------------------------------------------------------ lifecycle
    def start_all(self) -> None:
        self.cameras.start()

    def reconnect_selected(self) -> None:
        session = self.selected
        if session is not None:
            self._set_connection_state(tr("Connecting to the camera control…"), "pending")
            session.reconnect()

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
        if self.control_tab is not None and self.selected is not None:
            self.selected.cfg.step_degrees = self.control_tab.step_degrees
        self._save_pip_geometry()
        self.pip.blockSignals(True)
        self.pip.close()
        self._status_timer.stop()
        self.updates.set_enabled(False)
        self._closed = True
        self._save_settings()
        self.audio_player.set_enabled(False)
        self.cameras.shutdown()
        if self.tray:
            self.tray.hide()
        super().closeEvent(event)
        QApplication.quit()

    # ------------------------------------------------------------------ camera control
    def _show_control_status(self, session: CameraSession) -> None:
        status = session.control_status
        if status is None:
            self._set_connection_state(tr("Connecting to the camera control…"), "pending")
        elif status[0]:
            self._set_connection_state(tr("● Connected — {info}", info=status[1]), "ok")
        else:
            self._set_connection_state(tr("● Control unavailable — {info}", info=status[1]), "err")

    def _on_control_connected(self, camera_id: str, ok: bool, _message: str) -> None:
        if not self._is_selected(camera_id):
            return
        session = self.selected
        if session is not None:
            self._show_control_status(session)
        if self.control_tab is not None:
            self.control_tab.set_controls_enabled(ok)

    def _on_control_result(self, camera_id: str, tag: str, result: object) -> None:
        if not self._is_selected(camera_id):
            return
        tab = self.control_tab
        if tag == "state" and isinstance(result, dict) and tab is not None:
            tab.apply_state(result)
        elif tag == "presets" and isinstance(result, dict) and tab is not None:
            tab.set_presets(result)
        elif tag == "reboot":
            self.statusBar().showMessage(tr("Camera rebooting…"), 8000)
        elif tag == "calibrate":
            self.statusBar().showMessage(tr("Calibrating motor…"), 5000)

    def _on_control_error(self, camera_id: str, tag: str, message: str) -> None:
        session = self.cameras.session(camera_id)
        if session is None:
            return
        if self._is_selected(camera_id):
            self.statusBar().showMessage(tr("Error ({tag}): {message}", tag=tag, message=message), 8000)
        if tag.startswith("set_"):
            session.control.load_state()  # put the switches back in sync with the camera

    def step(self, dx: int, dy: int) -> None:
        session = self.selected
        if session is None or (self.cameras.view == View.GRID and not self.pip.isVisible()):
            return
        degrees = self.control_tab.step_degrees if self.control_tab else session.cfg.step_degrees
        session.alerts.suppress_motion(SUPPRESS_AFTER_STEP_S)
        session.control.move(dx * degrees, dy * degrees)

    def _aim(self, nx: float, ny: float) -> None:
        """Click on the video: nx, ny in -0.5..0.5 from the center, converted with the field of view."""
        session = self.selected
        if session is None:
            return
        x, y = nx * session.cfg.hfov, -ny * session.cfg.vfov
        if abs(x) < 1 and abs(y) < 1:
            return
        session.alerts.suppress_motion(SUPPRESS_AFTER_AIM_S)
        session.control.move(x, y)

    def _go_to_preset(self, preset_id: str) -> None:
        session = self.selected
        if session is not None:
            session.alerts.suppress_motion(SUPPRESS_AFTER_PRESET_S)
            session.control.goto_preset(preset_id)

    def _calibrate(self) -> None:
        session = self.selected
        if session is not None:
            session.alerts.suppress_motion(SUPPRESS_AFTER_CALIBRATION_S)
            session.control.calibrate()

    def _confirm_reboot(self) -> None:
        session = self.selected
        if session is None:
            return
        answer = QMessageBox.question(self, tr("Reboot"), tr("Reboot {name}?", name=session.name))
        if answer == QMessageBox.StandardButton.Yes:
            session.control.reboot()

    # ------------------------------------------------------------------ photos and recordings
    def snapshot(self) -> None:
        session = self.selected
        frame = session.last_frame() if session else None
        if session is None or frame is None:
            self.statusBar().showMessage(tr("No image to save"), 3000)
            return
        path = new_media_path(QStandardPaths.StandardLocation.PicturesLocation, ".jpg", session.name)
        if save_jpeg(frame, path, 95):
            self.statusBar().showMessage(tr("Photo saved to {path}", path=path), 6000)
        else:
            log.error("Could not save the photo to %s", path)

    def toggle_record(self) -> None:
        session = self.selected
        if session is None:
            return
        if session.recording:
            session.stop_recording()
            self._set_recording_ui(None)
            self.statusBar().showMessage(tr("Finishing the video…"), 5000)
            return
        path = new_media_path(QStandardPaths.StandardLocation.MoviesLocation, ".mp4", session.name)
        if session.start_recording(path):
            self._set_recording_ui(session.recording_since)
            self.statusBar().showMessage(tr("Recording…"))

    def _set_recording_ui(self, since: float | None) -> None:
        recording = since is not None
        self.video_bar.set_recording(since)
        self.video.set_recording(recording)
        self.pip.view.set_recording(recording)
        if self.tray:
            self.tray.set_recording(self.cameras.any_recording())

    # ------------------------------------------------------------------ audio and alerts
    def toggle_audio(self) -> None:
        self._set_audio(not self.cfg.audio_enabled)

    def _set_audio(self, enabled: bool) -> None:
        if self.alerts_tab is not None:
            self.alerts_tab.set_audio_enabled(enabled)  # updates cfg and comes back below
        else:
            self.cfg.audio_enabled = enabled
            self._on_audio_toggled(enabled)

    def _audio_wanted(self) -> bool:
        session = self.selected
        return self.cfg.audio_enabled and session is not None and session.stream is not None

    def _sync_audio(self) -> None:
        if not self._closed:
            self.audio_player.set_enabled(self._audio_wanted())

    def _on_audio_toggled(self, enabled: bool) -> None:
        self._sync_audio()
        self.pip.set_audio_state(enabled)
        self.video_bar.set_audio(enabled)
        if self.tray:
            self.tray.set_audio(enabled)

    def _set_alerts_paused(self, paused: bool) -> None:
        if self.alerts_tab is not None:
            self.alerts_tab.set_alerts_paused(paused)
        else:
            self.cfg.alerts_paused = paused
            self._on_alert_settings_changed()

    def _on_alert_settings_changed(self) -> None:
        # Pausing affects every camera; the other settings only the selected one, but
        # updating all of them is cheap and keeps the rule in one place.
        for session in self.cameras.sessions:
            session.update()
        if self.tray:
            self.tray.set_alerts_paused(self.cfg.alerts_paused)

    # ------------------------------------------------------------------ Picture-in-Picture
    def enter_pip(self) -> None:
        if self.pip.isVisible() or self.selected is None:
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
        image = self.video.image
        tile = self.mosaic.tiles.get(self.cameras.selected_id or "")
        if image is None and tile is not None:
            image = tile.image
        if image is not None:
            self.pip.view.set_image(image)
        self._was_maximized = self.isMaximized()
        self._main_visible_before_pip = self.isVisible()
        self._restore_from_pip = False
        self.cameras.set_pip_active(True)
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
        self.pip.clear_alert()
        self.cameras.set_pip_active(False)
        tray_active = self.tray is not None and self.tray.isVisible()
        if tray_active and not (self._restore_from_pip or self._main_visible_before_pip):
            return  # PiP was opened from the tray: go back to the tray
        if self.cameras.view == View.GRID:
            self.cameras.set_view(View.FOCUS)  # back to the camera that was in the PiP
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

    def _on_escape(self) -> None:
        if self.isFullScreen():
            self.toggle_fullscreen()
        elif self.cameras.view == View.FOCUS:
            self.cameras.set_view(View.GRID)

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
            self.nav.show()
            self.sidebar.show()
            self.video_bar.show()
            self.statusBar().show()
        else:
            self.nav.hide()
            self.sidebar.hide()
            self.video_bar.hide()
            self.statusBar().hide()
            self.showFullScreen()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.cameras.set_window_visible(True)
        if self.tray:
            self.tray.set_window_visible(True)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self.photo_dialog.hide()
        self.cameras.set_window_visible(False)
        if self.tray:
            self.tray.set_window_visible(False)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and self.isVisible():
            self.cameras.set_window_visible(not self.isMinimized())

    def apply_tray_settings(self) -> None:
        wanted = self.cfg.tray_enabled and tray_available()
        if wanted and not self.tray:
            tray = TrayIcon(self.windowIcon(), self)
            tray.toggle_window_requested.connect(self.toggle_main_window)
            tray.pip_requested.connect(self.enter_pip)
            tray.snapshot_requested.connect(self.snapshot)
            tray.record_requested.connect(self.toggle_record)
            tray.quit_requested.connect(self.quit_app)
            tray.audio_toggled.connect(self._set_audio)
            tray.alerts_paused_toggled.connect(self._set_alerts_paused)
            tray.set_audio(self.cfg.audio_enabled)
            tray.set_alerts_paused(self.cfg.alerts_paused)
            tray.set_recording(self.cameras.any_recording())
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
        self._save_settings()
        self.apply_tray_settings()
        self.updates.set_enabled(self.cfg.check_updates)
        if not self.cfg.check_updates and self.nav.update_notice.state == "available":
            self.nav.update_notice.hide()  # an update already chosen goes on
        self.cameras.apply_history()
        self._show_events()
        if i18n.resolve(self.cfg.language) != previous_language and self._confirm_restart(previous_language):
            self.restart_requested = True
            self.close()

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
