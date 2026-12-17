"""Persistent configuration.

Passwords go to the system keyring (GNOME Keyring / KWallet) when available;
otherwise they stay in the config file, which is created with mode 600.
"""

import contextlib
import json
import logging
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any
from urllib.parse import quote

import keyring

from .resources import xdg_dir

log = logging.getLogger(__name__)

KEYRING_SERVICE = "tapo-c200-control"
SECRET_FIELDS = ("rtsp_password", "cloud_password")


def config_file() -> Path:
    return xdg_dir("XDG_CONFIG_HOME", ".config") / "config.json"


@dataclass
class Config:
    host: str = ""
    # Camera account (Tapo app > Advanced settings > Camera account): used for RTSP/ONVIF.
    rtsp_user: str = ""
    rtsp_password: str = ""
    # TP-Link/Tapo cloud account password: used for control (user "admin").
    cloud_password: str = ""
    stream: str = "stream1"  # stream1 = HD, stream2 = SD
    step_degrees: int = 10
    invert_pan: bool = False
    invert_tilt: bool = False
    hfov: float = 100.0  # approximate horizontal field of view (degrees) for click-to-aim
    vfov: float = 56.0
    # Audio and alerts
    audio_enabled: bool = True
    volume: float = 0.8
    notify_motion: bool = True
    motion_source: str = "local"  # local (video analysis) / camera (ONVIF events)
    motion_sensitivity: str = "medium"  # low / medium / high
    notify_cry: bool = True
    cry_sensitivity: str = "medium"
    alert_sound: bool = True
    alert_cooldown_s: int = 60
    language: str = "auto"  # auto (system locale) / en / es / pt_BR
    tray_enabled: bool = True
    close_to_tray: bool = True
    use_keyring: bool = True
    window_geometry: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def rtsp_url(self) -> str:
        credentials = ""
        if self.rtsp_user:
            credentials = f"{quote(self.rtsp_user, safe='')}:{quote(self.rtsp_password, safe='')}@"
        return f"rtsp://{credentials}{self.host}:554/{self.stream}"

    @property
    def has_stream_account(self) -> bool:
        return bool(self.host and self.rtsp_user)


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


def load() -> Config:
    cfg = Config()
    path = config_file()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log.error("Ignoring unreadable config %s: %s", path, exc)
            data = {}
        known = {f.name for f in fields(Config)}
        for key, value in data.items():
            if key in known:
                setattr(cfg, key, value)
    if cfg.use_keyring:
        for name in SECRET_FIELDS:
            secret = _keyring_get(name)
            if secret is not None:
                setattr(cfg, name, secret)
    return cfg


def save(cfg: Config) -> None:
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = asdict(cfg)
    if cfg.use_keyring and all(_keyring_set(name, getattr(cfg, name)) for name in SECRET_FIELDS):
        for name in SECRET_FIELDS:
            data.pop(name, None)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    tmp.replace(path)
