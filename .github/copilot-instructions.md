# Workspace Setup

- [x] Create and verify this Copilot instructions file.
- [x] Clarify requirements: Python desktop editor for band performances, PySide6, FFmpeg.
- [x] Scaffold project manually; no setup preset was available.
- [x] Implement the initial editor, song project model, assisted detection, and export workflow.
- [x] Install required extensions: none were specified.
- [x] Compile and validate: 22 tests pass with Python 3.12.1; workspace diagnostics are clean.
- [x] Prepare GitLab CI and ignore local media/sidecars.
- [x] Create and run the VS Code task `Run Project Tests`.
- [ ] Launch the interactive application after the user confirms debug launch.
- [x] Update README and development plan.

# Project Guidance

- This is a Python 3.10+ PySide6 desktop application. Use the standard `venv` workflow; the workspace currently uses `.venv` with Python 3.12.1.
- Run tests with `.venv/bin/python -m pytest` or the VS Code `Run Project Tests` task.
- FFmpeg and `ffprobe` must be available on `PATH` for frame inspection, assisted song analysis, and exports.
- A project is associated with one master video. The default versioned JSON sidecar is `<video-stem>.songs.json` in the video folder.
- Store song boundaries as source presentation timestamps plus the video's rational time base. Do not infer frame-accurate times from rounded milliseconds or nominal FPS alone.
- Adjacent song ranges may share an endpoint; overlapping ranges and duplicate case-insensitive song names are invalid.
- Auto-detection is an experimental rhythmic/onset heuristic. Always present candidates for user review; do not describe them as guaranteed music/speech separation or downbeat detection.
- MP4 output is re-encoded to H.264/AAC for selected-frame boundaries. MP3 defaults to LAME VBR quality level 0.
- Automated tests must not depend on recordings. Media files and `*.songs.json` are ignored by Git; use `example/Ancient One.mp4` only for optional local manual checks. Write exports outside `example/` and never overwrite existing outputs without confirmation.
- Keep UI responsive during analysis and export; run long-running FFmpeg work asynchronously and report failures clearly.