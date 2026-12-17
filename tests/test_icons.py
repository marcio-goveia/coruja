"""Flat vector icons: drawn, centered and sharp at every display scale."""

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QToolButton

from coruja.ui.icons import ICONS, icon
from coruja.ui.pip import BUTTON_SIZE, PipWindow

SCALES = (1.0, 1.25, 1.5, 2.0)  # Windows display scale settings


def _ink_box(image: QImage) -> tuple[int, int, int, int]:
    """Bounding box (left, top, right, bottom) of the visible pixels."""
    xs, ys = [], []
    for y in range(image.height()):
        for x in range(image.width()):
            if image.pixelColor(x, y).alpha() > 40:
                xs.append(x)
                ys.append(y)
    assert xs, "icon draws nothing"
    return min(xs), min(ys), max(xs), max(ys)


@pytest.mark.parametrize("name", sorted(ICONS))
@pytest.mark.parametrize("scale", SCALES)
def test_icon_is_centered(qapp, name, scale):
    pixmap = icon(name).pixmap(QSize(16, 16), scale)
    image = pixmap.toImage()
    assert image.width() == round(16 * scale)
    left, top, right, bottom = _ink_box(image)
    tolerance = 3 * scale  # the speaker is drawn slightly off-center on purpose (its waves)
    assert abs((left + right) / 2 - (image.width() - 1) / 2) <= tolerance
    assert abs((top + bottom) / 2 - (image.height() - 1) / 2) <= 1.5 * scale


def test_sound_icons_differ(qapp):
    on = icon("sound-on").pixmap(QSize(16, 16)).toImage()
    off = icon("sound-off").pixmap(QSize(16, 16)).toImage()
    assert on != off


def test_pip_buttons_share_one_size(qtbot):
    window = PipWindow()
    qtbot.addWidget(window)
    window.resize(733, 412)
    buttons = window.findChildren(QToolButton)
    assert len(buttons) == 7
    for button in buttons:
        assert button.text() == ""
        assert not button.icon().isNull()
        assert (button.width(), button.height()) == (BUTTON_SIZE, BUTTON_SIZE)
