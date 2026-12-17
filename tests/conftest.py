"""Shared fixtures: an isolated home (config, cache, keyring) and offscreen Qt."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Config, cache and state folders under tmp_path; an in-memory keyring."""
    for variable in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
        monkeypatch.setenv(variable, str(tmp_path / variable.lower()))
    secrets: dict[tuple[str, str], str] = {}

    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda service, name: secrets.get((service, name)))
    monkeypatch.setattr(
        keyring, "set_password", lambda service, name, value: secrets.update({(service, name): value})
    )
    monkeypatch.setattr(keyring, "delete_password", lambda service, name: secrets.pop((service, name)))

    from tapo_c200 import notifications

    monkeypatch.setattr(notifications, "SNAPSHOT_DIR", tmp_path / "snapshots")
    return secrets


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
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg not installed")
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
