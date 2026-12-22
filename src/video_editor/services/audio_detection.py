from array import array
from dataclasses import dataclass
from fractions import Fraction
import json
from pathlib import Path
import math
import shutil
import subprocess
import sys
from threading import Event

from video_editor.models.video_index import VideoFrameIndex


@dataclass(frozen=True)
class DetectionSuggestion:
    """An uncertain, user-reviewable candidate song range in video-relative seconds."""

    start_seconds: float
    end_seconds: float
    confidence: float
    start_pts: int | None = None
    end_pts: int | None = None


def _read_audio_envelope(
    video_path: Path,
    ffmpeg: str,
    sample_rate: int = 8000,
    cancel_event: Event | None = None,
) -> list[float]:
    command = [
        ffmpeg,
        "-v", "error",
        "-i", str(video_path),
        "-vn", "-ac", "1", "-ar", str(sample_rate),
        "-f", "s16le", "pipe:1",
    ]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    envelope: list[float] = []
    samples_per_window = sample_rate // 10
    assert process.stdout is not None
    assert process.stderr is not None
    try:
        while chunk := process.stdout.read(samples_per_window * 2):
            if cancel_event is not None and cancel_event.is_set():
                process.terminate()
                break
            samples = array("h")
            samples.frombytes(chunk[: len(chunk) - (len(chunk) % 2)])
            if sys.byteorder != "little":
                samples.byteswap()
            if samples:
                mean_square = sum(sample * sample for sample in samples) / len(samples)
                envelope.append(math.sqrt(mean_square) / 32768)
    finally:
        process.stdout.close()
    error = process.stderr.read().decode("utf-8", errors="replace").strip()
    process.stderr.close()
    if cancel_event is not None and cancel_event.is_set():
        process.wait()
        raise InterruptedError("Song analysis was cancelled.")
    if process.wait() != 0:
        raise RuntimeError(error or "FFmpeg could not decode the source audio.")
    if not envelope:
        raise ValueError("The source video contains no decodable audio samples.")
    return envelope


