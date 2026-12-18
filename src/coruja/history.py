"""The optional event history on disk: photos in a folder per camera, plus an index.

    <folder>/events.jsonl                                   one JSON object per event
    <folder>/<camera>/2026-12-18_12-23-04-123_motion.jpg    photos

Files are only deleted by `delete_before`, and only the photos listed in the index: the
user may keep other files in the same folder.
"""

import json
import logging
from collections import deque
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QStandardPaths

from .alerts import HISTORY_KINDS, AlertEvent
from .resources import safe_folder_name, user_folder

log = logging.getLogger(__name__)

INDEX_NAME = "events.jsonl"


def default_folder() -> Path:
    return user_folder(QStandardPaths.StandardLocation.PicturesLocation) / "Coruja" / "Events"


class EventHistory:
    def __init__(self, folder: Path):
        self.folder = folder
        self._index = folder / INDEX_NAME

    def add(self, event: AlertEvent, camera_id: str, camera_name: str) -> AlertEvent:
        """Store the event; returns it with its photo on disk instead of in memory.

        Raises OSError if the folder cannot be written (e.g. an unplugged drive).
        """
        photo_path: Path | None = None
        if event.photo:
            photo_path = self._write_photo(event, safe_folder_name(camera_name))
        record = {
            "time": event.when,
            "camera_id": camera_id,
            "camera": camera_name,
            "kind": event.kind,
            # Relative, so that the folder can be moved.
            "photo": photo_path.relative_to(self.folder).as_posix() if photo_path else "",
        }
        self.folder.mkdir(parents=True, exist_ok=True)
        with self._index.open("a", encoding="utf-8") as index:
            index.write(json.dumps(record, ensure_ascii=False) + "\n")
        return event._replace(photo=b"", photo_path=photo_path, stored=True)

    def _write_photo(self, event: AlertEvent, camera_folder: str) -> Path:
        folder = self.folder / camera_folder
        folder.mkdir(parents=True, exist_ok=True)
        when = datetime.fromtimestamp(event.when)
        stem = f"{when:%Y-%m-%d_%H-%M-%S}-{when.microsecond // 1000:03d}_{event.kind}"
        number = 1
        while True:  # two cameras may have the same name: never overwrite a photo
            path = folder / (f"{stem}.jpg" if number == 1 else f"{stem}_{number}.jpg")
            try:
                with path.open("xb") as file:
                    file.write(event.photo)
                return path
            except FileExistsError:
                number += 1

    def load(self, limit: int) -> dict[str, list[AlertEvent]]:
        """The latest `limit` events of each camera id, newest first."""
        cameras: dict[str, deque[AlertEvent]] = {}
        try:
            with self._index.open(encoding="utf-8", errors="replace") as index:
                for line in index:
                    parsed = self._parse(line)
                    if parsed:
                        camera_id, event = parsed
                        cameras.setdefault(camera_id, deque(maxlen=limit)).append(event)
        except FileNotFoundError:
            pass
        except OSError as exc:
            log.warning("Could not read the event history: %s", exc)
        return {cid: sorted(events, key=lambda e: e.when, reverse=True) for cid, events in cameras.items()}

    def _parse(self, line: str) -> tuple[str, AlertEvent] | None:
        """None for a line that is damaged (e.g. cut by a power loss) or not understood."""
        try:
            record = json.loads(line)
            kind = record["kind"]
            if kind not in HISTORY_KINDS:
                return None
            photo_path = self.folder / record["photo"] if record.get("photo") else None
            if photo_path and not photo_path.resolve().is_relative_to(self.folder.resolve()):
                return None  # edited by hand: never read or delete outside the folder
            when = float(record["time"])
            datetime.fromtimestamp(when)  # shown as a date: it must be a valid one
            return str(record["camera_id"]), AlertEvent(when, kind, photo_path=photo_path, stored=True)
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError):
            return None

    def delete_before(self, limit: float) -> int:
        """Delete the events older than `limit` (time.time()) and their photos. Returns how many.

        Raises OSError if the index cannot be rewritten.
        """
        if not self._index.exists():
            return 0
        kept: list[str] = []
        deleted = 0
        with self._index.open(encoding="utf-8", errors="replace") as index:
            for line in index:
                parsed = self._parse(line)
                if parsed and parsed[1].when < limit and self._delete_photo(parsed[1].photo_path):
                    deleted += 1
                else:
                    kept.append(line)
        if deleted:
            # Replaced in one step: a crash leaves either the old index or the new one.
            new_index = self._index.with_suffix(".tmp")
            new_index.write_text("".join(kept), encoding="utf-8")
            new_index.replace(self._index)
            log.info("Deleted %d old event(s) from the history", deleted)
        return deleted

    @staticmethod
    def _delete_photo(path: Path | None) -> bool:
        """False if it could not be deleted: the event stays, to try again later."""
        if path is None:
            return True
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("Could not delete an old event photo: %s", exc)
            return False
        return True
