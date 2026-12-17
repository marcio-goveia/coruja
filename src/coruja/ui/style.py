"""Dark theme shared by every window and dialog."""

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

STYLE = """
QMainWindow, QDialog, QMessageBox, #side { background: #15181d; }
QWidget { color: #e6e9ef; font-size: 10pt; }
QGroupBox { border: 1px solid #2a2f38; border-radius: 8px; margin-top: 10px; padding: 8px 8px 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: #8a94a6; }
QPushButton { background: #232831; border: 1px solid #2f3541; border-radius: 6px; padding: 6px 8px; }
QPushButton:hover { background: #2c323d; }
QPushButton:pressed, QPushButton:checked { background: #3b6fd8; border-color: #3b6fd8; }
QPushButton#dpad { font-size: 16pt; }
QListWidget, QComboBox, QLineEdit, QSpinBox {
    background: #1c2027; border: 1px solid #2f3541; border-radius: 6px; padding: 3px; }
QListWidget::item:selected { background: #3b6fd8; }
QCheckBox:disabled, QLabel:disabled, QComboBox:disabled, QSpinBox:disabled { color: #5b6372; }
QLabel#conn { padding: 8px; border-radius: 6px; background: #1c2027; }
QLabel#conn[state="ok"] { color: #46c37b; }
QLabel#conn[state="err"] { color: #f0a35e; }
QLabel#conn[state="pending"] { color: #8a94a6; }
QLabel#hint { color: #5b6372; }
QStatusBar { background: #101317; color: #8a94a6; }
QSlider::groove:horizontal { height: 4px; background: #2f3541; border-radius: 2px; }
QSlider::handle:horizontal { width: 14px; margin: -6px 0; border-radius: 7px; background: #3b6fd8; }
QScrollArea { background: #15181d; }
QTabWidget::pane { border: none; background: #15181d; }
QTabBar::tab { background: #1c2027; color: #8a94a6; padding: 6px 12px; border: 1px solid #2a2f38;
               border-bottom: none; border-top-left-radius: 6px; border-top-right-radius: 6px;
               margin-right: 2px; }
QTabBar::tab:selected { background: #2c323d; color: #e6e9ef; }
#tabpage { background: #15181d; }
"""

_COLORS = {
    QPalette.ColorRole.Window: "#15181d",
    QPalette.ColorRole.WindowText: "#e6e9ef",
    QPalette.ColorRole.Base: "#1c2027",
    QPalette.ColorRole.AlternateBase: "#232831",
    QPalette.ColorRole.Text: "#e6e9ef",
    QPalette.ColorRole.Button: "#232831",
    QPalette.ColorRole.ButtonText: "#e6e9ef",
    QPalette.ColorRole.ToolTipBase: "#232831",
    QPalette.ColorRole.ToolTipText: "#e6e9ef",
    QPalette.ColorRole.Highlight: "#3b6fd8",
    QPalette.ColorRole.HighlightedText: "#ffffff",
    QPalette.ColorRole.PlaceholderText: "#5b6372",
    QPalette.ColorRole.Link: "#6c9cff",
}
_DISABLED_TEXT = "#5b6372"


def dark_palette() -> QPalette:
    """Dark Fusion palette, so dialogs and popups match the main window."""
    palette = QPalette()
    for role, color in _COLORS.items():
        palette.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(_DISABLED_TEXT))
    return palette


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setPalette(dark_palette())
    app.setStyleSheet(STYLE)
