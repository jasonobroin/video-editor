from bisect import bisect_left
from dataclasses import dataclass
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess


@dataclass(frozen=True)
class VideoFrameIndex:
    """Presentation timestamps for the decoded source video frames."""

    presentation_timestamps: tuple[int, ...]
    time_base: Fraction
    fallback_frame_duration: Fraction

    @classmethod
    def from_ffprobe_json(cls, payload: str) -> "VideoFrameIndex":
        document = json.loads(payload)
        streams = document.get("streams", [])
        if not streams:
            raise ValueError("The source contains no video stream.")
        stream = streams[0]
        time_base = Fraction(stream["time_base"])
        timestamps = tuple(
            int(frame["best_effort_timestamp"])
            for frame in document.get("frames", [])
            if frame.get("best_effort_timestamp") not in (None, "N/A")
        )
        if not timestamps:
            raise ValueError("FFprobe did not return video frame timestamps.")
        if any(current < previous for previous, current in zip(timestamps, timestamps[1:])):
            raise ValueError("Video frame presentation timestamps are not ordered.")

        try:
            average_rate = Fraction(stream.get("avg_frame_rate", "0/0"))
        except (ValueError, ZeroDivisionError):
            average_rate = Fraction(0)
        if average_rate > 0:
            frame_duration = 1 / average_rate
        elif len(timestamps) > 1:
            frame_duration = (timestamps[-1] - timestamps[-2]) * time_base
        else:
            frame_duration = time_base
        return cls(timestamps, time_base, frame_duration)

    @classmethod
    def probe_near(
        cls,
        video_path: Path,
        time_seconds: Fraction,
        interval_seconds: float = 1.0,
    ) -> "VideoFrameIndex":
        """Read a small frame timestamp window around a requested source time."""
        ffprobe = shutil.which("ffprobe")
        if ffprobe is None:
            raise RuntimeError("FFprobe was not found. Install FFmpeg and make it available on PATH.")
        result = subprocess.run(
            [
                ffprobe,
                "-v", "error",
                "-select_streams", "v:0",
                "-read_intervals", f"{float(time_seconds):.6f}%+{interval_seconds:.3f}",
                "-show_streams",
                "-show_frames",
                "-show_entries", "stream=time_base,avg_frame_rate:frame=best_effort_timestamp",
                "-of", "json",
                str(video_path),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        return cls.from_ffprobe_json(result.stdout)

    @property
    def frame_count(self) -> int:
        return len(self.presentation_timestamps)

    def time_seconds(self, frame_index: int) -> Fraction:
        if frame_index < 0 or frame_index > self.frame_count:
            raise IndexError("Frame index is outside the source video.")
        if frame_index == self.frame_count:
            pts = self.presentation_timestamps[-1]
            return (pts * self.time_base) + self.fallback_frame_duration
        return self.presentation_timestamps[frame_index] * self.time_base

    def nearest_frame(self, time_seconds: Fraction) -> int:
        target_pts = time_seconds / self.time_base
        position = bisect_left(self.presentation_timestamps, target_pts)
        if position == 0:
            return 0
        if position == self.frame_count:
            return self.frame_count - 1
        before = self.presentation_timestamps[position - 1]
        after = self.presentation_timestamps[position]
        return position - 1 if target_pts - before <= after - target_pts else position