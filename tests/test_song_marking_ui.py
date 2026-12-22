import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QInputDialog

from video_editor.main_window import MainWindow
from video_editor.models.project import SongSegment


_APP = QApplication.instance() or QApplication([])


def test_mark_start_adds_placeholder_row_until_end_is_named(monkeypatch) -> None:
    window = MainWindow()
    window.project.video_time_base_numerator = 1
    window.project.video_time_base_denominator = 1000
    window.pending_action = ("mark_start", None)

    window._on_frame_decoded(1000, 0)

    assert window.song_table.rowCount() == 1
    assert window.song_table.item(0, 0).text() == "Song 1"
    assert window.song_table.item(0, 1).text() == "00:00:01.000"
    assert window.song_table.item(0, 2).text() == "Pending"
    assert window.song_table.item(0, 3).text() == "Pending"

    prompt = {}

    def get_song_name(*_args, **kwargs):
        prompt.update(kwargs)
        return "Set Opener", True

    monkeypatch.setattr(QInputDialog, "getText", get_song_name)
    window.pending_action = ("mark_end", None)
    window._on_frame_decoded(5000, 0)

    assert prompt["text"] == "Song 1"
    assert window.song_table.rowCount() == 1
    assert window.song_table.item(0, 0).text() == "Set Opener"
    assert window.song_table.item(0, 1).text() == "00:00:01.000"
    assert window.song_table.item(0, 2).text() == "00:00:05.000"
    assert window.song_table.item(0, 3).text() == "00:00:04.000"


def test_song_play_actions_restore_live_video_widget() -> None:
    window = MainWindow()
    window.current_video_path = Path("performance.mp4")
    window.project.video_time_base_numerator = 1
    window.project.video_time_base_denominator = 1000
    window.project.segments = [SongSegment("Song", 1000, 5000)]
    window._refresh_songs()
    window.song_table.selectRow(0)
    window.preview.video_stack.setCurrentWidget(window.preview.frame_label)

    window.play_song()

    assert window.preview.video_stack.currentWidget() is window.preview.video

    window.preview.player.pause()
    window.preview.video_stack.setCurrentWidget(window.preview.frame_label)
    window.play_context()

    assert window.preview.video_stack.currentWidget() is window.preview.video
