"""CameraController against a fake pytapo session."""

import threading
from typing import ClassVar

import pytest

from coruja.camera import CameraController, friendly_error
from coruja.config import CameraConfig


class FakeTapo:
    instances: ClassVar[list["FakeTapo"]] = []
    accepted_users: ClassVar[set[str]] = {"admin"}

    def __init__(self, host, user, password, cloud_password):
        if user not in self.accepted_users:
            raise Exception("Invalid authentication data")
        self.user = user
        self.moves: list[tuple[int, int]] = []
        self.expire_next_call = False
        self.motor_free = threading.Event()  # cleared = the next move blocks until set
        self.motor_free.set()
        FakeTapo.instances.append(self)

    def getBasicInfo(self):
        return {"device_info": {"basic_info": {"device_model": "C200", "sw_version": "1.5.7"}}}

    def moveMotor(self, x, y):
        self.motor_free.wait(timeout=5)
        if self.expire_next_call:
            self.expire_next_call = False
            raise Exception("Error -40401: stok expired")
        self.moves.append((x, y))

    def getPrivacyMode(self):
        return {"enabled": "on"}

    def getLED(self):
        return {"enabled": "off"}

    def getMotionDetection(self):
        return {"enabled": "on"}

    def getAutoTrackTarget(self):
        raise Exception("not supported")

    def getDayNightMode(self):
        return "auto"

    def getPresets(self):
        return {"1": "Door"}


@pytest.fixture(autouse=True)
def fresh_fake():
    FakeTapo.instances = []
    FakeTapo.accepted_users = {"admin"}


@pytest.fixture
def make_controller():
    """Controllers whose worker thread is finished before the Qt object goes away."""
    controllers: list[CameraController] = []

    def make(cfg: CameraConfig) -> CameraController:
        controller = CameraController(tapo_factory=FakeTapo)
        controller.configure(cfg)
        controllers.append(controller)
        return controller

    yield make
    for controller in controllers:
        controller.shutdown(wait=True)


@pytest.fixture
def camera(make_controller):
    return make_controller(CameraConfig(host="h", rtsp_user="cam", rtsp_password="p", cloud_password="c"))


def test_connects_with_the_cloud_password(qtbot, camera):
    with qtbot.waitSignal(camera.connected) as signal:
        camera.open_session()
    assert signal.args == [True, "C200 · fw 1.5.7"]


def test_falls_back_to_the_camera_account(qtbot, camera):
    FakeTapo.accepted_users = {"cam"}
    with qtbot.waitSignal(camera.connected) as signal:
        camera.open_session()
    assert signal.args[0] is True
    assert FakeTapo.instances[-1].user == "cam"


def test_reports_refused_login(qtbot, camera):
    FakeTapo.accepted_users = set()
    with qtbot.waitSignal(camera.connected) as signal:
        camera.open_session()
    assert signal.args[0] is False
    assert "Third-Party Compatibility" in signal.args[1]


def test_move_applies_inversion(qtbot, make_controller):
    controller = make_controller(CameraConfig(host="h", cloud_password="c", invert_pan=True))
    with qtbot.waitSignal(controller.result):
        controller.move(10.4, -5)
    assert FakeTapo.instances[-1].moves == [(-10, -5)]


def test_moves_are_dropped_while_one_is_queued(qtbot, camera):
    with qtbot.waitSignal(camera.connected):
        camera.open_session()
    tapo = FakeTapo.instances[-1]
    tapo.motor_free.clear()  # hold the motor so the first move is still running
    with qtbot.waitSignal(camera.result):
        camera.move(5, 0)
        camera.move(5, 0)  # dropped: a move is still pending
        tapo.motor_free.set()
    qtbot.waitUntil(lambda: not camera._move_pending)
    with qtbot.waitSignal(camera.result):
        camera.move(0, 5)
    assert tapo.moves == [(5, 0), (0, 5)]


def test_logs_in_again_when_the_session_expires(qtbot, camera):
    with qtbot.waitSignal(camera.result):
        camera.move(1, 1)
    FakeTapo.instances[-1].expire_next_call = True
    with qtbot.waitSignal(camera.result):
        camera.move(2, 2)
    assert len(FakeTapo.instances) == 2
    assert FakeTapo.instances[-1].moves == [(2, 2)]


def test_state_marks_unsupported_features(qtbot, camera):
    with qtbot.waitSignal(camera.result) as signal:
        camera.load_state()
    tag, state = signal.args
    assert tag == "state"
    assert state == {
        "privacy": True,
        "led": False,
        "motion": True,
        "autotrack": None,
        "daynight": "auto",
        "presets": {"1": "Door"},
    }


def test_action_errors_are_reported_with_their_tag(qtbot, make_controller):
    controller = make_controller(CameraConfig())  # no host
    with qtbot.waitSignal(controller.error) as signal:
        controller.reboot()
    assert signal.args == ["reboot", "Camera not configured"]


def test_nothing_is_emitted_after_shutdown(qtbot, make_controller):
    controller = make_controller(CameraConfig(host="h", cloud_password="c"))
    emitted: list[object] = []
    controller.result.connect(emitted.append)
    controller.shutdown()
    controller.load_state()  # ignored: no error, no signal
    qtbot.wait(200)
    assert emitted == []


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Temporary Suspension: try again in 1800 seconds", "temporarily blocked"),
        ("Invalid authentication data", "Authentication refused"),
        ("Connection timed out", "No response from the camera"),
        ("something else", "something else"),
    ],
)
def test_friendly_errors(message, expected):
    assert expected in friendly_error(Exception(message))
