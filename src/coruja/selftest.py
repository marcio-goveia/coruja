"""Headless self-test used by the packaging scripts (`coruja --self-test [REPORT]`).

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

import numpy as np
from PySide6.QtWidgets import QApplication

from . import __version__
from .cry import crying_score, load_model
from .resources import ICON_PATH, IS_WINDOWS, SOUNDS_DIR, ffmpeg_path
from .yamnet import WINDOW_SAMPLES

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
    """The crying model loads and gives a plausible answer (silence is not crying)."""
    try:
        score = crying_score(load_model(), np.zeros(WINDOW_SAMPLES, np.float32))
        report.check("yamnet model", 0 <= score < 0.1, f"silence scores {score:.3f}")
    except Exception as exc:
        report.check("yamnet model", False, str(exc))


def _check_update_signature(report: _Report) -> None:
    """Updates can be verified: the built-in key loads and Ed25519 works in this build."""
    import base64

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from .selfupdate import PUBLIC_KEYS, UpdateError, verify_checksums

    try:
        key = Ed25519PrivateKey.generate()
        raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        sums = b"0" * 64 + b"  coruja.deb\n"
        good = verify_checksums(sums, key.sign(sums), (base64.b64encode(raw).decode(),)) == {
            "coruja.deb": "0" * 64
        }
        try:
            verify_checksums(sums, key.sign(sums), PUBLIC_KEYS)  # not signed by the project
            refused = False
        except UpdateError:
            refused = True
        report.check("update signature", good and refused)
    except Exception as exc:
        report.check("update signature", False, str(exc))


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
    _check_update_signature(report)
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
