"""Live playback of the camera audio."""

from PySide6.QtCore import QIODevice, QObject
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices

from .stream import AUDIO_RATE

MAX_PLAYBACK_LATENCY_BYTES = AUDIO_RATE * 2 // 2  # drop audio beyond 0.5 s of backlog


class AudioPlayer(QObject):
    """Plays 16 kHz mono s16le chunks through the default output device."""

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._sink: QAudioSink | None = None
        self._device: QIODevice | None = None
        self._volume = 0.8
        self.enabled = False

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        if enabled:
            self._open()
        else:
            self._close()

    def set_volume(self, volume: float) -> None:
        self._volume = volume
        if self._sink:
            self._sink.setVolume(volume)

    def _open(self) -> None:
        if self._sink:
            return
        fmt = QAudioFormat()
        fmt.setSampleRate(AUDIO_RATE)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self._sink = QAudioSink(QMediaDevices.defaultAudioOutput(), fmt, self)
        self._sink.setBufferSize(AUDIO_RATE * 2)  # 1 s
        self._sink.setVolume(self._volume)
        self._device = self._sink.start()

    def _close(self) -> None:
        if self._sink:
            self._sink.stop()
            self._sink.deleteLater()
        self._sink = None
        self._device = None

    def feed(self, chunk: bytes) -> None:
        if not (self.enabled and self._sink and self._device):
            return
        backlog = self._sink.bufferSize() - self._sink.bytesFree()
        if backlog > MAX_PLAYBACK_LATENCY_BYTES:
            return  # keep latency low: drop instead of queueing
        self._device.write(chunk)
