"""Shared fixtures: an isolated home (config, cache, keyring) and offscreen Qt."""

import functools
import os
import shutil
import subprocess
from pathlib import Path

import pytest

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

    def notify(self, title, body, image_path=None, urgent=False, play_sound=True):
        self.sent.append(
            {"title": title, "body": body, "image": image_path, "urgent": urgent, "sound": play_sound}
        )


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
