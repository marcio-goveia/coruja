"""The event history on disk."""

import time

import pytest
from PySide6.QtWidgets import QDialog, QMessageBox

from coruja.alerts import AlertEvent
from coruja.config import CameraConfig, Config
from coruja.history import INDEX_NAME, EventHistory
from coruja.session import MAX_EVENTS, CameraManager
from coruja.ui.settings_dialog import SettingsDialog


def test_round_trip(tmp_path):
    history = EventHistory(tmp_path / "events")
    kept = history.add(AlertEvent(1_000_000.5, "motion", b"jpeg"), "cam1", "Baby/room")
    history.add(AlertEvent(1_000_001, "cry"), "cam1", "Baby/room")
    history.add(AlertEvent(1_000_002, "motion", b"other"), "cam2", "Garage")
    assert kept.photo == b"" and kept.load_photo() == b"jpeg"  # no longer in memory

    stored = EventHistory(tmp_path / "events").load(limit=10)
    assert [(e.kind, e.load_photo()) for e in stored["cam1"]] == [("cry", b""), ("motion", b"jpeg")]
    assert stored["cam2"][0].load_photo() == b"other"
    assert [e.kind for e in history.load(limit=1)["cam1"]] == ["cry"]


def test_the_folder_can_be_moved_and_photos_deleted(tmp_path):
    EventHistory(tmp_path / "a").add(AlertEvent(1, "motion", b"jpeg"), "cam1", "Room")
    (tmp_path / "a").rename(tmp_path / "b")
    event = EventHistory(tmp_path / "b").load(10)["cam1"][0]
    assert event.load_photo() == b"jpeg"
    assert event.photo_path is not None
    event.photo_path.unlink()
    assert event.load_photo() == b""


def test_cameras_with_the_same_name_do_not_overwrite_photos(tmp_path):
    history = EventHistory(tmp_path)
    first = history.add(AlertEvent(5, "motion", b"1"), "cam1", "Room")
    second = history.add(AlertEvent(5, "motion", b"2"), "cam2", "Room")
    assert (first.load_photo(), second.load_photo()) == (b"1", b"2")


def test_damaged_lines_are_skipped(tmp_path):
    history = EventHistory(tmp_path)
    history.add(AlertEvent(1, "cry"), "cam1", "Room")
    with (tmp_path / INDEX_NAME).open("a", encoding="utf-8") as index:
        index.write('{"time": 2, "kin\n[]\n\n{"time": "x", "kind": "cry", "camera_id": "cam1"}\n')
        index.write('{"time": 1e300, "kind": "cry", "camera_id": "cam1"}\n')
    history.add(AlertEvent(3, "cry"), "cam1", "Room")
    assert [e.when for e in history.load(10)["cam1"]] == [3, 1]


@pytest.fixture
def make_manager(qtbot, notifier):
    managers: list[CameraManager] = []

    def make(cfg: Config) -> CameraManager:
        managers.append(CameraManager(cfg, notifier))
        return managers[-1]

    yield make
    for manager in managers:
        manager.shutdown()


def config(**settings) -> Config:
    return Config(cameras=[CameraConfig(id="cam1", name="Room", host="192.0.2.1")], **settings)


def test_nothing_is_stored_by_default(make_manager, tmp_path):
    manager = make_manager(config(history_folder=str(tmp_path / "h")))
    manager.sessions[0]._on_alert(AlertEvent(1, "motion", b"jpeg"))
    assert manager.sessions[0].events[0].photo == b"jpeg"
    assert not (tmp_path / "h").exists()


def test_events_come_back_on_the_next_start(make_manager, tmp_path):
    cfg = config(keep_history=True, history_folder=str(tmp_path))
    session = make_manager(cfg).sessions[0]
    for when in range(1, MAX_EVENTS + 11):
        session._on_alert(AlertEvent(when, "motion", b"jpeg"))
    assert len(session.events) == MAX_EVENTS + 10
    again = make_manager(cfg).sessions[0]
    assert again.events == session.events
    assert again.last_alert is None  # an old alert is not shown as a new one


def test_turning_it_on_keeps_the_events_of_this_session(make_manager, tmp_path):
    cfg = config()
    manager = make_manager(cfg)
    session = manager.sessions[0]
    session._on_alert(AlertEvent(1, "motion", b"jpeg"))
    session._on_alert(AlertEvent(2, "cry"))
    cfg.keep_history, cfg.history_folder = True, str(tmp_path)
    manager.apply_history()
    manager.apply_history()  # saving the settings again does not duplicate them
    assert [(e.when, e.stored) for e in session.events] == [(2, True), (1, True)]
    cfg.keep_history = False
    manager.apply_history()
    session._on_alert(AlertEvent(3, "cry"))
    assert [e.when for e in EventHistory(tmp_path).load(10)["cam1"]] == [2, 1]
    cfg.keep_history = True
    manager.apply_history()
    assert [e.when for e in session.events] == [3, 2, 1]


