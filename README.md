# Band Performance Editor

A cross-platform desktop tool for marking named song ranges in a long performance video and exporting selected ranges as individual files. It is built with Python, PySide6, and FFmpeg.

## Requirements

- Python 3.10 or newer
- FFmpeg and `ffprobe` on `PATH` (required for frame inspection, assisted analysis, and export)

## Set up

Create and activate a virtual environment, then install the project:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[test]"
```


## Run

```sh
video-editor
```

Alternatively, run `python -m video_editor` from the project root after installation.

## Workflow

1. Choose **File > Open Performance Video** and open the master recording. The app shows a loading status, then displays the first decoded video frame when it is ready.
2. Scrub or play the recording. Use the previous/next frame controls for precise review. **Mark Start** immediately adds a `Song N` placeholder row; **Mark End** captures the end frame and prompts for the final song name. The start button changes to **Start Marked** when it has captured the frame.
3. Select a song to adjust its start/end to the displayed frame or play only that song. The bottom song bar shows the selected song's elapsed time and length; click its track or drag its handle to seek within that song. **Play in Context** continues into the larger recording.
4. Save the song list as a JSON sidecar beside the video by default (`<video-name>.songs.json`). **Save Song Project As** can place it elsewhere.
5. **Tools > Analyze Song Boundaries** offers experimental rhythmic-region suggestions with placeholder names. Review every proposed range; this heuristic can miss banter, transitions, or downbeats.
6. Choose **File > Export Songs** to select songs, MP4, MP3, or both, and an output folder. Exports run as a batch with progress, estimated time remaining, and cancellation.

Reopen a hidden song list with **View > Song List** or the **Song List** toolbar button. Time displays keep a fixed `HH:MM:SS.mmm` format.

MP4 output re-encodes to H.264 with CRF 18 and AAC audio to honor the selected frame boundaries. MP3 output uses LAME VBR quality level 0 to prioritize quality while controlling size; VBR does not guarantee a 320 kbps average. Existing output files are not overwritten.

Playback and frame seeking depend on the input's codecs and timestamps. The editor uses FFmpeg presentation timestamps for stored boundaries. Auto-detection is a starting point for manual review, not a substitute for checking each song boundary.

## Test

```sh
pytest
```

The GitLab CI pipeline runs these media-independent automated tests with Qt in offscreen mode. Tests use synthetic fixtures and do not need a performance video. Video files and `*.songs.json` sidecars in the example folder are local user data and are excluded from Git. For an optional manual media check, use `example/Ancient One.mp4` if it is available locally; it is not included in a clone. Do not add recordings or generated exports to a commit.
