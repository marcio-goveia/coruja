"""Bundled data files, per-user folders and the ffmpeg executable, on every platform."""

import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Literal

from PySide6.QtCore import QCoreApplication, QStandardPaths

from . import APP_SLUG

DATA_DIR = Path(__file__).resolve().parent / "data"
ICON_PATH = DATA_DIR / "icon.svg"
MODEL_PATH = DATA_DIR / "models" / "yamnet.npz"
SOUNDS_DIR = DATA_DIR / "sounds"

IS_LINUX = sys.platform.startswith("linux")
IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"

AppDirKind = Literal["config", "cache", "state"]
_Location = QStandardPaths.StandardLocation


def app_dir(kind: AppDirKind) -> Path:
    """This app's folder for settings, cache or logs.

    Linux: ~/.config/coruja, ~/.cache/coruja, ~/.local/state/coruja (XDG variables
    and Flatpak respected). Windows: %LOCALAPPDATA%\\coruja. macOS: ~/Library/Application
    Support/coruja and ~/Library/Caches/coruja. CORUJA_DATA_DIR overrides everything
    (tests, portable use).
    """
    override = os.environ.get("CORUJA_DATA_DIR")
    if override:
        return Path(override) / kind
    # The application name decides the folder name; set it even before QApplication exists.
    if QCoreApplication.applicationName() != APP_SLUG:
        QCoreApplication.setApplicationName(APP_SLUG)
    location = {
        "config": _Location.AppDataLocation if IS_MACOS else _Location.AppConfigLocation,
        "cache": _Location.CacheLocation,
        "state": _Location.AppDataLocation if IS_MACOS else _Location.StateLocation,
    }[kind]
    path = QStandardPaths.writableLocation(location)
    if IS_MACOS and kind == "state":
        return Path(path) / "logs"
    return Path(path) if path else Path.home() / f".{APP_SLUG}" / kind


def user_folder(location: _Location) -> Path:
    """The user's folder for a kind of file (e.g. ~/Pictures or ~/Imagens)."""
    path = QStandardPaths.writableLocation(location)
    return Path(path) if path else Path.home()


_UNSAFE_IN_NAMES = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


def safe_folder_name(name: str) -> str:
    """A camera name usable as a folder name on every system."""
    return _UNSAFE_IN_NAMES.sub("_", name).strip(" ._") or "camera"


def new_media_path(location: _Location, suffix: str, camera: str = "", when: float | None = None) -> Path:
    """A file name with the time (`when`, or now) in <user folder>/Coruja[/<camera>], creating the folder."""
    folder = user_folder(location) / "Coruja"
    if camera:
        folder /= safe_folder_name(camera)
    folder.mkdir(parents=True, exist_ok=True)
    return folder / time.strftime(f"coruja_%Y-%m-%d_%H-%M-%S{suffix}", time.localtime(when))


def ffmpeg_path() -> str | None:
    """The ffmpeg to use: CORUJA_FFMPEG, then the one shipped in the package, then PATH."""
    override = os.environ.get("CORUJA_FFMPEG")
    if override:
        return override
    name = "ffmpeg.exe" if IS_WINDOWS else "ffmpeg"
    if getattr(sys, "frozen", False):
        # PyInstaller puts it in <bundle>/bin (onedir: _internal/bin; macOS: inside the .app).
        bundle = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        for folder in (bundle / "bin", Path(sys.executable).resolve().parent / "bin"):
            if (folder / name).exists():
                return str(folder / name)
    return shutil.which("ffmpeg")
