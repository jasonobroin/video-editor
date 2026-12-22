from pathlib import Path

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from video_editor.models.project import Clip


class Timeline(QWidget):
    """Simple visual sequence timeline for imported clips."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.clips: list[Clip] = []
        self.track = QHBoxLayout()
        self.track.setAlignment(self.track.alignment().AlignLeft)
        self.track.setSpacing(8)

        track_contents = QWidget()
        track_contents.setLayout(self.track)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(track_contents)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("VIDEO 1"))
        layout.addWidget(scroll, 1)
        self.setMinimumHeight(140)

    def set_clips(self, clips: list[Clip]) -> None:
        self.clips = list(clips)
        while self.track.count():
            item = self.track.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        for index, clip in enumerate(self.clips, start=1):
            block = QFrame()
            block.setMinimumSize(150, 72)
            block.setStyleSheet(
                "QFrame { background: #303b55; border: 1px solid #53648b; border-radius: 7px; }"
            )
            content = QVBoxLayout(block)
            title = QLabel(f"{index}. {Path(clip.path).name}")
            title.setStyleSheet("font-weight: 600; border: 0;")
            duration = QLabel(f"{clip.duration_seconds:g} sec")
            duration.setStyleSheet("color: #bac5df; border: 0;")
            content.addWidget(title)
            content.addWidget(duration)
            self.track.addWidget(block)
