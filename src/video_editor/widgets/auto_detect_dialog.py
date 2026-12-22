from pathlib import Path
from threading import Event

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QProgressBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from video_editor.services.audio_detection import DetectionSuggestion, detect_song_regions


class _DetectionWorker(QThread):
    def __init__(self, video_path: Path, cancel_event: Event) -> None:
        super().__init__()
        self.video_path = video_path
        self.cancel_event = cancel_event
        self.suggestions: list[DetectionSuggestion] = []
        self.error_message = ""

    def run(self) -> None:
        try:
            self.suggestions = detect_song_regions(self.video_path, cancel_event=self.cancel_event)
        except InterruptedError:
            self.suggestions = []
        except Exception as error:
            self.error_message = str(error)


class AutoDetectProgressDialog(QDialog):
    """Keep the interface responsive while the source audio is analyzed."""

    def __init__(self, video_path: Path, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Analyze Song Boundaries")
        self.setMinimumWidth(420)
        self.cancel_event = Event()
        self.suggestions: list[DetectionSuggestion] = []
        self.error_message = ""

        self.message = QLabel("Analyzing performance audio for rhythmic song regions…")
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self._cancel)
        layout = QVBoxLayout(self)
        layout.addWidget(self.message)
        layout.addWidget(self.progress)
        layout.addWidget(self.cancel_button, alignment=Qt.AlignmentFlag.AlignRight)

        self.worker = _DetectionWorker(video_path, self.cancel_event)
        self.worker.finished.connect(self._on_worker_finished)
        self.worker.start()

    def _cancel(self) -> None:
        self.cancel_event.set()
        self.message.setText("Stopping audio analysis…")
        self.cancel_button.setEnabled(False)

    def _on_worker_finished(self) -> None:
        self.suggestions = self.worker.suggestions
        self.error_message = self.worker.error_message
        self.accept()


class AutoDetectReviewDialog(QDialog):
    """Review and select suggested ranges before adding them to the project."""

    def __init__(self, suggestions: list[DetectionSuggestion], first_song_number: int, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Review Song Suggestions")
        self.resize(620, 480)
        self.suggestions = suggestions
        self.first_song_number = first_song_number
        self.table = QTableWidget(len(suggestions), 5)
        self.table.setHorizontalHeaderLabels(["Use", "Suggested name", "Start", "End", "Confidence"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(
            QTableWidget.EditTrigger.DoubleClicked | QTableWidget.EditTrigger.EditKeyPressed
        )
        for row, suggestion in enumerate(suggestions):
            include = QTableWidgetItem()
            include.setFlags(include.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            include.setCheckState(Qt.CheckState.Checked)
            self.table.setItem(row, 0, include)
            name_item = QTableWidgetItem(f"Song {first_song_number + row}")
            name_item.setFlags(name_item.flags() | Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 1, name_item)
            for column, value in (
                (2, self._format_time(suggestion.start_seconds)),
                (3, self._format_time(suggestion.end_seconds)),
                (4, f"{suggestion.confidence:.0%}"),
            ):
                item = QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(row, column, item)
        self.table.setColumnWidth(0, 48)
        self.table.setColumnWidth(1, 150)

        select_all = QPushButton("Select All")
        select_none = QPushButton("Select None")
        select_all.clicked.connect(lambda: self._set_all(Qt.CheckState.Checked))
        select_none.clicked.connect(lambda: self._set_all(Qt.CheckState.Unchecked))
        selection = QHBoxLayout()
        selection.addWidget(select_all)
        selection.addWidget(select_none)
        selection.addStretch(1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Add Selected Songs")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel("Rhythm/onset estimates can miss banter or downbeats. Review each boundary before export.")
        )
        layout.addLayout(selection)
        layout.addWidget(self.table, 1)
        layout.addWidget(buttons)

    def selected_suggestions(self) -> list[tuple[str, DetectionSuggestion]]:
        selected = []
        for row, suggestion in enumerate(self.suggestions):
            if self.table.item(row, 0).checkState() == Qt.CheckState.Checked:
                name = self.table.item(row, 1).text().strip()
                selected.append((name, suggestion))
        return selected

    def _set_all(self, state: Qt.CheckState) -> None:
        for row in range(self.table.rowCount()):
            self.table.item(row, 0).setCheckState(state)

    @staticmethod
    def _format_time(seconds: float) -> str:
        milliseconds = round(seconds * 1000)
        whole_seconds, milliseconds = divmod(milliseconds, 1000)
        minutes, whole_seconds = divmod(whole_seconds, 60)
        hours, minutes = divmod(minutes, 60)
        prefix = f"{hours:02d}:" if hours else ""
        return f"{prefix}{minutes:02d}:{whole_seconds:02d}.{milliseconds:03d}"
