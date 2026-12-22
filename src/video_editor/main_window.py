from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent, QFont, QFontDatabase
from PySide6.QtWidgets import (
    QDockWidget,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from video_editor.models.project import Project, ProjectValidationError, SongSegment
from video_editor.services.export import ExportConfigurationError, build_export_jobs
from video_editor.widgets.auto_detect_dialog import AutoDetectProgressDialog, AutoDetectReviewDialog
from video_editor.widgets.export_dialog import ExportProgressDialog, ExportSelectionDialog
from video_editor.widgets.media_preview import MediaPreview
from video_editor.widgets.seek_slider import SeekSlider


class MainWindow(QMainWindow):
    """Single-recording editor for marking named performance segments."""

    def __init__(self) -> None:
        super().__init__()
        self.project = Project()
        self.project_path: Path | None = None
        self.frame_rate = Fraction(30, 1)
        self.video_start_time = Fraction(0)
        self.current_pts: int | None = None
        self.pending_action: tuple[str, str | None] | None = None
        self.current_video_path: Path | None = None
        self.initial_frame_pending = False
        self.pending_start_pts: int | None = None
        self.pending_song_name: str | None = None
        self.song_playback_end_ms: int | None = None
        self.song_scrub_end_ms: int | None = None
        self.song_scrub_was_playing = False
        self.full_video_scrub_was_playing = False
        self.timecode_font: QFont = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self.timecode_font.setStyleHint(QFont.StyleHint.Monospace)
        self.timecode_font.setFixedPitch(True)
        self.setWindowTitle("Band Performance Editor")
        self.resize(1440, 900)
        self._build_ui()
        self._build_menus()
        self.statusBar().showMessage("Open a performance video to begin")

    def _build_ui(self) -> None:
        self.preview = MediaPreview()
        self.preview.position_changed.connect(self._on_position_changed)
        self.preview.frame_step_requested.connect(self._step_frame)
        self.preview.seek_started.connect(self._on_full_video_seek_started)
        self.preview.seek_committed.connect(self._on_seek_committed)
        self.preview.frame_decode_failed.connect(self._show_frame_error)
        self.preview.frame_decoded.connect(self._on_frame_decoded)
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.addWidget(self.preview)

        self.song_name_label = QLabel("Select a song to scrub")
        self.song_seek_slider = SeekSlider()
        self.song_seek_slider.setRange(0, 0)
        self.song_seek_slider.setEnabled(False)
        self.song_seek_slider.setToolTip("Click or drag to seek within the selected song")
        self.song_time_label = QLabel("00:00:00.000 / 00:00:00.000")
        self.song_time_label.setFont(self.timecode_font)
        self.song_time_label.setMinimumWidth(
            self.song_time_label.fontMetrics().horizontalAdvance("00:00:00.000 / 00:00:00.000")
        )
        self.song_seek_slider.sliderPressed.connect(self._begin_song_scrub)
        self.song_seek_slider.sliderMoved.connect(self._seek_within_song)
        self.song_seek_slider.sliderReleased.connect(self._finish_song_scrub)
        song_transport = QHBoxLayout()
        song_transport.addWidget(self.song_name_label)
        song_transport.addWidget(self.song_seek_slider, 1)
        song_transport.addWidget(self.song_time_label)
        layout.addLayout(song_transport)
        self.setCentralWidget(root)

        self.position_label = QLabel("Playhead: 00:00:00.000")
        self.position_label.setFont(self.timecode_font)
        self.song_table = QTableWidget(0, 4)
        self.song_table.setHorizontalHeaderLabels(["Song", "Start", "End", "Length"])
        self.song_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.song_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.song_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.song_table.horizontalHeader().setStretchLastSection(True)
        self.song_table.setColumnWidth(0, 180)
        self.song_table.itemSelectionChanged.connect(self._configure_song_scrubber)

        self.mark_start_button = QPushButton("Mark Start")
        self.mark_end_button = QPushButton("Mark End")
        self.mark_start_button.setEnabled(False)
        self.mark_end_button.setEnabled(False)
        self.mark_start_button.clicked.connect(self.mark_start)
        self.mark_end_button.clicked.connect(self.mark_end)
        controls = QHBoxLayout()
        controls.addWidget(self.position_label)
        controls.addStretch(1)
        extra_controls = (
            ("Set Selected Start", lambda: self.set_boundary("start")),
            ("Set Selected End", lambda: self.set_boundary("end")),
        )
        for label, callback in extra_controls:
            button = QPushButton(label)
            button.clicked.connect(callback)
            controls.addWidget(button)
        song_controls = (
            ("Play Song", self.play_song),
            ("Play in Context", self.play_context),
            ("Remove Song", self.remove_song),
        )
        song_layout = QHBoxLayout()
        for label, callback in song_controls:
            button = QPushButton(label)
            button.clicked.connect(callback)
            song_layout.addWidget(button)
        song_layout.addStretch(1)

        panel = QWidget()
        panel_layout = QVBoxLayout(panel)
        panel_layout.addWidget(QLabel("SONGS"))
        panel_layout.addLayout(controls)
        panel_layout.addWidget(self.song_table, 1)
        panel_layout.addLayout(song_layout)
        self.song_dock = QDockWidget("Song List", self)
        self.song_dock.setObjectName("songListDock")
        self.song_dock.setFixedWidth(380)
        self.song_dock.setWidget(panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.song_dock)

        toolbar = QToolBar("Editing Controls", self)
        toolbar.setMovable(False)
        toolbar.addWidget(self.mark_start_button)
        toolbar.addWidget(self.mark_end_button)
        toolbar.addSeparator()
        toolbar.addAction(self.song_dock.toggleViewAction())
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("File")
        file_menu.addAction("Open Performance Video…", self.open_video, "Cmd+O")
        file_menu.addAction("Open Song Project…", self.open_project)
        file_menu.addAction("Save Song Project", self.save_project, "Cmd+S")
        file_menu.addAction("Save Song Project As…", self.save_project_as)
        file_menu.addAction("Export Songs…", self.export_songs)
        file_menu.addSeparator()
        file_menu.addAction("Quit", self.close, "Cmd+Q")
        edit_menu = self.menuBar().addMenu("Edit")
        edit_menu.addAction("Mark Start", self.mark_start, "I")
        edit_menu.addAction("Mark End", self.mark_end, "O")
        view_menu = self.menuBar().addMenu("View")
        song_list_action = self.song_dock.toggleViewAction()
        song_list_action.setText("Song List")
        view_menu.addAction(song_list_action)
        tools_menu = self.menuBar().addMenu("Tools")
        tools_menu.addAction("Analyze Song Boundaries…", self.detect_songs)

    def open_video(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Performance Video", "",
            "Video files (*.mp4 *.mov *.mkv *.avi *.webm *.m4v);;All files (*)",
        )
        if not path:
            return
        video_path = Path(path).resolve()
        try:
            frame_rate, time_base, video_start_time = self._probe_video_timing(video_path)
            project_path = Project.sidecar_path_for_video(video_path)
            project = Project.load(project_path) if project_path.exists() else Project()
            if project.source_video_path and not project.source_matches(video_path):
                answer = QMessageBox.question(
                    self,
                    "Source Video Changed",
                    "This video differs from the one associated with the saved song boundaries. Continue anyway?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
            project.update_source_identity(video_path)
            project.video_time_base_numerator = time_base.numerator
            project.video_time_base_denominator = time_base.denominator
            project.frame_rate_numerator = frame_rate.numerator
            project.frame_rate_denominator = frame_rate.denominator
            project.validate()
        except (OSError, ValueError, TypeError, KeyError, IndexError, subprocess.SubprocessError) as error:
            QMessageBox.critical(self, "Could Not Open Video", str(error))
            return
        self.project = project
        self.project_path = Project.sidecar_path_for_video(video_path)
        self.frame_rate = frame_rate
        self.video_start_time = video_start_time
        self.current_video_path = video_path
        self.current_pts = None
        self.pending_start_pts = None
        self.pending_song_name = None
        self.preview.load(str(video_path))
        self.initial_frame_pending = True
        self.statusBar().showMessage(f"Loading first frame of {video_path.name}…")
        self.preview.show_exact_frame(str(video_path), 0.0)
        self._refresh_songs()
        self.mark_start_button.setEnabled(True)
        self.mark_start_button.setText("Mark Start")
        self.mark_end_button.setEnabled(False)
        self.mark_end_button.setText("Mark End")
        self.setWindowTitle(f"Band Performance Editor — {video_path.name}")
        self.statusBar().showMessage(
            f"Loading first frame of {video_path.name} · {self.frame_rate.numerator}/{self.frame_rate.denominator} fps…"
        )

    @staticmethod
    def _probe_video_timing(video_path: Path) -> tuple[Fraction, Fraction, Fraction]:
        ffprobe = shutil.which("ffprobe")
        if ffprobe is None:
            raise RuntimeError("FFprobe was not found. Install FFmpeg and make ffprobe available on PATH.")
        result = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=avg_frame_rate,r_frame_rate,time_base,start_time", "-of", "json", str(video_path)],
            check=True, capture_output=True, text=True, timeout=20,
        )
        streams = json.loads(result.stdout).get("streams", [])
        if not streams:
            raise ValueError("The selected file does not contain a video stream.")
        stream = streams[0]
        time_base = Fraction(stream["time_base"])
        start_time = Fraction(stream.get("start_time", "0"))
        for key in ("avg_frame_rate", "r_frame_rate"):
            raw_rate = stream.get(key)
            if raw_rate and raw_rate != "0/0":
                rate = Fraction(raw_rate)
                if rate > 0:
                    return rate, time_base, start_time
        raise ValueError("Could not determine the video's frame rate.")

    def open_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Song Project", "", "Song Project (*.songs.json *.json);;All files (*)"
        )
        if not path:
            return
        project_path = Path(path)
        try:
            project = Project.load(project_path)
            video_path = Path(project.source_video_path)
            if not video_path.is_file():
                raise FileNotFoundError(f"Source video was not found: {video_path}")
            if not project.source_matches(video_path):
                answer = QMessageBox.question(
                    self,
                    "Source Video Changed",
                    "The source video differs from the version used to create these boundaries. Continue anyway?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
            project.update_source_identity(video_path)
            self.frame_rate, time_base, self.video_start_time = self._probe_video_timing(video_path)
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
            QMessageBox.critical(self, "Could Not Open Song Project", str(error))
            return
        self.project = project
        self.project.video_time_base_numerator = time_base.numerator
        self.project.video_time_base_denominator = time_base.denominator
        self.project.frame_rate_numerator = self.frame_rate.numerator
        self.project.frame_rate_denominator = self.frame_rate.denominator
        self.project_path = project_path
        self.current_video_path = video_path
        self.current_pts = None
        self.pending_start_pts = None
        self.pending_song_name = None
        self.preview.load(str(video_path))
        self.initial_frame_pending = True
        self.statusBar().showMessage(f"Loading first frame of {video_path.name}…")
        self.preview.show_exact_frame(str(video_path), 0.0)
        self._refresh_songs()
        self.mark_start_button.setEnabled(True)
        self.mark_start_button.setText("Mark Start")
        self.mark_end_button.setEnabled(False)
        self.mark_end_button.setText("Mark End")
        self.setWindowTitle(f"Band Performance Editor — {video_path.name}")

    def save_project(self) -> None:
        if not self.project.source_video_path:
            self.statusBar().showMessage("Open a performance video before saving", 4000)
            return
        if self.project_path is None:
            self.project_path = Project.sidecar_path_for_video(Path(self.project.source_video_path))
        self._save_to(self.project_path)

    def save_project_as(self) -> None:
        if not self.project.source_video_path:
            self.statusBar().showMessage("Open a performance video before saving", 4000)
            return
        default = Project.sidecar_path_for_video(Path(self.project.source_video_path))
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Song Project As", str(default), "Song Project (*.songs.json)"
        )
        if path:
            self.project_path = Path(path)
            self._save_to(self.project_path)

    def _save_to(self, path: Path) -> None:
        try:
            self.project.save(path)
        except (OSError, ProjectValidationError) as error:
            QMessageBox.critical(self, "Could Not Save Project", str(error))
            return
        self.statusBar().showMessage(f"Saved {path.name}", 4000)

    def export_songs(self) -> None:
        if not self.project.segments or not self.project.source_video_path:
            self.statusBar().showMessage("Open a video and mark at least one song before exporting", 5000)
            return
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            QMessageBox.warning(self, "FFmpeg Not Found", "Install FFmpeg and make it available on PATH.")
            return
        initial_folder = Path(self.project.source_video_path).parent
        dialog = ExportSelectionDialog(self.project.segments, initial_folder, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        destination = dialog.destination_folder()
        if not destination.is_dir():
            QMessageBox.warning(self, "Invalid Destination", "Choose an existing destination folder.")
            return
        try:
            jobs = build_export_jobs(
                self.project,
                dialog.selected_segment_ids(),
                destination,
                dialog.selected_formats(),
                self.video_start_time,
            )
        except (ExportConfigurationError, ProjectValidationError) as error:
            QMessageBox.warning(self, "Export Settings", str(error))
            return
        existing_outputs = [job.output_path.name for job in jobs if job.output_path.exists()]
        if existing_outputs:
            names = "\n".join(existing_outputs[:8])
            QMessageBox.warning(
                self,
                "Files Already Exist",
                f"Export would overwrite existing files. Choose another folder or remove them first:\n{names}",
            )
            return
        progress = ExportProgressDialog(
            self.project, Path(self.project.source_video_path), jobs, ffmpeg, self
        )
        progress.exec()

    def detect_songs(self) -> None:
        if self.current_video_path is None:
            self.statusBar().showMessage("Open a performance video before analyzing songs", 4000)
            return
        progress = AutoDetectProgressDialog(self.current_video_path, self)
        progress.exec()
        if progress.error_message:
            QMessageBox.warning(self, "Song Analysis Failed", progress.error_message)
            return
        if not progress.suggestions:
            self.statusBar().showMessage("No song-like rhythmic regions were detected", 5000)
            return

        review = AutoDetectReviewDialog(
            progress.suggestions,
            self._next_song_number(),
            self,
        )
        if review.exec() != QDialog.DialogCode.Accepted:
            return
        selected = review.selected_suggestions()
        if not selected:
            return

        proposed: list[SongSegment] = []
        time_base = self.project.video_time_base
        for name, suggestion in selected:
            if suggestion.start_pts is not None and suggestion.end_pts is not None:
                start_pts = suggestion.start_pts
                end_pts = suggestion.end_pts
            else:
                start_seconds = Fraction(round(suggestion.start_seconds * 1000), 1000)
                end_seconds = Fraction(round(suggestion.end_seconds * 1000), 1000)
                start_pts = round((self.video_start_time + start_seconds) / time_base)
                end_pts = round((self.video_start_time + end_seconds) / time_base)
            try:
                proposed.append(SongSegment(name, start_pts, end_pts))
            except ProjectValidationError as error:
                QMessageBox.warning(self, "Invalid Suggested Song", str(error))
                return

        try:
            candidate_project = Project(
                name=self.project.name,
                source_video_path=self.project.source_video_path,
                source_video_size_bytes=self.project.source_video_size_bytes,
                source_video_mtime_ns=self.project.source_video_mtime_ns,
                video_time_base_numerator=self.project.video_time_base_numerator,
                video_time_base_denominator=self.project.video_time_base_denominator,
                frame_rate_numerator=self.project.frame_rate_numerator,
                frame_rate_denominator=self.project.frame_rate_denominator,
                segments=[*self.project.segments, *proposed],
            )
        except ProjectValidationError as error:
            QMessageBox.warning(self, "Suggested Ranges Conflict", str(error))
            return
        self.project = candidate_project
        self._refresh_songs()
        self.statusBar().showMessage(f"Added {len(proposed)} editable song suggestions", 5000)

    def _next_song_number(self) -> int:
        numbers = []
        for segment in self.project.segments:
            if segment.name.casefold().startswith("song "):
                suffix = segment.name[5:].strip()
                if suffix.isdigit():
                    numbers.append(int(suffix))
        return max(numbers, default=0) + 1

    def mark_start(self) -> None:
        if self.current_video_path is None:
            self.statusBar().showMessage("Open a performance video first", 4000)
            return
        self.pending_action = ("mark_start", None)
        self.mark_start_button.setText("Finding Frame…")
        self.mark_start_button.setEnabled(False)
        self.statusBar().showMessage("Finding the exact frame for the song start…")
        self._request_frame_at_player_position()

    def mark_end(self) -> None:
        if self.pending_start_pts is None:
            self.statusBar().showMessage("Mark a song start before its end", 4000)
            return
        self.pending_action = ("mark_end", None)
        self.mark_end_button.setText("Finding Frame…")
        self.mark_end_button.setEnabled(False)
        self.statusBar().showMessage("Finding the exact frame for the song end…")
        self._request_frame_at_player_position()

    def set_boundary(self, boundary: str) -> None:
        segment = self._selected_segment()
        if segment is None:
            self.statusBar().showMessage("Select a song first", 4000)
            return
        self.pending_action = (f"set_{boundary}", segment.segment_id)
        self._request_frame_at_player_position()

    def play_song(self) -> None:
        segment = self._selected_segment()
        if segment is None:
            self.statusBar().showMessage("Select a song first", 4000)
            return
        self.song_playback_end_ms = self._pts_to_player_ms(segment.end_pts)
        self.preview.play_from(self._pts_to_player_ms(segment.start_pts))

    def play_context(self) -> None:
        segment = self._selected_segment()
        if segment is None:
            self.statusBar().showMessage("Select a song first", 4000)
            return
        self.song_playback_end_ms = None
        self.preview.play_from(self._pts_to_player_ms(segment.start_pts))

    def remove_song(self) -> None:
        row = self.song_table.currentRow()
        if 0 <= row < len(self.project.segments):
            del self.project.segments[row]
            self._refresh_songs()

    def _step_frame(self, direction: int) -> None:
        if self.current_video_path is None:
            return
        time_base = self.project.video_time_base
        frame_duration = Fraction(1, 1) / self.frame_rate
        current_time = (
            self.current_pts * time_base - self.video_start_time
            if self.current_pts is not None
            else Fraction(self.preview.player.position(), 1000)
        )
        step_epsilon = Fraction(1, 1000)
        offset = step_epsilon if direction > 0 else -(frame_duration + step_epsilon)
        self._show_frame_at_time(max(Fraction(0), current_time + offset))

    def _on_seek_committed(self, position_ms: int) -> None:
        if self.current_video_path is not None:
            resume_playback = self.full_video_scrub_was_playing
            self.full_video_scrub_was_playing = False
            if resume_playback:
                self.preview.video_stack.setCurrentWidget(self.preview.video)
                self.preview.player.setPosition(position_ms)
                self.preview.player.play()
            else:
                self.preview.show_exact_frame(str(self.current_video_path), position_ms / 1000)

    def _on_full_video_seek_started(self, was_playing: bool) -> None:
        self.full_video_scrub_was_playing = was_playing

    def _show_frame_at_time(self, time_seconds: Fraction) -> None:
        if self.current_video_path is None:
            return
        self.preview.show_exact_frame(str(self.current_video_path), float(time_seconds))

    def _request_frame_at_player_position(self) -> None:
        self._show_frame_at_time(Fraction(self.preview.player.position(), 1000))

    def _on_frame_decoded(self, pts: int, duration_ticks: int) -> None:
        self.current_pts = pts
        time_base = self.project.video_time_base
        seconds = pts * time_base - self.video_start_time
        self.position_label.setText(
            f"Playhead: {self._format_time(round(float(seconds) * 1000))}"
        )
        if self.initial_frame_pending:
            self.initial_frame_pending = False
            self.statusBar().showMessage("Ready", 4000)
        if self.pending_action is None:
            return
        action, value = self.pending_action
        self.pending_action = None
        if action == "mark_start":
            self.pending_start_pts = pts
            self.pending_song_name = f"Song {self._next_song_number()}"
            self.mark_start_button.setText("Start Marked")
            self.mark_start_button.setEnabled(True)
            self.mark_end_button.setEnabled(True)
            self.mark_end_button.setText("Mark End")
            self.statusBar().showMessage(f"Song start marked at {self._format_time(round(float(seconds) * 1000))}", 4000)
            self._refresh_songs()
        elif action == "mark_end" and self.pending_start_pts is not None:
            self.mark_end_button.setEnabled(True)
            self.mark_end_button.setText("Mark End")
            name, accepted = QInputDialog.getText(
                self,
                "Name Song",
                "Song name:",
                text=self.pending_song_name or f"Song {self._next_song_number()}",
            )
            if accepted:
                self._add_segment(name, self.pending_start_pts, pts)
        elif action in ("set_start", "set_end") and value is not None:
            self._set_segment_boundary(value, action.removeprefix("set_"), pts)

    def _add_segment(self, name: str, start_pts: int, end_pts: int) -> None:
        try:
            self.project.add_segment(SongSegment(name, start_pts, end_pts))
        except ProjectValidationError as error:
            QMessageBox.warning(self, "Invalid Song Segment", str(error))
            return
        self.pending_start_pts = None
        self.pending_song_name = None
        self.mark_start_button.setText("Mark Start")
        self.mark_end_button.setEnabled(False)
        self._refresh_songs()

    def _set_segment_boundary(self, segment_id: str, boundary: str, pts: int) -> None:
        segment = next((item for item in self.project.segments if item.segment_id == segment_id), None)
        if segment is None:
            return
        old_pts = segment.start_pts if boundary == "start" else segment.end_pts
        if boundary == "start":
            segment.start_pts = pts
        else:
            segment.end_pts = pts
        try:
            if segment.end_pts <= segment.start_pts:
                raise ProjectValidationError("A song must end after it starts.")
            self.project.validate()
        except ProjectValidationError as error:
            if boundary == "start":
                segment.start_pts = old_pts
            else:
                segment.end_pts = old_pts
            QMessageBox.warning(self, "Invalid Song Boundary", str(error))
            return
        self._refresh_songs()

    def _show_frame_error(self, message: str) -> None:
        self.initial_frame_pending = False
        if self.pending_action is not None:
            self.pending_action = None
            self.mark_start_button.setText("Start Marked" if self.pending_start_pts is not None else "Mark Start")
            self.mark_start_button.setEnabled(self.current_video_path is not None)
            self.mark_end_button.setText("Mark End")
            self.mark_end_button.setEnabled(self.pending_start_pts is not None)
        self.statusBar().showMessage(message)

    def _on_position_changed(self, position_ms: int) -> None:
        self.position_label.setText(f"Playhead: {self._format_time(position_ms)}")
        self._update_song_scrubber(position_ms)
        if self.song_playback_end_ms is not None and position_ms >= self.song_playback_end_ms:
            self.preview.player.pause()
            self.song_playback_end_ms = None

    def _pts_to_player_ms(self, pts: int) -> int:
        return max(0, round(float(self.project.seconds_for_pts(pts) - self.video_start_time) * 1000))

    def _selected_segment(self) -> SongSegment | None:
        row = self.song_table.currentRow()
        return self.project.segments[row] if 0 <= row < len(self.project.segments) else None

    def _refresh_songs(self) -> None:
        has_pending_song = self.pending_start_pts is not None and self.pending_song_name is not None
        self.song_table.setRowCount(len(self.project.segments) + int(has_pending_song))
        for row, segment in enumerate(self.project.segments):
            values = (
                segment.name,
                self._format_time(self._pts_to_player_ms(segment.start_pts)),
                self._format_time(self._pts_to_player_ms(segment.end_pts)),
                self._format_time(round(float(segment.duration_ticks * self.project.video_time_base) * 1000)),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column > 0:
                    item.setFont(self.timecode_font)
                self.song_table.setItem(row, column, item)
        if has_pending_song:
            pending_row = len(self.project.segments)
            pending_values = (
                self.pending_song_name,
                self._format_time(self._pts_to_player_ms(self.pending_start_pts)),
                "Pending",
                "Pending",
            )
            for column, value in enumerate(pending_values):
                item = QTableWidgetItem(value)
                if column > 0:
                    item.setFont(self.timecode_font)
                self.song_table.setItem(pending_row, column, item)
            self.song_table.selectRow(pending_row)
        self._configure_song_scrubber()

    def _configure_song_scrubber(self) -> None:
        segment = self._selected_segment()
        if segment is None:
            self.song_name_label.setText("Select a song to scrub")
            self.song_seek_slider.setRange(0, 0)
            self.song_seek_slider.setEnabled(False)
            self.song_time_label.setText("00:00:00.000 / 00:00:00.000")
            self.song_scrub_end_ms = None
            return
        start_ms = self._pts_to_player_ms(segment.start_pts)
        end_ms = self._pts_to_player_ms(segment.end_pts)
        duration_ms = max(0, end_ms - start_ms)
        self.song_scrub_end_ms = end_ms
        self.song_name_label.setText(segment.name)
        self.song_seek_slider.setRange(0, duration_ms)
        self.song_seek_slider.setEnabled(self.current_video_path is not None)
        self._update_song_scrubber(self.preview.player.position())

    def _update_song_scrubber(self, position_ms: int) -> None:
        segment = self._selected_segment()
        if segment is None:
            return
        start_ms = self._pts_to_player_ms(segment.start_pts)
        end_ms = self._pts_to_player_ms(segment.end_pts)
        duration_ms = max(0, end_ms - start_ms)
        elapsed_ms = min(duration_ms, max(0, position_ms - start_ms))
        if not self.song_seek_slider.isSliderDown():
            self.song_seek_slider.setValue(elapsed_ms)
        self.song_time_label.setText(
            f"{self._format_time(elapsed_ms)} / {self._format_time(duration_ms)}"
        )

    def _seek_within_song(self, elapsed_ms: int) -> None:
        segment = self._selected_segment()
        if segment is not None:
            self.preview.player.setPosition(self._pts_to_player_ms(segment.start_pts) + elapsed_ms)

    def _begin_song_scrub(self) -> None:
        self.song_scrub_was_playing = self.preview.player.isPlaying()

    def _finish_song_scrub(self) -> None:
        segment = self._selected_segment()
        if segment is None:
            return
        target_ms = self._pts_to_player_ms(segment.start_pts) + self.song_seek_slider.value()
        resume_playback = self.song_scrub_was_playing
        self.song_scrub_was_playing = False
        if resume_playback:
            self.preview.video_stack.setCurrentWidget(self.preview.video)
            self.preview.player.setPosition(target_ms)
            self.preview.player.play()
        elif self.current_video_path is not None:
            self.preview.show_exact_frame(str(self.current_video_path), target_ms / 1000)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.preview.cancel_pending_frame()
        super().closeEvent(event)

    @staticmethod
    def _format_time(milliseconds: int) -> str:
        seconds, millis = divmod(max(0, milliseconds), 1000)
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"