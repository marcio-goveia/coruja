"""Bundled data files, user folders and bundled command-line tools."""

import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QStandardPaths

DATA_DIR = Path(__file__).resolve().parent / "data"
ICON_PATH = DATA_DIR / "icon.svg"
MODEL_PATH = DATA_DIR / "models" / "yamnet.tflite"
SOUNDS_DIR = DATA_DIR / "sounds"


def xdg_dir(variable: str, fallback: str) -> Path:
    """An XDG base directory (config, cache, state) for this app."""
    return Path(os.environ.get(variable) or Path.home() / fallback) / "tapo-c200"


def user_folder(location: QStandardPaths.StandardLocation) -> Path:
    """The user's folder for a kind of file (e.g. ~/Pictures or ~/Imagens), as the
    desktop (and Flatpak) define it."""
    path = QStandardPaths.writableLocation(location)
    return Path(path) if path else Path.home()


def new_media_path(location: QStandardPaths.StandardLocation, suffix: str) -> Path:
    """A timestamped file name in <user folder>/Tapo, creating the folder."""
    folder = user_folder(location) / "Tapo"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / time.strftime(f"tapo_%Y-%m-%d_%H-%M-%S{suffix}")


def use_bundled_tools() -> None:
    """Packaged builds ship their own ffmpeg in <app dir>/bin: put it first on PATH.

    TAPO_TOOLS_DIR overrides the location (used by tests and development builds).
    """
    candidates = []
    if os.environ.get("TAPO_TOOLS_DIR"):
        candidates.append(Path(os.environ["TAPO_TOOLS_DIR"]))
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "bin")
    for folder in candidates:
        if (folder / "ffmpeg").exists():
            os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ.get('PATH', '')}"
            return
