"""Persistent configuration. Passwords go to the system keyring (GNOME Keyring)
when available; otherwise they stay in the config file with mode 600."""

import json
import os
from dataclasses import dataclass, asdict, field
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "tapo-c200"
CONFIG_FILE = CONFIG_DIR / "config.json"
KEYRING_SERVICE = "tapo-c200-control"
SECRET_FIELDS = ("rtsp_password", "cloud_password")

try:
    import keyring
    from keyring.errors import KeyringError
except Exception:  # pragma: no cover
    keyring = None
    KeyringError = Exception


@dataclass
class Config:
    host: str = ""
    # Camera account (Tapo app > Advanced settings > Camera account) — used for RTSP
    rtsp_user: str = ""
    rtsp_password: str = ""
    # TP-Link/Tapo cloud account password — used for control (user "admin")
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
    motion_sensitivity: str = "medium"
    notify_cry: bool = True
    cry_sensitivity: str = "medium"  # low / medium / high
    alert_sound: bool = True
    alert_cooldown_s: int = 60
    language: str = "auto"  # auto (system locale) / en / es / pt_BR
    tray_enabled: bool = True
    close_to_tray: bool = True
    use_keyring: bool = True
    window_geometry: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def rtsp_url(self) -> str:
        from urllib.parse import quote
        cred = ""
        if self.rtsp_user:
            cred = f"{quote(self.rtsp_user, safe='')}:{quote(self.rtsp_password, safe='')}@"
        return f"rtsp://{cred}{self.host}:554/{self.stream}"

    @property
    def is_complete(self) -> bool:
        return bool(self.host and self.rtsp_user and self.rtsp_password)


def _kr_get(name: str) -> str | None:
    if keyring is None:
        return None
    try:
        return keyring.get_password(KEYRING_SERVICE, name)
    except KeyringError:
        return None
    except Exception:
        return None


def _kr_set(name: str, value: str) -> bool:
    if keyring is None:
        return False
    try:
        if value:
            keyring.set_password(KEYRING_SERVICE, name, value)
        else:
            try:
                keyring.delete_password(KEYRING_SERVICE, name)
            except Exception:
                pass
        return True
    except Exception:
        return False


def load() -> Config:
    cfg = Config()
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text())
            for k, v in data.items():
                if hasattr(cfg, k):
                    setattr(cfg, k, v)
        except Exception:
            pass
    if cfg.use_keyring:
        for f in SECRET_FIELDS:
            v = _kr_get(f)
            if v is not None:
                setattr(cfg, f, v)
    return cfg


def save(cfg: Config) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    data = asdict(cfg)
    if cfg.use_keyring:
        stored = all(_kr_set(f, getattr(cfg, f)) for f in SECRET_FIELDS)
        if stored:
            for f in SECRET_FIELDS:
                data.pop(f, None)
    tmp = CONFIG_FILE.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(data, fh, indent=2)
    os.replace(tmp, CONFIG_FILE)
