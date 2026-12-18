import json
import sys

import pytest

from coruja import config, migrate


@pytest.fixture
def real_folders(tmp_path, monkeypatch):
    """The app's real folder layout (no CORUJA_DATA_DIR), inside tmp_path."""
    monkeypatch.delenv("CORUJA_DATA_DIR")
    new_file = tmp_path / "config-home" / "coruja" / "config.json"
    monkeypatch.setattr(migrate, "config_file", lambda: new_file)
    old_file = tmp_path / "config-home" / "tapo-c200" / "config.json"
    old_file.parent.mkdir(parents=True)
    return old_file, new_file


def test_imports_the_old_settings_and_passwords(real_folders, isolated_home):
    old_file, new_file = real_folders
    old_file.write_text(json.dumps({"host": "10.0.0.5", "rtsp_user": "cam"}), encoding="utf-8")
    isolated_home[("tapo-c200-control", "rtsp_password")] = "secret"

    assert migrate.import_legacy_settings() is True
    assert json.loads(new_file.read_text(encoding="utf-8"))["host"] == "10.0.0.5"
    assert isolated_home[(config.KEYRING_SERVICE, "rtsp_password")] == "secret"
    assert old_file.exists()  # the old version keeps working
    if sys.platform != "win32":
        assert new_file.stat().st_mode & 0o777 == 0o600


def test_never_overwrites_existing_settings(real_folders):
    old_file, new_file = real_folders
    old_file.write_text("{}", encoding="utf-8")
    new_file.parent.mkdir(parents=True)
    new_file.write_text('{"host": "mine"}', encoding="utf-8")
    assert migrate.import_legacy_settings() is False
    assert "mine" in new_file.read_text(encoding="utf-8")


def test_nothing_to_import(real_folders):
    assert migrate.import_legacy_settings() is False


def test_skipped_with_an_explicit_data_folder(tmp_path):
    assert migrate.import_legacy_settings() is False  # conftest sets CORUJA_DATA_DIR


@pytest.mark.parametrize("layout", ["cache/{}", "{}/cache"])  # Linux and macOS, Windows
def test_photos_stored_by_older_versions_are_deleted(tmp_path, monkeypatch, layout):
    cache = tmp_path / layout.format("coruja")
    monkeypatch.delenv("CORUJA_DATA_DIR", raising=False)
    monkeypatch.setattr(migrate, "app_dir", lambda _kind: cache)
    folders = [cache / "events", tmp_path / layout.format("tapo-c200") / "events"]
    for folder in folders:
        folder.mkdir(parents=True)
        (folder / "motion_20260101_000000.jpg").write_bytes(b"x")
    (cache / "other").write_bytes(b"x")
    migrate.delete_stored_alert_photos()
    assert not any(folder.exists() for folder in folders)
    assert (cache / "other").exists()
