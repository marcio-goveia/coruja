"""Application entry point: command line, logging, Qt setup and restart."""

import argparse
import logging
import os
import sys

from PySide6.QtWidgets import QApplication

from . import APP_ID, APP_NAME, __version__, i18n
from . import config as config_mod
from .log import LOG_FILE, setup_logging
from .resources import use_bundled_tools

log = logging.getLogger(__name__)


def parse_args(argv: list[str]) -> tuple[argparse.Namespace, list[str]]:
    """Our options; anything else (e.g. Qt's -platform) is left for QApplication."""
    parser = argparse.ArgumentParser(prog="tapo-c200", description="View and control a Tapo C200 camera.")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument("--self-test", action="store_true", help="check the installation and exit")
    parser.add_argument("--debug", action="store_true", help="verbose log (also TAPO_DEBUG=1)")
    return parser.parse_known_args(argv)


def _prefer_xwayland() -> None:
    """GNOME on Wayland ignores "always on top" for native Wayland windows; under XWayland
    the PiP window floats as expected. TAPO_WAYLAND=1 keeps native Wayland."""
    if (
        os.environ.get("XDG_SESSION_TYPE") == "wayland"
        and "QT_QPA_PLATFORM" not in os.environ
        and os.environ.get("TAPO_WAYLAND") != "1"
    ):
        os.environ["QT_QPA_PLATFORM"] = "xcb"


def _restart() -> None:
    """Start a fresh process the same way this one was started (e.g. to apply a language)."""
    if getattr(sys, "frozen", False):
        os.execv(sys.executable, [sys.executable])
    os.execv(sys.executable, [sys.executable, "-m", "tapo_c200"])


def main(argv: list[str] | None = None) -> int:
    args, qt_args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.self_test:
        from .selftest import run

        return run()

    setup_logging(debug=args.debug or os.environ.get("TAPO_DEBUG") == "1")
    log.info("%s %s starting (log: %s)", APP_NAME, __version__, LOG_FILE)
    use_bundled_tools()
    _prefer_xwayland()

    from .ui.main_window import MainWindow  # after the platform choice
    from .ui.style import apply_theme

    app = QApplication([sys.argv[0], *qt_args])
    cfg = config_mod.load()
    i18n.set_language(cfg.language)
    i18n.install_qt_translations(app)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)  # may keep running in the tray; quitting is explicit
    apply_theme(app)

    window = MainWindow(cfg)
    window.show()
    exit_code = app.exec()
    if window.restart_requested:
        _restart()
    return exit_code
