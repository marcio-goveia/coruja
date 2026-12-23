"""Persistent configuration: app-wide settings plus a list of cameras.

Passwords go to the system keyring (GNOME Keyring / KWallet / Windows / macOS) when
available, one entry per camera; otherwise they stay in the config file, which is
created with mode 600.

Up to 2.0 the file held a single camera at the top level; `load` turns that into the
first camera of the list (the old keyring entries are left untouched).
"""

import contextlib
import json
import logging
import os
import shutil
import uuid
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any
from urllib.parse import quote

import keyring

from .resources import app_dir

log = logging.getLogger(__name__)

KEYRING_SERVICE = "coruja"
SECRET_FIELDS = ("rtsp_password", "cloud_password")
HD_STREAM = "stream1"
SD_STREAM = "stream2"


def config_file() -> Path:
    return app_dir("config") / "config.json"


def _new_camera_id() -> str:
    return uuid.uuid4().hex[:12]


@dataclass
class CameraConfig:
    id: str = field(default_factory=_new_camera_id)
    name: str = ""  # empty: shown as "Camera N"
    host: str = ""
    # Camera account (Tapo app > Advanced settings > Camera account): used for RTSP/ONVIF.
    rtsp_user: str = ""
    rtsp_password: str = ""
    # TP-Link/Tapo cloud account password: used for control (user "admin").
    cloud_password: str = ""
    stream: str = HD_STREAM  # quality when the camera is shown large
    step_degrees: int = 10
    invert_pan: bool = False
    invert_tilt: bool = False
    hfov: float = 100.0  # approximate horizontal field of view (degrees) for click-to-aim
    vfov: float = 56.0
    notify_motion: bool = True
    motion_source: str = "local"  # local (video analysis) / camera (ONVIF events)
    motion_sensitivity: str = "medium"  # low / medium / high
    notify_cry: bool = True
    cry_sensitivity: str = "medium"

    def rtsp_url(self, stream: str | None = None) -> str:
        credentials = ""
        if self.rtsp_user:
            credentials = f"{quote(self.rtsp_user, safe='')}:{quote(self.rtsp_password, safe='')}@"
        return f"rtsp://{credentials}{self.host}:554/{stream or self.stream}"

    @property
    def has_stream_account(self) -> bool:
        return bool(self.host and self.rtsp_user)

    @property
    def alerts_need_video(self) -> bool:
        """Detectors that analyze the stream here (camera-side motion needs no video)."""
        return self.notify_cry or (self.notify_motion and self.motion_source == "local")

    @property
    def any_alert(self) -> bool:
        return self.notify_cry or self.notify_motion


_CAMERA_FIELDS = {f.name for f in fields(CameraConfig)}


@dataclass
class Config:
    cameras: list[CameraConfig] = field(default_factory=list)
    # Audio and alerts (all cameras)
    audio_enabled: bool = True
    volume: float = 0.8
    alert_sound: bool = True
    alert_cooldown_s: int = 60
    alerts_paused: bool = False
    keep_history: bool = False  # store the events and their photos on disk
    history_folder: str = ""  # "" = history.default_folder()
    history_days: int = 0  # delete stored events older than this; 0 = never
    language: str = "auto"  # auto (system locale) / en / es / pt_BR
    tray_enabled: bool = True
    close_to_tray: bool = True
    check_updates: bool = True  # ask GitHub once a day if there is a newer version
    use_keyring: bool = True
    window_geometry: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def camera(self, camera_id: str) -> CameraConfig | None:
        return next((cam for cam in self.cameras if cam.id == camera_id), None)


_APP_FIELDS = {f.name for f in fields(Config)} - {"cameras"}


def _keyring_name(camera_id: str, secret: str) -> str:
    return f"{camera_id}:{secret}"


def _keyring_get(name: str) -> str | None:
    try:
        return keyring.get_password(KEYRING_SERVICE, name)
    except Exception as exc:  # any backend failure means "not stored"
        log.warning("Keyring unavailable: %s", exc)
        return None


def _keyring_set(name: str, value: str) -> bool:
    try:
        if value:
            keyring.set_password(KEYRING_SERVICE, name, value)
        else:
            with contextlib.suppress(Exception):  # nothing stored yet
                keyring.delete_password(KEYRING_SERVICE, name)
        return True
    except Exception as exc:
        log.warning("Could not store a password in the keyring: %s", exc)
        return False


def _camera_from_dict(data: dict[str, Any]) -> CameraConfig:
    cam = CameraConfig()
    for key, value in data.items():
        if key in _CAMERA_FIELDS:
            setattr(cam, key, value)
    return cam


def load() -> Config:
    cfg = Config()
    path = config_file()
    data: dict[str, Any] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log.error("Ignoring unreadable config %s: %s", path, exc)
    for key, value in data.items():
        if key in _APP_FIELDS:
            setattr(cfg, key, value)

    single_camera = "cameras" not in data and bool(data.get("host"))
    if single_camera:  # the format of version 2.0 and earlier
        cfg.cameras = [_camera_from_dict({k: v for k, v in data.items() if k != "id"})]
    else:
        cfg.cameras = [_camera_from_dict(item) for item in data.get("cameras", []) if isinstance(item, dict)]

    if cfg.use_keyring:
        for cam in cfg.cameras:
            for name in SECRET_FIELDS:
                # 2.0 and earlier stored the single camera's passwords under the bare names.
                secret = _keyring_get(name if single_camera else _keyring_name(cam.id, name))
                if secret is not None:
                    setattr(cam, name, secret)
    if single_camera:
        log.info("Settings converted to the multi-camera format")
        try:
            # Kept for going back to 2.0, which cannot read the new format (same permissions).
            backup = path.with_name("config-2.0.json")
            if not backup.exists():
                shutil.copy2(path, backup)
            save(cfg)
        except OSError as exc:
            log.warning("Could not save the converted settings: %s", exc)
    return cfg


def save(cfg: Config) -> None:
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = asdict(cfg)
    if cfg.use_keyring:
        for cam, stored in zip(cfg.cameras, data["cameras"], strict=True):
            names = [(name, _keyring_name(cam.id, name)) for name in SECRET_FIELDS]
            if all(_keyring_set(key, getattr(cam, name)) for name, key in names):
                for name, _key in names:
                    stored.pop(name, None)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    tmp.replace(path)


def forget_camera_secrets(camera_id: str) -> None:
    """Remove a deleted camera's passwords from the keyring."""
    for name in SECRET_FIELDS:
        _keyring_set(_keyring_name(camera_id, name), "")
