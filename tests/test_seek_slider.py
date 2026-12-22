import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from video_editor.widgets.media_preview import MediaPreview
from video_editor.widgets.seek_slider import SeekSlider


_APP = QApplication.instance() or QApplication([])


def test_track_click_jumps_to_clicked_position() -> None:
    slider = SeekSlider()
    slider.setRange(0, 1000)
    slider.resize(300, 32)
    slider.show()
    pressed_values: list[int] = []
    released_values: list[int] = []
    slider.sliderPressed.connect(lambda: pressed_values.append(slider.value()))
    slider.sliderReleased.connect(lambda: released_values.append(slider.value()))

    QTest.mouseClick(slider, Qt.MouseButton.LeftButton, pos=QPoint(150, 16))

    assert 450 <= slider.value() <= 550
    assert len(pressed_values) == 1
    assert len(released_values) == 1


def test_drag_scrubs_and_emits_one_release() -> None:
    slider = SeekSlider()
    slider.setRange(0, 1000)
    slider.resize(300, 32)
    slider.setValue(500)
    slider.show()
    released_values: list[int] = []
    slider.sliderReleased.connect(lambda: released_values.append(slider.value()))

    QTest.mousePress(slider, Qt.MouseButton.LeftButton, pos=slider.rect().center())
    QTest.mouseMove(slider, QPoint(220, 16))
    QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=QPoint(220, 16))

    assert slider.value() > 600
    assert len(released_values) == 1


def test_preview_preferred_size_does_not_follow_decoded_frame_dimensions() -> None:
    preview = MediaPreview()
    initial_size = preview.sizeHint()

    preview.frame_label.set_frame(QPixmap(320, 180))
    small_frame_size = preview.sizeHint()
    preview.frame_label.set_frame(QPixmap(1920, 1080))
    large_frame_size = preview.sizeHint()

    assert small_frame_size == initial_size
    assert large_frame_size == initial_size
