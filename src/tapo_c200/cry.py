"""On-device baby-cry detection with the YAMNet audio classifier (LiteRT)."""

import contextlib
import importlib.util
import logging
import platform
import queue
import threading
import zipfile
from collections import deque
from typing import Any

import numpy as np
from PySide6.QtCore import QObject, Signal

from .i18n import tr
from .resources import IS_MACOS, MODEL_PATH
from .stream import AUDIO_RATE

log = logging.getLogger(__name__)

YAMNET_WINDOW = 15600  # 0.975 s at 16 kHz
HOP_SAMPLES = AUDIO_RATE // 2  # classify every 0.5 s
CRY_CLASSES = ("Baby cry, infant cry", "Crying, sobbing")

# Score thresholds per sensitivity (max of the crying classes).
CRY_THRESHOLDS = {"high": 0.15, "medium": 0.30, "low": 0.50}
CRY_HITS_REQUIRED = 2  # positive windows ...
CRY_HITS_WINDOW = 4  # ... among the last N windows


# LiteRT (TensorFlow Lite) has no build for Intel Macs: crying detection is off there.
RUNTIME_SUPPORTED = not (IS_MACOS and platform.machine() == "x86_64")


def runtime_available() -> bool:
    return importlib.util.find_spec("ai_edge_litert") is not None


def load_labels() -> list[str]:
    """YAMNet class names (stored in the zip appended to the .tflite file)."""
    with zipfile.ZipFile(MODEL_PATH) as archive:
        return archive.read("yamnet_label_list.txt").decode().splitlines()


def load_interpreter(num_threads: int = 1) -> Any:
    from ai_edge_litert.interpreter import Interpreter

    interpreter = Interpreter(model_path=str(MODEL_PATH), num_threads=num_threads)
    interpreter.allocate_tensors()
    return interpreter


class HitVoter:
    """Fires when enough of the recent windows were positive (filters single spikes)."""

    def __init__(self, required: int = CRY_HITS_REQUIRED, window: int = CRY_HITS_WINDOW):
        self.required = required
        self._recent: deque[bool] = deque(maxlen=window)

    def add(self, hit: bool) -> bool:
        self._recent.append(hit)
        if sum(self._recent) >= self.required:
            self._recent.clear()
            return True
        return False


class CryDetector(QObject):
    """Runs YAMNet on the camera audio in a background thread."""

    score = Signal(float)  # latest crying score (0..1)
    detected = Signal(float)
    error = Signal(str)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.sensitivity = "medium"
        self._queue: queue.Queue[bytes] = queue.Queue(maxsize=100)
        self._thread: threading.Thread | None = None
        self._running = False

    @property
    def running(self) -> bool:
        return self._running

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="cry-detector", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=3)
            self._thread = None

    def feed(self, chunk: bytes) -> None:
        if self._running:
            # If the classifier fell behind, skip audio rather than lag.
            with contextlib.suppress(queue.Full):
                self._queue.put_nowait(chunk)

    def _run(self) -> None:
        try:
            labels = load_labels()
            classes = [labels.index(name) for name in CRY_CLASSES]
            interpreter = load_interpreter()
            input_index = interpreter.get_input_details()[0]["index"]
            output_index = interpreter.get_output_details()[0]["index"]
        except Exception as exc:  # missing runtime or model
            log.exception("Cry detector unavailable")
            self._running = False
            self.error.emit(tr("Cry detector unavailable: {error}", error=exc))
            return

        window = np.zeros(YAMNET_WINDOW, np.float32)
        new_samples = 0
        voter = HitVoter()
        while self._running:
            try:
                chunk = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            samples = np.frombuffer(chunk, np.int16).astype(np.float32) / 32768.0
            window = np.concatenate((window, samples))[-YAMNET_WINDOW:]
            new_samples += len(samples)
            if new_samples < HOP_SAMPLES:
                continue
            new_samples = 0

            interpreter.set_tensor(input_index, window)
            interpreter.invoke()
            scores = interpreter.get_tensor(output_index)[0]
            value = float(max(scores[i] for i in classes))
            self.score.emit(value)
            if voter.add(value >= CRY_THRESHOLDS.get(self.sensitivity, 0.3)):
                log.info("Crying detected (score %.2f)", value)
                self.detected.emit(value)
