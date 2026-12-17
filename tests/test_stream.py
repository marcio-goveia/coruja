"""The single-connection ffmpeg pipeline, fed from a local file instead of the camera."""

import os
import subprocess

from tapo_c200.stream import AUDIO_RATE, CameraStream


def test_video_audio_and_recording(qtbot, test_video, tmp_path):
    stream = CameraStream(str(test_video), realtime_input=True)
    sizes: list[tuple[int, int]] = []
    audio_bytes = [0]
    saved: list[str] = []
    stream.frame_ready.connect(lambda image: sizes.append((image.width(), image.height())))
    stream.audio_chunk.connect(lambda chunk: audio_bytes.__setitem__(0, audio_bytes[0] + len(chunk)))
    stream.recording_saved.connect(saved.append)
    stream.start()
    try:
        qtbot.waitUntil(lambda: len(sizes) >= 10, timeout=15000)
        stream.start_recording(tmp_path / "clip.mp4")
        qtbot.wait(2500)
        stream.stop_recording()
        qtbot.waitUntil(lambda: bool(saved), timeout=15000)
    finally:
        stream.stop()

    assert sizes[-1] == (1280, 720)
    assert stream.last_frame is not None and stream.last_frame.shape == (720, 1280, 3)
    assert audio_bytes[0] > AUDIO_RATE  # more than half a second of 16 kHz s16le audio
    assert saved == [str(tmp_path / "clip.mp4")]
    assert not (tmp_path / "clip.ts").exists()

    # The recording holds the camera's H.264 video and AAC audio (checked with the app's ffmpeg).
    probe = subprocess.run(
        [os.environ["TAPO_FFMPEG"], "-hide_banner", "-i", saved[0]],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert "Video: h264" in probe.stderr
    assert "Audio: aac" in probe.stderr


def test_reconnects_after_a_missing_input(qtbot, tmp_path):
    stream = CameraStream(str(tmp_path / "missing.mov"))
    messages: list[str] = []
    stream.status.connect(messages.append)
    stream.start()
    try:
        qtbot.waitUntil(lambda: any("Retrying" in m for m in messages), timeout=10000)
    finally:
        stream.stop()


def test_local_receiver_accepts_one_connection():
    import socket
    import threading

    from tapo_c200.stream import LocalReceiver

    receiver = LocalReceiver()
    host, port = receiver.url.removeprefix("tcp://").split(":")
    assert host == "127.0.0.1"

    def ffmpeg_like_writer():
        with socket.create_connection((host, int(port))) as connection:
            connection.sendall(b"audio")

    threading.Thread(target=ffmpeg_like_writer).start()
    connection = receiver.accept(lambda: True)
    assert connection is not None
    with connection:
        data = b""
        while chunk := connection.recv(16):
            data += chunk
    assert data == b"audio"
    # The listener is closed after the first connection.
    try:
        socket.create_connection((host, int(port)), timeout=1).close()
        raise AssertionError("a second connection was accepted")
    except OSError:
        pass


def test_local_receiver_gives_up_when_ffmpeg_exits():
    from tapo_c200.stream import LocalReceiver

    assert LocalReceiver().accept(lambda: False) is None
