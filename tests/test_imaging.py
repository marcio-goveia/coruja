import numpy as np
import pytest
from PySide6.QtGui import QImage

from tapo_c200.imaging import downscale_gray, save_jpeg


@pytest.mark.parametrize("shape", [(1080, 1920), (720, 1280), (360, 640), (100, 150)])
def test_downscale_shape(shape):
    frame = np.zeros((*shape, 3), np.uint8)
    assert downscale_gray(frame, (160, 90)).shape == (90, 160)


def test_downscale_uses_luma_weights():
    frame = np.zeros((720, 1280, 3), np.uint8)
    frame[..., 1] = 200  # pure green, BGR order
    assert downscale_gray(frame, (160, 90)) == pytest.approx(200 * 0.587)


def test_save_jpeg(tmp_path):
    frame = np.full((90, 160, 3), (0, 0, 255), np.uint8)  # red in BGR
    path = tmp_path / "photo.jpg"
    assert save_jpeg(frame, path, 90)
    image = QImage(str(path))
    assert image.size().width() == 160
    color = image.pixelColor(80, 45)
    assert color.red() > 200 and color.blue() < 60