def test_a_folder_that_fails_does_not_lose_the_alert(make_manager, tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    manager = make_manager(config(keep_history=True, history_folder=str(blocked)))
    errors: list[str] = []
    manager.history_error.connect(errors.append)
    session = manager.sessions[0]
    for when in range(MAX_EVENTS + 5):
        session._on_alert(AlertEvent(when, "motion", b"jpeg"))
    assert len(errors) == MAX_EVENTS + 5
    assert sum(bool(e.photo) for e in session.events) == MAX_EVENTS  # memory stays bounded


def test_settings_refuse_a_folder_that_cannot_be_written(qtbot, monkeypatch, tmp_path):
    warnings: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _parent, title, _text: warnings.append(title))
    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    cfg = Config()
    dialog = SettingsDialog(cfg)
    qtbot.addWidget(dialog)
    assert not dialog.choose_folder.isEnabled()
    dialog.keep_history.setChecked(True)
    dialog.history_folder.setText(str(blocked))
    dialog._accept()
    assert warnings == ["Event history"] and cfg.keep_history is False
    dialog.history_folder.setText(str(tmp_path / "new"))
    dialog._accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert (cfg.keep_history, cfg.history_folder) == (True, str(tmp_path / "new"))


DAY = 24 * 60 * 60


def test_old_events_are_deleted_and_nothing_else(tmp_path):
    folder = tmp_path / "events"
    history = EventHistory(folder)
    old = history.add(AlertEvent(100, "motion", b"old"), "cam1", "Room")
    history.add(AlertEvent(110, "cry"), "removed-camera", "Gone")
    new = history.add(AlertEvent(200, "motion", b"new"), "cam1", "Room")
    mine = folder / "Room" / "my own photo.jpg"
    mine.write_bytes(b"mine")
    outside = tmp_path / "outside.jpg"
    outside.write_bytes(b"outside")
    with (folder / INDEX_NAME).open("a", encoding="utf-8") as index:
        index.write('{"time": 1, "kind": "motion", "camera_id": "cam1", "photo": "../outside.jpg"}\n')

    assert history.delete_before(150) == 2
    assert old.load_photo() == b"" and new.load_photo() == b"new"
    assert mine.exists() and outside.exists()
    assert {cid: [e.when for e in events] for cid, events in history.load(10).items()} == {"cam1": [200]}
    assert history.delete_before(150) == 0


def test_a_photo_that_cannot_be_deleted_is_tried_again(tmp_path, monkeypatch):
    history = EventHistory(tmp_path)
    history.add(AlertEvent(100, "motion", b"x"), "cam1", "Room")
    with monkeypatch.context() as patch:
        patch.setattr(EventHistory, "_delete_photo", staticmethod(lambda _path: False))
        assert history.delete_before(150) == 0
    assert len(history.load(10)["cam1"]) == 1
    assert history.delete_before(150) == 1


def test_automatic_deletion_follows_the_setting(make_manager, tmp_path):
    now = time.time()
    history = EventHistory(tmp_path)
    for days in (40, 10, 1):
        history.add(AlertEvent(now - days * DAY, "motion", b"x"), "cam1", "Room")
    cfg = config(keep_history=True, history_folder=str(tmp_path))
    manager = make_manager(cfg)
    session = manager.sessions[0]
    assert len(session.events) == 3  # never by default

    cfg.history_days = 30
    manager.apply_history()
    assert len(session.events) == 2
    cfg.history_days = 7
    cleaned: list[bool] = []
    manager.history_cleaned.connect(lambda: cleaned.append(True))
    manager._cleanup_timer.timeout.emit()  # also while the app stays open
    assert len(session.events) == 1 and cleaned == [True]
    assert len(list(tmp_path.rglob("*.jpg"))) == 1

    cfg.keep_history, cfg.history_days = False, 1
    manager.apply_history()
    manager.clean_history()
    assert len(list(tmp_path.rglob("*.jpg"))) == 1  # history off: files are left alone


def test_choosing_the_automatic_deletion(qtbot, tmp_path):
    cfg = Config(keep_history=True, history_folder=str(tmp_path), history_days=45)
    dialog = SettingsDialog(cfg)
    qtbot.addWidget(dialog)
    assert dialog.history_days.currentData() == 45  # set by hand in the file: kept
    dialog.history_days.setCurrentIndex(dialog.history_days.findData(30))
    dialog._accept()
    assert cfg.history_days == 30
