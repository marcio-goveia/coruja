"""Logging setup: stderr (when there is one) plus a small rotating file in the app's log folder."""

import logging
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .resources import app_dir


def log_file() -> Path:
    return app_dir("state") / "tapo-c200.log"


_CREDENTIALS_RE = re.compile(r"(rtsp://)[^\s/@]+@")


class RedactingFormatter(logging.Formatter):
    """Never let camera credentials reach a log, whatever a library puts in a message."""

    def format(self, record: logging.LogRecord) -> str:
        return _CREDENTIALS_RE.sub(r"\1***@", super().format(record))


def setup_logging(debug: bool = False) -> None:
    formatter = RedactingFormatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    # Windowed builds on Windows have no console: sys.stderr is None there.
    handlers: list[logging.Handler] = [logging.StreamHandler()] if sys.stderr is not None else []
    path = log_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(path, maxBytes=512_000, backupCount=2, encoding="utf-8"))
    except OSError:
        pass  # read-only home: stderr only
    root = logging.getLogger()
    for handler in handlers:
        handler.setFormatter(formatter)
        root.addHandler(handler)
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    # Third-party libraries stay quiet unless something goes wrong.
    for noisy in ("urllib3", "requests", "pytapo", "keyring"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
