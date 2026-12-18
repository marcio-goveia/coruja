"""One-time import of the settings of the app's previous name, "Tapo C200" (version 1.x).

The config file moves from the old per-user folder (e.g. ~/.config/tapo-c200) and the
passwords from the old keyring entry. The old copies are left untouched, so an older
version still works if someone goes back to it.
"""

import logging
import os
import shutil
from pathlib import Path

import keyring

from . import APP_SLUG
from .config import KEYRING_SERVICE, SECRET_FIELDS, config_file
from .resources import app_dir

log = logging.getLogger(__name__)

LEGACY_FOLDER = "tapo-c200"
LEGACY_KEYRING_SERVICE = "tapo-c200-control"


def import_legacy_settings() -> bool:
    """Copy the old settings if this app has none yet. True if something was imported."""
    if os.environ.get("CORUJA_DATA_DIR"):  # explicit data folder: nothing to look for
        return False
    new_file = config_file()
    # Same location as ours, with the old folder name (Linux, Windows and macOS alike).
    old_file = new_file.parent.parent / LEGACY_FOLDER / new_file.name
    if new_file.exists() or not old_file.exists():
        return False
    try:
        new_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(old_file, new_file)
        new_file.chmod(0o600)
    except OSError as exc:
        log.warning("Could not import the settings of Tapo C200: %s", exc)
        return False
    for name in SECRET_FIELDS:
        try:
            secret = keyring.get_password(LEGACY_KEYRING_SERVICE, name)
            if secret and not keyring.get_password(KEYRING_SERVICE, name):
                keyring.set_password(KEYRING_SERVICE, name, secret)
        except Exception as exc:  # keyring unavailable: the user re-enters the password
            log.warning("Could not import a password from the keyring: %s", exc)
    log.info("Imported the settings of Tapo C200 from %s", old_file.parent)
    return True


def delete_stored_alert_photos() -> None:
    """Up to 2.0.1 every alert left a photo in the cache folder; they are now kept in memory."""
    cache = app_dir("cache")
    folders = [cache / "events"]
    if not os.environ.get("CORUJA_DATA_DIR"):
        # The same folder under the old app name (on Windows the name is not the last part).
        parts = list(cache.parts)
        if APP_SLUG in parts:
            parts[len(parts) - 1 - parts[::-1].index(APP_SLUG)] = LEGACY_FOLDER
            folders.append(Path(*parts) / "events")
    for folder in folders:
        if folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
            log.info("Deleted the alert photos stored by older versions in %s", folder)
