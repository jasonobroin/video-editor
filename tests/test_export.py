from fractions import Fraction
from pathlib import Path

import pytest

from video_editor.models.project import Project, SongSegment
from video_editor.services.export import (
    ExportConfigurationError,
    build_export_jobs,
    sanitize_song_filename,
)


def test_export_jobs_use_pts_timebase_and_source_start(tmp_path: Path) -> None:
    source = tmp_path / "show.mp4"
    project = Project(
        source_video_path=str(source),
        video_time_base_numerator=1,
        video_time_base_denominator=19200,
        segments=[SongSegment("First Song", 19200, 57600)],
    )

    jobs = build_export_jobs(
        project,
        {project.segments[0].segment_id},
        tmp_path,
        {"mp4", "mp3"},
        source_start_time=Fraction(1, 10),
    )

    assert [job.output_path.name for job in jobs] == ["First Song.mp4", "First Song.mp3"]
    assert jobs[0].start_seconds == Fraction(9, 10)
    assert jobs[0].duration_seconds == 2
    mp4_command = jobs[0].command(source)
    mp3_command = jobs[1].command(source)
    assert mp4_command[mp4_command.index("-i") + 1] == str(source)
    assert "libx264" in mp4_command
    assert "-crf" in mp4_command and "18" in mp4_command
    assert "libmp3lame" in mp3_command and "-q:a" in mp3_command
    assert "0" in mp3_command


def test_sanitize_song_filename_replaces_invalid_characters() -> None:
    assert sanitize_song_filename("A/B: Live") == "A_B_ Live"


def test_export_rejects_names_that_sanitize_to_the_same_filename(tmp_path: Path) -> None:
    project = Project(
        segments=[SongSegment("A/B", 0, 100), SongSegment("A:B", 100, 200)]
    )

    with pytest.raises(ExportConfigurationError, match="same filename"):
        build_export_jobs(
            project,
            {segment.segment_id for segment in project.segments},
            tmp_path,
            {"mp4"},
        )
