"""YAMNet audio classifier (Google, Apache-2.0) running on NumPy alone.

The weights in data/models/yamnet.npz are the published int8 YAMNet model, converted by
tools/export_yamnet.py. Inference here is a plain float MobileNet-v1: log-mel front end,
one 3x3 convolution, 13 depthwise-separable blocks, average pooling and a sigmoid layer.
No ML runtime is needed, so it runs on every platform and builds from source anywhere.
"""

from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000
WINDOW_SAMPLES = 15600  # 0.975 s: 96 frames of 25 ms every 10 ms
FRAME_LENGTH = 400
FRAME_STEP = 160
FFT_LENGTH = 512


def _same_padding(size: int, kernel: int, stride: int) -> tuple[int, int]:
    """TensorFlow's "SAME" padding (before, after) along one axis."""
    out = -(-size // stride)
    total = max((out - 1) * stride + kernel - size, 0)
    return total // 2, total - total // 2


def _pad(x: np.ndarray, kernel: int, stride: int) -> np.ndarray:
    top, bottom = _same_padding(x.shape[0], kernel, stride)
    left, right = _same_padding(x.shape[1], kernel, stride)
    return np.pad(x, ((top, bottom), (left, right), (0, 0)))


def _out_size(x: np.ndarray, stride: int) -> tuple[int, int]:
    return -(-x.shape[0] // stride), -(-x.shape[1] // stride)


def _conv3x3(x: np.ndarray, kernel: np.ndarray, bias: np.ndarray, stride: int) -> np.ndarray:
    """x (H, W, C_in), kernel (3, 3, C_in, C_out)."""
    height, width = _out_size(x, stride)
    padded = _pad(x, 3, stride)
    out: np.ndarray = np.empty((height, width, bias.size), np.float32)
    out[...] = bias
    for i in range(3):
        for j in range(3):
            patch = padded[i : i + stride * height : stride, j : j + stride * width : stride]
            out += patch @ kernel[i, j]
    return out


def _depthwise3x3(x: np.ndarray, kernel: np.ndarray, bias: np.ndarray, stride: int) -> np.ndarray:
    """x (H, W, C), kernel (3, 3, C)."""
    height, width = _out_size(x, stride)
    padded = _pad(x, 3, stride)
    out: np.ndarray = np.empty((height, width, bias.size), np.float32)
    out[...] = bias
    for i in range(3):
        for j in range(3):
            out += padded[i : i + stride * height : stride, j : j + stride * width : stride] * kernel[i, j]
    return out


def _relu6(x: np.ndarray) -> np.ndarray:
    return np.clip(x, 0.0, 6.0, out=x)


class YamNet:
    """Scores for YAMNet's 521 sound classes, for one 0.975 s window of 16 kHz audio."""

    def __init__(self, path: Path):
        with np.load(path) as data:
            self.labels: list[str] = [str(label) for label in data["labels"]]
            self._window = data["window"]
            self._mel = data["mel_matrix"].T.copy()  # (257, 64)
            self._mel_offset = data["mel_offset"]
            self._feature_range = data["feature_range"]
            self._layers: list[tuple[str, int, np.ndarray, np.ndarray]] = []
            for n, (kind, stride) in enumerate(zip(data["kinds"], data["strides"], strict=True)):
                weights = data[f"w{n}"].astype(np.float32)
                scales = data[f"s{n}"]
                if kind == "conv":  # (out, 3|1, 3|1, in), one scale per output channel
                    kernel = (weights * scales[:, None, None, None]).transpose(1, 2, 3, 0)
                elif kind == "depthwise":  # (1, 3, 3, channels), one scale per channel
                    kernel = weights[0] * scales
                else:  # dense (out, in)
                    kernel = (weights * scales[:, None]).T
                self._layers.append((str(kind), int(stride), np.ascontiguousarray(kernel), data[f"b{n}"]))

    def features(self, waveform: np.ndarray) -> np.ndarray:
        """Log-mel spectrogram patch (96 frames, 64 bands)."""
        frames = np.lib.stride_tricks.sliding_window_view(waveform[:WINDOW_SAMPLES], FRAME_LENGTH)[
            ::FRAME_STEP
        ]
        spectrum = np.abs(np.fft.rfft(frames * self._window, FFT_LENGTH)).astype(np.float32)
        mel = np.log(spectrum @ self._mel + self._mel_offset)
        patch: np.ndarray = np.clip(mel, *self._feature_range)
        return patch

    def __call__(self, waveform: np.ndarray) -> np.ndarray:
        if waveform.shape != (WINDOW_SAMPLES,):
            raise ValueError(f"expected {WINDOW_SAMPLES} samples, got {waveform.shape}")
        x = self.features(waveform.astype(np.float32))[:, :, None]  # (96, 64, 1)
        for kind, stride, kernel, bias in self._layers:
            if kind == "conv" and kernel.shape[0] == 3:
                x = _relu6(_conv3x3(x, kernel, bias, stride))
            elif kind == "conv":  # pointwise 1x1
                x = _relu6(x @ kernel[0, 0] + bias)
            elif kind == "depthwise":
                x = _relu6(_depthwise3x3(x, kernel, bias, stride))
            else:
                logits = x.mean(axis=(0, 1)) @ kernel + bias
                scores: np.ndarray = 1.0 / (1.0 + np.exp(-logits))
                return scores
        raise RuntimeError("the model has no output layer")
