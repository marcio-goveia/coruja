"""Live audio playback and on-device baby-cry detection (YAMNet)."""

import queue
import threading
import zipfile
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, Signal
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices

from .i18n import tr
from .stream import AUDIO_RATE

MODEL_PATH = Path(__file__).resolve().parent / "models" / "yamnet.tflite"
YAMNET_WINDOW = 15600  # 0.975 s at 16 kHz
HOP_SAMPLES = AUDIO_RATE // 2  # classify every 0.5 s
MAX_PLAYBACK_LATENCY_BYTES = AUDIO_RATE * 2 // 2  # drop audio beyond 0.5 s of backlog

# Score thresholds per sensitivity (max of the two crying classes).
CRY_THRESHOLDS = {"high": 0.15, "medium": 0.30, "low": 0.50}
CRY_HITS_REQUIRED = 2  # positive windows ...
CRY_HITS_WINDOW = 4  # ... among the last N windows


class AudioPlayer(QObject):
    """Plays 16 kHz mono s16le chunks through the default output device."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sink: QAudioSink | None = None
        self._device = None
        self._volume = 0.8
        self.enabled = False

    def set_enabled(self, enabled: bool):
        self.enabled = enabled
        if enabled:
            self._open()
        else:
            self._close()

    def set_volume(self, volume: float):
        self._volume = volume
        if self._sink:
            self._sink.setVolume(volume)

    def _open(self):
        if self._sink:
            return
        fmt = QAudioFormat()
        fmt.setSampleRate(AUDIO_RATE)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.Int16)
        self._sink = QAudioSink(QMediaDevices.defaultAudioOutput(), fmt, self)
        self._sink.setBufferSize(AUDIO_RATE * 2)  # 1 s
        self._sink.setVolume(self._volume)
        self._device = self._sink.start()

    def _close(self):
        if self._sink:
            self._sink.stop()
            self._sink.deleteLater()
        self._sink = None
        self._device = None

    def feed(self, chunk: bytes):
        if not (self.enabled and self._sink and self._device):
            return
        backlog = self._sink.bufferSize() - self._sink.bytesFree()
        if backlog > MAX_PLAYBACK_LATENCY_BYTES:
            return  # keep latency low: drop instead of queueing
        self._device.write(chunk)


def load_labels() -> list[str]:
    with zipfile.ZipFile(MODEL_PATH) as archive:
        return archive.read("yamnet_label_list.txt").decode().splitlines()


class CryDetector(QObject):
    """Runs YAMNet on the camera audio in a background thread."""

    score = Signal(float)  # latest crying score (0..1)
    detected = Signal(float)
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sensitivity = "medium"
        self._queue: queue.Queue[bytes] = queue.Queue(maxsize=100)
        self._thread: threading.Thread | None = None
        self._running = False

    @property
    def running(self) -> bool:
        return self._running

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="cry-detector", daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=3)
            self._thread = None

    def feed(self, chunk: bytes):
        if self._running:
            try:
                self._queue.put_nowait(chunk)
            except queue.Full:
                pass

    def _run(self):
        try:
            from ai_edge_litert.interpreter import Interpreter

            labels = load_labels()
            cry_classes = [labels.index("Baby cry, infant cry"), labels.index("Crying, sobbing")]
            interpreter = Interpreter(model_path=str(MODEL_PATH), num_threads=1)
            interpreter.allocate_tensors()
            input_index = interpreter.get_input_details()[0]["index"]
            output_index = interpreter.get_output_details()[0]["index"]
        except Exception as exc:  # missing runtime/model
            self._running = False
            self.error.emit(tr("Cry detector unavailable: {error}", error=exc))
            return

        window = np.zeros(YAMNET_WINDOW, np.float32)
        new_samples = 0
        recent_hits: list[bool] = []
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
            value = float(max(scores[i] for i in cry_classes))
            self.score.emit(value)

            recent_hits.append(value >= CRY_THRESHOLDS.get(self.sensitivity, 0.3))
            recent_hits = recent_hits[-CRY_HITS_WINDOW:]
            if sum(recent_hits) >= CRY_HITS_REQUIRED:
                recent_hits.clear()
                self.detected.emit(value)
