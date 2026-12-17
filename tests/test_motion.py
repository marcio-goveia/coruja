"""Local motion detection on synthetic scenes."""

import numpy as np
import pytest

from tapo_c200.motion import LocalMotionDetector

RNG = np.random.default_rng(0)


def _noisy(image):
    return np.clip(image.astype(int) + RNG.integers(-6, 7, image.shape), 0, 255).astype(np.uint8)


def _scene():
    image = np.full((720, 1280, 3), 90, np.uint8)
    image[200:530, 200:600] = (160, 140, 120)
    return image


def _moving(size, frames=20):
    out = []
    for i in range(frames):
        frame = _noisy(_scene())
        frame[330 : 330 + size, 650 + i * 10 : 650 + i * 10 + size] = 240
        out.append(frame)
    return out


def _alerts(frames, sensitivity="medium", suppress=0.0):
    detector = LocalMotionDetector()
    detector.sensitivity = sensitivity
    hits: list[float] = []
    detector.detected.connect(hits.append)
    if suppress:
        detector.suppress(suppress)
    for frame in frames:
        detector.process(frame)
    return hits


@pytest.fixture
def still():
    return [_noisy(_scene()) for _ in range(5)]


def test_static_scene_with_sensor_noise(still):
    assert _alerts(still * 4) == []


def test_person_sized_object(still):
    assert _alerts(still + _moving(130))


def test_small_object_needs_high_sensitivity(still):
    assert _alerts(still + _moving(40)) == []
    assert _alerts(still + _moving(40), "high")


def test_no_alert_while_the_camera_moves(still):
    assert _alerts(still + _moving(130), suppress=60) == []


def test_lighting_change_is_not_motion(still):
    dark = np.full_like(still[0], 30)
    assert _alerts(still + [_noisy(dark) for _ in range(15)]) == []


def test_missing_frames_are_ignored():
    detector = LocalMotionDetector()
    detector.process(None)  # no exception
