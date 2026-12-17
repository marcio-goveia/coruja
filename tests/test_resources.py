import sys
from pathlib import Path

import pytest

from tapo_c200 import resources


def test_data_dir_override(tmp_path, monkeypatch):
    monkeypatch.setenv("TAPO_DATA_DIR", str(tmp_path))
    assert resources.app_dir("config") == tmp_path / "config"
    assert resources.app_dir("cache") == tmp_path / "cache"


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="XDG folders")
def test_linux_folders_follow_xdg(tmp_path, monkeypatch):
    monkeypatch.delenv("TAPO_DATA_DIR")
    for variable in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
        monkeypatch.setenv(variable, str(tmp_path / variable))
    # Same folders as version 1.0 (which built them from the XDG variables by hand).
    assert resources.app_dir("config") == tmp_path / "XDG_CONFIG_HOME" / "tapo-c200"
    assert resources.app_dir("cache") == tmp_path / "XDG_CACHE_HOME" / "tapo-c200"
    assert resources.app_dir("state") == tmp_path / "XDG_STATE_HOME" / "tapo-c200"


def test_platform_folders_are_per_user(monkeypatch):
    monkeypatch.delenv("TAPO_DATA_DIR")
    for kind in ("config", "cache", "state"):
        path = resources.app_dir(kind)
        assert path.is_absolute()
        assert "tapo-c200" in path.parts
        assert Path.home() in path.parents


def test_ffmpeg_override(monkeypatch):
    monkeypatch.setenv("TAPO_FFMPEG", "/opt/x/ffmpeg")
    assert resources.ffmpeg_path() == "/opt/x/ffmpeg"


def test_ffmpeg_from_a_frozen_bundle(tmp_path, monkeypatch):
    monkeypatch.delenv("TAPO_FFMPEG")
    name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / name).write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert resources.ffmpeg_path() == str(tmp_path / "bin" / name)
