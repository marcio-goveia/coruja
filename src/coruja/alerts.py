"""Alert sources (local motion, camera motion, baby crying) and their notifications."""

import logging
import math
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal, NamedTuple

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal

from .config import CameraConfig, Config
from .cry import CryDetector
from .i18n import tr
from .imaging import encode_jpeg
from .motion import LocalMotionDetector
from .notifications import Notifier
from .onvif import MotionWatcher

log = logging.getLogger(__name__)

AlertKind = Literal["motion", "cry", "test"]
HISTORY_KINDS = ("motion", "cry")  # "test" never enters the events
LOCAL_MOTION_INTERVAL_MS = 200  # analyze 5 frames per second


def alert_texts(kind: AlertKind) -> tuple[str, str]:
    """(title, body) of a notification, in the current language."""
    return {
        "motion": (tr("Motion detected"), tr("The camera detected motion.")),
        "cry": (tr("Baby crying"), tr("Baby crying detected in the camera audio.")),
        "test": (tr("Notification test"), tr("Coruja notifications are working.")),
    }[kind]


class AlertEvent(NamedTuple):
    """An entry of a camera's recent events."""

    when: float  # time.time()
    kind: AlertKind
    photo: bytes = b""  # JPEG of the moment (motion only), while it is only in memory
    photo_path: Path | None = None  # the photo in the event history, when it is kept
    stored: bool = False  # in the event history on disk

    @property
    def title(self) -> str:
        return alert_texts(self.kind)[0]

    @property
    def has_photo(self) -> bool:
        return bool(self.photo) or self.photo_path is not None

    def load_photo(self) -> bytes:
        """The JPEG data, or b"" if the file is gone."""
        if self.photo or self.photo_path is None:
            return self.photo
        try:
            return self.photo_path.read_bytes()
        except OSError as exc:
            log.warning("Could not read an event photo: %s", exc)
            return b""


class AlertManager(QObject):
    """Starts one camera's detectors as its settings ask and turns detections into notifications."""

    alert_raised = Signal(object)  # AlertEvent
    cry_score = Signal(float)  # latest crying score while the detector runs
    cry_stopped = Signal()
    motion_status = Signal(str)  # human-readable state of the motion source
    error = Signal(str)

    def __init__(
        self,
        app_cfg: Config,
        cfg: CameraConfig,
        notifier: Notifier,
        frame_source: Callable[[], np.ndarray | None],
        parent: QObject | None = None,
        clock: Callable[[], float] = time.monotonic,
        camera_name: Callable[[], str] = lambda: "",
    ):
        super().__init__(parent)
        self.app_cfg = app_cfg
        self.cfg = cfg
        self._camera_name = camera_name
        self.notifier = notifier
        self._frame_source = frame_source
        self._clock = clock
        self._last_alert_at: dict[str, float] = {"motion": -math.inf, "cry": -math.inf}
        self._stream_active = False

        self.local_motion = LocalMotionDetector(self)
        self.local_motion.detected.connect(lambda _changed: self.raise_alert("motion"))
        self._motion_timer = QTimer(self)
        self._motion_timer.setInterval(LOCAL_MOTION_INTERVAL_MS)
        self._motion_timer.timeout.connect(lambda: self.local_motion.process(self._frame_source()))

        self.cry = CryDetector(self)
        self.cry.score.connect(self.cry_score)
        self.cry.detected.connect(lambda _score: self.raise_alert("cry"))
        self.cry.error.connect(self.error)

        self._watcher: MotionWatcher | None = None

    # ---------- settings
    @property
    def _uses_local_motion(self) -> bool:
        return self.cfg.notify_motion and self.cfg.motion_source == "local"

    @property
    def _uses_camera_motion(self) -> bool:
        return self.cfg.notify_motion and self.cfg.motion_source == "camera" and self.cfg.has_stream_account

    def apply(self, stream_active: bool) -> None:
        """Start or stop each detector to match the settings."""
        self._stream_active = stream_active
        cfg = self.cfg
        self.cry.sensitivity = cfg.cry_sensitivity
        if cfg.notify_cry and stream_active:
            self.cry.start()
        else:
            self.cry.stop()
            self.cry_stopped.emit()

        self.local_motion.sensitivity = cfg.motion_sensitivity
        if self._uses_local_motion:
            if not self._motion_timer.isActive():
                self.local_motion.reset()
                self._motion_timer.start()
            self.motion_status.emit(tr("Analyzing the video on this computer"))
        else:
            self._motion_timer.stop()

        if self._uses_camera_motion:
            if not self._watcher:
                self.restart_camera_watcher()
        else:
            self._stop_watcher()
            if not self._uses_local_motion:
                self.motion_status.emit("")

    def restart_camera_watcher(self) -> None:
        """(Re)subscribe to the camera's events, e.g. after the camera settings changed."""
        self._stop_watcher()
        if not self._uses_camera_motion:
            return
        cfg = self.cfg
        watcher = MotionWatcher(cfg.host, cfg.rtsp_user, cfg.rtsp_password, self)
        watcher.motion.connect(lambda: self.raise_alert("motion"))
        watcher.status.connect(self.motion_status)
        watcher.start()
        self._watcher = watcher

    def _stop_watcher(self) -> None:
        if self._watcher:
            self._watcher.stop()
            self._watcher = None

    # ---------- inputs
    def feed_audio(self, chunk: bytes) -> None:
        self.cry.feed(chunk)

    def suppress_motion(self, seconds: float) -> None:
        """The camera is about to move: its own motion is not an alert."""
        self.local_motion.suppress(seconds)

    # ---------- alerts
    def raise_alert(self, kind: AlertKind) -> bool:
        """Notify unless an alert of the same kind was raised within the cooldown."""
        now = self._clock()
        if kind != "test":
            if self.app_cfg.alerts_paused:
                return False
            if now - self._last_alert_at[kind] < self.app_cfg.alert_cooldown_s:
                return False
            self._last_alert_at[kind] = now
        title, body = alert_texts(kind)
        name = self._camera_name()
        heading = tr("{camera}: {alert}", camera=name, alert=title) if name else title
        self.notifier.notify(heading, body, urgent=(kind == "cry"), play_sound=self.app_cfg.alert_sound)
        if kind != "test":
            log.info("Alert: %s", kind)
            # Crying is heard, not seen: a photo would not show what happened.
            frame = self._frame_source() if kind == "motion" else None
            photo = encode_jpeg(frame) if frame is not None else b""
            self.alert_raised.emit(AlertEvent(time.time(), kind, photo))
        return True

    def shutdown(self) -> None:
        self.cry.stop()
        self._motion_timer.stop()
        self._stop_watcher()