def _rhythmicity(window: list[float]) -> float:
    mean = sum(window) / len(window)
    centered = [value - mean for value in window]
    energy = sum(value * value for value in centered)
    if energy <= 1e-12:
        return 0.0
    scores = []
    for lag in range(3, min(11, len(window) // 2)):
        correlation = sum(
            centered[index] * centered[index + lag]
            for index in range(len(centered) - lag)
        ) / energy
        scores.append(correlation)
    return max(0.0, max(scores, default=0.0))


def detect_regions_from_envelope(
    envelope: list[float],
    minimum_duration_seconds: float = 45.0,
    window_seconds: float = 5.0,
    analysis_hop_seconds: float = 1.0,
    envelope_hop_seconds: float = 0.1,
) -> list[DetectionSuggestion]:
    """Propose sustained rhythmic regions; do not treat these as verified song cuts."""
    if not envelope:
        return []
    window_size = max(2, round(window_seconds / envelope_hop_seconds))
    hop_size = max(1, round(analysis_hop_seconds / envelope_hop_seconds))
    window_results: list[tuple[int, bool, float]] = []
    for start in range(0, max(1, len(envelope) - window_size + 1), hop_size):
        window = envelope[start : start + window_size]
        if len(window) < window_size:
            break
        average_energy = sum(window) / len(window)
        score = _rhythmicity(window)
        window_results.append((start, average_energy >= 0.015 and score >= 0.22, score))

    active = [item[1] for item in window_results]
    for index in range(1, len(active) - 1):
        if active[index - 1] and active[index + 1]:
            active[index] = True

    runs: list[tuple[int, int]] = []
    run_start: int | None = None
    for index, is_active in enumerate(active + [False]):
        if is_active and run_start is None:
            run_start = index
        elif not is_active and run_start is not None:
            runs.append((run_start, index - 1))
            run_start = None

    suggestions: list[DetectionSuggestion] = []
    for first_window, last_window in runs:
        start_index = window_results[first_window][0]
        end_index = min(
            len(envelope), window_results[last_window][0] + window_size
        )
        start_time = start_index * envelope_hop_seconds
        end_time = end_index * envelope_hop_seconds
        if end_time - start_time < minimum_duration_seconds:
            continue

        # Move the start toward a strong transient near the estimated music entry.
        search_end = min(end_index, start_index + window_size)
        onset_index = max(
            range(start_index, max(start_index + 1, search_end)),
            key=lambda index: envelope[index] - (envelope[index - 1] if index else 0.0),
        )
        confidence = sum(window_results[index][2] for index in range(first_window, last_window + 1))
        confidence /= last_window - first_window + 1
        suggestions.append(
            DetectionSuggestion(
                start_seconds=onset_index * envelope_hop_seconds,
                end_seconds=end_time,
                confidence=min(0.95, max(0.1, confidence)),
            )
        )
    suggestions.sort(key=lambda suggestion: suggestion.start_seconds)
    merged: list[DetectionSuggestion] = []
    for suggestion in suggestions:
        if merged and suggestion.start_seconds < merged[-1].end_seconds:
            previous = merged[-1]
            duration_before = previous.end_seconds - previous.start_seconds
            duration_after = suggestion.end_seconds - suggestion.start_seconds
            confidence = (
                previous.confidence * duration_before + suggestion.confidence * duration_after
            ) / (duration_before + duration_after)
            merged[-1] = DetectionSuggestion(
                previous.start_seconds,
                max(previous.end_seconds, suggestion.end_seconds),
                confidence,
            )
        else:
            merged.append(suggestion)
    return merged


def detect_song_regions(
    video_path: Path,
    minimum_duration_seconds: float = 45.0,
    ffmpeg: str | None = None,
    cancel_event: Event | None = None,
) -> list[DetectionSuggestion]:
    ffmpeg_path = ffmpeg or shutil.which("ffmpeg")
    if ffmpeg_path is None:
        raise RuntimeError("FFmpeg was not found. Install FFmpeg and make it available on PATH.")
    envelope = _read_audio_envelope(video_path, ffmpeg_path, cancel_event=cancel_event)
    suggestions = detect_regions_from_envelope(envelope, minimum_duration_seconds)
    if not suggestions:
        return []

    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        raise RuntimeError("FFprobe was not found. Install FFmpeg and make ffprobe available on PATH.")
    stream_result = subprocess.run(
        [
            ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
            "stream=time_base,start_time", "-of", "json", str(video_path),
        ],
        check=True, capture_output=True, text=True, timeout=20,
    )
    streams = json.loads(stream_result.stdout).get("streams", [])
    if not streams:
        raise ValueError("The source contains no video stream.")
    source_start_time = Fraction(streams[0].get("start_time", "0"))

    snapped: list[DetectionSuggestion] = []
    for suggestion in suggestions:
        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError("Song analysis was cancelled.")
        snapped_boundaries = []
        for seconds in (suggestion.start_seconds, suggestion.end_seconds):
            relative_time = Fraction(round(seconds * 1000), 1000)
            source_time = source_start_time + relative_time
            frame_index = VideoFrameIndex.probe_near(video_path, source_time, 0.6)
            frame = frame_index.nearest_frame(source_time)
            snapped_boundaries.append(frame_index.presentation_timestamps[frame])
        start_pts, end_pts = snapped_boundaries
        if end_pts <= start_pts:
            continue
        time_base = frame_index.time_base
        snapped.append(
            DetectionSuggestion(
                start_seconds=float(start_pts * time_base - source_start_time),
                end_seconds=float(end_pts * time_base - source_start_time),
                confidence=suggestion.confidence,
                start_pts=start_pts,
                end_pts=end_pts,
            )
        )
    return snapped
