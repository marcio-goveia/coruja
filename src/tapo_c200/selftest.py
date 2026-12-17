"""Headless self-test used by the packaging scripts (`tapo-c200 --self-test [REPORT]`).

Checks that data files, Python modules, the AI runtime and every ffmpeg feature the
stream needs are present: a package that passes can show, record and analyze video.
The report goes to stdout and, if given, to a file (GUI builds on Windows have no console).
"""

import importlib
import os
import platform
import subprocess
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from . import __version__
from .cry import CRY_CLASSES, RUNTIME_SUPPORTED, load_interpreter, load_labels, runtime_available
from .resources import ICON_PATH, IS_WINDOWS, MODEL_PATH, SOUNDS_DIR, ffmpeg_path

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
_POPEN_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0


class _Report:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.failures: list[str] = []

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        self.add(f"[{'ok' if ok else 'FAIL'}] {name} {detail}".rstrip())
        if not ok:
            self.failures.append(name)

    def add(self, line: str) -> None:
        self.lines.append(line)
        print(line, flush=True)


def _run(cmd: list[str]) -> str:
    result = subprocess.run(
        cmd, capture_output=True, encoding="utf-8", errors="replace", check=False, creationflags=_POPEN_FLAGS
    )
    return result.stdout


def _check_ai(report: _Report) -> None:
    labels_ok = MODEL_PATH.exists() and all(name in load_labels() for name in CRY_CLASSES)
    report.check("yamnet model", labels_ok)
    if not RUNTIME_SUPPORTED:
        report.check(
            "tflite runtime", True, f"not available on {platform.machine()} macOS (crying alerts off)"
        )
        return
    if not runtime_available():
        report.check("tflite runtime", False, "ai_edge_litert is missing")
        return
    try:
        load_interpreter()
        report.check("tflite runtime", True)
    except Exception as exc:
        report.check("tflite runtime", False, str(exc))


def _check_ffmpeg(report: _Report) -> None:
    ffmpeg = ffmpeg_path()
    version = _run([ffmpeg, "-hide_banner", "-version"]).split("\n", 1)[0] if ffmpeg else ""
    report.check("ffmpeg", bool(ffmpeg), f"{ffmpeg} {version}")
    if not ffmpeg:
        return
    for flag, names in FFMPEG_REQUIREMENTS.items():
        available = set(_run([ffmpeg, "-hide_banner", flag]).replace(",", " ").split())
        missing = [name for name in names if name not in available]
        report.check(f"ffmpeg {flag[1:]}", not missing, "missing: " + ", ".join(missing) if missing else "")


def run(report_path: str | None = None) -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication(sys.argv[:1])
    report = _Report()

    report.check("version", True, f"{__version__} on {sys.platform} {platform.machine()}")
    _check_ai(report)
    report.check("sounds", all((SOUNDS_DIR / name).exists() for name in ("alert.wav", "chime.wav")))
    report.check("icon", ICON_PATH.exists())
    _check_ffmpeg(report)
    for module in MODULES:
        try:
            importlib.import_module(module)
            report.check(f"module {module}", True)
        except ImportError as exc:
            report.check(f"module {module}", False, str(exc))
    import keyring

    report.check("keyring backend", True, keyring.get_keyring().__class__.__module__)
    app.quit()
    report.add("SELF-TEST " + ("FAILED: " + ", ".join(report.failures) if report.failures else "PASSED"))
    if report_path:
        Path(report_path).write_text("\n".join(report.lines) + "\n", encoding="utf-8")
    return 1 if report.failures else 0
