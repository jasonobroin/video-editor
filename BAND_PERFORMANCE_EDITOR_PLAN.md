# Band Performance Editor: Requirements and Implementation Plan

**Status:** Draft for review — no feature implementation is included in this document.

## Goal

Build a cross-platform desktop tool for turning one long performance recording (typically MP4 with video and audio) into named song segments. The editor must preserve unmarked portions as gaps: only explicitly marked song ranges are included in exports.

## User requirements

### Open and review a recording

- Open and view a local video recording with audio.
- Navigate quickly through the recording using playback, seeking, and scrubbing.
- Show the current playhead position and recording duration.

### Define and edit song segments

- Mark a segment's start and end at the playhead, assign it a song name, and create multiple segments in one recording.
- Fine-tune segment start and end at frame-level precision, with visible video frames available while reviewing stage action.
- Play an individual song segment, and also play/scrub the full recording around a segment boundary for context.
- Permit unmarked gaps; gaps must never be included in a song export.
- Reject overlapping song ranges; allow adjacent ranges to share the exact same endpoint.
- Offer an assisted auto-detect mode that proposes song start/end ranges and names them `Song 1`, `Song 2`, etc. Aim starts near the musical downbeat and exclude inter-song banter when it can be distinguished; every suggestion remains editable and must be reviewable before export.

### Song list and project persistence

- Provide a hideable sidebar listing every song's name, start offset, end offset, and duration.
- Save and reopen the segment list as JSON associated with the source recording.
- Preserve enough source identity and project data to detect when the source video is missing or has changed.

### Export

- Export selected songs in one batch to a user-chosen destination folder.
- Offer video MP4 export, audio MP3 export, or both.
- Let the user choose songs in a selection dialog; all songs are selected initially, with select-all, deselect-all, and per-song selection.
- Name output files from song names, sanitize invalid filename characters, and flag/reject duplicate song names rather than silently disambiguating them.
- Show progress and an estimated remaining time during export.
- Prioritize high perceived MP3 quality while controlling file size. Default to a high-quality variable-bitrate LAME preset (for example, V0) rather than implying VBR guarantees a 320 kbps average; expose the actual mode/quality clearly.
- Use FFmpeg for efficient trimming and encoding unless implementation investigation identifies a viable better fit.

## Proposed technical direction

- **Language/UI:** Continue with Python and the existing PySide6 desktop application. FFmpeg performs the media-heavy work in its native efficient implementation, so moving the UI and project logic to C++ is not currently justified. Reassess only if measured playback, responsiveness, or packaging constraints require it.
- **Playback:** Frame-level visualization and frame stepping are required. Evaluate Qt Multimedia's frame delivery and seeking against representative MP4s before committing to it; keep playback behind an abstraction and use a decoder-backed frame stepping/seek path if Qt Multimedia cannot reliably show the requested source frame. Do not equate millisecond seek controls with frame-accurate display.
- **Export:** Invoke FFmpeg as a separate process. Keep work off the UI thread, report progress from FFmpeg's progress output, and estimate remaining time from completed work. Design the exporter to support cancellation and useful error reporting.
- **Cut precision:** Store boundaries at source-frame precision (source frame index or presentation timestamp, with a rational frame-rate/time-base reference), not only rounded milliseconds. MP4 exports must begin/end on the selected source frame boundaries; re-encode video as needed because stream-copy cuts can snap to keyframes. Validate output frame boundaries and audio synchronization. Explain that exact frame boundaries require decoding/re-encoding and cost more time than stream copy.
- **MP3 quality:** Use a high-quality variable-bitrate preset as the default to balance perceptual quality and file size (for example, FFmpeg `libmp3lame` quality level 0 / V0 when available). Report that VBR does not promise a 320 kbps average. A fixed 320 kbps mode may be offered as an explicit alternative, not mislabeled as the VBR default.
- **Segment validation and names:** Enforce positive-length ranges, reject overlaps, and allow shared endpoints. Song names must be unique under case-insensitive comparison after trimming whitespace; flag duplicates in the editor and prevent save/export until resolved. Still sanitize names for filesystem restrictions.
- **Project format:** Store a versioned JSON sidecar in the source video's folder by default, with a reference to the source recording, file size/modification-time fingerprint, and an ordered list of segments. Warn if the source changed before applying saved PTS boundaries. Allow an alternate save location if that folder is read-only or the user prefers another location.
- **Auto-detection:** Treat detection as assisted analysis, not an authoritative edit. The initial dependency-free pass analyzes rhythmic energy and transient onsets, then snaps candidate boundaries to source-frame PTS. It does not yet classify speech versus music or reliably identify a musical downbeat; banter, applause, transitions, spoken introductions over music, and medleys remain ambiguous. Expose confidence-tagged suggestions for review and fine-tuning, and never silently export unreviewed guesses. Consider a stronger classifier only if it can be installed and packaged reliably across target systems.
- **Portability:** Avoid OS-specific paths and shell-dependent FFmpeg command construction. Detect FFmpeg availability, explain how to resolve its absence, and validate on macOS first with Windows/Linux compatibility in mind.

