"""Application entry point: command line, logging, Qt setup and restart."""

import argparse
import logging
import os
import sys

from PySide6.QtCore import QCoreApplication, QProcess
from PySide6.QtWidgets import QApplication

from . import APP_ID, APP_NAME, APP_SLUG, __version__, i18n
from . import config as config_mod
from .log import log_file, setup_logging
from .migrate import delete_stored_alert_photos, import_legacy_settings
from .resources import IS_LINUX

log = logging.getLogger(__name__)


def parse_args(argv: list[str]) -> tuple[argparse.Namespace, list[str]]:
    """Our options; anything else (e.g. Qt's -platform) is left for QApplication."""
    parser = argparse.ArgumentParser(prog=APP_SLUG, description="View and control a Tapo C200 camera.")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument(
        "--self-test",
        nargs="?",
        const="",
        metavar="REPORT",
        help="check the installation and exit; optionally also write the report to a file",
    )
    parser.add_argument("--debug", action="store_true", help="verbose log (also CORUJA_DEBUG=1)")
    return parser.parse_known_args(argv)


def _prefer_xwayland() -> None:
    """GNOME on Wayland ignores "always on top" for native Wayland windows; under XWayland
    the PiP window floats as expected. CORUJA_WAYLAND=1 keeps native Wayland. Linux only."""
    if (
        IS_LINUX
        and os.environ.get("XDG_SESSION_TYPE") == "wayland"
        and "QT_QPA_PLATFORM" not in os.environ
        and os.environ.get("CORUJA_WAYLAND") != "1"
    ):
        os.environ["QT_QPA_PLATFORM"] = "xcb"


def _restart() -> None:
    """Start a fresh copy of the app the way this one was started (e.g. to apply a language)."""
    if getattr(sys, "frozen", False):
        QProcess.startDetached(sys.executable, [])
    else:
        QProcess.startDetached(sys.executable, ["-m", "coruja"])


def main(argv: list[str] | None = None) -> int:
    args, qt_args = parse_args(sys.argv[1:] if argv is None else argv)
    QCoreApplication.setApplicationName(APP_SLUG)  # folder names (see resources.app_dir)
    if args.self_test is not None:
        from .selftest import run

        return run(report_path=args.self_test or None)

    setup_logging(debug=args.debug or os.environ.get("CORUJA_DEBUG") == "1")
    log.info("%s %s starting on %s (log: %s)", APP_NAME, __version__, sys.platform, log_file())
    _prefer_xwayland()

    from . import selfupdate
    from .ui.main_window import MainWindow  # after the platform choice
    from .ui.style import apply_theme

    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)  # may keep running in the tray; quitting is explicit
    import_legacy_settings()  # first start after the rename from "Tapo C200"
    delete_stored_alert_photos()
    selfupdate.cleanup(selfupdate.detect())  # what an earlier update left behind
    cfg = config_mod.load()
    i18n.set_language(cfg.language)
    i18n.install_qt_translations(app)
    apply_theme(app)

    window = MainWindow(cfg)
    window.show()
    exit_code = app.exec()
    if window.pending_update is not None:
        try:
            selfupdate.apply(window.pending_update, relaunch=window.restart_requested)
            return exit_code
        except OSError:
            log.exception("Could not start the update")
    if window.restart_requested:
        _restart()
    return exit_code
