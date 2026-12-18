"""The "Events" tab: the alerts of one camera, with the photos of the motion ones."""

from datetime import datetime

from PySide6.QtCore import QDate, QLocale, Signal
from PySide6.QtWidgets import QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from .. import i18n
from ..alerts import AlertEvent
from ..config import Config
from ..i18n import tr

LIST_HEIGHT = 340


class EventsTab(QWidget):
    photo_requested = Signal(object)  # AlertEvent clicked

    def __init__(self, app_cfg: Config, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("tabpage")
        self.app_cfg = app_cfg
        self._events: list[AlertEvent] = []  # same order as the rows
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 10, 0, 0)
        self.list = QListWidget()
        self.list.setMinimumHeight(LIST_HEIGHT)
        self.list.itemClicked.connect(self._on_event_clicked)
        self.list.itemActivated.connect(self._on_event_clicked)  # Enter key
        layout.addWidget(self.list, 1)
        self.hint = QLabel()
        self.hint.setObjectName("hint")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.set_events([])

    def _hint_text(self, any_events: bool) -> str:
        if not any_events:
            return tr("No events yet.")
        if self.app_cfg.keep_history:
            return tr("Click a motion event to see its photo.")
        return tr("Events are discarded when the app closes. To keep them, see ⚙ Settings.")

    def set_events(self, events: list[AlertEvent]) -> None:
        """Show the camera's events, newest first."""
        self.hint.setText(self._hint_text(bool(events)))
        scroll = self.list.verticalScrollBar().value()
        self._events = list(events)
        self.list.clear()
        for event in self._events:
            text = f"{self._when_text(event.when)}  {event.title}"
            item = QListWidgetItem(f"{text}  ·  {tr('photo')}" if event.has_photo else text)
            if event.has_photo:
                item.setToolTip(tr("Click to see the photo"))
            self.list.addItem(item)
        self.list.verticalScrollBar().setValue(scroll)

    @staticmethod
    def _when_text(when: float) -> str:
        moment = datetime.fromtimestamp(when)
        if moment.date() == datetime.now().date():
            return f"{moment:%H:%M:%S}"
        day = QLocale(i18n.current_language()).toString(QDate(moment.year, moment.month, moment.day), "d MMM")
        return f"{day} {moment:%H:%M}"

    def _on_event_clicked(self, item: QListWidgetItem) -> None:
        event = self._events[self.list.row(item)]
        if event.has_photo:
            self.photo_requested.emit(event)
