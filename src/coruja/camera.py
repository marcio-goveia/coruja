"""Camera control through the local Tapo API (pytapo).

All calls run on a single worker thread (the pytapo session is not thread-safe)
and results go back to the UI through Qt signals, tagged with the action name.
"""

import logging
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from functools import partial
from typing import Any

from PySide6.QtCore import QObject, Signal

from .config import CameraConfig
from .i18n import AUTH_REFUSED, tr

log = logging.getLogger(__name__)

Tapo = Any  # pytapo.Tapo (untyped library)
Presets = dict[str, str]  # preset id -> name

# Camera switches: key -> (getter, setter) names in pytapo.
SWITCHES: dict[str, tuple[str, str]] = {
    "privacy": ("getPrivacyMode", "setPrivacyMode"),
    "led": ("getLED", "setLEDEnabled"),
    "motion": ("getMotionDetection", "setMotionDetection"),
    "autotrack": ("getAutoTrackTarget", "setAutoTrackTarget"),
}
NIGHT_MODES = ("auto", "on", "off")


class CameraController(QObject):
    result = Signal(str, object)  # (tag, result)
    error = Signal(str, str)  # (tag, user-facing message)
    connected = Signal(bool, str)  # (ok, model and firmware / error message)

    def __init__(self, parent: QObject | None = None, tapo_factory: Callable[..., Tapo] | None = None):
        super().__init__(parent)
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tapo")
        self._tapo: Tapo | None = None
        self._cfg: CameraConfig | None = None
        self._move_pending = False
        self._tapo_factory = tapo_factory
        self._closed = False

    # ---------- infrastructure
    def configure(self, cfg: CameraConfig) -> None:
        self._cfg = cfg
        self._tapo = None

    def shutdown(self, wait: bool = False) -> None:
        """Stop the worker. Queued actions are dropped and nothing is emitted afterwards
        (a camera call still running finishes silently)."""
        self._closed = True
        self._pool.shutdown(wait=wait, cancel_futures=True)

    def _run(self, job: Callable[[], None]) -> Future[None]:
        if self._closed:  # e.g. a key repeat arriving while the window closes
            cancelled: Future[None] = Future()
            cancelled.cancel()
            return cancelled
        return self._pool.submit(job)

    def _emit(self, signal: Any, *args: object) -> None:
        if not self._closed:
            signal.emit(*args)

    def _create(self, host: str, user: str, password: str, cloud_password: str) -> Tapo:
        if self._tapo_factory:
            return self._tapo_factory(host, user, password, cloud_password)
        from pytapo import Tapo as PyTapo  # slow import: only when connecting

        return PyTapo(host, user, password, cloud_password, printWarnInformation=False)

    def _ensure(self) -> Tapo:
        if self._tapo is not None:
            return self._tapo
        cfg = self._cfg
        if not cfg or not cfg.host:
            raise RuntimeError(tr("Camera not configured"))
        # The local API accepts "admin" + cloud password; some firmware also takes the camera account.
        attempts = []
        if cfg.cloud_password:
            attempts.append(("admin", cfg.cloud_password))
        if cfg.rtsp_user and cfg.rtsp_password:
            attempts.append((cfg.rtsp_user, cfg.rtsp_password))
        last_error: Exception | None = None
        for user, password in attempts:
            try:
                tapo = self._create(cfg.host, user, password, cfg.cloud_password)
                tapo.getBasicInfo()
            except Exception as exc:  # try the next credential
                log.info("Login as %r refused: %s", user, exc)
                last_error = exc
            else:
                self._tapo = tapo
                return tapo
        raise RuntimeError(
            friendly_error(last_error) if last_error else tr("Enter the Tapo account password")
        )

    def submit(self, tag: str, fn: Callable[[Tapo], Any]) -> Future[None]:
        """Run fn(tapo) on the worker thread and emit result/error with the tag."""

        def job() -> None:
            try:
                tapo = self._ensure()
                try:
                    out = fn(tapo)
                except Exception as exc:
                    if not _session_expired(exc):
                        raise
                    log.info("Camera session expired; logging in again")
                    self._tapo = None
                    out = fn(self._ensure())
                self._emit(self.result, tag, out)
            except Exception as exc:
                log.warning("Camera action %s failed", tag, exc_info=True)
                self._emit(self.error, tag, friendly_error(exc))

        return self._run(job)

    # ---------- connection and state
    def open_session(self) -> None:
        """Log in (again) and emit `connected`."""

        def job() -> None:
            try:
                self._tapo = None
                info = self._ensure().getBasicInfo().get("device_info", {}).get("basic_info", {})
                model = f"{info.get('device_model', 'Tapo')} · fw {info.get('sw_version', '?')}"
                log.info("Connected to %s", model)
                self._emit(self.connected, True, model)
            except Exception as exc:
                log.warning("Camera control unavailable: %s", exc)
                self._emit(self.connected, False, friendly_error(exc))

        self._run(job)

    def load_state(self) -> None:
        """Emit ("state", {privacy, led, motion, autotrack, daynight, presets}); None = unsupported."""

        def fn(tapo: Tapo) -> dict[str, Any]:
            state: dict[str, Any] = {}
            for key, (getter, _setter) in SWITCHES.items():
                state[key] = _try(partial(_is_on, getattr(tapo, getter)))
            state["daynight"] = _try(tapo.getDayNightMode)
            state["presets"] = _try(tapo.getPresets)
            return state

        self.submit("state", fn)

    # ---------- actions
    def move(self, x: float, y: float) -> None:
        """Relative move in degrees. Dropped while another move is queued, so holding
        a button does not pile up commands."""
        if self._move_pending or self._cfg is None:
            return
        self._move_pending = True
        if self._cfg.invert_pan:
            x = -x
        if self._cfg.invert_tilt:
            y = -y

        def move_motor(tapo: Tapo) -> Any:
            try:
                return tapo.moveMotor(round(x), round(y))
            finally:
                self._move_pending = False  # before the result is emitted

        future = self.submit("move", move_motor)
        # Also when the job never runs (cancelled at shutdown).
        future.add_done_callback(lambda _future: setattr(self, "_move_pending", False))

    def set_switch(self, key: str, enabled: bool) -> None:
        setter = SWITCHES[key][1]
        self.submit(f"set_{key}", lambda tapo: getattr(tapo, setter)(enabled))

    def set_night_mode(self, mode: str) -> None:
        self.submit("set_night", lambda tapo: tapo.setDayNightMode(mode))

    def goto_preset(self, preset_id: str) -> None:
        self.submit("preset_go", lambda tapo: tapo.setPreset(preset_id))

    def save_preset(self, name: str) -> None:
        """Save the current position; emits ("presets", updated presets)."""
        self.submit("presets", lambda tapo: (tapo.savePreset(name), tapo.getPresets())[1])

    def delete_preset(self, preset_id: str) -> None:
        self.submit("presets", lambda tapo: (tapo.deletePreset(preset_id), tapo.getPresets())[1])

    def calibrate(self) -> None:
        self.submit("calibrate", lambda tapo: tapo.calibrateMotor())

    def reboot(self) -> None:
        self.submit("reboot", lambda tapo: tapo.reboot())


def _is_on(getter: Callable[[], dict[str, Any]]) -> bool:
    return getter().get("enabled") == "on"


def _try(getter: Callable[[], Any]) -> Any:
    try:
        return getter()
    except Exception:  # feature not supported by this model/firmware
        return None


def _session_expired(exc: Exception) -> bool:
    return "-40401" in str(exc) or "stok" in str(exc).lower()


def friendly_error(exc: Exception) -> str:
    text = str(exc)
    low = text.lower()
    if "temporary suspension" in low or "-40404" in text:
        return tr("The camera temporarily blocked logins (too many attempts). Wait about 30 min.")
    if (
        any(code in text for code in ("-40401", "-40411"))
        or "invalid authentication" in low
        or "unauthorized" in low
    ):
        return tr(AUTH_REFUSED)
    if any(word in low for word in ("timed out", "timeout", "connection", "max retries")):
        return tr("No response from the camera (check IP/network).")
    return text or exc.__class__.__name__
