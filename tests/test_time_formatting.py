import pytest
from PySide6.QtGui import QFontInfo
from PySide6.QtWidgets import QApplication

from video_editor.main_window import MainWindow
from video_editor.widgets.media_preview import MediaPreview

_APP = QApplication.instance() or QApplication([])


@pytest.mark.parametrize("formatter", [MainWindow._format_time, MediaPreview._format_time])
def test_time_format_has_fixed_width_across_hour_boundary(formatter) -> None:
    formatted = [formatter(value) for value in (0, 1000, 60_000, 3_600_000, 3_600_010)]

    assert formatted == [
        "00:00:00.000",
        "00:00:01.000",
        "00:01:00.000",
        "01:00:00.000",
        "01:00:00.010",
    ]
    assert len({len(value) for value in formatted}) == 1


def test_timecode_labels_use_fixed_width_digits() -> None:
    window = MainWindow()
    preview = MediaPreview()
    labels = (window.position_label, window.song_time_label, preview.position_label)

    for label in labels:
        assert QFontInfo(label.font()).fixedPitch()
        metrics = label.fontMetrics()
        assert metrics.horizontalAdvance("11:11:11.111") == metrics.horizontalAdvance("88:88:88.888")
