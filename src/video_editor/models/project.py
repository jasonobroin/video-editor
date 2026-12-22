from dataclasses import asdict, dataclass, field
from fractions import Fraction
import json
from pathlib import Path
from typing import ClassVar
from uuid import uuid4


class ProjectValidationError(ValueError):
    """Raised when song segments violate project editing rules."""


@dataclass
class SongSegment:
    """A half-open song range expressed in source video presentation timestamps."""

    name: str
    start_pts: int
    end_pts: int
    segment_id: str = field(default_factory=lambda: uuid4().hex)

    def __post_init__(self) -> None:
        self.name = self.name.strip()
        if not self.name:
            raise ProjectValidationError("Song names cannot be empty.")
        if self.start_pts < 0:
            raise ProjectValidationError("Song start timestamps cannot be negative.")
        if self.end_pts <= self.start_pts:
            raise ProjectValidationError("A song must end after it starts.")

    @property
    def duration_ticks(self) -> int:
        return self.end_pts - self.start_pts


@dataclass
class Project:
    """Versioned song-boundary data associated with one source video."""

    CURRENT_SCHEMA_VERSION: ClassVar[int] = 3

    source_video_path: str = ""
    source_video_size_bytes: int | None = None
    source_video_mtime_ns: int | None = None
    segments: list[SongSegment] = field(default_factory=list)
    name: str = "Untitled Project"
    video_time_base_numerator: int = 1
    video_time_base_denominator: int = 1000
    frame_rate_numerator: int | None = None
    frame_rate_denominator: int | None = None

    def __post_init__(self) -> None:
        self.validate()

    @staticmethod
    def sidecar_path_for_video(video_path: Path) -> Path:
        """Return the default JSON sidecar location beside a video."""
        return video_path.with_name(f"{video_path.stem}.songs.json")

    @property
    def video_time_base(self) -> Fraction:
        return Fraction(self.video_time_base_numerator, self.video_time_base_denominator)

    def seconds_for_pts(self, pts: int) -> Fraction:
        return pts * self.video_time_base

    def source_matches(self, video_path: Path) -> bool:
        stat = video_path.stat()
        if self.source_video_size_bytes is None or self.source_video_mtime_ns is None:
            return True
        return (
            stat.st_size == self.source_video_size_bytes
            and stat.st_mtime_ns == self.source_video_mtime_ns
        )

    def update_source_identity(self, video_path: Path) -> None:
        stat = video_path.stat()
        self.source_video_path = str(video_path.resolve())
        self.source_video_size_bytes = stat.st_size
        self.source_video_mtime_ns = stat.st_mtime_ns

    def validate(self) -> None:
        names: set[str] = set()
        for segment in self.segments:
            normalized_name = segment.name.strip().casefold()
            if normalized_name in names:
                raise ProjectValidationError(
                    f"Song names must be unique; '{segment.name}' is used more than once."
                )
            names.add(normalized_name)

        ordered_segments = sorted(self.segments, key=lambda item: item.start_pts)
        for previous, current in zip(ordered_segments, ordered_segments[1:]):
            if current.start_pts < previous.end_pts:
                raise ProjectValidationError(
                    f"'{current.name}' overlaps '{previous.name}'. Song ranges may share an endpoint, but cannot overlap."
                )

    def add_segment(self, segment: SongSegment) -> None:
        self.segments.append(segment)
        try:
            self.validate()
        except ProjectValidationError:
            self.segments.pop()
            raise

    def to_dict(self) -> dict[str, object]:
        self.validate()
        return {
            "schema_version": self.CURRENT_SCHEMA_VERSION,
            "name": self.name,
            "source_video_path": self.source_video_path,
            "source_video_size_bytes": self.source_video_size_bytes,
            "source_video_mtime_ns": self.source_video_mtime_ns,
            "video_time_base_numerator": self.video_time_base_numerator,
            "video_time_base_denominator": self.video_time_base_denominator,
            "frame_rate_numerator": self.frame_rate_numerator,
            "frame_rate_denominator": self.frame_rate_denominator,
            "segments": [asdict(segment) for segment in self.segments],
        }

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "Project":
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ProjectValidationError("The project file must contain a JSON object.")
        schema_version = data.get("schema_version")
        if schema_version != cls.CURRENT_SCHEMA_VERSION:
            raise ProjectValidationError(f"Unsupported project schema version: {schema_version}.")
        segments = [SongSegment(**segment) for segment in data.get("segments", [])]
        return cls(
            name=data.get("name", "Untitled Project"),
            source_video_path=data.get("source_video_path", ""),
            source_video_size_bytes=data.get("source_video_size_bytes"),
            source_video_mtime_ns=data.get("source_video_mtime_ns"),
            video_time_base_numerator=data.get("video_time_base_numerator", 1),
            video_time_base_denominator=data.get("video_time_base_denominator", 1000),
            frame_rate_numerator=data.get("frame_rate_numerator"),
            frame_rate_denominator=data.get("frame_rate_denominator"),
            segments=segments,
        )