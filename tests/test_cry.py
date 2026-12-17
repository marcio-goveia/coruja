"""Baby-cry detection: vote filter and the YAMNet model on synthetic and real audio."""

import time
import wave
from pathlib import Path

import numpy as np
import pytest

from coruja.cry import CRY_CLASSES, YAMNET_WINDOW, CryDetector, HitVoter, crying_score, load_model
from coruja.stream import AUDIO_RATE

BABY_CRY = Path(__file__).parent / "data" / "baby-cry.wav"  # CC0, see tests/data/README.md


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as clip:
        assert (clip.getframerate(), clip.getnchannels()) == (AUDIO_RATE, 1)
        return np.frombuffer(clip.readframes(clip.getnframes()), np.int16)


def test_voter_needs_two_hits_in_four_windows():
    voter = HitVoter(required=2, window=4)
    assert [voter.add(hit) for hit in (True, False, False, False, True)] == [False] * 5
    assert voter.add(True) is True  # True, True within the last 4
    assert voter.add(True) is False  # cleared after firing


def test_model_has_the_crying_classes():
    labels = load_model().labels
    assert len(labels) == 521
    assert all(name in labels for name in CRY_CLASSES)


@pytest.mark.parametrize("kind", ["silence", "tone", "noise"])
def test_model_scores_non_crying_audio_low(kind):
    t = np.arange(YAMNET_WINDOW) / AUDIO_RATE
    audio = {
        "silence": np.zeros(YAMNET_WINDOW),
        "tone": 0.3 * np.sin(2 * np.pi * 440 * t),
        "noise": np.random.default_rng(1).normal(0, 0.05, YAMNET_WINDOW),
    }[kind].astype(np.float32)
    assert crying_score(load_model(), audio) < 0.15


def test_model_recognizes_a_real_baby_crying():
    audio = read_wav(BABY_CRY).astype(np.float32) / 32768
    scores = [crying_score(load_model(), audio[start : start + YAMNET_WINDOW]) for start in (0, 16000, 32000)]
    assert min(scores) > 0.6, scores


def test_model_knows_other_sounds():
    model = load_model()
    tone = (0.5 * np.sin(2 * np.pi * 440 * np.arange(YAMNET_WINDOW) / AUDIO_RATE)).astype(np.float32)
    scores = model(tone)
    assert model.labels[int(np.argmax(scores))] == "Sine wave"
    with pytest.raises(ValueError):
        model(tone[:1000])


def run_detector(qtbot, samples: np.ndarray, windows: int) -> tuple[list[float], list[float]]:
    detector = CryDetector()
    detector.sensitivity = "medium"
    scores: list[float] = []
    detections: list[float] = []
    detector.score.connect(scores.append)
    detector.detected.connect(detections.append)
    detector.start()
    try:
        for chunk in np.array_split(samples, len(samples) // 1600):
            detector.feed(chunk.tobytes())
        qtbot.waitUntil(lambda: len(scores) >= windows, timeout=10000)
    finally:
        detector.stop()
    return scores, detections


def test_detector_ignores_a_tone(qtbot):
    tone = (0.3 * np.sin(2 * np.pi * 440 * np.arange(AUDIO_RATE * 2) / AUDIO_RATE) * 32767).astype(np.int16)
    scores, detections = run_detector(qtbot, tone, windows=3)
    assert max(scores) < 0.15
    assert detections == []


def test_detector_raises_an_alert_for_crying(qtbot):
    scores, detections = run_detector(qtbot, read_wav(BABY_CRY), windows=5)
    assert detections, scores


def test_detector_stops_at_once_and_restarts(qtbot):
    detector = CryDetector()
    detector.start()
    qtbot.wait(100)
    started = time.monotonic()
    detector.stop()
    assert time.monotonic() - started < 0.2

    # A second run still analyzes audio (the stop marker of the first run is gone).
    scores: list[float] = []
    detector.score.connect(scores.append)
    detector.start()
    try:
        tone = (0.3 * np.sin(2 * np.pi * 440 * np.arange(AUDIO_RATE * 2) / AUDIO_RATE) * 32767).astype(
            np.int16
        )
        for chunk in np.array_split(tone, len(tone) // 1600):
            detector.feed(chunk.tobytes())
        qtbot.waitUntil(lambda: len(scores) >= 2, timeout=10000)
    finally:
        detector.stop()
