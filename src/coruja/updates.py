"""Checking for a newer version of Coruja.

Asks the GitHub API for the latest release when the app starts, then once a day. Nothing
about the user or the cameras is sent: the request carries only the app version, in the
User-Agent that GitHub asks API clients for. The check can be turned off in Settings.
"""

import logging
import os
import re
import threading
from collections.abc import Callable
from typing import NamedTuple

import requests
from PySide6.QtCore import QObject, QTimer, Signal

from . import __version__

log = logging.getLogger(__name__)

REPOSITORY = "marcio-goveia/coruja"
LATEST_RELEASE_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
WEBSITE = "https://marcio-goveia.github.io/coruja/"
TIMEOUT_S = 15
FIRST_CHECK_MS = 10_000  # after start, so the check never slows the cameras down
CHECK_EVERY_MS = 24 * 60 * 60 * 1000

_VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")


class Release(NamedTuple):
    version: str
    notes_url: str  # the release page on GitHub, with what changed


def parse_version(text: str) -> tuple[int, int, int] | None:
    """(major, minor, patch) of "2.1.0" or "v2.1.0"; None for anything else, pre-releases included."""
    match = _VERSION.fullmatch(text.strip())
    if not match:
        return None
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def installed_version() -> str:
    """This version, or CORUJA_PRETEND_VERSION to test updates with the current release."""
    return os.environ.get("CORUJA_PRETEND_VERSION") or __version__


def is_newer(candidate: str, current: str | None = None) -> bool:
    new, old = parse_version(candidate), parse_version(current or installed_version())
    return new is not None and old is not None and new > old


def download_page(language: str) -> str:
    """The download section of the website, in the app's language when the site has it."""
    return f"{WEBSITE}{'pt-br/' if language == 'pt_BR' else ''}#download"


def fetch_latest() -> Release | None:
    """The latest published release, or None if GitHub cannot be reached or answers oddly."""
    try:
        response = requests.get(
            LATEST_RELEASE_API,
            headers={"Accept": "application/vnd.github+json", "User-Agent": f"Coruja/{__version__}"},
            timeout=TIMEOUT_S,
        )
        response.raise_for_status()
        data = response.json()
        return Release(version=str(data["tag_name"]).removeprefix("v"), notes_url=str(data["html_url"]))
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        log.info("Could not check for updates: %s", exc)
        return None


class UpdateChecker(QObject):
    """Emits `available` when a release newer than this version is published."""

    available = Signal(object)  # Release
    _fetched = Signal(object)  # Release | None, from the worker thread

    def __init__(self, parent: QObject | None = None, fetch: Callable[[], Release | None] | None = None):
        super().__init__(parent)
        self._fetch = fetch or fetch_latest
        self._busy = False
        self._enabled = False
        self.latest: Release | None = None  # the newest release found, if newer than this version
        self._first = QTimer(self)
        self._first.setSingleShot(True)
        self._first.setInterval(FIRST_CHECK_MS)
        self._first.timeout.connect(self.check)
        self._daily = QTimer(self)
        self._daily.setInterval(CHECK_EVERY_MS)
        self._daily.timeout.connect(self.check)
        self._fetched.connect(self._on_fetched)  # queued: delivered in the thread of this object

    def set_enabled(self, enabled: bool) -> None:
        if enabled == self._enabled:
            return
        self._enabled = enabled
        if enabled:
            self._first.start()
            self._daily.start()
        else:
            self._first.stop()
            self._daily.stop()

    def check(self) -> None:
        if not self._enabled or self._busy:
            return
        self._busy = True
        threading.Thread(
            target=lambda: self._fetched.emit(self._fetch()), name="update-check", daemon=True
        ).start()

    def _on_fetched(self, release: Release | None) -> None:
        self._busy = False
        if not self._enabled or release is None or not is_newer(release.version):
            return
        log.info("Coruja %s is available", release.version)
        if release != self.latest:
            self.latest = release
            self.available.emit(release)
