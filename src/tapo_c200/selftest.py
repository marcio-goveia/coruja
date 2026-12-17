"""Headless self-test used by the packaging scripts (`tapo-c200 --self-test`).

Checks that data files, Python modules, the AI runtime and every ffmpeg feature the
stream needs are present: a package that passes can show, record and analyze video.
"""

import importlib
import os
import shutil
import subprocess
import sys

from PySide6.QtWidgets import QApplication

from . import __version__
from .cry import CRY_CLASSES, load_interpreter, load_labels
from .resources import ICON_PATH, MODEL_PATH, SOUNDS_DIR, use_bundled_tools

# Everything stream.py asks ffmpeg for (a minimal build could lack some of it).
FFMPEG_REQUIREMENTS = {
    "-bsfs": ("h264_mp4toannexb", "dump_extra"),
    "-decoders": ("h264", "pcm_alaw", "aac"),
    "-encoders": ("rawvideo", "pcm_s16le", "aac"),
    "-muxers": ("rawvideo", "s16le", "mpegts", "mp4"),
    "-demuxers": ("rtsp", "mpegts"),
    "-protocols": ("rtp", "tcp", "pipe", "file"),  # RTSP itself is a demuxer
}
MODULES = ("numpy", "pytapo", "requests", "keyring", "PySide6.QtMultimedia")


class _Report:
    def __init__(self) -> None:
        self.failures: list[str] = []

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        print(f"[{'ok' if ok else 'FAIL'}] {name} {detail}".rstrip())
        if not ok:
            self.failures.append(name)


def _ffmpeg_features(ffmpeg: str, flag: str) -> set[str]:
    listing = subprocess.run(
        [ffmpeg, "-hide_banner", flag], capture_output=True, text=True, check=False
    ).stdout
    return set(listing.replace(",", " ").split())


def run() -> int:
    use_bundled_tools()
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication(sys.argv[:1])
    report = _Report()

    report.check("version", True, __version__)
    report.check("yamnet model", MODEL_PATH.exists() and all(c in load_labels() for c in CRY_CLASSES))
    try:
        load_interpreter()
        report.check("tflite runtime", True)
    except Exception as exc:
        report.check("tflite runtime", False, str(exc))
    report.check("sounds", all((SOUNDS_DIR / name).exists() for name in ("alert.wav", "chime.wav")))
    report.check("icon", ICON_PATH.exists())

    ffmpeg = shutil.which("ffmpeg")
    version = ""
    if ffmpeg:
        out = subprocess.run(
            [ffmpeg, "-hide_banner", "-version"], capture_output=True, text=True, check=False
        )
        version = out.stdout.splitlines()[0] if out.stdout else ""
    report.check("ffmpeg", bool(ffmpeg), f"{ffmpeg} {version}")
    if ffmpeg:
        for flag, names in FFMPEG_REQUIREMENTS.items():
            available = _ffmpeg_features(ffmpeg, flag)
            missing = [name for name in names if name not in available]
            report.check(
                f"ffmpeg {flag[1:]}", not missing, "missing: " + ", ".join(missing) if missing else ""
            )

    for module in MODULES:
        try:
            importlib.import_module(module)
            report.check(f"module {module}", True)
        except ImportError as exc:
            report.check(f"module {module}", False, str(exc))
    import keyring

    report.check("keyring backend", True, keyring.get_keyring().__class__.__module__)
    app.quit()
    print("SELF-TEST", "FAILED: " + ", ".join(report.failures) if report.failures else "PASSED")
    return 1 if report.failures else 0
