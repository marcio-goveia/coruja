"""Small widget helpers."""

from collections.abc import Callable, Sequence

from PySide6.QtWidgets import QComboBox, QPushButton, QWidget


def make_button(
    text: str, tooltip: str | None = None, slot: Callable[[], object] | None = None
) -> QPushButton:
    button = QPushButton(text)
    if tooltip:
        button.setToolTip(tooltip)
    if slot:
        button.clicked.connect(lambda _checked=False: slot())
    return button


def make_combo(items: Sequence[tuple[str, str | int]], current: str | int) -> QComboBox:
    """Combo box of (label, value) items with `current` selected (first item if unknown)."""
    combo = QComboBox()
    for label, value in items:
        combo.addItem(label, value)
    combo.setCurrentIndex(max(0, combo.findData(current)))
    return combo


def restyle(widget: QWidget) -> None:
    """Re-apply the style sheet after a dynamic property changed."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
