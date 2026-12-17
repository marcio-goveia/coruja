"""Baby-cry detection: vote filter and the real YAMNet model on synthetic audio."""

import numpy as np
import pytest

from tapo_c200.cry import (
    CRY_CLASSES,
    YAMNET_WINDOW,
    CryDetector,
    HitVoter,
    load_interpreter,
    load_labels,
    runtime_available,
)
from tapo_c200.stream import AUDIO_RATE

# LiteRT is not installed where it has no build (Intel Macs).
needs_runtime = pytest.mark.skipif(not runtime_available(), reason="no LiteRT runtime on this platform")


def test_voter_needs_two_hits_in_four_windows():
    voter = HitVoter(required=2, window=4)
    assert [voter.add(hit) for hit in (True, False, False, False, True)] == [False] * 5
    assert voter.add(True) is True  # True, True within the last 4
    assert voter.add(True) is False  # cleared after firing


def test_model_has_the_crying_classes():
    labels = load_labels()
    assert all(name in labels for name in CRY_CLASSES)


@needs_runtime
@pytest.mark.parametrize("kind", ["silence", "tone", "noise"])
def test_model_scores_non_crying_audio_low(kind):
    t = np.arange(YAMNET_WINDOW) / AUDIO_RATE
    audio = {
        "silence": np.zeros(YAMNET_WINDOW),
        "tone": 0.3 * np.sin(2 * np.pi * 440 * t),
        "noise": np.random.default_rng(1).normal(0, 0.05, YAMNET_WINDOW),
    }[kind].astype(np.float32)
    labels = load_labels()
    interpreter = load_interpreter()
    interpreter.set_tensor(interpreter.get_input_details()[0]["index"], audio)
    interpreter.invoke()
    scores = interpreter.get_tensor(interpreter.get_output_details()[0]["index"])[0]
    assert max(scores[labels.index(name)] for name in CRY_CLASSES) < 0.15


@needs_runtime
def test_detector_runs_on_a_stream_of_chunks(qtbot):
    detector = CryDetector()
    scores: list[float] = []
    detector.score.connect(scores.append)
    detector.start()
    try:
        tone = (0.3 * np.sin(2 * np.pi * 440 * np.arange(AUDIO_RATE * 2) / AUDIO_RATE) * 32767).astype(
            np.int16
        )
        for chunk in np.array_split(tone, 20):
            detector.feed(chunk.tobytes())
        qtbot.waitUntil(lambda: len(scores) >= 3, timeout=10000)
    finally:
        detector.stop()
    assert max(scores) < 0.15
