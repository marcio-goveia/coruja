"""The cameras at run time: one session per camera, and the manager that decides which
video each one needs.

A camera's video runs only when something needs it:

- FOCUS: shown large (main window or PiP), in the camera's own quality (HD by default).
- TILE: shown in the mosaic, in SD.
- BACKGROUND: not shown; video in SD only while its alerts analyze the video here
  (local motion, crying). Camera-side (ONVIF) motion needs no video at all.
"""

import enum
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import psutil
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QImage

from .alerts import AlertEvent, AlertManager
from .camera import CameraController
from .config import SD_STREAM, CameraConfig, Config, forget_camera_secrets
from .history import EventHistory, default_folder
from .i18n import tr
from .notifications import Notifier
from .stream import CameraStream, ffmpeg_available

log = logging.getLogger(__name__)

MAX_EVENTS = 50  # per camera, kept in memory with their photos
HISTORY_CLEANUP_MS = 60 * 60 * 1000  # the app may stay open for weeks
MAX_HISTORY = 500  # per camera, shown when the event history is kept on disk


class Demand(enum.IntEnum):
    BACKGROUND = 0
    TILE = 1
    FOCUS = 2


class View(str, enum.Enum):
    GRID = "grid"
    FOCUS = "focus"


class CameraSession(QObject):
    """One camera: its video stream, its control connection and its alerts."""

    frame_ready = Signal(QImage)
    audio_chunk = Signal(bytes)
    changed = Signal()  # name, connection, stream or alert state changed
    alert_raised = Signal(object)  # AlertEvent
    stream_status = Signal(str)
    recording_saved = Signal(str)

    def __init__(
        self,
        app_cfg: Config,
        cfg: CameraConfig,
        notifier: Notifier,
        name: Callable[[CameraConfig], str],
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.app_cfg = app_cfg
        self.cfg = cfg
        self._name = name
        self.demand = Demand.BACKGROUND
        self.stream: CameraStream | None = None
        self.stream_name: str | None = None  # stream1/stream2 while the video runs
        self._recording_since: float | None = None
        self.video_connected = False
        self.video_failed = False  # the video dropped or could not be opened; retrying
        self.last_alert: tuple[str, float] | None = None  # (title, time.time())
        self.events: list[AlertEvent] = []  # newest first
        # Set by the manager: stores the event in the history, if it is kept.
        self.keep_event: Callable[[AlertEvent], AlertEvent] = lambda event: event
        self.control = CameraController(self)
        self._control_open = False
        # Last known control state, shown when the camera is selected again.
        self.control_status: tuple[bool, str] | None = None  # (connected, model / error)
        self.control_state: dict[str, Any] = {}
        self.presets: dict[str, str] = {}
        self.control.connected.connect(self._on_control_connected)
        self.control.result.connect(self._on_control_result)
        self.alerts = AlertManager(
            app_cfg, cfg, notifier, self.last_frame, self, camera_name=lambda: self.name
        )
        self.alerts.alert_raised.connect(self._on_alert)

    @property
    def id(self) -> str:
        return self.cfg.id

    @property
    def name(self) -> str:
        return self._name(self.cfg)

    @property
    def recording(self) -> bool:
        return bool(self.stream and self.stream.recording)

    @property
    def recording_since(self) -> float | None:
        """When the current recording started (time.time())."""
        return self._recording_since if self.recording else None

    def last_frame(self) -> np.ndarray | None:
        return self.stream.last_frame if self.stream else None

    # ---------- video
    def wanted_stream(self) -> str | None:
        """The stream this camera's demand calls for, or None for no video."""
        cfg = self.cfg
        if not cfg.has_stream_account:
            return None
        if self.demand == Demand.FOCUS:
            return cfg.stream
        alerts_need_video = cfg.alerts_need_video and not self.app_cfg.alerts_paused
        if self.demand == Demand.TILE or alerts_need_video:
            return SD_STREAM
        return None

    def set_demand(self, demand: Demand) -> None:
        self.demand = demand
        if demand == Demand.FOCUS:
            self.open_control()
        self.update()

    def update(self, force: bool = False) -> None:
        """Start, stop or switch the video to match the demand (force: restart it)."""
        wanted = self.wanted_stream()
        if self.recording and not force and self.stream_name is not None:
            wanted = self.stream_name  # never cut a recording to change quality
        if force or wanted != self.stream_name:
            self._stop_stream()
            if wanted and ffmpeg_available():
                self._start_stream(wanted)
        self.alerts.apply(stream_active=self.stream is not None)
        self.changed.emit()

    def _start_stream(self, stream_name: str) -> None:
        stream = CameraStream(self.cfg.rtsp_url(stream_name), parent=self)
        stream.frame_ready.connect(self.frame_ready)
        stream.audio_chunk.connect(self.audio_chunk)
        stream.audio_chunk.connect(self.alerts.feed_audio)
        stream.status.connect(self.stream_status)
        stream.connected.connect(lambda ok, source=stream: self._on_video_connected(source, ok))
        stream.recording_saved.connect(self.recording_saved)
        stream.start()
        self.stream = stream
        self.stream_name = stream_name
        log.info("%s: video started (%s)", self.cfg.id, stream_name)

    def _stop_stream(self) -> None:
        if self.stream:
            self.stream.stop()
            self.stream.deleteLater()
            log.info("%s: video stopped", self.cfg.id)
        self.stream = None
        self.stream_name = None
        self.video_connected = False
        self.video_failed = False

    def _on_video_connected(self, source: CameraStream, connected: bool) -> None:
        if source is not self.stream:  # a stopped stream's last word
            return
        self.video_connected = connected
        self.video_failed = not connected
        self.changed.emit()

    # ---------- control (pan/tilt, switches): only once the camera is shown large
    def open_control(self) -> None:
        if self._control_open or not self.cfg.host:
            return
        self._control_open = True
        self.control.configure(self.cfg)
        self.control.open_session()

    def _on_control_connected(self, ok: bool, message: str) -> None:
        self.control_status = (ok, message)
        if ok:
            self.control.load_state()

    def _on_control_result(self, tag: str, result: object) -> None:
        if tag == "state" and isinstance(result, dict):
            self.control_state = result
        elif tag == "presets" and isinstance(result, dict):
            self.presets = result

    def reconnect(self) -> None:
        """Apply changed settings: new control session, watcher and video."""
        self._control_open = False
        self.control_status = None
        if self.demand == Demand.FOCUS:
            self.open_control()
        self.alerts.restart_camera_watcher()
        self.update(force=True)

    # ---------- recordings
    def start_recording(self, path: Path) -> bool:
        if not self.stream:
            return False
        self.stream.start_recording(path)
        self._recording_since = time.time()
        self.changed.emit()
        return True

    def stop_recording(self) -> None:
        if self.stream and self.stream.recording:
            self.stream.stop_recording()
            self.update()  # the demand may have changed while recording
        self.changed.emit()

    # ---------- alerts
    def _on_alert(self, event: AlertEvent) -> None:
        self.last_alert = (event.title, event.when)
        self.events.insert(0, self.keep_event(event))
        self.trim_events()
        self.alert_raised.emit(event)
        self.changed.emit()

    def trim_events(self) -> None:
        """Bound the list, and more tightly the photos held in memory."""
        del self.events[MAX_HISTORY if self.app_cfg.keep_history else MAX_EVENTS :]
        in_memory = [i for i, event in enumerate(self.events) if event.photo]
        for index in in_memory[MAX_EVENTS:]:
            self.events[index] = self.events[index]._replace(photo=b"")

    def shutdown(self) -> None:
        self._stop_stream()
        self.alerts.shutdown()
        self.control.shutdown()


class LoadMonitor(QObject):
    """Warns when the app (with its ffmpeg processes) keeps most of the CPU busy."""

    overloaded = Signal(bool)

    INTERVAL_MS = 5000
    HIGH = 85.0  # % of all cores
    LOW = 65.0
    SAMPLES = 3  # consecutive samples over HIGH (or under LOW) to change state

    def __init__(self, parent: QObject | None = None, sampler: Callable[[], float] | None = None):
        super().__init__(parent)
        self.is_overloaded = False
        self._sampler = sampler or self._cpu_percent
        self._streak = 0
        self._processes: dict[int, psutil.Process] = {}
        self._timer = QTimer(self)
        self._timer.setInterval(self.INTERVAL_MS)
        self._timer.timeout.connect(self.sample)

    def start(self) -> None:
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _cpu_percent(self) -> float:
        """CPU use of this process and its children, as a share of the whole machine."""
        try:
            me = psutil.Process()
            current = [me, *me.children(recursive=True)]
        except psutil.Error:
            return 0.0
        total = 0.0
        alive: dict[int, psutil.Process] = {}
        for process in current:
            # Reuse Process objects: cpu_percent() measures since the previous call on it.
            tracked = self._processes.get(process.pid, process)
            try:
                total += tracked.cpu_percent(None)
                alive[process.pid] = tracked
            except psutil.Error:
                pass
        self._processes = alive
        return total / (psutil.cpu_count() or 1)

    def sample(self) -> None:
        load = self._sampler()
        crossing = load < self.LOW if self.is_overloaded else load > self.HIGH
        self._streak = self._streak + 1 if crossing else 0
        if self._streak >= self.SAMPLES:
            self._streak = 0
            self.is_overloaded = not self.is_overloaded
            log.warning("CPU load %.0f%%: %s", load, "overloaded" if self.is_overloaded else "back to normal")
            self.overloaded.emit(self.is_overloaded)


class CameraManager(QObject):
    """All cameras: which one is selected, what is visible, and so what each one streams."""

    cameras_changed = Signal()  # added, removed, renamed or reordered
    selection_changed = Signal()
    view_changed = Signal()
    camera_changed = Signal(str)  # camera id: connection or alert state
    frame_ready = Signal(str, QImage)  # (camera id, image)
    audio_chunk = Signal(bytes)  # the selected camera's sound
    alert_raised = Signal(str, object)  # (camera id, AlertEvent)
    stream_status = Signal(str, str)  # (camera id, message)
    recording_saved = Signal(str, str)  # (camera id, path)
    history_error = Signal(str)  # the event history could not be written
    history_cleaned = Signal()  # old events were deleted

    def __init__(self, app_cfg: Config, notifier: Notifier, parent: QObject | None = None):
        super().__init__(parent)
        self.app_cfg = app_cfg
        self.notifier = notifier
        self.sessions: list[CameraSession] = []
        self.view = View.GRID if len(app_cfg.cameras) > 1 else View.FOCUS
        self.selected_id: str | None = app_cfg.extra.get("selected_camera")
        self.window_visible = True
        self.pip_active = False
        self._shut_down = False
        self.history: EventHistory | None = None
        for cam in app_cfg.cameras:
            self._add_session(cam)
        self.apply_history()
        self._cleanup_timer = QTimer(self)
        self._cleanup_timer.setInterval(HISTORY_CLEANUP_MS)
        self._cleanup_timer.timeout.connect(self.clean_history)
        self._cleanup_timer.start()
        if self.selected is None and self.sessions:
            self.selected_id = self.sessions[0].id
        self.load = LoadMonitor(self)

    # ---------- lookup
    def display_name(self, cam: CameraConfig) -> str:
        if cam.name:
            return cam.name
        index = next((i for i, c in enumerate(self.app_cfg.cameras) if c.id == cam.id), 0)
        return tr("Camera {number}", number=index + 1)

    def session(self, camera_id: str | None) -> CameraSession | None:
        return next((s for s in self.sessions if s.id == camera_id), None)

    @property
    def selected(self) -> CameraSession | None:
        return self.session(self.selected_id)

    # ---------- list changes
    def _add_session(self, cam: CameraConfig) -> CameraSession:
        session = CameraSession(self.app_cfg, cam, self.notifier, self.display_name, self)
        camera_id = cam.id
        session.frame_ready.connect(lambda image: self.frame_ready.emit(camera_id, image))
        session.audio_chunk.connect(lambda chunk: self._on_audio(camera_id, chunk))
        session.changed.connect(lambda: self.camera_changed.emit(camera_id))
        session.alert_raised.connect(lambda event: self.alert_raised.emit(camera_id, event))
        session.stream_status.connect(lambda message: self.stream_status.emit(camera_id, message))
        session.recording_saved.connect(lambda path: self.recording_saved.emit(camera_id, path))
        session.keep_event = lambda event: self._keep_event(session, event)
        self.sessions.append(session)
        return session

    # ---------- event history
    def history_folder(self) -> Path:
        chosen = self.app_cfg.history_folder
        return Path(chosen) if chosen else default_folder()

    def apply_history(self) -> None:
        """Follow the history settings: store what is still only in memory, show what is stored.

        Turning it off, or changing the folder, leaves the stored files where they are.
        """
        if not self.app_cfg.keep_history:
            self.history = None
            return
        folder = self.history_folder()
        if self.history is not None and self.history.folder == folder:
            self.clean_history()
            return
        self.history = EventHistory(folder)
        for session in self.sessions:
            # Oldest first, as the index is written in order.
            unsaved = [self._keep_event(session, e) for e in reversed(session.events) if not e.stored]
            session.events = [e for e in reversed(unsaved) if not e.stored]
        stored = self.history.load(MAX_HISTORY)
        for session in self.sessions:
            events = [*session.events, *stored.get(session.id, [])]
            session.events = sorted(events, key=lambda e: e.when, reverse=True)
            session.trim_events()
        self.clean_history()

    def clean_history(self) -> None:
        """Delete the stored events older than the user's limit, if there is one."""
        days = self.app_cfg.history_days
        if self.history is None or days <= 0:
            return
        limit = time.time() - days * 24 * 60 * 60
        try:
            deleted = self.history.delete_before(limit)
        except OSError as exc:
            log.error("Could not clean the event history: %s", exc)
            return
        if deleted:
            for session in self.sessions:
                session.events = [e for e in session.events if not (e.stored and e.when < limit)]
            self.history_cleaned.emit()

    def _keep_event(self, session: CameraSession, event: AlertEvent) -> AlertEvent:
        if self.history is None:
            return event
        try:
            return self.history.add(event, session.id, session.name)
        except OSError as exc:  # it stays in memory
            log.error("Could not store an event in the history: %s", exc)
            self.history_error.emit(str(exc))
            return event

    def add_camera(self, cam: CameraConfig) -> None:
        self.app_cfg.cameras.append(cam)
        self._add_session(cam)
        if self.selected is None:
            self.selected_id = cam.id
        self.cameras_changed.emit()
        self.apply_demands()

    def remove_camera(self, camera_id: str) -> None:
        session = self.session(camera_id)
        if not session:
            return
        session.shutdown()
        self.sessions.remove(session)
        session.deleteLater()
        self.app_cfg.cameras = [c for c in self.app_cfg.cameras if c.id != camera_id]
        forget_camera_secrets(camera_id)
        if self.selected_id == camera_id:
            self.selected_id = self.sessions[0].id if self.sessions else None
            self.selection_changed.emit()
        if len(self.sessions) <= 1:
            self.view = View.FOCUS
            self.view_changed.emit()
        self.cameras_changed.emit()
        self.apply_demands()

    def move_camera(self, camera_id: str, index: int) -> None:
        cams = self.app_cfg.cameras
        cam = self.app_cfg.camera(camera_id)
        if cam is None:
            return
        cams.remove(cam)
        cams.insert(max(0, min(index, len(cams))), cam)
        order = {c.id: i for i, c in enumerate(cams)}
        self.sessions.sort(key=lambda s: order[s.id])
        self.cameras_changed.emit()

    def camera_edited(self, camera_id: str) -> None:
        """Settings of one camera changed: reconnect it."""
        session = self.session(camera_id)
        if session:
            session.reconnect()
        self.cameras_changed.emit()

    # ---------- what is shown
    def select(self, camera_id: str, focus: bool = True) -> None:
        if self.session(camera_id) is None:
            return
        changed = camera_id != self.selected_id
        self.selected_id = camera_id
        self.app_cfg.extra["selected_camera"] = camera_id
        if changed:
            self.selection_changed.emit()
        if focus:
            self.set_view(View.FOCUS)
        else:
            self.apply_demands()

    def set_view(self, view: View) -> None:
        if view == View.GRID and len(self.sessions) < 2:
            view = View.FOCUS
        if view != self.view:
            self.view = view
            self.view_changed.emit()
        self.apply_demands()

    def set_window_visible(self, visible: bool) -> None:
        self.window_visible = visible
        self.apply_demands()

    def set_pip_active(self, active: bool) -> None:
        self.pip_active = active
        self.apply_demands()

    def demand_for(self, session: CameraSession) -> Demand:
        selected = session.id == self.selected_id
        if self.pip_active:
            return Demand.FOCUS if selected else Demand.BACKGROUND
        if not self.window_visible:
            return Demand.BACKGROUND
        if self.view == View.GRID:
            return Demand.TILE
        return Demand.FOCUS if selected else Demand.BACKGROUND

    def apply_demands(self) -> None:
        if self._shut_down:  # closing also hides the window: do not start the videos again
            return
        for session in self.sessions:
            session.set_demand(self.demand_for(session))

    def _on_audio(self, camera_id: str, chunk: bytes) -> None:
        if camera_id == self.selected_id:
            self.audio_chunk.emit(chunk)

    # ---------- lifecycle
    def start(self) -> None:
        self.apply_demands()
        self.load.start()

    def reconnect_all(self) -> None:
        for session in self.sessions:
            session.reconnect()

    def shutdown(self) -> None:
        self._shut_down = True
        self._cleanup_timer.stop()
        self.load.stop()
        for session in self.sessions:
            session.shutdown()

    def any_recording(self) -> bool:
        return any(s.recording for s in self.sessions)

    def summary(self) -> dict[str, Any]:
        """Counts for the status bar."""
        return {
            "total": len(self.sessions),
            "online": sum(1 for s in self.sessions if s.video_connected),
            "streaming": sum(1 for s in self.sessions if s.stream is not None),
        }
