import shutil
import re

from PySide6.QtCore import QProcess, QUrl, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase, QImage, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from video_editor.widgets.seek_slider import SeekSlider


class _FrameLabel(QLabel):
    def __init__(self) -> None:
        super().__init__()
        self._frame: QPixmap | None = None
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(480, 270)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

    def set_frame(self, frame: QPixmap) -> None:
        self._frame = frame
        self._fit_frame()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_frame()

    def _fit_frame(self) -> None:
        if self._frame is not None:
            self.setPixmap(
                self._frame.scaled(
                    self.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )


class MediaPreview(QWidget):
    """Video playback surface with seeking and approximate frame stepping."""

    position_changed = Signal(int)
    duration_changed = Signal(int)
    frame_step_requested = Signal(int)
    seek_started = Signal(bool)
    seek_committed = Signal(int)
    frame_decode_failed = Signal(str)
    frame_decoded = Signal(int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)

        self.video = QVideoWidget(self)
        self.player.setVideoOutput(self.video)
        self.video.setMinimumSize(480, 270)
        self.video.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.frame_label = _FrameLabel()
        self.video_stack = QStackedWidget()
        self.video_stack.setMinimumSize(480, 270)
        self.video_stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.video_stack.addWidget(self.video)
        self.video_stack.addWidget(self.frame_label)
        self.video_stack.setCurrentWidget(self.video)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._frame_process: QProcess | None = None
        self._frame_request_id = 0

        self.play_button = QPushButton("Play")
        self.back_button = QPushButton("Previous frame")
        self.forward_button = QPushButton("Next frame")
        self.back_button.setToolTip("Step backward one frame")
        self.forward_button.setToolTip("Step forward one frame")
        self.seek_slider = SeekSlider()
        self.seek_slider.setRange(0, 0)
        self.seek_slider.setToolTip("Click or drag to seek through the full recording")
        self.position_label = QLabel("00:00:00.000 / 00:00:00.000")
        timecode_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        timecode_font.setStyleHint(QFont.StyleHint.Monospace)
        timecode_font.setFixedPitch(True)
        self.position_label.setFont(timecode_font)
        self.position_label.setMinimumWidth(
            self.position_label.fontMetrics().horizontalAdvance("00:00:00.000 / 00:00:00.000")
        )

        self.play_button.clicked.connect(self.toggle_playback)
        self.player.playbackStateChanged.connect(self._sync_play_button)
        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.seek_slider.sliderPressed.connect(
            lambda: self.seek_started.emit(self.player.isPlaying())
        )
        self.seek_slider.sliderMoved.connect(self._seek_to_slider_position)
        self.seek_slider.sliderReleased.connect(lambda: self.seek_committed.emit(self.seek_slider.value()))
        self.back_button.clicked.connect(lambda: self.frame_step_requested.emit(-1))
        self.forward_button.clicked.connect(lambda: self.frame_step_requested.emit(1))

        controls = QHBoxLayout()
        controls.addWidget(self.play_button)
        controls.addWidget(self.back_button)
        controls.addWidget(self.seek_slider, 1)
        controls.addWidget(self.forward_button)
        controls.addWidget(self.position_label)

        layout = QVBoxLayout(self)
        layout.addWidget(self.video_stack, 1)
        layout.addLayout(controls)

    def load(self, path: str) -> None:
        self._cancel_frame_decode()
        self.player.stop()
        self.video_stack.setCurrentWidget(self.video)
        self.player.setSource(QUrl.fromLocalFile(path))

    def clear(self) -> None:
        self._cancel_frame_decode()
        self.player.stop()
        self.player.setSource(QUrl())
        self.video_stack.setCurrentWidget(self.video)
        self.position_label.setText("00:00:00.000 / 00:00:00.000")

    def toggle_playback(self) -> None:
        if self.player.isPlaying():
            self.player.pause()
        else:
            self.play_from(self.player.position())

    def play_from(self, position_ms: int) -> None:
        self._cancel_frame_decode()
        self.video_stack.setCurrentWidget(self.video)
        self.player.setPosition(max(0, position_ms))
        self.player.play()

    def show_exact_frame(self, video_path: str, time_seconds: float) -> None:
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            self.frame_decode_failed.emit("FFmpeg was not found. Install FFmpeg to decode exact frame stills.")
            return

        self.player.pause()
        self.player.setPosition(max(0, round(time_seconds * 1000)))
        self._cancel_frame_decode()
        self._frame_request_id += 1
        request_id = self._frame_request_id
        process = QProcess(self)
        self._frame_process = process
        process.finished.connect(
            lambda exit_code, _status, current=process, request=request_id:
            self._on_frame_decode_finished(current, request, exit_code)
        )
        process.start(
            ffmpeg,
            [
                "-v", "info", "-ss", f"{time_seconds:.9f}", "-copyts", "-i", video_path,
                "-frames:v", "1", "-vf", "showinfo", "-f", "image2pipe", "-vcodec", "png", "pipe:1",
            ],
        )

    def _cancel_frame_decode(self) -> None:
        self._frame_request_id += 1
        if self._frame_process is not None and self._frame_process.state() != QProcess.ProcessState.NotRunning:
            self._frame_process.kill()
        self._frame_process = None

    def cancel_pending_frame(self) -> None:
        self._cancel_frame_decode()

    def _on_frame_decode_finished(self, process: QProcess, request_id: int, exit_code: int) -> None:
        if process is not self._frame_process or request_id != self._frame_request_id:
            process.deleteLater()
            return
        self._frame_process = None
        image = QImage.fromData(bytes(process.readAllStandardOutput()))
        error = bytes(process.readAllStandardError()).decode("utf-8", errors="replace").strip()
        process.deleteLater()
        if exit_code != 0 or image.isNull():
            self.frame_decode_failed.emit(error or "FFmpeg could not decode the requested video frame.")
            return
        frame_match = re.search(r"\bpts:\s*(-?\d+)\s+pts_time:", error)
        if frame_match is None:
            self.frame_decode_failed.emit("FFmpeg decoded a frame but did not report its presentation timestamp.")
            return
        duration_match = re.search(r"\bduration:\s*(\d+)", error)
        self.frame_label.set_frame(QPixmap.fromImage(image))
        self.video_stack.setCurrentWidget(self.frame_label)
        duration_ticks = int(duration_match.group(1)) if duration_match else 0
        self.frame_decoded.emit(int(frame_match.group(1)), duration_ticks)

    def seek_frames(self, frame_delta: int, fps_numerator: int, fps_denominator: int) -> None:
        frame_duration_ms = 1000 * fps_denominator / fps_numerator
        target = max(0, round(self.player.position() + frame_delta * frame_duration_ms))
        if self.player.duration():
            target = min(target, self.player.duration())
        self.player.setPosition(target)

    def _seek_to_slider_position(self, value: int) -> None:
        self.player.setPosition(value)

    def _on_position_changed(self, position: int) -> None:
        if not self.seek_slider.isSliderDown():
            self.seek_slider.setValue(position)
        self.position_label.setText(
            f"{self._format_time(position)} / {self._format_time(self.player.duration())}"
        )
        self.position_changed.emit(position)

    def _on_duration_changed(self, duration: int) -> None:
        self.seek_slider.setRange(0, duration)
        self.position_label.setText(
            f"{self._format_time(self.player.position())} / {self._format_time(duration)}"
        )
        self.duration_changed.emit(duration)

    def _sync_play_button(self, state: QMediaPlayer.PlaybackState) -> None:
        self.play_button.setText("Pause" if state == QMediaPlayer.PlaybackState.PlayingState else "Play")

    @staticmethod
    def _format_time(milliseconds: int) -> str:
        seconds, millis = divmod(max(0, milliseconds), 1000)
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"