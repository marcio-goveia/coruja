"""Motion detection on the decoded video (runs on this computer)."""

import logging
import time

import numpy as np
from PySide6.QtCore import QObject, Signal

from .imaging import downscale_gray

log = logging.getLogger(__name__)

# Fraction of changed pixels needed per sensitivity level.
THRESHOLDS = {"high": 0.004, "medium": 0.012, "low": 0.035}
FRAMES_REQUIRED = 3  # consecutive frames over the threshold
GLOBAL_CHANGE = 0.5  # more than this changed at once = lighting/IR switch, not motion
ANALYSIS_SIZE = (160, 90)
PIXEL_DELTA = 25  # gray-level difference that counts as "changed"
BACKGROUND_RATE = 0.15  # running-average weight of each new frame


class LocalMotionDetector(QObject):
    """Frame differencing against a running-average background."""

    detected = Signal(float)  # fraction of the image that changed

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.sensitivity = "medium"
        self._background: np.ndarray | None = None
        self._consecutive = 0
        self._suppressed_until = 0.0

    def reset(self) -> None:
        self._background = None
        self._consecutive = 0

    def suppress(self, seconds: float) -> None:
        """Ignore motion for a while (e.g. while the camera itself is moving)."""
        self._suppressed_until = max(self._suppressed_until, time.monotonic() + seconds)
        self.reset()

    def process(self, frame: np.ndarray | None) -> None:
        if frame is None:
            return
        gray = downscale_gray(frame, ANALYSIS_SIZE)
        if self._background is None:
            self._background = gray
            return
        diff = np.abs(gray - self._background)
        self._background += BACKGROUND_RATE * (gray - self._background)
        changed = float((diff > PIXEL_DELTA).mean())

        if changed > GLOBAL_CHANGE:
            log.debug("Global image change (%.0f%%): resetting the background", changed * 100)
            self.suppress(2)
            return
        if time.monotonic() < self._suppressed_until:
            self._consecutive = 0
            return
        if changed >= THRESHOLDS.get(self.sensitivity, THRESHOLDS["medium"]):
            self._consecutive += 1
            if self._consecutive >= FRAMES_REQUIRED:
                self._consecutive = 0
                log.info("Motion detected (%.1f%% of the image)", changed * 100)
                self.detected.emit(changed)
        else:
            self._consecutive = 0
