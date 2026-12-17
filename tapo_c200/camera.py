"""Camera control through the local Tapo API (pytapo).

All calls run on a single worker thread (the pytapo session is not
thread-safe) and results go back to the UI through Qt signals.
"""

import traceback
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from PySide6.QtCore import QObject, Signal

from .config import Config


class CameraController(QObject):
    # (tag, result) / (tag, error message)
    result = Signal(str, object)
    error = Signal(str, str)
    connected = Signal(bool, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tapo")
        self._tapo = None
        self._cfg: Config | None = None
        self._move_pending = False

    # ---------- infra ----------
    def configure(self, cfg: Config):
        self._cfg = cfg
        self._tapo = None

    def shutdown(self):
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _ensure(self):
        if self._tapo is not None:
            return self._tapo
        from pytapo import Tapo

        cfg = self._cfg
        if not cfg or not cfg.host:
            raise RuntimeError("Câmera não configurada")
        attempts = []
        if cfg.cloud_password:
            attempts.append(("admin", cfg.cloud_password, cfg.cloud_password))
        if cfg.rtsp_user and cfg.rtsp_password:
            attempts.append((cfg.rtsp_user, cfg.rtsp_password, cfg.cloud_password))
        last = None
        for user, pwd, cloud in attempts:
            try:
                t = Tapo(cfg.host, user, pwd, cloud, printWarnInformation=False)
                t.getBasicInfo()
                self._tapo = t
                return t
            except Exception as e:  # try the next credential
                last = e
        raise RuntimeError(_friendly(last) if last else "Informe a senha da conta Tapo")

    def submit(self, tag: str, fn: Callable[[Any], Any]):
        """Run fn(tapo) on the worker thread and emit result/error with the tag."""

        def job():
            try:
                t = self._ensure()
                try:
                    out = fn(t)
                except Exception as e:
                    # the session may have expired: reconnect once
                    if "-40401" in str(e) or "stok" in str(e).lower():
                        self._tapo = None
                        t = self._ensure()
                        out = fn(t)
                    else:
                        raise
                self.result.emit(tag, out)
            except Exception as e:
                traceback.print_exc()
                self.error.emit(tag, _friendly(e))

        return self._pool.submit(job)

    # ---------- actions ----------
    def connect(self):
        def job():
            try:
                self._tapo = None
                t = self._ensure()
                info = t.getBasicInfo().get("device_info", {}).get("basic_info", {})
                self.connected.emit(True, f"{info.get('device_model', 'Tapo')} · fw {info.get('sw_version', '?')}")
            except Exception as e:
                traceback.print_exc()
                self.connected.emit(False, _friendly(e))

        self._pool.submit(job)

    def move(self, x: float, y: float):
        """Relative move in degrees. Drops the command if one is already queued
        (avoids piling up while a button is held)."""
        if self._move_pending:
            return
        self._move_pending = True
        cfg = self._cfg
        if cfg.invert_pan:
            x = -x
        if cfg.invert_tilt:
            y = -y

        def fn(t):
            try:
                return t.moveMotor(round(x), round(y))
            finally:
                self._move_pending = False

        fut = self.submit("move", fn)
        fut.add_done_callback(lambda _f: setattr(self, "_move_pending", False))

    def load_state(self):
        def fn(t):
            state = {}
            for key, getter in (
                ("privacy", lambda: t.getPrivacyMode().get("enabled") == "on"),
                ("led", lambda: t.getLED().get("enabled") == "on"),
                ("daynight", lambda: t.getDayNightMode()),
                ("motion", lambda: t.getMotionDetection().get("enabled") == "on"),
                ("autotrack", lambda: t.getAutoTrackTarget().get("enabled") == "on"),
                ("presets", lambda: t.getPresets()),
            ):
                try:
                    state[key] = getter()
                except Exception:
                    state[key] = None
            return state

        self.submit("state", fn)


def _friendly(e: Exception) -> str:
    s = str(e)
    low = s.lower()
    if "temporary suspension" in low or "-40404" in s:
        return "Câmera bloqueou logins temporariamente (muitas tentativas). Aguarde ~30 min."
    if "invalid authentication" in low or "-40401" in s or "-40411" in s or "unauthorized" in low:
        return ("Autenticação recusada. Use a senha da conta Tapo (nuvem) e ative "
                "'Compatibilidade com terceiros' no app (Eu > Tapo Lab).")
    if "timed out" in low or "timeout" in low or "connection" in low or "max retries" in low:
        return "Sem resposta da câmera (verifique IP/rede)."
    return s or e.__class__.__name__
