"""Shared fixtures: an isolated home (config, cache, keyring) and offscreen Qt."""

import functools
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from coruja.config import CameraConfig

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """App folders under tmp_path, an in-memory keyring and a known ffmpeg."""
    monkeypatch.setenv("CORUJA_DATA_DIR", str(tmp_path / "app-data"))
    # CORUJA_TEST_FFMPEG: run the app code against another ffmpeg (e.g. the one we ship).
    monkeypatch.setenv("CORUJA_FFMPEG", os.environ.get("CORUJA_TEST_FFMPEG") or find_ffmpeg())
    secrets: dict[tuple[str, str], str] = {}

    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda service, name: secrets.get((service, name)))
    monkeypatch.setattr(
        keyring, "set_password", lambda service, name, value: secrets.update({(service, name): value})
    )
    monkeypatch.setattr(keyring, "delete_password", lambda service, name: secrets.pop((service, name)))

    from coruja import updates

    monkeypatch.setattr(updates, "fetch_latest", lambda: None)  # tests never ask GitHub
    return secrets


@functools.cache
def find_ffmpeg() -> str:
    """ffmpeg for test media: the system one, or imageio-ffmpeg's (all OSes, with H.264)."""
    system = shutil.which("ffmpeg")
    if system:
        return system
    import imageio_ffmpeg

    return str(imageio_ffmpeg.get_ffmpeg_exe())


class FakeNotifier:
    """Records notifications instead of showing them or playing sounds."""

    def __init__(self):
        self.sent: list[dict] = []

    def notify(self, title, body, urgent=False, play_sound=True):
        self.sent.append({"title": title, "body": body, "urgent": urgent, "sound": play_sound})


@pytest.fixture
def notifier():
    return FakeNotifier()


@pytest.fixture(scope="session")
def test_video(tmp_path_factory) -> Path:
    """6 s of 1280x720 H.264 + G.711 A-law audio at 8 kHz, like the camera sends."""
    ffmpeg = find_ffmpeg()
    path = tmp_path_factory.mktemp("media") / "camera.mov"
    result = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=1280x720:rate=15",
            "-f",
            "lavfi",
            "-i",
            "sine=f=440:sample_rate=8000",
            "-t",
            "6",
            "-c:v",
            "libx264",
            "-g",
            "15",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "pcm_alaw",
            "-ar",
            "8000",
            str(path),
        ],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        pytest.skip("this ffmpeg cannot encode H.264 test media")
    return path


def cameras(count: int) -> list[CameraConfig]:

    names = ["Living room", "Nursery", "Garage", "Porch"]
    return [
        CameraConfig(name=names[i % 4], host=f"192.0.2.{i + 1}", rtsp_user="u", notify_cry=False)
        for i in range(count)
    ]


@pytest.fixture
def make_window(qtbot, monkeypatch, notifier):
    """Main windows with the cameras, ffmpeg, the tray and notifications stubbed out."""
    from coruja import i18n
    from coruja import session as session_module
    from coruja.camera import CameraController
    from coruja.config import Config
    from coruja.ui import main_window as main_window_module
    from coruja.ui.main_window import MainWindow

    monkeypatch.setattr(main_window_module, "ffmpeg_available", lambda: False)
    monkeypatch.setattr(session_module, "ffmpeg_available", lambda: False)
    monkeypatch.setattr(main_window_module, "tray_available", lambda: True)
    monkeypatch.setattr(main_window_module, "Notifier", lambda *_args, **_kwargs: notifier)
    monkeypatch.setattr(CameraController, "open_session", lambda self: None)
    windows: list[MainWindow] = []

    def make(count: int = 1, **settings) -> MainWindow:
        window = MainWindow(Config(cameras=cameras(count), **settings))
        qtbot.addWidget(window)
        windows.append(window)
        window.show()
        qtbot.waitExposed(window)
        return window

    yield make
    for window in windows:
        window.quit_app()
    i18n.set_language("en")