## Proposed project data

Each segment should have a stable ID, unique display name, and start/end source-frame positions (or presentation timestamps tied to the source time base); derive duration from those positions. Store source path and relevant source metadata, plus a project schema version. Treat ranges as start-inclusive/end-exclusive so adjacent segments can share a boundary without duplicating media. Reject overlaps, preserve segment ordering, and allow unmarked gaps.

## Test media and privacy

- Automated tests use synthetic metadata, timestamps, audio envelopes, and temporary files. They do not require or download a performance recording.
- Do not use the original band-performance recording as a test fixture or include local recordings and song sidecars in GitLab.
- If a manual media check is needed, `example/Ancient One.mp4` may be used locally. It is optional and must not become a CI dependency.
- Keep generated exports and analysis data in a temporary or user-selected output folder, not in the repository's example media folder.

## Implementation plan

1. **Verify frame-level media behavior** — use synthetic timestamp tests for deterministic checks and, when needed, a local manual check with `example/Ancient One.mp4`. Confirm frame display, exact frame stepping, accurate seeks, and time-base mapping to FFmpeg boundaries without making media a CI dependency.
2. **Inspect and adapt the existing application** — retain useful PySide6 shell and project code; define clear boundaries between UI, project model, playback/frame decoding, detection, and export services.
3. **Implement segment model and JSON persistence** — add frame-based ranges, overlap and duplicate-name validation, schema versioning, source association, adjacent-boundary support, and tests for round trips and malformed/stale projects. Save the JSON sidecar beside the video by default.
4. **Build the editing workflow** — load a video, navigate and step frame by frame, mark and fine-tune boundaries, name segments, play a song or the surrounding source context, and toggle the song sidebar. Clearly flag duplicate names and invalid ranges.
5. **Implement batch export** — selection dialog, output naming, MP4/MP3/both options, exact-boundary re-encoding, high-quality VBR MP3 defaults, FFmpeg argument construction, progress and remaining-time display, cancellation, and actionable error reporting. Ensure each export uses only its selected song range.
6. **Add assisted auto-detection** — analyze rhythmic energy and transient onsets to propose music-like regions, approximate starts/ends, and sequential placeholder names. Snap proposals to source-frame PTS and show confidence for user review/editing. Evaluate local samples only when explicitly available; validate whether a portable speech/music or downbeat model materially improves banter exclusion. Do not make detection a prerequisite for manual editing.
7. **Test and harden** — use synthetic tests for gaps, shared endpoints, rejected overlaps, frame-boundary math, duplicate/unsafe names, and detector heuristics. Optionally use `Ancient One.mp4` for manual playback/export checks; keep media out of CI and generated output outside the repository. Verify audio/video sync and assess Windows/Linux portability.
8. **Document and package** — update README with setup, FFmpeg requirements, project/sidecar behavior, export choices and precision tradeoffs, auto-detection limitations, and launch instructions; define a distributable packaging approach after the workflow is stable.

## Acceptance criteria

- A user can open a supported MP4, mark and name multiple song ranges, adjust each boundary, and save/reopen the project.
- The sidebar can be hidden and restored and shows accurate names, offsets, and durations.
- Frame-by-frame viewing and stepping support precise visual boundary selection; song-only and full-context playback are both available for review.
- Users can export all or a chosen subset as MP4, MP3, or both; unmarked gaps are not included.
- Consecutive songs can share an exact frame boundary; overlapping ranges and duplicate song names are rejected and clearly flagged.
- Auto-detection can propose sequentially named song ranges with boundaries aimed near downbeats and away from banter where distinguishable; users can inspect and edit every proposal before export.
- Project JSON is saved in the video folder by default, with an alternate location available when needed.
- MP4 exports begin and end at the selected frame boundaries, with audio kept synchronized.
- MP3 exports default to a clearly identified high-quality VBR mode that balances quality and file size.
- Export feedback includes progress and an estimate, and failures identify the affected operation.
- The UI remains responsive while exports run.

## Decisions to review before implementation

1. **Auto-detection acceptance:** The initial heuristic is intentionally a candidate generator, not a song recognizer. Detection quality depends on the recording; uncertain boundaries remain visible and user-correctable. Validate against recordings the user explicitly chooses for local manual testing before treating banter exclusion or downbeat placement as dependable.

## Out of scope for the first version

- Multitrack editing, effects, transitions, or mixing.
- Automatic transcription or unattended, guaranteed song-boundary detection. Assisted boundary suggestions are in scope, but they require user review.
- Editing multiple source recordings in one project.
- Distribution-specific installer/signing work before the core workflow is validated.
