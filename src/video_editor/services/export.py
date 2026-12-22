from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import re

from video_editor.models.project import Project


_INVALID_FILENAME_CHARACTERS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


class ExportConfigurationError(ValueError):
    """Raised when export settings or output names are invalid."""


@dataclass(frozen=True)
class ExportJob:
    """One song in one output format."""

    song_name: str
    output_format: str
    output_path: Path
    start_seconds: Fraction
    duration_seconds: Fraction

    def command(self, source_video: Path, ffmpeg: str = "ffmpeg") -> list[str]:
        if self.output_format not in {"mp4", "mp3"}:
            raise ExportConfigurationError(f"Unsupported export format: {self.output_format}")
        if self.start_seconds < 0 or self.duration_seconds <= 0:
            raise ExportConfigurationError("Export ranges must have a nonnegative start and positive duration.")

        command = [
            ffmpeg,
            "-hide_banner",
            "-nostats",
            "-n",
            "-ss",
            f"{float(self.start_seconds):.9f}",
            "-i",
            str(source_video),
        ]
        command.extend(["-t", f"{float(self.duration_seconds):.9f}"])
        if self.output_format == "mp4":
            command.extend([
                "-map", "0:v:0", "-map", "0:a:0?", "-c:v", "libx264", "-preset", "medium",
                "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart",
            ])
        else:
            command.extend(["-map", "0:a:0", "-vn", "-c:a", "libmp3lame", "-q:a", "0"])
        command.extend(["-progress", "pipe:1", str(self.output_path)])
        return command


def sanitize_song_filename(name: str) -> str:
    safe_name = _INVALID_FILENAME_CHARACTERS.sub("_", name).strip().rstrip(".")
    safe_name = re.sub(r"\s+", " ", safe_name)
    if not safe_name or safe_name in {".", ".."}:
        raise ExportConfigurationError("Song name does not produce a valid output filename.")
    return safe_name


def build_export_jobs(
    project: Project,
    selected_segment_ids: set[str],
    destination: Path,
    output_formats: set[str],
    source_start_time: Fraction = Fraction(0),
) -> list[ExportJob]:
    project.validate()
    if not output_formats or not output_formats <= {"mp4", "mp3"}:
        raise ExportConfigurationError("Choose MP4, MP3, or both output formats.")
    selected_segments = [
        segment for segment in project.segments if segment.segment_id in selected_segment_ids
    ]
    if not selected_segments:
        raise ExportConfigurationError("Select at least one song to export.")

    names: set[str] = set()
    jobs: list[ExportJob] = []
    for segment in selected_segments:
        safe_name = sanitize_song_filename(segment.name)
        normalized_name = safe_name.casefold()
        if normalized_name in names:
            raise ExportConfigurationError(
                f"Multiple song names produce the same filename: '{safe_name}'. Rename one before exporting."
            )
        names.add(normalized_name)
        start = project.seconds_for_pts(segment.start_pts) - source_start_time
        duration = segment.duration_ticks * project.video_time_base
        if start < 0:
            raise ExportConfigurationError("A song starts before the source video's available timeline.")
        for output_format in ("mp4", "mp3"):
            if output_format in output_formats:
                output_path = destination / f"{safe_name}.{output_format}"
                jobs.append(ExportJob(segment.name, output_format, output_path, start, duration))
    return jobs
