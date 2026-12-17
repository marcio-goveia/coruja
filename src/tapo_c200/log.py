"""Logging setup: stderr plus a small rotating file in the XDG state folder."""

import logging
import re
from logging.handlers import RotatingFileHandler

from .resources import xdg_dir

LOG_FILE = xdg_dir("XDG_STATE_HOME", ".local/state") / "tapo-c200.log"
_CREDENTIALS_RE = re.compile(r"(rtsp://)[^\s/@]+@")


class RedactingFormatter(logging.Formatter):
    """Never let camera credentials reach a log, whatever a library puts in a message."""

    def format(self, record: logging.LogRecord) -> str:
        return _CREDENTIALS_RE.sub(r"\1***@", super().format(record))


def setup_logging(debug: bool = False) -> None:
    formatter = RedactingFormatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(LOG_FILE, maxBytes=512_000, backupCount=2, encoding="utf-8"))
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
