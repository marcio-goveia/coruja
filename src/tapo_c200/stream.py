"""Single-connection camera stream.

The C200 accepts only one RTSP session per stream path, so one ffmpeg process
feeds everything from a single connection:

  * raw BGR video frames  -> stdout          (display, snapshots)
  * 16 kHz mono PCM audio -> extra pipe      (playback, cry detection)
  * MPEG-TS (H.264 copy + AAC) -> extra pipe (recording; discarded when idle)
"""

import io
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import IO, BinaryIO, cast

import numpy as np
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from .i18n import tr

log = logging.getLogger(__name__)

AUDIO_RATE = 16000
AUDIO_CHUNK_BYTES = AUDIO_RATE * 2 // 10  # 100 ms of s16le mono
_VIDEO_SIZE_RE = re.compile(r"Stream #0:\d+.*Video: .*?[ ,](\d{2,5})x(\d{2,5})[ ,\[]")
STALL_TIMEOUT_S = 10
TS_PACKET_SIZE = 188


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


class CameraStream(QObject):
    frame_ready = Signal(QImage)
    audio_chunk = Signal(bytes)
    status = Signal(str)
    connected = Signal(bool)
    recording_saved = Signal(str)

    def __init__(self, url: str, realtime_input: bool = False, parent: QObject | None = None):
        super().__init__(parent)
        self.url = url
        self.width = self.height = 0  # detected from ffmpeg's stream info on connect
        self._size_known = threading.Event()
        self.realtime_input = realtime_input  # for local test files (-re)
        self.last_frame: np.ndarray | None = None
        self.fps = 0.0
        self._running = False
        self._proc: subprocess.Popen[bytes] | None = None
        self._supervisor: threading.Thread | None = None
        self._last_frame_time = 0.0
        self._rec_lock = threading.Lock()
        self._rec_file: BinaryIO | None = None
        self._rec_needs_alignment = False
        self._rec_path: Path | None = None
        self._rec_final_path: Path | None = None

    # ---------- lifecycle
    def start(self) -> None:
        self._running = True
        self._supervisor = threading.Thread(target=self._supervise, name="stream", daemon=True)
        self._supervisor.start()

    def stop(self) -> None:
        self._running = False
        if self.recording:
            self.stop_recording()
        self._kill()
        if self._supervisor:
            self._supervisor.join(timeout=5)

    def _kill(self) -> None:
        proc = self._proc
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()

    def _build_command(self, audio_fd: int, ts_fd: int) -> list[str]:
        # "info" level so the input stream description (with the frame size) is printed.
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "info", "-nostats", "-nostdin"]
        if self.url.startswith("rtsp://"):
            cmd += [
                "-rtsp_transport",
                "tcp",
                "-timeout",
                "5000000",
                "-fflags",
                "nobuffer",
                "-flags",
                "low_delay",
            ]
        if self.realtime_input:
            cmd += ["-re", "-stream_loop", "-1"]
        cmd += [
            "-i",
            self.url,
            # video for display
            "-map",
            "0:v:0",
            "-pix_fmt",
            "bgr24",
            "-f",
            "rawvideo",
            "pipe:1",
            # audio for playback/detection
            "-map",
            "0:a:0?",
            "-ac",
            "1",
            "-ar",
            str(AUDIO_RATE),
            "-f",
            "s16le",
            f"pipe:{audio_fd}",
            # recording feed
            # (dump_extra repeats SPS/PPS at every keyframe so a recording can start
            # mid-stream and still be decodable)
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-c:v",
            "copy",
            "-bsf:v",
            "h264_mp4toannexb,dump_extra=freq=keyframe",
            "-c:a",
            "aac",
            "-b:a",
            "48k",
            "-f",
            "mpegts",
            f"pipe:{ts_fd}",
        ]
        return cmd

    def _supervise(self) -> None:
        backoff = 1.0
        while self._running:
            self.status.emit(tr("Connecting to the stream…"))
            audio_r, audio_w = os.pipe()
            ts_r, ts_w = os.pipe()
            try:
                proc = subprocess.Popen(
                    self._build_command(audio_w, ts_w),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    pass_fds=(audio_w, ts_w),
                    bufsize=0,
                )
            except OSError as exc:
                for fd in (audio_r, audio_w, ts_r, ts_w):
                    os.close(fd)
                log.error("Cannot start ffmpeg: %s", exc)
                self.status.emit(tr("Failed to start ffmpeg: {error}", error=exc))
                return
            # The child owns the write ends now.
            os.close(audio_w)
            os.close(ts_w)
            self._proc = proc

            self._size_known.clear()
            readers = [
                threading.Thread(target=self._read_stderr, args=(proc.stderr,), daemon=True),
                threading.Thread(target=self._read_audio, args=(audio_r,), daemon=True),
                threading.Thread(target=self._read_ts, args=(ts_r,), daemon=True),
            ]
            for reader in readers:
                reader.start()

            self._last_frame_time = time.monotonic()
            watchdog = threading.Thread(target=self._watchdog, args=(proc,), daemon=True)
            watchdog.start()

            assert proc.stdout is not None and proc.stderr is not None
            got_frames = self._read_video(proc.stdout)
            self._kill()
            # ffmpeg's log may contain the URL with credentials: only the exit code is logged.
            log.info("ffmpeg exited (code %s, got frames: %s)", proc.poll(), got_frames)
            for reader in readers:
                reader.join(timeout=2)
            self.connected.emit(False)

            if not self._running:
                break
            if got_frames:
                backoff = 1.0
                self.status.emit(tr("Stream lost, reconnecting…"))
            else:
                self.status.emit(
                    tr("Failed to open the stream. Retrying in {seconds}s", seconds=f"{backoff:.0f}")
                )
            self._sleep(backoff)
            backoff = min(backoff * 2, 15)

    def _watchdog(self, proc: subprocess.Popen[bytes]) -> None:
        while self._running and proc.poll() is None:
            if time.monotonic() - self._last_frame_time > STALL_TIMEOUT_S:
                log.warning("No video for %ss: restarting ffmpeg", STALL_TIMEOUT_S)
                proc.kill()
                return
            time.sleep(1)

    def _sleep(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while self._running and time.monotonic() < end:
            time.sleep(0.1)

    # ---------- readers
    def _read_stderr(self, pipe: IO[bytes]) -> None:
        """Detect the native frame size, then drain ffmpeg's log.

        The log can contain the RTSP URL with credentials: it is never printed or stored.
        """
        for raw in iter(pipe.readline, b""):
            if self._size_known.is_set():
                continue
            match = _VIDEO_SIZE_RE.search(raw.decode("utf-8", "replace"))
            if match:
                self.width, self.height = int(match.group(1)), int(match.group(2))
                self._size_known.set()

    def _read_video(self, pipe: IO[bytes]) -> bool:
        while not self._size_known.wait(0.5):
            if not self._running or self._proc is None or self._proc.poll() is not None:
                return False
        frame_bytes = self.width * self.height * 3
        buffer = bytearray(frame_bytes)
        view = memoryview(buffer)
        count, t0 = 0, time.monotonic()
        got_any = False
        while self._running:
            filled = 0
            while filled < frame_bytes:
                n = cast("io.RawIOBase", pipe).readinto(view[filled:])
                if not n:
                    return got_any
                filled += n
            if not got_any:
                got_any = True
                self.connected.emit(True)
                self.status.emit(tr("Stream connected"))
            self._last_frame_time = time.monotonic()
            frame = np.frombuffer(buffer, np.uint8).reshape(self.height, self.width, 3).copy()
            self.last_frame = frame
            image = QImage(
                frame.data, self.width, self.height, 3 * self.width, QImage.Format.Format_BGR888
            ).copy()
            self.frame_ready.emit(image)
            count += 1
            elapsed = time.monotonic() - t0
            if elapsed >= 2:
                self.fps = count / elapsed
                count, t0 = 0, time.monotonic()
        return got_any

    def _read_audio(self, fd: int) -> None:
        with os.fdopen(fd, "rb", buffering=0) as pipe:
            pending = b""
            while True:
                data = pipe.read(AUDIO_CHUNK_BYTES)
                if not data:
                    return
                pending += data
                while len(pending) >= AUDIO_CHUNK_BYTES:
                    self.audio_chunk.emit(pending[:AUDIO_CHUNK_BYTES])
                    pending = pending[AUDIO_CHUNK_BYTES:]

    def _read_ts(self, fd: int) -> None:
        total = 0  # bytes read so far, to align recordings to 188-byte TS packets
        with os.fdopen(fd, "rb", buffering=0) as pipe:
            while True:
                data = pipe.read(65536)
                if not data:
                    return
                start_offset = total
                total += len(data)
                with self._rec_lock:
                    if not self._rec_file:
                        continue
                    if self._rec_needs_alignment:
                        skip = (-start_offset) % TS_PACKET_SIZE
                        if skip >= len(data):
                            continue
                        data = data[skip:]
                        self._rec_needs_alignment = False
                    self._rec_file.write(data)

    # ---------- recording
    @property
    def recording(self) -> bool:
        return self._rec_file is not None

    def start_recording(self, final_path: Path) -> None:
        ts_path = final_path.with_suffix(".ts")
        with self._rec_lock:
            self._rec_file = ts_path.open("wb")
            self._rec_needs_alignment = True
            self._rec_path = ts_path
            self._rec_final_path = final_path

    def stop_recording(self) -> None:
        with self._rec_lock:
            if not self._rec_file:
                return
            self._rec_file.close()
            self._rec_file = None
            ts_path, final_path = self._rec_path, self._rec_final_path
        assert ts_path is not None and final_path is not None
        threading.Thread(target=self._remux, args=(ts_path, final_path), daemon=True).start()

    def _remux(self, ts_path: Path, final_path: Path) -> None:
        """Convert the recorded MPEG-TS to MP4 (no re-encoding)."""
        result = subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(ts_path),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(final_path),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if result.returncode == 0 and final_path.exists():
            ts_path.unlink(missing_ok=True)
            log.info("Recording saved: %s", final_path)
            self.recording_saved.emit(str(final_path))
        else:
            log.warning(
                "Could not convert the recording to MP4 (code %s); keeping %s", result.returncode, ts_path
            )
            self.recording_saved.emit(str(ts_path))  # keep the playable .ts
