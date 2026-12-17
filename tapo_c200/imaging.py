"""Small image helpers on numpy BGR frames (replaces OpenCV, keeping packages small)."""

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage


def to_qimage(frame: np.ndarray) -> QImage:
    """Wrap a BGR uint8 frame as a QImage (the QImage does not own the data)."""
    height, width = frame.shape[:2]
    return QImage(frame.data, width, height, 3 * width, QImage.Format_BGR888)


def save_jpeg(frame: np.ndarray, path: str, quality: int = 90) -> bool:
    frame = np.ascontiguousarray(frame)
    return to_qimage(frame).save(str(path), "JPG", quality)


def downscale_gray(frame: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Area-average a BGR frame down to `size` (width, height) as float32 grayscale."""
    width, height = size
    frame_h, frame_w = frame.shape[:2]
    block_y, block_x = frame_h // height, frame_w // width
    if block_y == 0 or block_x == 0:
        image = to_qimage(np.ascontiguousarray(frame)).scaled(
            width, height, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        image = image.convertToFormat(QImage.Format_Grayscale8)
        return np.frombuffer(image.constBits(), np.uint8).reshape(
            height, image.bytesPerLine())[:, :width].astype(np.float32)
    # Sample every other pixel inside each block when possible: same average, 4x less work.
    step = 2 if block_y % 2 == 0 and block_x % 2 == 0 else 1
    crop = frame[:block_y * height:step, :block_x * width:step].astype(np.float32)
    gray = crop[..., 0] * 0.114 + crop[..., 1] * 0.587 + crop[..., 2] * 0.299
    return gray.reshape(height, block_y // step, width, block_x // step).mean(axis=(1, 3))
