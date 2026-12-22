from pathlib import Path

import pytest

from video_editor.models.project import Project, ProjectValidationError, SongSegment


def test_project_round_trip_and_default_sidecar_path(tmp_path: Path) -> None:
    video_path = tmp_path / "performance.mp4"
    video_path.write_bytes(b"video")
    project = Project(
        name="Performance",
        source_video_path=str(video_path),
        frame_rate_numerator=30000,
        frame_rate_denominator=1001,
        segments=[SongSegment("Opening", 0, 900)],
    )
    project.update_source_identity(video_path)
    project_path = Project.sidecar_path_for_video(video_path)

    project.save(project_path)
    restored = Project.load(project_path)

    assert restored == project
    assert project_path == tmp_path / "performance.songs.json"


def test_source_identity_detects_replaced_video(tmp_path: Path) -> None:
    video_path = tmp_path / "performance.mp4"
    video_path.write_bytes(b"original")
    project = Project()
    project.update_source_identity(video_path)

    assert project.source_matches(video_path)
    video_path.write_bytes(b"replacement with a different size")
    assert not project.source_matches(video_path)


def test_adjacent_song_ranges_can_share_an_endpoint() -> None:
    project = Project(
        segments=[SongSegment("First", 0, 100), SongSegment("Second", 100, 220)]
    )

    project.validate()


def test_overlapping_song_ranges_are_rejected() -> None:
    with pytest.raises(ProjectValidationError, match="overlaps"):
        Project(segments=[SongSegment("First", 0, 101), SongSegment("Second", 100, 220)])


def test_duplicate_names_are_rejected_case_insensitively() -> None:
    with pytest.raises(ProjectValidationError, match="unique"):
        Project(segments=[SongSegment("Encore", 0, 100), SongSegment(" encore ", 100, 220)])


def test_song_segment_requires_positive_duration() -> None:
    with pytest.raises(ProjectValidationError, match="end after it starts"):
        SongSegment("Empty", 10, 10)
