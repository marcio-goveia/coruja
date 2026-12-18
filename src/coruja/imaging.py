"""Small image helpers on numpy BGR frames (NumPy + Qt; no OpenCV needed)."""

from pathlib import Path

import numpy as np
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage


def to_qimage(frame: np.ndarray) -> QImage:
    """Wrap a contiguous BGR uint8 frame as a QImage (the QImage does not own the data)."""
    height, width = frame.shape[:2]
    return QImage(frame.data, width, height, 3 * width, QImage.Format.Format_BGR888)


def save_jpeg(frame: np.ndarray, path: Path | str, quality: int = 90) -> bool:
    image = to_qimage(np.ascontiguousarray(frame))
    # PySide6's stub says `format` is bytes, but at runtime only str is accepted.
    return bool(image.save(str(path), "JPG", quality))  # type: ignore[call-overload]


def encode_jpeg(frame: np.ndarray, quality: int = 85) -> bytes:
    """The frame as JPEG data, or b"" if it could not be encoded."""
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image = to_qimage(np.ascontiguousarray(frame))
    if not image.save(buffer, "JPG", quality):  # type: ignore[call-overload]
        return b""
    return bytes(buffer.data().data())


def downscale_gray(frame: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Area-average a BGR frame down to `size` (width, height) as float32 grayscale."""
    width, height = size
    frame_h, frame_w = frame.shape[:2]
    block_y, block_x = frame_h // height, frame_w // width
    if block_y == 0 or block_x == 0:  # smaller than the target: let Qt scale it up
        image = to_qimage(np.ascontiguousarray(frame)).scaled(
            width, height, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        image = image.convertToFormat(QImage.Format.Format_Grayscale8)
        rows = np.frombuffer(image.constBits(), np.uint8).reshape(height, image.bytesPerLine())
        return rows[:, :width].astype(np.float32)
    # Sample every other pixel inside each block when possible: same average, 4x less work.
    step = 2 if block_y % 2 == 0 and block_x % 2 == 0 else 1
    crop = frame[: block_y * height : step, : block_x * width : step].astype(np.float32)
    gray = crop[..., 0] * 0.114 + crop[..., 1] * 0.587 + crop[..., 2] * 0.299
    result: np.ndarray = gray.reshape(height, block_y // step, width, block_x // step).mean(axis=(1, 3))
    return result
