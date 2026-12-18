import numpy as np
import pytest

from coruja.alerts import AlertManager
from coruja.config import CameraConfig, Config


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def setup(qtbot, notifier):
    app_cfg = Config(alert_cooldown_s=60)
    cfg = CameraConfig(host="h", rtsp_user="u", notify_cry=False)
    clock = Clock()
    frame = np.zeros((90, 160, 3), np.uint8)
    manager = AlertManager(app_cfg, cfg, notifier, lambda: frame, clock=clock)
    yield cfg, manager, clock
    manager.shutdown()


def test_cooldown_per_kind(setup, notifier):
    _cfg, manager, clock = setup
    raised: list[str] = []
    manager.alert_raised.connect(lambda title, _image: raised.append(title))

    assert manager.raise_alert("motion")
    assert not manager.raise_alert("motion")  # within the cooldown
    assert manager.raise_alert("cry")  # other kind: independent
    clock.now += 61
    assert manager.raise_alert("motion")

    assert raised == ["Motion detected", "Baby crying", "Motion detected"]
    assert [n["urgent"] for n in notifier.sent] == [False, True, False]
    assert all(n["image"] for n in notifier.sent)  # snapshot attached


def test_test_notification_ignores_the_cooldown_and_history(setup, notifier):
    _cfg, manager, _clock = setup
    raised: list[str] = []
    manager.alert_raised.connect(lambda title, _image: raised.append(title))
    assert manager.raise_alert("test")
    assert manager.raise_alert("test")
    assert len(notifier.sent) == 2
    assert raised == []


def test_sound_follows_the_setting(setup, notifier):
    _cfg, manager, _clock = setup
    manager.app_cfg.alert_sound = False
    manager.raise_alert("test")
    assert notifier.sent[-1]["sound"] is False


def test_apply_starts_only_the_requested_detectors(setup, monkeypatch):
    cfg, manager, _clock = setup
    started: list[str] = []
    monkeypatch.setattr(manager.cry, "start", lambda: started.append("cry"))
    statuses: list[str] = []
    manager.motion_status.connect(statuses.append)

    cfg.notify_motion, cfg.motion_source, cfg.notify_cry = True, "local", True
    manager.apply(stream_active=True)
    assert manager._motion_timer.isActive()
    assert started == ["cry"]
    assert statuses[-1] == "Analyzing the video on this computer"

    cfg.notify_motion = False
    cfg.notify_cry = False
    manager.apply(stream_active=True)
    assert not manager._motion_timer.isActive()
    assert statuses[-1] == ""


def test_cry_detector_waits_for_the_stream(setup, monkeypatch):
    cfg, manager, _clock = setup
    started: list[str] = []
    monkeypatch.setattr(manager.cry, "start", lambda: started.append("cry"))
    cfg.notify_cry = True
    manager.apply(stream_active=False)
    assert started == []


def test_paused_alerts_are_not_raised(setup, notifier):
    _cfg, manager, _clock = setup
    manager.app_cfg.alerts_paused = True
    assert not manager.raise_alert("motion")
    assert manager.raise_alert("test")  # the test button still works
    assert len(notifier.sent) == 1


def test_notification_names_the_camera(qtbot, notifier):
    manager = AlertManager(Config(), CameraConfig(), notifier, lambda: None, camera_name=lambda: "Nursery")
    manager.raise_alert("cry")
    assert notifier.sent[0]["title"] == "Nursery: Baby crying"
    manager.shutdown()
