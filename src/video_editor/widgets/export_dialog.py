from pathlib import Path
import time

from PySide6.QtCore import QElapsedTimer, QProcess, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from video_editor.models.project import Project, SongSegment
from video_editor.services.export import ExportJob


class ExportSelectionDialog(QDialog):
    """Choose songs, formats, and destination for a batch export."""

    def __init__(self, segments: list[SongSegment], initial_folder: Path, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export Songs")
        self.resize(520, 620)
        self.song_list = QListWidget()
        for segment in segments:
            item = QListWidgetItem(segment.name)
            item.setData(Qt.ItemDataRole.UserRole, segment.segment_id)
            item.setCheckState(Qt.CheckState.Checked)
            self.song_list.addItem(item)

        select_all = QPushButton("Select All")
        select_none = QPushButton("Select None")
        select_all.clicked.connect(lambda: self._set_all(Qt.CheckState.Checked))
        select_none.clicked.connect(lambda: self._set_all(Qt.CheckState.Unchecked))
        selection_controls = QHBoxLayout()
        selection_controls.addWidget(select_all)
        selection_controls.addWidget(select_none)
        selection_controls.addStretch(1)

        self.mp4_checkbox = QCheckBox("MP4 video")
        self.mp4_checkbox.setChecked(True)
        self.mp3_checkbox = QCheckBox("MP3 audio")
        self.mp3_checkbox.setChecked(True)
        formats = QHBoxLayout()
        formats.addWidget(self.mp4_checkbox)
        formats.addWidget(self.mp3_checkbox)
        formats.addStretch(1)

        self.destination = QLineEdit(str(initial_folder))
        browse = QPushButton("Choose Folder…")
        browse.clicked.connect(self._choose_folder)
        destination_row = QHBoxLayout()
        destination_row.addWidget(self.destination, 1)
        destination_row.addWidget(browse)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Export")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Select songs to export"))
        layout.addLayout(selection_controls)
        layout.addWidget(self.song_list, 1)
        layout.addWidget(QLabel("Output formats"))
        layout.addLayout(formats)
        layout.addWidget(QLabel("Destination folder"))
        layout.addLayout(destination_row)
        layout.addWidget(buttons)

    def selected_segment_ids(self) -> set[str]:
        return {
            self.song_list.item(row).data(Qt.ItemDataRole.UserRole)
            for row in range(self.song_list.count())
            if self.song_list.item(row).checkState() == Qt.CheckState.Checked
        }

    def selected_formats(self) -> set[str]:
        formats: set[str] = set()
        if self.mp4_checkbox.isChecked():
            formats.add("mp4")
        if self.mp3_checkbox.isChecked():
            formats.add("mp3")
        return formats

    def destination_folder(self) -> Path:
        return Path(self.destination.text()).expanduser()

    def _set_all(self, state: Qt.CheckState) -> None:
        for row in range(self.song_list.count()):
            self.song_list.item(row).setCheckState(state)

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose Export Folder", self.destination.text())
        if folder:
            self.destination.setText(folder)


