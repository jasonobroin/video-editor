from fractions import Fraction

import pytest

from video_editor.models.video_index import VideoFrameIndex


def test_video_frame_index_preserves_irregular_timestamps() -> None:
    payload = '{"streams":[{"time_base":"1/1000","avg_frame_rate":"30/1"}],"frames":[{"best_effort_timestamp":"0"},{"best_effort_timestamp":"33"},{"best_effort_timestamp":"67"},{"best_effort_timestamp":"100"}]}'

    index = VideoFrameIndex.from_ffprobe_json(payload)

    assert index.presentation_timestamps == (0, 33, 67, 100)
    assert index.nearest_frame(Fraction(1, 20)) == 1
    assert index.time_seconds(2) == Fraction(67, 1000)
    assert index.time_seconds(4) == Fraction(100, 1000) + Fraction(1, 30)


def test_video_frame_index_uses_last_timestamp_delta_without_average_rate() -> None:
    payload = '{"streams":[{"time_base":"1/1000","avg_frame_rate":"0/0"}],"frames":[{"best_effort_timestamp":"10"},{"best_effort_timestamp":"42"}]}'

    index = VideoFrameIndex.from_ffprobe_json(payload)

    assert index.time_seconds(2) == Fraction(74, 1000)


def test_video_frame_index_requires_frames() -> None:
    with pytest.raises(ValueError, match="no video stream"):
        VideoFrameIndex.from_ffprobe_json('{"streams":[],"frames":[]}')