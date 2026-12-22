# Development Plan

This file tracks implementation progress. Product requirements and acceptance criteria remain in [BAND_PERFORMANCE_EDITOR_PLAN.md](BAND_PERFORMANCE_EDITOR_PLAN.md).

## Project conventions

- Environment manager: Python's built-in `venv`; no `uv` workflow is configured.
- Supported Python: 3.10 or newer (`pyproject.toml`). Use a virtual environment based on a supported interpreter.
- Automated tests use synthetic fixtures and require no recording. If a manual media check is needed, `example/Ancient One.mp4` is optional; local media and song sidecars are excluded from Git.

## GitLab preparation

- [x] Ignore local video/audio recordings, generated exports, and `*.songs.json` sidecars.
- [x] Add a Python 3.12 GitLab CI job that installs test dependencies and runs the media-independent test suite with Qt offscreen.
- [x] Document that `Ancient One.mp4` is optional local manual-test media, not a CI fixture.
- [ ] Initialize Git, configure the GitLab remote, choose a project license, and push after the user confirms.

## Progress

- [x] Capture requirements, key decisions, and acceptance criteria.
- [x] Confirm media-independent automated tests and choose an optional local manual-test clip.
- [x] Establish and select a Python 3.10+ `.venv`; install the project and test dependencies.
- [x] Build and test the frame-indexed segment/project model, including adjacent boundaries, overlap rejection, duplicate-name validation, and sidecar persistence.
- [x] Add source-video metadata and on-demand presentation-timestamp frame seek/step; verify on both the original and a smaller test excerpt.
- [x] Build the first editing interface: video loading, transport and scrubbing, PTS start/end marking, boundary adjustment, song-only/context playback, and hideable song list.
- [x] Add assisted song-boundary detection with editable `Song N` proposals and review of uncertain boundaries.
- [x] Add batch selection and FFmpeg exports for exact-boundary MP4, high-quality VBR MP3, or both, including progress, ETA, cancellation, and errors.
- [ ] Expand automated tests for failure/cancellation paths and verify boundary/audio behavior across representative media.
- [x] Update README with setup, current workflow, export behavior, and detection limitations.
- [x] Create and run the VS Code `Run Project Tests` task.
- [ ] Launch the interactive application after the user confirms debug launch.

## Current work

**Completed:** The project is using a Python 3.12.1 `.venv`; the project and test dependencies are installed. Five focused tests pass for schema-versioned JSON round-tripping, default sidecar placement, adjacent endpoints, overlap rejection, duplicate names, and positive segment duration. The first editor shell is integrated with the new model.

**Completed:** The editor probes stream timing metadata without scanning the full source, uses FFmpeg to decode a still at the requested time, and stores the returned source PTS with its rational time base. Frame stepping, manual segment marking, sidecar persistence, boundary adjustment, song-only playback, and context playback have been smoke-tested locally. Automated tests remain independent of recordings.

**Completed:** Projects store source path, byte size, and modification time. Opening a sidecar warns if the video fingerprint changed, while a missing source is rejected.

**Completed:** Assisted audio analysis runs in a background thread, proposes sequentially named rhythmic regions, snaps suggested boundaries to source frame PTS, and presents editable names, confidence, and include checkboxes before adding suggestions. The analysis is a low-confidence rhythmic/onset heuristic, not a trained music/speech classifier; banter and downbeats still need human review. Media analysis is a local manual check, not a CI requirement.

**Completed:** The export selection dialog, all/none controls, MP4/MP3 format choices, filename collision checks, and asynchronous FFmpeg queue with progress/ETA/cancel are implemented. A temporary batch produced both MP4 and MP3. A one-second source PTS range was re-encoded to 32 H.264 frames spanning the selected 1.0667 seconds; the output stream duration was 1.0677 seconds, with AAC/container timing accounting for the small difference.

**Verification remaining:** Add automated tests for cancellation and FFmpeg failure handling; manually verified both paths remove partial output. Automated tests cover filename collisions; verify source relocation, audio/video sync, and exact boundaries over more source timestamps. Test playback and packaging on Windows/Linux after the macOS workflow is stable.

**Current validation:** 22 automated tests pass under Python 3.12.1; workspace diagnostics report no errors. Qt startup, seek interaction, export/detection dialogs, song scrubber duration, dock reopening, stable preview geometry, pending song-row creation, live-video song playback, and fixed-width timecode fonts have been checked. Temporary export checks used files outside the repository. CI must remain media-independent.

**Latest UI feedback addressed:** Added a bottom song-relative click/drag scrubber, fixed-width `HH:MM:SS.mmm` labels, a View-menu/toolbar Song List toggle, and visible Mark Start/End pending/completed states. Click/drag slider signals, selected-song duration display, dock reopening, and Mark Start decode feedback were smoke-tested offscreen; formatting has regression tests.

**Stable playback layout:** The preview pages and stack ignore media-native size hints while remaining expandable; the Song List dock has a steady 380-pixel width. Regression tests and an offscreen geometry check confirm changing decoded frame dimensions does not resize the preview or dock.

**Initial preview:** Opening a video or saved project now requests a still at time zero. The loading status remains until that frame is decoded, then changes to Ready; this was verified locally and is not a CI media dependency.

**Detection finding:** Silence-only segmentation is insufficient for performance recordings with continuous music. The current detector considers sustained rhythmic energy and onset changes and returns editable, PTS-snapped suggestions with confidence; it has not been validated as dependable for separating banter from music in every section.

**GitLab preparation:** Local media and generated song sidecars are ignored by Git. `.gitlab-ci.yml` runs the automated test suite using synthetic fixtures only; no video is downloaded or required.

## Completion criteria

- Every progress item above is checked only after its focused tests or manual verification pass.
- The complete workflow satisfies the acceptance criteria in the requirements document.
- The source recording remains untouched, and all test exports are written to a separate destination.