class ExportProgressDialog(QDialog):
    """Run FFmpeg export jobs without blocking the Qt event loop."""

    def __init__(
        self,
        project: Project,
        source_video: Path,
        jobs: list[ExportJob],
        ffmpeg: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.project = project
        self.source_video = source_video
        self.jobs = jobs
        self.ffmpeg = ffmpeg
        self.job_index = 0
        self.current_job_fraction = 0.0
        self.progress_buffer = bytearray()
        self.started_at = time.monotonic()
        self.cancelled = False
        self.process: QProcess | None = None
        self.setWindowTitle("Exporting Songs")
        self.setMinimumWidth(460)

        self.status_label = QLabel("Preparing export…")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 1000)
        self.eta_label = QLabel("Estimating time remaining…")
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self._cancel)

        layout = QVBoxLayout(self)
        layout.addWidget(self.status_label)
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.eta_label)
        layout.addWidget(self.cancel_button, alignment=Qt.AlignmentFlag.AlignRight)
        self._start_next_job()

    def _start_next_job(self) -> None:
        if self.cancelled:
            self.status_label.setText("Export cancelled")
            self.cancel_button.setText("Close")
            self.cancel_button.setEnabled(True)
            self.cancel_button.clicked.disconnect()
            self.cancel_button.clicked.connect(self.reject)
            return
        if self.job_index >= len(self.jobs):
            self.progress_bar.setValue(1000)
            self.status_label.setText("Export complete")
            self.eta_label.setText("All selected songs have been exported.")
            self.cancel_button.setText("Close")
            self.cancel_button.clicked.disconnect()
            self.cancel_button.clicked.connect(self.accept)
            return

        job = self.jobs[self.job_index]
        self.current_job_fraction = 0.0
        self.progress_buffer.clear()
        self.status_label.setText(f"Exporting {job.song_name}.{job.output_format} ({self.job_index + 1}/{len(self.jobs)})")
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        self.process.readyReadStandardOutput.connect(self._read_progress)
        self.process.finished.connect(self._job_finished)
        self.process.errorOccurred.connect(self._process_error)
        command = job.command(self.source_video, self.ffmpeg)
        self.process.start(command[0], command[1:])

    def _read_progress(self) -> None:
        if self.process is None:
            return
        self.progress_buffer.extend(bytes(self.process.readAllStandardOutput()))
        while b"\n" in self.progress_buffer:
            line, _, remainder = self.progress_buffer.partition(b"\n")
            self.progress_buffer = bytearray(remainder)
            key, separator, value = line.decode("ascii", errors="ignore").partition("=")
            if separator and key == "out_time_us":
                self._update_progress(int(value))
            elif separator and key == "progress" and value == "end":
                self.current_job_fraction = 1.0
                self._refresh_progress()

    def _update_progress(self, output_time_microseconds: int) -> None:
        job = self.jobs[self.job_index]
        duration_microseconds = float(job.duration_seconds) * 1_000_000
        if duration_microseconds > 0:
            self.current_job_fraction = min(1.0, output_time_microseconds / duration_microseconds)
        self._refresh_progress()

    def _refresh_progress(self) -> None:
        total_weight = sum(self._job_weight(job) for job in self.jobs)
        completed_weight = sum(self._job_weight(job) for job in self.jobs[:self.job_index])
        current_weight = self._job_weight(self.jobs[self.job_index]) if self.job_index < len(self.jobs) else 0
        fraction = (completed_weight + current_weight * self.current_job_fraction) / total_weight
        self.progress_bar.setValue(round(fraction * 1000))
        elapsed = time.monotonic() - self.started_at
        eta = elapsed * (1 - fraction) / fraction if fraction > 0 else 0
        self.eta_label.setText(f"Estimated time remaining: {self._format_duration(eta)}")

    @staticmethod
    def _job_weight(job: ExportJob) -> float:
        return float(job.duration_seconds) * (4 if job.output_format == "mp4" else 1)

    def _job_finished(self, exit_code: int, _exit_status: QProcess.ExitStatus) -> None:
        if self.process is None:
            return
        error = bytes(self.process.readAllStandardError()).decode("utf-8", errors="replace").strip()
        self.process.deleteLater()
        self.process = None
        if self.cancelled:
            self.jobs[self.job_index].output_path.unlink(missing_ok=True)
            self._start_next_job()
        elif exit_code != 0:
            self.jobs[self.job_index].output_path.unlink(missing_ok=True)
            self.status_label.setText(f"Export failed: {self.jobs[self.job_index].output_path.name}")
            self.eta_label.setText(error[-1000:] or "FFmpeg returned an error.")
            self.cancel_button.setText("Close")
            self.cancel_button.clicked.disconnect()
            self.cancel_button.clicked.connect(self.reject)
        else:
            self.job_index += 1
            self._start_next_job()

    def _process_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self.status_label.setText("Could not start FFmpeg")
            self.eta_label.setText("Check that FFmpeg is installed and available on PATH.")
            self.cancel_button.setText("Close")
            self.cancel_button.clicked.disconnect()
            self.cancel_button.clicked.connect(self.reject)

    def _cancel(self) -> None:
        self.cancelled = True
        self.cancel_button.setEnabled(False)
        if self.process is not None and self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
        else:
            self._start_next_job()

    @staticmethod
    def _format_duration(seconds: float) -> str:
        total_seconds = max(0, round(seconds))
        minutes, seconds_part = divmod(total_seconds, 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours}h {minutes:02d}m"
        if minutes:
            return f"{minutes}m {seconds_part:02d}s"
        return f"{seconds_part}s"
